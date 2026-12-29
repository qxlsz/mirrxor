"""Run from the project root with python3 -m unittest experiments.spo2_bp_audit.test_audit.

Small cases are worked by hand. Everything here is invented. No recording is read.
"""
import ast
import json
import math
from pathlib import Path
import random
import statistics
import subprocess
import sys
import unittest

from experiments.spo2_bp_audit import cohort, gates, metrics, models, optics, study

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
MEMORIZERS = ("resting_mean", "demographics", "face_lookup_shared_people", "face_lookup_new_people")


def hand(moves, groups=cohort.TONES, each=10):
    """A noiseless cohort. `moves` maps (person, maneuver, true change) to the predicted change."""
    people = [dict(tone=tone) for tone in groups for _ in range(each)]
    windows, predictions = [], []
    for index in range(len(people)):
        rest = 110 + index
        for state, visit in [("rest", 0)] + [("follow_up", v) for v in cohort.VISITS[1:] for _ in range(2)]:
            windows.append(dict(person=index, state=state, visit=visit, reference=rest))
            predictions.append(rest)
        for name, (mean, _, _) in cohort.MANEUVERS.items():
            change = mean + (index % 10) - 4.5
            windows.append(dict(person=index, state=name, visit=0, reference=rest + change))
            predictions.append(rest + moves(index, name, change))
    return people, windows, predictions


class MetricChecks(unittest.TestCase):
    def test_summary_by_hand(self):
        s = metrics.summary([3, -1, 4])              # bias 2, deviations 1, -3, 2
        self.assertEqual((s["n"], s["bias"]), (3, 2))
        self.assertAlmostEqual(s["mae"], 8 / 3)
        self.assertAlmostEqual(s["sd"], math.sqrt(14 / 2))
        self.assertAlmostEqual(s["rms"], math.sqrt(26 / 3))
        self.assertIsNone(metrics.summary([])["mae"])

    def test_bhs_letters_sit_on_their_edges(self):
        def errors(five, ten, fifteen):
            return [5] * five + [10] * (ten - five) + [15] * (fifteen - ten) + [16] * (100 - fifteen)
        self.assertEqual(metrics.bhs(errors(60, 85, 95)), "A")
        self.assertEqual(metrics.bhs(errors(59, 85, 95)), "B")
        self.assertEqual(metrics.bhs(errors(50, 74, 90)), "C")
        self.assertEqual(metrics.bhs(errors(39, 90, 99)), "D")
        self.assertIsNone(metrics.bhs([]))

    def test_five_eight_needs_both_parts(self):
        self.assertTrue(metrics.within_5_8([5, 5, 5]))
        self.assertFalse(metrics.within_5_8([5.1, 5.1, 5.1]))
        self.assertFalse(metrics.within_5_8([-12, 12]))
        self.assertFalse(metrics.within_5_8([0]))

    def test_slope(self):
        self.assertAlmostEqual(metrics.slope([0, 1, 2], [5, 4.5, 4]), -.5)
        self.assertIsNone(metrics.slope([2, 2], [1, 3]))

    def test_closed_form_matches_draws_and_known_thresholds(self):
        rng = random.Random(3)
        errors = [rng.gauss(0, 6) for _ in range(40000)]
        exact = metrics.normal_scores(6)
        self.assertAlmostEqual(metrics.summary(errors)["mae"], exact["mae"], delta=.06)
        for limit, share in zip(metrics.LIMITS, exact["shares"]):
            self.assertAlmostEqual(sum(abs(e) <= limit for e in errors) / 40000, share, delta=.01)
        z = statistics.NormalDist().inv_cdf          # the 5 mmHg share is the binding one
        self.assertAlmostEqual(metrics.widest_sd("A"), 5 / z(.8), places=6)
        self.assertAlmostEqual(metrics.widest_sd("B"), 5 / z(.75), places=6)
        self.assertAlmostEqual(metrics.widest_sd("C"), 5 / z(.7), places=6)

    def test_simulated_resting_mean_matches_its_closed_form(self):
        who, windows = cohort.bp_cohort(1500, random.Random(5))
        training = cohort.bp_cohort(30, random.Random(6))
        p = models.bp_models(who, windows, training, ["resting_mean"])["resting_mean"]
        errors = study.resting(windows, p)
        one = cohort.WINDOW_SD ** 2 + cohort.REFERENCE_SD ** 2
        exact = metrics.normal_scores(math.sqrt(one + one / cohort.CALIBRATION))
        self.assertAlmostEqual(metrics.summary(errors)["mae"], exact["mae"], delta=.08)
        self.assertEqual(metrics.bhs(errors), exact["grade"])


class HandWorkedGates(unittest.TestCase):
    def failed(self, moves, **options):
        return gates.bp_gates(*hand(moves, **options))["failed"]

    def test_perfect_tracking_passes(self):
        self.assertEqual(self.failed(lambda i, name, change: change), [])

    def test_no_change_fails_slope_skill_and_missed(self):
        result = gates.bp_gates(*hand(lambda i, name, change: 0))
        self.assertEqual(result["failed"], ["G2", "G3", "G4", "G6"])
        self.assertEqual((result["G2"]["overall"], result["G3"]["skill"], result["G4"]["missed"]), (0, 0, 1))

    def test_usual_response_fails_only_inside_the_maneuver(self):
        usual = {name: values[0] for name, values in cohort.MANEUVERS.items()}
        result = gates.bp_gates(*hand(lambda i, name, change: usual[name]))
        self.assertEqual(result["failed"], ["G2", "G6"])
        self.assertTrue(result["G2"]["overall_passed"])
        self.assertFalse(result["G2"]["within_passed"])
        self.assertTrue(result["G3"]["passed"] and result["G4"]["passed"])

    def test_slope_limits_hold_on_both_sides(self):
        for factor, passed in ((.69, False), (.71, True), (1.29, True), (1.31, False)):
            result = gates.bp_gates(*hand(lambda i, name, change: factor * change))
            self.assertEqual(result["G2"]["overall_passed"], passed, factor)

    def test_within_maneuver_limit(self):
        means = {name: values[0] for name, values in cohort.MANEUVERS.items()}
        for factor, passed in ((.49, False), (.51, True)):
            result = gates.bp_gates(*hand(
                lambda i, name, change: means[name] + factor * (change - means[name])))
            self.assertEqual(result["G2"]["within_passed"], passed, factor)

    def test_skill_limit_and_its_lower_bound(self):
        def third_gate(rows):
            return gates.tracking(rows, [False], gates.BP_MISSED, False)["G3"]
        for factor, passed in ((.29, False), (.31, True)):      # error is 1 - factor of the change
            result = third_gate([dict(person=i, reference=20, predicted=20 * factor) for i in range(12)])
            self.assertAlmostEqual(result["skill"], factor)
            self.assertEqual(result["passed"], passed)
        # One person carries the average. Resampling people without that person exposes it.
        rows = [dict(person=0, reference=1000, predicted=1000)]
        result = third_gate(rows + [dict(person=i, reference=20, predicted=-2) for i in range(1, 10)])
        self.assertGreater(result["skill"], .8)
        self.assertLess(result["low"], 0)
        self.assertFalse(result["passed"])

    def test_missed_share_limit(self):
        for flat, passed in ((9, True), (10, False)):           # of 90 large changes, limit 10%
            seen = iter(range(90))
            people, windows, predictions = hand(lambda i, name, change: change)
            windows = [dict(w, reference=110 + w["person"] + (20 if w["state"] in cohort.MANEUVERS else 0))
                       for w in windows]
            predictions = [w["reference"] - (16 if w["state"] in cohort.MANEUVERS and next(seen) < flat else 0)
                           for w in windows]
            result = gates.bp_gates(people, windows, predictions)
            self.assertAlmostEqual(result["G4"]["missed"], flat / 90)
            self.assertEqual(result["G4"]["passed"], passed)

    def test_wrong_direction_counts_as_missed(self):
        rows = [dict(reference=20, predicted=-20), dict(reference=20, predicted=4),
                dict(reference=-20, predicted=-9), dict(reference=14, predicted=0)]
        self.assertEqual(gates.bp_missed(rows), [True, True, False])

    def test_one_weak_group_fails_only_the_group_gate(self):
        dark = range(20, 30)
        result = gates.bp_gates(*hand(lambda i, name, change: change * (.6 if i in dark else 1)))
        self.assertEqual(result["failed"], ["G6"])
        self.assertGreater(result["G6"]["gap"], gates.BP_GAP)

    def test_too_few_people_is_a_failure_and_not_a_pass(self):
        result = gates.bp_gates(*hand(lambda i, name, change: change, each=9))
        self.assertEqual(result["failed"], ["G6"])
        self.assertEqual(len(result["G6"]["reasons"]), 3)
        self.assertIn("G1", self.failed(lambda i, name, change: change, groups=("V-VI",), each=9))

    def test_resting_set_cannot_be_evaluated(self):
        people, windows, predictions = hand(lambda i, name, change: change)
        still = [k for k, w in enumerate(windows) if w["state"] not in cohort.MANEUVERS]
        result = gates.bp_gates(people, [windows[k] for k in still], [predictions[k] for k in still])
        self.assertEqual(result["failed"], ["G1", "G2", "G3", "G4", "G5", "G6"])

    def test_calibration_expires_at_first_bad_visit(self):
        people, windows, predictions = hand(lambda i, name, change: change)
        late = [p + (6 if w["visit"] >= 14 else 0) for w, p in zip(windows, predictions)]
        result = gates.bp_gates(people, windows, late)
        self.assertEqual((result["failed"], result["G5"]["expires"]), (["G5"], 14))

    def test_oxygen_set_padded_with_rest_is_blocked(self):
        people = [dict(tone=tone) for tone in cohort.TONES for _ in range(10)]
        levels = [98, 95, 88, 84, 79, 72]
        def build(rest):
            windows = [dict(person=i, state=s, reference=v) for i in range(30)
                       for s, v in [("rest", 98)] * rest + [("plateau", v) for v in levels]]
            return gates.spo2_gates(people, windows, [w["reference"] for w in windows])["failed"]
        self.assertEqual(build(1), [])
        self.assertEqual(build(8), ["G1"])

    def test_oxygen_error_and_skin_gap_limits(self):
        def result(shift):
            people = [dict(tone=tone) for tone in cohort.TONES for _ in range(10)]
            windows = [dict(person=i, state=s, reference=v) for i in range(30)
                       for s, v in [("rest", 97)] + [("plateau", v) for v in (96, 95, 88, 84, 79, 72)]]
            return gates.spo2_gates(people, windows, [
                w["reference"] + shift(people[w["person"]]["tone"] == "V-VI", w["reference"], k)
                for k, w in enumerate(windows)])
        for size, passed in ((3.4, True), (3.6, False)):
            self.assertEqual(result(lambda dark, v, k: size if k % 2 else -size)["G7"]["passed"], passed)
        for high, low, passed in ((1.4, 3.4, True), (1.6, 3.4, False), (1.4, 3.6, False)):
            got = result(lambda dark, v, k: (high if v > 85 else low) if dark else 0)
            self.assertEqual(got["G6"]["passed"], passed, (high, low))

    def test_occult_low_oxygen_is_counted(self):
        people = [dict(tone=tone) for tone in cohort.TONES for _ in range(10)]
        windows = [dict(person=i, state=s, reference=v) for i in range(30)
                   for s, v in [("rest", 98)] + [("plateau", v) for v in (98, 95, 88, 84, 79, 72)]]
        shown = [92 if w["reference"] == 88 and w["person"] < 8 else w["reference"] for w in windows]
        result = gates.spo2_gates(people, windows, shown)
        self.assertAlmostEqual(result["G4"]["missed"], 8 / 120)     # 8 of 120 windows at 88 or lower
        self.assertIn("G4", result["failed"])


class SimulatedModels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = [study.audit(seed, 60) for seed in range(6)]

    def test_memorizers_look_accurate_at_rest_and_fail_on_change(self):
        for row in self.rows:
            self.assertEqual(row["resting_mean"]["grade"], "A")
            self.assertTrue(row["resting_mean"]["static"])
            for name in MEMORIZERS:
                self.assertLessEqual({"G2", "G3", "G4"}, set(row[name]["failed"]), name)
                self.assertNotIn("G1", row[name]["failed"])

    def test_heart_rate_is_not_blood_pressure(self):
        for row in self.rows:
            self.assertIn(row["heart_rate"]["grade"], "AB")
            self.assertLessEqual({"G2", "G3", "G4"}, set(row["heart_rate"]["failed"]))

    def test_recognised_maneuver_needs_the_within_maneuver_check(self):
        for row in self.rows:
            self.assertIn("G2", row["maneuver_average"]["failed"])
            self.assertTrue(row["maneuver_average"]["only_within"])

    def test_ageing_and_skin_tone_are_each_caught_by_their_own_gate(self):
        for row in self.rows:
            self.assertEqual(row["tracker_aging"]["failed"], ["G5"])
            self.assertEqual(row["tracker_weak_on_dark_skin"]["failed"], ["G6"])
            self.assertEqual(row["tracker_working"]["failed"], [])

    def test_faster_drift_never_expires_later(self):
        for seed in range(4):
            days = [study.expiry(rate, seed) or 99 for rate in (.1, .6, 2)]
            self.assertEqual(days, sorted(days, reverse=True))
            self.assertEqual(days[-1], 7)

    def test_shared_people_are_what_makes_the_lookup_look_good(self):
        shared = statistics.median(r["face_lookup_shared_people"]["mae"] for r in self.rows)
        new = statistics.median(r["face_lookup_new_people"]["mae"] for r in self.rows)
        self.assertGreater(new, 1.8 * shared)

    def test_scored_windows_never_sit_in_the_lookup_library(self):
        _, windows = cohort.bp_cohort(12, random.Random(1))
        library = [id(w) for w in windows if w["state"] == "library"]
        self.assertEqual(len(library), 12 * cohort.LIBRARY)
        self.assertFalse(set(library) & {id(w) for w in windows if w["state"] in ("rest", *cohort.MANEUVERS)})

    def test_oxygen_models(self):
        for seed in range(4):
            row = study.audit_spo2(seed, 60)
            for name in ("constant_97", "resting_value"):
                self.assertLess(row[name]["rest_a_rms"], 2)
                self.assertEqual(row[name]["rest_failed"][0], "G1")
                self.assertEqual(row[name]["failed"], ["G2", "G3", "G4", "G6", "G7"])
            self.assertLessEqual(row["ratio_skin_offset"]["a_rms"], gates.A_RMS)
            self.assertEqual(row["ratio_skin_offset"]["failed"], ["G6"])
            self.assertEqual(row["ratio_working"]["failed"], [])

    def test_demographic_fit_recovers_known_weights(self):
        people = [dict(age=20 + i, male=float(i % 2), bmi=20 + (i * 7) % 11) for i in range(30)]
        windows = [dict(person=i, state="rest", reference=80 + .5 * p["age"] + 4 * p["male"] + p["bmi"])
                   for i, p in enumerate(people)]
        for got, want in zip(models.fit_demographics(people, windows), (80, .5, 4, 1)):
            self.assertAlmostEqual(got, want, places=6)


class OpticsChecks(unittest.TestCase):
    def test_contrast_shrinks_with_visible_light_and_with_leaks(self):
        s = optics.summary()
        leaks = list(s["response_with_green_leak"].values())
        self.assertGreater(s["response_660_940"], s["response_660_530"])
        self.assertEqual([s["response_660_530"]] + leaks, sorted([s["response_660_530"]] + leaks, reverse=True))
        self.assertLess(s["response_broad_red_green"], .25 * s["response_660_940"])

    def test_ratio_by_hand(self):
        # 660 nm at 80%: .8 * 319.6 + .2 * 3226.56 = 900.992. At 98%: 377.7392.
        # 940 nm at 80%: 1109.888. At 98%: 1203.5888. Fixed paths cancel.
        self.assertAlmostEqual(optics.response({660: 1}, {940: 1}),
                               (900.992 / 377.7392) / (1109.888 / 1203.5888) - 1, places=9)

    def test_model_agrees_with_a_published_measurement(self):
        # Seated adults, red over green 0.100 +/- 0.025, doi 10.1088/1361-6579/ab051a.
        self.assertAlmostEqual(optics.summary()["red_over_green_at_98"], .100, delta=.025)

    def test_white_balance_cancels_until_colours_are_mixed(self):
        s = optics.summary()
        self.assertAlmostEqual(s["white_balance_gain_only"], 0, places=12)
        self.assertGreater(abs(s["white_balance_with_mixing"]), .1)


class Reproducibility(unittest.TestCase):
    def test_pinned_sample(self):
        pinned = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
        fresh = study.summarize([study.both(60, seed) for seed in range(study.SAMPLE)])
        self.assertEqual(json.loads(json.dumps(fresh)), pinned["sample"])

    def test_locked_success_rule_in_the_pinned_run(self):
        pinned = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
        def holds(rows):
            return all(r["passed"] >= .9 * r["cohorts"] if name in study.WORKING else
                       r["passed"] <= .05 * r["cohorts"] for name, r in rows.items())
        self.assertEqual([size for size, rows in pinned["sizes"].items() if holds(rows)], ["45", "60", "90"])

    def test_same_answer_under_another_hash_seed(self):
        code = ("import json;from experiments.spo2_bp_audit import study;"
                "print(json.dumps(study.summarize([study.both(30, s) for s in range(2)]), sort_keys=True))")
        runs = {subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True, capture_output=True, text=True,
                               env={"PYTHONHASHSEED": h, "PATH": ""}).stdout for h in ("1", "2")}
        self.assertEqual(len(runs), 1)

    def test_standard_library_only_and_no_data_access(self):
        allowed = {"argparse", "collections", "concurrent", "functools", "json", "math", "pathlib", "random"}
        for path in HERE.glob("*.py"):
            if path.name.startswith("test_"):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    self.assertLessEqual({a.name.split(".")[0] for a in node.names}, allowed, path.name)
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    self.assertIn(node.module.split(".")[0], allowed, path.name)
                elif isinstance(node, ast.Call):
                    name = getattr(node.func, "id", getattr(node.func, "attr", ""))
                    self.assertNotIn(name, {"open", "read_text", "read_bytes", "urlopen"}, path.name)


if __name__ == "__main__":
    unittest.main()
