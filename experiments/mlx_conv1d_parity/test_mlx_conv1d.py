"""Deterministic single-threaded unit tests for offline MLX float32 temporal_conv1d parity."""
from __future__ import annotations

import hashlib
import importlib.abc
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

THIS_DIR = Path(__file__).resolve().parent
REPO_ROOT = THIS_DIR.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from experiments.mlx_conv1d_parity.mlx_conv1d import (  # noqa: E402
    EXPECTED_TENSOR_SHAPES,
    EXPECTED_TOTAL_PARAMS,
    EXPECTED_WEIGHTS_BYTES,
    MLX_AVAILABLE,
    WINDOW_SAMPLES,
    MLXTemporalConv1DRunner,
    PurePythonConv1DRunner,
    build_synthetic_weight_bundle,
    create_runner,
    get_runtime_metadata,
    parse_weight_bundle,
)
from experiments.mlx_conv1d_parity.parity_bench import (  # noqa: E402
    _clone_rgb,
    _max_abs_diff,
    _run_node_bridge,
    generate_parity_corpus,
    run_g2_adversarial,
)


class TestMLXConv1DParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.bundle, cls.manifest, cls.bin_bytes = build_synthetic_weight_bundle()
        cls.corpus = generate_parity_corpus()
        cls.pulse_rgb = cls.corpus[0]["rgb"]
        cls.awb_rgb = [c for c in cls.corpus if c["category"] == "awb_step"][0]["rgb"]
        cls.noise_rgb = [c for c in cls.corpus if c["category"] == "noise"][0]["rgb"]

    def test_01_synthetic_bundle_matches_2db8a77_layout(self) -> None:
        self.assertEqual(self.bundle.total_params, EXPECTED_TOTAL_PARAMS)
        self.assertEqual(len(self.bin_bytes), EXPECTED_WEIGHTS_BYTES)
        self.assertEqual(len(self.bundle.tensors), len(EXPECTED_TENSOR_SHAPES))
        for name, expected_shape in EXPECTED_TENSOR_SHAPES.items():
            shape, vals = self.bundle.tensors[name]
            self.assertEqual(shape, expected_shape)
            self.assertEqual(len(vals), expected_shape[0] * expected_shape[1] * expected_shape[2])

    def test_02_manifest_sha256_mismatch_rejected(self) -> None:
        bad = json.loads(json.dumps(self.manifest))
        bad["weights_sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            parse_weight_bundle(bad, self.bin_bytes)

    def test_03_manifest_float16_and_bfloat16_rejected(self) -> None:
        for bad_dt in ("float16", "bfloat16", "float64", "int8"):
            bad = json.loads(json.dumps(self.manifest))
            bad["tensors"]["c1.weight"]["dtype"] = bad_dt
            with self.assertRaisesRegex(ValueError, "Float32 lock"):
                parse_weight_bundle(bad, self.bin_bytes)

    def test_04_corrupted_weights_nan_inf_zero_subnormal_rejected(self) -> None:
        # NaN
        ba = bytearray(self.bin_bytes)
        struct.pack_into("<f", ba, 0, float("nan"))
        m = json.loads(json.dumps(self.manifest))
        m["weights_sha256"] = hashlib.sha256(bytes(ba)).hexdigest()
        with self.assertRaisesRegex(ValueError, "Non-finite"):
            parse_weight_bundle(m, bytes(ba))

        # +Inf and -Inf
        for val in (float("inf"), float("-inf")):
            ba = bytearray(self.bin_bytes)
            struct.pack_into("<f", ba, 4, val)
            m = json.loads(json.dumps(self.manifest))
            m["weights_sha256"] = hashlib.sha256(bytes(ba)).hexdigest()
            with self.assertRaisesRegex(ValueError, "Non-finite"):
                parse_weight_bundle(m, bytes(ba))

        # Subnormal float32 bit pattern (0x00000001)
        ba = bytearray(self.bin_bytes)
        struct.pack_into("<I", ba, 12, 0x00000001)
        m = json.loads(json.dumps(self.manifest))
        m["weights_sha256"] = hashlib.sha256(bytes(ba)).hexdigest()
        with self.assertRaisesRegex(ValueError, "Subnormal"):
            parse_weight_bundle(m, bytes(ba))

        # All-zero tensor
        spec = self.manifest["tensors"]["c7.weight"]
        ba = bytearray(self.bin_bytes)
        ba[spec["byteOffset"] : spec["byteOffset"] + spec["byteLength"]] = b"\x00" * spec["byteLength"]
        m = json.loads(json.dumps(self.manifest))
        m["weights_sha256"] = hashlib.sha256(bytes(ba)).hexdigest()
        with self.assertRaisesRegex(ValueError, "All-zero"):
            parse_weight_bundle(m, bytes(ba))

    def test_05_runtime_dtype_lock_rejects_float16_and_bfloat16(self) -> None:
        for bad_dt in ("float16", "bfloat16"):
            with self.assertRaisesRegex(ValueError, "Float32 lock"):
                create_runner(self.bundle, backend="auto", dtype=bad_dt)
            with self.assertRaisesRegex(ValueError, "Float32 lock"):
                PurePythonConv1DRunner(self.bundle, dtype=bad_dt)
        if MLX_AVAILABLE:
            import mlx.core as mx  # type: ignore

            runner = MLXTemporalConv1DRunner(self.bundle, device="auto")
            for bad_mx in (mx.float16, mx.bfloat16):
                with self.assertRaisesRegex(ValueError, "Float32 lock"):
                    MLXTemporalConv1DRunner(self.bundle, device="auto", dtype=bad_mx)
                with self.assertRaisesRegex(ValueError, "Float32 lock"):
                    runner.estimate(self.pulse_rgb, dtype=bad_mx)

    def test_06_rgb_bounds_nan_inf_subnormal_allzero_fail_closed(self) -> None:
        runner = create_runner(self.bundle, backend="auto")

        # Negative RGB
        neg = _clone_rgb(self.pulse_rgb)
        neg[10][1][1] = -0.001
        r = runner.estimate(neg)
        self.assertIsNone(r["bpm"])
        self.assertEqual(r["reason"], "out_of_bounds_input")

        # > 255 RGB
        over = _clone_rgb(self.pulse_rgb)
        over[20][2][0] = 255.1
        r = runner.estimate(over)
        self.assertIsNone(r["bpm"])
        self.assertEqual(r["reason"], "out_of_bounds_input")

        # NaN & Inf
        for bad_val in (float("nan"), float("inf"), float("-inf")):
            corrupt = _clone_rgb(self.pulse_rgb)
            corrupt[30][0][2] = bad_val
            r = runner.estimate(corrupt)
            self.assertIsNone(r["bpm"])
            self.assertEqual(r["reason"], "non_finite_input")

        # Subnormal positive
        sub = _clone_rgb(self.pulse_rgb)
        sub[40][1][0] = 1e-40
        r = runner.estimate(sub)
        self.assertIsNone(r["bpm"])
        self.assertEqual(r["reason"], "subnormal_input")

        # All-zero RGB
        zeros = [[[0.0, 0.0, 0.0] for _ in range(3)] for _ in range(WINDOW_SAMPLES)]
        r = runner.estimate(zeros)
        self.assertIsNone(r["bpm"])
        self.assertEqual(r["reason"], "all_zero_input")

    def test_07_wrong_shape_and_non_numeric_inputs_fail_closed(self) -> None:
        runner = create_runner(self.bundle, backend="auto")
        for bad, expected in (
            (self.pulse_rgb[:599], "invalid_shape"),
            ([[[100.0, 100.0] for _ in range(3)] for _ in range(WINDOW_SAMPLES)], "invalid_shape"),
            (None, "invalid_input_type"),
            ("not_an_array", "invalid_input_type"),
        ):
            r = runner.estimate(bad)
            self.assertIsNone(r["bpm"])
            self.assertFalse(r["accepted"])
            self.assertEqual(r["reason"], expected)

    def test_08_awb_step_rejected_identically(self) -> None:
        py_r = PurePythonConv1DRunner(self.bundle).estimate(self.awb_rgb)
        auto_r = create_runner(self.bundle, backend="auto").estimate(self.awb_rgb)
        self.assertIsNone(py_r["bpm"])
        self.assertEqual(py_r["reason"], "awb_step")
        self.assertEqual(auto_r["reason"], "awb_step")
        self.assertIsNone(auto_r["bpm"])

    def test_09_pulse_accepted_and_noise_rejected(self) -> None:
        runner = create_runner(self.bundle, backend="auto")
        pos = runner.estimate(self.pulse_rgb)
        neg = runner.estimate(self.noise_rgb)
        self.assertTrue(pos["accepted"])
        self.assertIsNotNone(pos["bpm"])
        self.assertLessEqual(abs(pos["bpm"] - 60), 2)
        self.assertFalse(neg["accepted"])
        self.assertIsNone(neg["bpm"])

    def test_10_mlx_gpu_vs_mlx_cpu_vs_pure_python_parity(self) -> None:
        if not MLX_AVAILABLE:
            self.skipTest("MLX not installed in this Python interpreter")
        py_runner = PurePythonConv1DRunner(self.bundle)
        gpu_runner = MLXTemporalConv1DRunner(self.bundle, device="gpu")
        cpu_runner = MLXTemporalConv1DRunner(self.bundle, device="cpu")
        sample_cases = [self.corpus[0], self.corpus[15], self.corpus[45], self.corpus[70], self.corpus[95], self.corpus[110]]
        for c in sample_cases:
            r_py = py_runner.estimate(c["rgb"])
            r_gpu = gpu_runner.estimate(c["rgb"])
            r_cpu = cpu_runner.estimate(c["rgb"])
            self.assertEqual((r_py["accepted"], r_py["bpm"], r_py["reason"]), (r_gpu["accepted"], r_gpu["bpm"], r_gpu["reason"]))
            self.assertEqual((r_cpu["accepted"], r_cpu["bpm"], r_cpu["reason"]), (r_gpu["accepted"], r_gpu["bpm"], r_gpu["reason"]))
            if r_py["wave"] is not None:
                self.assertLessEqual(_max_abs_diff(r_py["wave"], r_gpu["wave"]), 1e-5)
                self.assertLessEqual(_max_abs_diff(r_cpu["wave"], r_gpu["wave"]), 1e-5)

    def test_11_three_way_parity_including_node_model_runtime(self) -> None:
        subset = [self.corpus[0], self.corpus[10], self.corpus[25], self.corpus[42], self.corpus[66], self.corpus[92], self.corpus[108]]
        tmp_root = os.environ.get("TMPDIR")
        if tmp_root:
            Path(tmp_root).mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="mlx_conv1d_ut_", dir=tmp_root) as td:
            td_path = Path(td)
            mp = td_path / "manifest.json"
            bp = td_path / "weights.bin"
            mp.write_text(json.dumps(self.manifest), encoding="utf-8")
            bp.write_bytes(self.bin_bytes)
            node_out = _run_node_bridge(mp, subset, td_path)

        node_by_id = {r["id"]: r for r in node_out["results"]}
        py_runner = PurePythonConv1DRunner(self.bundle)
        auto_runner = create_runner(self.bundle, backend="auto")
        for c in subset:
            r_py = py_runner.estimate(c["rgb"])
            r_auto = auto_runner.estimate(c["rgb"])
            r_node = node_by_id[c["id"]]
            self.assertEqual((r_py["accepted"], r_py["bpm"], r_py["reason"]), (r_node["accepted"], r_node["bpm"], r_node["reason"]))
            self.assertEqual((r_auto["accepted"], r_auto["bpm"], r_auto["reason"]), (r_node["accepted"], r_node["bpm"], r_node["reason"]))
            if r_py["wave"] is not None:
                self.assertLessEqual(_max_abs_diff(r_py["wave"], r_node["wave"]), 1e-5)
                self.assertLessEqual(_max_abs_diff(r_auto["wave"], r_node["wave"]), 1e-5)

    def test_12_full_30_case_adversarial_suite_zero_poisoned_state(self) -> None:
        report = run_g2_adversarial(self.bundle, self.manifest, self.bin_bytes, self.pulse_rgb)
        self.assertGreaterEqual(report["total_cases"], 25)
        self.assertTrue(report["pass"], msg=f"Adversarial failures: {[c for c in report['cases'] if not c['pass']]}")
        self.assertTrue(report["all_canary_zero_drift"])

    def test_13_zero_dependency_pure_python_fallback_when_mlx_absent(self) -> None:
        tmp_root = os.environ.get("TMPDIR")
        if tmp_root:
            Path(tmp_root).mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="mlx_conv1d_g4_", dir=tmp_root) as td:
            cp = Path(td) / "canary.json"
            cp.write_text(json.dumps(self.pulse_rgb), encoding="utf-8")
            script = f"""
import importlib.abc, json, sys
class _Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        if fullname.split('.')[0] in ('mlx', 'numpy'):
            raise ImportError('blocked')
        return None
sys.meta_path.insert(0, _Block())
sys.path.insert(0, {str(REPO_ROOT)!r})
from experiments.mlx_conv1d_parity.mlx_conv1d import build_synthetic_weight_bundle, create_runner, get_runtime_metadata
meta = get_runtime_metadata()
b, _, _ = build_synthetic_weight_bundle()
r = create_runner(b, backend='auto')
res = r.estimate(json.load(open({str(cp)!r}, encoding='utf-8')))
print(json.dumps({{'meta': meta, 'info': r.info(), 'bpm': res['bpm'], 'accepted': res['accepted'], 'wave': res['wave']}}))
"""
            proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True)
            out = json.loads(proc.stdout)
        self.assertFalse(out["meta"]["mlx_available"])
        self.assertFalse(out["info"]["mlx_available"])
        self.assertEqual(out["info"]["backend"], "pure_python_float32")
        self.assertTrue(out["accepted"])
        ref = create_runner(self.bundle, backend="auto").estimate(self.pulse_rgb)
        self.assertEqual(out["bpm"], ref["bpm"])
        self.assertLessEqual(_max_abs_diff(out["wave"], ref["wave"]), 1e-5)

    def test_14_mlx_metal_error_triggers_cpu_fallback_without_crash(self) -> None:
        if not MLX_AVAILABLE:
            self.skipTest("MLX not installed")
        runner = MLXTemporalConv1DRunner(self.bundle, device="gpu")
        orig_forward = runner._forward_on_device
        calls = {"gpu": 0, "cpu": 0}

        import mlx.core as mx  # type: ignore

        def _injected(x_host, dev):
            if dev == mx.gpu:
                calls["gpu"] += 1
                raise RuntimeError("simulated Metal kernel fault")
            calls["cpu"] += 1
            return orig_forward(x_host, dev)

        runner._forward_on_device = _injected  # type: ignore[method-assign]
        res = runner.estimate(self.pulse_rgb)
        self.assertTrue(res["accepted"])
        self.assertTrue(runner.fallback_used)
        self.assertEqual(runner.backend, "mlx_cpu_float32")
        self.assertIn("metal_forward_error", runner.fallback_reason or "")
        self.assertEqual(calls["gpu"], 1)
        self.assertEqual(calls["cpu"], 1)

    def test_15_repeated_identical_windows_zero_drift(self) -> None:
        runner = create_runner(self.bundle, backend="auto")
        first = runner.estimate(self.pulse_rgb)
        self.assertIsNotNone(first["wave"])
        for _ in range(25):
            cur = runner.estimate(self.pulse_rgb)
            self.assertEqual(cur["bpm"], first["bpm"])
            self.assertEqual(_max_abs_diff(first["wave"], cur["wave"]), 0.0)

    def test_16_runtime_metadata_schema(self) -> None:
        meta = get_runtime_metadata()
        self.assertEqual(meta["locked_dtype"], "float32")
        self.assertIn(meta["default_backend"], ("mlx_metal_float32", "mlx_cpu_float32", "pure_python_float32"))
        self.assertIsInstance(meta["mlx_available"], bool)


if __name__ == "__main__":
    unittest.main()
