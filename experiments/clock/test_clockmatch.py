"""Hand-written cases with literal answers, simulated truth and a live local socket.

Run with: python3 -m unittest -v (standard library only, a few seconds)
"""
import math
import random
import time
import unittest

import clockmatch
import loopback
import matchers
import synthetic

WALL = 1767323045.0
WINDOWS = [(1030, 1060), (1060, 1090), (1090, 1120)]


class Session:
    """A matcher fed by hand.

    At second t the Mac reads uptime 1000 + t and continuous time 5000 + t, and the Watch
    reads elapsed t and wall WALL + t. Reading n is measured at second 10n + 15, so the
    three windows hold readings 2-4, 5-7 and 8-10.
    """

    def __init__(self, asleep=(0, 0), seconds=131):
        self.matcher = clockmatch.Matcher()
        self.asleep = asleep
        for t in range(seconds):
            if not asleep[0] < t < asleep[1]:
                self.matcher.mac_clocks(1000 + t - self.slept(t), 5000 + t)
        self.open()

    def slept(self, t):
        return max(0, min(t, self.asleep[1]) - self.asleep[0])

    def open(self, run="a", zero=0, wall=0):
        self.matcher.watch_clocks(run, 0, WALL + zero + wall)

    def ping(self, t, run="a", zero=0, up=.05, down=.05):
        self.matcher.to_mac(run, t - zero, 5000 + t + up)
        self.matcher.to_watch(run, 5000 + t + up, t - zero + up + down)

    def read(self, number, t=None, run="a", zero=0, handed=1, arrives=.05, wall=0, wall_later=None,
             bpm=None):
        """Measure at t. `wall` is the Watch clock error then, `wall_later` when handed over."""
        t = 10 * number + 15 if t is None else t
        later = wall if wall_later is None else wall_later
        self.matcher.reading(run, number, WALL + t + wall, bpm or 60 + number,
                             WALL + t + handed + later, t + handed - zero,
                             5000 + t + handed + arrives)

    def result(self, windows=WINDOWS):
        return [(w.status, [p.number for p in w.readings]) for w in self.matcher.match(windows)]


EXPECTED = [("ok", [2, 3, 4]), ("ok", [5, 6, 7]), ("ok", [8, 9, 10])]


class HandWritten(unittest.TestCase):
    def filled(self, numbers=range(1, 12), **options):
        session = Session(**options)
        session.ping(20)
        for number in numbers:
            session.read(number)
        return session

    def test_steady(self):
        self.assertEqual(self.filled().result(), EXPECTED)

    def test_reading_on_an_edge_is_refused_not_guessed(self):
        for t, expected in ((59.8, [("ok", [2, 3, 4, 5]), ("ok", [6, 7])]),
                            (60.0, [("unsure", []), ("unsure", [])]),
                            (60.2, [("ok", [2, 3, 4]), ("ok", [5, 6, 7])])):
            session = self.filled([1, 2, 3, 4])
            session.read(5, t=t)
            for number in range(6, 12):
                session.read(number)
            self.assertEqual(session.result()[:2], expected, t)

    def test_watch_clock_steps(self):
        for size in (-3600, -30, -1.5, 1.5, 30, 3600):
            with self.subTest("between readings", size=size):
                session = self.filled([1, 2, 3, 4])
                for number in range(5, 12):
                    session.read(number, wall=size)
                self.assertEqual(session.result(), EXPECTED)
            with self.subTest("between measurement and hand-over", size=size):
                session = self.filled([1, 2, 3, 4])
                session.read(5, wall=0, wall_later=size)
                for number in range(6, 12):
                    session.read(number, wall=size)
                self.assertEqual(session.result(), EXPECTED)

    def test_two_readings_handed_over_together_after_a_step(self):
        # Dated 61 and 59. Only reading order shows that the second was measured at 71.
        session = self.filled([1, 2, 3, 4])
        session.read(5, t=61, handed=11, wall_later=-12)
        session.read(6, t=71, handed=1.001, wall=-12)
        for number in range(7, 12):
            session.read(number, wall=-12)
        self.assertEqual(session.result(), EXPECTED)

    def test_impossible_stamp_blocks_only_its_own_window(self):
        session = self.filled([1, 2, 3, 4, 5])
        session.read(6, wall=100, wall_later=0)
        for number in range(7, 12):
            session.read(number)
        self.assertEqual(session.result(), [EXPECTED[0], ("unsure", []), EXPECTED[2]])

    def test_whole_millisecond_times_are_allowed_for(self):
        # Measured at 60.0005, but whole milliseconds put it at 59.999. Instant messages and
        # a clock pair just before leave no other uncertainty to hide the error.
        session = self.filled([1, 2, 3, 4])
        session.ping(60, up=0, down=0)
        session.matcher.watch_clocks("a", 59.900, WALL + 59.901)
        session.matcher.reading("a", 5, WALL + 60.000, 65, WALL + 61.001, 61.000, 5061.001)
        for number in range(6, 12):
            session.read(number)
        self.assertEqual(session.result(), [("unsure", []), ("unsure", []), EXPECTED[2]])

    def test_window_outside_the_mac_log(self):
        session = self.filled()
        self.assertEqual(session.result([(995, 1025), (1110, 1140)]), [("gap", []), ("waiting", [])])

    def test_repeats_count_once(self):
        session = self.filled()
        session.read(6)
        session.read(6, arrives=40)
        self.assertEqual(session.result(), EXPECTED)

    def test_same_measurement_read_again_under_a_new_number(self):
        session = self.filled([1, 2, 3, 4, 5, 6])
        session.read(7, t=75, handed=4, bpm=66)
        for number in range(8, 13):
            session.read(number, t=10 * number + 5)
        self.assertEqual(session.result(), [("ok", [2, 3, 4]), ("ok", [5, 6, 8]), ("ok", [9, 10, 11])])

    def test_measurement_read_again_after_a_long_suspension(self):
        # Reading 5 arrives at once, the app is suspended for 210 s, then 5 is read again as 6.
        # Over so long a gap the second read is bounded 0.1 s more loosely than the first.
        session = self.filled([1, 2, 3, 4])
        session.read(5, handed=.01)
        session.read(6, t=65, handed=210, bpm=65)
        for number in range(7, 13):
            session.read(number, t=10 * number + 5, handed=210 - 10 * (number - 6) + number / 100)
        self.assertEqual(session.result(), [("ok", [2, 3, 4]), ("ok", [5, 7, 8]), ("ok", [9, 10, 11])])

    def test_two_values_for_one_number_or_measurement_are_not_trusted(self):
        reused = self.filled()
        reused.read(6, bpm=99)
        self.assertEqual({status for status, _ in reused.result()}, {"broken"})
        revised = self.filled([1, 2, 3, 4, 5, 6])
        revised.read(7, t=75, handed=4, bpm=99)
        self.assertEqual({status for status, _ in revised.result()}, {"broken"})

    def test_late_line_completes_its_window_and_changes_no_other(self):
        session = self.filled([1, 2, 3, 4, 5, 7, 8, 9, 10, 11])
        self.assertEqual(session.result(), [EXPECTED[0], ("waiting", []), EXPECTED[2]])
        session.read(6, arrives=600)
        self.assertEqual(session.result(), EXPECTED)

    def test_label_waits_for_a_later_reading(self):
        session = self.filled(range(1, 8))
        self.assertEqual(session.result(), [EXPECTED[0], ("waiting", []), ("waiting", [])])
        session.read(8)
        self.assertEqual(session.result()[1], EXPECTED[1])

    def test_mac_sleep(self):
        # Asleep from 70 to 170 s, so uptime 1090-1120 is seconds 190-220 and holds 18-20.
        session = self.filled(range(1, 23), asleep=(70, 170), seconds=231)
        self.assertEqual(session.result(), [EXPECTED[0], ("gap", []), ("ok", [18, 19, 20])])

    def test_reconnect_keeps_one_run(self):
        session = self.filled([1, 2, 3, 4])
        for number in range(3, 9):          # 3 and 4 again, then the queue, all at once
            session.read(number, arrives=101 - (10 * number + 16))
        session.ping(101)
        for number in range(9, 12):
            session.read(number)
        self.assertEqual(session.result(), EXPECTED)

    def test_new_launch_restarts_numbers_and_ignores_older_history(self):
        session = self.filled([1, 2, 3, 4])
        session.open("b", zero=72)
        session.ping(74, "b", zero=72)
        session.read(1, t=65, run="b", zero=72, handed=8)   # HealthKit history from before launch
        for number in range(2, 8):
            session.read(number, t=10 * number + 55, run="b", zero=72)
        self.assertEqual(session.result(), [("waiting", []), ("waiting", []), ("ok", [4, 5, 6])])
        session.read(5, arrives=200)                        # the first run's last line turns up
        self.assertEqual(session.result(), [EXPECTED[0], ("waiting", []), ("ok", [4, 5, 6])])

    def test_no_label_without_a_reply_from_the_mac(self):
        session = Session()
        for number in range(1, 12):
            session.read(number)
        self.assertEqual({status for status, _ in session.result()}, {"waiting"})

    def test_backlog_out_of_order_is_never_labelled_incomplete(self):
        # Suspended from 58 to 118, then readings 5-10 arrive together in the wrong order.
        session = self.filled([1, 2, 3, 4])
        for number, t in ((5, 115), (6, 75), (7, 65), (8, 95), (9, 105), (10, 85)):
            session.read(number, t=t, handed=118 - t + number / 1000)
        session.read(11)
        self.assertEqual(session.result(), [("ok", [2, 3, 4]), ("unsure", []), ("unsure", [])])

    def test_late_reading_reopens_only_its_own_window(self):
        session = self.filled()
        session.read(12, t=78, handed=50)
        session.read(13, t=135)
        self.assertEqual(session.result(), [EXPECTED[0], ("unsure", []), EXPECTED[2]])

    def test_old_history_sent_again_under_new_numbers_is_ignored(self):
        session = self.filled()
        for number, t in ((12, 45), (13, 55), (14, 65)):
            session.read(number, t=t, handed=128 - t, bpm=60 + (t - 15) // 10)
        self.assertEqual(session.result(), EXPECTED)

    def test_impossible_clocks_are_reported(self):
        session = self.filled()
        session.matcher.to_watch("a", 5080, 70)     # received 10 s before it was sent
        self.assertEqual({status for status, _ in session.result()}, {"broken"})

    def test_watch_clock_that_stops_in_sleep_is_caught(self):
        # The app reads the wrong Watch clock, which freezes for 20 s after second 70.
        session = self.filled([1, 2, 3, 4, 5])
        for number in range(6, 12):
            t = 10 * number + 15
            session.matcher.reading("a", number, WALL + t, 60 + number, WALL + t + 1, t - 19,
                                    5000 + t + 1.05)
        session.matcher.to_watch("a", 5100, 80.05)
        self.assertEqual({status for status, _ in session.result()}, {"broken"})

    def test_bad_numbers(self):
        session = Session()
        for call in (lambda: session.matcher.to_mac("a", math.nan, 1),
                     lambda: session.matcher.to_watch("a", 1, math.inf),
                     lambda: session.matcher.watch_clocks("a", 1, math.nan),
                     lambda: session.matcher.reading("a", 1, 1, math.nan, 1, 1, 1),
                     lambda: session.matcher.mac_clocks(0, 0)):
            self.assertRaises(ValueError, call)

    def test_known_blind_spot(self):
        """A Watch clock that steps and returns between two readings leaves no trace."""
        session = self.filled(range(1, 8))
        session.read(8, wall=-8, wall_later=0)      # measured at 95, dated 87
        for number in range(9, 12):
            session.read(number)
        self.assertEqual(session.result()[1:], [("ok", [5, 6, 7, 8]), ("ok", [9, 10])])  # wrong
        # A clock pair sent at each change closes it.
        session.matcher.watch_clocks("a", 94, WALL + 94 - 8)
        session.matcher.watch_clocks("a", 95.5, WALL + 95.5)
        self.assertEqual(session.result()[1:], [("unsure", []), ("unsure", [])])


    def test_indexed_bounds_match_a_full_scan(self):
        rng = random.Random(7)
        for size in (0, 1, 2, 40):
            bounds = [(rng.uniform(0, 600), rng.uniform(0, .1)) for _ in range(size)]
            ceiling = clockmatch.Ceiling(bounds)
            for when in [rng.uniform(-50, 650) for _ in range(50)] + [when for when, _ in bounds]:
                scan = min((bound + clockmatch.DRIFT * abs(when - at) for at, bound in bounds),
                           default=math.inf)
                self.assertAlmostEqual(ceiling.at(when), scan, places=12)


class Simulated(unittest.TestCase):
    def test_decisive_pair(self):
        """Identical current lines, different truth, so no current-line matcher can win."""
        pair = synthetic.twins()
        seen = [(matchers.current_line(trace)[1],
                 [event[:2] for event in trace.events], trace.windows) for trace in pair]
        self.assertEqual(seen[0], seen[1])
        self.assertNotEqual(pair[0].measured_in, pair[1].measured_in)

        def misplaced(name):
            return [synthetic.score(trace, getattr(matchers, name)(trace))[0]["misplaced"]
                    for trace in pair]
        for name in ("arrival", "anchor", "wall", "mac_only"):
            self.assertGreater(max(misplaced(name)), 0, name)
        self.assertEqual(misplaced("interval"), [0, 0])

    def test_no_wrong_label_in_any_scenario(self):
        for scenario in synthetic.SCENARIOS:
            for seed in range(10000, 10003):
                trace = synthetic.simulate(scenario, seed)
                total, _ = synthetic.score(trace, matchers.interval(trace))
                with self.subTest(scenario=scenario, seed=seed):
                    self.assertEqual((total["wrong"], total["misplaced"], total["repeated"],
                                      total["slept"]), (0, 0, 0, 0))
                    self.assertGreater(total["labelled"], 0)

    def test_labels_are_final(self):
        import evaluate
        for scenario in ("reconnect", "combined"):
            checks, changed = evaluate.replay(synthetic.simulate(scenario, 10000))
            self.assertGreater(checks, 100)
            self.assertEqual(changed, 0)

    def test_heart_rates_never_move_a_reading(self):
        trace = synthetic.simulate("combined", 10001)
        scrambled = trace._replace(events=[
            (kind, seen, run, body[:2] + (1000 - body[2],) + body[3:]) if kind == "reading"
            else (kind, seen, run, body) for kind, seen, run, body in trace.events])
        self.assertEqual(matchers.interval(trace), matchers.interval(scrambled))

    def test_simulated_physics(self):
        mac = synthetic.Mac(4e-5, [(100, 160), (300, 420)], synthetic.wall_clock(0, [(200, -50)]))
        self.assertEqual(mac.uptime(110), mac.uptime(159))
        self.assertAlmostEqual(mac.continuous(160) - mac.continuous(100), 60 * 1.00004)
        self.assertAlmostEqual(mac.wall(201) - mac.wall(199), -48)
        for t in (0, 50, 100, 161, 250, 421, 1000):
            self.assertAlmostEqual(mac.when(mac.uptime(t)), t, places=6)
        for scenario in synthetic.SCENARIOS:
            trace = synthetic.simulate(scenario, 10002)
            times = [seen.continuous for _, seen, _, _ in trace.events]
            self.assertLess(max(a - b for a, b in zip(times, times[1:])), .001, scenario)
            placed = [i for inside in trace.measured_in for i in inside]
            self.assertEqual(len(placed), len(set(placed)), scenario)
            self.assertTrue(all(a[1] == b[0] for a, b in zip(trace.windows, trace.windows[1:])))


class Live(unittest.TestCase):
    def test_real_clocks_and_socket(self):
        result = loopback.main()
        self.assertEqual(result["wrong"], 0, result)
        self.assertGreater(result["labelled"], 0, result)

    def test_mac_clock_choice(self):
        uptime, continuous = clockmatch.mac_now()
        self.assertGreaterEqual(continuous, uptime - .001)
        self.assertLess(time.clock_gettime(time.CLOCK_UPTIME_RAW) - uptime, 5)


if __name__ == "__main__":
    unittest.main()
