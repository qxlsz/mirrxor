"""Run from the repository root with python3 -m unittest discover -s experiments/drift.

Every input is synthetic. Expected values are worked by hand or follow from
the generator's own settings.
"""
from itertools import product
import json
from math import erf, exp, pi, sqrt
from pathlib import Path
import re
from statistics import mean, median
import subprocess
import sys
import tempfile
import unittest

import arms
import drift
import pilot
import tables
from worlds import CALIBRATION_DAYS, CHANGE_DAY, LAST_DAY, WORLDS, Settings, Window, person, simulate

HERE = Path(__file__).resolve().parent
SAME_FIRST_DAY = ("persistent", "fades", "daily", "setup_change")
CLEAN = Settings(outliers=0.0, abstain=0.0, reject=0.0)


def label(pos, reference, day=1, slot=0, state="rest", role="history"):
    return Window(day, slot, state, role, pos, reference)


def later(*days):
    """One scored window and then one audit window (POS 80) per day from day 4."""
    out = []
    for day, reference in enumerate(days, 4):
        out += [label(80, None, day, 0, role="score"), label(80, reference, day, 4, role="audit")]
    return out


class Worlds(unittest.TestCase):
    def test_day_one_is_identical_where_the_bias_starts_the_same(self):
        for index in range(50):
            draws = person(7, index)
            days = [[w for w in simulate(draws, world)[0] if w.day == 1] for world in SAME_FIRST_DAY]
            self.assertTrue(all(day == days[0] for day in days))
            fits = [[arms.ridge(arms.first(day))(x) for x in (50, 75, 120)] for day in days]
            self.assertTrue(all(fit == fits[0] for fit in fits))

    def test_repeatable_and_separate_people(self):
        self.assertEqual(simulate(person(7, 3), "fades"), simulate(person(7, 3), "fades"))
        self.assertNotEqual(person(7, 3), person(7, 4))
        self.assertNotEqual(person(7, 3), person(8, 3))
        with self.assertRaises(ValueError):
            simulate(person(7, 3), "other")

    def test_schedule_matches_the_pilot(self):
        history, rest = simulate(person(7, 0), "persistent", CLEAN)
        self.assertEqual({w.day for w in history}, set(range(1, CALIBRATION_DAYS + 1)))
        self.assertEqual({w.day for w in rest}, set(range(CALIBRATION_DAYS + 1, LAST_DAY + 1)))
        for day in range(1, LAST_DAY + 1):
            for state in ("rest", "active"):
                roles = [w.role for w in history + rest if (w.day, w.state) == (day, state)]
                self.assertEqual(roles, ["history"] * 10 if day <= 3 else ["score", "score", "audit"])

    def test_errors_match_the_folded_normal(self):
        """Later error of raw POS and of a fit, from the known bias of each day."""
        def expected(bias, sd=1.5):
            return sd * sqrt(2 / pi) * exp(-bias ** 2 / 2 / sd ** 2) + bias * erf(bias / sd / sqrt(2))
        for world in ("persistent", "fades", "daily", "setup_change", "no_bias"):
            raw, fitted, raw_want, fitted_want = [], [], [], []
            for index in range(100):
                draws = person(11, index)
                history, rest = simulate(draws, world, CLEAN)
                offset = mean(arms.residuals(arms.first(history)))
                bias, biases = 4 * draws[0][0], []
                for day in range(1, LAST_DAY + 1):
                    fresh = 4 * draws[2][day - 1][2]
                    if day > 1 and world == "daily":
                        bias = fresh
                    if day > 1 and world == "fades":
                        bias = 0.9 * bias + sqrt(0.19) * fresh
                    if day == CHANGE_DAY and world == "setup_change":
                        bias = 4 * draws[0][2]
                    biases.append(0 if world == "no_bias" else bias)
                errors = drift.scorer(rest)
                raw.append(errors([w.pos for w in rest])[0])
                fitted.append(errors(arms.lookup("naive first")(history, drift.mask(rest, "none")))[0])
                raw_want.append(mean(expected(b) for b in biases[3:]))
                fitted_want.append(mean(expected(b - offset) for b in biases[3:]))
            self.assertAlmostEqual(mean(raw), mean(raw_want), delta=0.04, msg=world)
            self.assertAlmostEqual(mean(fitted), mean(fitted_want), delta=0.04, msg=world)

    def test_worlds_differ_only_as_described(self):
        for index in range(20):
            draws = person(7, index)
            kept, state, squeezed, noisy = (sum(simulate(draws, world, settings), []) for world, settings in (
                ("persistent", CLEAN), ("state_bias", CLEAN), ("compressed", CLEAN),
                ("persistent", CLEAN._replace(audit_sd=3.0))))
            gap = 4 * (draws[0][0] - draws[0][1])
            for a, b, c, d in zip(kept, state, squeezed, noisy):
                self.assertAlmostEqual(b.pos - a.pos, gap if a.state == "active" else 0)
                self.assertAlmostEqual(c.pos - a.pos, -0.3 * (a.reference - draws[1]))
                self.assertEqual(d.pos, a.pos)
                self.assertEqual(d.reference != a.reference, a.role == "audit")

    def test_pulse_rises_after_activity_and_decays(self):
        rises = {0: [], 1: [], 2: []}
        for index in range(100):
            rows = simulate(person(7, index), "persistent", CLEAN)[1]
            for day in range(4, LAST_DAY + 1):
                rest, active = ([w.reference for w in rows if (w.day, w.state) == (day, s)] for s in ("rest", "active"))
                for k in rises:
                    rises[k].append(active[k] - rest[k])
        for k, values in rises.items():
            self.assertAlmostEqual(mean(values), 14 * exp(-k / 4), delta=0.3)

    def test_outliers_are_as_common_as_configured(self):
        for share in (0.0, 0.08):
            settings = CLEAN._replace(outliers=share)
            wild = [abs(w.pos - w.reference) > 6 for i in range(100)
                    for w in simulate(person(7, i), "no_bias", settings)[1]]
            self.assertAlmostEqual(mean(wild), 0.81 * share, delta=0.01)     # 81% of N(0, 25) falls beyond 6

    def test_no_pulse_hides_the_pulse(self):
        a, b = zip(*[(w.pos, w.reference) for i in range(40)
                     for w in simulate(person(7, i), "no_pulse", CLEAN)[1]])
        x, y = mean(a), mean(b)
        cross = sum((p - x) * (q - y) for p, q in zip(a, b))
        size = sqrt(sum((p - x) ** 2 for p in a) * sum((q - y) ** 2 for q in b))
        self.assertLess(abs(cross / size), 0.05)


class Labels(unittest.TestCase):
    def test_first_ten_windows_are_one_day_of_rest(self):
        history, _ = simulate(person(7, 0), "persistent", CLEAN)
        self.assertEqual({(w.day, w.state) for w in arms.first(history)}, {(1, "rest")})

    def test_spread_balances_days_and_states(self):
        history, _ = simulate(person(7, 0), "persistent", CLEAN)
        labels = arms.spread(history)
        self.assertEqual([sum(w.day == d for w in labels) for d in (1, 2, 3)], [4, 3, 3])
        self.assertEqual(sum(w.state == "rest" for w in labels), 5)
        self.assertEqual(len(set(labels)), 10)

    def test_missing_windows_are_skipped(self):
        rows = [label(70, None, slot=0), label(None, 70, slot=1)] + [label(70, 72, slot=s) for s in range(2, 12)]
        self.assertEqual([w.slot for w in arms.first(rows)], list(range(2, 12)))
        self.assertIsNone(arms.first(rows, 11))
        self.assertIsNone(arms.spread(rows, 11))

    def test_too_few_labels_leave_raw_pos(self):
        stream = later(90, 90, 90)
        for name in ("naive first", "ridge first", "shrunk spread", "shrunk spread + rollback"):
            self.assertEqual(arms.lookup(name)([label(70, 75)] * 3, drift.mask(stream, "none")), [80] * 6)


class Fits(unittest.TestCase):
    def test_offsets_by_hand(self):
        # Residuals 2, 2, 2 on day 1 and 8 on day 2.
        rows = [label(70, 72, slot=s) for s in range(3)] + [label(70, 78, day=2)]
        self.assertEqual(arms.naive(rows)(100), 103.5)
        self.assertEqual(arms.robust(rows)(100), 102)
        self.assertEqual(arms.shrunk(rows)(100), 100 + (2 + 8) / 2 * 2 / 3)
        self.assertEqual(arms.shrunk(rows[:3])(100), 101)
        self.assertEqual(arms.scaled(0.4)(rows)(100), 102)
        # Mean 3.5, squared standard error 9 / 4, so 1 - 2.25 / 12.25 is kept.
        self.assertAlmostEqual(arms.by_windows(rows)(100), 100 + 3.5 * (1 - 2.25 / 12.25))

    def test_names_build_the_arms_they_describe(self):
        history, rest = simulate(person(7, 5), "fades")
        seen = drift.mask(rest, "daily")
        for a, b in (("shrunk first", "x0.5 first"), ("shrunk spread + rollback", "x0.75 spread + rollback"),
                     ("naive first", "naive first 10")):
            self.assertEqual(arms.lookup(a)(history, seen), arms.lookup(b)(history, seen))
        self.assertNotEqual(arms.lookup("naive first")(history, seen), arms.lookup("naive first 2")(history, seen))
        self.assertNotEqual(arms.lookup("naive first")(history, seen), arms.lookup("naive spread")(history, seen))
        for bad in ("other first", "naive first + other", "naive last"):
            with self.assertRaises((KeyError, ValueError)):
                arms.lookup(bad)

    def test_ridge_is_the_pilot_baseline(self):
        history, _ = simulate(person(7, 1), "persistent")
        rows = arms.first(history)
        fitted = arms.baseline.fit([arms.baseline.Window("p", w.day, w.slot, w.pos, w.reference) for w in history],
                                   participant="p", first_test_day=4, minutes=5)
        self.assertEqual(arms.ridge(rows)(83.0), fitted.predict("p", 9, 83.0))
        self.assertEqual(arms.constant(rows)(83.0), fitted.constant)

    def test_one_bad_window_makes_the_baseline_shrink_later_changes(self):
        # Nine exact windows at 70 and one POS error of +30. Then dx is -3 nine
        # times and 27 once, so the slope is -810 / (400 + 810).
        rows = [label(70, 70, slot=s) for s in range(9)] + [label(100, 70, slot=9)]
        model = arms.pilot_model(rows)
        self.assertAlmostEqual(model.slope_adjustment, -810 / 1210)
        correct = arms.ridge(rows)
        self.assertAlmostEqual(correct(90) - correct(70), 20 * (1 - 810 / 1210))
        for fit in (arms.robust, arms.shrunk):
            self.assertEqual((fit(rows)(70), fit(rows)(90)), (70, 90))


class Rollback(unittest.TestCase):
    def test_votes_by_hand(self):
        self.assertEqual(arms.vote(84, 80, 84), -1)     # the correction was right
        self.assertEqual(arms.vote(84, 80, 76), 1)      # it moved away
        self.assertEqual(arms.vote(84, 80, 82), 0)      # equally far
        self.assertEqual(arms.vote(84, 80, 200), -1)    # bounded for wild labels
        self.assertEqual(arms.vote(80, 80, 90), 0)

    def scored(self, *references):
        return arms.follow(arms.add(4), later(*references), True)[::2]

    def test_first_bad_label_brings_raw_back_the_next_day(self):
        self.assertEqual(self.scored(76, 84, 84, 84), [84, 80, 80, 80])

    def test_partial_votes_add_up_to_two_strikes(self):
        # A label of 81 votes (3 - 1) / 4, so probation ends after two of them.
        self.assertEqual(self.scored(81, 81, 81), [84, 84, 80])

    def test_one_good_label_buys_one_bad_label(self):
        self.assertEqual(self.scored(84, 76, 76, 84, 84), [84, 84, 84, 80, 80])
        self.assertEqual(self.scored(84, 84, 84, 76, 76, 76), [84] * 5 + [80])

    def test_missing_labels_never_trigger(self):
        self.assertEqual(self.scored(None, None, None), [84] * 3)
        stream = [w._replace(pos=None) if w.role == "audit" else w for w in later(76, 76, 76)]
        self.assertEqual(arms.follow(arms.add(4), stream, True), [84, None] * 3)

    def test_unwatched_arm_ignores_labels(self):
        self.assertEqual(arms.follow(arms.add(4), later(76, 76, 76), False), [84] * 6)

    def test_restored_predictions_equal_raw_exactly(self):
        restored = 0
        for index in range(30):
            history, rest = simulate(person(7, index), "daily")
            seen = drift.mask(rest, "daily")
            for name in ("ridge first + rollback", "shrunk spread + rollback"):
                out = arms.lookup(name)(history, seen)
                live = [w.day for w, p in zip(rest, out) if p != w.pos]
                restored += max(live, default=0) < LAST_DAY
                self.assertEqual(live, sorted(live))
                after = [(p, w.pos) for w, p in zip(rest, out) if w.day > max(live, default=0)]
                self.assertTrue(all(p == raw for p, raw in after))
        self.assertGreater(restored, 50)

    def test_refit_follows_the_latest_labelled_days(self):
        history = [label(70, 70, day, s, state) for day in (1, 2, 3) for s, state in ((0, "rest"), (10, "active"))
                   for s in range(s, s + 5)]
        stream = later(*[86] * 6)
        # Five day medians of 0, 0, 0, 6, 6 and so on; the median turns after three labels.
        self.assertEqual(arms.lookup("refit")(history, stream)[::2], [80, 80, 80, 85, 85, 85])


class Leakage(unittest.TestCase):
    def test_honest_arms_never_move_and_every_cheat_does(self):
        for name in ("raw", "median spread", "ridge first", "shrunk spread + rollback", "refit + rollback"):
            _, count = drift.leaks((name, 7, 4))
            self.assertGreater(count["checked"], 200)
            self.assertEqual(count["moved"], 0, name)
        for name in arms.CHEATS:
            _, count = drift.leaks((name, 7, 4))
            self.assertGreater(count["moved"], count["checked"] / 2, name)

    def test_each_forbidden_input_is_covered(self):
        history, rest = simulate(person(7, 2), "daily", CLEAN)
        seen = drift.mask(rest, "daily")
        changed = drift.scramble(seen, 12)
        for before, after in zip(seen, changed):
            self.assertNotEqual(before.state, after.state)
            self.assertEqual(before.pos != after.pos, before.day > 12)
            self.assertEqual(before.reference != after.reference, before.reference is not None and before.day >= 12)

    def test_arms_never_receive_scored_references(self):
        _, rest = simulate(person(7, 2), "daily")
        for schedule, most in (("none", 0), ("weekly", 4), ("twice weekly", 8), ("daily", 28), ("daily at rest", 28)):
            shown = [w for w in drift.mask(rest, schedule) if w.reference is not None]
            self.assertTrue(all(w.role == "audit" for w in shown))
            self.assertLessEqual(len(shown), most)
        clean = simulate(person(7, 2), "daily", CLEAN)[1]
        twice = [(w.day, w.state) for w in drift.mask(clean, "twice weekly") if w.reference is not None]
        self.assertEqual(twice[:4], [(6, "active"), (10, "rest"), (13, "active"), (17, "rest")])
        weekly = [(w.day, w.state) for w in drift.mask(clean, "weekly") if w.reference is not None]
        self.assertEqual(weekly, [(10, "active"), (17, "rest"), (24, "active"), (31, "rest")])


class Scoring(unittest.TestCase):
    def windows(self, day, pulses, errors):
        return [label(p + e, p, day, slot, "rest" if slot < 2 else "active", "score")
                for slot, (p, e) in enumerate(zip(pulses, errors))]

    def test_dates_count_equally(self):
        # Day 4 has errors 2, 2, 2, 2. Day 5 keeps one window with error 8.
        rows = self.windows(4, (70, 70, 80, 80), (2, 2, 2, 2)) + self.windows(5, (70, 70, 80, 80), (8, 0, 0, 0))
        rows[5:] = [w._replace(reference=None) for w in rows[5:]]
        out = dict(zip(drift.METRICS, drift.scorer(rows)([w.pos for w in rows])))
        self.assertEqual((out["all"], out["week1"], out["week2"]), (5, 5, 0))
        self.assertEqual((out["rest"], out["active"]), (5, 2))

    def test_change_cancels_an_offset_and_charges_a_constant(self):
        rows = self.windows(4, (70, 72, 90, 82), (3, -1, 0, 1))
        errors = drift.scorer(rows)
        raw = [w.pos for w in rows]
        self.assertAlmostEqual(errors(raw)[7], (3 + 2) / 2)
        self.assertAlmostEqual(errors([p + 9 for p in raw])[7], errors(raw)[7])
        self.assertAlmostEqual(errors([75] * 4)[7], (20 + 10) / 2)

    def test_interval_and_harm(self):
        blocks = [{("a", "w"): [2, 1, [2.0] * 10, [10.0] * 10]}, {("a", "w"): [2, 0, [2.0] * 10, [2.0] * 10]}]
        row = drift.merge(blocks)["a"]["w"]
        # Four people with gains 3, -1, 1, 1. Mean 1, mean square 3.
        self.assertAlmostEqual(row["all"][0], 1)
        self.assertAlmostEqual(row["all"][1], 1.96 * sqrt(2 / 3))
        self.assertAlmostEqual(row["harmed"][0], 0.25)

    def test_tally_against_single_people(self):
        plan = {"none": ["naive first", "median first"]}
        totals = drift.tally((Settings(), 7, 0, 40, plan, ()))
        each = [drift.tally((Settings(), 7, i, i + 1, plan, ())) for i in range(40)]
        for world in WORLDS:
            gain = [row["naive first", world][2] for row in each]
            constant = [row["median first", world][2] for row in each]
            self.assertEqual(totals["naive first", world][1], sum(g[0] <= -1 for g in gain))
            for g, c in zip(gain, constant):
                self.assertAlmostEqual(g[8], g[0] - c[0])       # over the first median
                self.assertAlmostEqual(c[8], 0)
        self.assertTrue(any(-1 < row["naive first", "daily"][2][0] < 0 for row in each))

    def test_same_day_split_uses_unseen_windows_of_day_one(self):
        # The fit learns +4. One unused window agrees and one needs nothing.
        rows = [label(70, 74, slot=s) for s in range(11)] + [label(70, 70, slot=11), label(70, 90, day=2)]
        self.assertEqual(drift.same_day_gain("naive first", rows), 0)
        self.assertEqual(drift.same_day_gain("shrunk first", rows), 0)
        self.assertEqual(drift.same_day_gain("naive first", rows[:11] + rows[12:]), 4)

    def test_blocks_do_not_change_totals(self):
        plan = {"none": ["naive first"], "daily": ["shrunk spread + rollback"]}
        whole = drift.merge([drift.tally((Settings(), 7, 0, 12, plan, ()))])
        parts = drift.merge([drift.tally((Settings(), 7, a, a + 4, plan, ())) for a in (0, 4, 8)])
        self.assertEqual(drift.differences(drift.rounded(whole), drift.rounded(parts)), [])


class Gates(unittest.TestCase):
    def worlds(self, **changes):
        cells = {w: {k: [2.0, 0.1] for k in ("all", "rest", "active", "change", "over median first",
                                              "over median spread")} for w in WORLDS}
        for world in cells:
            cells[world]["harmed"] = [0.0, 0.0]
        cells["no_pulse"].update({"over median first": [-5.0, 0.1], "over median spread": [-6.0, 0.1]})
        for key, value in changes.items():
            world, metric = key.split("__")
            cells[world][metric.replace("_", " ")] = value
        return cells

    def failed(self, moved=0, **changes):
        out = drift.gates(self.worlds(**changes), moved)
        self.assertEqual(out["qualifies"], all(v[0] for k, v in out.items() if k != "qualifies"))
        return [k for k, v in out.items() if k != "qualifies" and not v[0]]

    def test_each_gate_fails_alone(self):
        self.assertEqual(self.failed(), [])
        self.assertEqual(self.failed(persistent__all=[1.05, 0.1]), ["benefit"])
        self.assertEqual(self.failed(persistent__over_median_spread=[0.9, 0.0]), ["benefit"])
        self.assertEqual(self.failed(state_bias__active=[-0.2, 0.1]), ["loss"])
        self.assertEqual(self.failed(state_bias__active=[-0.2, 0.04]), [])
        self.assertEqual(self.failed(daily__rest=[-0.3, 0.0]), ["loss"])
        self.assertEqual(self.failed(fades__harmed=[0.09, 0.02]), ["harmed"])
        self.assertEqual(self.failed(compressed__change=[-0.3, 0.0]), ["change"])
        self.assertEqual(self.failed(no_pulse__over_median_spread=[0.1, 0.1],
                                     no_pulse__over_median_first=[0.4, 0.1]), ["no_pulse"])
        self.assertEqual(self.failed(no_pulse__over_median_first=[0.4, 0.1]), [])
        self.assertEqual(self.failed(moved=1), ["leakage"])


    def test_rounding_noise_does_not_pick_the_worst_world(self):
        self.assertEqual(drift.worst([(0.0, "a"), (1e-16, "b")]), (0.0, "a"))
        self.assertEqual(drift.worst([(0.0, "a"), (0.01, "b")]), (0.01, "b"))
        self.assertEqual(json.dumps(drift.rounded([-1e-9, -0.5])), "[0.0, -0.5]")


class Pilot(unittest.TestCase):
    def test_exact_resampling_matches_brute_force(self):
        for values in ([0.5, -0.2, 3.0], [1.0, 2.0, 0.0, 4.0], [2.0, 2.0, 2.0]):
            n = len(values)
            means = [mean(d) for d in product(values, repeat=n)]
            for limit in (-0.21, 0.0, 0.4, 1.0, 1.99):
                share = sum(m <= limit + 1e-12 for m in means) / len(means)
                self.assertEqual(pilot.exceeds(values, limit), share < 0.025, (values, limit))
        self.assertAlmostEqual(sum(p for _, p in pilot.resamples(7)), 1)
        self.assertEqual(len(pilot.resamples(7)), 1716)

    def days(self, pos):
        """Seven dates, pulse 70 at rest and 90 when active."""
        return [label(pos(p), p, day, slot, "rest" if slot < 2 else "active", "score")
                for day in range(4, 11) for slot, p in enumerate((70, 70, 90, 90))]

    def test_rule_needs_both_metrics(self):
        # POS halves the pulse, so 70 reads 75 and 90 reads 85. The first arm
        # undoes that exactly. The second restores changes and stays 5 too high.
        rows = self.days(lambda p: 40 + p / 2)
        series, enough = pilot.gains(rows, lambda x: 2 * x - 80, 70)
        self.assertEqual([mean(s) for s in series], [5, 10, 10, 20])
        self.assertTrue(pilot.advance(series, enough) and pilot.revised(series, enough))
        self.assertFalse(pilot.advance(series, False) or pilot.revised(series, False))
        series, enough = pilot.gains(rows, lambda x: 2 * x - 75, 70)
        self.assertEqual([mean(s) for s in series], [0, 5, 10, 20])
        self.assertFalse(pilot.advance(series, enough) or pilot.revised(series, enough))

    def test_an_exact_offset_passes_only_the_revised_rule(self):
        series, enough = pilot.gains(self.days(lambda p: p - 6), lambda x: x + 6, 70)
        self.assertEqual([mean(s) for s in series], [6, 10, 0, 20])
        self.assertFalse(pilot.advance(series, enough))
        self.assertTrue(pilot.revised(series, enough))

    def test_small_gains_and_worse_change_are_refused(self):
        rows = self.days(lambda p: p - 6)
        series, enough = pilot.gains(rows, lambda x: x + 0.5, 70)
        self.assertEqual(mean(series[0]), 0.5)
        self.assertFalse(pilot.revised(series, enough))
        for slope, allowed in ((0.025, True), (0.1, False)):    # change 0.5 or 2 BPM worse than raw
            series, enough = pilot.gains(rows, lambda x: x + 6 + slope * (x - 64), 70)
            self.assertAlmostEqual(mean(series[2]), -20 * slope)
            self.assertGreater(mean(series[0]), 1)
            self.assertEqual(pilot.revised(series, enough), allowed)

    def test_coverage_requirements(self):
        rows = self.days(lambda p: p - 6)
        for i in range(0, 12, 4):
            rows[i] = rows[i]._replace(pos=None)
        self.assertFalse(pilot.gains(rows, lambda x: x + 6, 70)[1])      # 11 of 14 pairs
        flat = [w._replace(reference=70, pos=64) for w in self.days(lambda p: p)]
        self.assertFalse(pilot.gains(flat, lambda x: x + 6, 70)[1])      # no pulse change

    def test_persistence_uses_the_pilot_dates(self):
        history, rest = simulate(person(7, 3), "fades")
        _, ((*days,),) = pilot.persistence_days(("fades", 7, 3, 4))
        blocks = arms.usable(history + [w for w in rest if w.role == "score"])
        self.assertEqual(days, [median(w.reference - w.pos for w in blocks if w.day == d) for d in range(1, 11)])

    def test_persistence_ratio(self):
        self.assertEqual(pilot.persistence([[3.0] * 10, [-2.0] * 10]), 1)
        self.assertLess(pilot.persistence([[3.0, 3.0, 3.0, -3.0, -3.0, -3.0]]), 0)
        self.assertAlmostEqual(pilot.persistence([[2.0, 9.0, 9.0, 1.0]]), 2 / 2.5)


class Command(unittest.TestCase):
    def test_try_scores_an_arm_from_a_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "mine.py"
            path.write_text("def peek(history, later):\n"
                            "    ref = [w.reference for w in later if w.reference is not None]\n"
                            "    return [w.pos and w.pos + max(ref) * 0 + ref[-1] / 100 for w in later]\n")
            out = subprocess.run([sys.executable, str(HERE / "drift.py"), "try", "%s:peek" % path, "--people", "50",
                                  "--workers", "2"], capture_output=True, text=True, check=True).stdout
        (gated,) = json.loads(out).values()
        self.assertFalse(gated["qualifies"])
        self.assertFalse(gated["leakage"][0])

    def test_try_refuses_the_locked_seed_and_missing_answers(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "mine.py"
            path.write_text("def silent(history, later):\n    return [None for w in later]\n")
            command = [sys.executable, str(HERE / "drift.py"), "try", "%s:silent" % path]
            for extra, message in ((["--seed", str(drift.SEED)], "reserved"), ([], "exactly where POS does")):
                out = subprocess.run(command + extra, capture_output=True, text=True)
                self.assertNotEqual(out.returncode, 0)
                self.assertIn(message, out.stderr)

    def test_differences_are_reported(self):
        want = {"a": [1.0, True], "b": {"c": 2}}
        self.assertEqual(drift.differences({"a": [1.001, True], "b": {"c": 2}}, want), [])
        self.assertEqual(drift.differences({"a": [1.01, True], "b": {"c": 2}}, want), ["results / a[0]"])
        self.assertEqual(drift.differences({"a": [1.0, False], "b": {"c": 3}}, want),
                         ["results / a[1]", "results / b / c"])
        self.assertEqual(drift.differences({"a": [1.0, True]}, want), ["results"])


@unittest.skipUnless((HERE / "results.json").exists(), "locked run not recorded yet")
class Published(unittest.TestCase):
    def setUp(self):
        self.results = json.loads((HERE / "results.json").read_text())
        # The follow-up below this heading has its own results and tests in experiments/personal_guard.
        self.readme = (HERE / "README.md").read_text().split("\n## Guarding a correction with Watch labels\n")[0]

    def test_locked_files_are_unchanged(self):
        self.assertEqual(drift.locked(), [])
        self.assertEqual((self.results["seed"], self.results["people"]), (drift.SEED, drift.PEOPLE))

    def test_readme_tables_come_from_the_results(self):
        shown = tables.render(self.results)
        quoted = [line for line in self.readme.splitlines() if line.startswith("|")]
        self.assertGreater(len(quoted), 20)
        for line in quoted:
            self.assertIn(line, shown)

    def test_readme_numbers_come_from_the_results(self):
        # Limits, settings and the hand-worked slope in Fits are not results.
        known = {"0.25", "10%", "95%", "67%", "70%"}
        prose = re.sub(r"\]\(\S+\)|https?://\S+|Python \d\.\d+", "", self.readme)
        shown = tables.render(self.results)
        numbers = set(re.findall(r"[+−]?\d+\.\d\d(?!\d)|\d+(?:\.\d)?%", prose)) - known
        self.assertGreater(len(numbers), 40)
        self.assertEqual([n for n in sorted(numbers) if n not in shown], [])


if __name__ == "__main__":
    unittest.main()
