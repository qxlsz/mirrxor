"""Offline unit tests for smoothed log-channel-ratio AWB step guards.

Verifies mathematical invariants (ramp cancellation, sliding median/trimmed mean,
VFR-safe MAD noise estimation, multi-ROI coherence, single-ROI glitch immunity,
edge-margin detection, NMS distinct peak counting), determinism, read-only
isolation from mac_app/ and macpulse/, and key benchmark properties.

Run forward and reverse:
    <venv>/bin/python -m unittest experiments.vfr_colorspace.test_awb_guards
"""
from __future__ import annotations

import ast
from pathlib import Path
import unittest

import numpy as np

from macpulse import features as mac_features
from macpulse.fixtures import synthetic_ranker_weights
from .awb_benchmark import evaluate_awb_guards
from .awb_guards import (
    ALL_AWB_GUARD_PIPELINES,
    AWB_GUARD_PIPELINES,
    AWB_GUARD_V2_PIPELINES,
    _agreeing_step_series,
    _coherent_hit_scores,
    _coherent_quorum_triggered,
    _count_distinct_peaks,
    _ramp_cancelled_step,
    _ramp_cancelled_step_3d,
    _sliding_box_mean,
    _sliding_median,
    _sliding_trimmed_mean,
    detect_awb_coherent_v2_dual,
    detect_awb_coherent_v2_single,
    detect_awb_dual_scale_box,
    detect_awb_hunting_tiered,
    detect_awb_median_short,
    detect_awb_multi_roi_coherent,
    detect_awb_trimmed_ramp,
    preprocess_awb_window,
    robust_noise_std,
    run_awb_pipeline,
)
from .awb_streams import (
    AWB_STRESS_SCENARIOS,
    build_awb_benchmark_dataset,
    generate_awb_window,
)
from .boundary_probes import generate_boundary_window
from .preprocessing import balanced_multichannel_weights

EXPERIMENT_DIR = Path(__file__).resolve().parent


class AwbGuardMathInvariantTests(unittest.TestCase):
    def test_ramp_cancellation_is_exact_zero_on_linear_ramp_and_preserves_step(self) -> None:
        t = np.arange(600, dtype=np.float64)
        # Arbitrary steep linear ramp across all 3 ROIs.
        ramp = np.column_stack([0.004 * t, 0.004 * t, 0.004 * t])
        for w in (6, 7, 15, 18):
            excess = _ramp_cancelled_step(_sliding_box_mean(ramp, w), w)
            np.testing.assert_allclose(excess, 0.0, atol=1e-12)

        # Pure step of height +0.08 at sample 300: excess must preserve full height.
        step = np.where(t >= 300, 0.08, 0.0)[:, None] * np.ones((1, 3))
        for w in (6, 7, 15, 18):
            excess = _ramp_cancelled_step(_sliding_box_mean(step, w), w)
            self.assertAlmostEqual(float(excess.max()), 0.08, places=10)

    def test_ramp_cancellation_never_amplifies_white_noise(self) -> None:
        rng = np.random.default_rng(123)
        noise = rng.normal(0.0, 0.02, size=(600, 3))
        for w in (6, 15):
            stat = _sliding_box_mean(noise, w)
            center = stat[w:] - stat[:-w]
            excess = _ramp_cancelled_step(stat, w)
            self.assertTrue(np.all(np.abs(excess) <= np.abs(center) + 1e-12))

    def test_sliding_median_and_trimmed_mean_reject_single_frame_impulse(self) -> None:
        arr = np.zeros((100, 3), dtype=np.float64)
        arr[50, :] = 10.0  # Single-sample impulse spike
        med = _sliding_median(arr, 7)
        trim = _sliding_trimmed_mean(arr, 7, trim=1)
        np.testing.assert_allclose(med, 0.0, atol=1e-12)
        np.testing.assert_allclose(trim, 0.0, atol=1e-12)

    def test_robust_noise_std_recovers_white_noise_even_with_steps_and_vfr(self) -> None:
        rng = np.random.default_rng(7)
        true_sigma = 0.015
        y = rng.normal(0.0, true_sigma, size=(600, 3))
        # Inject 20 periodic step jumps (10x sigma) — MAD must stay near true_sigma.
        sq = np.where((np.arange(600) // 15) % 2 == 0, 0.15, -0.15)
        y_hunt = y + sq[:, None]
        est_clean = robust_noise_std(y)
        est_hunt = robust_noise_std(y_hunt)
        self.assertTrue(np.all((est_clean > 0.011) & (est_clean < 0.020)))
        self.assertTrue(np.all((est_hunt > 0.011) & (est_hunt < 0.025)))

        # VFR 18 fps linearly interpolated onto 30 Hz: lag-2 MAD prevents deflation.
        t_18 = np.arange(0, 365) / 18.0
        y_18 = rng.normal(0.0, true_sigma, size=(len(t_18), 3))
        grid = np.arange(600) / 30.0
        y_vfr = np.column_stack([np.interp(grid, t_18, y_18[:, k]) for k in range(3)])
        est_vfr = robust_noise_std(y_vfr)
        self.assertTrue(np.all(est_vfr > 0.010))

    def test_agreeing_step_series_enforces_sign_and_roi_quorum(self) -> None:
        diffs = np.array(
            [
                [0.10, 0.00, 0.00],  # 1 ROI only
                [0.10, 0.05, -0.02],  # 2 ROIs positive
                [-0.08, -0.04, -0.06],  # 3 ROIs negative
                [0.09, -0.09, 0.00],  # opposite signs, no quorum
            ],
            dtype=np.float64,
        )
        np.testing.assert_allclose(_agreeing_step_series(diffs, 2), [0.0, 0.05, 0.06, 0.0])
        np.testing.assert_allclose(_agreeing_step_series(diffs, 3), [0.0, 0.0, 0.04, 0.0])

    def test_distinct_peak_counter_merges_single_step_and_counts_hunting(self) -> None:
        single = np.zeros(600, dtype=np.float64)
        single[298:303] = [1.2, 2.0, 3.1, 2.2, 1.1]
        self.assertEqual(_count_distinct_peaks(single, min_sep=8), 1)

        hunting = np.zeros(600, dtype=np.float64)
        for idx in range(30, 570, 15):
            hunting[idx] = 2.5
        self.assertEqual(_count_distinct_peaks(hunting, min_sep=8), 36)


class AwbGuardBehaviorTests(unittest.TestCase):
    def test_all_smoothed_guards_ignore_single_roi_glitch_and_clean_pulse(self) -> None:
        clean = generate_awb_window("control_clean_30fps", 84, 0)
        glitch = generate_awb_window("single_roi_glitch_clean", 84, 0)
        for pipe in AWB_GUARD_PIPELINES:
            r_clean = run_awb_pipeline(pipe, clean.times, clean.colors)
            r_glitch = run_awb_pipeline(pipe, glitch.times, glitch.colors)
            self.assertEqual(r_clean["bpm"], 84, f"{pipe} failed clean control")
            self.assertFalse(r_clean["awb_triggered"], f"{pipe} false-triggered on clean")
            self.assertFalse(r_glitch["awb_triggered"], f"{pipe} triggered on single-ROI glitch")

    def test_smoothed_guards_catch_edge_step_and_ramped_hunting(self) -> None:
        edge = generate_awb_window("single_awb_edge_margin", 96, 1)
        ramped = generate_awb_window("hunt_nopulse_ramped", 72, 2)
        for fn in (
            detect_awb_median_short,
            detect_awb_trimmed_ramp,
            detect_awb_dual_scale_box,
            detect_awb_multi_roi_coherent,
        ):
            p_edge = preprocess_awb_window("mac_linear", edge.times, edge.colors)
            assert p_edge.rgb is not None
            trig_edge, _ = fn(p_edge.rgb)
            self.assertTrue(trig_edge, f"{fn.__name__} missed edge step")

        for fn in (
            detect_awb_median_short,
            detect_awb_trimmed_ramp,
            detect_awb_dual_scale_box,
            detect_awb_multi_roi_coherent,
            detect_awb_hunting_tiered,
        ):
            p_ramp = preprocess_awb_window("mac_linear", ramped.times, ramped.colors)
            assert p_ramp.rgb is not None
            trig_ramp, _ = fn(p_ramp.rgb)
            self.assertTrue(trig_ramp, f"{fn.__name__} missed ramped periodic AWB hunting")

    def test_mac_linear_matches_macpulse_resample_and_isolation_holds(self) -> None:
        win = generate_awb_window("vfr_plus_awb_step_pulse", 84, 0)
        flags: set[str] = set()
        expected = mac_features.resample(win.times, win.colors, flags, duration=20.0)
        got = preprocess_awb_window("mac_linear", win.times, win.colors)
        assert expected is not None and got.rgb is not None
        np.testing.assert_array_equal(got.rgb, expected)

        forbidden = {"cv2", "PySide6", "ctypes", "urllib", "http", "socket", "subprocess", "mac_app"}
        for py_file in sorted(EXPERIMENT_DIR.glob("*.py")):
            tree = ast.parse(py_file.read_text(), filename=str(py_file))
            imported: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.update(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.add(node.module.split(".")[0])
            self.assertEqual(imported & forbidden, set(), f"{py_file.name}: {imported & forbidden}")

    def test_awb_stress_dataset_is_deterministic_and_order_independent(self) -> None:
        self.assertEqual(len(AWB_STRESS_SCENARIOS), 20)
        fwd = build_awb_benchmark_dataset(
            scenarios=AWB_STRESS_SCENARIOS[:5], hr_grid=(60, 114), seeds_per_hr=2
        )
        rev = build_awb_benchmark_dataset(
            scenarios=AWB_STRESS_SCENARIOS[:5][::-1], hr_grid=(60, 114), seeds_per_hr=2
        )
        fwd_map = {(w.scenario, w.true_bpm, w.seed): w for w in fwd}
        rev_map = {(w.scenario, w.true_bpm, w.seed): w for w in rev}
        self.assertEqual(set(fwd_map), set(rev_map))
        for k in fwd_map:
            np.testing.assert_array_equal(fwd_map[k].times, rev_map[k].times)
            np.testing.assert_array_equal(fwd_map[k].colors, rev_map[k].colors)

    def test_mini_awb_benchmark_runs_cleanly_on_both_rankers(self) -> None:
        mini = build_awb_benchmark_dataset(
            scenarios=(
                "control_clean_30fps",
                "hunt_nopulse_b4_fast",
                "noise_clean_sigma_065",
                "flush_slow_perfusion",
            ),
            hr_grid=(72, 96),
            seeds_per_hr=2,
        )
        prim = evaluate_awb_guards(
            mini, weights=synthetic_ranker_weights(), measure_timing=False
        )
        sec = evaluate_awb_guards(
            mini,
            pipelines=("mac_linear", "awb_multi_roi_coherent", "awb_hunting_tiered"),
            weights=balanced_multichannel_weights(),
            measure_timing=False,
        )
        for p in ("awb_median_short", "awb_trimmed_ramp", "awb_dual_scale_box", "awb_multi_roi_coherent", "awb_hunting_tiered"):
            self.assertEqual(prim[p]["scenarios"]["hunt_nopulse_b4_fast"]["false_accept_rate"], 0.0)
            self.assertEqual(prim[p]["scenarios"]["control_clean_30fps"]["within_5_uncond"], 1.0)
        self.assertEqual(sec["awb_multi_roi_coherent"]["scenarios"]["hunt_nopulse_b4_fast"]["false_accept_rate"], 0.0)
        self.assertEqual(sec["awb_hunting_tiered"]["scenarios"]["hunt_nopulse_b4_fast"]["false_accept_rate"], 0.0)

    def test_v2_branchless_quorum_matches_reference_scoring_exactly(self) -> None:
        rng = np.random.default_rng(2026)
        abs_limits = np.array([0.022, 0.022, 0.035, 0.035], dtype=np.float64)
        for _ in range(40):
            step = rng.normal(0.0, 0.014, size=(120, 4, 3))
            sigma_step = rng.uniform(0.002, 0.008, size=(4, 3))
            fast_hit = _coherent_quorum_triggered(step, sigma_step, abs_limits, 3.8, 4.6)
            ref_hit = any(
                bool(
                    np.any(
                        _coherent_hit_scores(
                            step[:, c, :], sigma_step[c, :], float(abs_limits[c]), 3.8, 4.6
                        )[0]
                        > 0.0
                    )
                )
                for c in range(4)
            )
            self.assertEqual(fast_hit, ref_hit)

    def test_v2_3d_ramp_cancellation_matches_2d_exact_values(self) -> None:
        rng = np.random.default_rng(77)
        arr = rng.normal(0.0, 0.05, size=(600, 4, 3))
        for w in (6, 7, 10):
            cs = np.vstack([np.zeros((1, 4, 3)), np.cumsum(arr, axis=0)])
            m3 = (cs[w:] - cs[:-w]) / float(w)
            s3 = _ramp_cancelled_step_3d(m3, w)
            for c in range(4):
                s2 = _ramp_cancelled_step(_sliding_box_mean(arr[:, c, :], w), w)
                np.testing.assert_allclose(s3[:, c, :], s2, atol=1e-12)

    def test_v2_candidates_close_item394_b4_without_b1_or_high_noise_false_triggers(self) -> None:
        for pipe in ("awb_coherent_v2_dual", "awb_coherent_v2_single"):
            # Item 394 b4 periodic hunting: 0/60 FAR (all 60 rejected by awb_step).
            b4_wins = [
                generate_boundary_window("b4_neg_awb_hunting_roi_drift", bpm, s)
                for bpm in (60, 72, 84, 96, 114, 138)
                for s in range(10)
            ]
            b4_rows = [run_awb_pipeline(pipe, w.times, w.colors) for w in b4_wins]
            self.assertEqual(sum(r["bpm"] is not None for r in b4_rows), 0)
            self.assertEqual(sum(r["awb_triggered"] for r in b4_rows), 60)

            # Item 394 b1 low-SNR VFR (sigma=0.65): 0/60 false awb_step triggers.
            b1_wins = [
                generate_boundary_window("b1_low_snr_vfr_18_30", bpm, s)
                for bpm in (60, 72, 84, 96, 114, 138)
                for s in range(10)
            ]
            b1_rows = [run_awb_pipeline(pipe, w.times, w.colors) for w in b1_wins]
            self.assertEqual(sum(r["awb_triggered"] for r in b1_rows), 0)

            # Extreme sigma=1.50 white noise and fast ambient ramp: 0 false triggers on sample batch.
            for sc in ("noise_clean_sigma_100", "noise_clean_sigma_150", "flush_fast_ambient_ramp", "single_roi_glitch_clean"):
                for bpm in (60, 84, 114):
                    w = generate_awb_window(sc, bpm, 0)
                    r = run_awb_pipeline(pipe, w.times, w.colors)
                    self.assertFalse(r["awb_triggered"], f"{pipe} false-triggered on {sc} bpm={bpm}")


if __name__ == "__main__":
    unittest.main()
