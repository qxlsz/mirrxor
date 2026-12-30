#!/usr/bin/env python3
"""Unit tests for mirrxor-browser-v1 clean-room physics, bundle I/O, and fail-closed safety."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["VECLIB_MAXIMUM_THREADS"] = "1"

import numpy as np
import torch

torch.set_num_threads(1)

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from experiments.browser_v1.model_py import (
    BrowserV1Net,
    detect_awb_step,
    estimate_window_py,
    export_browser_bundle,
    load_browser_bundle,
)
from experiments.browser_v1.physics_sim import (
    ALL_SCENARIOS,
    generate_awb_step_trial,
    generate_nan_inf_trial,
    generate_scenario,
)


class BrowserV1Tests(unittest.TestCase):
    def test_zero_bias_flat_invariant(self) -> None:
        model = BrowserV1Net().eval()
        flat = generate_scenario("neg_flat", 22000).rgb
        res = estimate_window_py(model, flat)
        self.assertIsNone(res["bpm"])
        self.assertEqual(res["reason"], "weak_signal")
        self.assertLess(float(np.max(np.abs(res["wave"]))), 1e-10)

    def test_fail_closed_nan_inf_and_awb(self) -> None:
        model = BrowserV1Net().eval()
        for seed in range(22000, 22005):
            nan_rgb = generate_nan_inf_trial(seed)
            res = estimate_window_py(model, nan_rgb)
            self.assertIsNone(res["bpm"])
            self.assertEqual(res["reason"], "non_finite_input")

            awb_rgb = generate_awb_step_trial(seed)
            self.assertTrue(detect_awb_step(awb_rgb))
            res_awb = estimate_window_py(model, awb_rgb)
            self.assertIsNone(res_awb["bpm"])
            self.assertEqual(res_awb["reason"], "awb_step")

    def test_all_scenarios_deterministic_and_finite(self) -> None:
        for sc in ALL_SCENARIOS:
            t1 = generate_scenario(sc, 22001)
            t2 = generate_scenario(sc, 22001)
            self.assertEqual(t1.rgb.shape, (600, 3, 3))
            self.assertTrue(np.all(np.isfinite(t1.rgb)))
            np.testing.assert_array_equal(t1.rgb, t2.rgb)

    def test_export_reload_roundtrip_and_sha_tamper(self) -> None:
        tmp_dir = Path("/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/test_browser_v1_bundle")
        model = BrowserV1Net().eval()
        manifest_path, bin_path, sha = export_browser_bundle(model, tmp_dir)
        self.assertEqual(len(sha), 64)
        self.assertLessEqual(manifest_path.stat().st_size + bin_path.stat().st_size, 500 * 1024)

        reloaded = load_browser_bundle(manifest_path)
        rgb = generate_scenario("pos_clean", 22002).rgb
        r1 = estimate_window_py(model, rgb)
        r2 = estimate_window_py(reloaded, rgb)
        self.assertEqual(r1["bpm"], r2["bpm"])
        np.testing.assert_array_equal(r1["wave"], r2["wave"])

        # Tamper 1 byte -> must fail closed on SHA-256 verification
        orig = bytearray(bin_path.read_bytes())
        orig[0] ^= 0xFF
        bin_path.write_bytes(bytes(orig))
        with self.assertRaises(ValueError):
            load_browser_bundle(manifest_path)


if __name__ == "__main__":
    unittest.main()
