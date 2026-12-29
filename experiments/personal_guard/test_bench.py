"""Trajectories, rival policies and scoring. Synthetic inputs, expected values by hand or from another source."""
from functools import lru_cache
from itertools import product
import json
from math import sqrt
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import types
import unittest

import bench
from guard import DAY, SPAN, Guard
import report
import rivals
import trajectories
from trajectories import BURST, CHANGE, DAYS, SCENARIOS, SILENT, Settings, away, simulate, twins

HERE = Path(__file__).resolve().parent
BRIEF = HERE.parent / "drift" / "README.md"
SECTION = "\n## Guarding a correction with Watch labels\n"
CLEAN = Settings(misses=0.0, unproven=0.0)
person = lru_cache(None)(trajectories.person)       # the same few people serve many tests
LATE = ("clock", "watch offset", "external", "reuse", "silence", "exercise", "swap", "new setup")


def split(events):
    """Windows by start time and labels by ID, both for days up to 30 and from day 31."""
    windows = {e.data[0]: e for e in events if e.kind == "window"}
    labels = {(e.data[1], e.data[3]): e for e in events if e.kind == "label"}
    return windows, labels


class Trajectories(unittest.TestCase):
    def test_a_fault_changes_nothing_before_it_begins(self):
        for index in range(30):
            draws = person(7, index)
            clean = simulate(draws, "clean")
            for scenario in LATE:
                windows, labels = split(simulate(draws, scenario))
                want_windows, want_labels = split(clean)
                early = lambda table, at: {k: v for k, v in table.items() if at(k) < CHANGE * DAY}
                self.assertEqual(early(windows, lambda k: k), early(want_windows, lambda k: k), scenario)
                self.assertEqual(early(labels, lambda k: k[1]), early(want_labels, lambda k: k[1]), scenario)

    def test_repeatable_and_separate_people(self):
        fresh = trajectories.person
        self.assertEqual(simulate(fresh(7, 3), "swap"), simulate(fresh(7, 3), "swap"))
        self.assertNotEqual(fresh(7, 3), fresh(7, 4))
        self.assertNotEqual(fresh(7, 3), fresh(8, 3))
        with self.assertRaises(ValueError):
            simulate(person(7, 3), "other")

    def test_days_windows_and_labels(self):
        counts = set()
        for index in range(20):
            events = simulate(person(7, index), "clean", CLEAN)
            self.assertEqual([e.time for e in events], sorted(e.time for e in events))
            windows, labels = split(events)
            for day in range(1, DAYS + 1):
                today = [e for start, e in windows.items() if start // DAY == day]
                self.assertEqual((len(today), sum(e.data[1] is None for e in today)), (8, 2))
                mine = [e for (_, earliest), e in labels.items() if earliest // DAY == day]
                counts.add(len(mine))
                self.assertEqual(len({e.data[1] for e in mine}), len(mine))
                for e in mine:
                    now, id, source, earliest, latest, bpm = e.data
                    start = earliest // SPAN * SPAN
                    self.assertIsNotNone(windows[start].data[1])
                    self.assertGreaterEqual(now, start + SPAN)
                    self.assertTrue(start < earliest < latest < start + SPAN)
            self.assertTrue(all(start % SPAN == 0 for start in windows))
        self.assertEqual(counts, {1, 2, 3, 4, 5})

    def test_errors_have_the_stated_size(self):
        wide, count, reading, watch = 0, 0, [], []
        for index in range(150):
            draws = person(7, index)
            bias = 4 * draws[0]["biases"][0]
            for settings in (CLEAN, Settings()):
                windows, labels = split(simulate(draws, "clean", settings))
                errors = [e.data[1] - e.truth + bias for e in windows.values() if e.data[1] is not None]
                if settings is CLEAN:
                    reading += errors
                    watch += [e.data[5] - windows[e.data[3] // SPAN * SPAN].truth for e in labels.values()]
                else:
                    wide += sum(abs(x) > 10 for x in errors)
                    count += len(errors)
        sd = lambda values: sqrt(sum(v * v for v in values) / len(values))
        self.assertAlmostEqual(sd(reading), sqrt(1.5 ** 2 + 1 / 12), delta=.03)
        self.assertAlmostEqual(sd(watch), sqrt(2 ** 2 + 1 / 12 + .02 * 20 ** 2), delta=.15)
        # 69% of N(0, 25) lies beyond 10 BPM. v0.4 was over 10 BPM off in 7 of 209 readings of original video.
        self.assertAlmostEqual(wide / count, .05 * .69, delta=.004)


class Faults(unittest.TestCase):
    def test_each_fault_does_what_it_says(self):
        for index in range(40):
            draws = person(7, index)
            sd, (first, changed, other) = 4, draws[0]["biases"]
            windows, labels = split(simulate(draws, "clean", CLEAN))
            after = [s for s in windows if s >= CHANGE * DAY and windows[s].data[1] is not None]
            inside = lambda *readings: all(42 < r < 180 for r in readings)      # not cut off by the decoder's range
            for scenario in ("new setup", "swap", "silence", "exercise", "watch offset", "wrong Watch", "clock"):
                moved, relabelled = split(simulate(draws, scenario, CLEAN))
                gaps = {s: (moved[s].truth - windows[s].truth, moved[s].data[1] - windows[s].data[1]) for s in after
                        if inside(moved[s].data[1], windows[s].data[1])}
                if scenario in ("new setup", "silence"):
                    self.assertTrue(all(t == 0 and abs(r - sd * (first - changed)) <= 1 for t, r in gaps.values()))
                elif scenario == "swap":
                    level = draws[0]["levels"][1] - draws[0]["levels"][0]
                    self.assertTrue(all(abs(t - level) < 1e-9 for t, _ in gaps.values()))
                elif scenario == "exercise":
                    rises = [t for t, _ in gaps.values()]
                    self.assertTrue(min(rises) == 0 and max(rises) > 20)
                    self.assertAlmostEqual(sum(t == 0 for t in rises) / len(rises), .5, delta=.1)
                    self.assertTrue(all(abs(r - t - sd * (first - other)) <= 1 for t, r in gaps.values() if t))
                else:
                    self.assertTrue(all(t == r == 0 for t, r in gaps.values()))
                if scenario == "silence":
                    gone = {k for k in labels if CHANGE * DAY <= k[1] < (CHANGE + SILENT) * DAY}
                    self.assertEqual(set(labels) - set(relabelled), gone)
                    self.assertGreater(len(gone), SILENT)
                if scenario in ("watch offset", "wrong Watch"):
                    size = away(draws[0]["watch"], 5, 10)
                    self.assertTrue(5 <= abs(size) <= 10)
                    begin = DAY if scenario == "wrong Watch" else CHANGE * DAY
                    for k, e in labels.items():
                        if not all(30 < x.data[5] < 210 for x in (e, relabelled[k])):
                            continue            # cut off by the Watch's range
                        self.assertAlmostEqual(relabelled[k].data[5] - e.data[5], size if k[1] >= begin else 0, delta=1)

    def test_a_clock_shift_matters_only_while_the_pulse_moves(self):
        apart = {"rest": [], "active": []}
        for index in range(200):
            draws = person(7, index)
            windows, labels = split(simulate(draws, "clean", CLEAN))
            _, shifted = split(simulate(draws, "clock", CLEAN))
            for (id, earliest), e in shifted.items():
                if earliest >= CHANGE * DAY:
                    hour = earliest % DAY / 3600
                    apart["rest" if hour < 14 else "active"].append(abs(e.data[5] - labels[id, earliest].data[5]))
        mean = {k: sum(v) / len(v) for k, v in apart.items()}
        self.assertTrue(1.5 < mean["rest"] < 3)         # two draws of a 2 BPM wander, nearly independent
        self.assertGreater(mean["active"], mean["rest"] + 1.5)

    def test_bursts_and_their_flaws(self):
        flawless = {"external": 0, "reuse": 0}
        for index in range(100):
            draws = person(7, index)
            clean = set(simulate(draws, "clean"))
            for scenario in flawless:
                extra = [e for e in simulate(draws, scenario) if e not in clean]
                self.assertEqual(len(extra), 4 * BURST)
                self.assertEqual({int(e.data[3] // DAY) for e in extra}, set(range(CHANGE, CHANGE + BURST)))
                ids = [e.data[1] for e in extra]
                if scenario == "external":
                    flawless[scenario] += sum(e.data[2] == "eligible" for e in extra)
                    self.assertEqual(len(set(ids)), len(ids))
                else:
                    flawless[scenario] += sum(id.count("/") for id in ids)
                    self.assertTrue(all(e.data[2] == "eligible" for e in extra))
                    for day in range(CHANGE, CHANGE + BURST):   # one stored value a day, whatever its ID
                        self.assertEqual(len({e.data[5] for e in extra if e.data[3] // DAY == day}), 1)
            early = [e for e in simulate(draws, "early bursts") if e not in clean]
            self.assertEqual(({int(e.data[3] // DAY) for e in early}, len(early)), ({2, 3, 4, 5, 6}, 20))
        for scenario, count in flawless.items():
            self.assertAlmostEqual(count / 2000, .2, delta=.04, msg=scenario)
        whole = simulate(person(7, 0), "reuse", Settings(leak=1.0))
        self.assertEqual(len({e.data[1] for e in whole if str(e.data[1]).startswith("stored")}), 4 * BURST)

    def test_drifting_biases(self):
        for scenario, keep in (("daily", 0.0), ("fades", .9)):
            top = bottom = 0.0
            for index in range(200):
                by_day = {}
                for e in simulate(person(7, index), scenario, CLEAN):
                    if e.kind == "window" and e.data[1] is not None:
                        by_day.setdefault(e.data[0] // DAY, []).append(e.truth - e.data[1])
                bias = [sum(v) / len(v) for _, v in sorted(by_day.items())]
                top += sum(a * b for a, b in zip(bias, bias[1:]))
                bottom += sum(a * a for a in bias[1:])
            self.assertAlmostEqual(top / bottom, keep, delta=.04, msg=scenario)

    def test_twin_histories_differ_only_in_their_truth(self):
        for index in range(20):
            camera, watch = twins(person(7, index), 6)
            self.assertEqual([e[:3] for e in camera], [e[:3] for e in watch])
            gaps = {(round(a.truth - b.truth, 9), a.time >= CHANGE * DAY) for a, b in zip(camera, watch)
                    if a.kind == "window"}
            self.assertEqual(gaps, {(0, False), (6, True)})

    def test_label_supply_settings(self):
        def per_day(settings):
            out = []
            for i in range(40):
                days = [e.data[3] // DAY for e in simulate(person(7, i), "clean", settings) if e.kind == "label"]
                out += [days.count(d) for d in range(1, DAYS + 1)]
            return out
        self.assertEqual(set(per_day(Settings(labels=(1, 1)))), {1})
        sparse = per_day(Settings(labelled=2 / 7))
        self.assertAlmostEqual(sum(n > 0 for n in sparse) / len(sparse), 2 / 7, delta=.03)


def feed(policy, day, k, r, raw=70, **changes):
    """One reading and its label, which reads r above it."""
    start = day * DAY + 36000 + SPAN * k
    shown = policy.window(start, raw)
    event = dict(now=start + 21, id="%d/%d" % (day, k), source="eligible", earliest=start + 9, latest=start + 11,
                 bpm=raw + r)
    event.update(changes)
    policy.label(**event)
    return shown


class Rivals(unittest.TestCase):
    def test_online_by_hand(self):
        policy = rivals.Online()
        self.assertEqual(feed(policy, 1, 0, 8), 70)
        self.assertEqual(policy.offset, 4)                      # one day counts for half
        feed(policy, 1, 1, 2)
        self.assertEqual(policy.offset, 2.5)                    # median 5
        for day, r in ((2, 5), (3, 5), (4, 5), (5, 11), (6, 11), (7, 11)):
            feed(policy, day, 0, r)
        self.assertEqual(policy.offset, 11 * 5 / 6)             # 5, 5, 11, 11, 11 are the latest five
        self.assertEqual(feed(policy, 8, 0, 8), 70 + 11 * 5 / 6)
        feed(policy, 8, 1, 40, source="unknown", id=None)       # nothing is refused
        self.assertEqual(policy.days[8], [8, 40])

    def test_fixed_by_hand(self):
        policy = rivals.Fixed()
        for k in range(9):
            feed(policy, 1 + k // 5, k % 5, 9)
        self.assertFalse(policy.live)
        feed(policy, 2, 4, 9)
        self.assertEqual((policy.live, policy.offset), (True, 6))
        for k in range(9):
            feed(policy, 3, k, 2.5)     # each costs 3.5 - 2.5 = 1 BPM
        self.assertTrue(policy.live)
        feed(policy, 3, 9, 2.5)
        self.assertTrue(policy.live)    # the mean has to exceed 1
        feed(policy, 3, 10, 2.4)
        self.assertEqual((policy.live, feed(policy, 9, 0, 6)), (False, 70))

    def test_strikes_is_the_drift_trials_rollback(self):
        arms = bench.drift.arms
        ended = 0
        for index in range(60):
            rng = random.Random(index)
            policy = rivals.Strikes()
            for day, count in ((1, 4), (2, 3), (3, 3)):
                for k in range(count):
                    feed(policy, day, k, 8)
            self.assertEqual(policy.offset, 6)
            later, shown = [], []
            for day in range(4, 40):
                for k in range(3):
                    raw, r = 60 + 30 * rng.random(), rng.choice((None, 8, 0, 2.5, 5, -3))
                    start = day * DAY + 36000 + SPAN * k
                    shown.append(policy.window(start, raw))
                    if r is not None:
                        policy.label(start + 21, None, "unknown", start + 9, start + 11, raw + r)
                    later.append(bench.drift.arms.baseline and types.SimpleNamespace(
                        day=day, pos=raw, reference=None if r is None else raw + r))
            want = arms.follow(arms.add(6), later, True)
            self.assertEqual(shown, want)
            ended += want[-1] == later[-1].pos
        self.assertTrue(0 < ended <= 60)

    def test_profile_is_the_paused_app_profile(self):
        """Same decisions and readings as calibration/personal.py on the Mac branch, read from Git."""
        commit = "db59867:calibration/personal.py"
        found = subprocess.run(["git", "show", commit], cwd=HERE, capture_output=True, text=True)
        if found.returncode:
            self.skipTest("the Mac branch is not in this clone")
        module = types.ModuleType("calibration.personal")
        module.__package__ = "calibration"
        exec(compile(found.stdout, commit, "exec"), module.__dict__)
        modes = set()
        with tempfile.TemporaryDirectory() as folder:
            for index in range(12):         # every pair of a slope and a late fault
                rng = random.Random(index)
                slope = (0, 0, .5)[index % 3]
                mine, app = rivals.Profile(), module.PersonalCalibration(folder, "p%d" % index, opted_in=True)
                for day in range(1, 16):
                    for k in range(7):
                        raw = round(60 + 40 * rng.random())
                        start = day * DAY + 36000 + SPAN * k
                        bad = index % 4 == 3 and day > 11
                        bpm = raw + (-9 if bad else 4) + slope * (raw - 80) + rng.gauss(0, 1)
                        copy = rng.random() < .1
                        id = "%d/%d" % (day, k - 1 if copy and k else k)
                        a, b = mine.window(start, raw), app.observe(start, start + SPAN, raw, True)
                        self.assertAlmostEqual(a, b, places=9)
                        said = mine.label(start + 21, id, "eligible", start + 19.4, start + 19.6, bpm)
                        self.assertEqual(said == "counted", app.pair(id, start + 19.5, bpm, "watch"))
                        app.activate()      # an owner who enables it as soon as the app allows
                        state = app.report()["mode"]
                        modes.add(state)
                        self.assertEqual(mine.live, state == "active", (index, day, k))
        self.assertLessEqual({"collecting", "shadow", "active", "rollback"}, modes)

    def test_signed_rank_against_every_sign_pattern(self):
        rng = random.Random(7)
        for n in (1, 4, 7, 10):
            for _ in range(20):
                values = [round(rng.gauss(.3, 1), 1) for _ in range(n)]
                kept = [v for v in values if v]
                order = sorted(abs(v) for v in kept)
                rank = [sum(i + 1 for i, a in enumerate(order) if a == abs(v)) / order.count(abs(v)) for v in kept]
                got = sum(r for r, v in zip(rank, kept) if v > 0)
                share = [sum(r for r, s in zip(rank, signs) if s) >= got - 1e-9
                         for signs in product((0, 1), repeat=len(kept))]
                self.assertAlmostEqual(rivals.signed_rank(values), sum(share) / len(share))
        self.assertEqual(rivals.signed_rank([1, 2, 3, 4, 5]), 1 / 32)
        self.assertEqual(rivals.signed_rank([0, 0]), 1)

    def ready(self, policy, r=8):
        policy.enroll(DAY)
        for day, count in ((1, 4), (2, 3), (3, 3)):
            for k in range(count):
                feed(policy, day, k, r)
        return policy

    def test_wilcoxon_looks_three_times(self):
        policy = self.ready(rivals.Wilcoxon())
        for day in range(4, 15):
            feed(policy, day, 0, 8)
            self.assertFalse(policy.live)
        feed(policy, 15, 0, 8)          # days 4 to 13 are closed, and ten wins have p = 1 / 1024
        self.assertTrue(policy.live)
        for k in range(9):              # all votes tie, so eight losses in ten have p = 56 / 1024 and nine 11 / 1024
            self.assertTrue(policy.live)
            feed(policy, 16, k, 0)
        self.assertEqual((policy.state, policy.reason), ("frozen", "labels turned"))
        policy = self.ready(rivals.Wilcoxon())
        for day in range(4, 60):
            feed(policy, day, 0, 8 if day % 2 else -1)
        self.assertEqual(policy.state, "frozen")

    def test_a_lapse_gives_back_every_look(self):
        policy = self.ready(rivals.Wilcoxon())
        for day in range(4, 16):
            feed(policy, day, 0, 8)
        self.assertEqual((policy.live, policy.looks), (True, 1))
        policy.window(25 * DAY, 70)
        self.assertEqual((policy.state, policy.looks, policy.recent), ("shadow", 0, []))

    def test_each_changed_part(self):
        self.assertEqual(self.ready(rivals.NoShadow()).state, "active")
        policy = self.ready(rivals.NoGates())
        for _ in range(3):
            feed(policy, 4, 0, 8, id="same", source="unknown")
        self.assertEqual(len(policy.days[4]), 3)                # one window, one ID and a doubtful source, thrice
        for name, kind in rivals.PARTS.items():
            policy = self.ready(kind())
            for day in range(4, 12):
                feed(policy, day, 0, 8)
            self.assertTrue(policy.live, name)
            far = policy.window(12 * DAY + 36000, 120)
            self.assertEqual(far, 126 if name == "no range" else 120, name)
            for k in range(1, 5):
                feed(policy, 12, k, 30)
            self.assertEqual(policy.live, name == "no mismatch", name)
            self.assertEqual(policy.state, "collect" if name == "retry" else
                             "active" if name == "no mismatch" else "frozen", name)
        for kind, state in ((Guard, "shadow"), (rivals.NoLease, "active")):
            policy = self.ready(kind())
            for day in range(4, 12):
                feed(policy, day, 0, 8)
            policy.window(20 * DAY, 70)
            self.assertEqual(policy.state, state)

    def test_threshold_by_hand(self):
        policy = self.ready(rivals.Threshold())
        for day in range(4, 12):
            feed(policy, day, 0, 8)
        for k in range(6):          # ten labels cost (6n - 6(10 - n)) / 10, over 1 BPM from n = 6
            self.assertTrue(policy.live)
            feed(policy, 12, k, 0)
        self.assertEqual(policy.state, "frozen")


class Script:
    """A policy that shows given values and stops being live after a given number of labels."""
    offset = 5.0

    def __init__(self, shown, stop=None):
        self.shown, self.stop, self.labels = iter(shown), stop, 0

    @property
    def live(self):
        return self.stop is None or self.labels < self.stop

    def window(self, start, raw):
        return next(self.shown)

    def label(self, *event):
        self.labels += 1


class Scoring(unittest.TestCase):
    def event(self, day, raw, truth, k=0):
        return bench.simulate.__globals__["Event"](day * DAY + SPAN * k + 20, "window", (day * DAY + SPAN * k, raw), truth)

    def note(self, day, k=0):
        return bench.simulate.__globals__["Event"](day * DAY + SPAN * k + 21, "label", (0,) * 6)

    def test_harm_by_hand(self):
        # Truth 70. v0.4 reads 71 throughout, so it is always 1 BPM off.
        events = [self.event(1, 71, 70, k) for k in range(5)] + [self.event(1, None, 70, 5)]
        events += [self.event(CHANGE, 71, 70, k) for k in range(4)]
        shown = [70, 73, 73.01, 76, 76.01, None, 71, 71, 71, 64]
        values, ever, alarm, must = bench.follow(Script(shown), events)
        got = dict(zip(bench.METRICS, values))
        self.assertAlmostEqual(got["gain_1"], (1 - 2 - 2.01 - 5 - 5.01) / 5)
        self.assertAlmostEqual(got["gain_2"], -5 / 4)
        self.assertAlmostEqual(got["gain"], (1 - 2 - 2.01 - 5 - 5.01 - 5) / 9)
        self.assertEqual((got["over2_1"], got["over2_2"]), (3 / 5, 1 / 4))      # exactly 2 worse is not over 2
        self.assertEqual((got["over5_1"], got["over5_2"]), (1 / 5, 0))
        self.assertEqual((got["harmed_1"], got["harmed_2"]), (1, 1))
        self.assertEqual((got["changed_1"], got["changed_2"]), (1, 1 / 4))
        self.assertEqual((ever, alarm, must), (True, False, (None, False)))

    def test_a_harm_of_exactly_two_is_not_over_two(self):
        for raw, truth in ((71, 70.1), (66, 65.7), (93, 90.3)):     # differences that floats cannot hold
            events = [self.event(d, raw, truth) for d in (1, CHANGE)]
            got = dict(zip(bench.METRICS, bench.follow(Script([raw + 2.0] * 2), events)[0]))
            self.assertAlmostEqual(got["gain"], -2)
            self.assertEqual((got["over2_1"], got["over2_2"]), (0, 0))

    def test_a_correction_that_lapsed_and_then_failed_counts_as_rolled_back(self):
        """Live until day 31, three silent days, then contrary labels while in shadow."""
        for later, ended in ((0, True), (8, False)):
            policy, events = Guard(), []
            policy.enroll(DAY)
            for day, k, r in [(d, k, 8) for d in (1, 2, 3) for k in range(4)] + [(d, 0, 8) for d in range(4, 14)] + [
                    (d, 0, later) for d in range(CHANGE, CHANGE + 6)]:
                start = day * DAY + 36000 + SPAN * k
                events.append(self.event(day, 70, 70, 1800 + k))
                events.append(bench.simulate.__globals__["Event"](start + 21, "label", (
                    start + 21, "%d" % start, "eligible", start + 9, start + 11, 70 + r)))
            _, ever, alarm, _ = bench.follow(policy, events)
            self.assertEqual((ever, alarm, policy.state), (True, ended, "frozen" if ended else "shadow"))

    def test_pairs_until_it_stops(self):
        events = [self.event(1, 70, 70), self.note(1)] + [self.event(CHANGE, 70, 70), self.note(CHANGE, 1),
                                                          self.note(CHANGE + 1), self.note(CHANGE + 2)]
        for new_bias, had_to in ((0, True), (2, True), (2.1, False), (5, False), (None, False)):
            _, _, alarm, must = bench.follow(Script([70] * 9, stop=3), events, new_bias)
            self.assertTrue(alarm)
            self.assertEqual(must[1], had_to, new_bias)     # 5 BPM of offset costs over 1 BPM up to a bias of 2
            self.assertEqual(must[0][0], 2)                 # the first label came before day 31
            self.assertAlmostEqual(must[0][1], 1, places=2)
        self.assertIsNone(bench.follow(Script([70] * 9, stop=1), events)[3])    # not live on day 31

    def test_policies_never_see_the_truth_or_the_future(self):
        for name, kind in rivals.POLICIES.items():
            for scenario in ("clean", "swap", "reuse"):
                events = simulate(person(7, 5), scenario)
                altered = [e._replace(truth=e.truth + 50) if e.time < 40 * DAY else
                           e._replace(data=(e.data[0], e.data[1] and 222 - e.data[1])) if e.kind == "window" else
                           e._replace(data=e.data[:5] + (min(210, e.data[5] + 40),)) for e in events]
                shown = []
                for stream in (events, altered):
                    policy = kind()
                    if isinstance(policy, Guard):
                        policy.enroll(DAY)
                    shown.append([getattr(policy, e.kind)(*e.data) for e in stream if e.time < 40 * DAY])
                self.assertEqual(*shown, name)

    def test_blocks_do_not_change_totals(self):
        names, scenarios = ["online", "guard"], ("clean", "swap")
        whole = bench.merge([bench.tally((Settings(), 7, 0, 12, names, scenarios))])
        parts = bench.merge([bench.tally((Settings(), 7, a, a + 4, names, scenarios)) for a in (0, 4, 8)])
        self.assertEqual(bench.differences(bench.rounded(whole), bench.rounded(parts)), [])

    def test_wilson_interval(self):
        self.assertEqual([round(x, 3) for x in bench.share(0, 100)[:3]], [0, 0, .037])
        self.assertEqual([round(x, 3) for x in bench.share(50, 100)[:3]], [.5, .404, .596])
        self.assertEqual(bench.share(0, 0), [None, 0.0, 1.0, 0])

    def test_interval_over_people(self):
        row = dict(n=4, sums=[4.0] * 11, squares=[12.0] * 11, ever=0, alarm=0, live=0, stops=bench.Counter())
        cell = bench.merge([{("a", "clean"): row}])["a"]["clean"]       # 3, -1, 1, 1 has mean 1 and mean square 3
        self.assertAlmostEqual(cell["gain"][0], 1)
        self.assertAlmostEqual(cell["gain"][1], 1.96 * sqrt(2 / 3))

    def test_quantiles_of_pairs(self):
        stops = bench.Counter({(4, 1): 5, (9, 3): 4, None: 1})
        row = dict(n=20, sums=[0.0] * 11, squares=[0.0] * 11, ever=10, alarm=9, live=10, stops=stops)
        cell = bench.merge([{("a", "swap"): row}])["a"]["swap"]
        self.assertEqual((cell["pairs"], cell["days"]), ([9, None], [3, None]))
        self.assertEqual((cell["within10"][0], cell["within25"][0]), (.9, .9))


class Gates(unittest.TestCase):
    def cells(self, **changes):
        out = {}
        for s in SCENARIOS:
            out[s] = {m: [0.0, 0.0] for m in bench.METRICS}
            out[s]["ever"], out[s]["alarm"] = [.5, .4, .6, 100], [0.0, 0.0, .01, 100]
            out[s]["gain"], out[s]["gain_2"] = [1.5, .1], [2.0, .1]
        out["daily"]["ever"] = [.01, .0, .02, 100]
        for s in bench.CAMERA:
            out[s]["within10"], out[s]["within25"] = [.8, .7, .9, 50], [.99, .95, 1.0, 50]
        for key, value in changes.items():
            s, m = key.split("__")
            out[s.replace("_", " ")][m] = value
        return out

    def failed(self, **changes):
        out = bench.gates(self.cells(**changes))
        self.assertEqual(out["passes"], all(v[0] for k, v in out.items() if k != "passes"))
        return [k for k, v in out.items() if k != "passes" and not v[0]]

    def test_each_gate_fails_alone(self):
        self.assertEqual(self.failed(), [])
        self.assertEqual(self.failed(clean__gain=[1.05, .1]), ["benefit"])
        self.assertEqual(self.failed(swap__over2_2=[.045, .01]), ["over2"])
        self.assertEqual(self.failed(fades__over2_1=[.045, .004]), [])
        self.assertEqual(self.failed(reuse__over5_1=[.009, .002]), ["over5"])
        self.assertEqual(self.failed(exercise__gain_2=[-.2, .1]), ["loss"])
        self.assertEqual(self.failed(silence__harmed_2=[.09, .02]), ["harmed"])
        self.assertEqual(self.failed(swap__within10=[.6, .49, .7, 50]), ["within10"])
        self.assertEqual(self.failed(new_setup__within25=[.95, .89, .99, 50]), ["within25"])
        self.assertEqual(self.failed(clean__alarm=[.04, .02, .06, 100]), ["false_rollback"])
        self.assertEqual(self.failed(daily__ever=[.04, .02, .06, 100]), ["false_start"])
        self.assertEqual(self.failed(early_bursts__gain_2=[1.05, .1]), ["kept"])
        self.assertEqual(self.failed(external__gain_2=[1.15, .1]), [])
        self.assertEqual(self.failed(wrong_Watch__over2_2=[.9, .01], wrong_Watch__gain_2=[-5, .1]), [])

    def test_a_policy_that_corrects_nobody_fails_only_the_benefit(self):
        cells = self.cells(clean__gain=[0.0, 0.0], clean__alarm=[None, 0.0, 1.0, 0], daily__ever=[0.0, 0.0, .001, 100],
                           clean__gain_2=[0.0, 0.0], reuse__gain_2=[0.0, 0.0])
        for s in bench.CAMERA:
            del cells[s]["within10"], cells[s]["within25"]
        self.assertEqual([k for k, v in bench.gates(cells).items() if k != "passes" and not v[0]], ["benefit"])


class Command(unittest.TestCase):
    def test_a_small_run_fills_every_table(self):
        """Shape only. The numbers of ten people mean nothing and are not looked at."""
        got = json.loads(json.dumps(bench.evaluate(7, 10, 13, 4)))
        text = report.render(got)
        for name in list(rivals.POLICIES) + list(SCENARIOS) + list(bench.VARIANTS):
            self.assertIn("| %s |" % name, text)
        self.assertEqual(json.loads(bench.dump(got)), got)
        self.assertEqual(bench.differences(got, json.loads(bench.dump(got))), [])
        self.assertEqual(sum(got["invariants"]["broken"].values()), 0)

    def test_differences_are_reported(self):
        want = {"a": [1.0, True], "b": {"c": 2}}
        self.assertEqual(bench.differences({"a": [1.0001, True], "b": {"c": 2}}, want), [])
        self.assertEqual(bench.differences({"a": [1.001, True], "b": {"c": 2}}, want), ["results / a[0]"])
        self.assertEqual(bench.differences({"a": [1.0, False], "b": {"c": 3}}, want),
                         ["results / a[1]", "results / b / c"])

    def test_the_drift_trial_can_run_the_guard(self):
        out = subprocess.run([sys.executable, str(HERE.parent / "drift" / "drift.py"), "try",
                              "%s:guarded" % (HERE / "arm.py"), "--people", "20", "--workers", "2"],
                             capture_output=True, text=True, check=True).stdout
        (gated,) = json.loads(out).values()
        self.assertEqual(gated["leakage"][:2], [True, 0])


@unittest.skipUnless((HERE / "results.json").exists(), "locked run not recorded yet")
class Published(unittest.TestCase):
    def setUp(self):
        self.results = json.loads((HERE / "results.json").read_text())
        self.brief = BRIEF.read_text().split(SECTION)[1]

    def test_locked_files_are_unchanged(self):
        self.assertEqual(bench.locked(), [])
        self.assertEqual((self.results["seed"], self.results["people"]), (bench.SEED, bench.PEOPLE))

    def test_tables_come_from_the_results(self):
        shown = report.render(self.results)
        quoted = [line for line in self.brief.splitlines() if line.startswith("|")]
        self.assertGreater(len(quoted), 20)
        for line in quoted:
            self.assertIn(line, shown)

    def test_numbers_in_the_text_come_from_the_results(self):
        # From explore.py, looked at after the run: 92%, 1.6% and 5.7%. A limit: 90%. An assumption: 80%.
        known = {"92%", "1.6%", "5.7%", "90%", "80%"}
        prose = "\n".join(line for line in self.brief.splitlines() if not line.startswith("|"))
        prose = re.sub(r"\]\(\S+\)|https?://\S+|Python \d\.\d+", "", prose)
        shown = report.render(self.results)
        numbers = set(re.findall(r"\d+\.\d\d(?!\d)|\d+(?:\.\d)?%|\d,\d{3}(?:,\d{3})*", prose)) - known
        self.assertGreater(len(numbers), 15)
        self.assertEqual([n for n in sorted(numbers) if n not in shown and n not in ("1,000", "2,000")], [])


class Exploratory(unittest.TestCase):
    def test_hold_by_hand(self):
        """The change tried after the locked run. The offset pauses for ten minutes after a stray reading."""
        import explore
        policy = explore.Hold()
        policy.enroll(DAY)
        for day, count in [(1, 4), (2, 3), (3, 3)] + [(d, 1) for d in range(4, 12)]:
            for k in range(count):
                feed(policy, day, k, 8)
        start = 12 * DAY
        self.assertEqual([policy.window(start + SPAN * k, raw) for k, raw in (
            (0, 70), (1, 110), (2, 70), (30, 70), (31, 70))], [76, 110, 70, 70, 76])
        self.assertEqual(policy.label(start + 700, "held", "eligible", start + 45, start + 46, 78), "no window")
        self.assertEqual(policy.label(start + 700, "free", "eligible", start + 625, start + 626, 78), "counted")


if __name__ == "__main__":
    unittest.main()
