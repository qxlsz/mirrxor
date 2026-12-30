"""Tests for the short-window study. Standard library only, no network, no files written.

    python3 -m unittest experiments.short_window.test_short_window
    python3 -m experiments.short_window.test_short_window --reverse
"""
import ast
from bisect import bisect_left
from dataclasses import replace
from functools import lru_cache
import json
import math
from pathlib import Path
from random import Random
import sys
import unittest

from . import bench, estimator, policies, synth
from .estimator import BLOCK, RATE, Bins, Stream

HERE = Path(__file__).resolve().parent
SHARE = bench.thresholds()


@lru_cache(None)
def stream(name, seed):
    return Stream(synth.make(name, seed))


@lru_cache(None)
def line(name, seed, arm):
    return policies.timeline(stream(name, seed), policies.ARMS[arm], SHARE)


def tone(bpm, noise=.02, seconds=22, seed=0, change=None):
    """A steady pulse on plain skin. `change(t, values)` may alter each region's colours."""
    rng, times = Random(seed), [i/30 for i in range(seconds*30)]
    colors = []
    for r in range(3):
        for base, pulse in zip(synth.BASE, (.12, .55, .08)):
            colors.append([base+pulse*(1+.1*r)*math.sin(2*math.pi*bpm/60*t+1)+rng.gauss(0, noise) for t in times])
    if change:
        for i, t in enumerate(times):
            for r in range(3):
                for c, v in enumerate(change(t, r, [colors[3*r+c][i] for c in range(3)])):
                    colors[3*r+c][i] = v
    back = [120+rng.gauss(0, .05) for _ in times]
    return synth.Session("tone", seed, seconds, times, colors, back, [], [[bpm/600*i for i in range(10*seconds+11)]], True)


def direct_pos(r, g, b):
    """POS straight from its definition, as in macpulse/features.py but at 10 Hz."""
    out = [0.]*len(r)
    for start in range(len(r)-BLOCK+1):
        x = [v[start:start+BLOCK] for v in (r, g, b)]
        r1, g1, b1 = ([a/max(1, sum(v)/BLOCK) for a in v] for v in x)
        s, d = [p-q for p, q in zip(g1, b1)], [p+q-2*w for p, q, w in zip(g1, b1, r1)]
        scale = estimator.deviation(s)/max(estimator.deviation(d), 1e-9)
        pulse = [p+scale*q for p, q in zip(s, d)]
        mean = sum(pulse)/BLOCK
        for i, v in enumerate(pulse):
            out[start+i] += (v-mean)/BLOCK
    return out


class Signal(unittest.TestCase):
    def test_windows_equal_direct_pos(self):
        s = stream("still", 1)
        for a, b in ((0, 80), (113, 213), (400, 600)):
            for wave, colors in zip(s.waves(a, b), s.colors):
                want = direct_pos(*(x[a:b] for x in colors))
                self.assertLess(max(abs(p-q) for p, q in zip(wave, want)), 1e-12)

    def test_keeping_every_block_changes_nothing(self):
        s = stream("still", 1)
        for p, q in zip(s.waves(100, 300), s.waves(100, 300, [1]*185)):
            self.assertLess(max(abs(x-y) for x, y in zip(p, q)), 1e-12)

    def test_left_out_blocks_do_not_leak(self):
        s, keep = stream("still", 1), [1]*85+[0]*40+[1]*60
        wave, cover = s.waves(100, 300, keep)[0], s.cover(keep)
        self.assertEqual([i for i, c in enumerate(cover) if not c], list(range(100, 125)))
        self.assertTrue(all(abs(v) < 1e-12 for v, c in zip(wave, cover) if not c))
        want = direct_pos(*(x[100:200] for x in s.colors[0]))
        self.assertLess(max(abs(p-q) for p, q in zip(wave[:100], want)), 1e-12)

    def test_spectrum_equals_direct_transform(self):
        rng = Random(5)
        for seconds in policies.LADDER:
            bins, n = Bins(seconds), seconds*RATE
            wave = [rng.gauss(0, 1) for _ in range(n)]
            mean = sum(wave)/n
            x = [(v-mean)*h for v, h in zip(wave, estimator.hann(n))]
            for j in (-3, 0, bins.first, bins.count-1):
                w = 2*math.pi*bins.bpm(j)/600
                want = sum(v*math.cos(w*i) for i, v in enumerate(x))**2+sum(v*math.sin(w*i) for i, v in enumerate(x))**2
                self.assertAlmostEqual(bins.power(estimator.fold(wave, n), j), want, 9)

    def test_time_reversal_gives_the_same_window(self):
        s = tone(83, .1, 20)
        back = replace(s, colors=[x[::-1] for x in s.colors], background=s.background[::-1])
        a, b = Stream(s).judge(0, 200), Stream(back).judge(0, 200)
        self.assertEqual((a.rate, a.reason, a.strict), (b.rate, b.reason, b.strict))
        self.assertAlmostEqual(a.share, b.share, 9)

    def test_steady_rates_at_every_length(self):
        for bpm in (57, 72, 96, 121, 160):
            s = Stream(tone(bpm))
            for seconds in policies.LADDER:
                self.assertLessEqual(abs(s.judge(5, 5+seconds*RATE).rate-bpm), 1, (bpm, seconds))

    def test_a_perfect_tone_cannot_reach_the_shipped_height_below_12_s(self):
        for seconds, want in ((8, .088), (10, .110), (12, .132), (16, .177), (20, .221)):
            n, bins = seconds*RATE, Bins(seconds)
            wave = [math.sin(2*math.pi*96/600*i) for i in range(n)]
            p = estimator.powers(estimator.fold(wave, n), (None, bins.cos, bins.sin))
            self.assertAlmostEqual(max(p)/sum(p)/bins.step, want, 2)
            self.assertEqual(max(p)/sum(p)/bins.step < .12, seconds <= 10)


class Steps(unittest.TestCase):
    @staticmethod
    def jump(size, at=10., length=0.):
        def change(t, r, v):
            k = size*(min(1., max(0., (t-at)/length)) if length else t >= at-1e-9)
            return v[0]*(1+k), v[1], v[2]*(1-k)
        return change

    def test_finds_a_small_step_where_it_is(self):
        s = Stream(tone(72, .1, change=self.jump(.03)))
        self.assertEqual(s.stepped(0, 200), s.stepped(0, 210))
        self.assertIn(100, s.stepped(0, 200))
        self.assertTrue(all(97 <= i <= 103 for i in s.stepped(0, 200)))

    def test_does_not_know_a_step_before_it_happens(self):
        s = Stream(tone(72, .1, change=self.jump(.05)))
        self.assertEqual(s.stepped(0, 100), [])
        self.assertTrue(s.stepped(0, 103))

    def test_ignores_a_slow_drift_and_a_single_region(self):
        self.assertEqual(Stream(tone(72, .1, change=self.jump(.06, 6., 8.))).steps, [])
        one = self.jump(.08)
        self.assertEqual(Stream(tone(72, .1, change=lambda t, r, v: one(t, r, v) if r == 1 else v)).steps, [])

    def test_plain_sessions_have_no_steps(self):
        self.assertEqual([stream(n, 2).steps for n in ("still", "ramp", "low_snr", "breathing")], [[]]*4)


class Mask(unittest.TestCase):
    def test_a_step_costs_exactly_the_blocks_that_straddle_it(self):
        s = Stream(tone(72, .02, change=Steps.jump(.05)))
        s.steps = [(100, 0, 999)]
        dropped = [i for i, k in enumerate(s.usable(0, 200)) if not k]
        self.assertEqual(dropped, list(range(85, 100)))
        self.assertEqual(min(s.cover(s.usable(0, 200))[15:185]), 1)  # No sample is lost altogether.

    def test_phase_survives_a_masked_hole(self):
        def glance(t, r, v):
            return [x*(1+.08*(r+1)*(8 <= t < 10.5)) for x in v]
        s = Stream(tone(77, .25, change=glance))  # A tone without noise fails the shipped region check.
        w = s.judge(0, 200, s.usable(0, 200))
        self.assertLessEqual(abs(w.rate-77), 1)
        self.assertTrue(w.strict)

    def test_admissible_limits(self):
        s, one = stream("still", 1), [1]*185
        self.assertEqual(s.admissible(one, 10), 0)
        self.assertIsNotNone(s.admissible([1]*60+[0]*55+[1]*70, 10))  # A hole of exactly 4 s.
        self.assertIsNone(s.admissible([1]*60+[0]*56+[1]*69, 10))  # A longer one.
        self.assertIsNone(s.admissible([1, 0]*92+[1], 10))  # Over 40% lost.
        self.assertIsNotNone(s.admissible([1]*170+[0]*15, 10))  # Newest clean sample 1.5 s old.
        self.assertIsNone(s.admissible([1]*168+[0]*17, 10))
        self.assertIsNone(s.admissible([1]*84+[0], 10))  # 10 s with one block lost is not 10 s.

    def test_confirmation_needs_five_seconds_and_the_same_pulse(self):
        def other(t, r, v):  # The pulse changes from 70 to 95 BPM together with the skin.
            if t < 10-1e-9:
                return v
            wave = math.sin(2*math.pi*95/60*t)-math.sin(2*math.pi*70/60*t+1)
            return [x*k+p*(1+.1*r)*wave for x, k, p in zip(v, (1.04, 1., .97), (.12, .55, .08))]
        same = Stream(tone(70, .25, 32, change=Steps.jump(.04)))
        swapped = Stream(tone(70, .25, 32, change=other))
        old = 0
        for t in (12, 14, 16, 18, 20, 24, 28):  # The step is found 0.3 s wide, so 15 s is just too early.
            seconds = max(s for s in policies.LADDER if s <= t)
            a, b = (t-seconds)*RATE, t*RATE
            w, x = (s.judge(a, b, s.usable(a, b)) for s in (same, swapped))
            self.assertTrue(w.strict and abs(w.rate-70) <= 1, t)
            self.assertEqual(w.confirmed, t >= 16, t)
            old += x.strict and abs(x.rate-95) > 10
            self.assertFalse(x.confirmed and abs(x.rate-95) > 10, t)
        self.assertGreater(old, 0)  # Without confirmation the old rate would have been shown.


    def test_a_brighter_cheek_is_masked_even_without_a_step(self):
        def smile(t, r, v):  # One region brightens smoothly for 2 s. POS barely notices.
            k = .06*synth.smooth((t-9)/.4)*(1-synth.smooth((t-11)/.4)) if r == 1 else 0
            return [x*(1+k) for x in v]
        s = Stream(tone(77, .25, change=smile))
        self.assertEqual(s.stepped(0, 200), [])
        keep = s.usable(0, 200)
        dropped = [i for i, k in enumerate(keep) if not k]
        self.assertTrue(dropped and all(90-BLOCK < i < 115 for i in dropped))
        self.assertEqual(s.judge(0, 200).reason, "spatial_correlation")
        self.assertTrue(s.judge(0, 200, keep).strict)


class Gates(unittest.TestCase):
    """Each condition of the strict gate, alone."""

    @staticmethod
    def with_waves(waves, rate=100):
        """A pulse plus extra waves. `waves` gives (rate, strength per region)."""
        def change(t, r, v):
            extra = sum(size[r]*math.sin(2*math.pi*bpm/60*t+.7) for bpm, size in waves)
            return [x+p*extra for x, p in zip(v, (.12, .55, .08))]
        return Stream(tone(rate, .35, change=change)).judge(5, 205)  # Without noise the region check fails.

    def test_power_at_half_the_rate(self):
        weak, strong = self.with_waves([(50, (.4,)*3)]), self.with_waves([(50, (.85,)*3)])
        self.assertEqual((weak.rate, weak.reason, weak.strict), (100, None, True))
        self.assertEqual((strong.rate, strong.reason, strong.strict), (100, None, False))

    def test_two_regions_must_agree(self):
        one = self.with_waves([(100, (.3, -.6, -.7)), (140, (0, 1., 0)), (70, (0, 0, 1.))])
        two = self.with_waves([(100, (.3, .1, -.7)), (70, (0, 0, 1.))])
        self.assertEqual((one.rate, one.reason, one.strict), (100, None, False))
        self.assertEqual((two.rate, two.reason, two.strict), (100, None, True))

    def test_halves_must_agree(self):
        def change(t, r, v):  # Halfway 80 BPM takes over, while 100 lingers at half strength.
            wave = .9*math.sin(2*math.pi*80/60*t)-.5*math.sin(2*math.pi*100/60*t+1) if t > 10.5 else 0
            return [x+p*(1+.1*r)*wave for x, p in zip(v, (.12, .55, .08))]
        w = Stream(tone(100, .35, change=change)).judge(5, 205)
        self.assertEqual((w.reason, w.strict), (None, False))

    def test_signal_share(self):
        w = self.with_waves([])
        self.assertTrue(w.passes({20: w.share}) and not w.passes({20: w.share+.01}))

    def test_the_web_app_refuses_light_that_pulses_in_the_background(self):
        plain = tone(90)
        lit = replace(plain, background=[v+.5*math.sin(2*math.pi*1.5*t) for v, t in zip(plain.background, plain.times)])
        self.assertEqual((Stream(plain).web(10, 210), Stream(lit).web(10, 210)), (90, None))
        self.assertEqual([Stream(lit).lit(10, 210, r) for r in (90, 60)], [True, False])
        noisy = replace(tone(90, .25), background=lit.background)
        a, b = (policies.decide(Stream(s), 14, policies.ARMS["A10S"], SHARE) for s in (tone(90, .25), noisy))
        self.assertEqual((a.state, a.rate, b.state), ("fresh", 90, "warmup"))


class Arms(unittest.TestCase):
    cases = ("owner_like", 1), ("owner_like", 4), ("awb_jumps", 0), ("expressions", 1), ("low_snr", 3), ("swap", 2), ("n_coloured", 2)

    def test_the_candidates_only_add_numbers(self):
        for name, seed in self.cases:
            base = line(name, seed, "S20")
            for arm in ("A10", "M20", "A10M", "A10C", "A8M", "A12M", "A10X"):
                for t, (x, y) in enumerate(zip(base, line(name, seed, arm))):
                    self.assertTrue(x.state != "fresh" or y.state == "fresh", (name, seed, arm, t))
                    self.assertTrue(x.state == "fresh" or y.state != "fresh" or y.strict, (name, seed, arm, t))

    def test_confirmation_only_removes_numbers(self):
        for name, seed in self.cases:
            for x, y in zip(line(name, seed, "A10M"), line(name, seed, "A10C")):
                self.assertTrue(y.state != "fresh" or x.state == "fresh")

    def test_first_number_and_restart_after_a_lost_face(self):
        s = stream("owner_like", 4)
        end = math.ceil(s.lost[0][1]/RATE)
        for arm, least in (("S20", 20), ("S10", 10), ("S8", 8), ("A10M", 10), ("A10C", 10), ("A8M", 8), ("A12M", 12)):
            shown = [t for t, c in enumerate(line("owner_like", 4, arm)) if c.state == "fresh"]
            self.assertGreaterEqual(shown[0], least)
            self.assertFalse([t for t in shown if s.lost[0][0]/RATE <= t < end+least-1], arm)

    def test_windows_never_cross_a_lost_face_except_in_a10x(self):
        crossed = set()
        for name, seed in (("switch", 1), ("switch", 2), ("head_turns", 0), ("owner_like", 1)):
            for arm in policies.ARMS:
                for t, c in enumerate(line(name, seed, arm)):
                    if c.state == "fresh" and any(c.start < b and a < t*RATE for a, b in stream(name, seed).lost):
                        crossed.add(arm)
        self.assertEqual(crossed, {"A10X"})

    def test_no_number_without_a_face_and_none_beyond_1_6_s_of_disturbance(self):
        for name, seed in self.cases:
            s = stream(name, seed)
            for arm in ("A10M", "A10C", "A10S"):
                for t, c in enumerate(line(name, seed, arm)):
                    if c.state == "fresh":
                        self.assertTrue(s.face(t))
                        if c.strict:
                            self.assertTrue(any(s.cover(s.usable(c.start, t*RATE))[-BLOCK:]))

    def test_decisions_do_not_use_the_future(self):
        for name, seed, times in (("owner_like", 2, (15, 52, 55, 66, 70)), ("swap", 1, (30, 36, 41)), ("n_hunting", 0, (12, 47))):
            whole = synth.make(name, seed)
            for t in times:
                i = bisect_left(whole.times, t-1e-9)
                part = Stream(replace(whole, seconds=t, times=whole.times[:i], colors=[x[:i] for x in whole.colors],
                                      background=whole.background[:i], lost=[v for v in whole.lost if int(v[0]*10) <= t*10]))
                for arm in ("S20", "S8", "A10", "A10C", "A10S", "S20w"):
                    self.assertEqual(policies.decide(part, t, policies.ARMS[arm], SHARE), line(name, seed, arm)[t], (name, t, arm))

    def test_the_locked_candidate_is_unsafe_on_a_swap_and_confirmation_fixes_it(self):
        stale = {}
        for arm in ("S20", "A10M", "A10C"):
            stale[arm] = sum(bench.score_stale(stream("swap", seed), line("swap", seed, arm)) > 0 for seed in range(6))
        self.assertGreaterEqual(stale["A10M"], 5)
        self.assertLessEqual(stale["A10C"], stale["S20"])


class Generator(unittest.TestCase):
    def test_sessions_repeat_exactly_and_are_well_formed(self):
        for name, (_, seconds, pulse) in synth.SCENARIOS.items():
            a, b = synth.make(name, 7), synth.make(name, 7)
            self.assertEqual((a.times, a.colors, a.background, a.beats), (b.times, b.colors, b.background, b.beats))
            self.assertEqual({len(x) for x in a.colors}, {len(a.times)})
            self.assertTrue(all(20 < v < 250 for x in a.colors for v in x), name)
            self.assertTrue(all(0 < q-p <= .55 for p, q in zip(a.times, a.times[1:])), name)
            self.assertEqual(a.rate(30) is not None, pulse)

    def test_known_rates(self):
        s = tone(90)
        self.assertAlmostEqual(s.rate(20), 90)
        ramp = synth.make("ramp", 1)
        self.assertGreater(abs(ramp.rate(59)-ramp.rate(9)), 10)
        swap, picture = synth.make("swap", 0), synth.make("swap", 1)
        self.assertGreater(abs(swap.rate(59)-swap.rate(31)), 10)
        self.assertIsNone(picture.rate(59))

    def test_checks_left_out_of_the_port_never_fire(self):
        """color_jump needs a 95th percentile over 3 levels per frame, stale_chroma one under 0.005."""
        for name in synth.SCENARIOS:
            s = synth.make(name, 3)
            means = [[sum(v)/3 for v in zip(*s.colors[c::3])] for c in range(3)]
            for start in range(0, len(s.times)-599, 300):
                for x in means:
                    x = [sum(x[i:i+7])/7 for i in range(start, start+593)]
                    self.assertLess(sorted(abs(q-p) for p, q in zip(x, x[1:]))[562], 3, name)
                change = sorted(sum(abs((s.colors[3*r+1][i+1]-s.colors[3*r+1][i])-(s.colors[3*r][i+1]-s.colors[3*r][i]))
                                    for r in range(3))/3 for i in range(start, start+599))
                self.assertGreater(change[59], .005, name)


class Shipped(unittest.TestCase):
    """Answers of the shipped macpulse/features.py and webapp/public/camera.js, saved in parity.json."""

    def test_mac_gate(self):
        rows = json.loads((HERE/"parity.json").read_text())["mac"]
        same = close = both = 0
        for name, seed, t, want in rows:
            c = policies.fixed(stream(name, seed), t, 20, False)
            same += (c.rate is None) == (want is None)
            if c.rate is not None and want is not None:
                both += 1
                close += abs(c.rate-want) <= 1
        self.assertGreaterEqual(len(rows), 100)
        self.assertGreaterEqual(same/len(rows), .90)
        self.assertGreaterEqual(both, 30)
        self.assertGreaterEqual(close/both, .95)

    def test_web_gate(self):
        saved = json.loads((HERE/"parity.json").read_text())
        for bpm, noise, want in saved["web_tones"]:
            self.assertEqual(Stream(tone(bpm, noise)).web(10, 210), want)
        shown = [stream(name, seed).web(t*RATE-200, t*RATE) for name, seed, t, _ in saved["web"]]
        same = sum((x is None) == (w[3] is None) for x, w in zip(shown, saved["web"]))
        self.assertGreaterEqual(same/len(shown), .95)


class Scoring(unittest.TestCase):
    def test_exact_limits(self):
        self.assertEqual(bench.limits(0, 10), [0., .3085])
        self.assertEqual(bench.limits(10, 10), [.6915, 1.])
        self.assertEqual(bench.limits(5, 10), [.1871, .8129])

    def test_errors(self):
        self.assertTrue(bench.confused(120, 60))
        self.assertTrue(bench.confused(44, 88))
        self.assertFalse(bench.confused(75, 60))
        self.assertFalse(bench.confused(62, 60))
        got = bench.accuracy([(2, False, True), (-12, False, True), (60, True, False), (0, False, False)])
        self.assertEqual(got, dict(readings=4, mae=18.5, over10=.5, harmonic=.25))
        self.assertIsNone(bench.accuracy([])["mae"])

    def test_bootstrap_repeats_and_brackets(self):
        groups = [(k, 10) for k in range(10)]
        a, b = (bench.boot(groups, bench.ratio, Random(1), 500) for _ in range(2))
        self.assertEqual(a, b)
        self.assertTrue(a[0] < .45 < a[1])

    def test_thresholds_follow_the_locked_rule(self):
        saved = json.loads((HERE/"thresholds.json").read_text())
        self.assertEqual(saved["seeds"], [100, 139])
        last = 0
        for seconds in policies.LADDER:
            row, share = saved["check"][str(seconds)], saved["share"][str(seconds)]
            self.assertTrue(.35 <= share <= .8 and share >= last)
            self.assertLessEqual(row["accepted"], .01)
            self.assertLessEqual(max(row[n] for n in bench.NOISE[:3]), .02)
            last = share

    def test_small_run_fills_every_gate(self):
        data = dict(scores={}, windows={}, parts=[], bridge=[])
        for name in synth.SCENARIOS:
            s = stream(name, 1)
            data["scores"][name] = [bench.score(s, SHARE)]
            data["windows"][name] = bench.window_rows(s, SHARE)
        data["parts"] = bench.parts_rows(stream("still", 1))
        data["bridge"] = bench.bridge_rows(stream("expressions", 1)) or [(0., 0., 0., 0.)]
        out = bench.summarize(data, SHARE)
        self.assertEqual(set(out["gates"]["A10C"]), {f"G{i}" for i in (1, 2, 3, 4, 5, 6, 7, 8, 9, 11)})
        for v in out["scenarios"].values():
            for a in v["arms"].values():
                self.assertAlmostEqual(a["fresh"]+a["warmup"]+a["withheld"], 1, 3)
        json.dumps(out, allow_nan=False)


class Published(unittest.TestCase):
    """The committed numbers, and the README tables made from them."""

    @classmethod
    def setUpClass(cls):
        cls.out = json.loads((HERE/"results.json").read_text())
        cls.lines = (HERE/"README.md").read_text().splitlines()

    def row(self, start):
        found = [x for x in self.lines if x.startswith(start)]
        self.assertEqual(len(found), 1, start)
        return [x.strip().strip("*") for x in found[0].strip("|").split("|")]

    def test_a_scenario_repeats_the_committed_results(self):
        saved = self.out["scenarios"]["still"]
        first = self.out["seeds_from"]
        self.assertEqual((first, self.out["share"]), (bench.FINAL, {str(k): v for k, v in SHARE.items()}))
        rows = [bench.score(stream("still", seed), SHARE) for seed in range(first, first+saved["sessions"])]
        for arm in ("S20", "S8", "A10C", "A10S"):
            errors = [e for r in rows for e in r[arm]["errors"]]
            self.assertEqual(bench.accuracy(errors), saved["arms"][arm]["all"])
            self.assertAlmostEqual(sum(r[arm]["fresh"] for r in rows)/len(rows)/60, saved["arms"][arm]["fresh"], 4)

    def test_the_verdict(self):
        failed = {arm: [k for k, v in g.items() if not v["passed"]] for arm, g in self.out["gates"].items()}
        self.assertEqual(failed["A10C"], [])
        self.assertEqual(failed["A10S/S20"], [])
        self.assertEqual((failed["A10M"], failed["A10"]), (["G11"], ["G1"]))
        self.assertEqual((failed["A10S"], failed["A10Mw"]), (["G7", "G11"],)*2)
        self.assertLess(self.out["run"]["seconds"], 30)
        self.assertLess(self.out["run"]["peak_mb"], 200)

    def test_result_table(self):
        owner, swap = (self.out["scenarios"][n]["arms"] for n in ("owner_like", "swap"))
        for arm in ("S20", "S10", "A10", "M20", "A10M", "A10C"):
            _, fresh, warm, held, first, new, stale = self.row(("| **" if arm == "A10C" else "| ")+arm+", ")
            self.assertEqual([float(x) for x in (fresh, warm, held)],
                             [round(83*owner[arm][k], 1) for k in ("fresh", "warmup", "withheld")], arm)
            self.assertEqual(first, f"{owner[arm]['first']:g} s")
            self.assertEqual(stale, f"{swap[arm]['stale'][0]} of 12")
            if arm != "S20":
                got = self.out["pooled"][arm]["new"]
                self.assertEqual(new, f"{got['mae']:.2f}, {100*got['over10']:.1f}%")

    def test_stress_table(self):
        kinds = json.loads((HERE/"stress.json").read_text())["kinds"]
        for name, kind in (("As planned", "as planned"), ("Dim:", "dim"), ("Restless:", "restless"), ("Busy:", "busy")):
            _, today, candidate, bad = self.row("| "+name)
            arms = kinds[kind]
            self.assertEqual((today, candidate), tuple(f"{100*arms[a]['fresh']:.0f}%" for a in ("S20", "A10C")))
            new = arms["A10C"]["new"]
            self.assertEqual(bad, f"{round(new['over10']*new['readings'])} of {new['readings']}")
        self.assertEqual({tuple(kinds["alike"][a]["stale"][::2]) for a in ("S20", "A10C")}, {(8, 8)})


class Isolation(unittest.TestCase):
    def test_only_the_standard_library_and_no_way_out(self):
        allowed = {"ast", "bisect", "collections", "dataclasses", "functools", "itertools", "json", "math", "operator",
                   "pathlib", "random", "resource", "statistics", "sys", "threading", "time", "unittest"}
        for path in HERE.glob("*.py"):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    self.assertLessEqual({a.name.split(".")[0] for a in node.names}, allowed, path.name)
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    self.assertIn(node.module.split(".")[0], allowed, path.name)
                elif isinstance(node, ast.Attribute) and getattr(node.value, "id", "") == "threading":
                    self.assertEqual(node.attr, "active_count", path.name)


def ordered(reverse):
    loader = unittest.TestLoader()
    if reverse:
        loader.sortTestMethodsUsing = lambda a, b: (a < b)-(a > b)
    suites = list(loader.loadTestsFromModule(sys.modules[__name__]))
    return unittest.TestSuite(suites[::-1] if reverse else suites)


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(ordered("--reverse" in sys.argv))
    sys.exit(not result.wasSuccessful())
