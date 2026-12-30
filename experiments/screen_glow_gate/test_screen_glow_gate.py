"""Pure-stdlib unit and regression tests for experiments/screen_glow_gate."""

from __future__ import annotations

import math
import random
import tracemalloc
import unittest

from experiments.screen_glow_gate.benchmark import run_benchmark
from experiments.screen_glow_gate.dsp import (
    FPS,
    N_FRAMES,
    chrom_trace,
    common_mode_ratio,
    detect_awb_step,
    estimate_hr_and_snr,
    hf_noise_std_pair,
    pos_trace,
)
from experiments.screen_glow_gate.gates import (
    evaluate_baseline,
    evaluate_cg_calibrated,
    evaluate_cg_verbatim,
    extract_observables,
)
from experiments.screen_glow_gate.scenarios import SCENARIO_SPECS, generate_trial


def _naive_pos_reference(rgb_r, rgb_g, rgb_b, win=48):
    """Direct O(N*W) reference matching macpulse/features.py:118-127."""
    n = len(rgb_r)
    out = [0.0] * n
    for k in range(n - win + 1):
        mr = max(sum(rgb_r[k : k + win]) / win, 1.0)
        mg = max(sum(rgb_g[k : k + win]) / win, 1.0)
        mb = max(sum(rgb_b[k : k + win]) / win, 1.0)
        rn = [rgb_r[k + i] / mr for i in range(win)]
        gn = [rgb_g[k + i] / mg for i in range(win)]
        bn = [rgb_b[k + i] / mb for i in range(win)]
        s = [gn[i] - bn[i] for i in range(win)]
        d = [gn[i] + bn[i] - 2.0 * rn[i] for i in range(win)]
        ms = sum(s) / win
        md = sum(d) / win
        std_s = math.sqrt(sum((v - ms) ** 2 for v in s) / win)
        std_d = math.sqrt(sum((v - md) ** 2 for v in d) / win)
        alpha = std_s / max(std_d, 1e-9)
        p = [s[i] + alpha * d[i] for i in range(win)]
        mp = sum(p) / win
        for i in range(win):
            out[k + i] += p[i] - mp
    return [v / win for v in out]


class TestDSPParityAndPhysics(unittest.TestCase):
    def test_fast_pos_matches_naive_reference(self):
        rng = random.Random(12345)
        r = [120.0 + 0.4 * math.sin(2 * math.pi * 1.3 * t / FPS) + rng.gauss(0, 0.2) for t in range(N_FRAMES)]
        g = [105.0 + 0.8 * math.sin(2 * math.pi * 1.3 * t / FPS) + rng.gauss(0, 0.2) for t in range(N_FRAMES)]
        b = [90.0 + 0.5 * math.sin(2 * math.pi * 1.3 * t / FPS) + rng.gauss(0, 0.5) for t in range(N_FRAMES)]
        fast = pos_trace(r, g, b)
        ref = _naive_pos_reference(r, g, b)
        max_diff = max(abs(a - b_) for a, b_ in zip(fast, ref))
        self.assertLess(max_diff, 1e-10)

    def test_hf_noise_estimator_immune_to_cardiac_and_unbiased(self):
        rng = random.Random(777)
        true_sig = 0.0040
        # Add huge 1.5 Hz cardiac fundamental + 3.0 Hz 2nd harmonic -> must NOT bias >4.5 Hz estimator
        x = [
            0.020 * math.sin(2 * math.pi * 1.5 * t / FPS)
            + 0.008 * math.sin(2 * math.pi * 3.0 * t / FPS)
            + rng.gauss(0.0, true_sig)
            for t in range(N_FRAMES)
        ]
        y = [rng.gauss(0.0, 2.0 * true_sig) for _ in range(N_FRAMES)]
        sx, sy = hf_noise_std_pair(x, y)
        self.assertAlmostEqual(sx, true_sig, delta=0.0007)
        self.assertAlmostEqual(sy, 2.0 * true_sig, delta=0.0014)

    def test_detect_awb_step_catches_step_but_misses_smooth_0p7pct_screen_wave(self):
        # 1. Discrete AWB jump (+5% R/G step at t=300) must trigger
        rois_step = []
        for _ in range(3):
            r = [120.0 if t < 300 else 126.5 for t in range(N_FRAMES)]
            g = [100.0] * N_FRAMES
            b = [90.0] * N_FRAMES
            rois_step.append((r, g, b))
        self.assertTrue(detect_awb_step(rois_step))

        # 2. Smooth 0.7% cardiac-band 1.4 Hz chromatic oscillation must evade detect_awb_step
        rois_wave = []
        for _ in range(3):
            r = [120.0 * (1.0 + 0.007 * math.sin(2 * math.pi * 1.4 * t / FPS)) for t in range(N_FRAMES)]
            g = [100.0] * N_FRAMES
            b = [90.0 * (1.0 - 0.007 * math.sin(2 * math.pi * 1.4 * t / FPS)) for t in range(N_FRAMES)]
            rois_wave.append((r, g, b))
        self.assertFalse(detect_awb_step(rois_wave))

        # 3. Malformed / NaN fails closed
        self.assertTrue(detect_awb_step([([float("nan")] * 10, [100.0] * 10, [90.0] * 10)] * 3))

    def test_estimate_hr_accuracy_on_clean_sine(self):
        f_true = 78.5 / 60.0
        sig = [math.sin(2 * math.pi * f_true * t / FPS) for t in range(N_FRAMES)]
        bpm, snr = estimate_hr_and_snr(sig)
        self.assertAlmostEqual(bpm, 78.5, delta=0.35)
        self.assertGreater(snr, 15.0)


class TestCaptureGatesUnitBehavior(unittest.TestCase):
    def _spec_by_id(self, sid: str):
        for s in SCENARIO_SPECS:
            if s.scenario_id == sid:
                return s
        raise KeyError(sid)

    def test_cg1_fairness_passes_well_lit_fst56_but_blocks_dark_fst56(self):
        c03 = generate_trial(self._spec_by_id("C03_static_xdr_75lux_fst56"), seed=0)
        a06 = generate_trial(self._spec_by_id("A06_dark_dim_12lux_fst56"), seed=0)
        res_c03 = evaluate_cg_calibrated(c03)
        res_a06 = evaluate_cg_calibrated(a06)
        self.assertTrue(res_c03.accepted)
        self.assertLess(abs(res_c03.bpm - c03.hr_true_bpm), 3.0)
        self.assertFalse(res_a06.accepted)
        self.assertIn("low_light", res_a06.reasons)

    def test_cg2_glare_mask_drop_and_abstain(self):
        c08 = generate_trial(self._spec_by_id("C08_forehead_heavy_glare_drop"), seed=1)
        res_c08 = evaluate_cg_calibrated(c08)
        self.assertTrue(res_c08.accepted)
        self.assertTrue(res_c08.dropped_forehead)
        self.assertLess(abs(res_c08.bpm - c08.hr_true_bpm), 2.5)

        a07 = generate_trial(self._spec_by_id("A07_eyeglasses_clipped_glare"), seed=1)
        res_a07 = evaluate_cg_calibrated(a07)
        self.assertFalse(res_a07.accepted)
        self.assertIn("specular_clip", res_a07.reasons)

    def test_cg3_warm_tier1_adapt_vs_colored_tier2_abstain(self):
        c05 = generate_trial(self._spec_by_id("C05_tungsten_2700k_80lux"), seed=2)
        res_c05 = evaluate_cg_calibrated(c05)
        self.assertTrue(res_c05.accepted)
        self.assertEqual(res_c05.adaptive_mode, "cg3_tier1_pos_plus_gr")
        self.assertLess(abs(res_c05.bpm - c05.hr_true_bpm), 2.5)

        a09_red = generate_trial(self._spec_by_id("A09_extreme_colored_rgb_glow"), seed=0)
        a09_blue = generate_trial(self._spec_by_id("A09_extreme_colored_rgb_glow"), seed=1)
        self.assertIn("spectral_tilt", evaluate_cg_calibrated(a09_red).reasons)
        self.assertIn("spectral_tilt", evaluate_cg_calibrated(a09_blue).reasons)

    def test_cg4_catches_0p5pct_screen_glow_and_ignores_slow_bg_drift(self):
        a01 = generate_trial(self._spec_by_id("A01_dark_video_0p5pct"), seed=3)
        res_awb = evaluate_baseline(a01, "awb_step_only_pos")
        res_cg = evaluate_cg_calibrated(a01)
        self.assertTrue(res_awb.accepted)  # Blindspot confirmed
        self.assertFalse(res_cg.accepted)
        self.assertIn("monitor_glow", res_cg.reasons)

        c09 = generate_trial(self._spec_by_id("C09_clean_bg_slow_drift"), seed=3)
        res_c09 = evaluate_cg_calibrated(c09)
        self.assertTrue(res_c09.accepted)

    def test_cg5_catches_split_screen_gradient(self):
        a10 = generate_trial(self._spec_by_id("A10_split_screen_gradient"), seed=4)
        obs = extract_observables(a10)
        res = evaluate_cg_calibrated(a10, obs=obs)
        self.assertFalse(res.accepted)
        self.assertIn("spatial_lighting_gradient", res.reasons)

    def test_cg6_dark_room_ux_precision_and_recall(self):
        c01 = generate_trial(self._spec_by_id("C01_static_xdr_60lux_fst12"), seed=0)
        c04 = generate_trial(self._spec_by_id("C04_daylight_d65_150lux"), seed=0)
        self.assertIn("recommend_light_theme", evaluate_cg_calibrated(c01).ux_advisories)
        self.assertNotIn("recommend_light_theme", evaluate_cg_calibrated(c04).ux_advisories)


class TestEndToEndBenchmarkGates(unittest.TestCase):
    def test_full_benchmark_passes_all_gates_and_determinism(self):
        rep1 = run_benchmark(seeds_per_scenario=20, write_json=False)
        for gate_name, gate_info in rep1["gates"].items():
            self.assertTrue(gate_info["pass"], msg=f"Gate failed: {gate_name} -> {gate_info}")
        # Verify deterministic repeatability and bounded Python heap allocation on 3-seed check
        tracemalloc.start()
        rep_a = run_benchmark(seeds_per_scenario=3, write_json=False)
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        self.assertLess(peak_bytes / (1024.0 * 1024.0), 25.0)
        rep_b = run_benchmark(seeds_per_scenario=3, write_json=False)
        self.assertEqual(rep_a["methods"]["cg_calibrated"]["far_attack_strict_pct"],
                         rep_b["methods"]["cg_calibrated"]["far_attack_strict_pct"])
        self.assertEqual(rep_a["methods"]["cg_calibrated"]["fvr_clean_pct"],
                         rep_b["methods"]["cg_calibrated"]["fvr_clean_pct"])


if __name__ == "__main__":
    unittest.main()
