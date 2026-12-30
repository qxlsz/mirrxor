"""Unit, invariant, fairness, and zero-bypass tests for experiments/preflight_fusion.

Pure Python 3 stdlib unittest suite (>= 16 tests).
"""

from __future__ import annotations

import unittest

from experiments.preflight_fusion.dsp import FlickerSpectralBasis, detect_awb_step
from experiments.preflight_fusion.pipeline import (
    METHODS,
    evaluate_all_methods,
    evaluate_ordered,
    precompute_trial,
)
from experiments.preflight_fusion.simulator import (
    SCENARIO_SPECS,
    generate_trial,
    iter_split_trials,
)


class TestPreflightFusion(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.basis = FlickerSpectralBasis()

    def test_01_scenario_count_and_balanced_fairness_schedule(self) -> None:
        self.assertGreaterEqual(len(SCENARIO_SPECS), 12)
        total = sum(len(s.fst_schedule) for s in SCENARIO_SPECS)
        self.assertEqual(total, 336)
        clean_f12 = sum(
            sum(1 for f in s.fst_schedule if f == "FST12")
            for s in SCENARIO_SPECS if s.group == "clean"
        )
        clean_f56 = sum(
            sum(1 for f in s.fst_schedule if f == "FST56")
            for s in SCENARIO_SPECS if s.group == "clean"
        )
        self.assertEqual(clean_f12, 36)
        self.assertEqual(clean_f56, 36)

    def test_02_strictly_disjoint_primary_and_heldout_seeds(self) -> None:
        p0 = generate_trial("primary", SCENARIO_SPECS[0].scenario_id, 0, 1000)
        h0 = generate_trial("heldout", SCENARIO_SPECS[0].scenario_id, 0, 2000)
        self.assertNotEqual(p0.seed, h0.seed)
        self.assertNotEqual(p0.tiles_masked[0][1][:10], h0.tiles_masked[0][1][:10])
        p_seeds = set(range(1000, 1036))
        h_seeds = set(range(2000, 2036))
        self.assertEqual(len(p_seeds & h_seeds), 0)

    def test_03_bit_determinism_of_trial_and_pipeline(self) -> None:
        t1 = generate_trial("primary", "R01_fst56_glare_1cheek_occl", 3, 1003)
        t2 = generate_trial("primary", "R01_fst56_glare_1cheek_occl", 3, 1003)
        self.assertEqual(t1.tiles_masked[3][1], t2.tiles_masked[3][1])
        d1 = evaluate_all_methods(t1, self.basis)
        d2 = evaluate_all_methods(t2, self.basis)
        for m in METHODS:
            self.assertEqual(d1[m].accepted, d2[m].accepted)
            self.assertEqual(d1[m].bpm, d2[m].bpm)
            self.assertEqual(d1[m].reasons, d2[m].reasons)

    def test_04_clean_xdr_all_fst_strata_accepted_accurately(self) -> None:
        for idx in (0, 12, 24):  # FST12, FST34, FST56
            tr = generate_trial("primary", "C01_clean_xdr_fst1_6", idx, 1000 + idx)
            dec = evaluate_all_methods(tr, self.basis)["ordered_composite"]
            self.assertTrue(dec.accepted, f"Unexpected veto on {tr.fst_stratum}: {dec.reasons}")
            self.assertIsNotNone(dec.bpm)
            self.assertLessEqual(abs(dec.bpm - tr.hr_true_bpm), 2.0)

    def test_05_clean_fst56_dim_tungsten_uses_cg3_tier1_without_false_veto(self) -> None:
        tr = generate_trial("primary", "C02_clean_tungsten_fst56_motion", 2, 1002)
        dec = evaluate_all_methods(tr, self.basis)["ordered_composite"]
        self.assertTrue(dec.accepted, f"Clean FST56 tungsten falsely vetoed: {dec.reasons}")
        self.assertTrue(dec.diagnostics.get("tier1_warm"))
        self.assertIn("pause_night_shift", dec.ux_advisories)
        self.assertLessEqual(abs(dec.bpm - tr.hr_true_bpm), 2.5)

    def test_06_fst56_glare_plus_1cheek_occlusion_recovered(self) -> None:
        tr = generate_trial("primary", "R01_fst56_glare_1cheek_occl", 1, 1001)
        decs = evaluate_all_methods(tr, self.basis)
        oc = decs["ordered_composite"]
        self.assertTrue(oc.accepted, f"Recoverable R01 failed: {oc.reasons}")
        self.assertLessEqual(abs(oc.bpm - tr.hr_true_bpm), 2.0)

    def test_07_casual_talking_recovers_via_p1_upper_forehead_fallback(self) -> None:
        tr = generate_trial("primary", "R02_talking_xdr_clean_fh", 0, 1000)
        decs = evaluate_all_methods(tr, self.basis)
        oc = decs["ordered_composite"]
        self.assertTrue(oc.accepted, f"Recoverable talking R02 failed: {oc.reasons}")
        self.assertTrue(oc.p1_used)
        self.assertEqual(oc.mode, "upper_forehead_fallback")
        self.assertLessEqual(abs(oc.bpm - tr.hr_true_bpm), 2.5)

    def test_08_rhythmic_chewing_vetoed_by_stage2_p0(self) -> None:
        tr = generate_trial("primary", "A01_rhythmic_chewing_clean_light", 4, 1004)
        dec = evaluate_all_methods(tr, self.basis)["ordered_composite"]
        self.assertFalse(dec.accepted)
        self.assertEqual(dec.stage_failed, "stage2_jaw")
        self.assertIn("active_chewing", dec.reasons)

    def test_09_60hz_ksf_flicker_vetoed_by_stage1_flicker_rules(self) -> None:
        tr = generate_trial("primary", "A02_60hz_ksf_flicker_live_face", 3, 1003)
        dec = evaluate_all_methods(tr, self.basis)["ordered_composite"]
        self.assertFalse(dec.accepted)
        self.assertEqual(dec.stage_failed, "stage1_flicker")
        self.assertTrue(any(r.startswith("flicker_") for r in dec.reasons))

    def test_10_dark_room_0p8pct_screen_glow_fst56_vetoed_by_cg4(self) -> None:
        tr = generate_trial("primary", "A03_dark_0p8pct_screen_glow_fst56", 5, 1005)
        dec = evaluate_all_methods(tr, self.basis)["ordered_composite"]
        self.assertFalse(dec.accepted)
        self.assertEqual(dec.stage_failed, "stage1_cg")
        self.assertIn("monitor_glow", dec.reasons)
        self.assertIn("keep_screen_static", dec.ux_advisories)

    def test_11_zero_bypass_talking_plus_60hz_flicker_and_negative_control(self) -> None:
        # Across several seeds, ordered_composite MUST veto with 0% P1 bypass,
        # while ablation_p1_bypass_bug demonstrates why post-candidate V1-V3 is required.
        bug_bypasses = 0
        for idx in range(6):
            tr = generate_trial("primary", "A04_compound_talking_60hz_flicker", idx, 1000 + idx)
            decs = evaluate_all_methods(tr, self.basis)
            oc = decs["ordered_composite"]
            self.assertFalse(oc.accepted, f"P1 bypassed flicker veto on idx={idx}!")
            self.assertEqual(oc.stage_failed, "stage1_flicker")
            if decs["ablation_p1_bypass_bug"].accepted:
                bug_bypasses += 1
        self.assertGreater(bug_bypasses, 0, "Negative-control bug ablation should expose P1 bypass hazard")

    def test_12_low_cri_awb_step_fst56_vetoed_by_detect_awb_step(self) -> None:
        tr = generate_trial("primary", "A05_low_cri_awb_step_fst56", 2, 1002)
        pre = precompute_trial(tr, self.basis)
        self.assertTrue(detect_awb_step(pre.coarse_masked))
        dec = evaluate_ordered(pre, self.basis, "ordered_composite")
        self.assertFalse(dec.accepted)
        self.assertEqual(dec.stage_failed, "stage1_cg")
        self.assertIn("awb_step", dec.reasons)

    def test_13_null_static_photo_1pct_drift_vetoed(self) -> None:
        for idx in (0, 8, 16):
            tr = generate_trial("primary", "A06_null_static_photo_1pct_drift", idx, 1000 + idx)
            dec = evaluate_all_methods(tr, self.basis)["ordered_composite"]
            self.assertFalse(dec.accepted, f"Null photo accepted on idx={idx} ({dec.bpm})")

    def test_14_seam_s01_never_locks_onto_1tile_flicker_decoy(self) -> None:
        for idx in range(6):
            tr = generate_trial("primary", "S01_1cheek_occl_1tile_flicker_seam", idx, 1000 + idx)
            dec = evaluate_all_methods(tr, self.basis)["ordered_composite"]
            if dec.accepted and dec.bpm is not None:
                self.assertLessEqual(abs(dec.bpm - tr.hr_true_bpm), 5.0)
                self.assertGreater(abs(dec.bpm - tr.decoy_bpm), 5.0)

    def test_15_stress_s02_2tile_screen_reflection_never_false_locks(self) -> None:
        for idx in range(6):
            tr = generate_trial("primary", "S02_2tile_screen_refl_mild_jaw", idx, 1000 + idx)
            dec = evaluate_all_methods(tr, self.basis)["ordered_composite"]
            if dec.accepted and dec.bpm is not None:
                self.assertLessEqual(abs(dec.bpm - tr.hr_true_bpm), 5.0)

    def test_16_stage1_veto_cannot_be_overridden_by_stage2_or_stage3(self) -> None:
        # Take a dark-room screen glow trial; even with jaw enabled, Stage 1 veto halts execution
        tr = generate_trial("primary", "A03_dark_0p8pct_screen_glow_fst56", 0, 1000)
        pre = precompute_trial(tr, self.basis)
        self.assertTrue(len(pre.cg.pre_reasons) > 0)
        dec = evaluate_ordered(pre, self.basis, "ordered_composite")
        self.assertFalse(dec.accepted)
        self.assertEqual(dec.stage_failed, "stage1_cg")
        self.assertFalse(dec.p1_used)


if __name__ == "__main__":
    unittest.main()
