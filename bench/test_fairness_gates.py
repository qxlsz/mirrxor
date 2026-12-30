"""Forward, reverse, anti-gaming, CLI, privacy, and 200-cohort Monte Carlo tests for bench.fairness_gates.

Run from the project root:
  python3 -m unittest -v bench.test_fairness_gates
All inputs are synthetic. No participant data, cameras, or network access.
"""

from __future__ import annotations

import ast
import contextlib
import io
import json
import math
from pathlib import Path
import random
import sys
import tempfile
import time
import unittest
from typing import Dict, List, Tuple

from bench import fairness_gates, render, schema, score
from bench.__main__ import main
from bench.fairness_gates import (
    PROFILE_NAMES,
    STRATA,
    TIER_CONFIGS,
    ValidationError,
    WindowObservation,
    build_synthetic_bench_records,
    evaluate_fairness_gates,
    evaluate_multi_tier,
    from_bench_records,
    generate_cohort,
    map_stratum,
    parse_stratum_map,
    peak_rss_mb,
    render_summary,
    run_cohort_study,
    run_monte_carlo,
    score_fairness_gates,
)

HERE = Path(__file__).resolve().parent


def _build_controlled_cohort(
    *,
    per_stratum_specs: Dict[str, List[Tuple[float, float, bool, Tuple[str, ...]]]],
    people_per_stratum: int = 5,
    condition: str = "tier1_nominal",
    ref_bpm: float = 72.0,
) -> List[WindowObservation]:
    """Build deterministic cohort where every person in stratum s gets the exact same window pattern."""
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
        self.assertEqual(map_stratum(ita_deg=41.001), "L")
        self.assertEqual(map_stratum(ita_deg=41.0), "M")
        self.assertEqual(map_stratum(ita_deg=10.001), "M")
        self.assertEqual(map_stratum(ita_deg=10.0), "D")
        self.assertEqual(map_stratum(ita_deg=-45.0), "D")

        for mst in (1, 2, 3):
            self.assertEqual(map_stratum(mst=mst), "L")
        for mst in (4, 5, 6):
            self.assertEqual(map_stratum(mst=mst), "M")
        for mst in (7, 8, 9, 10):
            self.assertEqual(map_stratum(mst=mst), "D")

        for fst in (1, 2):
            self.assertEqual(map_stratum(fst=fst), "L")
        for fst in (3, 4):
            self.assertEqual(map_stratum(fst=fst), "M")
        for fst in (5, 6):
            self.assertEqual(map_stratum(fst=fst), "D")

        self.assertEqual(map_stratum("light"), "L")
        self.assertEqual(map_stratum("STRATUM_M"), "M")
        self.assertEqual(map_stratum("Dark"), "D")
        # Interoperability aliases with bench/change_gates.py FST/MST labels
        self.assertEqual(map_stratum("I-II"), "L")
        self.assertEqual(map_stratum("III-IV"), "M")
        self.assertEqual(map_stratum("V-VI"), "D")
        self.assertEqual(map_stratum("MST1-3"), "L")
        self.assertEqual(map_stratum("MST4-6"), "M")
        self.assertEqual(map_stratum("MST7-10"), "D")

    def test_map_stratum_precedence(self) -> None:
        self.assertEqual(map_stratum("D", ita_deg=55.0, mst=1, fst=1), "D")
        self.assertEqual(map_stratum(ita_deg=5.0, mst=1, fst=1), "D")
        self.assertEqual(map_stratum(mst=9, fst=1), "D")

    def test_reverse_validation_rejects_bad_inputs_without_echoing_ids(self) -> None:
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
            person_id="SECRET_PERSON_42",
            window_id="SECRET_WINDOW_99",
            stratum="L",
            condition="tier1_nominal",
            reference_bpm=70.0,
            estimate_bpm=71.0,
            quality_score=0.9,
        )

        with self.assertRaises(ValidationError):
            evaluate_fairness_gates(
                [WindowObservation(**{**base.__dict__, "rejection_reasons": ("low_snr",)})]
            )
        with self.assertRaises(ValidationError):
            evaluate_fairness_gates(
                [WindowObservation(**{**base.__dict__, "estimate_bpm": float("nan")})]
            )
        with self.assertRaises(ValidationError):
            evaluate_fairness_gates(
                [WindowObservation(**{**base.__dict__, "quality_score": float("inf")})]
            )
        with self.assertRaises(ValidationError):
            evaluate_fairness_gates(
                [WindowObservation(**{**base.__dict__, "reference_bpm": 10.0})]
            )
        # Duplicate (window_id, condition) must not echo identifiers
        with self.assertRaises(ValidationError) as dup_ctx:
            evaluate_fairness_gates([base, base])
        self.assertNotIn("SECRET_WINDOW_99", str(dup_ctx.exception))
        # Conflicting strata for same person_id must not echo identifiers
        conflict = WindowObservation(**{**base.__dict__, "window_id": "W2", "stratum": "D"})
        with self.assertRaises(ValidationError) as conf_ctx:
            evaluate_fairness_gates([base, conflict])
        self.assertNotIn("SECRET_PERSON_42", str(conf_ctx.exception))
        # Unknown tier
        with self.assertRaises(ValidationError):
            evaluate_fairness_gates([base], tier="tier99")
        # Bad stratum map specs
        with self.assertRaises(ValidationError):
            parse_stratum_map("bad_entry_without_equals")
        with self.assertRaises(ValidationError):
            parse_stratum_map("tone_a=invalid_stratum")

    def test_pure_stdlib_imports_only(self) -> None:
        import importlib.util
        import sysconfig

        source = (HERE / "fairness_gates.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        stdlib_names = set(getattr(sys, "stdlib_module_names", ()))
        stdlib_roots = {
            Path(sysconfig.get_paths()["stdlib"]).resolve(),
            Path(sysconfig.get_paths()["platstdlib"]).resolve(),
        }

        def is_stdlib(mod: str) -> bool:
            if mod in stdlib_names or mod in sys.builtin_module_names or mod == "__future__":
                return True
            spec = importlib.util.find_spec(mod)
            if spec is None or spec.origin is None:
                return False
            if spec.origin in ("built-in", "frozen"):
                return True
            origin = Path(spec.origin).resolve()
            return any(root in origin.parents for root in stdlib_roots) and "site-packages" not in origin.parts

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertTrue(is_stdlib(top), f"non-stdlib import: {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    self.assertTrue(top == "bench" or is_stdlib(top), f"non-stdlib import: {node.module}")


class TestAnalyticForwardFormulas(unittest.TestCase):
    def test_equal_participant_weighting_with_unequal_window_counts(self) -> None:
        rows: List[WindowObservation] = []
        for s in STRATA:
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
            self.assertAlmostEqual(st["aurc_bpm"], 2.125, places=9)
            self.assertAlmostEqual(st["mae_at_matched_coverage_bpm"], 3.75, places=9)

    def test_aurc_exact_constant_perfect_vs_inverted_and_tie_interpolation(self) -> None:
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
        self.assertAlmostEqual(
            res["strata"]["D"]["aurc_bpm"], 0.25 * (6.0 + 4.5 + 11.0 / 3.0 + 3.0), places=9
        )
        self.assertAlmostEqual(res["strata"]["D"]["mae_at_matched_coverage_bpm"], 3.50, places=9)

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
            ok_rows = _build_controlled_cohort(
                per_stratum_specs={s: [(limit, 0.9, True, ())] * 5 for s in STRATA},
                condition=tier,
            )
            res_ok = evaluate_fairness_gates(ok_rows, tier=tier)
            self.assertTrue(res_ok["gates"]["G1"]["passed"])
            self.assertTrue(res_ok["release_pass"])

            bad_rows = _build_controlled_cohort(
                per_stratum_specs={s: [(limit + 1e-6, 0.9, True, ())] * 5 for s in STRATA},
                condition=tier,
            )
            res_bad = evaluate_fairness_gates(bad_rows, tier=tier)
            self.assertFalse(res_bad["gates"]["G1"]["passed"])
            for gid in ("G2", "G3", "G4", "G5", "G6"):
                self.assertTrue(res_bad["gates"][gid]["passed"])
            self.assertFalse(res_bad["release_pass"])

    def test_g2_boundary_and_non_dark_disparity(self) -> None:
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

        bad_rows = _build_controlled_cohort(
            per_stratum_specs={
                "L": [(2.0, 0.9, True, ())] * 5,
                "M": [(3.0, 0.9, True, ())] * 5,
                "D": [(4.0 + 1e-6, 0.9, True, ())] * 5,
            }
        )
        self.assertFalse(evaluate_fairness_gates(bad_rows, tier="tier1")["gates"]["G2"]["passed"])

        med_bad_rows = _build_controlled_cohort(
            per_stratum_specs={
                "L": [(2.0, 0.9, True, ())] * 5,
                "M": [(4.0 + 1e-6, 0.9, True, ())] * 5,
                "D": [(2.0, 0.9, True, ())] * 5,
            }
        )
        self.assertFalse(evaluate_fairness_gates(med_bad_rows, tier="tier1")["gates"]["G2"]["passed"])

    def test_g3_and_g4_exact_boundaries_including_ieee754_subtraction(self) -> None:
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
        cohort = [
            obs
            for obs in generate_cohort(
                "honest_balanced", seed=1, people_per_stratum=5, windows_per_person=4, tiers=("tier1",)
            )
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
        for gid in ("G1", "G2", "G3", "G4"):
            self.assertFalse(res["gates"][gid]["passed"])

    def test_per_gate_disparate_impact_defect_threshold(self) -> None:
        def pat(n_amp: int, n_sym: int) -> List[Tuple[float, float, bool, Tuple[str, ...]]]:
            total = 100
            n_ok = total - n_amp - n_sym
            return (
                [(1.5, 0.9, True, ())] * n_ok
                + [(4.0, 0.2, False, ("amplitude_floor",))] * n_amp
                + [(4.0, 0.2, False, ("motion_color_jump",))] * n_sym
            )

        rows = _build_controlled_cohort(
            per_stratum_specs={"L": pat(2, 8), "M": pat(3, 8), "D": pat(15, 8)}
        )
        res = evaluate_fairness_gates(rows, tier="tier1")
        self.assertEqual(res["disparate_impact_gate_defects"], ["amplitude_floor"])
        self.assertFalse(res["per_gate_rejection_breakdown"]["motion_color_jump"]["disparate_impact_defect"])
        self.assertTrue(res["per_gate_rejection_breakdown"]["amplitude_floor"]["disparate_impact_defect"])


class TestBenchIntegrationSchemaAndCLI(unittest.TestCase):
    def call_cli(self, *argv: object) -> Tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                main([str(a) for a in argv])
                code = 0
            except SystemExit as stop:
                code = stop.code if isinstance(stop.code, int) else 1
        return code, out.getvalue(), err.getvalue()

    def test_from_bench_records_list_and_validated_dict_formats(self) -> None:
        raw_records = [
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
                    # Include an abstained window with pre-gate raw_bpm & quality
                    abstained = w == 4
                    raw_records.append(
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
                                (
                                    {
                                        "method": "pos",
                                        "bpm": None,
                                        "raw_bpm": 77.0,
                                        "quality": 0.40,
                                        "reasons": ["low_snr"],
                                    }
                                    if abstained
                                    else {"method": "pos", "bpm": 76.5, "quality": 0.85}
                                ),
                                {
                                    "method": "model",
                                    "calibration_s": 300,
                                    "bpm": 75.5,
                                    "quality": 0.90,
                                },
                            ],
                        }
                    )

        # Validate through bench.schema (dict-format estimates) AND raw list-format estimates
        validated = schema.validate_records(raw_records)
        for source in (raw_records, validated):
            obs_pos = from_bench_records(source, arm="pos", condition="original", stratum_map=tone_map)
            self.assertEqual(len(obs_pos), 75)
            res_pos = evaluate_fairness_gates(obs_pos, tier="tier1")
            self.assertTrue(res_pos["release_pass"])
            self.assertAlmostEqual(res_pos["strata"]["D"]["coverage"], 0.80, places=9)
            self.assertAlmostEqual(res_pos["strata"]["D"]["estimable_coverage"], 1.0, places=9)
            self.assertAlmostEqual(res_pos["strata"]["D"]["mae_bpm"], 1.5, places=9)

            obs_cal = from_bench_records(source, arm="model@300s", condition="original", stratum_map=tone_map)
            res_cal = evaluate_fairness_gates(obs_cal, tier="tier1")
            self.assertTrue(res_cal["release_pass"])
            self.assertAlmostEqual(res_cal["strata"]["L"]["mae_bpm"], 0.5, places=9)

            obs_missing = from_bench_records(
                source, arm="missing_arm", condition="original", stratum_map=tone_map
            )
            res_missing = evaluate_fairness_gates(obs_missing, tier="tier1")
            self.assertFalse(res_missing["release_pass"])
            self.assertIn("not_reported", res_missing["per_gate_rejection_breakdown"])

    def test_raw_bpm_roundtrip_and_strict_json_and_no_id_leaks(self) -> None:
        # Honest profile with raw_bpm passes both tiers via bench.schema -> score_fairness_gates
        honest = build_synthetic_bench_records(
            "honest_balanced", seed=3, people_per_stratum=10, windows_per_person=10
        )
        # Also verify bench.score.score still works seamlessly on records with raw_bpm
        bench_rep = score.score(honest, baseline_condition="tier1_nominal", resamples=0)
        self.assertEqual(bench_rep["inputs"]["people"], 30)

        fg_rep = score_fairness_gates(
            honest,
            condition="tier1_nominal",
            tier2_condition="tier2_challenging",
        )
        self.assertTrue(fg_rep["arms"]["pos"]["joint_release_pass"])
        # Strict JSON serialization and no person_id / window_id leakage
        payload = json.dumps(fg_rep, allow_nan=False) + render.fairness_gates(fg_rep)
        for rec in honest:
            self.assertNotIn(rec["person_id"], payload)
            self.assertNotIn(rec["window_id"], payload)

        # Edge case: zero AURC denominator (infinite G5 ratio) still serializes with allow_nan=False
        zero_inf_rows = []
        for s, err in (("L", 0.0), ("M", 0.0), ("D", 0.5)):
            for p in range(5):
                zero_inf_rows.append({
                    "person_id": f"{s}{p}",
                    "window_id": f"{s}{p}-w0",
                    "day": 0,
                    "start_s": 0.0,
                    "role": "test",
                    "condition": "original",
                    "reference_bpm": 70.0,
                    "subgroups": {"tone": s},
                    "estimates": [{"method": "pos", "bpm": 70.0 + err, "quality": 0.9}],
                })
        z_rep = score_fairness_gates(schema.validate_records(zero_inf_rows))
        self.assertFalse(z_rep["arms"]["pos"]["gates"]["G5"]["passed"])
        self.assertIsNone(z_rep["arms"]["pos"]["gates"]["G5"]["value"])
        json.dumps(z_rep, allow_nan=False)

    def test_small_group_suppression_with_companion_in_score_fairness_gates(self) -> None:
        # L=7, M=5, D=3 -> D is under min_people=5, so D and companion M are suppressed.
        rows = []
        for s, n_people in (("L", 7), ("M", 5), ("D", 3)):
            for p in range(n_people):
                rows.append({
                    "person_id": f"{s}{p}",
                    "window_id": f"{s}{p}-w0",
                    "day": 0,
                    "start_s": 0.0,
                    "role": "test",
                    "condition": "original",
                    "reference_bpm": 72.0,
                    "subgroups": {"tone": s},
                    "estimates": [{"method": "pos", "bpm": 73.0, "quality": 0.9}],
                })
        rep = score_fairness_gates(schema.validate_records(rows), min_people_per_stratum=5)
        arm = rep["arms"]["pos"]
        self.assertFalse(arm["release_pass"])
        self.assertEqual(arm["failure_mode"], "INSUFFICIENT_STRATUM_DATA")
        self.assertEqual(arm["strata"]["D"], {"suppressed": True})
        self.assertEqual(arm["strata"]["M"], {"suppressed": True})
        self.assertEqual(arm["strata"]["L"]["n_participants"], 7)
        self.assertEqual(arm["suppressed_strata"], ["D", "M"])
        json.dumps(rep, allow_nan=False)

    def test_cli_fairness_gates_file_and_synthetic_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fairness.jsonl"
            records = build_synthetic_bench_records(
                "coverage_starving_abstainer",
                seed=5,
                people_per_stratum=8,
                windows_per_person=10,
                tiers=("tier1", "tier2"),
            )
            # Reconstruct raw JSONL lines (estimates as list)
            raw_lines = []
            for r in records:
                est_list = []
                for e in r["estimates"].values():
                    item = {"method": e["method"], "bpm": e["bpm"]}
                    if e["bpm"] is None:
                        item["reasons"] = e["reasons"]
                    if e["raw_bpm"] is not None:
                        item["raw_bpm"] = e["raw_bpm"]
                    if e["quality"] is not None:
                        item["quality"] = e["quality"]
                    est_list.append(item)
                raw_lines.append(json.dumps({
                    "person_id": r["person_id"],
                    "day": r["day"],
                    "start_s": r["start_s"],
                    "duration_s": r["duration_s"],
                    "window_id": r["window_id"],
                    "role": r["role"],
                    "condition": r["condition"],
                    "reference_bpm": r["reference_bpm"],
                    "subgroups": r["subgroups"],
                    "estimates": est_list,
                }))
            path.write_text("\n".join(raw_lines) + "\n", encoding="utf-8")

            # Single-tier JSON via CLI
            code, out, err = self.call_cli(
                "fairness-gates", path, "--condition", "tier1_nominal", "--tier", "tier1"
            )
            self.assertEqual(code, 0, err)
            parsed = json.loads(out)
            self.assertEqual(parsed["kind"], "fairness_gates")
            self.assertFalse(parsed["arms"]["pos"]["release_pass"])
            self.assertEqual(parsed["arms"]["pos"]["failure_mode"], "COVERAGE_DISPARITY_FAILURE")

            # Multi-tier Markdown written to --out
            md_path = Path(folder) / "fairness.md"
            code, out, err = self.call_cli(
                "fairness-gates", path,
                "--condition", "tier1_nominal",
                "--tier2-condition", "tier2_challenging",
                "--format", "markdown",
                "--out", md_path,
            )
            self.assertEqual((code, out), (0, ""), err)
            md_text = md_path.read_text(encoding="utf-8")
            self.assertIn("COVERAGE_DISPARITY_FAILURE", md_text)
            self.assertIn("pos (tier1)", md_text)
            self.assertIn("pos (tier2)", md_text)

            # Synthetic CLI mode (small cohort count for fast CLI test)
            code, out, err = self.call_cli(
                "fairness-gates", "--synthetic", "--cohorts", 3,
                "--people-per-stratum", 8, "--windows-per-person", 8,
                "--format", "markdown",
            )
            self.assertEqual(code, 0, err)
            self.assertIn("coverage_starving_abstainer", out)
            self.assertIn("0/3", out)

            # Reverse CLI error checks (exit status 2)
            self.assertEqual(self.call_cli("fairness-gates")[0], 2)
            self.assertEqual(self.call_cli("fairness-gates", path, "--synthetic")[0], 2)
            self.assertEqual(self.call_cli("fairness-gates", "--synthetic", "--cohorts", 0)[0], 2)
            self.assertEqual(self.call_cli("fairness-gates", path, "--min-group-people", 0)[0], 2)
            self.assertEqual(self.call_cli("fairness-gates", Path(folder) / "missing.jsonl")[0], 2)

    def test_bootstrap_determinism_and_10k_performance(self) -> None:
        cohort = generate_cohort(
            "honest_balanced", seed=11, people_per_stratum=15, windows_per_person=12, tiers=("tier1",)
        )
        r1 = evaluate_fairness_gates(cohort, tier="tier1", bootstrap_resamples=1000, bootstrap_seed=42)
        r2 = evaluate_fairness_gates(cohort, tier="tier1", bootstrap_resamples=1000, bootstrap_seed=42)
        self.assertEqual(r1["bootstrap"], r2["bootstrap"])

        for s in STRATA:
            lo, hi = r1["bootstrap"]["stratum_mae_bpm_ci95"][s]
            pt = r1["strata"][s]["mae_bpm"]
            self.assertLessEqual(lo, pt)
            self.assertLessEqual(pt, hi)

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
        cls.mc_results = run_cohort_study(
            cohorts=200,
            people_per_stratum=15,
            windows_per_person=12,
            seed=0,
            profiles=PROFILE_NAMES,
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
        for gid in ("G1", "G2", "G5", "G6"):
            self.assertEqual(p["tier1_gate_fail_counts"][gid], 200)

    def test_c3_coverage_starving_abstainer_caught_100_percent(self) -> None:
        p = self.mc_results["profiles"]["coverage_starving_abstainer"]  # type: ignore[index]
        self.assertEqual(p["tier1_pass_count"], 0)
        self.assertEqual(p["tier2_pass_count"], 0)
        self.assertEqual(p["joint_pass_count"], 0)
        self.assertGreaterEqual(p["tier1_naive_g1_g2_pass_count"], 180)
        self.assertEqual(p["tier1_failure_modes"].get("COVERAGE_DISPARITY_FAILURE"), 200)
        self.assertEqual(p["tier2_failure_modes"].get("COVERAGE_DISPARITY_FAILURE"), 200)
        for gid in ("G3", "G4", "G5", "G6"):
            self.assertEqual(p["tier1_gate_fail_counts"][gid], 200)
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
        self.assertGreaterEqual(p["tier1_g1_to_g4_pass_count"], 180)
        self.assertEqual(p["tier1_gate_fail_counts"]["G5"], 200)

    def test_c6_zero_bias_high_variance_dark_caught(self) -> None:
        p = self.mc_results["profiles"]["zero_bias_high_variance_dark"]  # type: ignore[index]
        self.assertEqual(p["tier1_pass_count"], 0)
        self.assertEqual(p["tier2_pass_count"], 0)
        self.assertEqual(p["joint_pass_count"], 0)
        self.assertLess(abs(p["tier1_mean_stratum_d_bias_bpm"]), 1.5)
        self.assertGreater(p["tier1_mean_stratum_d_error_sd_bpm"], 8.0)

    def test_c8_shared_machine_resource_caps_and_json_compliance(self) -> None:
        self.assertLess(self.mc_runtime_s, 15.0)
        self.assertLess(self.mc_peak_rss_mb, 150.0)
        json.dumps(self.mc_results, allow_nan=False)
        md = render.fairness_gates(self.mc_results)
        self.assertIn("honest_balanced", md)
        self.assertIn("coverage_starving_abstainer", md)


if __name__ == "__main__":
    unittest.main()
