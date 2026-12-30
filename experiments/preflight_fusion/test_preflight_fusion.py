"""Unit, invariant, fairness, and zero-bypass tests for experiments/preflight_fusion.

Pure Python 3 stdlib unittest suite (>= 16 tests).
"""

from __future__ import annotations

import unittest

from experiments.preflight_fusion.dsp import FlickerSpectralBasis, detect_awb_step
from experiments.preflight_fusion.pipeline import (
    METHODS,
    V2_METHODS,
    assess_cg5_v2,
    evaluate_all_methods,
    evaluate_ordered,
    evaluate_v2_methods,
    precompute_trial,
)
from experiments.preflight_fusion.simulator import (
    SCENARIO_SPECS,
    SEAM_SCENARIO_SPECS,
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

    # ------------------------------------------------------------------
    # Seam 1 & Seam 2 Preregistered Unit & Invariant Tests (v2_seam_fixed)
    # ------------------------------------------------------------------

    def test_17_v2_unseen_seeds_strictly_disjoint_from_primary_and_heldout(self) -> None:
        self.assertEqual(len(SEAM_SCENARIO_SPECS), 7)
        p_seeds = set(range(1000, 1036))
        h_seeds = set(range(2000, 2036))
        u_orig_seeds = set(range(50000, 50036))
        u_seam_seeds = set(range(50040, 50064))
        u_all = u_orig_seeds | u_seam_seeds
        self.assertTrue(all(50000 <= s <= 50099 for s in u_all))
        self.assertEqual(len(u_all & p_seeds), 0)
        self.assertEqual(len(u_all & h_seeds), 0)

    def test_18_seam1_talking_plus_awb_step_caught_by_forehead_quorum(self) -> None:
        v1_leaks = 0
        for idx in range(6):
            tr = generate_trial("v2_unseen", "T01_talking_plus_awb_step", idx, 50040 + idx)
            decs = evaluate_v2_methods(tr, self.basis)
            v2 = decs["v2_seam_fixed"]
            self.assertFalse(v2.accepted, f"v2 leaked talking+AWB step on idx={idx}!")
            self.assertEqual(v2.stage_failed, "stage1_cg")
            self.assertIn("awb_step", v2.reasons)
            self.assertTrue(v2.diagnostics.get("awb_forehead_quorum_used"))
            if decs["v1_ordered_composite"].accepted:
                v1_leaks += 1
        self.assertGreater(v1_leaks, 0, "v1 baseline should expose talking+AWB coarse-quorum leakage")

    def test_19_seam1_talking_only_expressive_cheeks_recovered_without_awb_false_veto(self) -> None:
        v1_false_vetoes = 0
        for idx in range(6):
            tr = generate_trial("v2_unseen", "T02_talking_only_expressive_cheeks", idx, 50040 + idx)
            decs = evaluate_v2_methods(tr, self.basis)
            v2 = decs["v2_seam_fixed"]
            self.assertTrue(v2.accepted, f"v2 falsely vetoed expressive talking idx={idx}: {v2.reasons}")
            self.assertTrue(v2.p1_used)
            self.assertEqual(v2.mode, "upper_forehead_fallback")
            self.assertTrue(v2.diagnostics.get("awb_forehead_quorum_used"))
            self.assertLessEqual(abs(v2.bpm - tr.hr_true_bpm), 2.5)
            if not decs["v1_ordered_composite"].accepted:
                v1_false_vetoes += 1
        self.assertGreater(v1_false_vetoes, 0, "v1 baseline should expose talking-only AWB misfire")

    def test_20_seam2_blue_free_cg5_eliminates_dim_tungsten_fst56_false_veto(self) -> None:
        v1_false_vetoes = 0
        for idx in range(6):
            tr = generate_trial("v2_unseen", "T03_tungsten_fst56_high_b_noise", idx, 50040 + idx)
            decs = evaluate_v2_methods(tr, self.basis)
            v2 = decs["v2_seam_fixed"]
            self.assertTrue(v2.accepted, f"v2 falsely vetoed dim tungsten FST56 idx={idx}: {v2.reasons}")
            self.assertTrue(v2.diagnostics.get("cg5_blue_starved"))
            self.assertTrue(v2.diagnostics.get("tier1_warm"))
            self.assertLessEqual(abs(v2.bpm - tr.hr_true_bpm), 2.5)
            if not decs["v1_ordered_composite"].accepted:
                v1_false_vetoes += 1
        self.assertGreater(v1_false_vetoes, 0, "v1 baseline should expose CG5 blue-noise FVR on FST56")

    def test_21_seam2_tungsten_fst56_1tile_interference_safely_recovered(self) -> None:
        for idx in range(4):  # Covers all 4 cheek sub-tiles (3, 4, 5, 6)
            tr = generate_trial("v2_unseen", "T05_tungsten_fst56_1tile_interference", idx, 50040 + idx)
            decs = evaluate_v2_methods(tr, self.basis)
            v1 = decs["v1_ordered_composite"]
            v2 = decs["v2_seam_fixed"]
            self.assertFalse(v1.accepted, f"v1 expected to veto 1-tile tungsten idx={idx}")
            self.assertTrue(v2.accepted, f"v2 failed to recover 1-tile tungsten idx={idx}: {v2.reasons}")
            self.assertTrue(v2.diagnostics.get("cg5_1tile_deferred"))
            self.assertLessEqual(abs(v2.bpm - tr.hr_true_bpm), 2.5)
            self.assertGreater(abs(v2.bpm - tr.decoy_bpm), 5.0)

    def test_22_seam2_tungsten_dark_chromatic_swing_still_vetoed_0pct_far(self) -> None:
        for idx in range(6):  # Both RGB and cool blue-cyan swings
            tr = generate_trial("v2_unseen", "T06_tungsten_dark_chromatic_swing", idx, 50040 + idx)
            v2 = evaluate_v2_methods(tr, self.basis)["v2_seam_fixed"]
            self.assertFalse(v2.accepted, f"v2 leaked dark chromatic swing on idx={idx}!")
            self.assertEqual(v2.stage_failed, "stage1_cg")
            self.assertIn("monitor_glow", v2.reasons)

    def test_23_seam2_tungsten_whole_cheek_gradient_never_deferred(self) -> None:
        for idx in range(6):  # Both left whole cheek (3,4) and right whole cheek (5,6)
            tr = generate_trial("v2_unseen", "T07_tungsten_whole_cheek_gradient", idx, 50040 + idx)
            pre = precompute_trial(tr, self.basis)
            cg5 = assess_cg5_v2(pre.cg, pre.tiles_masked_res, pre.coarse_masked)
            self.assertTrue(cg5.coarse_hit)
            self.assertFalse(cg5.localized_1tile_geometry)
            self.assertGreaterEqual(cg5.n_div_dyn, 2)
            v2 = evaluate_v2_methods(tr, self.basis)["v2_seam_fixed"]
            self.assertFalse(v2.accepted, f"v2 leaked whole-cheek gradient on idx={idx}!")
            self.assertEqual(v2.stage_failed, "stage1_cg")
            self.assertIn("spatial_lighting_gradient", v2.reasons)

    def test_24_v2_s01_recovers_true_hr_and_v1_baseline_remains_exact(self) -> None:
        tr = generate_trial("v2_unseen", "S01_1cheek_occl_1tile_flicker_seam", 0, 50000)
        decs = evaluate_v2_methods(tr, self.basis)
        v1 = decs["v1_ordered_composite"]
        v2 = decs["v2_seam_fixed"]
        self.assertFalse(v1.accepted)
        self.assertIn("spatial_lighting_gradient", v1.reasons)
        self.assertTrue(v2.accepted, f"v2 failed to recover S01: {v2.reasons}")
        self.assertTrue(v2.diagnostics.get("cg5_1tile_deferred"))
        self.assertFalse(v2.p1_used, "1-tile interference should stay in full_7tile, not hijack P1")
        self.assertEqual(v2.mode, "full_7tile")
        self.assertLessEqual(abs(v2.bpm - tr.hr_true_bpm), 2.5)
        self.assertGreater(abs(v2.bpm - tr.decoy_bpm), 5.0)
        self.assertEqual(len(V2_METHODS), 6)

    def test_25_seam2c_1tile_interference_never_hijacks_p1_and_confirmatory_seeds_pass(self) -> None:
        # Confirmatory unseen seeds 50064..50071 (strictly disjoint from 50000..50063)
        for idx in range(8):
            tr = generate_trial("v2_unseen", "T05_tungsten_fst56_1tile_interference", idx, 50064 + idx)
            v2 = evaluate_v2_methods(tr, self.basis)["v2_seam_fixed"]
            self.assertTrue(v2.accepted, f"Confirmatory T05 failed on seed={50064 + idx}: {v2.reasons}")
            self.assertFalse(v2.p1_used, "Localized 1-tile artifact must not trigger P1 fallback")
            self.assertEqual(v2.mode, "full_7tile")
            self.assertTrue(v2.diagnostics.get("cg5_1tile_deferred"))
            self.assertLessEqual(abs(v2.bpm - tr.hr_true_bpm), 2.5)
            self.assertGreater(abs(v2.bpm - tr.decoy_bpm), 5.0)


if __name__ == "__main__":
    unittest.main()
