"""Unit and integration tests for experiments/jaw_veto/ (pure stdlib, mic-free)."""

from __future__ import annotations

import ast
import math
from pathlib import Path
import unittest

from experiments.jaw_veto.benchmark import run_benchmark
from experiments.jaw_veto.scenarios import SCENARIOS, generate_trial
from experiments.jaw_veto.veto import (
    FPS,
    POS_WIN,
    WINDOW_FRAMES,
    KinematicsWindow,
    ROIWindow,
    dft_1bpm_600,
    evaluate_policy,
    pos_trace,
)


def _naive_pos_reference(rgb, win: int = POS_WIN):
    """Direct O(N*L) reference port of macpulse/features.py pos(rgb)."""
    n = len(rgb)
    out = [0.0] * n
    for t in range(n - win + 1):
        chunk = rgb[t : t + win]
        mr = max(sum(p[0] for p in chunk) / win, 1.0)
        mg = max(sum(p[1] for p in chunk) / win, 1.0)
        mb = max(sum(p[2] for p in chunk) / win, 1.0)
        s = [p[1] / mg - p[2] / mb for p in chunk]
        d = [p[1] / mg + p[2] / mb - 2.0 * p[0] / mr for p in chunk]
        ms = sum(s) / win
        md = sum(d) / win
        std_s = math.sqrt(sum((v - ms) ** 2 for v in s) / win)
        std_d = math.sqrt(sum((v - md) ** 2 for v in d) / win)
        alpha = std_s / max(std_d, 1e-9)
        p = [sv + alpha * dv for sv, dv in zip(s, d)]
        mp = sum(p) / win
        for i in range(win):
            out[t + i] += p[i] - mp
    return [v / win for v in out]


class TestStaticHygiene(unittest.TestCase):
    def test_pure_stdlib_and_no_microphone_imports(self):
        pkg_dir = Path(__file__).resolve().parent
        forbidden_modules = {
            "numpy", "scipy", "cv2", "torch", "mlx", "sklearn", "pandas",
            "pyaudio", "sounddevice", "wave", "audioop", "avfoundation",
        }
        for py_file in pkg_dir.glob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0].lower()
                        self.assertNotIn(top, forbidden_modules, f"Forbidden import {top} in {py_file.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0].lower()
                    self.assertNotIn(top, forbidden_modules, f"Forbidden import {top} in {py_file.name}")


class TestDSPPrimitives(unittest.TestCase):
    def test_fast_pos_matches_naive_reference(self):
        tr = generate_trial("S01_silent_rest", 0)
        fast = pos_trace(tr.rois.left_malar)
        ref = _naive_pos_reference(tr.rois.left_malar)
        self.assertEqual(len(fast), len(ref))
        max_diff = max(abs(a - b) for a, b in zip(fast, ref))
        self.assertLess(max_diff, 1e-10, f"O(N) POS diverged from naive reference: {max_diff}")

    def test_dft_recovers_exact_1bpm_sinusoid(self):
        target_bpm = 83
        f = target_bpm / 60.0
        sig = [math.sin(2.0 * math.pi * f * (i / FPS) + 0.4) for i in range(WINDOW_FRAMES)]
        _, pwr, _ = dft_1bpm_600(sig, 42, 180, detrend=False)
        peak_bpm = max(range(42, 181), key=lambda b: pwr[b])
        self.assertEqual(peak_bpm, target_bpm)

    def test_pos_suppresses_pure_specular_intensity_modulation(self):
        # Pure intensity modulation along skin vector S0 at 96 BPM with BVP at 72 BPM
        s0 = (160.0, 125.0, 100.0)
        rgb = []
        for i in range(WINDOW_FRAMES):
            t = i / FPS
            spec = 1.0 + 0.08 * math.sin(2.0 * math.pi * (96.0 / 60.0) * t)
            bvp = 0.005 * math.sin(2.0 * math.pi * (72.0 / 60.0) * t)
            rgb.append((
                s0[0] * (spec + bvp * 0.33),
                s0[1] * (spec + bvp * 0.77),
                s0[2] * (spec + bvp * 0.54),
            ))
        tr = pos_trace(rgb)
        _, pwr, _ = dft_1bpm_600(tr, 42, 180, detrend=False)
        peak_bpm = max(range(42, 181), key=lambda b: pwr[b])
        self.assertLessEqual(abs(peak_bpm - 72), 1)


class TestVetoAndFallbackBehavior(unittest.TestCase):
    def test_silent_rest_stays_in_full_4roi(self):
        tr = generate_trial("S01_silent_rest", 0)
        res = evaluate_policy(tr.rois, tr.kin, "p0_p1_guarded")
        self.assertTrue(res.accepted)
        self.assertEqual(res.mode, "full_4roi")
        self.assertIsNotNone(res.bpm)
        self.assertLessEqual(abs(res.bpm - tr.hr_true_bpm), 2.0)

    def test_casual_speech_uses_upper_forehead_fallback(self):
        tr = generate_trial("S03_casual_nonrhythmic_speech", 0)
        res = evaluate_policy(tr.rois, tr.kin, "p0_p1_guarded")
        self.assertTrue(res.accepted)
        self.assertEqual(res.mode, "upper_forehead_fallback")
        self.assertIsNotNone(res.bpm)
        self.assertLessEqual(abs(res.bpm - tr.hr_true_bpm), 3.0)

    def test_zoom_nodding_accepted(self):
        tr = generate_trial("S04_zoom_nodding", 0)
        res = evaluate_policy(tr.rois, tr.kin, "p0_p1_guarded")
        self.assertTrue(res.accepted)
        self.assertIsNotNone(res.bpm)
        self.assertLessEqual(abs(res.bpm - tr.hr_true_bpm), 3.0)

    def test_chewing_decoy_vetoed(self):
        tr = generate_trial("A01_rhythmic_chewing_decoy", 0)
        res = evaluate_policy(tr.rois, tr.kin, "p0_p1_guarded")
        self.assertFalse(res.accepted)
        self.assertTrue(
            "active_chewing" in res.reasons or "jaw_motion_aliasing" in res.reasons,
            f"Unexpected chewing veto reasons: {res.reasons}",
        )

    def test_headbob_15hz_decoy_vetoed(self):
        tr = generate_trial("A02_rhythmic_headbob_15hz_decoy", 0)
        res = evaluate_policy(tr.rois, tr.kin, "p0_p1_guarded")
        self.assertFalse(res.accepted)
        self.assertIn("head_bob_aliasing", res.reasons)

    def test_2x_harmonic_jaw_collision_triggers_jaw_motion_aliasing(self):
        # Jaw fundamental at 46 BPM (0.767 Hz, BELOW 51 BPM active_chewing band!)
        # whose 2x harmonic at 92 BPM aliases into the optical candidate peak.
        base = generate_trial("S01_silent_rest", 0)
        f_jaw = 46.0 / 60.0
        f_opt = 92.0 / 60.0
        d_jaw = tuple(1.85 + 0.04 * math.sin(2.0 * math.pi * f_jaw * (i / FPS)) for i in range(WINDOW_FRAMES))
        mar = tuple(0.04 + 0.04 * math.sin(2.0 * math.pi * f_jaw * (i / FPS)) for i in range(WINDOW_FRAMES))
        # Inject strong optical modulation at 2x harmonic (92 BPM) into upper face
        s0 = (165.0, 128.0, 102.0)
        def _mod_roi(amp):
            out = []
            for i in range(WINDOW_FRAMES):
                w = amp * math.sin(2.0 * math.pi * f_opt * (i / FPS))
                out.append((s0[0] * (1.0 - 0.38 * w), s0[1] * (1.0 + 0.72 * w), s0[2] * (1.0 + 0.20 * w)))
            return tuple(out)
        rois = ROIWindow(
            glabella=_mod_roi(0.014),
            medial_forehead=_mod_roi(0.014),
            left_malar=_mod_roi(0.018),
            right_malar=_mod_roi(0.018),
        )
        kin = KinematicsWindow(
            d_jaw=d_jaw,
            mar=mar,
            lip_strain=base.kin.lip_strain,
            brow_height=base.kin.brow_height,
            yaw_deg=base.kin.yaw_deg,
            pitch_deg=base.kin.pitch_deg,
            forehead_skin_frac=base.kin.forehead_skin_frac,
            cheek_skin_frac=base.kin.cheek_skin_frac,
        )
        res = evaluate_policy(rois, kin, "p0_p1_guarded")
        self.assertFalse(res.accepted)
        self.assertIn("jaw_motion_aliasing", res.reasons)

    def test_brow_furrow_frown_vetoed(self):
        tr = generate_trial("G01_brow_furrow_frown", 0)
        res = evaluate_policy(tr.rois, tr.kin, "p0_p1_guarded")
        self.assertFalse(res.accepted)
        self.assertIn("brow_furrow_motion", res.reasons)

    def test_large_yaw_turn_vetoed(self):
        tr = generate_trial("G02_large_head_turn_yaw", 0)
        res = evaluate_policy(tr.rois, tr.kin, "p0_p1_guarded")
        self.assertFalse(res.accepted)
        self.assertIn("head_turn", res.reasons)

    def test_forehead_occlusion_vetoed(self):
        tr = generate_trial("G03_forehead_occlusion_bangs", 0)
        res = evaluate_policy(tr.rois, tr.kin, "p0_p1_guarded")
        self.assertFalse(res.accepted)
        self.assertIn("forehead_occluded", res.reasons)

    def test_fail_closed_on_nan_and_short_inputs(self):
        tr = generate_trial("S01_silent_rest", 0)
        bad_jaw = list(tr.kin.d_jaw)
        bad_jaw[10] = float("nan")
        bad_kin = KinematicsWindow(
            d_jaw=tuple(bad_jaw),
            mar=tr.kin.mar,
            lip_strain=tr.kin.lip_strain,
            brow_height=tr.kin.brow_height,
            yaw_deg=tr.kin.yaw_deg,
            pitch_deg=tr.kin.pitch_deg,
            forehead_skin_frac=tr.kin.forehead_skin_frac,
            cheek_skin_frac=tr.kin.cheek_skin_frac,
        )
        res = evaluate_policy(tr.rois, bad_kin, "p0_p1_guarded")
        self.assertFalse(res.accepted)
        self.assertIn("invalid_input", res.reasons)

        short_rois = ROIWindow(
            glabella=tr.rois.glabella[:100],
            medial_forehead=tr.rois.medial_forehead[:100],
            left_malar=tr.rois.left_malar[:100],
            right_malar=tr.rois.right_malar[:100],
        )
        res_short = evaluate_policy(short_rois, tr.kin, "p0_p1_guarded")
        self.assertFalse(res_short.accepted)
        self.assertIn("invalid_input", res_short.reasons)

    def test_determinism(self):
        t1 = generate_trial("S03_casual_nonrhythmic_speech", 7)
        t2 = generate_trial("S03_casual_nonrhythmic_speech", 7)
        self.assertEqual(t1.hr_true_bpm, t2.hr_true_bpm)
        self.assertEqual(t1.rois.glabella[:5], t2.rois.glabella[:5])
        self.assertEqual(t1.kin.d_jaw[:5], t2.kin.d_jaw[:5])


class TestFullBenchmarkGates(unittest.TestCase):
    def test_small_smoke_benchmark_runs_cleanly(self):
        rep = run_benchmark(seeds_per_scenario=3, write_json=False)
        self.assertEqual(rep["meta"]["total_trials"], len(SCENARIOS) * 3)
        self.assertFalse(rep["meta"]["microphone_used"])
        self.assertTrue(rep["meta"]["stdlib_only"])


if __name__ == "__main__":
    unittest.main()
