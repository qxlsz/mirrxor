"""Pure-stdlib unit tests verifying aliasing math, KSF decay, rolling shutter, and Rules V1-V4."""

from __future__ import annotations

import json
import math
import unittest

from .dsp import GRID, TWO_PI, SpectralBasis, pos_trace, sinc
from .simulator import (
    KSF_TAU_S,
    N_RS_ROWS,
    PatchHygieneSample,
    Y_BG_LOW,
    Y_FOREHEAD,
    build_preregistered_scenarios,
    ksf_transfer,
    simulate_window,
)
from .veto import (
    CALIBRATED_CONFIG,
    UNIFIED_FLOOR_CONFIG,
    VERBATIM_CONFIG,
    check_patch_hygiene,
    classify_vfr_danger,
    estimate_naive_bg_sub,
    estimate_unguarded_chrom,
    estimate_unguarded_pos,
    estimate_with_veto,
)


def alias_freq(f_l: float, f_s: float) -> float:
    return abs(f_l - f_s * round(f_l / f_s))


class TestPhysicsAndVeto(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.basis = SpectralBasis(n_rows=N_RS_ROWS)
        cls.scenarios = {s.scenario_id: s for s in build_preregistered_scenarios()}

    def test_exact_aliasing_fold_table(self) -> None:
        # Verify key folding predictions from 373f075 §1.2.
        self.assertAlmostEqual(alias_freq(120.0, 30.000), 0.0, places=6)
        self.assertAlmostEqual(alias_freq(100.0, 30.000), 10.0, places=6)
        self.assertAlmostEqual(alias_freq(120.0, 29.700), 1.20, places=6)  # 72.0 BPM
        self.assertAlmostEqual(alias_freq(100.0, 24.700), 1.20, places=6)  # 72.0 BPM
        self.assertAlmostEqual(alias_freq(50.0, 24.000), 2.00, places=6)   # 120.0 BPM
        self.assertAlmostEqual(alias_freq(200.0, 24.700), 2.40, places=6)  # 144.0 BPM
        ntsc = 30000.0 / 1001.0
        self.assertAlmostEqual(alias_freq(240.0, ntsc), 0.23976, places=4)
        self.assertAlmostEqual(alias_freq(1200.0, ntsc), 1.1988, places=4)  # 71.9 BPM

    def test_ksf_red_phosphor_8_1ms_transfer(self) -> None:
        # Verify Sijbom et al. (2017) tau = 8.1 ms values quoted in 373f075 §1.5.
        g100, p100 = ksf_transfer(100.0, KSF_TAU_S)
        g120, p120 = ksf_transfer(120.0, KSF_TAU_S)
        g240, p240 = ksf_transfer(240.0, KSF_TAU_S)
        self.assertAlmostEqual(g100, 0.193, places=3)
        self.assertAlmostEqual(math.degrees(p100), -78.9, places=1)
        self.assertAlmostEqual(g120, 0.162, places=3)
        self.assertAlmostEqual(math.degrees(p120), -80.7, places=1)
        self.assertAlmostEqual(g240, 0.082, places=3)
        self.assertAlmostEqual(math.degrees(p240), -85.3, places=1)

    def test_rolling_shutter_antiphase_geometry(self) -> None:
        # Forehead center vs lower offset BG center is exact 0.500 H -> 180 deg at 100 Hz, 10 ms.
        y_fh = 0.5 * (Y_FOREHEAD[0] + Y_FOREHEAD[1])
        y_low = 0.5 * (Y_BG_LOW[0] + Y_BG_LOW[1])
        dy = y_low - y_fh
        self.assertAlmostEqual(dy, 0.500, places=5)
        dphi_deg = 360.0 * 100.0 * 0.010 * dy
        self.assertAlmostEqual(dphi_deg, 180.0, places=4)
        # Residual error |1 - exp(i * pi)| = 2.00x amplification!
        amp_factor = abs(1.0 - complex(math.cos(math.radians(dphi_deg)), math.sin(math.radians(dphi_deg))))
        self.assertAlmostEqual(amp_factor, 2.0, places=6)

    def test_welch_msc_phase_invariance(self) -> None:
        # MSC must be invariant to arbitrary constant phase shifts (0, 65, 180 deg).
        f = 72.0 / 60.0
        u = [math.cos(TWO_PI * f * t) for t in GRID]
        for deg in (0.0, 65.0, 80.7, 180.0):
            phi = math.radians(deg)
            v = [math.cos(TWO_PI * f * t + phi) for t in GRID]
            msc = self.basis.welch_msc(u, v, [72])[72]
            self.assertGreater(msc, 0.999, msg=f"MSC dropped at phase lag {deg} deg")

    def test_rs_2d_fft_upward_and_downward_waves_and_static_wall_cancellation(self) -> None:
        # Verify Rule V3 catches BOTH +f_y (upward) and -f_y (downward) traveling stripes
        # even on top of a huge static vertical wall gradient.
        f_t = 72.0 / 60.0
        f_y = 3.0  # 3 cycles/frame
        for sign in (+1.0, -1.0):
            rows = []
            for r in range(N_RS_ROWS):
                static_dc = 120.0 + 40.0 * (r / N_RS_ROWS) + 15.0 * math.sin(TWO_PI * 2.0 * r / N_RS_ROWS)
                y_phase = TWO_PI * f_y * (r / N_RS_ROWS)
                rows.append([
                    static_dc + 3.0 * math.cos(TWO_PI * f_t * t + sign * y_phase)
                    for t in GRID
                ])
            ratio, inband_rms = self.basis.rs_banding_2d_metrics(rows, target_bpm=72)
            self.assertGreater(ratio, 100.0, msg=f"Missed traveling wave sign={sign}")
            self.assertGreater(inband_rms, 0.01)

    def test_patch_hygiene_gates(self) -> None:
        flat_y = [130.0] * len(GRID)
        clean = PatchHygieneSample(130.0, 0.01, 0.0, 8.0, 1024, 1.0, 1.0)
        ok, fails = check_patch_hygiene(clean, flat_y)
        self.assertTrue(ok)
        self.assertEqual(fails, [])

        sharp_shadow = PatchHygieneSample(130.0, 0.01, 0.0, 32.0, 1024, 1.0, 1.0)
        ok2, fails2 = check_patch_hygiene(sharp_shadow, flat_y)
        self.assertFalse(ok2)
        self.assertIn("shadow_edge", fails2)

        clipped = PatchHygieneSample(245.0, 0.12, 0.0, 5.0, 1024, 1.0, 1.0)
        ok3, fails3 = check_patch_hygiene(clipped, flat_y)
        self.assertFalse(ok3)
        self.assertIn("clipped", fails3)

    def test_vfr_danger_classifier_and_ntsc_beat(self) -> None:
        # 30.000 fps clean -> False.
        win_clean = simulate_window(self.scenarios["C01_clean_dc_desk_3000fps"], seed=42)
        d_clean, _ = classify_vfr_danger(win_clean.times, None, self.basis)
        self.assertFalse(d_clean)

        # 29.70 fps -> True (inside 120 Hz danger band).
        win_vfr = simulate_window(self.scenarios["F01_mains60_120hz_vfr2970"], seed=42)
        d_vfr, _ = classify_vfr_danger(win_vfr.times, None, self.basis)
        self.assertTrue(d_vfr)

        # 24.000 fps -> True (within +/-0.15 Hz of 24.00 fps).
        win_24 = simulate_window(self.scenarios["F03_mains50_asym_2400fps"], seed=42)
        d_24, _ = classify_vfr_danger(win_24.times, None, self.basis)
        self.assertTrue(d_24)

        # 29.97 fps with 240 Hz PWM -> True via NTSC [0.10, 0.35] Hz beat check.
        win_ntsc = simulate_window(self.scenarios["F06_pwm240hz_ntsc2997_harmonics"], seed=42)
        res_ntsc = estimate_with_veto(win_ntsc, self.basis, CALIBRATED_CONFIG)
        self.assertTrue(res_ntsc.metadata["vfr_danger"])
        self.assertGreater(res_ntsc.metadata["ntsc_beat_snr"], 4.0)

    def test_single_lamp_ksf_defeats_pos_and_chrom_but_veto_catches(self) -> None:
        win = simulate_window(self.scenarios["F07_ksf_single_lamp_120hz_vfr2970"], seed=101)
        pos_res = estimate_unguarded_pos(win, self.basis)
        chr_res = estimate_unguarded_chrom(win, self.basis)
        veto_res = estimate_with_veto(win, self.basis, CALIBRATED_CONFIG)
        self.assertIsNotNone(pos_res.bpm)
        self.assertIsNotNone(chr_res.bpm)
        self.assertIsNone(veto_res.bpm)
        self.assertIsNone(veto_res.pos_bpm)
        self.assertTrue(len(veto_res.reasons) >= 1)
        # Verify strict JSON telemetry contract (allow_nan=False).
        payload = json.dumps(
            {"bpm": veto_res.bpm, "pos_bpm": veto_res.pos_bpm, "reasons": veto_res.reasons, "metadata": veto_res.metadata},
            allow_nan=False,
        )
        self.assertIn("flicker_", payload)

    def test_bg_unavailable_rule_v3_standalone_rescue(self) -> None:
        win = simulate_window(self.scenarios["F10_bg_unavailable_rs_banding_200hz"], seed=202)
        veto_res = estimate_with_veto(win, self.basis, CALIBRATED_CONFIG)
        self.assertTrue(veto_res.metadata["bg_unavailable"])
        self.assertIsNone(veto_res.bpm)
        self.assertEqual(veto_res.reasons, ["flicker_rs_banding"])

    def test_prefix_sum_pos_matches_direct_reference(self) -> None:
        # Verify O(N) prefix-sum pos_trace matches direct nested-loop pulse/pulse.py:pos() to < 1e-10.
        r = [140.0 + 1.2 * math.sin(TWO_PI * 1.2 * t) + 0.3 * math.cos(TWO_PI * 0.3 * t) for t in GRID]
        g = [115.0 + 2.5 * math.sin(TWO_PI * 1.2 * t) + 0.2 * math.sin(TWO_PI * 0.4 * t) for t in GRID]
        b = [95.0 + 1.4 * math.sin(TWO_PI * 1.2 * t) - 0.1 * math.cos(TWO_PI * 0.5 * t) for t in GRID]
        fast = pos_trace(r, g, b)
        # Direct O(48*N) reference implementation.
        win = 48
        ref = [0.0] * len(r)
        for st in range(len(r) - win + 1):
            mr = max(sum(r[st : st + win]) / win, 1.0)
            mg = max(sum(g[st : st + win]) / win, 1.0)
            mb = max(sum(b[st : st + win]) / win, 1.0)
            s_arr = [g[st + k] / mg - b[st + k] / mb for k in range(win)]
            d_arr = [g[st + k] / mg + b[st + k] / mb - 2.0 * r[st + k] / mr for k in range(win)]
            ms = sum(s_arr) / win
            md = sum(d_arr) / win
            std_s = math.sqrt(sum((v - ms) ** 2 for v in s_arr) / win)
            std_d = math.sqrt(sum((v - md) ** 2 for v in d_arr) / win)
            alpha = std_s / max(std_d, 1e-9)
            p_arr = [s_arr[k] + alpha * d_arr[k] for k in range(win)]
            mp = sum(p_arr) / win
            for k in range(win):
                ref[st + k] += p_arr[k] - mp
        ref = [v / win for v in ref]
        max_err = max(abs(fast[i] - ref[i]) for i in range(len(r)))
        self.assertLess(max_err, 1e-10)

    def test_clean_desk_pulse_not_vetoed(self) -> None:
        for sc_id in (
            "C01_clean_dc_desk_3000fps",
            "C02_clean_60hz_exact3000fps_outofband",
            "C03_clean_50hz_exact3000fps_outofband",
            "C04_clean_dc_vfr_jitter",
            "C05_clean_dc_unilateral_shadow_bcg",
        ):
            win = simulate_window(self.scenarios[sc_id], seed=303)
            res = estimate_with_veto(win, self.basis, UNIFIED_FLOOR_CONFIG)
            self.assertIsNotNone(res.bpm, msg=f"Unexpected false veto on {sc_id}: {res.reasons}")
            assert win.true_hr_bpm is not None
            self.assertLessEqual(abs(res.bpm - win.true_hr_bpm), 2.5, msg=f"Bad MAE on {sc_id}")


if __name__ == "__main__":
    unittest.main()
