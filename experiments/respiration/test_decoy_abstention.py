"""Unit and regression tests for the shoulder-decoy motion abstention prototype."""

from __future__ import annotations

import json
import math
import random
import unittest
from pathlib import Path

try:
    from experiments.respiration import decoy_eval, estimator
    from experiments.respiration.synthetic_eval import (
        _generate_quiet_waveform,
        _generate_speech_waveform,
    )
except ImportError:
    import decoy_eval  # type: ignore[no-redef]
    import estimator  # type: ignore[no-redef]
    from synthetic_eval import (  # type: ignore[no-redef]
        _generate_quiet_waveform,
        _generate_speech_waveform,
    )

BASE_DIR = Path(__file__).resolve().parent


def _render_sequence(disps, seed: int = 101):
    rng = random.Random(seed)
    return [decoy_eval._render_patch(d, rng) for d in disps]


class MotionAbstentionUnitTests(unittest.TestCase):
    def test_fixes_exact_08b9e43_nonrigid_shoulder_bob_failure(self) -> None:
        """Directly reproduces 08b9e43 sync_eval.py silent_nod_decoy_nonrigid_limit."""
        fps = 15.0
        n = int(round(60.0 * fps)) + 1
        ts = [i / fps for i in range(n)]
        rng = random.Random(20261229)

        # Match 08b9e43: quiet 9.5/21.5/10.5 bpm (0.36 px) + 0.78 px bob at 15 or 17 bpm
        cases = [(9.5, 15.0), (21.5, 15.0), (10.5, 17.0), (22.5, 17.0)]
        hyb_errs = []
        for idx, (true_bpm, bob_bpm) in enumerate(cases):
            resp, _ = _generate_quiet_waveform(ts, true_bpm, 0.36, phase=0.4 + idx)
            sway = [0.02 * math.sin(2.0 * math.pi * 0.05 * t) for t in ts]
            bob = [0.78 * math.sin(2.0 * math.pi * (bob_bpm / 60.0) * t + 1.1) for t in ts]
            dl = [r + s + b for r, s, b in zip(resp, sway, bob)]
            dr = [0.96 * r + s + b for r, s, b in zip(resp, sway, bob)]
            lf = [decoy_eval._render_patch(d, rng) for d in dl]
            rf = [decoy_eval._render_patch(d, rng) for d in dr]
            ref = [decoy_eval._render_patch(d, rng) for d in sway]

            hyb = estimator.estimate_compensated_onset_hybrid(ts, lf, rf, rigid_ref=ref)
            self.assertIsNotNone(hyb["bpm"])
            hyb_errs.append(abs(float(hyb["bpm"]) - true_bpm))

            gated = estimator.estimate_motion_abstention_hybrid(ts, lf, rf, rigid_ref=ref)
            self.assertIsNone(gated["bpm"])
            self.assertIn("excess_shoulder_excursion", gated["reasons"])
            self.assertIn("excess_downward_velocity", gated["reasons"])

        # Baseline fails badly while 3-ROI prototype abstains on 100% of cases
        self.assertGreater(sum(hyb_errs) / len(hyb_errs), 2.5)

    def test_gate2_dual_tone_catches_matched_amp_bob_where_amp_cap_fails(self) -> None:
        fps = 15.0
        n = int(round(60.0 * fps)) + 1
        ts = [i / fps for i in range(n)]
        resp, _ = _generate_quiet_waveform(ts, target_bpm=10.2, amp_px=0.35, phase=0.2)
        bob, _ = _generate_quiet_waveform(ts, target_bpm=15.6, amp_px=0.37, phase=1.7)
        sway = [0.02 * math.sin(2.0 * math.pi * 0.05 * t) for t in ts]
        dl = [r + s + b for r, s, b in zip(resp, sway, bob)]
        dr = [0.96 * r + s + b for r, s, b in zip(resp, sway, bob)]

        lf = _render_sequence(dl, seed=11)
        rf = _render_sequence(dr, seed=12)
        ref = _render_sequence(sway, seed=13)

        amp_only = estimator.estimate_amplitude_cap_hybrid(ts, lf, rf, rigid_ref=ref)
        self.assertIsNotNone(amp_only["bpm"])  # naive RMS cap misses matched-amplitude bob

        gated = estimator.estimate_motion_abstention_hybrid(ts, lf, rf, rigid_ref=ref)
        self.assertIsNone(gated["bpm"])
        self.assertIn("competing_periodic_motion", gated["reasons"])

    def test_preserves_genuine_speech_and_quiet_breathing_with_diagnostics(self) -> None:
        fps = 15.0
        n = int(round(60.0 * fps)) + 1
        ts = [i / fps for i in range(n)]
        rng = random.Random(20270909)
        resp, ref_bpm = _generate_speech_waveform(ts, rng, mean_ibi_s=4.4, amp_px=0.38)
        sway = [1.0 * math.sin(2.0 * math.pi * 0.30 * t + 0.5) for t in ts]
        dl = [r + s for r, s in zip(resp, sway)]
        dr = [0.95 * r + s for r, s in zip(resp, sway)]
        dc = [1.15 * r + s for r, s in zip(decoy_eval._lag_series(resp, 1), sway)]

        lf = [decoy_eval._render_patch(d, rng) for d in dl]
        rf = [decoy_eval._render_patch(d, rng) for d in dr]
        ref = [decoy_eval._render_patch(d, rng) for d in sway]
        cf = [decoy_eval._render_patch(d, rng) for d in dc]

        res3 = estimator.estimate_motion_abstention_hybrid(ts, lf, rf, rigid_ref=ref)
        res4 = estimator.estimate_motion_abstention_hybrid(
            ts, lf, rf, rigid_ref=ref, upper_chest=cf
        )
        self.assertIsNotNone(res3["bpm"])
        self.assertIsNotNone(res4["bpm"])
        self.assertLess(abs(float(res3["bpm"]) - ref_bpm), 1.5)
        self.assertEqual(res3["bpm"], res4["bpm"])
        self.assertEqual(res3["diagnostics"]["mode"], "3roi_kinematic")
        self.assertEqual(res4["diagnostics"]["mode"], "4roi_chest_coupled")
        self.assertGreater(res4["diagnostics"]["shoulder_chest_coherence"], 0.85)

    def test_null_and_invalid_chest_roi_handled_honestly(self) -> None:
        fps = 15.0
        n = int(round(60.0 * fps)) + 1
        ts = [i / fps for i in range(n)]
        resp, _ = _generate_quiet_waveform(ts, 14.0, 0.35, 0.0)
        lf = _render_sequence(resp, seed=21)
        rf = _render_sequence(resp, seed=22)
        flat_chest = [[[120.0, 120.0] for _ in range(16)] for _ in range(n)]

        res = estimator.estimate_motion_abstention_hybrid(ts, lf, rf, upper_chest=flat_chest)
        self.assertIsNone(res["bpm"])
        self.assertIn("low_chest_roi_quality", res["reasons"])


class NewSeedDecoyBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.report = decoy_eval.run_decoy_benchmark(
            seeds=decoy_eval.DEFAULT_NEW_SEEDS, trials_per_seed=4
        )

    def test_pinned_decoy_results_match_recomputed_new_seed_benchmark(self) -> None:
        pinned_path = BASE_DIR / "decoy_results.json"
        self.assertTrue(pinned_path.exists(), "decoy_results.json must be generated and committed")
        pinned = json.loads(pinned_path.read_text(encoding="utf-8"))
        self.assertEqual(pinned, self.report)
        self.assertTrue(pinned["synthetic_only"])
        self.assertFalse(pinned["hardware_tested"])
        self.assertNotIn(20261229, pinned["seeds"])

    def test_genuine_overlapping_frequency_retention_and_accuracy(self) -> None:
        for cond, max_mae in (
            ("genuine_quiet_overlap_freq", 0.25),
            ("genuine_speech_overlap_freq", 1.25),
            ("genuine_rigid_nod_control", 0.25),
        ):
            ms = self.report["conditions"][cond]["methods"]
            for m_name in decoy_eval.METHOD_NAMES:
                self.assertEqual(ms[m_name]["retained_coverage"], 1.0, f"{cond}/{m_name}")
                self.assertLess(ms[m_name]["mae_bpm"], max_mae, f"{cond}/{m_name}")
                if ms[m_name]["decoy_lock_rate"] is not None:
                    self.assertEqual(ms[m_name]["decoy_lock_rate"], 0.0)

    def test_08b9e43_and_speech_nonrigid_bobs_blocked_across_new_seeds(self) -> None:
        for cond in ("decoy_08b9e43_nonrigid_bob", "decoy_speech_nonrigid_bob"):
            ms = self.report["conditions"][cond]["methods"]
            # Baseline fails with >4 bpm MAE
            self.assertEqual(ms["compensated_onset_hybrid"]["retained_coverage"], 1.0)
            self.assertGreater(ms["compensated_onset_hybrid"]["mae_bpm"], 4.0)
            # Predeclared 3-ROI and 4-ROI prototypes abstain completely
            for gated_name in ("motion_abstention_hybrid", "chest_coupled_abstention_hybrid"):
                self.assertEqual(ms[gated_name]["retained_coverage"], 0.0)
                self.assertEqual(ms[gated_name]["decoy_lock_rate"], 0.0)
                self.assertEqual(ms[gated_name]["bad_emission_rate_over_2_5_bpm"], 0.0)

    def test_matched_amplitude_interference_separates_3roi_from_naive_amp_cap(self) -> None:
        for cond in ("decoy_matched_amp_distinct_freq", "decoy_matched_amp_near_freq"):
            ms = self.report["conditions"][cond]["methods"]
            # Naive amplitude cap fails to abstain and emits >4 bpm MAE
            self.assertEqual(ms["amplitude_cap_only"]["retained_coverage"], 1.0)
            self.assertGreater(ms["amplitude_cap_only"]["mae_bpm"], 4.0)
            # Predeclared 3-ROI and 4-ROI prototypes abstain 100%
            self.assertEqual(ms["motion_abstention_hybrid"]["retained_coverage"], 0.0)
            self.assertEqual(ms["chest_coupled_abstention_hybrid"]["retained_coverage"], 0.0)

    def test_identifiability_limits_and_coverage_tradeoffs_are_explicitly_verified(self) -> None:
        # Tradeoff 1: High-amplitude genuine breathing hurts 3-ROI coverage; 4-ROI retains 100%
        deep = self.report["conditions"]["genuine_deep_breathing_high_amp"]["methods"]
        self.assertLess(deep["motion_abstention_hybrid"]["retained_coverage"], 0.5)
        self.assertEqual(deep["chest_coupled_abstention_hybrid"]["retained_coverage"], 1.0)
        self.assertLess(deep["chest_coupled_abstention_hybrid"]["mae_bpm"], 0.25)

        # Tradeoff 2: Weak sternum / apical breathing hurts 4-ROI coverage; 3-ROI retains 100%
        apical = self.report["conditions"]["genuine_apical_weak_chest"]["methods"]
        self.assertEqual(apical["motion_abstention_hybrid"]["retained_coverage"], 1.0)
        self.assertEqual(apical["chest_coupled_abstention_hybrid"]["retained_coverage"], 0.0)

        # Limit 3: Dominant single-tone & speech-mimic isolated shrugs break 3-ROI (>10% lock), caught by 4-ROI
        for cond in ("decoy_matched_amp_dominant_overlap", "decoy_asymmetric_shrug_speech_mimic"):
            ms = self.report["conditions"][cond]["methods"]
            self.assertGreater(ms["motion_abstention_hybrid"]["decoy_lock_rate"], 0.10)
            self.assertEqual(ms["chest_coupled_abstention_hybrid"]["retained_coverage"], 0.0)
            self.assertEqual(ms["chest_coupled_abstention_hybrid"]["decoy_lock_rate"], 0.0)

        # Limit 4: Coupled whole-torso heave breaks BOTH 3-ROI and 4-ROI (>10% lock)
        torso = self.report["conditions"]["decoy_coupled_torso_heave_limit"]["methods"]
        self.assertGreater(torso["motion_abstention_hybrid"]["decoy_lock_rate"], 0.10)
        self.assertGreater(torso["chest_coupled_abstention_hybrid"]["decoy_lock_rate"], 0.10)


if __name__ == "__main__":
    unittest.main()
