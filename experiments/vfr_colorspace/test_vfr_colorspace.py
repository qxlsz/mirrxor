"""Offline unit tests for experiments/vfr_colorspace.

Verifies mathematical invariants, PCHIP monotonicity & SciPy parity (if installed),
BT.601/BT.709 matrix invertibility, gap-aware abstention, AWB step detection,
read-only macpulse/mac_app isolation, deterministic stream generation, and
key benchmark directional assertions. Zero external downloads, no cameras, no
participant files.

Run forward and reverse:
    <venv>/bin/python -m unittest experiments.vfr_colorspace.test_vfr_colorspace
"""
from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
import unittest

import numpy as np

from macpulse import features as mac_features
from macpulse.fixtures import synthetic_ranker_weights
from .benchmark import evaluate_all
from .boundary_probes import BOUNDARY_SCENARIOS, generate_boundary_window
from .preprocessing import (
    BT601_RGB_TO_YCBCR,
    BT601_YCBCR_TO_RGB,
    BT709_RGB_TO_YCBCR,
    BT709_YCBCR_TO_RGB,
    CANDIDATE_PIPELINES,
    GRID,
    apply_colorspace_mismatch,
    balanced_multichannel_weights,
    check_gap_budget,
    detect_awb_step,
    normalize_static_color,
    pchip_interp_matrix,
    preprocess_window,
    run_pipeline,
    score_resampled_rgb,
)
from .streams import (
    ALL_SCENARIOS,
    HR_GRID,
    build_benchmark_dataset,
    generate_window,
)

EXPERIMENT_DIR = Path(__file__).resolve().parent


class ColorMatrixTests(unittest.TestCase):
    def test_itu_matrices_are_exact_inverses_and_preserve_achromatic_gray(self) -> None:
        np.testing.assert_allclose(BT601_YCBCR_TO_RGB @ BT601_RGB_TO_YCBCR, np.eye(3), atol=1e-12)
        np.testing.assert_allclose(BT709_YCBCR_TO_RGB @ BT709_RGB_TO_YCBCR, np.eye(3), atol=1e-12)
        gray = np.array([[[128.0, 128.0, 128.0]]])
        np.testing.assert_allclose(apply_colorspace_mismatch(gray, "bt709", "bt601"), gray, atol=1e-10)
        np.testing.assert_allclose(apply_colorspace_mismatch(gray, "bt601", "bt709"), gray, atol=1e-10)

    def test_matched_standard_is_identity_and_mismatch_shifts_chromatic_skin(self) -> None:
        skin = np.array([[[165.0, 122.0, 95.0]]])
        np.testing.assert_allclose(apply_colorspace_mismatch(skin, "bt709", "bt709"), skin, atol=1e-10)
        np.testing.assert_allclose(apply_colorspace_mismatch(skin, "bt601", "bt601"), skin, atol=1e-10)
        shifted = apply_colorspace_mismatch(skin, "bt709", "bt601")
        # BT.709->BT.601 alters G/R/B chromaticity noticeably (> 2 intensity counts).
        self.assertGreater(float(np.abs(shifted - skin).max()), 2.0)

    def test_limited_to_full_range_mismatch_compresses_dynamic_range(self) -> None:
        skin = np.array([[[165.0, 122.0, 95.0]], [[185.0, 142.0, 115.0]]])
        out = apply_colorspace_mismatch(
            skin, "bt601", "bt601", encode_limited=True, decode_limited=False
        )
        # Difference of 20 in luma shrinks by 219/255 (~17.18).
        self.assertAlmostEqual(float(out[1, 0, 1] - out[0, 0, 1]), 20.0 * 219.0 / 255.0, places=3)


class PchipInterpolationTests(unittest.TestCase):
    def test_pchip_is_monotone_and_overshoot_free_on_step_function(self) -> None:
        x_obs = np.linspace(0.0, 20.0, 400)
        step = np.where(x_obs >= 10.0, 180.0, 120.0)[:, None]
        y_out = pchip_interp_matrix(GRID, x_obs, step)
        self.assertGreaterEqual(float(y_out.min()), 120.0 - 1e-12)
        self.assertLessEqual(float(y_out.max()), 180.0 + 1e-12)
        self.assertTrue(np.all(np.diff(y_out[:, 0]) >= -1e-12))

    def test_pchip_exact_on_smooth_sine_and_rejects_invalid_inputs(self) -> None:
        x_obs = np.linspace(0.0, 20.0, 400)  # 20 Hz
        y_obs = np.column_stack([np.sin(2 * np.pi * 1.5 * x_obs), np.cos(2 * np.pi * 1.5 * x_obs)])
        y_hat = pchip_interp_matrix(GRID, x_obs, y_obs)
        y_true = np.column_stack([np.sin(2 * np.pi * 1.5 * GRID), np.cos(2 * np.pi * 1.5 * GRID)])
        # At 20 Hz for 1.5 Hz sine, PCHIP flattens discrete extrema by ~1-cos(pi*f/fs) ≈ 0.028
        # while still substantially beating piecewise linear interpolation on RMS error.
        lin_hat = np.column_stack([np.interp(GRID, x_obs, y_obs[:, k]) for k in range(2)])
        pchip_rms = float(np.sqrt(np.mean((y_hat - y_true) ** 2)))
        lin_rms = float(np.sqrt(np.mean((lin_hat - y_true) ** 2)))
        self.assertLess(float(np.abs(y_hat - y_true).max()), 0.035)
        self.assertLess(pchip_rms, lin_rms)
        with self.assertRaises(ValueError):
            pchip_interp_matrix(GRID, np.array([1.0]), np.ones((1, 1)))
        with self.assertRaises(ValueError):
            pchip_interp_matrix(GRID, np.array([0.0, 0.5, 0.5, 1.0]), np.ones((4, 1)))

    @unittest.skipIf(importlib.util.find_spec("scipy") is None, "scipy not installed")
    def test_pchip_matches_scipy_pchip_interpolator(self) -> None:
        from scipy.interpolate import PchipInterpolator

        rng = np.random.default_rng(42)
        x_obs = np.cumsum(rng.uniform(0.025, 0.060, size=120))
        x_obs -= x_obs[0]
        y_obs = rng.normal(120.0, 5.0, size=(120, 9))
        xq = np.linspace(x_obs[0], x_obs[-1], 250)
        ours = pchip_interp_matrix(xq, x_obs, y_obs)
        ref = PchipInterpolator(x_obs, y_obs, axis=0)(xq)
        np.testing.assert_allclose(ours, ref, atol=1e-9, rtol=1e-9)


class GapAndAwbGuardTests(unittest.TestCase):
    def test_gap_budget_accepts_steady_18fps_and_rejects_multi_burst_drops(self) -> None:
        t_18fps = np.arange(0, 360) / 18.0
        rejected, diag = check_gap_budget(t_18fps, duration=20.0)
        self.assertFalse(rejected)
        self.assertLess(diag["max_gap_s"], 0.07)
        self.assertEqual(diag["burst_count"], 0.0)

        # Single 400 ms drop (> 0.35 s limit) -> rejected.
        t_base = np.arange(0, 600) / 30.0
        t_drop1 = t_base[~((t_base > 8.0) & (t_base < 8.40))]
        rejected1, diag1 = check_gap_budget(t_drop1, duration=20.0)
        self.assertTrue(rejected1)
        self.assertGreater(diag1["max_gap_s"], 0.35)

        # Three 250 ms drops (each <= 0.35 s, but burst_count == 3 > 2) -> rejected.
        keep = np.ones(len(t_base), dtype=bool)
        for s in (4.0, 10.0, 15.0):
            keep &= ~((t_base > s) & (t_base < s + 0.25))
        rejected3, diag3 = check_gap_budget(t_base[keep], duration=20.0)
        self.assertTrue(rejected3)
        self.assertEqual(diag3["burst_count"], 3.0)

    def test_awb_step_detector_passes_clean_pulse_and_catches_abrupt_step(self) -> None:
        clean = generate_window("control_30fps", 84, 0)
        prep = preprocess_window("mac_linear", clean.times, clean.colors)
        self.assertIsNotNone(prep.rgb)
        triggered, diag = detect_awb_step(prep.rgb)
        self.assertFalse(triggered)
        self.assertLess(diag["max_ratio_step"], 0.005)

        # Inject a 4% R/B AWB step mid-window (well below macpulse's p95 color_jump!).
        stepped = prep.rgb.copy()
        stepped[300:, :, 0] *= 1.04
        stepped[300:, :, 2] *= 0.96
        triggered_step, diag_step = detect_awb_step(stepped)
        self.assertTrue(triggered_step)
        self.assertGreater(diag_step["max_ratio_step"], 0.03)

        # Single-ROI glitch should NOT trigger (min_agreeing_rois = 2).
        single_roi = prep.rgb.copy()
        single_roi[300:, 0, 0] *= 1.05
        triggered_single, _ = detect_awb_step(single_roi)
        self.assertFalse(triggered_single)

    def test_awb_detector_catches_margin_step_near_window_edge(self) -> None:
        clean = generate_window("control_30fps", 72, 1)
        prep = preprocess_window("mac_linear", clean.times, clean.colors)
        assert prep.rgb is not None
        edge_step = prep.rgb.copy()
        edge_step[590:, :, 0] *= 1.06  # Within last 0.33 s margin
        triggered, diag = detect_awb_step(edge_step)
        self.assertTrue(triggered)
        self.assertGreater(diag["max_instant_ratio_step"], 0.025)

    def test_static_color_normalization_aligns_channel_means(self) -> None:
        win = generate_window("color_bt709_to_bt601", 96, 2)
        prep = preprocess_window("mac_linear", win.times, win.colors)
        assert prep.rgb is not None
        normed = normalize_static_color(prep.rgb)
        np.testing.assert_allclose(normed.mean(axis=(0, 1)), [165.0, 122.0, 95.0], atol=1e-6)


class ReadOnlyContractAndDeterminismTests(unittest.TestCase):
    def test_mac_linear_matches_macpulse_resample_exactly(self) -> None:
        win = generate_window("vfr_drift_18_30", 84, 3)
        flags: set[str] = set()
        expected = mac_features.resample(win.times, win.colors, flags, duration=20.0)
        got = preprocess_window("mac_linear", win.times, win.colors)
        self.assertIsNotNone(expected)
        self.assertIsNotNone(got.rgb)
        np.testing.assert_array_equal(got.rgb, expected)

    def test_stream_generation_is_order_independent_and_deterministic(self) -> None:
        a = generate_window("device_composite_usb_iphone", 114, 7)
        b = generate_window("device_composite_usb_iphone", 114, 7)
        np.testing.assert_array_equal(a.times, b.times)
        np.testing.assert_array_equal(a.colors, b.colors)
        np.testing.assert_array_equal(a.uniform_colors, b.uniform_colors)

        # Forward vs reverse scenario ordering produces identical datasets.
        fwd = build_benchmark_dataset(scenarios=ALL_SCENARIOS[:4], hr_grid=(72, 96), seeds_per_hr=2)
        rev = build_benchmark_dataset(scenarios=ALL_SCENARIOS[:4][::-1], hr_grid=(72, 96), seeds_per_hr=2)
        fwd_map = {(w.scenario, w.true_bpm, w.seed): w for w in fwd}
        rev_map = {(w.scenario, w.true_bpm, w.seed): w for w in rev}
        self.assertEqual(set(fwd_map), set(rev_map))
        for key in fwd_map:
            np.testing.assert_array_equal(fwd_map[key].colors, rev_map[key].colors)

    def test_experiment_modules_never_import_camera_network_or_production_mutators(self) -> None:
        forbidden = {"cv2", "PySide6", "ctypes", "urllib", "http", "socket", "subprocess", "mac_app"}
        for py_file in sorted(EXPERIMENT_DIR.glob("*.py")):
            tree = ast.parse(py_file.read_text(), filename=str(py_file))
            imported: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.update(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.add(node.module.split(".")[0])
            self.assertEqual(
                imported & forbidden,
                set(),
                f"{py_file.name} imported disallowed module(s): {imported & forbidden}",
            )


class EndToEndBenchmarkBehaviorTests(unittest.TestCase):
    def test_uniform_index_fails_on_20fps_while_monotonic_resampling_recovers(self) -> None:
        wins = [generate_window("vfr_low_steady_20", bpm, 0) for bpm in (60, 72, 96)]
        for w in wins:
            u = run_pipeline("uniform_index", w.times, w.colors, uniform_colors=w.uniform_colors)
            m = run_pipeline("mac_linear", w.times, w.colors, uniform_colors=w.uniform_colors)
            g = run_pipeline("awb_guard_linear", w.times, w.colors, uniform_colors=w.uniform_colors)
            self.assertIsNotNone(m["bpm"])
            self.assertIsNotNone(g["bpm"])
            self.assertLessEqual(abs(m["bpm"] - w.true_bpm), 2)
            self.assertLessEqual(abs(g["bpm"] - w.true_bpm), 2)
            if u["bpm"] is not None:
                self.assertGreater(abs(u["bpm"] - w.true_bpm), 20)

    def test_awb_guard_rejects_severe_awb_and_burst_drops_while_preserving_control(self) -> None:
        ctrl = generate_window("control_30fps", 84, 0)
        res_ctrl = run_pipeline("awb_guard_linear", ctrl.times, ctrl.colors)
        self.assertEqual(res_ctrl["bpm"], 84)

        awb = generate_window("awb_step_severe", 84, 0)
        res_awb = run_pipeline("awb_guard_linear", awb.times, awb.colors)
        self.assertIsNone(res_awb["bpm"])
        self.assertEqual(res_awb["reasons"], ["awb_step"])

        burst = generate_window("burst_drop_severe_600_800ms", 84, 0)
        res_burst = run_pipeline("awb_guard_linear", burst.times, burst.colors)
        self.assertIsNone(res_burst["bpm"])
        self.assertEqual(res_burst["reasons"], ["burst_gap"])

    def test_mini_benchmark_runs_cleanly_for_both_rankers(self) -> None:
        mini = build_benchmark_dataset(
            scenarios=("control_30fps", "vfr_drift_18_30", "awb_step_severe", "neg_awb_step_noise"),
            hr_grid=(72, 96),
            seeds_per_hr=2,
        )
        out_primary = evaluate_all(
            mini,
            pipelines=CANDIDATE_PIPELINES,
            weights=synthetic_ranker_weights(),
            measure_timing=False,
        )
        out_secondary = evaluate_all(
            mini,
            pipelines=("mac_linear", "awb_guard_linear"),
            weights=balanced_multichannel_weights(),
            measure_timing=False,
        )
        for pipe in CANDIDATE_PIPELINES:
            self.assertEqual(out_primary[pipe]["scenarios"]["control_30fps"]["within_5_uncond"], 1.0)
        self.assertEqual(
            out_primary["awb_guard_linear"]["scenarios"]["neg_awb_step_noise"]["false_accept_rate"],
            0.0,
        )
        self.assertEqual(
            out_secondary["awb_guard_linear"]["scenarios"]["neg_awb_step_noise"]["false_accept_rate"],
            0.0,
        )

    def test_boundary_awb_hunting_guard_eliminates_false_accepts(self) -> None:
        wins = [generate_boundary_window("b4_neg_awb_hunting_roi_drift", bpm, s) for bpm in HR_GRID for s in range(10)]
        mac_accepted = sum(
            run_pipeline("mac_linear", w.times, w.colors)["bpm"] is not None for w in wins
        )
        guard_accepted = sum(
            run_pipeline("awb_guard_linear", w.times, w.colors)["bpm"] is not None for w in wins
        )
        # Documented boundary hole: mac_linear has nonzero FAR on periodic AWB hunting + ROI drift.
        self.assertGreater(mac_accepted, 0)
        # Log-channel-ratio AWB guard closes it completely.
        self.assertEqual(guard_accepted, 0)

    def test_boundary_generators_are_deterministic_and_cover_all_scenarios(self) -> None:
        for sc in BOUNDARY_SCENARIOS:
            a = generate_boundary_window(sc, 84, 0)
            b = generate_boundary_window(sc, 84, 0)
            np.testing.assert_array_equal(a.times, b.times)
            np.testing.assert_array_equal(a.colors, b.colors)
            self.assertGreaterEqual(len(a.uniform_colors), 600)


if __name__ == "__main__":
    unittest.main()
