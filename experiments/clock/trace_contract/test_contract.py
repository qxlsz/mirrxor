"""Hand-written lines and files with literal answers, the app's own trace, and simulated truth on development seeds.

Run from experiments/clock with: python3 -m unittest -v trace_contract.test_contract
"""
import collections
import copy
import importlib.util
import json
import pathlib
import random
import re
import subprocess
import sys
import tempfile
import unittest

import steady_gate as gate
from bridge.test_bridge import damage

from trace_contract import contract, evaluate, simulate, wire

HERE = pathlib.Path(__file__).resolve().parent
STEADY, SOURCE, CLOCK, CONTEXT, SPARSE, TRANSIENT = gate.ALL_STATUSES
A, B, C, D, E = (f"{c * 8}-{c * 4}-4{c * 3}-8{c * 3}-{c * 12}" for c in "abcde")
SAMPLE = ('{"number":2,"previous_sample_id":"%s","sample_id":"%s","at_unix_us":1767323045000000,"workout_mode":true,'
          '"source_provenance":"eligible","mbpm":71200}' % (C, D))
WATCH = ('{"v":2,"watch_clock_run_id":"%s","kind":"sample","sent_us":9000000,"wall_unix_us":1767323046000000,'
         '"heard":{"phone_clock_run_id":"%s","sent_us":8000000,"got_us":8100000},"sample":%s}' % (A, B, SAMPLE))
LINE = ('{"v":2,"phone_clock_run_id":"%s","sent_us":9100000,"wall_unix_us":1767323046000000,'
        '"heard":{"mac_clock_run_id":"%s","sent_us":7000000,"got_us":7100000},"relay":{"got_us":9050000,"message":%s}}' % (B, E, WATCH))
DESK = ('{"v":2,"phone_clock_run_id":"%s","sent_us":9100000,"wall_unix_us":1767323046000000,"desk":{"sample_id":"%s",'
        '"at_unix_us":1767323045000000,"workout_mode":false,"source_provenance":"unknown"}}' % (B, D))


class Lines(unittest.TestCase):
    def refused(self, name, text, why="malformed"):
        with self.assertRaisesRegex(wire.WireError, why, msg=text):
            wire.decode(name, text.encode())

    def test_hand_written_messages(self):
        for name, text in (("watch", WATCH), ("phone_line", LINE), ("phone_line", DESK),
                           ("phone_reply", '{"v":2,"phone_clock_run_id":"%s","sent_us":1}' % B),
                           ("mac_reply", '{"v":2,"mac_clock_run_id":"%s","sent_us":86399999999}' % E)):
            self.assertEqual(wire.encode(name, wire.decode(name, text.encode())).decode(), text)

    def test_an_id_is_a_random_uuid_and_nothing_else(self):
        for bad in (D.upper(), D.replace("-", ""), "{" + D + "}", D[:-1], "00000000-0000-0000-0000-000000000000",
                    "017f22e2-79b0-7cc3-98c4-dc0c0c07398f",   # version 7, holds the time it was made
                    "c232ab00-9414-11ec-b3c8-9f6bdeced846",   # version 1, holds the time and a network address
                    "1ec9414c-232a-6b00-b3c8-9f6bdeced846",   # version 6, the same in another order
                    D.replace("-8ddd", "-cddd")):              # another variant
            self.refused("watch", WATCH.replace(D, bad))
            self.refused("watch", WATCH.replace(A, bad))

    def test_only_an_eligible_reading_brings_a_bpm(self):
        for source in ("unknown", "excluded"):
            self.refused("watch", WATCH.replace("eligible", source))
            bare = WATCH.replace('eligible","mbpm":71200', source + '"')
            self.assertEqual(wire.decode("watch", bare.encode())["sample"]["source_provenance"], source)
        self.refused("watch", WATCH.replace(',"mbpm":71200', ""))
        for bad in ("Eligible", "verified", "", "eligible "):
            self.refused("watch", WATCH.replace("eligible", bad))

    def test_the_first_reading_of_a_run_names_none_before_it_and_every_other_does(self):
        first = WATCH.replace('"number":2,"previous_sample_id":"%s",' % C, '"number":1,')
        self.assertNotIn("previous_sample_id", wire.decode("watch", first.encode())["sample"])
        self.refused("watch", WATCH.replace('"number":2', '"number":1'))
        self.refused("watch", first.replace('"number":1', '"number":2'))
        self.refused("watch", first.replace('"number":1', '"number":0'))

    def test_a_desk_reading_never_claims_a_workout_or_a_watch_message(self):
        self.refused("phone_line", DESK.replace("false", "true"))
        self.refused("phone_line", DESK[:-1] + ',"relay":{"got_us":1,"message":%s}}' % WATCH)
        self.refused("phone_line", LINE[:-1] + "," + DESK[DESK.index('"desk"'):])

    def test_no_message_says_how_well_a_time_is_known(self):
        for field in ("clock_bound_ms", "clock_status", "uncertainty_ms"):
            self.refused("watch", WATCH[:-1] + ',"%s":[1,2]}' % field)
            self.refused("phone_line", LINE[:-1] + ',"%s":[1,2]}' % field)

    def test_flags_numbers_and_other_versions(self):
        for bad in ("1", "0", '"true"', "null", "True"):
            self.refused("watch", WATCH.replace("true", bad))
        for bad in ("71200.0", "true", "0", "300001", "-1", '"71200"'):
            self.refused("watch", WATCH.replace("71200", bad))
        self.refused("watch", WATCH.replace("sample\",\"sent", "check\",\"sent"))
        self.refused("watch", WATCH.replace('{"v":2', '{"v":1'), "version")
        self.refused("watch", WATCH.replace('{"v":2', '{"v":3'), "version")
        self.refused("watch", WATCH.replace("9000000", "86400000000"), "epoch")
        self.refused("watch", WATCH.replace("1767323045000000", "1767323045000"), "epoch")  # milliseconds

    def test_size_of_the_longest_messages(self):
        clock, wall = 86_399_999_999, 2_524_607_999_999_999
        message = {"v": 2, "watch_clock_run_id": A, "kind": "sample", "sent_us": clock, "wall_unix_us": wall,
                   "heard": {"phone_clock_run_id": B, "sent_us": clock, "got_us": clock},
                   "sample": {"number": 1_000_000, "previous_sample_id": C, "sample_id": D, "at_unix_us": wall, "workout_mode": False,
                              "source_provenance": "eligible", "mbpm": 300_000}}
        line = {"v": 2, "phone_clock_run_id": B, "sent_us": clock, "wall_unix_us": wall,
                "heard": {"mac_clock_run_id": E, "sent_us": clock, "got_us": clock}, "relay": {"got_us": clock, "message": message}}
        self.assertEqual((len(wire.encode("watch", message)), len(wire.encode("phone_line", line))), (485, 759))

    def test_damaged_lines_are_refused_or_mean_what_they_say(self):
        lines = [data for name in ("storm", "strap", "desk") for run in simulate.simulate(*simulate.SCENARIOS[name], 15000).macs
                 for data, _ in run.lines]
        rng, refused = random.Random(7), 0
        for _ in range(12_000):
            data = damage(rng, rng.choice(lines))
            try:
                self.assertEqual(wire.encode("phone_line", wire.decode("phone_line", data)), data)
            except wire.WireError:
                refused += 1
        self.assertGreater(refused, 10_000)

    @unittest.skipUnless(importlib.util.find_spec("cryptography"), "the live receiver needs cryptography")
    def test_the_live_receiver_refuses_a_version_2_line(self):
        sys.path.insert(0, str(HERE.parents[2] / "watch_reference"))
        import watch_relay
        for text in (LINE, DESK, WATCH):
            with self.assertRaises(ValueError):
                watch_relay._sample(text.encode() + b"\n")


def app(count, every=1):
    """An app trace with windows of 20 s, one starting each `every` seconds."""
    return {"schema_version": 1, "decoder": "Pulse v0.4", "purpose": "local only", "camera_category": "Mac webcam", "max_lag_s": 1.6,
            "windows": [{"start_s": k * every, "end_s": k * every + 20, "status": "accepted", "reasons": [], "quality": .5,
                         "camera_bpm": 71.0, "watch": None} for k in range(count)]}


def fed(script, kind=contract.Receiver, lines=None):
    receiver = kind(script.mac)
    for data, received in script.lines if lines is None else lines:
        receiver.receive(data, received)
    return receiver


def read(script, windows=7, every=20, lines=None):
    """Feed a script's lines to a receiver and make a checked trace that has been through a file."""
    trace = fed(script, lines=lines).trace(app(windows, every), [k * every for k in range(windows)], [(s, s) for s in range(400)])
    trace = json.loads(json.dumps(trace, allow_nan=False))
    contract.check(trace)
    return trace


def tags(trace):
    return [row["watch_steady_gate"]["status"] for row in trace["windows"]]


class Walks(unittest.TestCase):
    """A walk by hand. Readings at 12, 17, 22 ... in seconds of this Mac's clock."""

    def test_steady_walk(self):
        script = simulate.Script().walk(10, 160)
        trace = read(script)
        # The stretch from 25 s before a window to 35 s after must be covered, so [0, 20) and [120, 140) wait.
        self.assertEqual(tags(trace), [CONTEXT, CONTEXT, STEADY, STEADY, STEADY, STEADY, CONTEXT])
        row, sample = trace["windows"][2], trace["watch_samples"][7]
        self.assertEqual((row["watch_steady_gate"]["label_bpm"], row["watch_steady_gate"]["camera_minus_steady_bpm"]), (70.0, 1.0))
        self.assertEqual([script.made[s] for s in row["watch_readings"]["sample_ids"]], [42, 47, 52, 57])
        self.assertEqual({name: sample[name] for name in ("number", "workout_mode", "source_provenance", "bpm", "clock_status")},
                         {"number": 8, "workout_mode": True, "source_provenance": "eligible", "bpm": 70.0, "clock_status": "ok"})
        self.assertEqual(sample["previous_sample_id"], trace["watch_samples"][6]["sample_id"])
        # Measured at 47, sent at 48, read at 48.025. Half of 50 ms of round trips and over 4 ms for clocks, rounded outwards.
        self.assertEqual((sample["clock_bound_ms"], sample["received_ms"]), ([46970, 47030], 48025))
        self.assertEqual(trace["watch_lines"], {"taken": len(script.lines), "malformed": 0, "version": 0, "epoch": 0})

    def test_the_gate_answers_as_it_does_on_its_own(self):
        script = simulate.Script().walk(10, 300, lambda t: 70 + (t > 150) * 9 + t % 3)
        trace = read(script, 260, 1)
        alone = gate.annotate_comparison_trace(app(260), [
            gate.WatchSample(sum(s["clock_bound_ms"]) / 2000, s["bpm"], "workout_relay") for s in trace["watch_samples"]],
            source="workout_relay", clock=gate.ClockState("ok", .029, 0))
        self.assertEqual([row["watch_steady_gate"] for row in trace["windows"]], [row["watch_steady_gate"] for row in alone["windows"]])
        self.assertEqual(trace["watch_steady_gate_meta"], alone["watch_steady_gate_meta"])
        self.assertTrue({STEADY, TRANSIENT, CONTEXT} <= set(tags(trace)))

    def test_a_lost_reading_shows_and_leaves_the_label(self):
        script = simulate.Script().walk(10, 57)
        script.stamp(57)  # stamped at 58 and never heard of again
        trace = read(script.walk(60, 160))
        # Between 52 and 62 it could have been measured on either side of 60, so both of those windows stay open.
        # So does the last one. The reading at 142 closes it, and the one at 147 must have arrived, which it has.
        self.assertEqual([row["watch_readings"]["status"] for row in trace["windows"]],
                         ["waiting", "complete", "waiting", "waiting", "complete", "complete", "complete"])
        self.assertEqual(tags(trace)[2:4], [STEADY, STEADY])  # ten seconds without a reading are allowed
        self.assertEqual([s["number"] for s in trace["watch_samples"]][8:11], [9, 11, 12])

    def test_two_lost_readings_in_a_row_withhold_the_label(self):
        script = simulate.Script().walk(10, 57)
        script.stamp(57), script.stamp(62)
        trace = read(script.walk(65, 160))
        self.assertEqual(tags(trace)[1:5], [CONTEXT, SPARSE, SPARSE, SPARSE])  # up to 85, which the last one still sees
        self.assertIn("max_gap_exceeded", trace["windows"][2]["watch_steady_gate"]["reasons"])

    def test_a_restart_brings_new_ids_and_loses_nothing_else(self):
        script = simulate.Script().walk(10, 70)
        script.new_phone(70)
        script.new_watch(70.5)
        trace = read(script.walk(71, 190), 9)
        self.assertEqual({s["clock_status"] for s in trace["watch_samples"]}, {"ok"})
        self.assertEqual([s["number"] for s in trace["watch_samples"]], [*range(1, 13), *range(1, 25)])
        self.assertEqual(tags(trace), [CONTEXT, CONTEXT, STEADY, STEADY, STEADY, STEADY, STEADY, CONTEXT, CONTEXT])
        self.assertEqual([row["watch_readings"]["status"] for row in trace["windows"]][2:5], ["complete", "waiting", "complete"])

    def test_a_run_id_kept_across_a_restart_is_refused(self):
        script = simulate.Script().walk(10, 70)
        script.new_phone(70, script.phone)
        trace = read(script.walk(71, 190))
        self.assertEqual({s["clock_status"] for s in trace["watch_samples"]}, {"epoch"})
        self.assertEqual(set(tags(trace)), {CLOCK})
        self.assertEqual(trace["windows"][3]["watch_steady_gate"]["reasons"][0], "untimed_epoch")
        script = simulate.Script().walk(10, 70)
        script.new_watch(70.5, script.watch)  # and the app counts from one again
        trace = read(script.walk(71, 190))
        self.assertEqual({s["clock_status"] for s in trace["watch_samples"]}, {"repeated"})
        self.assertEqual(set(tags(trace)), {CLOCK})

    def test_a_watch_clock_step_costs_only_the_readings_near_it(self):
        script = simulate.Script().walk(10, 67)
        script.ahead = 40
        trace = read(script.walk(70, 190), 8)
        self.assertEqual([s["clock_status"] for s in trace["watch_samples"]].count("ok"), len(trace["watch_samples"]))
        script = simulate.Script().walk(10, 67)
        late = script.stamp(67)
        script.ahead = 40
        script.say(68, late)  # dated before the step and sent after it
        trace = read(script.walk(70, 190), 8)
        self.assertEqual([(s["number"], s["clock_status"]) for s in trace["watch_samples"] if s["clock_status"] != "ok"], [(12, "stepped")])
        self.assertEqual(tags(trace)[2:6], [STEADY] * 4)

    def test_a_mac_that_slept_before_the_trace_changes_nothing_and_one_that_sleeps_in_it_is_refused(self):
        receiver, starts = fed(simulate.Script().walk(10, 160)), [20 * k for k in range(7)]
        plain = receiver.trace(app(7, 20), starts, [(s, s) for s in range(200)])
        # Uptime lags by the 5000 s this Mac slept earlier, and the two clocks are read up to a millisecond apart.
        slept = receiver.trace(app(7, 20), [s - 5000 for s in starts], [(s - 5000, s + s % 2 * .001) for s in range(200)])
        self.assertEqual(tags(slept), tags(plain))
        for one, other in zip(plain["watch_samples"], slept["watch_samples"]):
            self.assertTrue(other["clock_bound_ms"][0] <= one["clock_bound_ms"][0] <= one["clock_bound_ms"][1] <= other["clock_bound_ms"][1])
        self.assertEqual([row["watch_readings"] for row in slept["windows"]], [row["watch_readings"] for row in plain["windows"]])
        for clocks in ([(s, s + 30 * (s > 90)) for s in range(200)], []):
            with self.assertRaisesRegex(ValueError, "slept"):
                receiver.trace(app(7, 20), starts, clocks)

    def test_rows_may_start_at_any_fraction_of_a_second(self):
        # The app rounds to a millionth, and the camera's own times are not round at all.
        receiver, rows = fed(simulate.Script().walk(10, 160)), app(100, 1)
        starts = [.1234567 + k * 1.0004999999 for k in range(100)]
        for row, start in zip(rows["windows"], starts):
            row.update(start_s=round(start - starts[0], 6), end_s=round(start - starts[0] + 20, 6))
        trace = receiver.trace(rows, starts, [(s, s) for s in range(200)])
        contract.check(trace)
        self.assertIn(STEADY, tags(trace))

    def test_rows_that_left_the_cameras_clock_are_refused(self):
        # The app places rows by the wall clock and reads it again at every Start. Here it was put 8 s forward in a pause.
        receiver, moved = fed(simulate.Script().walk(10, 160)), app(7, 20)
        for row in moved["windows"][4:]:
            row["start_s"] += 8
            row["end_s"] += 8
        with self.assertRaisesRegex(ValueError, "camera's clock"):
            receiver.trace(moved, [20 * k for k in range(7)], [(s, s) for s in range(200)])

    def test_order_of_the_lines_does_not_matter(self):
        script = simulate.Script().walk(10, 70)
        script.new_watch(75)
        script.walk(76, 190)
        shuffled = script.lines * 2
        random.Random(5).shuffle(shuffled)
        one, other = read(script), read(script, lines=shuffled)
        self.assertEqual(one.pop("watch_lines")["taken"] * 2, other.pop("watch_lines")["taken"])
        self.assertEqual(one, other)

    def test_refused_lines_are_counted_by_reason(self):
        script = simulate.Script().walk(10, 160)
        plain = read(script)
        old = '{"v":1,"phone":"bbbbbbbbbbbbbbbb","sent_us":1,"wall_unix_us":1767323046000000}'
        junk = [(b"", 1), (b"PING", 2), (old.encode(), 3), (LINE.replace("9100000", "86400000001").encode(), 4),
                (b'{"timestamp_utc":"2026-01-02T03:04:05.000Z","bpm":70}', 5)]
        trace = read(script, lines=junk + script.lines)
        self.assertEqual(trace.pop("watch_lines"), {"taken": len(script.lines), "malformed": 3, "version": 1, "epoch": 1})
        plain.pop("watch_lines")
        self.assertEqual(trace, plain)


class Identity(unittest.TestCase):
    """A reading that never arrived cannot be listed. The next one must show that it existed."""

    def repeated(self, what, counts_on=True, next_lost=False):
        """The reading at 57 is lost, and the app gives its number, its ID or both to the one at 62."""
        script = simulate.Script().walk(10, 57)
        lost = script.stamp(57)
        script.say(63, {**script.stamp(62), **{name: lost[name] for name in what if name in lost}})
        if "sample_id" in what:
            script.previous = lost["sample_id"]
        if not counts_on:
            script.number -= 1
        if next_lost:
            script.stamp(67)
        script.say(64)
        return script.walk(70 if next_lost else 65, 160)

    def windows(self, script, kind, *spans):
        return fed(script, kind).complete(spans or [(20, 40), (40, 60), (60, 80)], [(s, s) for s in range(200)])

    WHOLE = ("number", "sample_id", "previous_sample_id")

    def test_a_number_given_twice_without_counting_on_needs_the_link(self):
        script = self.repeated(("number",), counts_on=False)
        before, around, _ = self.windows(script, evaluate.NoLink)
        self.assertEqual((before["status"], around["status"], len(around["sample_ids"])), ("complete", "complete", 3))  # not 57
        self.assertEqual({window["status"] for window in self.windows(script, contract.Receiver)}, {"broken"})
        self.assertEqual({s["clock_status"] for s in read(script)["watch_samples"]}, {"repeated"})

    def test_a_whole_stamp_given_twice_needs_the_closing_rule_when_the_next_reading_is_lost_too(self):
        script = self.repeated(self.WHOLE, next_lost=True)
        self.assertEqual(self.windows(script, evaluate.NoClosing)[1], {"status": "complete", "sample_ids": script.ids(42, 47, 52)})
        self.assertEqual([window["status"] for window in self.windows(script, contract.Receiver)], ["complete", "waiting", "waiting"])
        # The case of the first scoring. The stamp is older, so the next number belongs to the reading at 57.
        script = simulate.Script().walk(10, 52)
        lost, kept = script.stamp(52), script.stamp(57)
        script.say(58, kept)
        script.say(63, {**script.stamp(62), **{name: lost[name] for name in self.WHOLE}})
        script.stamp(67)
        script.walk(70, 160)
        self.assertEqual(self.windows(script, evaluate.NoClosing, (35, 55)), [{"status": "complete", "sample_ids": script.ids(37, 42, 47)}])
        self.assertEqual(self.windows(script, contract.Receiver, (35, 55))[0]["status"], "waiting")

    def test_a_repeat_that_counts_on_is_caught_either_way(self):
        for what in (("number",), self.WHOLE):
            for kind in (evaluate.NoLink, evaluate.NoClosing, contract.Receiver):
                self.assertNotEqual(self.windows(self.repeated(what), kind)[1]["status"], "complete")

    def test_a_repeated_id_leaves_a_hole_in_the_count(self):
        script = self.repeated(("sample_id",))
        for kind in (evaluate.NoLink, contract.Receiver):
            self.assertNotEqual(self.windows(script, kind)[1]["status"], "complete")

    def test_two_readings_that_both_arrive_under_one_id(self):
        script = simulate.Script().walk(10, 57)
        first, second = script.stamp(57), script.stamp(62, 75)
        script.say(58, first)
        script.say(63, {**second, "sample_id": first["sample_id"]})
        script.previous = first["sample_id"]
        trace = read(script.walk(65, 160))
        double = next(s for s in trace["watch_samples"] if s["sample_id"] == first["sample_id"])
        self.assertEqual((double["bpm"], double["clock_bound_ms"], double["clock_status"]), (None, None, "repeated"))
        self.assertEqual(set(tags(trace)), {CLOCK})

    def test_sent_again_or_read_again_is_one_reading(self):
        script = simulate.Script().walk(10, 57)
        stamp = script.stamp(57)
        for t in (58, 61, 64):
            script.say(t, stamp)
        trace = read(script.walk(65, 160))
        self.assertEqual([s["number"] for s in trace["watch_samples"]], [*range(1, len(trace["watch_samples"]) + 1)])
        self.assertEqual(trace["watch_samples"][9]["received_ms"], 58025)

    def test_the_decisive_pairs(self):
        found = evaluate.decisive_pairs()
        self.assertEqual(found["a repeated number"], {"same_lines_without_the_link": True, "same_lines_with_it": False})
        self.assertEqual(found["a stamp given twice and not counted"], {"same_lines_with_the_link": True})
        # Quiet, lost with a link, lost without one. A reading that no line mentions fools every receiver.
        self.assertEqual(found["window_around_it"], {"contract": ["complete", "broken", "complete"], "without the link": ["complete"] * 3})


class Sources(unittest.TestCase):
    def test_a_strap_withholds_exactly_the_windows_that_see_it(self):
        script = simulate.Script().walk(10, 100)
        script.walk(100, 109, source_provenance="excluded")  # at 102 and 107
        trace = read(script.walk(110, 300), 180, 1)
        seen = [row["start_s"] for row in trace["windows"] if tags({"windows": [row]}) == [SOURCE]]
        self.assertEqual((seen[0], seen[-1], len(seen)), (47, 132, 86))  # from 102 - 55 to 107 + 25
        self.assertEqual(trace["windows"][60]["watch_steady_gate"]["reasons"], ["excluded_source"])
        self.assertEqual([s["bpm"] for s in trace["watch_samples"] if s["source_provenance"] == "excluded"], [None, None])
        # Until 42 the gate needs nothing after 97. From 43 on it misses the two readings, which it was not given.
        self.assertEqual(tags(trace)[40:47], [STEADY] * 3 + [SPARSE] * 4)
        self.assertEqual(trace["windows"][80]["watch_readings"]["status"], "complete")  # it is known, only not usable

    def test_an_unknown_source_without_a_time_may_lie_anywhere_before_it_arrived(self):
        script = simulate.Script().walk(10, 67)
        late = script.stamp(67, source_provenance="unknown")
        script.ahead = 40
        script.say(68, late)
        trace = read(script.walk(70, 300), 200, 1)
        self.assertEqual([s["clock_status"] for s in trace["watch_samples"] if s["bpm"] is None], ["stepped"])
        seen = [row["start_s"] for row in trace["windows"] if row["watch_steady_gate"]["reasons"] == ["unknown_source"]]
        self.assertEqual((seen[0], seen[-1]), (0, 93))  # it arrived at 68.025, and the gate looks back 25 s

    def test_a_strap_reading_handed_over_late_gets_no_window_a_label(self):
        # From an independent review. It was measured at 50.5. First the Watch clock steps by only 30 ms in between, then
        # the app is relaunched in between and no clock steps.
        for relaunched in (False, True):
            script = simulate.Script().walk(10, 99)
            if relaunched:
                script.new_watch(100.5)
                script.walk(101, 130)
            late = script.stamp(50.5, source_provenance="excluded")
            script.ahead = 0 if relaunched else .03
            script.say(132 if relaunched else 101, late)
            trace = read(script.walk(135 if relaunched else 104, 300), 200, 1)
            rows = trace["windows"]
            self.assertEqual({tag for row, tag in zip(rows, tags(trace)) if row["start_s"] - 25 <= 50.5 <= row["end_s"] + 35}, {SOURCE})
            self.assertNotIn("complete", {row["watch_readings"]["status"] for row in rows if row["start_s"] <= 50.5 < row["end_s"]})

    def test_a_late_reading_whose_date_the_clock_shows_again_leaves_its_window_open(self):
        # From the second scoring. Measured at 50.5 and handed over at 125, after the Watch clock went back by 72.5 s at 99.
        # Its date fits 123 as well, just after the reading before it, so it looks as if it came in order.
        class WithoutFits(contract.Receiver):
            def fits(self):
                return []

        script = simulate.Script().walk(10, 97)
        late = {name: value for name, value in script.stamp(50.5, source_provenance="excluded").items()}
        script.number, script.previous = late["number"] - 1, late["previous_sample_id"]
        script.ahead = -72.5
        script.walk(100, 124)
        late.update(number=script.number + 1, previous_sample_id=script.previous)
        script.number, script.previous = late["number"], late["sample_id"]
        script.say(125, late)
        script.walk(127, 300)
        self.assertEqual(self.around(script, WithoutFits), {"status": "complete", "sample_ids": script.ids(42, 47, 52, 57)})
        self.assertEqual(self.around(script, contract.Receiver), {"status": "unsure", "sample_ids": []})
        self.assertEqual(tags(read(script, 13))[2], SOURCE)

    @staticmethod
    def around(script, kind):
        return fed(script, kind).complete([(40, 60)], [(s, s) for s in range(320)])[0]

    def test_two_sources_with_one_date_are_two_readings(self):
        for first, second in (("excluded", "excluded"), ("eligible", "excluded"), ("excluded", "eligible"), ("unknown", "eligible")):
            script = simulate.Script().walk(10, 47)
            script.say(48, script.stamp(47, source_provenance=first))
            script.say(48.5, script.stamp(47, source_provenance=second))
            trace = read(script.walk(50, 160))
            self.assertEqual({s["clock_status"] for s in trace["watch_samples"]}, {"ok"})
            self.assertEqual((trace["windows"][2]["watch_readings"]["status"], len(trace["windows"][2]["watch_readings"]["sample_ids"])), ("complete", 5))
            self.assertEqual(trace["windows"][5]["watch_readings"]["status"], "complete")

    def test_a_desk_reading_keeps_windows_open_that_it_may_belong_to(self):
        script = simulate.Script().walk(10, 70)
        script.line(71, desk={"sample_id": script.new_id(), "at_unix_us": simulate.UNIX + 50_000_000, "workout_mode": False,
                              "source_provenance": "unknown"})
        trace = read(script.walk(72, 160))
        self.assertEqual([row["watch_readings"]["status"] for row in trace["windows"]], ["waiting", "unsure", "unsure", "unsure", *["complete"] * 3])

    def test_desk_readings_are_listed_and_never_used(self):
        script = simulate.Script()
        for t in range(5, 170, 5):  # even at the cadence of a workout
            script.line(t + 3, desk={"sample_id": script.new_id(), "at_unix_us": simulate.UNIX + t * 1_000_000, "workout_mode": False,
                                     "source_provenance": "eligible", "mbpm": 70_000})
        trace = read(script)
        self.assertEqual(set(tags(trace)), {SOURCE})
        self.assertEqual(trace["windows"][3]["watch_steady_gate"]["reasons"], ["not_a_workout"])
        self.assertEqual({(s["clock_status"], s["watch_clock_run_id"], s["number"]) for s in trace["watch_samples"]}, {("no_watch_clock", None, None)})

    def test_a_paused_workout_withholds_and_a_slow_one_is_sparse(self):
        paused = simulate.Script().walk(10, 160, workout_mode=False)
        self.assertEqual(set(tags(read(paused))), {SOURCE})
        slow = simulate.Script()
        for t in range(5, 300, 30):
            slow.say(t)
            slow.say(t + 1, slow.stamp(t))
        self.assertEqual(set(tags(read(slow, 9))[2:]), {SPARSE})


class Replays(unittest.TestCase):
    def test_lines_that_come_again_change_nothing(self):
        script = simulate.Script().walk(10, 160)
        again = [(data, received + delay * 1_000_000) for (data, received), delay in zip(script.lines, [3, 30, 100] * 99)]
        one, other = read(script), read(script, lines=script.lines + again)
        one.pop("watch_lines"), other.pop("watch_lines")
        self.assertEqual(one, other)

    def test_an_older_session_sent_to_a_new_mac_keeps_its_own_time(self):
        script = simulate.Script().walk(10, 100)
        old = script.lines
        script.new_mac(100)
        script.walk(101, 200)
        receiver = fed(script, lines=[(data, 5_000_000 + k) for k, (data, _) in enumerate(old)] + script.lines)
        for sample in receiver.samples(0):
            low, high = sample["clock_bound_ms"]
            self.assertTrue(low <= (script.made[sample["sample_id"]] - 100) * 1000 <= high, sample)
        self.assertEqual(len(receiver.samples(0)), len(script.made))

    def test_a_date_that_an_earlier_run_may_have_shown_gets_no_time(self):
        # The app is down from 70 to 80 and the Watch clock steps back 6 s then. The reading measured at 74 carries the
        # date that the clock shows again at 80, and the relaunched app hands it over at 84.
        script = simulate.Script().walk(10, 70)
        missed = script.stamp(74)
        script.new_watch(75)
        script.ahead = -6
        script.say(75.1)
        script.say(80.5)
        script.say(84, {name: value for name, value in {**missed, "number": 1}.items() if name != "previous_sample_id"})
        script.number, script.previous = 1, missed["sample_id"]
        receiver = fed(script.walk(86, 190))
        self.assertEqual([s["clock_status"] for s in receiver.samples(0) if s["sample_id"] == missed["sample_id"]], ["stepped"])
        # It may belong to a window of the run before, as far as this Mac can tell from its date.
        self.assertEqual([arrived for _, arrived in receiver.adrift(receiver.samples(0))], [84025])
        for sample in receiver.samples(0):
            if sample["clock_bound_ms"]:
                self.assertTrue(sample["clock_bound_ms"][0] <= script.made[sample["sample_id"]] * 1000 <= sample["clock_bound_ms"][1])
        plain = receiver.timer
        plain._settle()
        plain.shown = dict.fromkeys(plain.shown, 0)
        name = next(name for run, name in receiver.names.items() if run == script.watch)
        low, high = plain._measured(name, missed["at_unix_us"], *min(plain.sends[name, 1])[:2])
        self.assertAlmostEqual(low + script.watch_zero, 80, delta=.1)  # without the refusal it would be six seconds late

    def test_an_old_reading_offered_as_new_gets_no_time(self):
        script = simulate.Script().walk(10, 70)
        script.new_watch(80)
        script.say(80.1)
        script.say(81, script.stamp(67))  # from before this run of the app
        trace = read(script.walk(82, 190), 9)
        self.assertEqual([(s["number"], s["clock_status"]) for s in trace["watch_samples"] if s["clock_status"] != "ok"], [(1, "stepped")])
        # It is the reading that the earlier run sent at 68, so the windows of that run lose nothing.
        self.assertEqual([row["watch_readings"]["status"] for row in trace["windows"]][1:3], ["complete", "complete"])
        script = simulate.Script().walk(10, 70)
        script.new_watch(80)
        script.say(80.1)
        script.say(81, script.stamp(54.5))  # this one was never sent before, so [40, 60) lacks it
        trace = read(script.walk(82, 190), 9)
        self.assertEqual([row["watch_readings"]["status"] for row in trace["windows"]][1:3], ["unsure", "unsure"])


class File(unittest.TestCase):
    """The checker refuses a file that breaks an invariant, and the app's own rows survive."""

    @classmethod
    def setUpClass(cls):
        script = simulate.Script().walk(10, 100)
        script.walk(100, 104, source_provenance="excluded")
        cls.trace = read(script.walk(105, 300), 13)

    def broken(self, change, what):
        trace = copy.deepcopy(self.trace)
        change(trace)
        with self.assertRaisesRegex(ValueError, what):
            contract.check(trace)

    def test_the_app_trace_comes_back_unchanged(self):
        self.assertEqual(contract.original(self.trace), app(13, 20))

    def test_every_broken_invariant_is_noticed(self):
        sample, row = (lambda trace, i=9: trace["watch_samples"][i]), (lambda trace, i=2: trace["windows"][i])
        for change, what in (
                (lambda t: t.update(schema_version=1), "schema 2"),
                (lambda t: t.update(recorded_at="2026-12-29"), "schema 2"),
                (lambda t: t.pop("watch_lines"), "schema 2"),
                (lambda t: t.update(watch_samples=None), "schema 2"),
                (lambda t: t.update(windows=["steady"]), "fields of a row"),
                (lambda t: t["windows"].clear(), "do not follow"),
                (lambda t: row(t).update(start_s=None), "schema 2"),
                (lambda t: t["watch_lines"].update(taken=-1), "line counts"),
                (lambda t: t["watch_lines"].update(taken=0), "line counts"),
                (lambda t: t["windows"].reverse(), "order of the rows"),
                (lambda t: t["windows"].insert(3, copy.deepcopy(row(t, 2))), "order of the rows"),
                (lambda t: [r.update(start_s=r["start_s"] + 1_767_323_045, end_s=r["end_s"] + 1_767_323_045) for r in t["windows"]],
                 "order of the rows"),
                (lambda t: t.update(decoder="Pulse v0.4 2026-12-29T15:00:00Z"), "text that the app"),
                (lambda t: row(t).update(watch={"bpm": 70, "phone_clock_run_id": A}), "name that the app"),
                (lambda t: row(t).update(watch={"bpm": 70, "observed_s": 1_767_323_045.5}), "could be a date"),
                (lambda t: row(t).update(reasons=["a phone name"]), "text that the app"),
                (lambda t: row(t)["watch_readings"]["sample_ids"].pop(1), "leaves one out"),
                (lambda t: (t["watch_samples"].remove(sample(t, 7)), row(t)["watch_readings"]["sample_ids"].pop(1)), "gap in the count"),
                (lambda t: sample(t).update(at_unix_us=1), "fields of a reading"),
                (lambda t: sample(t).update(sample_id="017f22e2-79b0-7cc3-98c4-dc0c0c07398f"), "random UUID"),
                (lambda t: sample(t).update(watch_clock_run_id="walk 1"), "random UUID"),
                (lambda t: sample(t).update(sample_id=sample(t, 8)["sample_id"]), "listed twice"),
                (lambda t: sample(t).update(number=sample(t, 8)["number"]), "number given twice"),
                (lambda t: sample(t).update(previous_sample_id=sample(t, 3)["sample_id"]), "does not fit the count"),
                (lambda t: sample(t).update(received_ms=1_767_323_045_000), "not relative"),
                (lambda t: sample(t).update(clock_bound_ms=[-90_000_000, 57_000]), "not relative"),
                (lambda t: sample(t).update(source_provenance="verified"), "source or mode"),
                (lambda t: sample(t).update(workout_mode=1), "source or mode"),
                (lambda t: sample(t).update(previous_sample_id=None), "number of a reading"),
                (lambda t: sample(t).update(watch_clock_run_id=None), "desk reading"),
                (lambda t: sample(t, 18).update(bpm=70.0), "BPM"),
                (lambda t: sample(t).update(bpm=301), "BPM"),
                (lambda t: sample(t).update(clock_bound_ms=None), "how well"),
                (lambda t: sample(t).update(clock_status="probably fine"), "how well"),
                (lambda t: sample(t).update(clock_bound_ms=[57000.5, 57100]), "clock bound"),
                (lambda t: sample(t).update(received_ms=sample(t)["clock_bound_ms"][0] - 1), "clock bound"),
                (lambda t: row(t).pop("reasons"), "fields of a row"),
                (lambda t: row(t).pop("watch_steady_gate"), "fields of a row"),
                (lambda t: row(t)["watch_steady_gate"].update(status="ok"), "a label"),
                (lambda t: row(t)["watch_steady_gate"].update(provisional=False), "a label"),
                (lambda t: row(t, 0)["watch_steady_gate"].update(label_bpm=70.0), "a label"),
                (lambda t: row(t)["watch_steady_gate"].update(label_bpm=71.0), "do not follow"),
                (lambda t: sample(t).update(bpm=75.0), "do not follow"),
                (lambda t: t["watch_samples"].pop(10), "unlisted reading|gap in the count"),
                (lambda t: t["watch_samples"].pop(), "do not follow"),
                (lambda t: t["watch_steady_gate_meta"]["config"].update(bracket_max_slope_bpm_s=1.0), "do not follow"),
                (lambda t: row(t)["watch_readings"].update(status="waiting"), "readings of a window"),
                (lambda t: row(t)["watch_readings"]["sample_ids"].reverse(), "order of a window"),
                (lambda t: row(t)["watch_readings"].update(sample_ids=row(t, 3)["watch_readings"]["sample_ids"]), "outside its window")):
            self.broken(change, what)

    def test_the_file_holds_no_date_and_no_other_clock(self):
        script, text = simulate.Script().walk(10, 100), re.sub(wire.ID, "", json.dumps(self.trace))
        self.assertNotIn(script.phone, json.dumps(self.trace))
        self.assertNotIn(script.mac, json.dumps(self.trace))
        self.assertNotRegex(text, r"\b\d{12,}\b")            # no microseconds since 1970 or since a clock began
        self.assertNotRegex(text, r"20[2-4]\d-\d\d-\d\d[T ]")  # no written date
        for private in ("wall", "phone", "mac_clock", "unix"):
            self.assertNotIn(private, text)

    def test_a_restamped_row_or_an_input_is_never_changed(self):
        plain = app(7, 20)
        kept = copy.deepcopy(plain)
        fed(simulate.Script().walk(10, 160)).trace(plain, [20 * k for k in range(7)], [(s, s) for s in range(200)])
        self.assertEqual(plain, kept)

    @unittest.skipIf(sys.version_info < (3, 10), "the app needs Python 3.10")
    def test_the_apps_own_trace_at_5ba3b0e(self):
        def show(name):
            return subprocess.run(["git", "show", f"5ba3b0e:mac_app/{name}"], cwd=HERE, capture_output=True, text=True)
        files = {name: show(name) for name in ("session.py", "comparison.py")}
        if any(found.returncode for found in files.values()):
            self.skipTest("this clone lacks commit 5ba3b0e")
        with tempfile.TemporaryDirectory() as folder:
            package = pathlib.Path(folder, "app_at_5ba3b0e")
            package.mkdir()
            for name, found in {"__init__.py": None, **files}.items():
                (package / name).write_text(found.stdout if found else "")
            sys.path.insert(0, folder)
            try:
                from app_at_5ba3b0e import comparison, session
            finally:
                sys.path.remove(folder)
        start, live = 1_800_000_000.0, session.Session("Mac webcam", True)
        for k in range(130):
            live.append({"window_start": k, "window_end": k + 20, "status": "accepted" if k % 7 else "weak_peak", "bpm": 71.5,
                         "quality": .4, "green_ac": [.5, -.5] * 100}, start)
        for t in range(12, 150, 5):
            live.pair(start + t, 70, "Relay", received=start + t + 1)
        made = json.loads(comparison.snapshot(live))
        self.assertEqual((contract.CAMERAS, contract.REASONS), (comparison.CAMERAS, comparison.REASONS | {"other"}))
        trace = fed(simulate.Script().walk(10, 200)).trace(made, list(range(130)), [(s, s) for s in range(200)])
        trace = json.loads(json.dumps(trace, allow_nan=False))
        contract.check(trace)
        self.assertEqual(contract.original(trace), made)
        # Readings from 12 to 197 surround the windows that begin at 37 and later, up to the last at 129.
        self.assertEqual([k for k, tag in enumerate(tags(trace)) if tag == STEADY], [*range(37, 130)])


class Fuzzed(unittest.TestCase):
    """Random faults and losses, judged by a rule that an independent reviewer wrote apart from contract.py."""

    @staticmethod
    def betrayed(arrived):
        """Whether what arrived contradicts a faultless app. A number has one ID, and the link of the next is that ID."""
        ids, numbers = collections.defaultdict(set), collections.defaultdict(set)
        for stamp in arrived:
            for number, sample in ((stamp["number"], stamp["sample_id"]), (stamp["number"] - 1, stamp.get("previous_sample_id"))):
                if sample:
                    ids[number].add(sample)
                    numbers[sample].add(number)
        return any(len(found) > 1 for found in (*ids.values(), *numbers.values()))

    def test_no_wrong_window_where_an_arrived_line_gives_the_app_away(self):
        rng, moments, spans = random.Random(99), range(12, 100, 5), [(a, a + 20) for a in range(20, 75, 3)]
        seen = collections.Counter()
        for _ in range(500):
            script, given, arrived = simulate.Script(), [], []
            faults, losses = rng.uniform(0, .3), rng.uniform(0, .5)
            script.say(10)
            for t in moments:
                stamp = script.stamp(t)
                if given and rng.random() < faults:  # some fields of an earlier stamp, and a state that may follow or not
                    old, what = rng.choice(given[-3:]), rng.sample(self.STAMP, rng.randint(1, 3))
                    stamp.update({name: old[name] for name in what if name in old})
                    if stamp["number"] == 1:
                        stamp.pop("previous_sample_id", None)
                    else:
                        stamp.setdefault("previous_sample_id", given[-1]["sample_id"])
                    script.number = stamp["number"] if rng.random() < .5 else script.number
                    script.previous = stamp["sample_id"] if rng.random() < .7 else script.previous
                given.append(stamp)
                if rng.random() >= losses:
                    script.say(t + 1, stamp)
                    arrived.append(stamp)
                script.say(t + 2)
            betrayed = self.betrayed(arrived)
            seen["betrayed"] += betrayed
            for (a, b), window in zip(spans, fed(script).complete(spans, [(s, s) for s in range(140)])):
                if window["status"] == "complete":
                    seen["complete"] += 1
                    wrong = len(window["sample_ids"]) != sum(a <= t < b for t in moments)
                    self.assertFalse(wrong and betrayed, (a, b))  # without a line that shows it nobody could know
        self.assertGreater(min(seen["complete"], seen["betrayed"]), 100)

    STAMP = ("number", "sample_id", "previous_sample_id")


class Simulated(unittest.TestCase):
    """Development seeds. results.json covers the locked ones."""

    def test_no_broken_promise(self):
        for name in simulate.SCENARIOS:
            for seed in (15000, 15001):
                with self.subTest(name, seed=seed):
                    counts = evaluate.new_session((name, seed))[1]
                    ours = counts["contract"]
                    self.assertEqual([ours[key] for key in (
                        "wrong bounds", "from another source", "files that fail the check", "rows changed or dropped",
                        "lines not counted", "readings not listed once")], [0] * 6)
                    self.assertEqual(ours["wrong complete windows"], ours["wrong complete windows, no line mentions it"])
                    self.assertEqual(ours["labelled"] == 0, name in ("desk", "slow workout") or counts["perfect clocks"]["labelled"] == 0)
                    self.assertEqual(sum(ours["tag " + status] for status in gate.ALL_STATUSES), counts["all"]["windows"])

    def test_kept_run_ids_give_no_label(self):
        counts = evaluate.new_session(("run IDs kept across restarts", 15002))[1]
        self.assertEqual((counts["contract"]["labelled"], counts["contract"]["complete windows"]), (0, 0))
        self.assertGreater(counts["perfect clocks"]["labelled"], 0)

    def test_the_old_schedules_and_an_app_that_repeats_itself(self):
        for name in ("every", "copies", "everything"):
            counts = evaluate.old_schedule((name, 15003, None, False))[1]
            self.assertEqual((counts["contract"]["wrong complete windows"], counts["contract"]["wrong bounds"]), (0, 0))
            self.assertGreater(counts["contract"]["complete windows"], 0)
            self.assertGreater(counts["sample_id alone"]["wrong complete windows"], 0)
        for repeats, way in (("number, not counted on", "without the link"), ("both, next one lost", "without the closing rule")):
            found = [evaluate.old_schedule(("copies", seed, repeats, True))[1] for seed in range(15003, 15015)]
            self.assertEqual(sum(counts["contract"]["wrong complete windows"] for counts in found), 0)
            self.assertGreater(sum(counts[way]["wrong complete windows"] for counts in found), 0, way)

    def test_the_live_pairs_follow_the_live_rule(self):
        rng = random.Random(3)
        lines = [gate.WatchSample(t + rng.random(), 60 + t % 7) for t in range(0, 200, 5)]
        windows = [gate.WindowSpec(float(k), k + 20.0) for k in range(150)]
        rows = evaluate.app_trace(random.Random(4), [70] * 150, lines)["windows"]
        live = gate.classify_windows(windows, lines, policy=gate.POLICY_NAIVE)
        self.assertGreater(sum(row["watch"] is not None for row in rows), 20)
        for row, decision in zip(rows, live):
            if row["watch"]:
                self.assertEqual(row["watch"]["bpm"], decision.label_bpm)


class Text(unittest.TestCase):
    """What README.md shows is real."""

    def test_examples(self):
        text = (HERE / "README.md").read_text()
        line, desk, sample = (json.loads(block) for block in re.findall(r"```json\n(.*?)```", text, re.S))
        for shown in (line, desk):
            self.assertEqual(wire.decode("phone_line", wire.encode("phone_line", shown)), shown)
        self.assertEqual(list(sample), contract.SAMPLE)
        self.assertEqual({name: sample[name] for name in ("sample_id", "number", "previous_sample_id", "source_provenance", "workout_mode")},
                         {name: value for name, value in line["relay"]["message"]["sample"].items() if name not in ("at_unix_us", "mbpm")})
        for name in (*contract.WHY_UNTIMED, *contract.WINDOWS, *gate.ALL_STATUSES, *wire.SOURCES):
            self.assertIn(f"`{name}`", text)


if __name__ == "__main__":
    unittest.main()
