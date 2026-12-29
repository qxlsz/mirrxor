"""Run from the repository root with python3 -m unittest discover -s experiments/personal_guard.

The state machine by hand, against a slow independent model, and under abuse.
Every input is synthetic.
"""
import ast
from itertools import product
import json
from math import inf, nan
from pathlib import Path
import random
import unittest
from unittest.mock import patch

import bench
from guard import DAY, SPAN, Guard, vote
from trajectories import SCENARIOS, person, simulate

HERE = Path(__file__).resolve().parent
MORNING = 10 * 3600


class Desk:
    """Drives one guard by hand. `r` is how far the label reads above v0.4."""

    def __init__(self, guard=None):
        self.guard = guard or Guard()
        self.guard.enroll(DAY)

    def window(self, day, k=0, raw=70):
        return self.guard.window(day * DAY + MORNING + SPAN * k, raw)

    def label(self, day, k=0, bpm=70, **changes):
        start = day * DAY + MORNING + SPAN * k
        fields = dict(now=start + SPAN + 1, id="%d/%d" % (day, k), source="eligible",
                      earliest=start + 9.9, latest=start + 10.1, bpm=bpm)
        fields.update(changes)
        return self.guard.label(**fields)

    def pair(self, day, k=0, r=8, raw=70):
        self.window(day, k, raw)
        return self.label(day, k, raw + r)

    def fit(self, r=8, raws=(66, 70, 74, 70)):
        """Ten labels over days 1 to 3, so an offset of three quarters of r."""
        for day, count in ((1, 4), (2, 3), (3, 3)):
            for k in range(count):
                self.pair(day, k, r, raws[k])
        return self

    def prove(self, r=8, first=4):
        """One full vote a day. Six days are needed and the last must close, so it takes eight."""
        for day in range(first, first + 8):
            self.pair(day, 0, r)
        return self


def active(r=8):
    return Desk().fit(r).prove(r)


class Stages(unittest.TestCase):
    def test_offset_by_hand(self):
        desk = Desk()
        for day, residuals in ((1, (4, 4, 4, 9)), (2, (6, 6, 1)), (3, (8, 8, 8))):
            for k, r in enumerate(residuals):
                self.assertEqual(desk.guard.state, "collect")
                desk.pair(day, k, r, 64 + 3 * k)
        # Daily medians 4, 6 and 8, shrunk by 3 / 4. Readings ran from 64 to 73.
        self.assertEqual((desk.guard.state, desk.guard.offset), ("shadow", 4.5))
        self.assertEqual((desk.guard.low, desk.guard.high), (59, 78))
        self.assertEqual(desk.guard.fit, [])

    def test_ten_labels_wait_for_a_third_day(self):
        desk = Desk()
        for day in (1, 2):
            for k in range(9):
                desk.pair(day, k)
        self.assertEqual(desk.guard.state, "collect")
        desk.pair(3)
        self.assertEqual(desk.guard.state, "shadow")

    def test_large_and_small_offsets(self):
        self.assertEqual(Desk().fit(14).guard.offset, 10)
        self.assertEqual(Desk().fit(-14).guard.offset, -10)
        guard = Desk().fit(2.5).guard       # 1.875 BPM after shrinking
        self.assertEqual((guard.state, guard.reason), ("frozen", "nothing to correct"))

    def test_shadow_changes_nothing_and_six_good_days_end_it(self):
        desk = Desk().fit()
        for day in range(4, 11):
            self.assertEqual(desk.window(day, 0), 70)
            desk.label(day, 0, 78)
            self.assertEqual(desk.window(day, 1), 70)
            self.assertEqual(desk.guard.state, "shadow")
        # 1.75 to the sixth is 28.7. Days 4 to 9 are closed once no label for day 9 can arrive.
        desk.window(11, 0)
        self.assertEqual(desk.guard.state, "shadow")
        desk.label(11, 0, 78)
        self.assertTrue(desk.guard.live)
        self.assertEqual(desk.window(11, 1), 76)
        self.assertEqual(desk.window(11, 2, None), None)

    def test_the_rest_of_the_fitted_day_is_no_evidence(self):
        desk = Desk().fit()
        self.assertEqual(desk.pair(3, 5), "no window")
        self.assertEqual(desk.pair(4, 5), "counted")

    def test_many_labels_on_one_day_are_one_bet(self):
        desk = Desk().fit()
        for k in range(100):
            desk.pair(4, k)
        desk.pair(6)
        self.assertEqual(desk.guard.state, "shadow")
        self.assertEqual([len(v) for v in desk.guard.days.values()], [100, 1])

    def test_an_offset_that_does_not_help_is_never_shown(self):
        for r in (3, 0, -8):        # halfway to an offset of 6, then none, then reversed
            desk = Desk().fit()
            for day in range(4, 60):
                desk.pair(day, 0, r)
            self.assertNotEqual(desk.guard.state, "active", r)

    def test_vote(self):
        self.assertEqual([vote(4, 80, bpm) for bpm in (84, 82, 81, 80, 76, 200)], [1, 0, -.5, -1, -1, 1])
        self.assertEqual([vote(-4, 80, bpm) for bpm in (76, 78, 80, 84)], [1, 0, -1, -1])

    def test_a_useless_offset_passes_at_most_one_time_in_twenty(self):
        """Exact chance that fair coin days ever multiply the stake by 20."""
        alive, passed = {(0, 0): 1.0}, 0.0
        for _ in range(400):
            after = {}
            for (won, lost), p in alive.items():
                for state in ((won + 1, lost), (won, lost + 1)):
                    if 1.75 ** state[0] * .25 ** state[1] >= Guard.BAR:
                        passed += p / 2
                    elif 1.75 ** state[0] * .25 ** state[1] > 1e-9:
                        after[state] = after.get(state, 0) + p / 2
            alive = after
        self.assertLess(passed, .05)
        self.assertGreater(passed, .02)


class Alarm(unittest.TestCase):
    def until_frozen(self, r, bad, limit=40):
        desk = active(r)
        self.assertTrue(desk.guard.live)
        for n in range(1, limit):
            desk.pair(12, n, bad)
            if not desk.guard.live:
                self.assertEqual((desk.guard.state, desk.guard.reason), ("frozen", "labels turned"))
                return n
        return None

    def test_labels_needed_by_hand(self):
        # An offset of 6 carries the most evidence allowed, 1.25 a label, so four pass 4.
        self.assertEqual(self.until_frozen(8, 0), 4)
        self.assertEqual(self.until_frozen(8, -9), 4)
        # An offset of 3 carries 9 / 12.5 = 0.72, so the sixth label passes 4.
        self.assertEqual(self.until_frozen(4, 0), 6)
        # Labels halfway say nothing.
        self.assertIsNone(self.until_frozen(8, 3))

    def test_good_labels_undo_bad_ones_but_store_no_credit(self):
        desk = active()
        for k, r in enumerate((8, 8, 8, 0, 0, 0, 8, 0)):
            desk.pair(12, k, r)
        self.assertEqual((desk.guard.state, desk.guard.against), ("active", 3.75))
        desk.pair(12, 9, 0)
        self.assertEqual(desk.guard.state, "frozen")

    def test_the_alarm_also_ends_the_shadow_stage(self):
        desk = Desk().fit()
        for k in range(4):
            desk.pair(4, k, 0)
        self.assertEqual((desk.guard.state, desk.guard.reason), ("frozen", "labels turned"))

    def test_frozen_is_final_and_shows_the_same_object(self):
        desk = active()
        for k in range(4):
            desk.pair(12, k, 0)
        self.assertEqual(vars(desk.guard), vars(self.blank("labels turned")))
        for day in range(13, 40):
            for raw in (70, 70.5, None, 178.25):
                self.assertIs(desk.window(day, 0, raw), raw)
            self.assertEqual(desk.label(day, 0, 78), "frozen")
        with self.assertRaises(ValueError):
            desk.guard.enroll(41 * DAY)

    @staticmethod
    def blank(reason):
        guard = Guard()
        guard._freeze(reason)
        return guard

    def test_camera_and_watch_far_apart(self):
        for misses, frozen in (((1, 1, 1, 0, 0, 0, 1), False), ((1, 1, 0, 1, 0, 1), True), ((1, 1, 1, 1), True)):
            desk = active()
            for k, miss in enumerate(misses):
                said = desk.pair(12, k, 30 if miss else 8)
                self.assertEqual(said, "mismatch" if miss else "counted")
            self.assertEqual(desk.guard.reason == "mismatch", frozen, misses)

    def test_a_far_label_is_neither_fitted_nor_a_vote(self):
        desk = Desk()
        self.assertEqual(desk.pair(1, 0, 15.5), "mismatch")
        self.assertEqual((desk.guard.fit, desk.guard.misses), ([], []))
        desk = active()
        desk.pair(12, 0, -16)
        self.assertEqual(desk.guard.against, 0)


class Limits(unittest.TestCase):
    def test_offset_applies_only_near_the_fitted_readings(self):
        desk = active()     # fitted on 66 to 74
        shown = [desk.window(12, k, raw) for k, raw in enumerate((60, 61, 79, 80, 140))]
        self.assertEqual(shown, [60, 67, 85, 80, 140])
        before = dict(vars(desk.guard), ids=None, windows=None, now=None)
        self.assertEqual(desk.label(12, 4, 100), "outside")
        self.assertEqual(dict(vars(desk.guard), ids=None, windows=None, now=None), before)

    def test_shown_rates_stay_in_the_decoder_range(self):
        for r, raw, shown in ((12, 175, 180), (-12, 45, 42)):
            desk = Desk().fit(r, (raw, raw, raw, raw))
            for day in range(4, 12):
                desk.pair(day, 0, r, raw)
            self.assertEqual(desk.window(12, 0, raw), shown)

    def test_no_label_for_three_days_returns_to_shadow(self):
        desk = active()
        last = 11 * DAY + MORNING + 9.9
        self.assertEqual(desk.window(14, 0), 70)    # ends more than three days later
        self.assertEqual((desk.guard.state, desk.guard.days, desk.guard.against), ("shadow", {}, 0))
        desk = active()
        start = last + 3 * DAY - 29.9
        self.assertEqual(start % SPAN, 0)
        self.assertEqual(desk.guard.window(start, 70), 76)
        self.assertEqual(desk.guard.window(start + SPAN, 70), 70)
        # The same offset has to prove itself again from nothing.
        for day in range(15, 22):
            desk.pair(day)
            self.assertEqual(desk.guard.state, "shadow")
        desk.pair(22)
        self.assertTrue(desk.guard.live)
        self.assertEqual(desk.guard.offset, 6)

    def test_labels_that_do_not_count_do_not_renew_the_lease(self):
        desk = active()
        for day in (12, 13, 14):
            desk.window(day)
            desk.label(day, source="unknown")
        self.assertEqual(desk.guard.state, "shadow")


class Refusals(unittest.TestCase):
    def test_each_reason_by_hand(self):
        start = DAY + MORNING
        for reason, changes in {
            "no id": dict(id=None), "source": dict(source="unknown"), "range": dict(bpm=212),
            "malformed": dict(bpm=nan), "time": dict(earliest=start - 1),
        }.items():
            desk = Desk()
            desk.window(1)
            self.assertEqual(desk.label(1, **changes), reason)
            self.assertEqual(desk.guard.fit, [])
        for changes in (dict(id=""), dict(id=7), dict(id=["a"])):
            self.assertEqual(self.fresh().label(1, **changes), "no id")
        for source in ("excluded", "Eligible", "", None, True):
            self.assertEqual(self.fresh().label(1, source=source), "source")
        for bpm in (29.9, 210.1, -70):
            self.assertEqual(self.fresh().label(1, bpm=bpm), "range")
        for field, values in dict(bpm=(None, inf, "72", True), now=(None, nan), earliest=(-inf, "x"),
                                  latest=(inf, None)).items():
            for value in values:
                self.assertEqual(self.fresh().label(1, **{field: value}), "malformed")

    @staticmethod
    def fresh():
        desk = Desk()
        desk.window(1)
        return desk

    def test_a_label_must_fit_one_window(self):
        start = DAY + MORNING
        for earliest, latest, said in (
                (start, start, "counted"), (start, start + 19.99, "counted"), (start + 5, start + 20, "time"),
                (start - .01, start + 5, "time"), (start + 6, start + 5, "time"),
                (start - 20, start - 1, "no window"), (start + 15, start + 30, "time")):
            self.assertEqual(self.fresh().label(1, earliest=earliest, latest=latest), said, (earliest, latest))

    def test_too_late_too_early_and_from_the_future(self):
        start = DAY + MORNING
        self.assertEqual(self.fresh().label(1, now=start + 9.9 + DAY), "counted")
        self.assertEqual(self.fresh().label(1, now=start + 10 + DAY), "time")
        self.assertEqual(self.fresh().label(1, now=start + 5), "time")
        desk = self.fresh()
        self.assertEqual(desk.label(1, now=start + 25, latest=start + 26), "time")
        self.assertEqual(desk.guard.fit, [])

    def test_nothing_from_before_enrolment(self):
        guard = Guard()
        guard.window(DAY, 70)
        guard.enroll(DAY + 30)
        guard.window(DAY + 20, 70)              # began before consent
        self.assertEqual(guard.windows, {})
        guard.window(DAY + 40, 70)
        self.assertEqual(guard.label(DAY + 61, "a", "eligible", DAY + 25, DAY + 26, 70), "time")
        self.assertEqual(guard.label(DAY + 61, "b", "eligible", DAY + 45, DAY + 46, 70), "counted")

    def test_one_measurement_counts_once(self):
        desk = self.fresh()
        self.assertEqual(desk.label(1, bpm=78), "counted")
        desk.window(1, 5)
        for bpm in (78, 78.4):                  # the same value again, or one cut to whole BPM
            self.assertEqual(desk.label(1, 5, bpm, id="1/0"), "copy")
        self.assertEqual(desk.label(1, 0, 78, id="another", now=DAY + MORNING + 200), "no window")
        self.assertEqual(len(desk.guard.fit), 1)

    def test_a_refused_measurement_stays_refused(self):
        desk = self.fresh()
        self.assertEqual(desk.label(1, source="unknown"), "source")
        self.assertEqual(desk.label(1), "copy")
        self.assertEqual(desk.label(1, bpm=95), "copy")
        self.assertEqual(desk.guard.state, "collect")

    def test_two_values_for_one_counted_measurement_freeze(self):
        for desk in (self.fresh(), Desk().fit(), active()):
            day = 12
            desk.pair(day)
            desk.window(day, 1)
            self.assertEqual(desk.label(day, 1, 95, id="12/0"), "conflict")
            self.assertEqual((desk.guard.state, desk.guard.reason), ("frozen", "conflict"))

    def test_windows_out_of_order_or_off_the_grid(self):
        desk = self.fresh()
        for start, raw in ((DAY + MORNING, 90), (DAY, 90), (DAY + MORNING + 7, 90), ("x", 90), (nan, 90), (None, 90),
                           (DAY + MORNING + 40, "72"), (DAY + MORNING + 60, True)):
            self.assertIs(desk.guard.window(start, raw), raw)
        self.assertEqual(list(desk.guard.windows.values()), [70])

    def test_readings_are_kept_for_a_day(self):
        desk = Desk()
        for day in (1, 2, 3):
            for k in range(50):
                desk.window(day, k)
        self.assertLessEqual(len(desk.guard.windows), 100)
        self.assertEqual(desk.label(1, now=3 * DAY + MORNING + 2000), "time")

    def test_todays_watch_lines_teach_it_nothing(self):
        """The current app has a time and a BPM for each label. No ID, source or bounds reach the Mac."""
        for index in range(20):
            guard = Guard()
            guard.enroll(DAY)
            for event in simulate(person(7, index), "clean"):
                if event.kind == "window":
                    self.assertIs(guard.window(*event.data), event.data[1])
                else:
                    now, _, _, earliest, latest, bpm = event.data
                    self.assertEqual(guard.label(now, None, "unknown", earliest, latest, bpm), "no id")
            self.assertEqual((guard.state, guard.fit, guard.ids), ("collect", [], {}))


class Erasing(unittest.TestCase):
    def stages(self):
        frozen = active()
        for k in range(4):
            frozen.pair(12, k, 0)
        lapsed = active()
        lapsed.window(20)
        return dict(off=None, collect=Refusals.fresh(), shadow=Desk().fit(), active=active(), frozen=frozen,
                    lapsed=lapsed)

    def test_erase_leaves_an_unused_guard(self):
        for name, desk in self.stages().items():
            guard = desk.guard if desk else Guard()
            guard.erase()
            self.assertEqual(vars(guard), vars(Guard()), name)
            self.assertEqual(guard.dump(), Guard().dump(), name)
            raw = 70.5
            self.assertIs(guard.window(30 * DAY, raw), raw)
            self.assertEqual(guard.label(30 * DAY, "x", "eligible", 30 * DAY, 30 * DAY, 70), "off")

    def test_no_old_value_survives_in_the_dump(self):
        desk = Desk().fit(8.125, (66.0625, 70, 74.0625, 70))
        desk.pair(4, 0, 8.125, 71.0625)
        traces = ("4/0", "6.09375", "8.125", "61.0625")     # an ID, the offset, a label and the lowest reading less 5
        self.assertEqual([trace in desk.guard.dump() for trace in traces], [True, True, True, True])
        desk.guard.erase()
        desk.guard.enroll(5 * DAY)
        self.assertEqual([trace in desk.guard.dump()[64:] for trace in traces], [False] * 4)

    def test_after_a_reset_it_behaves_like_a_new_guard(self):
        for index, scenario in enumerate(SCENARIOS):
            events = simulate(person(7, index), scenario)
            for cut in (3, 9, 20, 33):
                used, new = Guard(), Guard()
                used.enroll(DAY)
                for e in events:
                    if e.time < cut * DAY:
                        getattr(used, e.kind)(*e.data)
                used.erase()
                used.enroll(cut * DAY)
                new.enroll(cut * DAY)
                for e in events:
                    if e.time >= cut * DAY:
                        self.assertEqual(getattr(used, e.kind)(*e.data), getattr(new, e.kind)(*e.data))
                self.assertEqual(vars(used), vars(new))

    def test_erased_labels_cannot_come_back(self):
        """Erasing forgets the IDs, so old labels are refused by their time instead."""
        events = [e for e in simulate(person(7, 1), "clean") if e.time < 20 * DAY]
        guard = Guard()
        guard.enroll(20 * DAY)
        for e in events:
            if e.kind == "label":
                now, *rest = e.data
                self.assertEqual(guard.label(20 * DAY + 1, *rest), "time" if rest[1] == "eligible" else "source")
        self.assertEqual(guard.fit, [])


class Restarting(unittest.TestCase):
    def test_a_restart_after_every_event_changes_nothing(self):
        stages = set()
        for index in range(26):
            events = simulate(person(7, index), list(SCENARIOS)[index % 13])
            steady, restarted = Guard(), Guard()
            steady.enroll(DAY)
            restarted.enroll(DAY)
            for e in events:
                restarted = Guard.load(restarted.dump())
                self.assertEqual(getattr(steady, e.kind)(*e.data), getattr(restarted, e.kind)(*e.data))
                stages.add(steady.state)
            self.assertEqual(vars(steady), vars(restarted))
        self.assertEqual(stages, {"collect", "shadow", "active", "frozen"})

    def test_a_damaged_dump_gives_a_guard_that_is_off(self):
        text = active().guard.dump()
        self.assertTrue(Guard.load(text).live)
        rng = random.Random(7)
        damaged = [text[:n] for n in (0, 1, 63, 64, 65, len(text) - 1)] + [text + " ", "", None, 5, b"x", text.encode()]
        for _ in range(500):
            at = int(len(text) * rng.random())
            damaged.append(text[:at] + chr((ord(text[at]) - 32 + 1 + int(93 * rng.random())) % 95 + 32) + text[at + 1:])
        for bad in damaged:
            guard = Guard.load(bad)
            self.assertEqual(vars(guard), vars(Guard()))
            self.assertEqual(guard.window(12 * DAY, 70), 70)

    def test_a_dump_for_another_decoder_is_refused(self):
        with patch("guard.SCHEMA", "personal-guard/1 for pulse v0.5"):
            text = active().guard.dump()
        self.assertEqual(Guard.load(text).state, "off")


class Slow:
    """The guard's rules, worked out again from the whole history at every question.

    Written separately from guard.py, with nothing carried from one event to the next.
    """

    def __init__(self, enrolled):
        self.enrolled, self.windows, self.labels = enrolled, [], []

    def story(self, now):
        """Replay the accepted history up to now. Returns stage, offset, bounds and the time evidence starts."""
        fit, evidence = [], []
        stage, offset, low, high, open_from = "collect", None, None, None, self.enrolled
        votes, misses, fresh = [], [], None
        for at, day, raw, bpm, when, near in self.labels + [(now, None, None, None, None, None)]:
            if stage == "active":
                # Time runs on between labels, and every window or label is a moment to notice it.
                moments = [end for _, end, _ in self.windows if fresh + 3 * DAY < end <= at] + [at]
                late = [m for m in moments if m - fresh > 3 * DAY]
                if late:
                    stage, votes, misses, evidence = "shadow", [], [], []
                    open_from = min(late) // DAY * DAY, min(late)
            if day is None:
                break
            if stage == "collect":
                if near:
                    fit.append((day, raw, bpm))
                    fresh = max(fresh or 0, when)
                by = {}
                for d, a, b in fit:
                    by.setdefault(d, []).append(b - a)
                if len(fit) >= 10 and len(by) >= 3:
                    middles = []
                    for values in by.values():
                        values.sort()
                        n = len(values)
                        middles.append((values[(n - 1) // 2] + values[n // 2]) / 2)
                    offset = sum(middles) / len(by) * len(by) / (len(by) + 1)
                    if abs(offset) < 2 - 1e-12:
                        return "frozen", None, None, None, None
                    offset = max(-10, min(10, offset))
                    low, high = min(a for _, a, _ in fit) - 5, max(a for _, a, _ in fit) + 5
                    stage, open_from = "shadow", ((at // DAY + 1) * DAY, at)
                continue
            misses.append(not near)
            if sum(misses[-6:]) >= 4:
                return "frozen", None, None, None, None
            if not near:
                continue
            fresh = max(fresh, when)
            gain = (abs(raw - bpm) - abs(raw + offset - bpm)) / abs(offset)
            votes.append(gain)
            total = worst = 0.0
            for v in reversed(votes):               # a CUSUM is the largest sum over the latest n votes, for any n
                total -= v
                if total > worst:
                    worst = total
            if worst * min(1.25, offset * offset / 12.5) >= 4 - 1e-9:
                return "frozen", None, None, None, None
            if stage == "shadow":
                evidence.append((day, gain))
                stake = 1.0
                for d in {d for d, _ in evidence}:
                    if at >= (d + 2) * DAY:
                        mine = [g for e, g in evidence if e == d]
                        stake *= 1 + .75 * sum(mine) / len(mine)
                if stake >= 20 * (1 - 1e-12):
                    stage = "active"
        return stage, offset, low, high, open_from

    def window(self, start, raw):
        """What should be shown, and the stage behind it."""
        stage, offset, low, high, _ = self.story(start + SPAN)
        self.windows.append((start, start + SPAN, raw))
        if raw is not None and stage == "active" and low <= raw <= high:
            return min(180, max(42, raw + offset)), stage
        return raw, stage


class SlowModel:
    def compare(self, people):
        stages, corrected = set(), 0
        for index in people:
            events = simulate(person(11, index), list(SCENARIOS)[index % 13])
            guard, slow = Guard(), Slow(DAY)
            guard.enroll(DAY)
            for e in events:
                if e.kind == "window":
                    shown = guard.window(*e.data)
                    want, stage = slow.window(*e.data)
                    if shown is None:
                        self.assertIsNone(want)
                    else:
                        self.assertAlmostEqual(shown, want, places=9)
                        corrected += shown != e.data[1]
                else:
                    now, id, source, earliest, latest, bpm = e.data
                    said = guard.label(*e.data)
                    if said in ("counted", "mismatch"):
                        raw = next(r for s, _, r in slow.windows if s <= earliest < s + SPAN)
                        slow.labels.append((now, int(earliest // DAY), raw, bpm, earliest, said == "counted"))
                    stage = slow.story(e.time)[0]
                stages.add(guard.state)
                self.assertEqual(guard.state, stage)
        self.assertEqual(stages, {"collect", "shadow", "active", "frozen"})
        self.assertGreater(corrected, 50)


class SlowModelA(SlowModel, unittest.TestCase):
    def test_first_scenarios(self):
        self.compare(range(7))


class SlowModelB(SlowModel, unittest.TestCase):
    def test_other_scenarios(self):
        self.compare(range(7, 13))


class SlowModelC(SlowModel, unittest.TestCase):
    def test_other_people_in_the_first_scenarios(self):
        self.compare(range(13, 20))


class SlowModelD(SlowModel, unittest.TestCase):
    def test_other_people_in_the_other_scenarios(self):
        self.compare(range(20, 26))


class Abuse(unittest.TestCase):
    def test_no_promise_breaks_under_abuse(self):
        broken, seen = bench.invariants((7, 0, 60))
        self.assertEqual(sum(broken.values()), 0, broken)
        for what in ("corrected", "resets", "label counted", "label copy", "label source", "label time", "label no id",
                     "label malformed", "label range", "label no window", "label outside", "label mismatch",
                     "label conflict", "label frozen"):
            self.assertGreater(seen[what], 0, what)


class PlantedDefects(unittest.TestCase):
    def test_the_abuse_finds_them(self):
        """Each defect breaks the promise it should. The check is worth nothing if it cannot fail."""
        class KeepsOffset(Guard):
            def erase(self):
                offset = self.offset
                super().erase()
                self.offset = offset

        class Reuses(Guard):
            def _admit(self, now, id, source, earliest, latest, bpm):
                self.ids.pop(id if isinstance(id, str) else None, None)
                return super()._admit(now, id, source, earliest, latest, bpm)

        class LabelsTwice(Guard):
            def _admit(self, *event):
                keep = dict(self.windows)
                raw = super()._admit(*event)
                self.windows = keep if self.state == "collect" else self.windows
                return raw

        class ShowsShadow(Guard):
            live = property(lambda self: self.state in ("shadow", "active"))

        class Unfreezes(Guard):
            def window(self, start, raw):
                if self.state == "frozen":
                    self.erase()
                    self.enroll(start)
                return super().window(start, raw)

        class NoCap(Guard):
            CAP = 14

        class Trusts(Guard):
            def label(self, now, id, source, *rest):
                return super().label(now, id, "eligible", *rest)

        class Leaks(Guard):
            def label(self, *event):
                said = super().label(*event)
                if said == "source" and self.state == "active":
                    self.offset += .25
                return said

        class Forgets(Guard):
            def dump(self):
                against, self.against = self.against, 0.0
                text = super().dump()
                self.against = against
                return text

        # The locked run has 4,000 streams. The rarest defect here, an offset over 10 BPM, shows in about 1 of 150.
        for defect, promise, streams in (
                (KeepsOffset, "erase", (0, 10)), (Reuses, "measurement reused", (0, 10)),
                (LabelsTwice, "window reused", (0, 20)), (ShowsShadow, "not active", (0, 10)),
                (Unfreezes, "left frozen", (0, 10)), (Trusts, "not eligible", (0, 10)),
                (Leaks, "refused label", (5, 15)), (Forgets, "restart", (20, 30)), (NoCap, "size", (260, 275))):
            with patch.object(bench, "Guard", defect):
                broken, _ = bench.invariants((7, *streams))
            self.assertGreater(broken[promise], 0, defect.__name__)


class ShortStories(unittest.TestCase):
    def test_every_story_of_six_events(self):
        """All 46,656 sequences of six events from an active guard, one of them silence and one a reset."""
        base = active().guard.dump()
        events = ("good", "bad", "copy", "far", "silence", "reset")
        ends = {}
        for story in product(events, repeat=6):
            guard = Guard.load(base)
            day, k, frozen = 12, 0, False
            for event in story:
                start = day * DAY + MORNING + SPAN * k
                k += 1
                if event == "silence":
                    day, k = day + 4, 0
                    continue
                if event == "reset":
                    guard.erase()
                    guard.enroll(start)
                    frozen = False
                shown = guard.window(start, 70)
                self.assertEqual(shown, 76 if guard.state == "active" else 70)
                self.assertFalse(frozen and guard.state != "frozen")
                if event in ("good", "bad", "far"):
                    bpm = dict(good=78, bad=70, far=100)[event]
                    guard.label(start + 21, "%d" % start, "eligible", start + 9, start + 11, bpm)
                elif event == "copy":
                    guard.label(start + 21, "11/0", "eligible", start + 9, start + 11, 78)
                frozen = guard.state == "frozen"
            ends[guard.state] = ends.get(guard.state, 0) + 1
            if "reset" in story:
                self.assertNotEqual(guard.state, "active")      # nothing can be proven again that fast
        self.assertEqual(set(ends), {"active", "shadow", "collect", "frozen"})
        self.assertEqual(sum(ends.values()), 6 ** 6)


class Isolation(unittest.TestCase):
    def imports(self, name):
        tree = ast.parse((HERE / name).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                yield from (a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                yield node.module.split(".")[0]

    def test_the_guard_can_reach_nothing(self):
        self.assertEqual(set(self.imports("guard.py")), {"hashlib", "json", "math", "statistics"})
        calls = {n.func.id for n in ast.walk(ast.parse((HERE / "guard.py").read_text()))
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        self.assertFalse(calls & {"open", "exec", "eval", "__import__", "input", "print"})

    def test_no_file_here_imports_a_network_camera_or_package(self):
        own = {"guard", "rivals", "trajectories", "bench", "report", "arm", "lengths", "explore", "drift", "arms",
               "calibration"}
        allowed = {"argparse", "ast", "collections", "concurrent", "functools", "hashlib", "io", "itertools", "json",
                   "math", "os", "pathlib", "random", "re", "statistics", "subprocess", "sys", "tempfile", "types",
                   "typing", "unittest"}
        for path in HERE.glob("*.py"):
            self.assertLessEqual(set(self.imports(path.name)), own | allowed, path.name)


if __name__ == "__main__":
    unittest.main()
