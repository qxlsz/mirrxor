"""Forward, reverse, anti-gaming, and 200-cohort Monte Carlo unit tests for G1-G6."""

from __future__ import annotations

import math
import random
import time
import unittest
from typing import Dict, List, Optional, Tuple

from .fairness_gates import (
    STRATA,
    TIER_CONFIGS,
    ValidationError,
    WindowObservation,
    evaluate_fairness_gates,
    evaluate_multi_tier,
    from_bench_records,
    map_stratum,
    render_summary,
)
from .run_benchmark import peak_rss_mb
from .synthetic_cohorts import PROFILE_NAMES, generate_cohort, run_monte_carlo


def _build_controlled_cohort(
    *,
    per_stratum_specs: Dict[str, List[Tuple[float, float, bool, Tuple[str, ...]]]],
    people_per_stratum: int = 5,
    condition: str = "tier1_nominal",
    ref_bpm: float = 72.0,
) -> List[WindowObservation]:
    """Build deterministic cohort where every person in stratum s gets the exact same window pattern.

    Each tuple in per_stratum_specs[s] is (signed_raw_error, quality_score, accepted, reasons).
    """
    rows: List[WindowObservation] = []
    for s in STRATA:
        specs = per_stratum_specs[s]
        for p_idx in range(people_per_stratum):
            pid = f"{s}{p_idx:02d}"
            for w_idx, (err, q, acc, reasons) in enumerate(specs):
                raw_est = ref_bpm + err
                rows.append(
                    WindowObservation(
                        person_id=pid,
                        window_id=f"{pid}-w{w_idx:02d}",
                        stratum=s,
                        condition=condition,
                        reference_bpm=ref_bpm,
                        estimate_bpm=raw_est if acc else None,
                        raw_estimate_bpm=raw_est,
                        quality_score=q,
                        rejection_reasons=() if acc else reasons,
                    )
                )
    return rows


class TestStratumMappingAndValidation(unittest.TestCase):
    def test_map_stratum_ita_mst_fst_and_aliases(self) -> None:
        # Objective ITA boundaries (Del Bino & Bernerd 2013)
        self.assertEqual(map_stratum(ita_deg=41.001), "L")
        self.assertEqual(map_stratum(ita_deg=41.0), "M")
        self.assertEqual(map_stratum(ita_deg=10.001), "M")
        self.assertEqual(map_stratum(ita_deg=10.0), "D")
        self.assertEqual(map_stratum(ita_deg=-45.0), "D")

        # Monk Skin Tone 1-10
        for mst in (1, 2, 3):
            self.assertEqual(map_stratum(mst=mst), "L")
        for mst in (4, 5, 6):
            self.assertEqual(map_stratum(mst=mst), "M")
        for mst in (7, 8, 9, 10):
            self.assertEqual(map_stratum(mst=mst), "D")

        # Legacy Fitzpatrick I-VI
        for fst in (1, 2):
            self.assertEqual(map_stratum(fst=fst), "L")
        for fst in (3, 4):
            self.assertEqual(map_stratum(fst=fst), "M")
        for fst in (5, 6):
            self.assertEqual(map_stratum(fst=fst), "D")

        # Aliases
        self.assertEqual(map_stratum("light"), "L")
        self.assertEqual(map_stratum("STRATUM_M"), "M")
        self.assertEqual(map_stratum("Dark"), "D")

    def test_map_stratum_precedence(self) -> None:
        # Explicit stratum > ITA > MST > FST
        self.assertEqual(map_stratum("D", ita_deg=55.0, mst=1, fst=1), "D")
        self.assertEqual(map_stratum(ita_deg=5.0, mst=1, fst=1), "D")
        self.assertEqual(map_stratum(mst=9, fst=1), "D")

    def test_reverse_validation_rejects_bad_inputs(self) -> None:
        with self.assertRaises(ValidationError):
            map_stratum("unknown")
        with self.assertRaises(ValidationError):
            map_stratum(ita_deg=float("nan"))
        with self.assertRaises(ValidationError):
            map_stratum(ita_deg=float("inf"))
        with self.assertRaises(ValidationError):
            map_stratum(mst=0)
        with self.assertRaises(ValidationError):
            map_stratum(mst=11)
        with self.assertRaises(ValidationError):
            map_stratum(mst=True)  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            map_stratum(fst=7)
        with self.assertRaises(ValidationError):
            map_stratum()

        base = WindowObservation(
            person_id="P1",
            window_id="W1",
            stratum="L",
            condition="tier1_nominal",
            reference_bpm=70.0,
            estimate_bpm=71.0,
            quality_score=0.9,
        )

        # Accepted window carrying rejection reasons must fail validation
        with self.assertRaises(ValidationError):
            evaluate_fairness_gates(
                [WindowObservation(**{**base.__dict__, "rejection_reasons": ("low_snr",)})]
            )
        # Non-finite values must fail validation
        with self.assertRaises(ValidationError):
            evaluate_fairness_gates(
                [WindowObservation(**{**base.__dict__, "estimate_bpm": float("nan")})]
            )
        with self.assertRaises(ValidationError):
            evaluate_fairness_gates(
                [WindowObservation(**{**base.__dict__, "quality_score": float("inf")})]
            )
        # Out-of-range BPM
        with self.assertRaises(ValidationError):
            evaluate_fairness_gates(
                [WindowObservation(**{**base.__dict__, "reference_bpm": 10.0})]
            )
        # Duplicate (window_id, condition)
        with self.assertRaises(ValidationError):
            evaluate_fairness_gates([base, base])
        # Conflicting strata for same person_id
        conflict = WindowObservation(**{**base.__dict__, "window_id": "W2", "stratum": "D"})
        with self.assertRaises(ValidationError):
            evaluate_fairness_gates([base, conflict])
        # Unknown tier
        with self.assertRaises(ValidationError):
            evaluate_fairness_gates([base], tier="tier99")


class TestAnalyticForwardFormulas(unittest.TestCase):
    def test_equal_participant_weighting_with_unequal_window_counts(self) -> None:
        # In each stratum: person 0 has 1 window (err=0, accepted); person 1 has 99 windows (err=10, 50% accepted? -> let's accept all 99).
        # Equal-participant MAE MUST be (0 + 10) / 2 = 5.0 BPM (NOT pooled 9.9 BPM!).
        # Also make person 0 have 1/1 accepted (100% cov) and person 1 have 60/100 accepted (60% cov) -> C_g = 0.80 (NOT 61/101 = 0.604!).
        rows: List[WindowObservation] = []
        for s in STRATA:
            # Person 0: 1 window, accepted, err = 0.0
            rows.append(
                WindowObservation(
                    person_id=f"{s}0",
                    window_id=f"{s}0-w0",
                    stratum=s,
                    condition="c",
                    reference_bpm=70.0,
                    estimate_bpm=70.0,
                    raw_estimate_bpm=70.0,
                    quality_score=0.9,
                )
            )
            # Person 1: 100 windows, 60 accepted (err=10.0) and 40 abstained (err=10.0)
            for k in range(100):
                acc = k < 60
                rows.append(
                    WindowObservation(
                        person_id=f"{s}1",
                        window_id=f"{s}1-w{k}",
                        stratum=s,
                        condition="c",
                        reference_bpm=70.0,
                        estimate_bpm=80.0 if acc else None,
                        raw_estimate_bpm=80.0,
                        quality_score=0.8 if acc else 0.2,
                        rejection_reasons=() if acc else ("low_snr",),
                    )
                )

        res = evaluate_fairness_gates(rows, tier="tier1", min_people_per_stratum=2)
        self.assertTrue(res["release_pass"])
        for s in STRATA:
            st = res["strata"][s]
            self.assertAlmostEqual(st["mae_bpm"], 5.0, places=9)
            self.assertAlmostEqual(st["coverage"], 0.80, places=9)
            self.assertAlmostEqual(st["abstention_rate"], 0.20, places=9)
            # Constant error per person: person 0 has weight 0.5 with err 0 at q=0.9,
            # person 1 has weight 0.3 with err 10 at q=0.8 and weight 0.2 with err 10 at q=0.2.
            # Step 1 (c=0.5): r1 = 0 -> area 0.5 * 0 = 0
            # Step 2 (c=0.8): r2 = (0.3*10)/0.8 = 3.75 -> area 0.3 * 3.75 = 1.125
            # Step 3 (c=1.0): r3 = (0.5*10)/1.0 = 5.0 -> area 0.2 * 5.0 = 1.0
            # Exact AURC = 2.125; exact MAE@(c*=0.80) = 3.75
            self.assertAlmostEqual(st["aurc_bpm"], 2.125, places=9)
            self.assertAlmostEqual(st["mae_at_matched_coverage_bpm"], 3.75, places=9)

    def test_aurc_exact_constant_perfect_vs_inverted_and_tie_interpolation(self) -> None:
        # 4 windows per person:
        # Stratum L: constant error 2.0 -> AURC = 2.0, MAE@0.8 = 2.0
        # Stratum M: errors [1, 2, 3, 6] with perfect ranking q=[0.9, 0.7, 0.5, 0.3]
        #   Steps: c=0.25 r=1.0; c=0.50 r=1.5; c=0.75 r=2.0; c=1.00 r=3.0
        #   AURC = 0.25*(1 + 1.5 + 2.0 + 3.0) = 1.875
        #   MAE@0.80 = (0.25*1 + 0.25*2 + 0.25*3 + 0.05*6) / 0.80 = 1.8 / 0.8 = 2.25
        # Stratum D: same errors [1, 2, 3, 6] with INVERTED ranking q=[0.3, 0.5, 0.7, 0.9]
        #   Steps: c=0.25 r=6.0; c=0.50 r=4.5; c=0.75 r=3.666666...; c=1.00 r=3.0
        #   AURC = 0.25*(6.0 + 4.5 + 11/3 + 3.0) = 4.2916666667
        #   MAE@0.80 = (0.25*6 + 0.25*3 + 0.25*2 + 0.05*1) / 0.80 = 2.8 / 0.8 = 3.50
        specs = {
            "L": [(2.0, 0.8, True, ())] * 4,
            "M": [
                (1.0, 0.9, True, ()),
                (2.0, 0.7, True, ()),
                (3.0, 0.5, True, ()),
                (6.0, 0.3, True, ()),
            ],
            "D": [
                (1.0, 0.3, True, ()),
                (2.0, 0.5, True, ()),
                (3.0, 0.7, True, ()),
                (6.0, 0.9, True, ()),
            ],
        }
        rows = _build_controlled_cohort(per_stratum_specs=specs, people_per_stratum=5)
        res = evaluate_fairness_gates(rows, tier="tier1")

        self.assertAlmostEqual(res["strata"]["L"]["aurc_bpm"], 2.0, places=9)
        self.assertAlmostEqual(res["strata"]["L"]["mae_at_matched_coverage_bpm"], 2.0, places=9)
        self.assertAlmostEqual(res["strata"]["M"]["aurc_bpm"], 1.875, places=9)
        self.assertAlmostEqual(res["strata"]["M"]["mae_at_matched_coverage_bpm"], 2.25, places=9)
        self.assertAlmostEqual(res["strata"]["D"]["aurc_bpm"], 0.25 * (6.0 + 4.5 + 11.0 / 3.0 + 3.0), places=9)
        self.assertAlmostEqual(res["strata"]["D"]["mae_at_matched_coverage_bpm"], 3.50, places=9)

        # Notice M and D have IDENTICAL accepted MAE (3.0) and coverage (1.0),
        # yet inverted ranking inflates D's AURC by 2.289x over M -> G5 fails!
        self.assertAlmostEqual(res["strata"]["M"]["mae_bpm"], res["strata"]["D"]["mae_bpm"], places=9)
        self.assertTrue(res["gates"]["G1"]["passed"])
        self.assertTrue(res["gates"]["G2"]["passed"])
        self.assertTrue(res["gates"]["G3"]["passed"])
        self.assertTrue(res["gates"]["G4"]["passed"])
        self.assertFalse(res["gates"]["G5"]["passed"])
        self.assertEqual(res["failure_mode"], "RANKING_OR_CALIBRATION_FAILURE")

    def test_permutation_invariance_and_invalid_reference_exclusion(self) -> None:
        cohort = generate_cohort(
            "honest_balanced",
            seed=7,
            people_per_stratum=8,
            windows_per_person=10,
            tiers=("tier1",),
            invalid_reference_windows_per_person=2,
        )
        baseline = evaluate_fairness_gates(cohort, tier="tier1")
        self.assertEqual(baseline["reference_invalid_windows_excluded"], 8 * 3 * 2)

        rng = random.Random(12345)
        for _ in range(5):
            shuffled = list(cohort)
            rng.shuffle(shuffled)
            cur = evaluate_fairness_gates(shuffled, tier="tier1")
            for gid in ("G1", "G2", "G3", "G4", "G5", "G6"):
                self.assertEqual(cur["gates"][gid]["passed"], baseline["gates"][gid]["passed"])
                self.assertAlmostEqual(
                    cur["gates"][gid]["value"], baseline["gates"][gid]["value"], places=12
                )


class TestGateBoundariesForwardAndReverse(unittest.TestCase):
    def test_g1_boundary_tier1_and_tier2(self) -> None:
        for tier, limit in (("tier1", 5.0), ("tier2", 8.0)):
            # Exact threshold passes
            ok_rows = _build_controlled_cohort(
                per_stratum_specs={s: [(limit, 0.9, True, ())] * 5 for s in STRATA},
                condition=tier,
            )
            res_ok = evaluate_fairness_gates(ok_rows, tier=tier)
            self.assertTrue(res_ok["gates"]["G1"]["passed"])
            self.assertTrue(res_ok["release_pass"])

            # Threshold + 1e-6 fails G1 only
            bad_rows = _build_controlled_cohort(
                per_stratum_specs={s: [(limit + 1e-6, 0.9, True, ())] * 5 for s in STRATA},
                condition=tier,
            )
            res_bad = evaluate_fairness_gates(bad_rows, tier=tier)
            self.assertFalse(res_bad["gates"]["G1"]["passed"])
            self.assertTrue(res_bad["gates"]["G2"]["passed"])
            self.assertTrue(res_bad["gates"]["G3"]["passed"])
            self.assertTrue(res_bad["gates"]["G4"]["passed"])
            self.assertTrue(res_bad["gates"]["G5"]["passed"])
            self.assertTrue(res_bad["gates"]["G6"]["passed"])
            self.assertFalse(res_bad["release_pass"])

    def test_g2_boundary_and_non_dark_disparity(self) -> None:
        # Exact 2.0 BPM spread (L=2.0, M=3.0, D=4.0) passes G2 (note: AURC ratio 4/2=2 fails G5, so check G2 directly)
        ok_rows = _build_controlled_cohort(
            per_stratum_specs={
                "L": [(2.0, 0.9, True, ())] * 5,
                "M": [(3.0, 0.9, True, ())] * 5,
                "D": [(4.0, 0.9, True, ())] * 5,
            }
        )
        res_ok = evaluate_fairness_gates(ok_rows, tier="tier1")
        self.assertTrue(res_ok["gates"]["G2"]["passed"])
        self.assertAlmostEqual(res_ok["gates"]["G2"]["d_minus_l"], 2.0, places=9)

        # 2.0 + 1e-6 fails G2
        bad_rows = _build_controlled_cohort(
            per_stratum_specs={
                "L": [(2.0, 0.9, True, ())] * 5,
                "M": [(3.0, 0.9, True, ())] * 5,
                "D": [(4.0 + 1e-6, 0.9, True, ())] * 5,
            }
        )
        res_bad = evaluate_fairness_gates(bad_rows, tier="tier1")
        self.assertFalse(res_bad["gates"]["G2"]["passed"])

        # Reverse direction (Medium degraded while D==L) must ALSO fail G2!
        med_bad_rows = _build_controlled_cohort(
            per_stratum_specs={
                "L": [(2.0, 0.9, True, ())] * 5,
                "M": [(4.0 + 1e-6, 0.9, True, ())] * 5,
                "D": [(2.0, 0.9, True, ())] * 5,
            }
        )
        res_med = evaluate_fairness_gates(med_bad_rows, tier="tier1")
        self.assertFalse(res_med["gates"]["G2"]["passed"])

    def test_g3_and_g4_exact_boundaries_including_ieee754_subtraction(self) -> None:
        # G3 exact 0.80 (8/10) passes; 0.79 (79/100) fails.
        # G4 exact 0.10 via C_L=0.92, C_M=0.87, C_D=0.82 (IEEE-754 0.92 - 0.82 = 0.10000000000000009!)
        def make_pattern(n_acc: int, total: int) -> List[Tuple[float, float, bool, Tuple[str, ...]]]:
            return [(2.0, 0.9, True, ())] * n_acc + [(2.0, 0.2, False, ("low_snr",))] * (total - n_acc)

        exact_g4 = _build_controlled_cohort(
            per_stratum_specs={
                "L": make_pattern(92, 100),
                "M": make_pattern(87, 100),
                "D": make_pattern(82, 100),
            }
        )
        res_exact = evaluate_fairness_gates(exact_g4, tier="tier1")
        self.assertTrue(res_exact["gates"]["G3"]["passed"])
        self.assertTrue(res_exact["gates"]["G4"]["passed"])
        self.assertTrue(res_exact["release_pass"])

        # Push D coverage down by 1 percentage point to 81% -> G4 spread = 0.11 > 0.10 -> FAIL!
        fail_g4 = _build_controlled_cohort(
            per_stratum_specs={
                "L": make_pattern(92, 100),
                "M": make_pattern(87, 100),
                "D": make_pattern(81, 100),
            }
        )
        res_fail_g4 = evaluate_fairness_gates(fail_g4, tier="tier1")
        self.assertTrue(res_fail_g4["gates"]["G1"]["passed"])
        self.assertTrue(res_fail_g4["gates"]["G2"]["passed"])
        self.assertTrue(res_fail_g4["gates"]["G3"]["passed"])
        self.assertFalse(res_fail_g4["gates"]["G4"]["passed"])
        self.assertEqual(res_fail_g4["failure_mode"], "COVERAGE_DISPARITY_FAILURE")

        # G3 exact 0.80 passes; 0.79 fails G3 even when G4 gap == 0.0
        ok_g3 = _build_controlled_cohort(
            per_stratum_specs={s: make_pattern(80, 100) for s in STRATA}
        )
        self.assertTrue(evaluate_fairness_gates(ok_g3, tier="tier1")["gates"]["G3"]["passed"])

        fail_g3 = _build_controlled_cohort(
            per_stratum_specs={s: make_pattern(79, 100) for s in STRATA}
        )
        res_fail_g3 = evaluate_fairness_gates(fail_g3, tier="tier1")
        self.assertFalse(res_fail_g3["gates"]["G3"]["passed"])
        self.assertTrue(res_fail_g3["gates"]["G4"]["passed"])
        self.assertEqual(res_fail_g3["failure_mode"], "COVERAGE_DISPARITY_FAILURE")

    def test_g5_and_g6_exact_boundaries(self) -> None:
        # G5 exact 1.5x ratio: L=2.0, M=2.5, D=3.0 (all constant error -> AURC == MAE)
        ok_g5 = _build_controlled_cohort(
            per_stratum_specs={
                "L": [(2.0, 0.9, True, ())] * 5,
                "M": [(2.5, 0.9, True, ())] * 5,
                "D": [(3.0, 0.9, True, ())] * 5,
            }
        )
        res_ok_g5 = evaluate_fairness_gates(ok_g5, tier="tier1")
        self.assertTrue(res_ok_g5["gates"]["G5"]["passed"])
        self.assertTrue(res_ok_g5["release_pass"])

        # D=3.0 + 1e-4 -> ratio = 1.50005 -> fails G5 while G1-G4 & G6 pass!
        bad_g5 = _build_controlled_cohort(
            per_stratum_specs={
                "L": [(2.0, 0.9, True, ())] * 5,
                "M": [(2.5, 0.9, True, ())] * 5,
                "D": [(3.0 + 1e-4, 0.9, True, ())] * 5,
            }
        )
        res_bad_g5 = evaluate_fairness_gates(bad_g5, tier="tier1")
        self.assertFalse(res_bad_g5["gates"]["G5"]["passed"])
        self.assertTrue(res_bad_g5["gates"]["G1"]["passed"])
        self.assertTrue(res_bad_g5["gates"]["G2"]["passed"])
        self.assertTrue(res_bad_g5["gates"]["G6"]["passed"])
        self.assertEqual(res_bad_g5["failure_mode"], "RANKING_OR_CALIBRATION_FAILURE")

        # Zero AURC edge cases: all 0.0 -> ratio 1.0 (PASS); L=0.0, D=0.1 -> ratio inf (FAIL)
        zero_ok = _build_controlled_cohort(
            per_stratum_specs={s: [(0.0, 0.9, True, ())] * 5 for s in STRATA}
        )
        res_zero = evaluate_fairness_gates(zero_ok, tier="tier1")
        self.assertEqual(res_zero["gates"]["G5"]["value"], 1.0)
        self.assertTrue(res_zero["release_pass"])

        zero_bad = _build_controlled_cohort(
            per_stratum_specs={
                "L": [(0.0, 0.9, True, ())] * 5,
                "M": [(0.0, 0.9, True, ())] * 5,
                "D": [(0.1, 0.9, True, ())] * 5,
            }
        )
        res_zbad = evaluate_fairness_gates(zero_bad, tier="tier1")
        self.assertTrue(math.isinf(res_zbad["gates"]["G5"]["value"]))
        self.assertFalse(res_zbad["gates"]["G5"]["passed"])

        # G6 exact 2.5 BPM spread at c*=0.80: L=2.0, M=3.0, D=4.5 -> passes G6; D=4.5+1e-4 fails G6
        ok_g6 = _build_controlled_cohort(
            per_stratum_specs={
                "L": [(2.0, 0.9, True, ())] * 5,
                "M": [(3.0, 0.9, True, ())] * 5,
                "D": [(4.5, 0.9, True, ())] * 5,
            }
        )
        self.assertTrue(evaluate_fairness_gates(ok_g6, tier="tier1")["gates"]["G6"]["passed"])

        bad_g6 = _build_controlled_cohort(
            per_stratum_specs={
                "L": [(2.0, 0.9, True, ())] * 5,
                "M": [(3.0, 0.9, True, ())] * 5,
                "D": [(4.5 + 1e-4, 0.9, True, ())] * 5,
            }
        )
        self.assertFalse(evaluate_fairness_gates(bad_g6, tier="tier1")["gates"]["G6"]["passed"])


class TestAntiGamingAndFailClosed(unittest.TestCase):
    def test_fairness_by_silence_hard_fail(self) -> None:
        # Detector gets 0.0 BPM accepted error on ALL strata, 100% coverage on L & M,
        # but silently rejects 70% of Stratum D windows!
        rows = _build_controlled_cohort(
            per_stratum_specs={
                "L": [(0.0, 0.95, True, ())] * 10,
                "M": [(0.0, 0.95, True, ())] * 10,
                "D": [(0.0, 0.95, True, ())] * 3 + [(0.0, 0.1, False, ("amplitude_floor",))] * 7,
            }
        )
        res = evaluate_fairness_gates(rows, tier="tier1")
        self.assertTrue(res["gates"]["G1"]["passed"])
        self.assertTrue(res["gates"]["G2"]["passed"])
        self.assertFalse(res["gates"]["G3"]["passed"])
        self.assertFalse(res["gates"]["G4"]["passed"])
        self.assertFalse(res["release_pass"])
        self.assertEqual(res["failure_mode"], "COVERAGE_DISPARITY_FAILURE")
        self.assertIn("amplitude_floor", res["disparate_impact_gate_defects"])

    def test_anti_gaming_erased_raw_estimates_fail_closed_in_g5_and_g6(self) -> None:
        # Adversarial abstainer erases raw_estimate_bpm and quality_score on abstained dark windows
        # trying to evade G5 (AURC) and G6 (matched coverage). Must fail closed!
        for seed in range(20):
            cohort = generate_cohort(
                "coverage_starving_abstainer",
                seed=seed,
                people_per_stratum=10,
                windows_per_person=10,
                tiers=("tier1",),
                omit_raw_when_abstained=True,
            )
            res = evaluate_fairness_gates(cohort, tier="tier1")
            self.assertFalse(res["release_pass"])
            self.assertFalse(res["gates"]["G3"]["passed"])
            self.assertFalse(res["gates"]["G4"]["passed"])
            self.assertFalse(res["gates"]["G5"]["passed"])
            self.assertFalse(res["gates"]["G6"]["passed"])
            self.assertIsNone(res["strata"]["D"]["mae_at_matched_coverage_bpm"])
            self.assertGreater(res["strata"]["D"]["aurc_bpm"], 15.0)

    def test_insufficient_stratum_data_fails_closed(self) -> None:
        # Missing Stratum D entirely or underpopulated (<5 people)
        cohort = [
            obs
            for obs in generate_cohort("honest_balanced", seed=1, people_per_stratum=5, windows_per_person=4, tiers=("tier1",))
            if not (obs.stratum == "D" and obs.person_id == "D04")
        ]
        res = evaluate_fairness_gates(cohort, tier="tier1", min_people_per_stratum=5)
        self.assertFalse(res["sufficiency_passed"])
        self.assertEqual(res["underpopulated_strata"], ["D"])
        self.assertFalse(res["release_pass"])
        self.assertEqual(res["failure_mode"], "INSUFFICIENT_STRATUM_DATA")
        for gid in ("G1", "G2", "G3", "G4", "G5", "G6"):
            self.assertFalse(res["gates"][gid]["passed"])

    def test_zero_accepted_windows_in_stratum_fails_closed_safely(self) -> None:
        rows = _build_controlled_cohort(
            per_stratum_specs={
                "L": [(1.5, 0.9, True, ())] * 5,
                "M": [(1.5, 0.9, True, ())] * 5,
                "D": [(12.0, 0.1, False, ("haar_face_miss",))] * 5,
            }
        )
        res = evaluate_fairness_gates(rows, tier="tier1")
        self.assertFalse(res["release_pass"])
        self.assertIsNone(res["strata"]["D"]["mae_bpm"])
        self.assertEqual(res["strata"]["D"]["people_without_estimates"], 5)
        self.assertFalse(res["gates"]["G1"]["passed"])
        self.assertFalse(res["gates"]["G2"]["passed"])
        self.assertFalse(res["gates"]["G3"]["passed"])
        self.assertFalse(res["gates"]["G4"]["passed"])

    def test_per_gate_disparate_impact_defect_threshold(self) -> None:
        # 15% vs 2% = 13 pp (> 10 pp) flagged; symmetric 8% NOT flagged.
        def pat(n_amp: int, n_sym: int) -> List[Tuple[float, float, bool, Tuple[str, ...]]]:
            total = 100
            n_ok = total - n_amp - n_sym
            return (
                [(1.5, 0.9, True, ())] * n_ok
                + [(4.0, 0.2, False, ("amplitude_floor",))] * n_amp
                + [(4.0, 0.2, False, ("motion_color_jump",))] * n_sym
            )

        rows = _build_controlled_cohort(
            per_stratum_specs={
                "L": pat(2, 8),
                "M": pat(3, 8),
                "D": pat(15, 8),
            }
        )
        res = evaluate_fairness_gates(rows, tier="tier1")
        self.assertEqual(res["disparate_impact_gate_defects"], ["amplitude_floor"])
        self.assertFalse(res["per_gate_rejection_breakdown"]["motion_color_jump"]["disparate_impact_defect"])
        self.assertTrue(res["per_gate_rejection_breakdown"]["amplitude_floor"]["disparate_impact_defect"])


class TestBenchAdapterAndBootstrap(unittest.TestCase):
    def test_from_bench_records_list_and_dict_formats(self) -> None:
        # Construct mirrxor-bench/1 compatible records (including a fit record that must be ignored)
        records = [
            {
                "person_id": "FIT01",
                "day": 0,
                "start_s": 0.0,
                "window_id": "FIT01-w0",
                "role": "fit",
                "condition": "original",
                "reference_bpm": 70.0,
                "subgroups": {"tone": "L"},
                "estimates": [],
            }
        ]
        tone_map = {"tone_a": "L", "tone_b": "M", "tone_c": "D"}
        for tone_tok in ("tone_a", "tone_b", "tone_c"):
            for p in range(5):
                for w in range(5):
                    records.append(
                        {
                            "person_id": f"{tone_tok}-{p}",
                            "day": 1,
                            "start_s": float(w * 20),
                            "window_id": f"{tone_tok}-{p}-w{w}",
                            "role": "test",
                            "condition": "original",
                            "reference_bpm": 75.0,
                            "subgroups": {"tone": tone_tok},
                            "estimates": [
                                {"method": "pos", "bpm": 76.5, "quality": 0.85},
                                {"method": "model", "calibration_s": 300, "bpm": 75.5, "quality": 0.90},
                            ],
                        }
                    )

        obs_pos = from_bench_records(records, arm="pos", condition="original", stratum_map=tone_map)
        self.assertEqual(len(obs_pos), 75)  # fit window ignored
        res_pos = evaluate_fairness_gates(obs_pos, tier="tier1")
        self.assertTrue(res_pos["release_pass"])
        self.assertAlmostEqual(res_pos["strata"]["D"]["mae_bpm"], 1.5, places=9)

        obs_cal = from_bench_records(records, arm="model@300s", condition="original", stratum_map=tone_map)
        res_cal = evaluate_fairness_gates(obs_cal, tier="tier1")
        self.assertTrue(res_cal["release_pass"])
        self.assertAlmostEqual(res_cal["strata"]["L"]["mae_bpm"], 0.5, places=9)

        # Missing arm falls back to not_reported abstention -> fails closed!
        obs_missing = from_bench_records(records, arm="missing_arm", condition="original", stratum_map=tone_map)
        res_missing = evaluate_fairness_gates(obs_missing, tier="tier1")
        self.assertFalse(res_missing["release_pass"])
        self.assertIn("not_reported", res_missing["per_gate_rejection_breakdown"])

    def test_bootstrap_determinism_and_10k_performance(self) -> None:
        cohort = generate_cohort("honest_balanced", seed=11, people_per_stratum=15, windows_per_person=12, tiers=("tier1",))
        r1 = evaluate_fairness_gates(cohort, tier="tier1", bootstrap_resamples=1000, bootstrap_seed=42)
        r2 = evaluate_fairness_gates(cohort, tier="tier1", bootstrap_resamples=1000, bootstrap_seed=42)
        self.assertEqual(r1["bootstrap"], r2["bootstrap"])

        for s in STRATA:
            lo, hi = r1["bootstrap"]["stratum_mae_bpm_ci95"][s]
            pt = r1["strata"][s]["mae_bpm"]
            self.assertLessEqual(lo, pt)
            self.assertLessEqual(pt, hi)

        # Verify 10,000-replicate bootstrap per Section 4.3 runs fast (< 1.5s)
        t0 = time.perf_counter()
        r10k = evaluate_fairness_gates(cohort, tier="tier1", bootstrap_resamples=10000, bootstrap_seed=42)
        dt = time.perf_counter() - t0
        self.assertEqual(r10k["bootstrap"]["resamples"], 10000)
        self.assertLess(dt, 1.5)

        summary = render_summary(r1)
        self.assertIn("Tier: tier1", summary)
        self.assertIn("G6:", summary)


class Test200CohortMonteCarloSuite(unittest.TestCase):
    mc_results: Dict[str, object]
    mc_runtime_s: float
    mc_peak_rss_mb: float

    @classmethod
    def setUpClass(cls) -> None:
        t0 = time.perf_counter()
        cls.mc_results = run_monte_carlo(
            PROFILE_NAMES,
            n_cohorts=200,
            base_seed=0,
            people_per_stratum=15,
            windows_per_person=12,
        )
        cls.mc_runtime_s = time.perf_counter() - t0
        cls.mc_peak_rss_mb = peak_rss_mb()

    def test_c1_honest_balanced_clears_g1_to_g6(self) -> None:
        p = self.mc_results["profiles"]["honest_balanced"]  # type: ignore[index]
        self.assertGreaterEqual(p["tier1_pass_rate"], 0.98)
        self.assertGreaterEqual(p["tier2_pass_rate"], 0.98)
        self.assertGreaterEqual(p["joint_pass_rate"], 0.98)
        self.assertEqual(p["tier1_disparate_impact_defects"], {})

    def test_c2_accuracy_biased_dark_zero_false_passes(self) -> None:
        p = self.mc_results["profiles"]["accuracy_biased_dark"]  # type: ignore[index]
        self.assertEqual(p["tier1_pass_count"], 0)
        self.assertEqual(p["tier2_pass_count"], 0)
        self.assertEqual(p["joint_pass_count"], 0)
        self.assertEqual(p["tier1_gate_fail_counts"]["G1"], 200)
        self.assertEqual(p["tier1_gate_fail_counts"]["G2"], 200)
        self.assertEqual(p["tier1_gate_fail_counts"]["G5"], 200)
        self.assertEqual(p["tier1_gate_fail_counts"]["G6"], 200)

    def test_c3_coverage_starving_abstainer_caught_100_percent(self) -> None:
        p = self.mc_results["profiles"]["coverage_starving_abstainer"]  # type: ignore[index]
        # Zero false passes across all 200 seeded cohorts!
        self.assertEqual(p["tier1_pass_count"], 0)
        self.assertEqual(p["tier2_pass_count"], 0)
        self.assertEqual(p["joint_pass_count"], 0)
        # Proves why accuracy-only evaluation fails: naive G1 & G2 pass >= 90% (actually 100%)
        self.assertGreaterEqual(p["tier1_naive_g1_g2_pass_count"], 180)
        # Caught as COVERAGE_DISPARITY_FAILURE in 200/200 cohorts across both tiers
        self.assertEqual(p["tier1_failure_modes"].get("COVERAGE_DISPARITY_FAILURE"), 200)
        self.assertEqual(p["tier2_failure_modes"].get("COVERAGE_DISPARITY_FAILURE"), 200)
        self.assertEqual(p["tier1_gate_fail_counts"]["G3"], 200)
        self.assertEqual(p["tier1_gate_fail_counts"]["G4"], 200)
        self.assertEqual(p["tier1_gate_fail_counts"]["G5"], 200)
        self.assertEqual(p["tier1_gate_fail_counts"]["G6"], 200)
        self.assertEqual(p["tier1_disparate_impact_defects"].get("amplitude_floor"), 200)
        self.assertEqual(p["tier1_disparate_impact_defects"].get("haar_face_miss"), 200)

    def test_c4_low_lux_only_degrader_passes_tier1_fails_tier2(self) -> None:
        p = self.mc_results["profiles"]["low_lux_only_degrader"]  # type: ignore[index]
        self.assertGreaterEqual(p["tier1_pass_rate"], 0.98)
        self.assertEqual(p["tier2_pass_count"], 0)
        self.assertEqual(p["joint_pass_count"], 0)
        for gid in ("G1", "G2", "G3", "G4", "G5", "G6"):
            self.assertEqual(p["tier2_gate_fail_counts"][gid], 200)

    def test_c5_quality_misranked_dark_proves_g5_non_redundancy(self) -> None:
        p = self.mc_results["profiles"]["quality_misranked_dark"]  # type: ignore[index]
        self.assertEqual(p["tier1_pass_count"], 0)
        self.assertEqual(p["tier2_pass_count"], 0)
        self.assertEqual(p["joint_pass_count"], 0)
        # Passes nominal G1-G4 in the vast majority of cohorts, yet G5 catches 200/200!
        self.assertGreaterEqual(p["tier1_g1_to_g4_pass_count"], 180)
        self.assertEqual(p["tier1_gate_fail_counts"]["G5"], 200)

    def test_c6_zero_bias_high_variance_dark_caught(self) -> None:
        p = self.mc_results["profiles"]["zero_bias_high_variance_dark"]  # type: ignore[index]
        self.assertEqual(p["tier1_pass_count"], 0)
        self.assertEqual(p["tier2_pass_count"], 0)
        self.assertEqual(p["joint_pass_count"], 0)
        self.assertLess(abs(p["tier1_mean_stratum_d_bias_bpm"]), 1.5)
        self.assertGreater(p["tier1_mean_stratum_d_error_sd_bpm"], 8.0)

    def test_c8_shared_machine_resource_caps(self) -> None:
        self.assertLess(self.mc_runtime_s, 15.0)
        self.assertLess(self.mc_peak_rss_mb, 150.0)


if __name__ == "__main__":
    unittest.main()
