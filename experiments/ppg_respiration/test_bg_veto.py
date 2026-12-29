"""Unit and regression tests for background/ambient spill veto & multi-ROI coherence.

Extends `test_ppg_respiration.py` without modifying or weakening any existing
assertions in the frozen 120-trial 865f6cf suite.

Verifies:
  - Predeclared Commit-1 BG-veto protocol schema & completeness (252 combined trials)
  - Honest usability/null rejection for dark, saturated, frozen, or missing BG/sub-ROIs
  - Clean 8-24 bpm invariance across normal, static dim, static bright + uneven-DC walls
  - Candidate-locked BG veto does not false-veto off-frequency achromatic wall flicker
  - Shared sway-chromatic spill dose-response (30%, 10%, 2% closed -> 0% FAR; 0% spill limit)
  - Static uneven lighting + sway (0% wall spill): both phase-divergence and specular-gradient subtypes
  - Strict intersection zero-regression guarantee on torso/shrug decoys & low-SNR pulse
  - Exact pinned determinism of `bg_veto_results.json` and per-seed consistency
"""

from __future__ import annotations

import json
import math
import unittest
from pathlib import Path

try:
    from experiments.ppg_respiration import (
        bg_veto_benchmark,
        bg_veto_estimators,
        bg_veto_fixtures,
        bg_veto_protocol,
    )
except ImportError:
    import bg_veto_benchmark  # type: ignore[no-redef]
    import bg_veto_estimators  # type: ignore[no-redef]
    import bg_veto_fixtures  # type: ignore[no-redef]
    import bg_veto_protocol  # type: ignore[no-redef]

BASE_DIR = Path(__file__).resolve().parent


class BGVetoAndMultiROIUnitTests(unittest.TestCase):
    def test_bg_veto_protocol_schema_and_predeclared_completeness(self) -> None:
        exported = bg_veto_protocol.export_bg_veto_protocol()
        self.assertEqual(exported["schema"], "mirrxor-ppg-respiration-bg-veto-protocol/1")
        self.assertEqual(exported["extends_base_protocol"], "mirrxor-ppg-respiration-protocol/1")
        self.assertEqual(len(exported["scenario_order"]), 11)
        self.assertEqual(len(exported["candidate_estimators"]), 7)
        self.assertEqual(len(exported["hypotheses"]), 5)
        self.assertEqual(len(exported["seeds"]), 3)
        self.assertEqual(exported["new_suite_total_trials"], 132)
        self.assertEqual(exported["combined_total_trials_with_base"], 252)
        for sc in exported["scenario_order"]:
            self.assertIn(sc, exported["scenario_specs"])
            self.assertIn(sc, exported["predictions"])

    def test_background_veto_rejects_unusable_dark_saturated_frozen_bg_rois(self) -> None:
        ts = tuple(i / 30.0 for i in range(1801))
        face = tuple(
            (180.0 + 0.3 * math.sin(0.5 * i), 135.0 + 0.4 * math.sin(0.5 * i), 110.0)
            for i in range(len(ts))
        )

        # Dark / unlit background
        dark_bg = tuple((3.0 + 0.05 * math.sin(i), 3.0, 3.0) for i in range(len(ts)))
        res_dark = bg_veto_estimators.evaluate_background_reference_veto(ts, dark_bg, face, 15.0)
        self.assertFalse(res_dark["usable"])
        self.assertIn("bg_roi_dark", res_dark["reasons"])

        # Saturated / clipped background
        sat_bg = tuple((253.0 + 0.05 * math.sin(i), 253.0, 253.0) for i in range(len(ts)))
        res_sat = bg_veto_estimators.evaluate_background_reference_veto(ts, sat_bg, face, 15.0)
        self.assertFalse(res_sat["usable"])
        self.assertIn("bg_roi_saturated", res_sat["reasons"])

        # Frozen background
        frozen_bg = tuple((120.0, 120.0, 120.0) for _ in range(len(ts)))
        res_frz = bg_veto_estimators.evaluate_background_reference_veto(ts, frozen_bg, face, 15.0)
        self.assertFalse(res_frz["usable"])
        self.assertIn("bg_roi_frozen", res_frz["reasons"])

        # Short window
        res_short = bg_veto_estimators.evaluate_background_reference_veto(
            ts[:600], face[:600], face[:600], 15.0
        )
        self.assertFalse(res_short["usable"])
        self.assertIn("bg_roi_short_window", res_short["reasons"])

    def test_multi_roi_rejects_missing_or_corrupt_sub_rois(self) -> None:
        ts = tuple(i / 30.0 for i in range(1801))
        ok = tuple(
            (180.0 + 0.3 * math.sin(0.5 * i), 135.0 + 0.4 * math.sin(0.5 * i), 110.0)
            for i in range(len(ts))
        )
        # Missing right_cheek
        res_missing = bg_veto_estimators.evaluate_multi_roi_coherence(
            ts, {"forehead": ok, "left_cheek": ok}, 15.0
        )
        self.assertFalse(res_missing["usable"])
        self.assertTrue(res_missing["veto"])
        self.assertIn("missing_facial_roi_right_cheek", res_missing["reasons"])

        # Frozen forehead ROI
        frozen = tuple((150.0, 120.0, 100.0) for _ in range(len(ts)))
        res_frz = bg_veto_estimators.evaluate_multi_roi_coherence(
            ts, {"forehead": frozen, "left_cheek": ok, "right_cheek": ok}, 15.0
        )
        self.assertFalse(res_frz["usable"])
        self.assertTrue(res_frz["veto"])
        self.assertIn("multi_roi_forehead_frozen", res_frz["reasons"])

    def test_clean_breathing_static_normal_dim_bright_and_uneven_dc_preserved(self) -> None:
        for sc in (
            "clean_resting_8_24_bpm_static_normal",
            "clean_resting_8_24_bpm_static_dim_bg",
            "clean_resting_8_24_bpm_static_bright_bg",
        ):
            fx = bg_veto_fixtures.generate_bg_veto_trial_fixture(sc, trial_idx=1, seed=20270703 + 17)
            row = bg_veto_benchmark.evaluate_bg_veto_trial(fx)
            for m_name in (
                "fusion_strict_veto",
                "fusion_bg_ref_veto",
                "fusion_multi_roi_veto",
                "fusion_bg_multi_roi_strict_veto",
            ):
                pred = row["methods"][m_name]["bpm"]
                self.assertIsNotNone(pred, f"{m_name} falsely vetoed {sc}")
                self.assertLess(abs(float(pred) - fx.belt_reference_bpm), 0.75)

    def test_achromatic_off_frequency_bg_flicker_does_not_false_veto_clean_rr(self) -> None:
        # Clean breathing at ~10 bpm while a background screen flickers at 16 bpm:
        # candidate-locked BG veto checks ~10 bpm, NOT 16 bpm, so clean RR survives.
        fx = bg_veto_fixtures.generate_bg_veto_trial_fixture(
            "clean_resting_8_24_bpm_static_normal", trial_idx=0, seed=20270703
        )
        self.assertLess(fx.belt_reference_bpm, 12.0)
        flicker_hz = 16.0 / 60.0
        off_freq_bg = tuple(
            (
                r * (1.0 + 0.015 * math.sin(2.0 * math.pi * flicker_hz * t)),
                g * (1.0 + 0.015 * math.sin(2.0 * math.pi * flicker_hz * t)),
                b * (1.0 + 0.015 * math.sin(2.0 * math.pi * flicker_hz * t)),
            )
            for t, (r, g, b) in zip(fx.rgb_timestamps_s, fx.bg_rgb_series)
        )
        bg_eval = bg_veto_estimators.evaluate_background_reference_veto(
            fx.rgb_timestamps_s, off_freq_bg, fx.rgb_series, fx.belt_reference_bpm
        )
        self.assertTrue(bg_eval["usable"])
        self.assertFalse(bg_eval["veto"])

    def test_spill_dose_response_30_10_2_and_0pct_limit(self) -> None:
        spill_cases = (
            ("shared_sway_chromatic_spill_30pct", 6),
            ("shared_sway_chromatic_spill_10pct", 7),
            ("shared_sway_chromatic_spill_2pct", 8),
        )
        for sc, c_idx in spill_cases:
            fx = bg_veto_fixtures.generate_bg_veto_trial_fixture(
                sc, trial_idx=0, seed=20270703 + c_idx * 1013
            )
            row = bg_veto_benchmark.evaluate_bg_veto_trial(fx)
            # Baseline strict veto & multi-ROI-only fail on spatially uniform flicker
            self.assertIsNotNone(row["methods"]["fusion_strict_veto"]["bpm"])
            self.assertIsNotNone(row["methods"]["fusion_multi_roi_veto"]["bpm"])
            # BG ref veto & combined strict veto block all three spill levels
            self.assertIsNone(row["methods"]["fusion_bg_ref_veto"]["bpm"], f"BG veto missed {sc}")
            self.assertIn("bg_ambient_spill_veto", row["methods"]["fusion_bg_ref_veto"]["reasons"])
            self.assertIsNone(row["methods"]["fusion_bg_multi_roi_strict_veto"]["bpm"])

        # 0% spill spatially uniform face-only illumination + sway: exact identifiability limit
        fx0 = bg_veto_fixtures.generate_bg_veto_trial_fixture(
            "shared_sway_chromatic_spill_0pct_limit", trial_idx=0, seed=20270703 + 10 * 1013
        )
        row0 = bg_veto_benchmark.evaluate_bg_veto_trial(fx0)
        for m_name in (
            "fusion_strict_veto",
            "fusion_bg_ref_veto",
            "fusion_multi_roi_veto",
            "fusion_bg_multi_roi_strict_veto",
        ):
            pred = row0["methods"][m_name]["bpm"]
            self.assertIsNotNone(pred)
            self.assertLess(abs(float(pred) - float(fx0.decoy_or_artifact_bpm)), 1.5)

    def test_static_uneven_lighting_with_sway_both_phase_and_specular_subtypes(self) -> None:
        # Subtype A (trial_idx=0): lateral/yaw sway -> phase divergence + low spatial corr
        fx_a = bg_veto_fixtures.generate_bg_veto_trial_fixture(
            "static_uneven_lighting_with_sway", trial_idx=0, seed=20270703 + 9 * 1013
        )
        row_a = bg_veto_benchmark.evaluate_bg_veto_trial(fx_a)
        self.assertIsNotNone(row_a["methods"]["fusion_strict_veto"]["bpm"])
        self.assertIsNotNone(row_a["methods"]["fusion_bg_ref_veto"]["bpm"])
        self.assertIsNone(row_a["methods"]["fusion_multi_roi_veto"]["bpm"])
        self.assertIn("multi_roi_phase_divergence", row_a["methods"]["fusion_multi_roi_veto"]["reasons"])
        self.assertIsNone(row_a["methods"]["fusion_bg_multi_roi_strict_veto"]["bpm"])

        # Subtype B (trial_idx=1): forward/pitch specular highlight -> in-phase ROIs caught by gradient + chromaticity
        fx_b = bg_veto_fixtures.generate_bg_veto_trial_fixture(
            "static_uneven_lighting_with_sway", trial_idx=1, seed=20270703 + 9 * 1013 + 47
        )
        row_b = bg_veto_benchmark.evaluate_bg_veto_trial(fx_b)
        self.assertIsNotNone(row_b["methods"]["fusion_strict_veto"]["bpm"])
        self.assertIsNotNone(row_b["methods"]["fusion_bg_ref_veto"]["bpm"])
        self.assertIsNone(row_b["methods"]["fusion_multi_roi_veto"]["bpm"])
        reasons_b = row_b["methods"]["fusion_multi_roi_veto"]["reasons"]
        self.assertNotIn("multi_roi_phase_divergence", reasons_b)
        self.assertIn("multi_roi_specular_gradient_excess", reasons_b)
        self.assertIn("multi_roi_chromatic_dispersion", reasons_b)
        self.assertIsNone(row_b["methods"]["fusion_bg_multi_roi_strict_veto"]["bpm"])

    def test_strict_intersection_guarantees_zero_regression_on_decoys_and_low_snr(self) -> None:
        for sc in (
            "whole_torso_sway_heave_decoy",
            "symmetric_shoulder_shrug_decoy",
            "low_snr_facial_pulse",
        ):
            fx = bg_veto_fixtures.generate_bg_veto_trial_fixture(sc, trial_idx=0, seed=20270703 + 303)
            row = bg_veto_benchmark.evaluate_bg_veto_trial(fx)
            self.assertIsNone(row["methods"]["fusion_strict_veto"]["bpm"])
            self.assertIsNone(row["methods"]["fusion_bg_ref_veto"]["bpm"])
            self.assertIsNone(row["methods"]["fusion_multi_roi_veto"]["bpm"])
            self.assertIsNone(row["methods"]["fusion_bg_multi_roi_strict_veto"]["bpm"])


class PinnedBGVetoBenchmarkRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pinned = json.loads((BASE_DIR / "bg_veto_results.json").read_text(encoding="utf-8"))
        cls.recomputed = bg_veto_benchmark.run_bg_veto_benchmark()

    def test_pinned_bg_veto_results_match_recomputed_deterministically(self) -> None:
        self.assertEqual(
            bg_veto_benchmark._strip_runtimes_for_determinism(self.pinned),
            bg_veto_benchmark._strip_runtimes_for_determinism(self.recomputed),
        )

    def test_all_six_predeclared_bg_veto_gates_pass(self) -> None:
        gates = self.recomputed["gate_evaluation"]
        for gate_name, gate_res in gates.items():
            self.assertTrue(gate_res["passed"], f"Predeclared gate {gate_name} failed: {gate_res}")

        sc = self.recomputed["scenarios"]
        # Exact quantified headline invariants
        for spill_sc in (
            "shared_sway_chromatic_spill_30pct",
            "shared_sway_chromatic_spill_10pct",
            "shared_sway_chromatic_spill_2pct",
        ):
            self.assertGreaterEqual(
                sc[spill_sc]["methods"]["fusion_strict_veto"]["decoy_false_accept_rate"], 0.80
            )
            self.assertEqual(
                sc[spill_sc]["methods"]["fusion_bg_ref_veto"]["decoy_false_accept_rate"], 0.0
            )
            self.assertEqual(
                sc[spill_sc]["methods"]["fusion_bg_multi_roi_strict_veto"]["decoy_false_accept_rate"],
                0.0,
            )

        self.assertEqual(
            sc["static_uneven_lighting_with_sway"]["methods"]["fusion_bg_multi_roi_strict_veto"][
                "decoy_false_accept_rate"
            ],
            0.0,
        )
        self.assertEqual(
            sc["whole_torso_sway_heave_decoy"]["methods"]["fusion_bg_multi_roi_strict_veto"][
                "decoy_false_accept_rate"
            ],
            0.0,
        )
        self.assertEqual(
            sc["symmetric_shoulder_shrug_decoy"]["methods"]["fusion_bg_multi_roi_strict_veto"][
                "decoy_false_accept_rate"
            ],
            0.0,
        )
        self.assertEqual(
            sc["shared_sway_chromatic_spill_0pct_limit"]["methods"][
                "fusion_bg_multi_roi_strict_veto"
            ]["decoy_false_accept_rate"],
            1.0,
        )

    def test_per_seed_consistency_across_all_three_fresh_seeds(self) -> None:
        audit = self.recomputed["per_seed_audit"]
        self.assertEqual(set(audit.keys()), {"20270703", "20270810", "20270917"})
        for seed_key, sc_map in audit.items():
            for clean_sc in (
                "clean_resting_8_24_bpm_static_normal",
                "clean_resting_8_24_bpm_static_dim_bg",
                "clean_resting_8_24_bpm_static_bright_bg",
            ):
                m = sc_map[clean_sc]["fusion_bg_multi_roi_strict_veto"]
                self.assertEqual(m["retained_coverage"], 1.0, f"seed {seed_key} {clean_sc} cov drop")
                self.assertLess(m["mae_bpm"], 0.25, f"seed {seed_key} {clean_sc} MAE high")
            for closed_sc in (
                "shared_sway_chromatic_spill_30pct",
                "shared_sway_chromatic_spill_10pct",
                "shared_sway_chromatic_spill_2pct",
                "static_uneven_lighting_with_sway",
            ):
                self.assertEqual(
                    sc_map[closed_sc]["fusion_bg_multi_roi_strict_veto"]["decoy_false_accept_rate"],
                    0.0,
                    f"seed {seed_key} {closed_sc} non-zero FAR",
                )
            self.assertEqual(
                sc_map["shared_sway_chromatic_spill_0pct_limit"]["fusion_bg_multi_roi_strict_veto"][
                    "decoy_false_accept_rate"
                ],
                1.0,
                f"seed {seed_key} 0% spill limit unexpectedly changed",
            )


if __name__ == "__main__":
    unittest.main()
