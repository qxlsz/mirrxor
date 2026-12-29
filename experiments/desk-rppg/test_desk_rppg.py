"""Unit tests for MirrXor Sprint 01 Trial 1 desk-rPPG artifacts."""

import math
import unittest

from desk_rppg_check import (
    analyze_window,
    run_synthetic_suite,
    validate_candidates,
)


class DeskRppgTests(unittest.TestCase):
    def test_candidates_catalog_valid_and_disjoint_from_registry(self):
        summary = validate_candidates()
        self.assertTrue(summary["disjoint_from_registry"])
        self.assertGreaterEqual(summary["candidate_count"], 18)
        self.assertGreaterEqual(summary["by_access_tier"].get("open_direct", 0), 9)
        # Ensure both English and Chinese-region datasets are represented
        langs = summary["by_language_region"]
        self.assertGreater(langs.get("en", 0), 0)
        self.assertGreater(langs.get("zh", 0) + langs.get("zh_en", 0), 0)

    def test_stdlib_pos_matches_mirror_84bpm_fixture(self):
        # Mirrors test_mirror.py: 1.4 Hz (84 BPM) sine wave on green channel
        batch = [
            (i / 30.0, (160.0, 120.0 + math.sin(2.0 * math.pi * 1.4 * (i / 30.0)), 90.0), (), 0.0)
            for i in range(600)
        ]
        res = analyze_window(batch, motion_guard=False)
        self.assertEqual(res["pos_bpm"], 84)
        self.assertEqual(res["reasons"], [])

    def test_synthetic_decisive_desk_motion_suite(self):
        report = run_synthetic_suite()
        self.assertTrue(report["synthetic_fixture_only"])
        by_name = {row["scenario"]: row for row in report["scenarios"]}

        # 1. Clean seated desk baseline: both exact at 72 BPM
        clean = by_name["clean_seated_72bpm"]
        self.assertEqual(clean["baseline_pos_bpm"], 72)
        self.assertEqual(clean["guarded_pos_bpm"], 72)
        self.assertEqual(clean["baseline_abs_err_bpm"], 0)

        # 2. Decisive confounder: subtle in-band 1.8 Hz (108 BPM) typing oscillation
        # Baseline POS falsely accepts and locks onto 108 BPM (+36 BPM error);
        # Motion-coherence guard abstains cleanly with motion_harmonic_lock.
        conf = by_name["typing_cadence_confounder_108bpm"]
        self.assertEqual(conf["baseline_pos_bpm"], 108)
        self.assertEqual(conf["baseline_abs_err_bpm"], 36)
        self.assertEqual(conf["baseline_reasons"], [])
        self.assertIsNone(conf["guarded_pos_bpm"])
        self.assertEqual(conf["guarded_motion_peak_bpm"], 108)
        self.assertEqual(conf["guarded_reasons"], ["motion_harmonic_lock"])

        # 3. Out-of-band 4.2 Hz typing micro-jitter: both recover 72 BPM cleanly
        oob = by_name["typing_out_of_band_4p2hz"]
        self.assertEqual(oob["baseline_pos_bpm"], 72)
        self.assertEqual(oob["guarded_pos_bpm"], 72)
        self.assertEqual(oob["guarded_reasons"], [])

        # 4. 300 ms keyboard-glance dropout triggers gap gate
        gap = by_name["keyboard_glance_gap_300ms"]
        self.assertIsNone(gap["baseline_pos_bpm"])
        self.assertIn("gap", gap["baseline_reasons"])
        self.assertIn("gap", gap["guarded_reasons"])

        # 5. Large head turn triggers motion gate
        turn = by_name["large_head_turn_rgb_jump"]
        self.assertIsNone(turn["baseline_pos_bpm"])
        self.assertIn("motion", turn["baseline_reasons"])
        self.assertIn("motion", turn["guarded_reasons"])

        # 6. Frozen frame triggers insufficient_signal
        frozen = by_name["frozen_frame_control"]
        self.assertIsNone(frozen["baseline_pos_bpm"])
        self.assertEqual(frozen["baseline_reasons"], ["insufficient_signal"])
        self.assertEqual(frozen["guarded_reasons"], ["insufficient_signal"])


if __name__ == "__main__":
    unittest.main()
