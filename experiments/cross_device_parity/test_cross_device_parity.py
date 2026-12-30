#!/usr/bin/env python3
"""Pure-stdlib unit & reproducibility test suite for MirrXor Cross-Device Parity Verifier (v2 · 9 Contracts)."""

from __future__ import annotations

import hashlib
import json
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

    def test_01_preregistered_nine_contract_vector_counts(self) -> None:
        subs = self.sc1["subsystems"]
        self.assertEqual(len(subs), 9)
        self.assertEqual(subs["S1_compression_guard"]["vectors"], 54)
        self.assertEqual(subs["S2_flicker_veto"]["vectors"], 46)
        self.assertEqual(subs["S3_screen_glow_gate"]["vectors"], 68)
        self.assertEqual(subs["S3_screen_glow_gate"]["evaluations"], 136)
        self.assertEqual(subs["S4_detect_awb_step"]["vectors"], 52)
        self.assertEqual(subs["S5_ble_rr_hrv_correlation"]["vectors"], 60)
        self.assertEqual(subs["S6_d7_noise_guard"]["vectors"], 72)
        self.assertEqual(subs["S7_jaw_veto"]["vectors"], 62)
        self.assertEqual(subs["S7_jaw_veto"]["evaluations"], 310)
        self.assertEqual(subs["S8_mlx_temporal_conv1d"]["vectors"], 60)
        self.assertEqual(subs["S9_main_builtin_pos_chrom_guard"]["vectors"], 66)
        self.assertEqual(self.sc1["totals"]["vectors"], 540)
        self.assertGreaterEqual(self.sc1["totals"]["vectors"], rp.MIN_VECTORS)

    def test_02_original_five_contracts_preserved_intact(self) -> None:
        subs = self.sc1["subsystems"]
        orig_keys = (
            "S1_compression_guard",
            "S2_flicker_veto",
            "S3_screen_glow_gate",
            "S4_detect_awb_step",
            "S5_ble_rr_hrv_correlation",
        )
        self.assertEqual(sum(subs[k]["vectors"] for k in orig_keys), 280)
        self.assertEqual(sum(subs[k]["evaluations"] for k in orig_keys), 348)
        self.assertEqual(sum(subs[k]["decision_checks"] for k in orig_keys), 4988)
        for key in orig_keys:
            self.assertTrue(subs[key]["passed"])
            self.assertLessEqual(subs[key]["max_abs_diff"], rp.TOLERANCE)

    def test_03_c1_exact_decision_agreement(self) -> None:
        self.assertTrue(self.sc1["criteria"]["C1_decision_agreement_100pct"])
        self.assertEqual(self.sc1["totals"]["mismatch_count"], 0)
        self.assertEqual(self.sc1["totals"]["decision_agreement_pct"], 100.0)
        for key, sub in self.sc1["subsystems"].items():
            with self.subTest(subsystem=key):
                self.assertTrue(sub["passed"], f"{key} failed: {sub['sample_mismatches']}")
                self.assertEqual(sub["decision_matches"], sub["decision_checks"])
                self.assertEqual(sub["mismatch_count"], 0)

    def test_04_c2_exact_scalar_parity_s1_to_s7_and_s9(self) -> None:
        self.assertTrue(self.sc1["criteria"]["C2_max_abs_diff_le_1e6"])
        self.assertLessEqual(self.sc1["totals"]["exact_max_abs_diff"], rp.TOLERANCE)
        self.assertEqual(self.sc1["totals"]["nan_drift_count"], 0)
        for key, sub in self.sc1["subsystems"].items():
            if key == "S8_mlx_temporal_conv1d":
                continue
            with self.subTest(subsystem=key):
                self.assertLessEqual(sub["max_abs_diff"], rp.TOLERANCE)
                self.assertEqual(sub["nan_drift_count"], 0)

    def test_05_c2_neural_float32_parity_s8(self) -> None:
        self.assertTrue(self.sc1["criteria"]["C2_neural_max_abs_diff_le_1e5"])
        s8 = self.sc1["subsystems"]["S8_mlx_temporal_conv1d"]
        self.assertTrue(s8["passed"])
        self.assertLessEqual(s8["max_abs_diff"], rp.NEURAL_TOLERANCE)
        self.assertEqual(s8["nan_drift_count"], 0)
        self.assertEqual(len(s8["bundle_sha256"]), 64)
        if s8["mlx_checked"]:
            self.assertLessEqual(s8["mlx_max_abs_diff_vs_py"], rp.NEURAL_TOLERANCE)
            self.assertLessEqual(s8["mlx_max_abs_diff_vs_js"], rp.NEURAL_TOLERANCE)

    def test_06_c3_byte_identical_idempotence(self) -> None:
        b1 = self.json_run1.read_bytes()
        b2 = self.json_run2.read_bytes()
        self.assertEqual(
            hashlib.sha256(b1).hexdigest(),
            hashlib.sha256(b2).hexdigest(),
            "Sequential runs must produce byte-identical scorecard.json",
        )
        self.assertEqual(b1, b2)

    def test_07_c4_runtime_and_rss_budget(self) -> None:
        self.assertTrue(self.tel1["c4_wall_under_30s"], f"Run 1 exceeded 30s: {self.tel1}")
        self.assertTrue(self.tel2["c4_wall_under_30s"], f"Run 2 exceeded 30s: {self.tel2}")
        self.assertTrue(self.tel1["c4_rss_under_200mb"], f"Run 1 exceeded 200MB: {self.tel1}")
        self.assertTrue(self.tel2["c4_rss_under_200mb"], f"Run 2 exceeded 200MB: {self.tel2}")

    def test_08_s6_d7_noise_guard_contract(self) -> None:
        s6 = self.sc1["subsystems"]["S6_d7_noise_guard"]
        self.assertEqual(s6["pinned_commits"], ["3c4e57e", "0692294"])
        self.assertTrue(s6["passed"])
        self.assertGreater(s6["scalar_checks"], 1500)
        self.assertLessEqual(s6["max_abs_diff"], rp.TOLERANCE)

    def test_09_s7_jaw_veto_contract(self) -> None:
        s7 = self.sc1["subsystems"]["S7_jaw_veto"]
        self.assertEqual(s7["pinned_commits"], ["1b43878", "ab886c0"])
        self.assertTrue(s7["passed"])
        self.assertEqual(s7["evaluations"], 62 * 5)
        self.assertGreater(s7["scalar_checks"], 2500)
        self.assertLessEqual(s7["max_abs_diff"], rp.TOLERANCE)

    def test_10_s9_main_builtin_and_0_255_bounds_contract(self) -> None:
        s9 = self.sc1["subsystems"]["S9_main_builtin_pos_chrom_guard"]
        self.assertEqual(s9["pinned_commits"], ["462a672", "ff7b5dc", "04641c2"])
        self.assertTrue(s9["passed"])
        self.assertTrue(all(s9["macpulse_04641c2_constant_checks"].values()))
        self.assertLessEqual(s9["max_abs_diff"], rp.TOLERANCE)

    def test_11_s9_rgb_bounds_validator_unit(self) -> None:
        valid = [[[0.0, 128.0, 255.0] for _ in range(3)] for _ in range(600)]
        self.assertTrue(rp._s9_is_valid_rgb(valid))
        bad_lo = [[[0.0, 128.0, 255.0] for _ in range(3)] for _ in range(600)]
        bad_lo[10][1][0] = -0.001
        self.assertFalse(rp._s9_is_valid_rgb(bad_lo))
        bad_hi = [[[0.0, 128.0, 255.0] for _ in range(3)] for _ in range(600)]
        bad_hi[599][2][2] = 255.001
        self.assertFalse(rp._s9_is_valid_rgb(bad_hi))
        bad_nan = [[[0.0, 128.0, 255.0] for _ in range(3)] for _ in range(600)]
        bad_nan[0][0][0] = float("nan")
        self.assertFalse(rp._s9_is_valid_rgb(bad_nan))
        self.assertFalse(rp._s9_is_valid_rgb(valid[:599]))
        self.assertFalse(rp._s9_is_valid_rgb(None))

    def test_12_staged_git_provenance_complete(self) -> None:
        self.assertEqual(len(self.sc1["staged_artifacts"]), len(rp.STAGED_SPECS))
        self.assertEqual(len(rp.STAGED_SPECS), 26)
        for k, meta in self.sc1["staged_artifacts"].items():
            self.assertEqual(len(meta["sha256"]), 64, f"Bad SHA-256 for {k}")
            self.assertGreater(int(meta["bytes"]), 0, f"Empty artifact {k}")

    def test_13_macpulse_awb_and_pos_constant_locks(self) -> None:
        awb_checks = self.sc1["subsystems"]["S4_detect_awb_step"]["macpulse_constant_checks"]
        pos_checks = self.sc1["subsystems"]["S9_main_builtin_pos_chrom_guard"]["macpulse_04641c2_constant_checks"]
        self.assertTrue(all(awb_checks.values()))
        self.assertTrue(all(pos_checks.values()))

    def test_14_nonfinite_sentinel_roundtrip(self) -> None:
        sample = {"a": float("nan"), "b": float("inf"), "c": float("-inf"), "d": [1.5, None, True]}
        encoded = json.dumps(rp.sanitize_json(sample))
        decoded = rp.revive_json(json.loads(encoded))
        self.assertTrue(decoded["a"] != decoded["a"])
        self.assertEqual(decoded["b"], float("inf"))
        self.assertEqual(decoded["c"], float("-inf"))
        self.assertEqual(decoded["d"], [1.5, None, True])

    def test_15_scorecard_markdown_rendered_cleanly(self) -> None:
        md_text = self.md_run1.read_text(encoding="utf-8")
        self.assertIn("9 Contracts", md_text)
        for sub_key in self.sc1["subsystems"].keys():
            self.assertIn(sub_key, md_text)
        self.assertNotIn("**FAIL**", md_text)

    def test_16_staging_cleanup_leaves_no_run_dirs(self) -> None:
        leftover = [p for p in self.tmp_root.iterdir() if p.name.startswith("run-")]
        self.assertEqual(leftover, [], f"Leftover run staging dirs found: {leftover}")


if __name__ == "__main__":
    unittest.main()
