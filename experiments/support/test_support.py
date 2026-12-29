"""Synthetic checks only. Run with: python3 -m unittest -v"""
import cmath
import json
import math
import pathlib
import random
import subprocess
import sys
import types
import unittest

import evaluate
import support as s

HERE = pathlib.Path(__file__).resolve().parent
INSTANT, FIVE, EIGHT, TWENTY, AFTER = s.ALLOWED


def every(step, start=-150, stop=300, offset=0):
    return [t + offset for t in range(start, stop, step)]


def brute(rate, start, end, steps=20000):
    width = (end - start) / steps
    return math.fsum(rate(start + (i + .5) * width) for i in range(steps)) / steps


class PulseTest(unittest.TestCase):
    def test_averages_match_a_plain_sum(self):
        for pulse in list(evaluate.HISTORIES.values()) + [s.smoothed(s.recovery(70, 40, 60), 20)]:
            for start, end in ((-13, 7), (0, 20), (55, 75), (-3.5, 91)):
                self.assertAlmostEqual(pulse.mean(start, end), brute(pulse.rate, start, end), 2)

    def test_beats_counted_as_the_pilot_does_agree(self):
        # 60 x (N - 1) / (last - first), over beats placed where the area gains 60.
        for pulse in (s.ramp(70, 1, 60), s.recovery(70, 40, 30), s.stairs(72, [])):
            for start in (-10, 0, 15, 40):
                beats, n = [], math.ceil(pulse.area(start) / 60)
                while pulse.area(start + 20) >= 60 * n:
                    low, high = start, start + 20
                    for _ in range(50):
                        middle = (low + high) / 2
                        low, high = (middle, high) if pulse.area(middle) < 60 * n else (low, middle)
                    beats.append(high)
                    n += 1
                counted = 60 * (len(beats) - 1) / (beats[-1] - beats[0])
                self.assertLess(abs(counted - pulse.mean(start, start + 20)), 1)


class CameraTest(unittest.TestCase):
    def test_steady_pulse_and_steady_climb(self):
        for bpm in (55, 72, 118):
            self.assertEqual(s.camera(s.stairs(bpm, []), 0), bpm)
        self.assertLess(abs(s.camera(s.ramp(70, .5, 60), 40) - 85), 2)

    def test_same_peak_as_a_direct_transform(self):
        pulse, end = s.recovery(70, 40, 60), 30
        wave = [math.cos(2 * math.pi * pulse.area(end - 20 + i / 30) / 60) for i in range(600)]
        # The start of the wave must not matter much, so this one starts at another phase.
        mean = sum(wave) / 600
        wave = [(x - mean) * (.5 - .5 * math.cos(2 * math.pi * i / 599)) for i, x in enumerate(wave)]
        power = {bpm: abs(sum(x * cmath.exp(-2j * math.pi * bpm * i / 1800)
                              for i, x in enumerate(wave))) for bpm in range(80, 111)}
        self.assertLessEqual(abs(max(power, key=power.get) - s.camera(pulse, end)), 1)

    def test_a_step_gives_one_side_and_never_the_mean(self):
        step = s.stairs(70, [(0, 20)])
        self.assertLess(abs(s.camera(step, 7) - 70), 2)
        self.assertLess(abs(s.camera(step, 13) - 90), 2)


class ReadingsTest(unittest.TestCase):
    def test_supports(self):
        step = s.stairs(70, [(0, 20)])
        got = {support.name: s.read(step, support, [-2, 0, 10]).values for support in s.ALLOWED}
        self.assertEqual(got[INSTANT.name], [70, 90, 90])
        self.assertEqual(got[TWENTY.name], [70, 70, 80])
        self.assertEqual(got[AFTER.name], [82, 90, 90])

    def test_areas_match_a_plain_sum(self):
        rng = random.Random(1)
        dates = sorted(rng.uniform(0, 100) for _ in range(12))
        readings = s.Readings((d, rng.uniform(60, 90)) for d in dates)
        last = lambda t: readings.values[max(i for i, d in enumerate(readings.dates) if d <= t)]
        after = lambda t: readings.values[min(i for i, d in enumerate(readings.dates) if d >= t)]
        for following, rate in ((False, last), (True, after)):
            start, end = dates[1] + .5, dates[-2] - .5
            got = readings.area(end, following) - readings.area(start, following)
            self.assertAlmostEqual(got / (end - start), brute(rate, start, end, 4000), 1)


class LiveRuleTest(unittest.TestCase):
    def test_edges(self):
        ends = [20, 21, 22, 30]
        pair = lambda *dates: s.live(s.Readings((d, 60 + d) for d in dates), ends)
        self.assertEqual(pair(19.9), {20: 79.9})
        self.assertEqual(pair(20), {21: 80})          # An end belongs to the next window
        self.assertEqual(pair(28.5), {30: 88.5})      # 1.5 s before the end is close enough
        self.assertEqual(pair(28.3), {})
        self.assertEqual(pair(30), {})                # No window ends after it yet
        self.assertEqual(pair(21.2, 21.7), {22: 81.2})  # The first reading keeps the window

    @unittest.skipIf(sys.version_info < (3, 10), "the app needs a newer Python")
    def test_same_pairs_as_the_app(self):
        found = subprocess.run(["git", "show", "e6fb166:mac_app/session.py"], cwd=HERE,
                               capture_output=True, text=True)
        if found.returncode:
            self.skipTest("commit e6fb166 is not in this clone")
        app = sys.modules["app_session"] = types.ModuleType("app_session")
        exec(compile(found.stdout, "session.py", "exec"), app.__dict__)
        rng = random.Random(2)
        for _ in range(50):
            session, ends, end = app.Session(), [], 20.0
            for _ in range(120):
                end += rng.choice((1, 1, 1, 1.5, 2.5))
                ends.append(end)
                session.append(dict(window_start=end - 20, window_end=end, bpm=70, status="accepted"), 0)
            pairs = [(rng.uniform(15, end + 5), rng.uniform(60, 90)) for _ in range(40)]
            for date, bpm in sorted(pairs):
                session.pair(date, bpm, "Relay")
            self.assertEqual({w.end: w.watch for w in session.pairs}, s.live(s.Readings(pairs), ends))


class PointRuleTest(unittest.TestCase):
    def test_nearest_and_inside(self):
        readings = s.Readings([(0, 60), (4, 64), (11, 71), (20, 80)])
        self.assertEqual(s.nearest(readings, 20), 71)
        self.assertEqual(s.inside(readings, 20), 65)  # The window includes 0 and leaves out 20
        self.assertEqual(s.inside(readings, 20, delay=10), 75.5)
        self.assertIsNone(s.inside(readings, 20, spread=10))
        self.assertIsNone(s.inside(readings, 60))
        self.assertIsNone(s.nearest(readings, 60))

    def test_closed_form_on_a_steady_climb(self):
        climb = s.ramp(70, 1, 400)
        for support, ahead in ((INSTANT, 9.5), (FIVE, 7), (EIGHT, 5.5), (TWENTY, -.5), (AFTER, 12)):
            readings = s.read(climb, support, every(5, offset=.5))
            self.assertAlmostEqual(s.live(readings, list(range(99, 121)))[101]
                                   - climb.mean(81, 101), ahead)

    def test_a_known_delay_fixes_the_climb(self):
        climb = s.ramp(70, .5, 400)
        for support in s.ALLOWED:
            readings = s.read(climb, support, every(5, offset=1))
            label = s.inside(readings, 100, delay=(support.back - support.ahead) / 2)
            self.assertLess(abs(label - climb.mean(80, 100)), 1.3)


class IntervalTest(unittest.TestCase):
    def test_holds_the_truth_for_any_weights_while_the_pulse_goes_one_way(self):
        total = sum((evaluate.random_run(seed) for seed in range(10000, 10200)), start=evaluate.collections.Counter())
        self.assertGreater(total["ok"], 1000)
        self.assertGreater(total["changing"], 1000)
        self.assertEqual((total["range misses"], total["wrong"]), (0, 0))

    def test_falling_mirrors_rising(self):
        up, down = (s.stairs(80, [(0, size), (9, size)]) for size in (3, -3))
        for end in range(-20, 60, 4):
            a, b = (s.interval(s.read(p, TWENTY, every(5)), end) for p in (up, down))
            self.assertEqual(a.status, b.status)
            self.assertAlmostEqual(a.low + b.high, 160)

    def test_range_covers_every_delay(self):
        # A slow wave peaks at a delay well inside the range.
        readings, start = s.read(s.breathing(70, 5, 50, phase=-1.4), INSTANT, every(5)), 0
        last = lambda t: readings.values[max(i for i, d in enumerate(readings.dates) if d <= t)]
        means = {d: sum(last(start + d + i / 4) for i in range(80)) / 80 for d in range(-5, 21)}
        self.assertIn(max(means, key=means.get), range(10, 19))
        answer = s.interval(readings, start + 20)
        self.assertAlmostEqual(answer.high, max(means.values()))
        self.assertAlmostEqual(answer.low, min(means.values()))

    def test_waits_for_a_reading_past_the_look_back(self):
        flat = lambda dates: s.Readings((d, 70) for d in dates)
        self.assertEqual(s.interval(flat(range(-5, 40, 5)), 20).status, "waiting")
        self.assertEqual(s.interval(flat(range(-5, 41, 5)), 20), s.Answer("ok", 70, 70, 70))
        self.assertEqual(s.interval(flat(range(0, 41, 5)), 20).status, "waiting")
        self.assertEqual(s.interval(flat([-5, 31, 60]), 20).status, "gap")
        self.assertEqual(s.interval(flat([-5, 30, 60]), 20).status, "ok")

    def test_later_readings_never_change_an_answer(self):
        pulse, dates = s.recovery(70, 40, 60), every(5, offset=2)
        whole = s.read(pulse, EIGHT, dates)
        for end in range(-20, 150, 7):
            count = next(i for i, d in enumerate(dates) if d >= end + s.BACK) + 1
            self.assertEqual(s.interval(s.read(pulse, EIGHT, dates[:count]), end), s.interval(whole, end))

    def test_a_change_near_the_end_shows_only_in_later_readings(self):
        step, end = s.stairs(70, [(0, 20)]), 5
        readings = s.read(step, TWENTY, every(5, offset=.5))
        self.assertEqual(step.mean(-15, 5), 75)
        self.assertLess(s.inside(readings, end, spread=1), 71)  # Looks steady, 5 BPM off
        self.assertEqual(s.interval(readings, end).status, "changing")

    def test_delays_in_between_notice_a_burst(self):
        burst, end = s.stairs(70, [(0, 20), (10, -20)]), 16
        readings = s.read(burst, TWENTY, every(5))
        early = (readings.area(end - 5) - readings.area(end - 25)) / 20
        late = (readings.area(end + 20, True) - readings.area(end, True)) / 20
        self.assertLess(abs(late - early) / 2, s.TOLERANCE)  # The two ends agree
        self.assertGreater(burst.mean(-4, 16) - (early + late) / 2, 5)  # and are far off
        self.assertEqual(s.interval(readings, end).status, "changing")

    def test_a_watch_that_picks_a_spectral_peak(self):
        for _, count, worst in map(evaluate.spectral_watch, [("recovery 30 s", 8), ("step 20 BPM", 20)]):
            self.assertGreater(count["interval", "labelled"], 100)
            self.assertEqual(count["interval", "wrong"], 0)
            self.assertLess(worst["outside range"], .5)

    def test_what_defeats_it(self):
        # Breathing every 5 s meets an instant reading every 5 s at one phase.
        breath = s.breathing(70, 5, 5)
        answer = s.interval(s.read(breath, INSTANT, every(5, offset=1.25)), 40)
        self.assertEqual(answer.status, "ok")
        self.assertGreater(answer.label - breath.mean(20, 40), 4.9)
        # A burst that falls between two instant readings.
        burst = s.stairs(70, [(0, 20), (4, -20)])
        answer = s.interval(s.read(burst, INSTANT, every(5, offset=4.5)), 10)
        self.assertEqual((answer.status, answer.label, burst.mean(-10, 10)), ("ok", 70, 74))
        # Readings that are later than the sources allow.
        late = s.interval(s.read(s.stairs(70, [(0, 20)]), s.BEYOND[1], every(5)), 10)
        self.assertEqual((late.status, late.label), ("ok", 70))


class NeedTest(unittest.TestCase):
    def test_one_record_two_labels(self):
        for tau in (30, 60):
            pulse, dates = s.recovery(70, 40, tau), every(5)
            (slow, one), (fast, two) = s.twins(TWENTY, pulse, dates)
            self.assertEqual(one.dates, two.dates)
            self.assertEqual(one.values, two.values)
            for end in (24, 30, 46):
                apart = abs(slow.mean(end - 20, end) - fast.mean(end - 20, end))
                self.assertGreater(apart, 2 * s.TOLERANCE)  # So no single label suits both
                for rule in (s.nearest, s.inside, s.interval):
                    self.assertEqual(rule(one, end), rule(two, end))
                self.assertIsNone(s.interval(one, end).label)
            # The second pulse is an ordinary one, slower and between the same two rates.
            rates = [fast.rate(t) for t in range(-30, 200)]
            self.assertEqual(rates, sorted(rates, reverse=True))
            self.assertLessEqual(max(a - b for a, b in zip(rates, rates[1:])), 40 / tau)

    def test_right_window_wrong_label_with_the_clock_trials_matcher(self):
        """Trial 7's unchanged matcher and exact clocks place every reading correctly."""
        sys.path.insert(0, str(HERE.parent / "clock"))
        self.addCleanup(sys.path.remove, str(HERE.parent / "clock"))
        import clockmatch
        pulse, dates = s.recovery(70, 40, 60), every(5, -90, 200, offset=1.5)
        readings, matcher, zero = s.read(pulse, TWENTY, dates), clockmatch.Matcher(), 100
        for t in range(300):
            matcher.mac_clocks(t, t)
        matcher.watch_clocks("a", 0, 0)
        for t in range(0, 300, 5):
            matcher.to_mac("a", t, t + .001)
            matcher.to_watch("a", t, t + .001)
        for n, (date, bpm) in enumerate(zip(readings.dates, readings.values)):
            at = date + zero
            matcher.reading("a", n, at, bpm, at + 1, at + 1, at + 1.001)
        ends = list(range(-40, 121, 20))
        for end, window in zip(ends, matcher.match([(e - 20 + zero, e + zero) for e in ends])):
            self.assertEqual(window.status, "ok")
            self.assertEqual([p.bpm for p in window.readings], readings.between(end - 20, end))
            label = sum(p.bpm for p in window.readings) / len(window.readings)
            self.assertAlmostEqual(label, s.inside(readings, end))
            if end in (20, 40, 60):
                self.assertGreater(label - pulse.mean(end - 20, end), s.TOLERANCE)


class ResultsTest(unittest.TestCase):
    """The committed results come from this code."""
    saved = json.loads((HERE / "results.json").read_text())

    def same(self, key, fresh):
        self.assertEqual(self.saved[key], json.loads(json.dumps(fresh)))

    def test_delays_and_transport(self):
        self.same("delays_s", evaluate.delays())
        self.same("transport", evaluate.transport())

    def test_need(self):
        self.same("need", evaluate.need())

    def test_one_history(self):
        runs = [evaluate.compare(("recovery 60 s", support, 5)) for support in s.ALLOWED]
        saved = self.saved["every 5 s"]["recovery 60 s"]
        for rule in evaluate.RULES:
            self.assertEqual(saved[rule], round(max(run[1][rule]["worst"] for run in runs), 2))
        self.assertEqual(saved["windows_withheld"], max(run[2]["interval"][0] for run in runs))

    def test_gates(self):
        gates = self.saved["gates"]
        self.assertTrue(gates["1 need"] and gates["3 interval safety"] and gates["4 transport"])
        self.assertFalse(gates["2 a point rule suffices"])
        self.assertEqual(gates["5 availability"], {"every 5 s": True, "every 30 s": False})


if __name__ == "__main__":
    unittest.main()
