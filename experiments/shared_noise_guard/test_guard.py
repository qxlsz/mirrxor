"""Unit and invariant tests for experiments/shared_noise_guard (dev seeds 2000..2019 only)."""
from __future__ import annotations

import cmath
import math
from pathlib import Path
import random
import sys
import unittest

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.shared_noise_guard.discriminators import evaluate_all, extract_evidence
from experiments.shared_noise_guard.dsp import (
    FS,
    N_FRAMES,
    U_BVP,
    U_BVP_PERP,
    U_ILLUM,
    bpm_to_bin,
    dft_at_freq,
    fft_complex,
    moving_mean_reflect,
    multi_cycle_autocorr,
    parabolic_peak_bpm,
    rfft_pair,
    rfft_single,
    self_bicoherence,
    windowed_centered,
)
from experiments.shared_noise_guard.run_benchmark import roc_auc
from experiments.shared_noise_guard.scenarios import ALL_SCENARIOS, generate_trial


class TestStdlibIsolationAndDSP(unittest.TestCase):
    def test_pure_stdlib_no_third_party_numeric_imports(self) -> None:
        for mod in ("numpy", "scipy", "torch", "cv2", "sklearn", "pandas"):
            self.assertNotIn(mod, sys.modules, f"Forbidden third-party module loaded: {mod}")

    def test_unit_vectors_geometry(self) -> None:
        self.assertAlmostEqual(sum(v * v for v in U_ILLUM), 1.0, places=12)
        self.assertAlmostEqual(sum(v * v for v in U_BVP), 1.0, places=12)
        self.assertAlmostEqual(sum(v * v for v in U_BVP_PERP), 1.0, places=12)
        # U_BVP_PERP must be strictly orthogonal to U_ILLUM
        self.assertAlmostEqual(sum(a * b for a, b in zip(U_BVP_PERP, U_ILLUM)), 0.0, places=12)

    def test_fft_matches_exact_dft(self) -> None:
        rng = random.Random(42)
        for n in (32, 64):  # tests both Radix-2 (32) and Radix-4 (64)
            sig = [complex(rng.gauss(0.0, 1.0), rng.gauss(0.0, 1.0)) for _ in range(n)]
            fast = fft_complex(sig, n)
            for k in range(n):
                ref = sum(sig[t] * cmath.exp(-2j * math.pi * k * t / n) for t in range(n))
                self.assertAlmostEqual(fast[k].real, ref.real, places=9)
                self.assertAlmostEqual(fast[k].imag, ref.imag, places=9)

    def test_rfft_pair_matches_single(self) -> None:
        rng = random.Random(99)
        for n, size in ((300, 512), (600, 1024)):
            x = [rng.gauss(0.0, 1.0) for _ in range(n)]
            y = [rng.gauss(0.0, 1.0) for _ in range(n)]
            px, py = rfft_pair(x, y, size, max_bin=120)
            sx = rfft_single(x, size, max_bin=120)
            sy = rfft_single(y, size, max_bin=120)
            for k in range(121):
                self.assertAlmostEqual(px[k].real, sx[k].real, places=9)
                self.assertAlmostEqual(px[k].imag, sx[k].imag, places=9)
                self.assertAlmostEqual(py[k].real, sy[k].real, places=9)
                self.assertAlmostEqual(py[k].imag, sy[k].imag, places=9)

    def test_parabolic_peak_and_autocorr_and_bicoherence(self) -> None:
        for true_bpm in (73.4, 131.7):
            f_hz = true_bpm / 60.0
            wave = [
                math.sin(2.0 * math.pi * f_hz * i / FS + 0.4)
                + 0.28 * math.sin(4.0 * math.pi * f_hz * i / FS + 0.1)
                for i in range(N_FRAMES)
            ]
            spec = rfft_single(windowed_centered(wave), 1024, max_bin=215)
            power = [v.real * v.real + v.imag * v.imag for v in spec]
            est_bpm, _, _ = parabolic_peak_bpm(
                power, int(bpm_to_bin(42.0, 1024)), int(bpm_to_bin(180.0, 1024)), 1024
            )
            self.assertLess(abs(est_bpm - true_bpm), 0.15)
            self.assertGreater(multi_cycle_autocorr(wave, est_bpm), 0.85)
            self.assertGreater(self_bicoherence(wave, est_bpm / 60.0), 0.95)
            z = dft_at_freq(wave, f_hz)
            self.assertGreater(abs(z), 100.0)

    def test_moving_mean_constant_preservation(self) -> None:
        arr = [42.5] * N_FRAMES
        out = moving_mean_reflect(arr, 45)
        self.assertEqual(len(out), N_FRAMES)
        for v in out:
            self.assertAlmostEqual(v, 42.5, places=12)

    def test_pos_trace_matches_naive_reference(self) -> None:
        from experiments.shared_noise_guard.dsp import pos_trace

        rng = random.Random(77)
        n = 160
        win = 48
        r = [165.0 + 0.4 * math.sin(0.2 * i) + rng.gauss(0.0, 0.3) for i in range(n)]
        g = [122.0 + 0.9 * math.sin(0.2 * i) + rng.gauss(0.0, 0.3) for i in range(n)]
        b = [95.0 + 0.2 * math.sin(0.2 * i) + rng.gauss(0.0, 0.3) for i in range(n)]
        fast = pos_trace(r, g, b, win)
        # Naive O(N*win) reference
        ref = [0.0] * n
        for start in range(n - win + 1):
            mr = max(sum(r[start : start + win]) / win, 1.0)
            mg = max(sum(g[start : start + win]) / win, 1.0)
            mb = max(sum(b[start : start + win]) / win, 1.0)
            s = [g[start + i] / mg - b[start + i] / mb for i in range(win)]
            d = [g[start + i] / mg + b[start + i] / mb - 2.0 * r[start + i] / mr for i in range(win)]
            ms = sum(s) / win
            md = sum(d) / win
            vs = math.sqrt(sum((v - ms) ** 2 for v in s) / win)
            vd = max(math.sqrt(sum((v - md) ** 2 for v in d) / win), 1e-9)
            alpha = vs / vd
            p = [s[i] + alpha * d[i] for i in range(win)]
            mp = sum(p) / win
            for i in range(win):
                ref[start + i] += (p[i] - mp) / win
        for i in range(n):
            self.assertAlmostEqual(fast[i], ref[i], places=10)
        # Verify 92%-overlap hop=4 POS matches exact hop=1 to correlation > 0.999
        fast_h4 = pos_trace(r, g, b, win, hop=4)
        m1 = sum(fast) / n
        m4 = sum(fast_h4) / n
        num = sum((a - m1) * (b_v - m4) for a, b_v in zip(fast, fast_h4))
        den = math.sqrt(sum((a - m1) ** 2 for a in fast) * sum((b_v - m4) ** 2 for b_v in fast_h4))
        self.assertGreater(num / den, 0.999)

    def test_roc_auc_exact(self) -> None:
        self.assertAlmostEqual(roc_auc([3.0, 4.0], [1.0, 2.0]), 1.0, places=12)
        self.assertAlmostEqual(roc_auc([1.0, 2.0], [3.0, 4.0]), 0.0, places=12)
        self.assertAlmostEqual(roc_auc([2.0, 2.0], [2.0, 2.0]), 0.5, places=12)


class TestScenarioInvariantsDevSeeds(unittest.TestCase):
    DEV_SEEDS = tuple(range(2000, 2012))

    def test_determinism_and_shape(self) -> None:
        for sc in ALL_SCENARIOS:
            t1 = generate_trial(sc, 2000)
            t2 = generate_trial(sc, 2000)
            self.assertEqual(t1.true_bpm, t2.true_bpm)
            self.assertEqual(t1.rgb, t2.rgb)
            self.assertEqual(len(t1.rgb), 3)
            self.assertEqual(len(t1.rgb[0]), 3)
            self.assertEqual(len(t1.rgb[0][0]), N_FRAMES)

    def test_spatial_starvation_regimes_hit_v04_blind_zones(self) -> None:
        clean_commons = []
        for seed in self.DEV_SEEDS:
            ev_cl = extract_evidence(generate_trial("pos_clean", seed).rgb)
            clean_commons.append(ev_cl.v04_common)
            ev_hi = extract_evidence(generate_trial("pos_high_common_starved", seed).rgb)
            ev_lo = extract_evidence(generate_trial("pos_low_common_starved", seed).rgb)
            self.assertGreater(ev_hi.v04_common, 0.90)
            self.assertLess(ev_lo.v04_common, 0.45)
        mean_clean_common = sum(clean_commons) / len(clean_commons)
        self.assertGreater(mean_clean_common, 0.50)
        self.assertLess(mean_clean_common, 0.88)

    def test_smix_enters_v04_lag_and_common_window(self) -> None:
        in_window = 0
        for seed in self.DEV_SEEDS:
            ev = extract_evidence(generate_trial("neg_smix50", seed).rgb)
            self.assertGreater(ev.v04_lag, 0.30)
            if 0.45 <= ev.v04_common <= 0.90:
                in_window += 1
        self.assertGreaterEqual(in_window, len(self.DEV_SEEDS) - 1)

    def test_adversarial_physics_invariants(self) -> None:
        for seed in self.DEV_SEEDS[:6]:
            ev_pi = extract_evidence(generate_trial("neg_periodic_illum", seed).rgb)
            dec_pi = evaluate_all(ev_pi)
            # If tilted periodic illumination leaks past POS, chrominance & BVP angle must reject it
            if ev_pi.snr_full >= 10.0:
                self.assertLess(ev_pi.rho_chrom, 0.04)
                self.assertLess(ev_pi.delta_cos, 0.0)
            self.assertFalse(dec_pi["D1_chrom_orthog"].accepted)
            self.assertFalse(dec_pi["D6_multi_axis_guard"].accepted)

            ev_scr = extract_evidence(generate_trial("neg_roi_phase_scrambled", seed).rgb)
            self.assertLess(ev_scr.c_roi, 0.25)
            self.assertFalse(evaluate_all(ev_scr)["D6_multi_axis_guard"].accepted)

            dec_clean = evaluate_all(extract_evidence(generate_trial("pos_clean", seed).rgb))
            self.assertTrue(dec_clean["D6_multi_axis_guard"].accepted)


if __name__ == "__main__":
    unittest.main()
