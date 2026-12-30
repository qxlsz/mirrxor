"""Deterministic unit tests for lag_alignment (disjoint seeds 5000..5009)."""
from __future__ import annotations

import cmath
import math
import unittest

from .alignment import (
    POLICY_SPECS,
    evaluate_policy,
    evaluate_ref_guard,
    hann_mass_integral,
    hann_matched_reference,
)
from .scenarios import (
    SCENARIO_SPECS,
    _causal_boxcar_filter,
    _causal_gamma2_filter,
    generate_trial,
)
from .spectral import (
    FS_HZ,
    FULL_LEN,
    HALF_MASS_DENSITY_ENBW,
    WINDOW_S,
    estimate_camera_window,
    hann_peak_bpm,
    radix2_fft,
)

POLICY_BY_ID = {p.policy_id: p for p in POLICY_SPECS}


class TestSpectralEstimator(unittest.TestCase):
    def test_radix2_fft_matches_exact_dft(self) -> None:
        n = 64
        xs = [math.sin(2.0 * math.pi * 5 * i / n) + 0.4 * math.cos(2.0 * math.pi * 11 * i / n) for i in range(n)]
        fft_out = radix2_fft(xs, n)
        for k in (0, 5, 11, 27, 53):
            dft_k = sum(xs[i] * cmath.exp(-2j * math.pi * k * i / n) for i in range(n))
            self.assertAlmostEqual(abs(fft_out[k] - dft_k), 0.0, places=9)

    def test_hann_dft_tracks_linear_chirp_midpoint_and_half_spread(self) -> None:
        # Pure linear chirp HR(t) = 80 + r*t over 20 s: midpoint is 80 + 10*r, h2 - h1 = 10*r.
        for r in (0.0, 0.20, 0.50, 0.95):
            sig = []
            for i in range(FULL_LEN):
                t = i / FS_HZ
                phi = 2.0 * math.pi / 60.0 * (80.0 * t + 0.5 * r * t * t)
                sig.append(math.sin(phi))
            est = estimate_camera_window(sig, 0.0)
            self.assertTrue(est.spectral_ok)
            self.assertIsNotNone(est.bpm_full)
            self.assertIsNotNone(est.half_delta_bpm)
            expected_mid = 80.0 + 10.0 * r
            self.assertLess(abs(est.bpm_full - expected_mid), 0.15)
            self.assertLess(abs(est.half_delta_bpm - 10.0 * r), 0.35)
            self.assertTrue(est.legacy_half_gate_ok)
            if r <= 0.20:
                self.assertTrue(est.tight_half_gate_ok)
            else:
                self.assertFalse(est.tight_half_gate_ok)

        # At r = 1.50 BPM/s, chirp smearing drops spectral concentration and fails both gates.
        sig_fast = [
            math.sin(2.0 * math.pi / 60.0 * (80.0 * (i / FS_HZ) + 0.5 * 1.50 * (i / FS_HZ) ** 2))
            for i in range(FULL_LEN)
        ]
        est_fast = estimate_camera_window(sig_fast, 0.0)
        self.assertFalse(est_fast.legacy_half_gate_ok)
        self.assertFalse(est_fast.tight_half_gate_ok)

    def test_hann_peak_rejects_flat_signal(self) -> None:
        est = hann_peak_bpm([1.0] * FULL_LEN)
        self.assertFalse(est.valid)
        self.assertIsNone(est.bpm)


class TestWatchFiltersAndQuadrature(unittest.TestCase):
    def test_causal_filters_exact_linear_ramp_lag(self) -> None:
        dt = 0.1
        n = 1200  # 120 s
        slope = 1.0
        xs = [60.0 + slope * (i * dt) for i in range(n)]
        for tau in (4.0, 5.5, 7.0, 8.5, 10.0):
            yg = _causal_gamma2_filter(xs, tau, dt)
            yb = _causal_boxcar_filter(xs, tau, dt)
            # Check well past pre-warm at t = 100 s (idx = 1000).
            idx = 1000
            expected = xs[idx] - slope * tau
            self.assertLess(abs(yg[idx] - expected), 0.02, f"gamma2 lag mismatch at tau={tau}")
            self.assertLess(abs(yb[idx] - expected), 0.02, f"boxcar lag mismatch at tau={tau}")

    def test_hann_mass_integral_and_dropout_detection(self) -> None:
        self.assertAlmostEqual(hann_mass_integral(0.0, 1.0), 1.0, places=12)
        self.assertAlmostEqual(hann_mass_integral(0.0, 0.5), 0.5, places=12)
        self.assertAlmostEqual(hann_mass_integral(0.25, 0.75), 0.5 + 1.0 / math.pi, places=12)

        # Uniform 5 s samples over [0, 20]: 4 samples -> full coverage = 1.0.
        ts = [2.5, 7.5, 12.5, 17.5]
        ys = [70.0 + 0.5 * t for t in ts]
        res = hann_matched_reference(ts, ys, 0.0, 20.0, tau_ref=0.0)
        self.assertTrue(res.ok)
        self.assertAlmostEqual(res.mass_coverage, 1.0, places=6)
        self.assertAlmostEqual(res.bpm, 75.0, places=3)  # exact midpoint HR at t=10 s

        # 12 s middle dropout gap: only 2 samples at edges -> rejected.
        gap_ts = [2.0, 18.0]
        gap_ys = [71.0, 79.0]
        gap_res = hann_matched_reference(gap_ts, gap_ys, 0.0, 20.0, tau_ref=0.0)
        self.assertFalse(gap_res.ok)
        self.assertLess(gap_res.mass_coverage, 0.75)

    def test_hann_matched_cancels_quadratic_curvature(self) -> None:
        # On HR(t) = 100 - 0.125*(t - 10)^2 (peak curvature k = 0.25 BPM/s^2),
        # Hann-weighted continuous expectation is 100 - 0.5 * 0.25 * sigma_Hann^2
        # where sigma_Hann^2 = (1/12 - 1/(2*pi^2)) * 20^2 = 13.0688 s^2 -> ~98.37 BPM.
        ts = [float(t) for t in range(21)]
        ys = [100.0 - 0.125 * (t - 10.0) ** 2 for t in ts]
        res = hann_matched_reference(ts, ys, 0.0, 20.0, tau_ref=0.0)
        self.assertTrue(res.ok)
        expected = 100.0 - 0.125 * (1.0 / 12.0 - 1.0 / (2.0 * math.pi ** 2)) * (WINDOW_S ** 2)
        self.assertLess(abs(res.bpm - expected), 0.15)


class TestPoliciesAndDeterminism(unittest.TestCase):
    def test_centered_burst_caught_by_ref_guard(self) -> None:
        # Calm 70 BPM with a centered 8 s +18 BPM burst at t=30 s (window [20, 40]).
        ts = [float(t) for t in range(0, 61, 5)]
        ys = [70.0 + (18.0 if t == 30 else 0.0) for t in ts]
        guard = evaluate_ref_guard(ts, ys, 20.0, 40.0)
        self.assertFalse(guard.ok)
        self.assertGreater(guard.range_bpm, 6.0)
        self.assertGreater(guard.max_step_bpm, 4.0)

    def test_ecg_preset_zero_lag_and_determinism(self) -> None:
        t1 = generate_trial("ecg_zero_lag_control", 5001, trial_index=0)
        t2 = generate_trial("ecg_zero_lag_control", 5001, trial_index=0)
        self.assertEqual(t1.cam_signal[:50], t2.cam_signal[:50])
        self.assertEqual(t1.ref_bpms, t2.ref_bpms)
        self.assertTrue(t1.is_ecg)

        anchor = t1.anchors[len(t1.anchors) // 2]
        cam_c = estimate_camera_window(t1.cam_signal, float(math.ceil(anchor.time_s)) - WINDOW_S)
        cam_m = estimate_camera_window(t1.cam_signal, float(round(anchor.time_s + 10.0)) - WINDOW_S)

        d1 = evaluate_policy(
            POLICY_BY_ID["P1_causal_legacy"],
            anchor_time=anchor.time_s,
            anchor_bpm=anchor.bpm,
            cam_causal=cam_c,
            cam_mid=cam_m,
            ref_times=t1.ref_times,
            ref_bpms=t1.ref_bpms,
            is_ecg=True,
            tau_bench_cal=0.0,
        )
        d4 = evaluate_policy(
            POLICY_BY_ID["P4_hann_prior7p0_legacy"],
            anchor_time=anchor.time_s,
            anchor_bpm=anchor.bpm,
            cam_causal=cam_c,
            cam_mid=cam_m,
            ref_times=t1.ref_times,
            ref_bpms=t1.ref_bpms,
            is_ecg=True,
            tau_bench_cal=0.0,
        )
        self.assertTrue(d1.accepted and d4.accepted)
        self.assertIsNotNone(d1.error_bpm)
        self.assertIsNotNone(d4.error_bpm)
        self.assertGreater(abs(d1.error_bpm), 5.0)
        self.assertLess(abs(d4.error_bpm), 1.0)

    def test_all_scenarios_generate_nonempty_anchors(self) -> None:
        for idx, spec in enumerate(SCENARIO_SPECS):
            trial = generate_trial(spec.scenario_id, 5000 + (idx % 10), trial_index=idx)
            self.assertGreater(len(trial.anchors), 0, f"No anchors for {spec.scenario_id}")
            self.assertGreater(len(trial.ref_times), 5)

    def test_enbw_half_threshold_recovers_noisy_steady_hrv(self) -> None:
        trial = generate_trial("steady_hrv_noisy", 5002, trial_index=0)
        unscaled_ok = 0
        scaled_ok = 0
        for anchor in trial.anchors:
            t_start = float(round(anchor.time_s + 10.0)) - WINDOW_S
            e_old = estimate_camera_window(trial.cam_signal, t_start)
            e_new = estimate_camera_window(
                trial.cam_signal, t_start, half_mass_density_min=HALF_MASS_DENSITY_ENBW
            )
            unscaled_ok += int(e_old.half_spectral_ok)
            scaled_ok += int(e_new.half_spectral_ok)
        self.assertGreaterEqual(scaled_ok, unscaled_ok)
        self.assertGreaterEqual(scaled_ok, len(trial.anchors) - 1)


if __name__ == "__main__":
    unittest.main()
