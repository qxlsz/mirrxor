#!/usr/bin/env python3
"""Pure-stdlib unit & reproducibility test suite for MirrXor Cross-Device Parity Verifier."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from experiments.cross_device_parity import run_parity as rp

HERE = Path(__file__).resolve().parent


class TestCrossDeviceParityVerifier(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp_root = rp._resolve_tmp_root()
        cls.tmp_root.mkdir(parents=True, exist_ok=True)
        cls.run_dir = Path(tempfile.mkdtemp(prefix="ut-", dir=str(cls.tmp_root)))
        cls.json_run1 = cls.run_dir / "scorecard_run1.json"
        cls.md_run1 = cls.run_dir / "SCORECARD_run1.md"
        cls.json_run2 = cls.run_dir / "scorecard_run2.json"
        cls.md_run2 = cls.run_dir / "SCORECARD_run2.md"

        cls.sc1, cls.tel1 = rp.run_verifier(
            write_scorecard=True,
            scorecard_json_path=cls.json_run1,
            scorecard_md_path=cls.md_run1,
        )
        cls.sc2, cls.tel2 = rp.run_verifier(
            write_scorecard=True,
            scorecard_json_path=cls.json_run2,
            scorecard_md_path=cls.md_run2,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.run_dir, ignore_errors=True)

    def test_preregistered_vector_counts(self) -> None:
        subs = self.sc1["subsystems"]
        self.assertEqual(len(subs), 5)
        self.assertEqual(subs["S1_compression_guard"]["vectors"], 54)
        self.assertEqual(subs["S2_flicker_veto"]["vectors"], 46)
        self.assertEqual(subs["S3_screen_glow_gate"]["vectors"], 68)
        self.assertEqual(subs["S3_screen_glow_gate"]["evaluations"], 136)
        self.assertEqual(subs["S4_detect_awb_step"]["vectors"], 52)
        self.assertEqual(subs["S5_ble_rr_hrv_correlation"]["vectors"], 60)
        self.assertEqual(self.sc1["totals"]["vectors"], 280)
        self.assertGreaterEqual(self.sc1["totals"]["vectors"], 250)

    def test_c1_exact_decision_agreement(self) -> None:
        self.assertTrue(self.sc1["criteria"]["C1_decision_agreement_100pct"])
        self.assertEqual(self.sc1["totals"]["mismatch_count"], 0)
        self.assertEqual(self.sc1["totals"]["decision_agreement_pct"], 100.0)
        for key, sub in self.sc1["subsystems"].items():
            with self.subTest(subsystem=key):
                self.assertTrue(sub["passed"], f"{key} failed: {sub['sample_mismatches']}")
                self.assertEqual(sub["decision_matches"], sub["decision_checks"])
                self.assertEqual(sub["mismatch_count"], 0)

    def test_c2_scalar_parity_and_zero_nan_drift(self) -> None:
        self.assertTrue(self.sc1["criteria"]["C2_max_abs_diff_le_1e6"])
        self.assertLessEqual(self.sc1["totals"]["max_abs_diff"], rp.TOLERANCE)
        self.assertEqual(self.sc1["totals"]["nan_drift_count"], 0)
        self.assertGreater(self.sc1["totals"]["scalar_checks"], 1000)

    def test_c3_byte_identical_idempotence(self) -> None:
        b1 = self.json_run1.read_bytes()
        b2 = self.json_run2.read_bytes()
        self.assertEqual(
            hashlib.sha256(b1).hexdigest(),
            hashlib.sha256(b2).hexdigest(),
            "Sequential runs must produce byte-identical scorecard.json",
        )
        self.assertEqual(b1, b2)

    def test_c4_runtime_and_rss_budget(self) -> None:
        self.assertTrue(self.tel1["c4_wall_under_20s"], f"Run 1 exceeded 20s: {self.tel1}")
        self.assertTrue(self.tel2["c4_wall_under_20s"], f"Run 2 exceeded 20s: {self.tel2}")
        self.assertTrue(self.tel1["c4_rss_under_180mb"], f"Run 1 exceeded 180MB: {self.tel1}")
        self.assertTrue(self.tel2["c4_rss_under_180mb"], f"Run 2 exceeded 180MB: {self.tel2}")

    def test_provenance_and_macpulse_constants(self) -> None:
        self.assertEqual(len(self.sc1["staged_artifacts"]), len(rp.STAGED_SPECS))
        for k, meta in self.sc1["staged_artifacts"].items():
            self.assertEqual(len(meta["sha256"]), 64, f"Bad SHA-256 for {k}")
        const_checks = self.sc1["subsystems"]["S4_detect_awb_step"]["macpulse_constant_checks"]
        self.assertTrue(all(const_checks.values()))

    def test_nonfinite_sentinel_roundtrip(self) -> None:
        sample = {"a": float("nan"), "b": float("inf"), "c": float("-inf"), "d": [1.5, None, True]}
        encoded = json.dumps(rp.sanitize_json(sample))
        decoded = rp.revive_json(json.loads(encoded))
        self.assertTrue(decoded["a"] != decoded["a"])
        self.assertEqual(decoded["b"], float("inf"))
        self.assertEqual(decoded["c"], float("-inf"))
        self.assertEqual(decoded["d"], [1.5, None, True])

    def test_staging_cleanup_leaves_no_run_dirs(self) -> None:
        leftover = [p for p in self.tmp_root.iterdir() if p.name.startswith("run-")]
        self.assertEqual(leftover, [], f"Leftover run staging dirs found: {leftover}")


if __name__ == "__main__":
    unittest.main()
