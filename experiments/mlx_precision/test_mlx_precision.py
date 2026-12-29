"""Offline regression suite for MLX precision parity, adversarial safety, and stability.

Run forward and reverse offline:
    python -m unittest experiments.mlx_precision.test_mlx_precision
    python -m unittest experiments.mlx_precision.test_mlx_precision macpulse.test_fixtures
    python -m unittest macpulse.test_fixtures experiments.mlx_precision.test_mlx_precision

Uses synthetic weights and inputs only; never touches cameras, network, or private weights.
"""
from __future__ import annotations

import gc
import hashlib
from pathlib import Path
import struct
import tempfile
import unittest

import mlx.core as mx
import numpy as np

from macpulse import features as signal
from macpulse.decoder import PulseDecoder
from macpulse.fixtures import (
    SYNTHETIC_GGUF_SHA,
    SYNTHETIC_RANKER_SHA,
    SYNTHETIC_SAFETENSORS_SHA,
    load_synthetic_weights,
)
from macpulse.verify import FixedFace, synthetic_frames
from macpulse.weights import RANKER_SHA, SOURCE_SHA, load_weights
from . import fixtures, protocol, runner


class ProtocolLockTests(unittest.TestCase):
    """Verify the locked protocol specification is complete and deterministic."""

    def test_protocol_sha_and_matrix_completeness(self) -> None:
        self.assertEqual(protocol.protocol_sha256(), protocol.protocol_sha256())
        backend_ids = {b["id"] for b in protocol.BACKENDS}
        self.assertEqual(
            backend_ids,
            {"cpu_float32", "metal_float32", "metal_float16", "metal_bfloat16"},
        )
        self.assertEqual(set(protocol.MODEL_FORMATS), {"safetensors", "gguf"})
        self.assertEqual(set(protocol.WEIGHT_REGIMES), {"canonical_fixture", "dense_signed"})
        self.assertEqual({p["id"] for p in protocol.CACHE_POLICIES}, {"none", "periodic_250"})
        self.assertGreaterEqual(protocol.N_LONG_RUN_EVALS, 2000)
        self.assertEqual(len(protocol.ADVERSARIAL_CATEGORIES), 5)
        self.assertEqual(len(protocol.HYPOTHESES), 4)


class SyntheticFixtureIsolationTests(unittest.TestCase):
    """Verify dense signed fixtures are valid, deterministic, and isolated from production."""

    def test_dense_containers_deterministic_aligned_and_disjoint(self) -> None:
        st_bytes = fixtures.build_dense_safetensors()
        gg_bytes = fixtures.build_dense_gguf()
        self.assertEqual(st_bytes, fixtures.build_dense_safetensors())
        self.assertEqual(gg_bytes, fixtures.build_dense_gguf())
        self.assertEqual(hashlib.sha256(st_bytes).hexdigest(), fixtures.DENSE_SAFETENSORS_SHA)
        self.assertEqual(hashlib.sha256(gg_bytes).hexdigest(), fixtures.DENSE_GGUF_SHA)

        # Disjoint from production and canonical CI fixture hashes.
        self.assertNotIn(fixtures.DENSE_RANKER_SHA, (RANKER_SHA, SYNTHETIC_RANKER_SHA))
        self.assertNotIn(fixtures.DENSE_SAFETENSORS_SHA, (SOURCE_SHA, SYNTHETIC_SAFETENSORS_SHA))
        self.assertNotEqual(fixtures.DENSE_GGUF_SHA, SYNTHETIC_GGUF_SHA)

        # Canonical GGUF v3 header alignment and magic check.
        header = fixtures.dense_gguf_header()
        self.assertEqual(len(header) % 32, 0)
        magic, version, n_tensors, n_kv = struct.unpack_from("<4sIQQ", gg_bytes, 0)
        self.assertEqual((magic, version, n_tensors, n_kv), (b"GGUF", 3, 1, 3))
        self.assertEqual(len(gg_bytes), len(header) + 35 * 4)

        # Dense weights have all 35 entries non-zero with mixed signs.
        w = fixtures.dense_signed_ranker_weights()
        self.assertEqual(w.shape, (35,))
        self.assertEqual(w.dtype, np.float32)
        self.assertTrue(np.all(w != 0.0))
        self.assertGreater(int(np.sum(w > 0)), 5)
        self.assertGreater(int(np.sum(w < 0)), 5)

    def test_production_loader_rejects_dense_fixtures_and_tampering_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            st_path, gg_path = fixtures.write_dense_model_pair(root)
            np.testing.assert_array_equal(
                fixtures.load_dense_weights(st_path),
                fixtures.load_dense_weights(gg_path),
            )
            # Rename to production filenames; production loader must still reject them.
            spoof_st = root / "model.safetensors"
            spoof_gg = root / "model.gguf"
            spoof_st.write_bytes(st_path.read_bytes())
            spoof_gg.write_bytes(gg_path.read_bytes())
            for cand in (st_path, gg_path, spoof_st, spoof_gg):
                with self.assertRaises(ValueError):
                    load_weights(cand)
                with self.assertRaises(ValueError):
                    PulseDecoder(cand)
                with self.assertRaises(ValueError):
                    load_synthetic_weights(cand)

            # Bit-flip tampering must fail dense loader.
            for src in (st_path, gg_path):
                blob = bytearray(src.read_bytes())
                blob[-1] ^= 0x01
                bad = root / f"bad{src.suffix}"
                bad.write_bytes(blob)
                with self.assertRaises(ValueError):
                    fixtures.load_dense_weights(bad)


class NumericalParityRegressionTests(unittest.TestCase):
    """Verify Metal float32 parity and reduced-precision sensitivity across both formats."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.assertTrue_metal = mx.metal.is_available()
        # Compact deterministic subset of the locked corpus covering all 5 slices.
        compact_spec = {
            "physiological_bpms": (60, 72, 90, 120, 150),
            "seeds_per_bpm": 3,
            "out_of_band_bpms": (36, 186),
            "seeds_per_oob": 2,
            "control_kinds": ("flat", "white", "shared"),
            "seeds_per_control": 2,
            "near_tie_windows": 15,
            "gate_boundary_windows": 15,
            "total_windows": 55,
        }
        cls.corpus = fixtures.build_parity_corpus(compact_spec)
        cls.parity = runner.run_parity_suite(cls.corpus)

    def test_metal_float32_passes_all_parity_thresholds_and_matches_live_decoder(self) -> None:
        self.assertTrue(self.assertTrue_metal)
        for regime in protocol.WEIGHT_REGIMES:
            reg_res = self.parity["regimes"][regime]
            # Exact bitwise parity with unmodified PulseDecoder.estimate() for both formats.
            self.assertEqual(reg_res["live_pulse_decoder_max_diff"]["safetensors"], 0.0)
            self.assertEqual(reg_res["live_pulse_decoder_max_diff"]["gguf"], 0.0)

            m32 = reg_res["backends"]["metal_float32"]
            self.assertTrue(m32["passed_production_thresholds"], (regime, m32))
            self.assertLessEqual(m32["max_abs_score_diff"], protocol.PARITY_THRESHOLDS.max_abs_score_diff)
            self.assertEqual(m32["max_bpm_drift"], 0.0)
            self.assertEqual(m32["top1_rank_flip_rate"], 0.0)
            self.assertEqual(m32["abstention_agreement"], 1.0)
            self.assertEqual(m32["reason_agreement"], 1.0)
            self.assertEqual(m32["format_max_abs_diff"], 0.0)

    def test_reduced_precision_drift_is_detected_on_dense_signed_regime(self) -> None:
        dense = self.parity["regimes"]["dense_signed"]["backends"]
        # Both float16 and bfloat16 exceed float32 parity threshold on dense 35-element ranker.
        self.assertGreater(
            dense["metal_float16"]["max_abs_score_diff"],
            protocol.PARITY_THRESHOLDS.max_abs_score_diff,
        )
        self.assertGreater(
            dense["metal_bfloat16"]["max_abs_score_diff"],
            protocol.PARITY_THRESHOLDS.reduced_precision_fail_score_diff,
        )
        self.assertFalse(dense["metal_float16"]["passed_production_thresholds"])
        self.assertFalse(dense["metal_bfloat16"]["passed_production_thresholds"])
        # Within every backend, .safetensors and .gguf stay bitwise identical.
        for bid in ("cpu_float32", "metal_float32", "metal_float16", "metal_bfloat16"):
            self.assertEqual(dense[bid]["format_max_abs_diff"], 0.0)


class AdversarialNumericalSafetyTests(unittest.TestCase):
    """Verify all 5 adversarial numerical input categories across all 4 backends."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.adv = runner.run_adversarial_suite()

    def test_near_zero_and_flat_inputs_abstain_without_non_finite_scores(self) -> None:
        flat = self.adv["near_zero_flat"]
        for fmt in protocol.MODEL_FORMATS:
            self.assertEqual(flat["stream_flat_frozen"][fmt]["status"], "frozen")
            self.assertTrue(flat["stream_flat_frozen"][fmt]["abstained"])
        for vname, per_b in flat["rgb_variants"].items():
            for bid, cell in per_b.items():
                self.assertTrue(cell["abstained"], (vname, bid, cell))
                self.assertTrue(cell["all_finite"], (vname, bid, cell))

    def test_saturated_frames_abstain_and_fp16_overflows_high_gain_while_fp32_stays_finite(self) -> None:
        sat = self.adv["saturated_high_gain"]
        for vname in ("clipped_255", "clipped_0", "saturated_255_clipped_pulse"):
            for bid, cell in sat["saturated_rgb"][vname].items():
                self.assertTrue(cell["abstained"], (vname, bid, cell))
                self.assertTrue(cell["all_finite"], (vname, bid, cell))

        # High-gain matrix > 65,504 overflows float16 while float32 & bfloat16 remain finite.
        scale_7e4 = sat["high_gain_matrices"]["scale_7e+04"]
        self.assertTrue(scale_7e4["cpu_float32"]["all_finite"])
        self.assertTrue(scale_7e4["metal_float32"]["all_finite"])
        self.assertLessEqual(
            scale_7e4["metal_float32"]["max_rel_err_vs_ref"],
            protocol.ADVERSARIAL_THRESHOLDS.high_gain_fp32_rtol,
        )
        self.assertTrue(scale_7e4["metal_bfloat16"]["all_finite"])
        self.assertFalse(scale_7e4["metal_float16"]["all_finite"])
        self.assertTrue(scale_7e4["metal_float16"]["guarded_abstained_on_overflow"])
        self.assertGreater(
            scale_7e4["metal_float16"]["inf_count"] + scale_7e4["metal_float16"]["nan_count"],
            0,
        )

    def test_subnormal_inputs_stay_finite_bounded_latency_and_expose_fp16_underflow(self) -> None:
        sub = self.adv["subnormal_denormal"]
        for lname, per_b in sub["levels"].items():
            for bid, cell in per_b.items():
                self.assertTrue(cell["all_finite"], (lname, bid, cell))
        # float16 flushes 1e-8 completely to zero while float32 keeps non-zero outputs.
        self.assertEqual(sub["levels"]["fp16_underflow_1e-8"]["metal_float16"]["zero_fraction"], 1.0)
        self.assertLess(sub["levels"]["fp16_underflow_1e-8"]["metal_float32"]["zero_fraction"], 0.1)
        self.assertLess(sub["levels"]["fp16_underflow_1e-8"]["cpu_float32"]["zero_fraction"], 0.1)
        for bid, lat in sub["latency_slowdown"].items():
            self.assertTrue(lat["passed"], (bid, lat))

    def test_nan_inf_injection_rgb_rejection_and_finite_guardrail(self) -> None:
        nan_res = self.adv["nan_inf_injection"]
        for inj in ("nan", "pos_inf", "neg_inf"):
            self.assertTrue(nan_res["rgb_resample_injection"][inj]["burst_rejected_none"])
            self.assertTrue(nan_res["rgb_resample_injection"][inj]["single_frame_interpolated_finite"])

        # Finite guardrail must reject 100% of matrix NaN/Inf injections across all 4 backends.
        for inj_name, per_b in nan_res["matrix_injection_raw_vs_guarded"].items():
            for bid, cell in per_b.items():
                self.assertTrue(cell["guarded_abstained"], (inj_name, bid, cell))
                self.assertIsNone(cell["guarded_bpm"])
                self.assertIn("non_finite", cell["guarded_reasons"][0])

        # Verify raw unguarded path actually leaks a false accept on NaN/+Inf at peak (proving guardrail need).
        raw_false_accepts = sum(
            1
            for per_b in nan_res["matrix_injection_raw_vs_guarded"].values()
            for cell in per_b.values()
            if not cell["raw_abstained"]
        )
        self.assertGreater(raw_false_accepts, 0)

    def test_non_contiguous_slices_match_contiguous_and_negative_stride_guardrail(self) -> None:
        nc = self.adv["non_contiguous_slices"]
        for view_name, per_b in nc.items():
            for bid, cell in per_b.items():
                # Guarded np.ascontiguousarray path must always match bit-for-bit.
                self.assertTrue(cell["guarded_bitwise_equal"], (view_name, bid, cell))
                self.assertEqual(cell["guarded_max_abs_diff"], 0.0)
                if view_name == "reversed_matrix":
                    # Raw MLX DLPack import rejects negative-stride NumPy views with ValueError.
                    self.assertFalse(cell["raw_passed"])
                    self.assertIn("ValueError", cell["raw_error"] or "")
                elif view_name == "fortran_matrix":
                    # Fortran-order view may change BLAS/Metal GEMV accumulation order by <= 1e-6.
                    self.assertIsNone(cell["raw_error"])
                    self.assertLessEqual(cell["raw_max_abs_diff"], 1e-6)
                else:
                    # Positive-stride views match bit-for-bit even unguarded.
                    self.assertTrue(cell["raw_bitwise_equal"], (view_name, bid, cell))
                    self.assertEqual(cell["raw_max_abs_diff"], 0.0)


class LongRunSequentialStabilityTests(unittest.TestCase):
    """Verify 2,000+ consecutive evaluations stay memory-flat and latency-bounded."""

    def test_2000_eval_metal_and_cpu_stability_both_cache_policies_and_formats(self) -> None:
        bank = fixtures.build_long_run_feature_bank(16)
        res = runner.run_long_run_suite(
            bank,
            n_evals=2000,
            warmup_evals=100,
            checkpoint_step=500,
            formats=("safetensors", "gguf"),
        )
        for fmt in ("safetensors", "gguf"):
            for bid in ("cpu_float32", "metal_float32", "metal_float16", "metal_bfloat16"):
                for pol in ("none", "periodic_250"):
                    run = res["runs"][f"{bid}__{fmt}__{pol}"]
                    # Assert machine-independent memory and numerical stability invariants.
                    self.assertEqual(run["non_finite_count"], 0)
                    self.assertEqual(run["temporal_drift_max_diff"], 0.0)
                    self.assertEqual(run["memory"]["active_drift_bytes"], 0)
                    self.assertLessEqual(
                        run["memory"]["cache_drift_bytes"],
                        protocol.STABILITY_THRESHOLDS.max_cache_memory_drift_bytes,
                    )
                    self.assertLessEqual(
                        run["memory"]["at_end"]["peak_bytes"],
                        protocol.STABILITY_THRESHOLDS.max_peak_memory_bytes,
                    )
                    self.assertLessEqual(
                        run["memory"]["after_del"]["active_bytes"],
                        protocol.STABILITY_THRESHOLDS.max_post_del_active_bytes,
                    )
                    self.assertEqual(run["memory"]["after_clear"]["cache_bytes"], 0)
                    self.assertLessEqual(
                        run["latency_ms"]["steady_p50"],
                        protocol.STABILITY_THRESHOLDS.max_p50_ms,
                    )

            # Live unmodified PulseDecoder over 2,000 evals stays completely flat.
            live = res["live_pulse_decoder_canonical_2400"][fmt]
            self.assertEqual(live["active_drift_bytes"], 0)
            self.assertLessEqual(
                live["cache_drift_bytes"],
                protocol.STABILITY_THRESHOLDS.max_cache_memory_drift_bytes,
            )
            self.assertEqual(live["after_clear_cache_bytes"], 0)

        gc.collect()
        runner.clear_mlx_cache()


if __name__ == "__main__":
    unittest.main()
