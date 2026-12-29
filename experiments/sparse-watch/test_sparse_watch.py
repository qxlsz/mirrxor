"""Unit tests for sparse Apple Watch alignment and hypothetical synthetic benchmark."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from align import (  # noqa: E402
    WatchSample,
    align_linear_interp_wallclock,
    align_nearest_wallclock,
    align_support_gated_window,
    estimate_bench_lag_xcorr,
    fit_affine_clock,
    score_windows,
    verify_midpoint_residual,
)
from simulate import run_benchmark  # noqa: E402


class TestSparseWatchAlignment(unittest.TestCase):
    def test_affine_clock_fit_and_midpoint_audit(self) -> None:
        slope = 1.0 + 50e-6
        offset = 2.5
        outer = [(t, offset + slope * t) for t in (5.0, 6.0, 290.0, 292.0)]
        mid_good = [(150.0, offset + slope * 150.0 + 0.020)]
        mid_bad = [(150.0, offset + slope * 150.0 + 0.250)]

        fit = fit_affine_clock(outer)
        self.assertAlmostEqual(fit.offset_s, offset, places=6)
        self.assertAlmostEqual(fit.drift_ppm, 50.0, places=3)

        audit_ok = verify_midpoint_residual(fit, mid_good, max_residual_ms=100.0)
        self.assertTrue(audit_ok.passed)
        self.assertAlmostEqual(audit_ok.max_residual_ms, 20.0, places=2)

        audit_fail = verify_midpoint_residual(fit, mid_bad, max_residual_ms=100.0)
        self.assertFalse(audit_fail.passed)
        self.assertGreater(audit_fail.max_residual_ms, 200.0)

    def test_unverified_clock_causes_full_abstention(self) -> None:
        fit = fit_affine_clock([(0.0, 0.0), (100.0, 100.0)])
        bad_audit = verify_midpoint_residual(fit, [(50.0, 50.5)], max_residual_ms=100.0)
        samples = [WatchSample(t, 70.0) for t in range(0, 60, 5)]
        ests = align_support_gated_window(samples, [(0.0, 30.0)], fit, bad_audit)
        self.assertIsNone(ests[0].bpm)
        self.assertIn("clock_unverified", ests[0].reasons)

    def test_gap_and_out_of_range_rejection(self) -> None:
        fit = fit_affine_clock([(0.0, 0.0), (100.0, 100.0)])
        ok_audit = verify_midpoint_residual(fit, [(50.0, 50.0)], max_residual_ms=100.0)
        samples = [
            WatchSample(2.0, 72.0),
            WatchSample(4.0, 72.0),
            WatchSample(20.0, 72.0),
            WatchSample(25.0, 72.0),
            WatchSample(28.0, 250.0),  # out of optical 30-210 BPM range
        ]
        ests = align_support_gated_window(
            samples,
            [(0.0, 30.0)],
            fit,
            ok_audit,
            min_samples=4,
            max_gap_s=10.0,
        )
        self.assertIsNone(ests[0].bpm)
        self.assertIn("internal_gap", ests[0].reasons)

    def test_trapezoid_weighting_resists_clustered_bursts(self) -> None:
        fit = fit_affine_clock([(0.0, 0.0), (100.0, 100.0)])
        ok_audit = verify_midpoint_residual(fit, [(50.0, 50.0)], max_residual_ms=100.0)
        samples = [
            WatchSample(2.0, 62.0),
            WatchSample(2.2, 62.2),
            WatchSample(2.4, 62.4),
            WatchSample(2.6, 62.6),
            WatchSample(10.0, 70.0),
            WatchSample(19.0, 79.0),
            WatchSample(28.0, 88.0),
        ]
        ests = align_support_gated_window(samples, [(0.0, 30.0)], fit, ok_audit, max_gap_s=10.0)
        self.assertIsNotNone(ests[0].bpm)
        self.assertAlmostEqual(ests[0].bpm, 75.0, places=3)

    def test_bench_lag_recovery_and_hypothetical_benchmark_invariants(self) -> None:
        res = run_benchmark()
        self.assertTrue(res["hypothetical_simulation"])
        self.assertFalse(res["empirical_hardware_validation"])

        bench = res["bench_characterization"]
        self.assertTrue(bench["midpoint_passed"])
        # Hypothetical 16 s causal smoothing window -> effective lag ~8.0 s
        self.assertGreaterEqual(bench["frozen_bench_lag_s"], 7.0)
        self.assertLessEqual(bench["frozen_bench_lag_s"], 9.5)

        # 1. Hypothetical sparse cadence: support-gated MUST abstain on all 30 s windows;
        # naive wall-clock baselines fabricate high-error labels across multi-minute gaps.
        sparse = res["scenarios"]["hypothetical_sparse_cadence"]
        self.assertEqual(sparse["proposed_support_gated"]["accepted"], 0)
        self.assertEqual(sparse["baseline_nearest_wallclock"]["accepted"], 10)
        self.assertGreater(sparse["baseline_nearest_wallclock"]["mae_bpm"], 10.0)
        self.assertGreater(sparse["baseline_linear_interp_wallclock"]["accepted"], 0)
        self.assertGreater(sparse["baseline_linear_interp_wallclock"]["mae_bpm"], 5.0)

        # 2. Hypothetical dense recovery: affine + frozen bench lag cuts MAE sharply vs naive wall-clock
        rec = res["scenarios"]["hypothetical_dense_recovery"]
        self.assertEqual(rec["proposed_support_gated"]["accepted"], 10)
        self.assertLess(
            rec["proposed_support_gated"]["mae_bpm"],
            rec["baseline_nearest_wallclock"]["mae_bpm"] - 2.0,
        )
        self.assertLess(
            rec["proposed_support_gated"]["mae_bpm"],
            rec["baseline_linear_interp_wallclock"]["mae_bpm"] - 1.0,
        )
        self.assertLess(rec["proposed_support_gated"]["mae_bpm"], 0.8)

        # 3. Hypothetical typing dropouts: rejects windows with 14-16 s dropout gaps instead of bridging
        typ = res["scenarios"]["hypothetical_dense_typing_gaps"]
        self.assertLess(typ["proposed_support_gated"]["accepted"], 10)
        self.assertGreaterEqual(typ["proposed_support_gated"]["accepted"], 7)
        self.assertIn("internal_gap", typ["proposed_reject_reasons"])
        self.assertLess(
            typ["proposed_support_gated"]["mae_bpm"],
            typ["baseline_linear_interp_wallclock"]["mae_bpm"],
        )

        # 4. Hypothetical dynamic lag stress test: frozen lag cannot eliminate mid-session drift
        dyn = res["scenarios"]["hypothetical_dynamic_lag_stress"]
        self.assertGreater(
            dyn["proposed_support_gated"]["mae_bpm"],
            rec["proposed_support_gated"]["mae_bpm"] + 1.0,
        )

    def test_estimate_bench_lag_exact_shift(self) -> None:
        ecg = [60.0 + 0.3 * t for t in range(200)]
        fit = fit_affine_clock([(0.0, 0.0), (200.0, 200.0)])
        samples = [WatchSample(float(t), ecg[t - 7]) for t in range(10, 195, 5)]
        lag_s, mae = estimate_bench_lag_xcorr(samples, fit, ecg)
        self.assertAlmostEqual(lag_s, 7.0, places=2)
        self.assertLess(mae, 0.05)

    def test_score_windows_all_abstain(self) -> None:
        fit = fit_affine_clock([(0.0, 0.0), (100.0, 100.0)])
        ok_audit = verify_midpoint_residual(fit, [(50.0, 50.0)])
        ests = align_support_gated_window([], [(0.0, 30.0), (30.0, 60.0)], fit, ok_audit)
        scored = score_windows(ests, [70.0, 72.0])
        self.assertEqual(scored["accepted"], 0)
        self.assertIsNone(scored["mae_bpm"])
        self.assertIsNone(align_nearest_wallclock([], [(0.0, 30.0)])[0].bpm)
        self.assertIsNone(align_linear_interp_wallclock([], [(0.0, 30.0)])[0].bpm)


if __name__ == "__main__":
    unittest.main()
