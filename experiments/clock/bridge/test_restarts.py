"""Hand-written restarts with literal answers, the decisive pair, and simulated truth on development seeds.

Run from experiments/clock with: python3 -m unittest -v bridge.test_restarts
"""
import collections
import math
import random
import unittest

import clockmatch

from bridge import bounds, evaluate_restarts, recover, restarts, wire
from bridge.bounds import Refused
from bridge.recover import Sent, runs

WALK, PHONE, MAC, UNIX = "aa" * 8, "bb" * 8, "cc" * 8, 1_767_323_045_000_000


def us(seconds):
    return round(seconds * 1e6)


class Link:
    """Messages fed by hand, in seconds of this Mac's clock. Delays are 20 ms on the radio and 5 ms on the LAN.

    `watch` and `phone` are the moments their clocks began, and `ahead` is how far the Watch wall clock leads.
    """

    def __init__(self):
        self.watch, self.phone, self.ahead = -20, -30, 0
        self.walk, self.phone_id, self.lines, self.mac_said, self.phone_said, self.true = WALK, PHONE, [], None, None, {}

    def send(self, t, sample=None, heard=True):
        message = {"v": 1, "walk": self.walk, "kind": "sample" if sample else "check", "sent_us": us(t - self.watch),
                   "wall_unix_us": UNIX + us(t + self.ahead)}
        if self.phone_said:
            message["heard"] = self.phone_said
        if sample:
            message["sample"] = sample
        t += .02
        line = {"v": 1, "phone": self.phone_id, "sent_us": us(t - self.phone), "wall_unix_us": UNIX + us(t)}
        if self.mac_said:
            line["heard"] = self.mac_said
        line["relay"] = {"got_us": us(t - self.phone), "message": message}
        self.lines.append((wire.encode("phone_line", line), us(t + .005)))
        self.mac_said = {"mac": MAC, "sent_us": us(t + .005), "got_us": us(t + .01 - self.phone)}
        if heard:
            self.phone_said = {"phone": self.phone_id, "sent_us": us(t - self.phone), "got_us": us(t + .02 - self.watch)}

    def read(self, number, t, handed=1, ahead=None, **options):
        """Measure at t, when the Watch wall clock led by `ahead`, and send the reading `handed` seconds later."""
        date = UNIX + us(t + (self.ahead if ahead is None else ahead))
        self.true[self.walk, number] = t
        self.send(t + handed, {"id": number, "at_unix_us": date, "mbpm": 70_000}, **options)

    def walk_on(self, numbers, start):
        """A check at `start`, then a reading every five seconds with a check after each."""
        self.send(start)
        for k, number in enumerate(numbers):
            self.read(number, start + 5 * k + 2)
            self.send(start + 5 * k + 4)
        return self

    def new_phone(self, t, name=PHONE):
        self.phone, self.phone_id, self.mac_said = t, name, None

    def new_walk(self, t, name=WALK):
        self.watch, self.walk, self.phone_said = t, name, None

    def fed(self, kind=recover.Recovery):
        return evaluate_restarts.fed(kind, MAC, self.lines)


class Runs(unittest.TestCase):
    """A clock's stamps, with the earliest and latest time each was sent."""

    @staticmethod
    def clock(began, elapsed, late=.02, early=.02):
        return [Sent(e, began + e - early, began + e + late) for e in elapsed]

    def test_one_run_stays_whole(self):
        steady = self.clock(100, range(1, 60, 5))
        self.assertEqual(runs(steady), [0] * 12)
        self.assertEqual(runs(steady[:4] + self.clock(100, [11], late=30) + steady[4:]), [0] * 13)  # a copy 30 s late
        self.assertEqual(runs(self.clock(100, [.05, .5], early=math.inf) + steady), [0] * 14)     # nothing heard yet

    def test_a_restart_is_cut_even_when_the_stamps_do_not_go_back(self):
        before = self.clock(100, [1, 6, 11])
        for after in ([.1, 5, 10], [12, 17, 22]):
            self.assertEqual(runs(before + self.clock(113, after)), [0, 0, 0, 1, 1, 1])

    def test_messages_are_cut_apart_until_something_was_heard(self):
        # The old run proved nothing, so each message could come from another run. The new run proves its start.
        old, new = self.clock(100, [50, 55], early=math.inf), self.clock(160, [.1], early=math.inf) + self.clock(160, [5, 10])
        self.assertEqual(runs(old + new), [0, 1, 2, 3, 3])

    def test_a_clock_that_stood_still_is_not_mistaken_for_a_restart(self):
        self.assertEqual(runs(self.clock(100, range(1, 60, 5)) + self.clock(120, range(61, 90, 5))), [0] * 18)


class Timed(unittest.TestCase):
    def check(self, link, stepped=()):
        """Rule 3 refuses these readings, and every other one gets a time whose bounds hold the true time."""
        found = link.fed().timings()
        self.assertEqual({key[1]: t for key, t in found.items() if isinstance(t, Refused)}, dict.fromkeys(stepped, Refused("stepped")))
        for key, timing in found.items():
            if key[1] not in stepped:
                self.assertLess(abs(timing.at - link.true[key]), timing.error, key)
        return found


class Restarts(Timed):

    def test_phone_keeps_its_id(self):
        link = Link().walk_on(range(1, 6), 30)
        link.new_phone(56)
        link.walk_on(range(6, 14), 57)
        self.assertEqual(set(link.fed(bounds.Bridge).timings().values()), {Refused("epoch")})
        self.assertEqual({t.rule for t in self.check(link).values()}, {"two-hop/3"})

    def test_mac_keeps_its_id(self):
        # This Mac began at 0. The phone's first line still quotes the clock the last Mac run had reached, 400 s.
        link = Link()
        link.mac_said = {"mac": MAC, "sent_us": us(400), "got_us": us(28)}
        link.walk_on(range(1, 8), 2)
        self.assertEqual(set(link.fed(bounds.Bridge).timings().values()), {Refused("epoch")})
        self.check(link)

    def test_walk_goes_on_after_a_crash_under_its_old_id(self):
        link = Link().walk_on(range(1, 9), 30)
        link.new_walk(72)
        link.walk_on(range(9, 20), 73)
        self.assertEqual({type(t) for t in link.fed(bounds.Bridge).timings().values()}, {Refused})
        # Nothing yet bounds the first message of a run, so a reading dated just after it could be an older one.
        self.check(link, stepped=(1, 2, 3, 4, 9, 10))
        matcher = clockmatch.Matcher()
        for second in range(140):
            matcher.mac_clocks(second, second)
        link.fed().feed(matcher)
        windows = matcher.match([(55, 65), (65, 87), (87, 113)])  # before, across and after the crash
        self.assertEqual([(w.status, [p.number for p in w.readings]) for w in windows],
                         [("ok", [6, 7]), ("waiting", []), ("ok", [12, 13, 14, 15, 16])])

    def test_a_stop_right_after_a_restart_borrows_nothing_from_the_old_run(self):
        link = Link().walk_on(range(1, 9), 30)
        link.new_walk(72)
        link.send(72.1, heard=False)
        link.read(9, 73, heard=False)
        self.check(link, stepped=(1, 2, 3, 4, 9))

    def test_a_new_id_per_run_changes_nothing(self):
        link = Link().walk_on(range(1, 6), 30)
        link.new_phone(56, "ee" * 8)
        link.walk_on(range(6, 14), 57)
        link.new_walk(100, "ff" * 8)
        link.walk_on(range(1, 6), 101)
        plain = link.fed(bounds.Bridge).timings()
        for key, timing in self.check(link).items():
            self.assertAlmostEqual(timing.at, plain[key].at, delta=.005)

    def test_a_clock_that_stands_still_is_still_refused(self):
        link = Link().walk_on(range(1, 9), 30)
        link.watch += 10  # it stopped counting for ten seconds
        link.walk_on(range(9, 17), 80)
        self.assertEqual({type(timing) for timing in link.fed().timings().values()}, {Refused})

    def test_order_of_receiving_does_not_matter(self):
        link = Link().walk_on(range(1, 6), 30)
        link.new_phone(56)
        link.walk_on(range(6, 14), 57)
        lines = link.lines * 2
        random.Random(5).shuffle(lines)
        self.assertEqual(evaluate_restarts.fed(recover.Recovery, MAC, lines).timings(), link.fed().timings())

    def test_one_id_for_two_readings_stays_a_conflict_across_a_restart(self):
        link = Link().walk_on(range(1, 9), 30)
        link.new_walk(72)
        link.walk_on(range(1, 9), 100)  # the relaunched app counts from one again
        bridge, matcher = link.fed(), clockmatch.Matcher()
        self.assertEqual((bridge.readings, bridge.timings(), len(bridge.conflicts)), ({}, {}, 8))
        for second in range(150):
            matcher.mac_clocks(second, second)
        bridge.feed(matcher)
        self.assertEqual({w.status for w in matcher.match([(35, 60), (105, 130)])}, {"broken"})


class Power(Timed):
    """Each part of the rule stops a wrong time."""

    def test_wait_and_the_decisive_pair(self):
        (first, second), apart = restarts.twins(), restarts.twins(reused=False)
        self.assertEqual(first[0], second[0])        # the same bytes when both runs of the phone share an ID
        self.assertNotEqual(apart[0][0], apart[1][0])
        self.assertNotEqual(first[1], second[1])     # held echo quotes the Mac's clock instead
        self.assertEqual({round(first[2][key] - second[2][key], 6) for key in first[2]}, {2})
        for kind in (bounds.Bridge, evaluate_restarts.NoWait):
            for (lines, _, truth), wrong in ((first, False), (second, True)):
                for key, timing in evaluate_restarts.fed(kind, MAC, lines).timings().items():
                    self.assertEqual(abs(timing.at - truth[key]) > 1, wrong)
        for lines, _, _ in (first, second):
            self.assertEqual(set(evaluate_restarts.fed(recover.Recovery, MAC, lines).timings().values()), {Refused("unanswered")})
        self.assertTrue(all(abs(timing.at - first[2][key]) < timing.error for key, timing in
                            evaluate_restarts.fed(evaluate_restarts.HeldEcho, MAC, first[1]).timings().items()))

    def test_date_check(self):
        # The app is down from 70 to 72 and the Watch clock steps back 6 s then. Reading 9 was measured at 71, so it
        # carries the date the clock shows again at 77, and the relaunched app sends it at 78.
        link = Link().walk_on(range(1, 9), 30)
        link.new_walk(72)
        link.ahead = -6
        link.send(72.1)
        link.send(75)
        link.read(9, 71, handed=7, ahead=0)
        link.walk_on(range(10, 20), 80)
        self.check(link, stepped=(1, 2, 3, 4, 9))
        timing = link.fed(evaluate_restarts.NoDates).timings()[WALK, 9]
        self.assertAlmostEqual(timing.at, 77, delta=.05)  # six seconds late

    def test_cuts(self):
        link = Link().walk_on(range(1, 6), 30)
        link.new_phone(56)
        link.walk_on(range(6, 14), 57)
        self.assertEqual(set(link.fed(evaluate_restarts.NoCuts).timings().values()), {Refused("epoch")})


class Limits(Timed):
    """What no rule here can see."""

    def test_a_reading_from_before_its_walk_after_a_step_back(self):
        # The Watch clock steps back 6 s before a new walk begins at 72. A reading from 71 looks like one from 77.
        link = Link()
        link.new_walk(72, "ff" * 8)
        link.ahead = -6
        link.send(72.1)
        link.read(1, 71, handed=8, ahead=0)
        link.walk_on(range(2, 12), 80)
        for kind in (bounds.Bridge, recover.Recovery):
            timing = link.fed(kind).timings()["ff" * 8, 1]
            self.assertAlmostEqual(timing.at, 77, delta=.05)

    def test_an_id_given_twice_is_missed_when_the_first_reading_is_lost(self):
        # The app gives ID 5 to the readings from 52 and 57. Only the second arrives, so 52 leaves no trace.
        link = Link().walk_on(range(1, 5), 30)
        link.read(5, 57)
        link.walk_on(range(7, 10), 60)
        matcher = clockmatch.Matcher()
        for second in range(100):
            matcher.mac_clocks(second, second)
        link.fed(bounds.Bridge).feed(matcher)
        self.assertEqual(matcher.match([(50, 55)]), [clockmatch.Window("ok", [])])

    def test_a_reading_dropped_before_it_is_numbered_leaves_no_gap(self):
        link = Link().walk_on(range(1, 5), 30)   # measured at 32, 37, 42 and 47
        link.read(5, 72)                         # and four more that the app dropped without giving them a number
        link.walk_on(range(6, 9), 74)
        matcher = clockmatch.Matcher()
        for second in range(100):
            matcher.mac_clocks(second, second)
        link.fed().feed(matcher)
        self.assertEqual(matcher.match([(50, 70)]), [clockmatch.Window("ok", [])])  # it looks like a quiet window


class Simulated(unittest.TestCase):
    """Development seeds. restarts.json covers the locked ones."""

    def test_no_wrong_time_or_window(self):
        for name in evaluate_restarts.SCENARIOS:
            for seed in (15000, 15001):
                with self.subTest(name, seed=seed):
                    counts = evaluate_restarts.session((name, seed, None))[2]
                    for way in ("rule 3", "held echo + 3"):
                        self.assertGreater(counts[way]["eligible"], 0)
                        self.assertEqual([counts[way][key] for key in ("wrong times", "wrong windows", "windows across a stop or restart")],
                                         [0, 0, 0], way)

    def test_an_id_changes_nothing_physical(self):
        for name in ("phone", "mac"):
            kept, fresh = (restarts.simulate((name,), (), 15002, reuse) for reuse in (True, False))
            self.assertEqual(kept.sensor, fresh.sensor)
            self.assertEqual([[us for _, us in r.lines] for r in kept.receivers], [[us for _, us in r.lines] for r in fresh.receivers])
            ids = [{wire.decode("phone_line", data)["phone"] for r in played.receivers for data, _ in r.lines} for played in (kept, fresh)]
            self.assertEqual([len(found) for found in ids], [1, 1 if name == "mac" else len(ids[1])])
            self.assertEqual(len({r.mac for r in kept.receivers}) == 1, name == "mac" or len(kept.receivers) == 1)
        self.assertGreater(len({wire.decode("phone_line", data)["phone"] for data, _ in
                                restarts.simulate(("phone",), (), 15002, False).receivers[0].lines}), 1)

    def test_held_echo_never_shows_the_phone_clock(self):
        played, phones = restarts.simulate(restarts.DEVICES, (), 15003), set()
        for receiver in played.receivers:
            phones |= {wire.decode("phone_line", data)["phone"] for data, _ in receiver.lines}
        for receiver in played.receivers:
            for data, _ in receiver.held:
                line = wire.decode("phone_line", data)
                self.assertEqual(line["phone"], receiver.mac)
                self.assertNotIn(line["relay"]["message"].get("heard", {}).get("phone"), phones)

    def test_no_simulated_round_trip_takes_the_assumed_limit(self):
        for seed in range(15004, 15010):
            for receiver in restarts.simulate(restarts.DEVICES, restarts.FAULTS, seed, reuse=False).receivers:
                for data, _ in receiver.lines:
                    line = wire.decode("phone_line", data)
                    message = line.get("relay", {}).get("message", {})
                    if message.get("heard", {}).get("phone") == line["phone"]:
                        trip = line["relay"]["got_us"] - message["heard"]["sent_us"] - (message["sent_us"] - message["heard"]["got_us"])
                        self.assertTrue(0 <= trip < 15e6)

    def test_old_simulator_and_identity(self):
        total = sum((evaluate_restarts.old_session((name, 15010))[1] for name in ("restart", "resend", "combined")), collections.Counter())
        self.assertEqual((total["rule 3 wrong times"], total["rule 3 wrong windows"], total["identity errors"]), (0, 0, 0))


if __name__ == "__main__":
    unittest.main()
