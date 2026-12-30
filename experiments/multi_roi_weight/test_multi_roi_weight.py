"""Unit tests for the label-free anatomical multi-ROI quality weighting benchmark."""
from __future__ import annotations

import math
import os
import random
import sys
import unittest
from pathlib import Path
from typing import List, Sequence

_THIS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _THIS_DIR.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from experiments.multi_roi_weight.dsp import (
    FS,
    N_FFT_FULL,
    N_FFT_HALF,
    N_FRAMES,
    POS_WIN,
    bandpass_cardiac,
    pos_rgb,
    rfft_complex,
    spectral_metrics,
)
from experiments.multi_roi_weight.estimators import (
    MAX_TILE_WEIGHT,
    _cap_and_normalize_weights,
    estimate_hard_best_roi,
    estimate_soft_quality_7tile,
    estimate_soft_snr_only,
    estimate_uniform_3roi,
)
from experiments.multi_roi_weight.synth import generate_trial


def _naive_pos_rgb(r: Sequence[float], g: Sequence[float], b: Sequence[float], win: int = POS_WIN) -> List[float]:
    """Reference O(N*win) implementation directly matching pulse/pulse.py."""
    n = len(r)
    out = [0.0] * n
    for t in range(n - win + 1):
        mr = max(1.0, sum(r[t : t + win]) / win)
        mg = max(1.0, sum(g[t : t + win]) / win)
        mb = max(1.0, sum(b[t : t + win]) / win)
        s = [g[t + i] / mg - b[t + i] / mb for i in range(win)]
        d = [g[t + i] / mg + b[t + i] / mb - 2.0 * r[t + i] / mr for i in range(win)]
        ms = sum(s) / win
        md = sum(d) / win
        std_s = math.sqrt(sum((v - ms) ** 2 for v in s) / win)
        std_d = math.sqrt(sum((v - md) ** 2 for v in d) / win)
        alpha = std_s / max(std_d, 1e-9)
        p = [s[i] + alpha * d[i] for i in range(win)]
        mp = sum(p) / win
        for i in range(win):
            out[t + i] += p[i] - mp
    return [v / win for v in out]


class TestMultiRoiDSP(unittest.TestCase):
    def test_pos_exact_equivalence_with_reference(self) -> None:
        rng = random.Random(12345)
        r = [170.0 + 3.0 * math.sin(0.21 * i) + rng.gauss(0.0, 1.2) for i in range(N_FRAMES)]
        g = [130.0 + 4.5 * math.sin(0.21 * i) + rng.gauss(0.0, 1.2) for i in range(N_FRAMES)]
        b = [105.0 + 2.8 * math.sin(0.21 * i) + rng.gauss(0.0, 1.2) for i in range(N_FRAMES)]

        fast = pos_rgb(r, g, b, POS_WIN)
        ref = _naive_pos_rgb(r, g, b, POS_WIN)
        max_err = max(abs(a - b_) for a, b_ in zip(fast, ref))
        self.assertLess(max_err, 1e-10, f"O(N) POS diverged from reference by {max_err}")

    def test_rfft_matches_direct_dft(self) -> None:
        rng = random.Random(99)
        for n_fft in (N_FFT_HALF, N_FFT_FULL):
            x = [rng.uniform(-1.0, 1.0) for _ in range(min(180, n_fft))]
            re, im = rfft_complex(x, n_fft)
            self.assertEqual(len(re), n_fft // 2 + 1)
            for k in (0, 1, 7, 33, 64, n_fft // 4, n_fft // 2):
                dr = sum(x[n] * math.cos(2.0 * math.pi * k * n / n_fft) for n in range(len(x)))
                di = sum(-x[n] * math.sin(2.0 * math.pi * k * n / n_fft) for n in range(len(x)))
                self.assertAlmostEqual(re[k], dr, places=9)
                self.assertAlmostEqual(im[k], di, places=9)

    def test_pure_sine_peak_recovery(self) -> None:
        target_bpm = 78.4
        f_hz = target_bpm / 60.0
        sig = [math.sin(2.0 * math.pi * f_hz * (i / FS)) for i in range(N_FRAMES)]
        m = spectral_metrics(bandpass_cardiac(sig))
        self.assertAlmostEqual(m["bpm_hat"], target_bpm, delta=0.25)
        self.assertGreater(m["snr_db"], 10.0)
        self.assertGreater(m["half_agree"], 0.60)
        self.assertGreater(m["half_bhatt"], 0.95)


class TestEstimatorsAndPhysics(unittest.TestCase):
    def test_weight_cap_invariant(self) -> None:
        w = _cap_and_normalize_weights([100.0, 1.0, 1.0, 0.5, 0.2, 0.1, 0.1], w_max=MAX_TILE_WEIGHT)
        self.assertAlmostEqual(sum(w), 1.0, places=9)
        self.assertLessEqual(max(w), MAX_TILE_WEIGHT + 1e-9)
        self.assertTrue(all(v >= 0.0 for v in w))

    def test_clean_trial_recovery_and_determinism(self) -> None:
        t1 = generate_trial("S01_clean_fitzpatrick_ii_iii", "clean", seed=3)
        t2 = generate_trial("S01_clean_fitzpatrick_ii_iii", "clean", seed=3)
        self.assertEqual(t1.tiles_rgb, t2.tiles_rgb)
        r_u3 = estimate_uniform_3roi(t1.tiles_rgb)
        r_sq = estimate_soft_quality_7tile(t1.tiles_rgb)
        self.assertIsNotNone(r_u3.bpm)
        self.assertIsNotNone(r_sq.bpm)
        self.assertLess(abs(r_u3.bpm - t1.hr_true), 1.5)  # type: ignore[operator]
        self.assertLess(abs(r_sq.bpm - t1.hr_true), 1.5)  # type: ignore[operator]

    def test_decoy_null_rejected_by_soft_quality_but_accepted_by_hard_best(self) -> None:
        trial = generate_trial("S08_decoy_flicker_no_pulse", "decoy_null", seed=5)
        r_hb = estimate_hard_best_roi(trial.tiles_rgb)
        r_snr = estimate_soft_snr_only(trial.tiles_rgb)
        r_sq = estimate_soft_quality_7tile(trial.tiles_rgb)
        self.assertIsNotNone(r_hb.bpm)
        self.assertIsNotNone(r_snr.bpm)
        self.assertIsNone(r_sq.bpm, f"Soft quality falsely accepted 1-tile decoy: {r_sq}")
        self.assertIn(r_sq.reason, ("loo_decoy_veto", "single_tile_only", "low_snr"))

    def test_decoy_plus_pulse_recovers_true_hr(self) -> None:
        trial = generate_trial("S07_decoy_flicker_plus_pulse", "decoy_pulse", seed=7)
        r_sq = estimate_soft_quality_7tile(trial.tiles_rgb)
        self.assertIsNotNone(r_sq.bpm)
        self.assertLess(abs(r_sq.bpm - trial.hr_true), 2.5)  # type: ignore[operator]
        assert trial.decoy_tile is not None
        self.assertLess(r_sq.weights[trial.decoy_tile], 0.05)

    def test_half_face_shadow_downweights_shadowed_tiles(self) -> None:
        trial = generate_trial("S02_half_face_window_shadow", "partial_occlusion", seed=4)
        r_sq = estimate_soft_quality_7tile(trial.tiles_rgb)
        self.assertIsNotNone(r_sq.bpm)
        self.assertLess(abs(r_sq.bpm - trial.hr_true), 3.0)  # type: ignore[operator]
        shadow_weight = sum(r_sq.weights[k] for k in trial.corrupted_tiles)
        self.assertLess(shadow_weight, 0.10)

    def test_benchmark_determinism(self) -> None:
        from experiments.multi_roi_weight.bench import run_benchmark

        r1 = run_benchmark(n_seeds=2)
        r2 = run_benchmark(n_seeds=2)
        self.assertEqual(r1["scenarios"], r2["scenarios"])
        self.assertEqual(r1["groups"], r2["groups"])


if __name__ == "__main__":
    unittest.main()
