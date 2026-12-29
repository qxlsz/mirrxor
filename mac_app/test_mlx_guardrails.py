"""Offline regression tests for production MLX decoder guardrails (item 397).

Verifies float32-only locking, deterministic cpu_float32 fallback and Metal/CPU
parity, disabled periodic Metal cache clearing during streaming, C-contiguous
normalization for non-contiguous/negative-stride slices, and strict fail-closed
handling of all 24 NaN/Inf adversarial cases.

Uses synthetic fixtures and synthetic inputs only. Never accesses private model
weights, physical cameras, or external networks.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import warnings

import mlx.core as mx
import numpy as np

from macpulse import decoder as decoder_mod
from macpulse import features as signal
from macpulse.decoder import DTYPE, PERIODIC_CACHE_CLEAR, PulseDecoder
from macpulse.fixtures import (
    SYNTHETIC_GGUF_SHA,
    SYNTHETIC_RANKER_SHA,
    SYNTHETIC_SAFETENSORS_SHA,
    load_synthetic_weights,
    write_synthetic_model_pair,
)
from macpulse.verify import FixedFace, synthetic_frames
from macpulse.weights import RANKER_SHA, SOURCE_SHA, load_weights

REPO_ROOT = Path(__file__).resolve().parents[1]

# 6 adversarial NaN/Inf injection loci from item 397 (8fa5833):
# index 48 -> BPM 90 (clean peak), index 30 -> BPM 72, index 18 -> BPM 60, index 0 -> BPM 42.
ADVERSARIAL_NAN_INF_CASES: tuple[tuple[str, int, int, float], ...] = (
    ("nan_at_bpm90_peak", 48, 0, float("nan")),
    ("nan_at_bpm60", 18, 0, float("nan")),
    ("nan_at_bpm42_edge", 0, 0, float("nan")),
    ("pos_inf_at_bpm90_peak", 48, 0, float("inf")),
    ("neg_inf_at_bpm90_peak", 48, 0, float("-inf")),
    ("pos_inf_at_bpm72", 30, 0, float("inf")),
)


def _dense_signed_weights() -> np.ndarray:
    """Deterministic 35-element dense signed non-dyadic F32 fixture (item 397)."""
    rng = np.random.default_rng(20261229)
    weights = rng.normal(0.0, 0.018, size=35).astype(np.float64)
    for idx, val in {
        0: 0.2731,
        4: 0.2417,
        5: 0.1639,
        9: 0.1483,
        10: 0.0913,
        15: 0.0847,
    }.items():
        weights[idx] = val
    w32 = np.ascontiguousarray(weights, dtype=np.float32)
    digest = hashlib.sha256(w32.tobytes()).hexdigest()
    assert digest not in (RANKER_SHA, SYNTHETIC_RANKER_SHA)
    return w32


def _write_dense_model_pair(directory: Path) -> tuple[Path, Path]:
    """Write isolated dense-signed synthetic .safetensors and .gguf files."""
    directory.mkdir(parents=True, exist_ok=True)
    weights = _dense_signed_weights()
    payload = weights.tobytes()
    header_obj = {
        "__metadata__": {
            "fixture_only": "true",
            "general.architecture": "mirrxor_pulse_guardrail_dense_fixture",
            "not_for_production": "true",
        },
        "ranker": {"dtype": "F32", "shape": [35], "data_offsets": [0, len(payload)]},
    }
    st_header = json.dumps(header_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    st_bytes = struct.pack("<Q", len(st_header)) + st_header + payload
    st_sha = hashlib.sha256(st_bytes).hexdigest()
    assert st_sha not in (SOURCE_SHA, SYNTHETIC_SAFETENSORS_SHA)

    def _gstr(s: str) -> bytes:
        b = s.encode("utf-8")
        return struct.pack("<Q", len(b)) + b

    meta = (
        ("general.architecture", "mirrxor_pulse_guardrail_dense_fixture"),
        ("mirrxor_pulse_guardrail_dense_fixture.fixture_only", "true"),
        ("mirrxor_pulse_guardrail_dense_fixture.source_sha256", st_sha),
    )
    gg_header = struct.pack("<4sIQQ", b"GGUF", 3, 1, len(meta))
    for k, v in meta:
        gg_header += _gstr(k) + struct.pack("<I", 8) + _gstr(v)
    gg_header += _gstr("ranker") + struct.pack("<IQIQ", 1, 35, 0, 0)
    gg_header += bytes(-len(gg_header) % 32)
    gg_bytes = gg_header + payload
    assert hashlib.sha256(gg_bytes).hexdigest() != SYNTHETIC_GGUF_SHA

    st_path = directory / "dense-fixture.safetensors"
    gg_path = directory / "dense-fixture.gguf"
    st_path.write_bytes(st_bytes)
    gg_path.write_bytes(gg_bytes)
    return st_path, gg_path


def _load_dense_weights(path: str | Path) -> np.ndarray:
    file_path = Path(path)
    raw = file_path.read_bytes()
    expected = _dense_signed_weights()
    if file_path.suffix == ".safetensors":
        (hlen,) = struct.unpack_from("<Q", raw, 0)
        weights = np.frombuffer(raw, "<f4", count=35, offset=8 + hlen).copy()
    elif file_path.suffix == ".gguf":
        weights = np.frombuffer(raw, "<f4", count=35, offset=len(raw) - 140).copy()
    else:
        raise ValueError(file_path.suffix)
    if not np.array_equal(weights, expected):
        raise ValueError("Dense fixture digest mismatch")
    return weights


def _synthetic_rgb(kind: int | str, seed: int = 17) -> np.ndarray:
    rng = np.random.default_rng(seed)
    rgb = np.zeros((600, 3, 3), dtype=np.float64) + [165.0, 122.0, 95.0]
    if kind == "flat":
        return rgb
    if kind == "white":
        return rgb + rng.normal(0.0, 1.0, (600, 3, 3))
    if kind == "shared":
        wave = np.sin(2 * np.pi * 90 / 60 * np.arange(600) / 30.0)
        return rgb + wave[:, None, None] * [1.0, 1.0, 1.0]
    wave = np.sin(2 * np.pi * int(kind) / 60.0 * np.arange(600) / 30.0 + rng.uniform(0, 2 * np.pi))
    rgb += wave[:, None, None] * [0.12, 0.55, 0.08]
    rgb += rng.normal(0.0, 0.25, (600, 3, 3))
    return rgb


def _mlx_cache_bytes() -> int:
    fn = getattr(mx, "get_cache_memory", None) or getattr(mx.metal, "get_cache_memory", None)
    return int(fn()) if fn is not None else 0


class MlxGuardrailsTests(unittest.TestCase):
    """Focused regression tests for item 397 production MLX decoder guardrails."""

    def test_float32_only_lock_and_weight_validation(self) -> None:
        self.assertEqual(DTYPE, mx.float32)
        self.assertFalse(PERIODIC_CACHE_CLEAR)
        with tempfile.TemporaryDirectory() as tmp:
            st_path, _ = write_synthetic_model_pair(tmp)

            for bad_dtype in (None, mx.float16, mx.bfloat16, "float16", "bfloat16", np.float16, np.float64, "fp16"):
                with self.subTest(bad_dtype=bad_dtype):
                    with self.assertRaises(ValueError):
                        PulseDecoder(st_path, weight_loader=load_synthetic_weights, dtype=bad_dtype)

            for ok_dtype in (mx.float32, "float32", np.float32):
                dec = PulseDecoder(st_path, weight_loader=load_synthetic_weights, dtype=ok_dtype)
                self.assertEqual(dec.dtype, mx.float32)
                self.assertEqual(dec.weights.dtype, mx.float32)
                self.assertEqual(dec.tilt.dtype, mx.float32)
                self.assertFalse(dec.periodic_cache_clear)

            # Reject non-float32, wrong-shape, and non-finite weights.
            with self.assertRaises(ValueError):
                PulseDecoder(None, weight_loader=lambda _: np.zeros(35, dtype=np.float16))
            with self.assertRaises(ValueError):
                PulseDecoder(None, weight_loader=lambda _: np.zeros(35, dtype=np.float64))
            with self.assertRaises(ValueError):
                PulseDecoder(None, weight_loader=lambda _: np.zeros(34, dtype=np.float32))
            for bad_val in (np.nan, np.inf, -np.inf):
                bad_w = _dense_signed_weights().copy()
                bad_w[0] = np.float32(bad_val)
                with self.assertRaises(ValueError):
                    PulseDecoder(None, weight_loader=lambda _, w=bad_w: w)

            # Runtime defense-in-depth if internal tensors are tampered to reduced precision.
            dec = PulseDecoder(st_path, weight_loader=load_synthetic_weights)
            dec.weights = dec.weights.astype(mx.float16)
            with self.assertRaises(ValueError):
                dec.rank(np.zeros((139, 35), dtype=np.float32))

    def test_deterministic_cpu_float32_fallback_triggers(self) -> None:
        clean_rgb = _synthetic_rgb(90, seed=17)
        clean_data = signal.transform(signal.features(clean_rgb))
        clean_mat = clean_data[0].astype(np.float32)

        with tempfile.TemporaryDirectory() as tmp:
            st_path, _ = write_synthetic_model_pair(tmp)
            cpu_ref = PulseDecoder(st_path, weight_loader=load_synthetic_weights, device="cpu")
            self.assertEqual(cpu_ref.device, mx.cpu)
            self.assertEqual(cpu_ref.backend, "cpu_float32")
            self.assertFalse(cpu_ref.fallback_used)
            ref_scores = cpu_ref.rank(clean_mat)

            # 1. Metal unavailable -> deterministic auto fallback to cpu_float32.
            with patch.object(mx.metal, "is_available", return_value=False):
                dec_unavail = PulseDecoder(st_path, weight_loader=load_synthetic_weights)
                self.assertEqual(dec_unavail.device, mx.cpu)
                self.assertEqual(dec_unavail.backend, "cpu_float32")
                self.assertTrue(dec_unavail.fallback_used)
                self.assertEqual(dec_unavail.fallback_reason, "metal_unavailable")
                np.testing.assert_array_equal(dec_unavail.rank(clean_mat), ref_scores)
                row, _ = dec_unavail.estimate(clean_rgb)
                self.assertEqual(row["bpm"], 90)

                # Explicit Metal request still fails loudly when Metal is absent.
                with self.assertRaises(RuntimeError):
                    PulseDecoder(st_path, weight_loader=load_synthetic_weights, device="gpu")

            # 2. Invalid device string fails loudly.
            with self.assertRaises(ValueError):
                PulseDecoder(st_path, weight_loader=load_synthetic_weights, device="tpu")

            # 3. Runtime Metal exception on finite input -> latches cpu_float32 fallback.
            dec_err = PulseDecoder(st_path, weight_loader=load_synthetic_weights)
            self.assertEqual(dec_err.backend, "metal_float32")
            orig_rank = dec_err._rank_on_device

            def fail_on_gpu(arr, dev):
                if dev == mx.gpu:
                    raise RuntimeError("simulated Metal reset failure")
                return orig_rank(arr, dev)

            with patch.object(dec_err, "_rank_on_device", side_effect=fail_on_gpu):
                recovered = dec_err.rank(clean_mat)
            self.assertTrue(dec_err.fallback_used)
            self.assertEqual(dec_err.backend, "cpu_float32")
            self.assertEqual(dec_err.fallback_reason, "metal_rank_error:RuntimeError")
            np.testing.assert_array_equal(recovered, ref_scores)

            # 4. Runtime Metal non-finite output on finite input -> latches cpu_float32 fallback.
            dec_nan = PulseDecoder(st_path, weight_loader=load_synthetic_weights)
            orig_rank2 = dec_nan._rank_on_device

            def nan_on_gpu(arr, dev):
                if dev == mx.gpu:
                    bad = orig_rank2(arr, dev)
                    bad[48] = np.nan
                    return bad
                return orig_rank2(arr, dev)

            with patch.object(dec_nan, "_rank_on_device", side_effect=nan_on_gpu):
                recovered2 = dec_nan.rank(clean_mat)
            self.assertTrue(dec_nan.fallback_used)
            self.assertEqual(dec_nan.backend, "cpu_float32")
            self.assertEqual(dec_nan.fallback_reason, "metal_non_finite_score")
            np.testing.assert_array_equal(recovered2, ref_scores)

    def test_metal_and_cpu_float32_parity_across_formats_and_regimes(self) -> None:
        self.assertTrue(mx.metal.is_available())
        corpus = [
            _synthetic_rgb(kind, seed=17 + i)
            for i, kind in enumerate((60, 72, 90, 120, 150, 36, 186, "flat", "white", "shared"))
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            can_st, can_gg = write_synthetic_model_pair(root / "can")
            den_st, den_gg = _write_dense_model_pair(root / "den")
            regimes = (
                ("canonical_fixture", can_st, can_gg, load_synthetic_weights),
                ("dense_signed", den_st, den_gg, _load_dense_weights),
            )
            for regime_name, st_path, gg_path, loader in regimes:
                gpu_st = PulseDecoder(st_path, weight_loader=loader, device="gpu")
                gpu_gg = PulseDecoder(gg_path, weight_loader=loader, device="gpu")
                cpu_st = PulseDecoder(st_path, weight_loader=loader, device="cpu")
                cpu_gg = PulseDecoder(gg_path, weight_loader=loader, device="cpu")
                max_diff = 0.0
                for idx, rgb in enumerate(corpus):
                    r_gst, s_gst = gpu_st.estimate(rgb)
                    r_ggg, s_ggg = gpu_gg.estimate(rgb)
                    r_cst, s_cst = cpu_st.estimate(rgb)
                    r_cgg, s_cgg = cpu_gg.estimate(rgb)
                    # Bitwise format parity within each device.
                    np.testing.assert_array_equal(s_gst, s_ggg)
                    np.testing.assert_array_equal(s_cst, s_cgg)
                    self.assertEqual(r_gst, r_ggg)
                    self.assertEqual(r_cst, r_cgg)
                    # Metal vs CPU float32 parity: <= 1e-6 and 0 decision/reason flips.
                    diff = float(np.max(np.abs(s_gst - s_cst)))
                    max_diff = max(max_diff, diff)
                    self.assertLessEqual(diff, 1e-6, f"{regime_name}[{idx}] diff={diff}")
                    self.assertEqual(r_gst, r_cst, f"{regime_name}[{idx}] mismatch")
                self.assertLessEqual(max_diff, 1e-6)

    def test_periodic_metal_cache_clearing_disabled_during_streaming(self) -> None:
        self.assertTrue(mx.metal.is_available())
        with tempfile.TemporaryDirectory() as tmp:
            st_path, _ = write_synthetic_model_pair(tmp)
            dec = PulseDecoder(st_path, weight_loader=load_synthetic_weights)
            dec.detector = FixedFace()
            clean_mat = signal.transform(signal.features(_synthetic_rgb(90, seed=17)))[0].astype(np.float32)

            with patch.object(decoder_mod, "_clear_metal_cache", wraps=decoder_mod._clear_metal_cache) as spy:
                # 60 consecutive rank() calls perform 0 cache clears.
                for _ in range(60):
                    scores = dec.rank(clean_mat)
                    self.assertTrue(np.all(np.isfinite(scores)))
                self.assertEqual(spy.call_count, 0)

                # Full streaming window + overlapping evaluations perform 0 cache clears.
                frames = list(synthetic_frames(90))
                for i in range(640):
                    res = dec.push(frames[i % 600], i / 30.0)
                self.assertEqual(res["bpm"], 90)
                self.assertGreaterEqual(res["reading_id"], 2)
                self.assertEqual(spy.call_count, 0)

                # Explicit stop/reset and teardown reclaim Metal cache.
                dec.reset()
                self.assertEqual(spy.call_count, 1)
                self.assertEqual(_mlx_cache_bytes(), 0)
                dec.close()
                self.assertEqual(spy.call_count, 2)

            # CPU fallback and __new__ instances do not clear Metal cache on reset.
            cpu_dec = PulseDecoder(st_path, weight_loader=load_synthetic_weights, device="cpu")
            uninit = PulseDecoder.__new__(PulseDecoder)
            with patch.object(decoder_mod, "_clear_metal_cache") as spy_cpu:
                cpu_dec.reset()
                uninit.reset()
                self.assertEqual(spy_cpu.call_count, 0)

    def test_non_contiguous_and_negative_stride_slices_normalized_before_mlx(self) -> None:
        clean_mat = signal.transform(signal.features(_synthetic_rgb(90, seed=17)))[0].astype(np.float32)
        dense_w = _dense_signed_weights()

        padded_mat = np.zeros((278, 70), dtype=np.float32)
        padded_mat[::2, ::2] = clean_mat
        strided_mat = padded_mat[::2, ::2]
        reversed_mat = clean_mat[::-1, ::-1]
        fortran_mat = np.asfortranarray(clean_mat)

        padded_w = np.zeros(105, dtype=np.float32)
        padded_w[::3] = dense_w
        strided_w = padded_w[::3]
        reversed_w = dense_w[::-1]

        self.assertFalse(strided_mat.flags["C_CONTIGUOUS"])
        self.assertFalse(reversed_mat.flags["C_CONTIGUOUS"])
        self.assertTrue(any(s < 0 for s in reversed_mat.strides))
        self.assertFalse(fortran_mat.flags["C_CONTIGUOUS"])
        self.assertFalse(strided_w.flags["C_CONTIGUOUS"])
        self.assertTrue(any(s < 0 for s in reversed_w.strides))

        cases = (
            ("strided_2x2_matrix", strided_mat, dense_w),
            ("reversed_matrix", reversed_mat, dense_w),
            ("fortran_matrix", fortran_mat, dense_w),
            ("strided_3x_weights", clean_mat, strided_w),
            ("reversed_weights", clean_mat, reversed_w),
            ("strided_both", strided_mat, strided_w),
        )

        # Enforce MLX 0.33.0+ DLPack contract at the mx.array boundary:
        # every NumPy array passed into mx.array() must be C-contiguous, positive-stride, float32, finite.
        real_mx_array = mx.array

        def strict_mx_array(obj, *args, **kwargs):
            if isinstance(obj, np.ndarray):
                if any(s < 0 for s in obj.strides):
                    raise ValueError("Cannot convert DLPack arrays with negative strides to mlx array.")
                if not obj.flags["C_CONTIGUOUS"]:
                    raise AssertionError("Non-C-contiguous NumPy view passed to mx.array()")
                if obj.dtype != np.float32:
                    raise AssertionError(f"Non-float32 NumPy array passed to mx.array(): {obj.dtype}")
                if not np.all(np.isfinite(obj)):
                    raise AssertionError("Non-finite NumPy array passed to mx.array()")
            return real_mx_array(obj, *args, **kwargs)

        with patch.object(decoder_mod.mx, "array", side_effect=strict_mx_array):
            for device in ("gpu", "cpu"):
                for name, mat_view, w_view in cases:
                    with self.subTest(device=device, case=name):
                        dec_ref = PulseDecoder(
                            None,
                            weight_loader=lambda _, w=np.ascontiguousarray(w_view, dtype=np.float32): w,
                            device=device,
                        )
                        ref_scores = dec_ref.rank(np.ascontiguousarray(mat_view, dtype=np.float32))

                        dec_view = PulseDecoder(
                            None,
                            weight_loader=lambda _, w=w_view: w,
                            device=device,
                        )
                        view_scores = dec_view.rank(mat_view)
                        np.testing.assert_array_equal(view_scores, ref_scores)

    def test_24_nan_inf_adversarial_cases_zero_false_accepts(self) -> None:
        clean_rgb = _synthetic_rgb(90, seed=17)
        clean_data = signal.transform(signal.features(clean_rgb))
        clean_mat = clean_data[0].astype(np.float32)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            can_st, can_gg = write_synthetic_model_pair(root / "can")
            den_st, den_gg = _write_dense_model_pair(root / "den")
            configs = (
                ("canonical_st", can_st, load_synthetic_weights),
                ("canonical_gg", can_gg, load_synthetic_weights),
                ("dense_st", den_st, _load_dense_weights),
                ("dense_gg", den_gg, _load_dense_weights),
            )

            # Control check: confirm the unguarded decision path produces 12/24 raw false accepts.
            raw_false_accepts = 0
            for _, path, loader in configs:
                weights = loader(path)
                tilt = np.clip(signal.BPM / 90.0, 0.4, 1.5).astype(np.float32)
                for _, r_idx, c_idx, bad_val in ADVERSARIAL_NAN_INF_CASES:
                    bad_mat = clean_mat.copy()
                    bad_mat[r_idx, c_idx] = np.float32(bad_val)
                    bad_data = (bad_mat, *clean_data[1:])
                    raw_scores = (bad_mat @ weights) * tilt
                    values = signal.measurements(bad_data, raw_scores)
                    peak = float(raw_scores.max())
                    margin = peak - float(raw_scores[abs(signal.BPM - values[0]) > 10].max())
                    raw_row = signal.decide((values, peak, margin), signal.GATES)
                    if raw_row["bpm"] is not None:
                        raw_false_accepts += 1
            self.assertEqual(raw_false_accepts, 12)

            # Guarded PulseDecoder must achieve 0/24 false accepts on BOTH Metal and CPU fallback.
            for device in ("gpu", "cpu"):
                total = 0
                false_accepts = 0
                for cname, path, loader in configs:
                    dec = PulseDecoder(path, weight_loader=loader, device=device)
                    # Clean baseline must still accept at 90 BPM.
                    clean_row, clean_sc = dec.estimate_from_data(clean_data)
                    self.assertEqual(clean_row["bpm"], 90, f"{device}/{cname} clean failed")
                    self.assertTrue(np.all(np.isfinite(clean_sc)))

                    for iname, r_idx, c_idx, bad_val in ADVERSARIAL_NAN_INF_CASES:
                        total += 1
                        bad_mat = clean_mat.copy()
                        bad_mat[r_idx, c_idx] = np.float32(bad_val)
                        bad_data = (bad_mat, *clean_data[1:])
                        row, scores = dec.estimate_from_data(bad_data)
                        if row["bpm"] is not None:
                            false_accepts += 1
                        self.assertIsNone(row["bpm"], f"{device}/{cname}/{iname} false accept")
                        self.assertIsNone(row["pos_bpm"])
                        self.assertEqual(row["reasons"], ["non_finite_input"])
                        self.assertTrue(np.isfinite(row["quality"]))
                        self.assertFalse(np.all(np.isfinite(scores)))
                self.assertEqual(total, 24)
                self.assertEqual(false_accepts, 0)

    def test_rgb_overflow_score_and_evaluate_json_fail_closed(self) -> None:
        clean_rgb = _synthetic_rgb(90, seed=17)
        clean_data = signal.transform(signal.features(clean_rgb))
        with tempfile.TemporaryDirectory() as tmp:
            st_path, _ = write_synthetic_model_pair(tmp)
            dec = PulseDecoder(st_path, weight_loader=load_synthetic_weights)

            # 1. Direct NaN/+Inf/-Inf in RGB fails closed without RuntimeWarnings.
            with warnings.catch_warnings(record=True) as warned:
                warnings.simplefilter("always")
                for bad_val in (np.nan, np.inf, -np.inf):
                    bad_rgb = clean_rgb.copy()
                    bad_rgb[300, 1, 1] = bad_val
                    row, sc = dec.estimate(bad_rgb)
                    self.assertIsNone(row["bpm"])
                    self.assertEqual(row["reasons"], ["non_finite_input"])
                    self.assertFalse(np.all(np.isfinite(sc)))
            self.assertEqual([w for w in warned if issubclass(w.category, RuntimeWarning)], [])

            # 2. Float64 value finite in f64 but overflowing float32 (> 3.4e38) fails closed.
            f64_overflow = clean_data[0].astype(np.float64).copy()
            f64_overflow[48, 0] = 1e300
            row_ov, sc_ov = dec.estimate_from_data((f64_overflow, *clean_data[1:]))
            self.assertIsNone(row_ov["bpm"])
            self.assertEqual(row_ov["reasons"], ["non_finite_score"])
            self.assertFalse(np.all(np.isfinite(sc_ov)))

            # 3. Finite float32 matrix overflowing float32 dot product fails closed even after CPU fallback.
            f32_overflow = np.full((139, 35), np.float32(3e38), dtype=np.float32)
            row_ov2, sc_ov2 = dec.estimate_from_data((f32_overflow, *clean_data[1:]))
            self.assertIsNone(row_ov2["bpm"])
            self.assertEqual(row_ov2["reasons"], ["non_finite_score"])
            self.assertFalse(np.all(np.isfinite(sc_ov2)))

            # 4. Non-finite diagnostic in auxiliary measurements() fails closed.
            bad_pooled = clean_data[1].copy()
            bad_pooled[90] = np.nan
            bad_diag_data = (clean_data[0], bad_pooled, *clean_data[2:])
            row_diag, _ = dec.estimate_from_data(bad_diag_data)
            self.assertIsNone(row_diag["bpm"])
            self.assertEqual(row_diag["reasons"], ["non_finite_score"])

            # 5. _evaluate() produces strictly JSON-safe payload (allow_nan=False) when estimate fails closed.
            dec2 = PulseDecoder(st_path, weight_loader=load_synthetic_weights, include_signal=True)
            dec2.batch.extend((i / 30.0, clean_rgb[i], set()) for i in range(600))
            with patch.object(
                dec2,
                "estimate",
                return_value=(
                    dict(bpm=None, pos_bpm=None, quality=0.0, reasons=["non_finite_score"]),
                    np.full(len(signal.BPM), np.nan, dtype=np.float32),
                ),
            ):
                dec2._evaluate(0.0)
            self.assertIsNone(dec2.reading["bpm"])
            self.assertEqual(dec2.reading["status"], "non_finite_score")
            self.assertEqual(dec2.reading["scores"], [])
            self.assertEqual(dec2.reading["bpm_axis"], [])
            serialized = json.dumps(dec2.reading, allow_nan=False)
            self.assertNotIn("NaN", serialized)
            self.assertNotIn("Infinity", serialized)

    def test_build_command_wires_mlx_guardrails_and_preserves_v4_gates(self) -> None:
        build_lines = (REPO_ROOT / "mac_app" / "Build.command").read_text(encoding="utf-8").splitlines()
        build_text = "\n".join(build_lines)
        self.assertIn("mac_app.test_mlx_guardrails", build_text)
        self.assertIn("mac_app.test_v4_interactions", build_text)
        self.assertIn("MIRRXOR_REQUIRE_REAL_MODELS=1 MIRRXOR_REAL_MODEL_DIR=.private/macpulse", build_text)
        self.assertIn("mac_app.test_real_model_parity", build_text)
        unit_idx = next(i for i, l in enumerate(build_lines) if "mac_app.test_mlx_guardrails" in l)
        v4_idx = next(i for i, l in enumerate(build_lines) if "mac_app.test_v4_interactions" in l)
        soak_idx = next(i for i, l in enumerate(build_lines) if "mac_app.test_soak" in l)
        parity_idx = next(i for i, l in enumerate(build_lines) if "mac_app.test_real_model_parity" in l)
        self.assertEqual(unit_idx, v4_idx)
        self.assertLess(unit_idx, soak_idx)
        self.assertLess(soak_idx, parity_idx)
        soak_line = build_lines[soak_idx]
        self.assertIn("sandbox-exec", soak_line)
        self.assertIn('-D PRIVATE="$(pwd -P)/.private/macpulse"', soak_line)
        self.assertIn("-f mac_app/offline.sb", soak_line)

        # Production loader still rejects dense-signed fixtures.
        with tempfile.TemporaryDirectory() as tmp:
            den_st, den_gg = _write_dense_model_pair(Path(tmp))
            for cand in (den_st, den_gg):
                with self.assertRaises(ValueError):
                    load_weights(cand)
                with self.assertRaises(ValueError):
                    PulseDecoder(cand)


if __name__ == "__main__":
    unittest.main()
