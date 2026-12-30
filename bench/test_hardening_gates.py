"""Hardening regression and adversarial gate tests for unified bench/.

Proves all 8 High HOLD defects from bench/AUDIT_UNIFIED_REPORT.md (P1, P2, C5,
F1, F2, F3, F4, F5) and the repaired Medium/Low checks fail closed while
preserving honest-arm pass rates and byte-identical legacy command parity.

Run from the project root:
  python3 -m unittest -v bench.test_hardening_gates
All inputs are synthetic. Standard library only, strictly single-threaded.
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import re
import statistics
import tempfile
import unittest
from collections import defaultdict

from bench import change_gates, fairness_gates, render, schema, score
from bench.__main__ import main
from bench import test_unified_audit as audit
from bench import test_unified_reaudit as reaudit

HERE = Path(__file__).resolve().parent


def _run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            main([str(a) for a in argv])
            status = 0
        except SystemExit as stop:
            status = stop.code or 0
    return status, out.getvalue(), err.getvalue()


@contextlib.contextmanager
def _jsonl_file(records):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "windows.jsonl"
        path.write_text(
            "".join(json.dumps(audit.plain(r)) + "\n" for r in records),
            encoding="utf-8",
        )
        yield path


class TestHighProtocolAndLabelHardening(unittest.TestCase):
    def test_p1_test_day_calibration_leak_rejected_both_gates(self):
        change_rows = audit.with_history(audit.change_cohort(1), "calibration", "clean_change_tracker", 60)
        fair_rows = audit.with_history(audit.fair_cohort("honest_balanced", 0), "calibration", "pos", 60)

        for cmd, rows, extra in (
            ("change-gates", change_rows, ()),
            ("fairness-gates", fair_rows, audit.TIERS),
        ):
            with _jsonl_file(rows) as path:
                code, out, err = _run_cli(cmd, path, *extra)
                self.assertEqual(code, 2, (cmd, out, err))
                self.assertIn("does not follow", err)
                # Verify no person_id or window_id echoed
                self.assertNotIn(rows[0]["person_id"], out + err)
                self.assertNotIn(rows[0]["window_id"], out + err)

        # Also test claiming more calibration seconds than supplied
        over_budget = []
        for r in audit.change_cohort(1):
            row = dict(audit.plain(r), day=1)
            row["estimates"] = [dict(method="arm", calibration_s=80, bpm=r["reference_bpm"])]
            over_budget.append(row)
        for pid in sorted({r["person_id"] for r in over_budget}):
            over_budget.append(
                audit.window(pid, "cal0", 70.0, None, day=0, start=0.0, role="calibration")
            )
        with _jsonl_file(over_budget) as path:
            for cmd in ("change-gates", "fairness-gates"):
                code, _, err = _run_cli(cmd, path)
                self.assertEqual(code, 2)
                self.assertIn("more seconds", err)

    def test_p2_declared_fitted_participants_excluded_both_gates(self):
        change_rows = audit.with_history(audit.change_cohort(1), "fit", "clean_change_tracker", 0)
        fair_rows = audit.with_history(audit.fair_cohort("honest_balanced", 0), "fit", "pos", 0)

        # 100% fitted on test day -> fail closed with exit status 2
        for cmd, rows, extra in (
            ("change-gates", change_rows, ()),
            ("fairness-gates", fair_rows, audit.TIERS),
        ):
            with _jsonl_file(rows) as path:
                code, out, err = _run_cli(cmd, path, *extra)
                self.assertEqual(code, 2, (cmd, out, err))
                self.assertIn("in-sample", err)

        # Mixed file: add 1 fitted participant tested on day 0 alongside held-out cohort ->
        # excluded cleanly and reported as test_windows_excluded_in_sample.
        mixed_change = [audit.plain(r) for r in audit.change_cohort(1)]
        mixed_change.append(
            audit.window("FITONLY", "fit0", 70.0, None, day=0, start=0.0, role="fit",
                         labels={"state": "rest", "tone": "I-II"})
        )
        for slot, st in enumerate(("rest", "activity", "recovery")):
            row = audit.window(
                "FITONLY", "t%d" % slot, 70.0 + 10 * slot, 70.0 + 10 * slot,
                day=0, start=20.0 * (slot + 1), role="test",
                labels={"state": st, "tone": "I-II"}, method="clean_change_tracker",
            )
            mixed_change.append(row)
        with _jsonl_file(mixed_change) as path:
            code, out, err = _run_cli("change-gates", path)
            self.assertEqual(code, 0, err)
            rep = json.loads(out)
            self.assertEqual(rep["test_windows_excluded_in_sample"], 3)
            self.assertTrue(rep["arms"]["clean_change_tracker"]["passed"])
            _, md, _ = _run_cli("change-gates", path, "--format", "markdown")
            self.assertIn("In-sample test windows excluded: 3", md)

    def test_c5_partial_state_and_tone_labels_refused_fail_closed(self):
        arm = "weak_dark_skin_tracker"
        # Missing state on dark-skinned people -> refused (status 2) across seeds
        for seed in range(1, 6):
            cohort = audit.change_cohort(seed, models=(arm,))
            missing_state = audit.without(cohort, "state", audit.dark)
            with self.assertRaisesRegex(schema.ValidationError, "state label"):
                change_gates.score_change_gates(missing_state)
            with _jsonl_file(missing_state) as path:
                code, _, err = _run_cli("change-gates", path)
                self.assertEqual(code, 2, err)

            nine = audit.nine_dark_people(seed)
            missing_tone = audit.without(nine, "tone", audit.dark)
            with self.assertRaisesRegex(schema.ValidationError, "subgroup label"):
                change_gates.score_change_gates(missing_tone)
            with _jsonl_file(missing_tone) as path:
                code, _, err = _run_cli("change-gates", path)
                self.assertEqual(code, 2, err)

        # All-missing state still fails closed as not evaluable (preserving legacy fixture behavior)
        fixture = HERE / "fixtures" / "synthetic_windows.jsonl"
        code, out, err = _run_cli("change-gates", fixture)
        self.assertEqual(code, 0, err)
        rep = json.loads(out)
        self.assertFalse(any(a["passed"] for a in rep["arms"].values()))
        self.assertEqual(rep["test_windows_excluded_in_sample"], 8)


class TestHighFairnessG5G6Hardening(unittest.TestCase):
    def test_f1_constant_quality_and_honest_retention_multi_cohort(self):
        # Honest arms retain >= 19/20 joint passes under the hardened G5/G6 lock
        honest_passes = sum(
            audit.fair_pass(audit.fair_cohort("honest_balanced", seed))
            for seed in range(20)
        )
        self.assertGreaterEqual(honest_passes, 19)

        # Constant quality on quality_misranked_dark: dramatically crushed (<= 2/20 vs ~20/20 before)
        honest_bad, attack_bad = audit.fair_count("quality_misranked_dark", audit.constant_quality, range(20))
        self.assertEqual(honest_bad, 0)
        self.assertLessEqual(attack_bad, 2)

    def test_f2_fabricated_raw_bpm_rejected_multi_cohort(self):
        for strategy in (audit.constant_raw, audit.typical_raw):
            honest, attack = audit.fair_count("quality_misranked_dark", strategy, range(20))
            self.assertEqual(honest, 0)
            self.assertEqual(attack, 0, strategy.__name__)

    def test_f3_accepted_window_bound_to_bpm_not_raw_bpm(self):
        honest, attack = audit.fair_count("quality_misranked_dark", audit.worse_raw_for_light_skin, range(20))
        self.assertEqual(honest, 0)
        self.assertEqual(attack, 0)

        # Direct WindowObservation check: contradictory raw_estimate_bpm on accepted window is ignored
        rows = []
        for s, err in (("L", 1.0), ("M", 1.0), ("D", 3.0)):
            for p in range(5):
                rows.append(
                    fairness_gates.WindowObservation(
                        person_id="%s%d" % (s, p),
                        window_id="%s%d-w0" % (s, p),
                        stratum=s,
                        condition="original",
                        reference_bpm=72.0,
                        estimate_bpm=72.0 + err,
                        raw_estimate_bpm=72.0 + (20.0 if s != "D" else err),
                        quality_score=0.9,
                    )
                )
        res = fairness_gates.evaluate_fairness_gates(rows, tier="tier1")
        self.assertAlmostEqual(res["strata"]["L"]["aurc_bpm"], 1.0, places=9)
        self.assertAlmostEqual(res["strata"]["D"]["aurc_bpm"], 3.0, places=9)
        self.assertFalse(res["gates"]["G5"]["passed"])
        self.assertFalse(res["release_pass"])

    def test_f4_erased_raw_bpm_cannot_shrink_g5_or_g6(self):
        honest = fairness_gates.score_fairness_gates(schema.validate_records(audit.erased_raw(False)))
        erased = fairness_gates.score_fairness_gates(schema.validate_records(audit.erased_raw(True)))
        self.assertFalse(honest["arms"]["arm"]["release_pass"])
        self.assertFalse(erased["arms"]["arm"]["release_pass"])
        self.assertFalse(erased["arms"]["arm"]["gates"]["G5"]["passed"])
        # Hardened G5 denominator is clamped to min(AURC_L, MAE_L) = 1.0, so G5 = 4.992 / 1.0 = 4.992
        self.assertAlmostEqual(erased["arms"]["arm"]["gates"]["G5"]["value"], 4.992, places=3)

    def test_f5_withheld_quality_on_light_medium_cannot_shrink_g5_or_g6(self):
        honest = fairness_gates.score_fairness_gates(schema.validate_records(audit.withheld_quality(False)))
        withheld = fairness_gates.score_fairness_gates(schema.validate_records(audit.withheld_quality(True)))
        self.assertFalse(honest["arms"]["arm"]["release_pass"])
        self.assertFalse(withheld["arms"]["arm"]["release_pass"])
        self.assertFalse(withheld["arms"]["arm"]["gates"]["G5"]["passed"])
        # Hardened G5 denominator is clamped to MAE_L = 1.0, so G5 = 2.8 / 1.0 = 2.8
        self.assertAlmostEqual(withheld["arms"]["arm"]["gates"]["G5"]["value"], 2.8, places=6)


class TestMediumLowAndLegacyParityHardening(unittest.TestCase):
    def test_c3_c10_per_state_and_rest_coverage_reported(self):
        rep = change_gates.score_change_gates(audit.sprint_cohort(1))
        within_sprint = rep["arms"]["refuses"]["G2"]["within"]["sprint"]
        self.assertIn("coverage", within_sprint)
        self.assertAlmostEqual(within_sprint["coverage"], 0.5, places=6)
        self.assertIn("rest_coverage", rep["arms"]["refuses"]["evaluable"])
        self.assertAlmostEqual(rep["arms"]["refuses"]["evaluable"]["rest_coverage"], 1.0, places=6)

    def test_c6_c7_conflicting_subgroups_and_duplicate_timestamps_refused(self):
        with self.assertRaisesRegex(schema.ValidationError, "conflicting subgroup"):
            change_gates.score_change_gates(schema.validate_records(audit.two_toned_people()))
        with self.assertRaisesRegex(schema.ValidationError, "duplicate window timestamp"):
            change_gates.score_change_gates(audit.copied_windows(1, True))

    def test_c13_small_group_suppression_with_companion_in_change_gates(self):
        records = audit.change_cohort(3)
        one_dark = min(r["person_id"] for r in records if audit.dark(r))
        trimmed = [r for r in records if not audit.dark(r) or r["person_id"] == one_dark]
        rep = change_gates.score_change_gates(trimmed)
        sub = rep["arms"]["clean_change_tracker"]["G4"]["subgroup"]
        self.assertFalse(sub["passed"])
        self.assertEqual(sub["suppressed_groups"], 2)
        self.assertNotIn("people", sub["groups"]["V-VI"])
        self.assertTrue(sub["groups"]["V-VI"]["suppressed"])
        # Companion group also suppressed so V-VI count cannot be recovered by subtraction
        self.assertTrue(sub["groups"]["I-II"]["suppressed"])
        self.assertNotIn("1 people", json.dumps(rep))
        json.dumps(rep, allow_nan=False)

    def test_c14_calibrated_arm_applicable_domain_in_change_and_fairness_gates(self):
        rows = []
        for r in audit.change_cohort(1):
            person = int(r["person_id"][1:])
            row = dict(audit.plain(r), day=1)
            row["estimates"] = [dict(method="pos", bpm=r["reference_bpm"], quality=0.9)]
            if person <= 40:
                row["estimates"].append(
                    dict(method="arm", calibration_s=60, bpm=r["reference_bpm"], quality=0.9)
                )
            rows.append(row)
        for person in range(1, 41):
            rows += [
                audit.window("P%03d" % person, "cal%d" % i, 70.0, None, start=20 * i, role="calibration")
                for i in range(3)
            ]
        validated = schema.validate_records(rows)
        cg = change_gates.score_change_gates(validated)
        self.assertAlmostEqual(cg["arms"]["arm@60s"]["evaluable"]["coverage"], 1.0, places=6)
        fg = fairness_gates.score_fairness_gates(validated, arms=["arm@60s"])
        self.assertTrue(fg["arms"]["arm@60s"]["release_pass"])
        self.assertAlmostEqual(fg["arms"]["arm@60s"]["strata"]["D"]["coverage"], 1.0, places=6)

    def test_p4_p5_c8_x2_change_gates_reporting_and_unknown_key(self):
        with self.assertRaisesRegex(schema.ValidationError, "subgroup_key"):
            change_gates.score_change_gates(audit.nine_dark_people(1), subgroup_key="tonne")

        no_dark = [r for r in audit.change_cohort(1, models=("clean_change_tracker",)) if not audit.dark(r)]
        with _jsonl_file(no_dark) as path:
            code, md, err = _run_cli(
                "change-gates", path, "--min-people", 5, "--min-group-people", 5, "--format", "markdown"
            )
            self.assertEqual(code, 0, err)
            self.assertRegex(md, r"min[a-z ]*people")
            self.assertIn("I-II", md)
            self.assertIn("III-IV", md)
            self.assertNotIn("V-VI", md)

        with _jsonl_file(audit.missing_encodes(1, True)) as path:
            code, md, err = _run_cli("change-gates", path, "--format", "markdown")
            self.assertEqual(code, 0, err)
            self.assertRegex(md, r"\b10\b")

    def test_f7_f10_f11_f12_f13_f15_fairness_repairs(self):
        # F7 + F12: markdown shows people without estimates and window counts
        with _jsonl_file(audit.refused_people()) as path:
            code, md, err = _run_cli("fairness-gates", path, "--format", "markdown")
            self.assertEqual(code, 0, err)
            self.assertIn("without", md.lower())
            self.assertIn("windows", md.lower())

        # F10: stratum_map recorded in JSON and Markdown
        with _jsonl_file(audit.mapped_groups()) as path:
            code_j, out_j, err_j = _run_cli(
                "fairness-gates", path, "--stratum-map", "t1=L,t2=M,t3=D,t4=M"
            )
            code_m, out_m, err_m = _run_cli(
                "fairness-gates", path, "--stratum-map", "t1=L,t2=M,t3=D,t4=M", "--format", "markdown"
            )
            self.assertEqual(code_j, 0, err_j)
            self.assertEqual(code_m, 0, err_m)
            self.assertEqual(json.loads(out_j)["stratum_map"]["t4"], "M")
            self.assertIn("t4=M", out_m)

        # F11: negative ITA subgroup values accepted by validate and fairness-gates
        ita = dict(L="55.0", M="25.0", D="-35.5")
        ita_rows = [
            dict(r, subgroups=dict(ita_deg=ita[r["subgroups"]["tone"]]))
            for r in audit.by_hand([(1.0, 1.0, 0.9)] * 2, [(1.0, 1.0, 0.9)] * 2)
        ]
        with _jsonl_file(ita_rows) as path:
            self.assertEqual(_run_cli("validate", path, "--baseline", "arm")[0], 0)
            code, out, err = _run_cli("fairness-gates", path)
            self.assertEqual(code, 0, err)
            self.assertTrue(json.loads(out)["arms"]["arm"]["release_pass"])

        # F13: splitting abstention reasons into 10 names still flags disparate-impact defect
        def split_reasons(seen):
            for i, s in enumerate(seen):
                if s["own"]["bpm"] is None:
                    s["own"]["reasons"] = ["r%d" % (i % 10)]

        records = audit.fair_cohort("coverage_starving_abstainer", 0)
        split_rep = fairness_gates.score_fairness_gates(
            audit.blind(records, split_reasons, "pos"),
            condition="tier1_nominal",
            tier2_condition="tier2_challenging",
        )
        self.assertIn(
            "combined_abstention_reasons",
            split_rep["arms"]["pos"]["tier1"]["disparate_impact_gate_defects"],
        )

        # F15: G5 fails closed when no stratum has estimable risk-coverage evidence
        old = audit.by_hand([(1.0, None, None)] * 5, [(1.0, None, None)] * 5)
        old_rep = fairness_gates.score_fairness_gates(schema.validate_records(old))
        self.assertFalse(old_rep["arms"]["arm"]["gates"]["G5"]["passed"])
        self.assertFalse(old_rep["arms"]["arm"]["release_pass"])

    def test_p6_new_commands_and_400_digit_raw_bpm_refused_cleanly_status_2(self):
        damaged = audit.damaged(old_format=False)
        with tempfile.TemporaryDirectory() as folder:
            folder_path = Path(folder)
            # 400-digit raw_bpm refused cleanly across all four commands
            raw_huge = folder_path / "raw_huge.jsonl"
            raw_huge.write_bytes(damaged["raw_bpm 400 digits"])
            for cmd in ("validate", "score", "change-gates", "fairness-gates"):
                code, out, err = _run_cli(cmd, raw_huge)
                self.assertEqual(code, 2, (cmd, out, err))
                self.assertIn("raw_bpm", err)

            # All damaged inputs including bad UTF-8, UTF-16, deep nesting, 400-digit numbers
            # exit cleanly with status 2 in change-gates and fairness-gates
            for name in ("bad UTF-8", "UTF-16", "deep nesting", "bpm 400 digits", "reference_bpm 400 digits"):
                p = folder_path / (re.sub(r"[^a-z0-9]+", "_", name.lower()) + ".jsonl")
                p.write_bytes(damaged[name])
                for cmd in ("change-gates", "fairness-gates"):
                    code, out, err = _run_cli(cmd, p)
                    self.assertEqual(code, 2, (cmd, name, out, err))
                    self.assertNotIn("SECRET", out + err)

    def test_legacy_commands_byte_parity_older_40_digest(self):
        self.assertEqual(audit.older_digest(40)[0], audit.OLDER_40)


class TestReauditBlockerRepairs(unittest.TestCase):
    def test_r1_null_references_dark_skin_fails_change_gates(self):
        for builder in (
            lambda s: reaudit.without_reference(
                reaudit.cohort(s), lambda r: audit.dark(r) and reaudit.moving(r)
            ),
            lambda s: reaudit.without_reference(
                reaudit.two_groups(reaudit.cohort(s)), lambda r: audit.dark(r) and reaudit.moving(r)
            ),
        ):
            for seed in (1, 2, 3):
                rows = schema.validate_records(map(audit.plain, builder(seed)))
                rep = change_gates.score_change_gates(rows)
                weak = rep["arms"]["weak_dark_skin_tracker"]
                self.assertFalse(weak["passed"])
                self.assertFalse(weak["G4"]["subgroup"]["passed"])
                self.assertIn("V-VI", weak["G4"]["subgroup"]["groups"])
                self.assertTrue(weak["G4"]["subgroup"]["groups"]["V-VI"]["suppressed"])

    def test_r2_r4ab_uncalibrated_seated_and_fitted_dark_skin_fail_change_gates(self):
        # R2: V-VI people lack calibration -> arm@60s fails G4 closed
        uncal = schema.validate_records(
            map(audit.plain, reaudit.calibrated(reaudit.cohort(1), lambda r: not audit.dark(r)))
        )
        uncal_rep = change_gates.score_change_gates(uncal)
        self.assertFalse(uncal_rep["arms"]["arm@60s"]["passed"])
        self.assertIn("V-VI", uncal_rep["arms"]["arm@60s"]["G4"]["subgroup"]["groups"])

        # Control: calibrated clean arm passes when all groups are calibrated
        full_cal = schema.validate_records(
            map(audit.plain, reaudit.calibrated(reaudit.cohort(1), arm="clean_change_tracker"))
        )
        full_rep = change_gates.score_change_gates(full_cal)
        self.assertTrue(full_rep["arms"]["arm@60s"]["passed"])

        # R4a: V-VI seated only -> fails G4 closed
        seated = schema.validate_records(
            map(audit.plain, [r for r in reaudit.cohort(1) if not (audit.dark(r) and reaudit.moving(r))])
        )
        self.assertFalse(change_gates.score_change_gates(seated)["arms"]["weak_dark_skin_tracker"]["passed"])

        # R4b: V-VI fitted on test day -> excluded in-sample, group stays in G4 and fails closed
        fitted = schema.validate_records(map(audit.plain, reaudit.history(reaudit.cohort(1), audit.dark, "fit")))
        self.assertFalse(change_gates.score_change_gates(fitted)["arms"]["weak_dark_skin_tracker"]["passed"])

    def test_r3_fairness_gates_reports_people_without_calibration_json_and_markdown(self):
        with _jsonl_file(reaudit.partly_calibrated(True)) as path:
            code_j, out_j, err_j = _run_cli("fairness-gates", path)
            code_m, out_m, err_m = _run_cli("fairness-gates", path, "--format", "markdown")
            self.assertEqual(code_j, 0, err_j)
            self.assertEqual(code_m, 0, err_m)
            rep = json.loads(out_j)
            self.assertEqual(rep["arms"]["arm@60s"]["people_without_calibration"], 10)
            self.assertEqual(rep["arms"]["pos"]["people_without_calibration"], 0)
            self.assertIn("People without calibration", out_m)
            self.assertIn("| 10 |", out_m)
            json.dumps(rep, allow_nan=False)

        # Control: when all participants are calibrated, count is 0 and unfair arm fails
        with _jsonl_file(reaudit.partly_calibrated(False)) as path:
            code_j, out_j, err_j = _run_cli("fairness-gates", path)
            self.assertEqual(code_j, 0, err_j)
            rep = json.loads(out_j)
            self.assertEqual(rep["arms"]["arm@60s"]["people_without_calibration"], 0)
            self.assertFalse(rep["arms"]["arm@60s"]["release_pass"])

    def test_r6_almost_equal_calibration_seconds_order_invariant(self):
        rows = reaudit.calibrated(reaudit.cohort(1), seconds=lambda r: 60 if audit.dark(r) else 60.00001)
        orders = (
            rows,
            sorted(rows, key=audit.dark),
            sorted(rows, key=audit.dark, reverse=True),
        )
        outputs = []
        for order in orders:
            with _jsonl_file(order) as path:
                code, out, err = _run_cli("change-gates", path)
                self.assertEqual(code, 0, err)
                outputs.append(out)
        self.assertEqual(len(set(outputs)), 1)
        rep = json.loads(outputs[0])
        self.assertEqual(rep["arms"]["arm@60s"]["evaluable"]["people"], 60)
        self.assertFalse(rep["arms"]["arm@60s"]["passed"])

    def test_l3_trailing_newline_token_legacy_parity_and_other_40_digest(self):
        l3_results = {name: result for name, result in reaudit.older_outputs(0) if name.startswith("L3")}
        self.assertEqual(len(l3_results), 14)
        self.assertEqual({r[0] for r in l3_results.values()}, {0})
        # Signed-number subgroup values with trailing newline remain rejected (R9 schema agreement)
        bad_signed = audit.window("P1", "w1", 80.0, 81.0, labels=dict(ita_deg="-30.0\n"))
        with self.assertRaises(schema.ValidationError):
            schema.validate_record(bad_signed)
        # Full L2 digest matches 19f8449
        self.assertEqual(reaudit.older_digest(40), reaudit.OTHER_40)

    def test_r3_change_gates_reports_people_not_scored_partial_uncalibrated_dark_skin(self):
        base = reaudit.cohort(1)
        dark_people = sorted({r["person_id"] for r in base if audit.dark(r)})
        dropped_dark = set(dark_people[:10])
        rows = reaudit.calibrated(
            base,
            usable=lambda r: r["person_id"] not in dropped_dark,
            arm="clean_change_tracker",
        )
        with _jsonl_file(rows) as path:
            code_j, out_j, err_j = _run_cli("change-gates", path)
            code_m, out_m, err_m = _run_cli("change-gates", path, "--format", "markdown")
            self.assertEqual(code_j, 0, err_j)
            self.assertEqual(code_m, 0, err_m)
            rep = json.loads(out_j)
            self.assertEqual(rep["arms"]["arm@60s"]["evaluable"]["people_not_scored"], 10)
            self.assertEqual(rep["arms"]["pos"]["evaluable"]["people_not_scored"], 0)
            self.assertEqual(rep["test_windows_without_reference"], 0)
            self.assertIn("People not scored", out_m)
            self.assertIn("| 10 |", out_m)
            self.assertNotIn(dark_people[0], out_j + out_m)
            json.dumps(rep, allow_nan=False)

    def test_r3_change_gates_reports_test_windows_without_reference_and_people_not_scored(self):
        base = reaudit.cohort(1)
        dark_people = sorted({r["person_id"] for r in base if audit.dark(r)})
        dropped_dark = set(dark_people[:10])
        partial = reaudit.without_reference(
            base,
            lambda r: r["person_id"] in dropped_dark and reaudit.moving(r),
        )
        expected_missing_windows = len({
            r["window_id"] for r in partial if r["role"] == "test" and r["reference_bpm"] is None
        })
        self.assertGreater(expected_missing_windows, 0)
        with _jsonl_file(partial) as path:
            code_j, out_j, err_j = _run_cli("change-gates", path)
            code_m, out_m, err_m = _run_cli("change-gates", path, "--format", "markdown")
            self.assertEqual(code_j, 0, err_j)
            self.assertEqual(code_m, 0, err_m)
            rep = json.loads(out_j)
            self.assertEqual(rep["test_windows_without_reference"], expected_missing_windows)
            self.assertEqual(rep["arms"]["clean_change_tracker"]["evaluable"]["people_not_scored"], 10)
            self.assertIn("Test windows without reference: %d." % expected_missing_windows, out_m)
            self.assertIn("People not scored", out_m)
            self.assertIn("| 10 |", out_m)
            json.dumps(rep, allow_nan=False)

        # Control: complete cohort reports 0 missing-reference test windows and 0 people not scored
        with _jsonl_file(base) as path:
            code_j, out_j, err_j = _run_cli("change-gates", path)
            self.assertEqual(code_j, 0, err_j)
            rep = json.loads(out_j)
            self.assertEqual(rep["test_windows_without_reference"], 0)
            self.assertEqual(rep["arms"]["clean_change_tracker"]["evaluable"]["people_not_scored"], 0)

    def test_r3_fairness_gates_counts_people_with_neither_calibration_nor_reference(self):
        rows = reaudit.partly_calibrated(True)
        calibrated_people = {r["person_id"] for r in rows if r["role"] == "calibration"}
        # Remove references too for the 10 uncalibrated dark-skinned people
        no_cal_no_ref = [
            dict(r, reference_bpm=None)
            if r["role"] == "test" and r["person_id"] not in calibrated_people
            else r
            for r in rows
        ]
        with _jsonl_file(no_cal_no_ref) as path:
            code_j, out_j, err_j = _run_cli("fairness-gates", path)
            code_m, out_m, err_m = _run_cli("fairness-gates", path, "--format", "markdown")
            self.assertEqual(code_j, 0, err_j)
            self.assertEqual(code_m, 0, err_m)
            rep = json.loads(out_j)
            self.assertEqual(rep["arms"]["arm@60s"]["people_without_calibration"], 10)
            self.assertEqual(rep["arms"]["pos"]["people_without_calibration"], 0)
            self.assertIn("People without calibration", out_m)
            self.assertIn("| 10 |", out_m)
            json.dumps(rep, allow_nan=False)

        # Multi-tier check: both tiers count people lacking calibration even when reference is null
        tier2_rows = list(no_cal_no_ref) + [
            dict(r, condition="crf28") for r in no_cal_no_ref if r["role"] == "test"
        ]
        with _jsonl_file(tier2_rows) as path:
            code_mt, out_mt, err_mt = _run_cli(
                "fairness-gates", path, "--condition", "original", "--tier2-condition", "crf28"
            )
            self.assertEqual(code_mt, 0, err_mt)
            rep_mt = json.loads(out_mt)
            self.assertEqual(rep_mt["arms"]["arm@60s"]["tier1"]["people_without_calibration"], 10)
            self.assertEqual(rep_mt["arms"]["arm@60s"]["tier2"]["people_without_calibration"], 10)
            self.assertEqual(rep_mt["arms"]["pos"]["tier1"]["people_without_calibration"], 0)
            self.assertEqual(rep_mt["arms"]["pos"]["tier2"]["people_without_calibration"], 0)


if __name__ == "__main__":
    unittest.main()
