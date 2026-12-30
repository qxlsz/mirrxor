"""Attacks on lag alignment v2 at 5e871ea. Plan and limits: AUDIT_PLAN.md, locked in 2431fa7.

Quick checks:  python3 -m unittest experiments.support.lag_alignment.test_lag_v2_audit
One family:    python3 -m experiments.support.lag_alignment.test_lag_v2_audit shape --json FILE
Families:      lag shape noise samples inputs web repairs, and after (post-hoc, no verdict)

Decisions come from the reviewed functions, unchanged. Tests marked expectedFailure state what
the apps need and v2 does not do. They turn into "unexpected success" once it does.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import resource
import shutil
import subprocess
import sys
import time
import unittest
from operator import mul
from pathlib import Path

from .alignment import (
    POLICY_SPECS,
    PolicyDecision,
    evaluate_policy,
    evaluate_ref_guard,
    hann_matched_reference,
)
from .benchmark import Accumulator, _evaluate_trial
from .scenarios import (
    PREWARM_S,
    REF_SIM_HZ,
    SCENARIO_BY_ID,
    RefSample,
    TrialData,
    _build_trajectory,
    _causal_boxcar_filter,
    _causal_gamma2_filter,
    _in_zones,
    _make_rng,
    _synthesize_colored_motion_noise,
    generate_trial,
)
from .spectral import FS_HZ, estimate_camera_window, hann_peak_bpm

HERE = Path(__file__).parent
REVIEWED = {  # SHA-256 at 5e871ea
    "README.md": "d13e7c268172559ff4fb06689372cb5f28e3843850b25ac7af7c033ca5150ae7",
    "__init__.py": "3996dce82bfd91418318aec50f8dd2a89d84b9bbb8046e9bdfaf41d37bdeb39f",
    "ablation_diagnostics.json": "3516f9e5d9fa8041d932fb5e1189af4795334419358da7fe3b20b28c20121cbc",
    "alignment.py": "866985f93ceeee7a6a4a03a88255fbc7ae7cb1ad92ed23217e991fbc21245cfe",
    "benchmark.py": "8e465ddef28c032f62a4bbe77ae0a5c86c0361a89c28dc272af0715da5761d9a",
    "results.json": "22c3d22c623102acc5b185dbbd3ea2df81580a04b91cd9f0894c941d227ac629",
    "results_v1_unseen_control.json": "a1e5c26ed2556a96b3fee29e30c00f18e3a0a983a45be4c8227338fbef8c4a77",
    "results_v2_prospective.json": "1079a7da597869f1b5417376a86a4ba160e7a2a6809193d5306fcf27b7829c10",
    "scenarios.py": "01d339b2a93125ef95af0c310421f50bd01146ee43a84f2c5415cb01e154eece",
    "spectral.py": "0c286b930a739927afd351bd1fb306954b9576a7724238c3975ea32ed2428173",
    "test_lag_alignment.py": "b97bec3a5dc7b2fc33e8caf21aa58cbe360edbe10245f5143351efb597ce5f07",
}

TRIALS, FIRST_SEED = 60, 40000
WINDOWS, FIRST_NOISE_SEED = 1500, 41000
REPAIR_OFFSET = 10000  # Repairs run on 50000+ and 51000+.
NEW, OLD = 0.045, 0.09  # Floor for a 10 s half: v2 and before.
WRONG_BPM = 2.0
TWO_PI = 2.0 * math.pi

POLICY = {p.policy_id.split("_")[0]: p for p in POLICY_SPECS}
RULES = {  # name: (policy, floor for halves, Watch guard on the moved 20 s window)
    "v2": ("P6", NEW, True),
    "v2 with old floor": ("P6", OLD, True),
    "v2 with old guard": ("P6", NEW, False),
    "v1": ("P6", OLD, False),
    "v2 without guard": ("P5", NEW, True),
    "calibrated": ("P7", NEW, True),
    "v2 with known lag": ("P8", NEW, True),
    "live today": ("P1", OLD, False),
    "delayed today": ("P2", OLD, False),
}


def changed_files():
    return [n for n, h in REVIEWED.items() if hashlib.sha256((HERE / n).read_bytes()).hexdigest() != h]


# --- Signals ---------------------------------------------------------------------------------


def uneven_filter(xs, rise_s, fall_s, dt):
    """v2's two-pole filter with one lag for rising and another for falling values."""
    up, down = (0.5 * s / (0.5 * s + dt) for s in (rise_s, fall_s))
    y1 = y2 = xs[0]
    out = []
    for x in xs:
        a = up if x > y1 else down
        y1 = a * y1 + (1.0 - a) * x
        a = up if y1 > y2 else down
        y2 = a * y2 + (1.0 - a) * y1
        out.append(y2)
    return out


def smooth(xs, lag, kernel):
    dt = 1.0 / REF_SIM_HZ
    if kernel == "uneven":
        return uneven_filter(xs, *lag, dt)
    return (_causal_boxcar_filter if kernel == "boxcar" else _causal_gamma2_filter)(xs, lag, dt)


class Case:
    """One synthetic session in v2's own TrialData, with its true heart rate and Watch trace."""

    def __init__(self, data, hr, zones, watch=None):
        self.data, self.hr, self.zones, self.watch = data, hr, zones, watch
        self._cameras = {}

    def camera(self, end, floor=NEW):
        if (end, NEW) not in self._cameras:
            self._cameras[end, NEW] = estimate_camera_window(
                self.data.cam_signal, end - 20.0, half_mass_density_min=NEW
            )
        new = self._cameras[end, NEW]
        # Whatever fails the lower floor also fails the higher one.
        if floor == NEW or not (new.spectral_ok and new.half_spectral_ok):
            return new
        if (end, floor) not in self._cameras:
            self._cameras[end, floor] = estimate_camera_window(
                self.data.cam_signal, end - 20.0, half_mass_density_min=floor
            )
        return self._cameras[end, floor]

    def truth(self, end):
        """True heart rate under the camera's Hann window."""
        w = [1.0 - math.cos(TWO_PI * i / 200.0) for i in range(201)]
        return sum(a * self.hr(end - 20.0 + 0.1 * i) for i, a in enumerate(w)) / sum(w)

    def per_reading(self):
        """v2's opportunities: one per Watch reading in the scoring zone."""
        top = math.floor(self.data.duration_s)
        clamp = lambda t: max(20, min(top, t))
        return [(a.time_s, a.bpm, clamp(math.ceil(a.time_s)), clamp(round(a.time_s + 10.0)))
                for a in self.data.anchors]

    def per_second(self):
        """One opportunity per camera window, as the apps produce them."""
        return [(float(m), 0.0, m + 10, m + 10) for lo, hi in self.zones
                for m in range(math.ceil(lo), math.floor(hi) + 1)]


def session(name, seed, rng, hr, *, seconds, zones, lag, kernel="gamma2", camera_noise=0.35,
            watch_noise=0.45, cadence=(3.8, 6.2), gaps=(), strap=False,
            ptt=lambda t: 0.0, sign=lambda t: 0.0, jump=None):
    """v2's generate_trial with lag, cadence and gaps left open. Same draws in the same order."""
    ptt_base = 0.0 if strap else rng.uniform(0.05, 0.15)
    calibrated = 0.0 if strap else max(0.0, (lag[1] if kernel == "uneven" else lag) + rng.uniform(-0.75, 0.75))

    a2, psi, phi = rng.uniform(0.15, 0.28), rng.uniform(0.0, TWO_PI), rng.uniform(0.0, TWO_PI)
    dt, wave, before = 1.0 / FS_HZ, [], hr(0.0)
    for i in range(int(round(seconds * FS_HZ)) + 1):
        now = hr(i * dt)
        if i:
            phi += TWO_PI / 60.0 * 0.5 * (before + now) * dt
        before = now
        wave.append(math.sin(phi) + a2 * math.sin(2.0 * phi + psi) + rng.gauss(0.0, camera_noise))

    skip = int(round(PREWARM_S * REF_SIM_HZ))
    total = skip + int(round(seconds * REF_SIM_HZ)) + 1
    raw = []
    for k in range(total):
        t = (k - skip) * (1.0 / REF_SIM_HZ)
        raw.append(hr(t - max(0.0, ptt_base + ptt(t))))
    seen = raw if strap else smooth(raw, lag, kernel)
    if jump:
        at, new_lag = jump
        cut = skip + int(round(at * REF_SIM_HZ))
        seen = seen[:cut] + smooth(raw, new_lag, kernel)[cut:]

    def watch(t):
        pos = (t + PREWARM_S) * REF_SIM_HZ
        i = int(math.floor(pos))
        if i <= 0:
            return seen[0]
        if i >= total - 1:
            return seen[-1]
        return seen[i] + (pos - i) * (seen[i + 1] - seen[i])

    times, bpms, anchors = [], [], []
    t = 0.0 if strap else rng.uniform(0.5, 4.5)
    while t <= seconds + (1e-9 if strap else 0.0):
        if not any(a <= t <= b for a, b in gaps):
            times.append(t)
            bpms.append(watch(t) + rng.gauss(0.0, watch_noise))
            if _in_zones(t, zones) and (not strap or int(round(t)) % 5 == 0):
                anchors.append(RefSample(t, bpms[-1], sign(t)))
        t = round(t + 1.0, 6) if strap else t + rng.uniform(*cadence)
    shown_lag = 0.0 if strap else (lag[1] if kernel == "uneven" else lag)
    data = TrialData(name, seed, seconds, strap, shown_lag, calibrated, kernel, ptt_base,
                     wave, times, bpms, anchors)
    return Case(data, hr, zones, watch)


def v2_case(name, seed, index, *, base, alternate=True, **changes):
    """A v2 scenario with some of its settings replaced."""
    spec, rng = SCENARIO_BY_ID[base], _make_rng(name, seed)
    hr, ptt, sign, cam, ref, cadence, gaps, lag, kernel, _ = _build_trajectory(
        spec, rng, index, balanced_lag_kernels=True)
    if alternate and spec.group != "lag_grid" and base != "stress_adversarial_bursts":
        kernel = ("gamma2", "boxcar")[index // 2 % 2]
    kw = dict(seconds=spec.duration_s, zones=spec.scoring_zones, lag=lag, kernel=kernel, camera_noise=cam,
              watch_noise=ref, cadence=cadence, gaps=gaps, ptt=ptt, sign=sign, strap=spec.is_ecg)
    kw.update(changes)
    return session(name, seed, rng, hr, **kw)


def bump(t, centre, width, height):
    u = (t - centre) / (0.5 * width)
    return 0.0 if abs(u) >= 1.0 else 0.5 * height * (1.0 + math.cos(math.pi * u))


# Lag attacks

def strap_rest(seed, i):
    return v2_case("strap_rest", seed, i, base="steady_hrv_noisy", strap=True, lag=0.0, watch_noise=0.15)


def strap_as_watch(seed, i):
    return v2_case("strap_as_watch", seed, i, base="ramp_0p25", lag=0.0)


def slow_watch_ramp(seed, i):
    return v2_case("slow_watch_ramp", seed, i, base="ramp_0p25", lag=15.0)


def slow_watch_burst(seed, i):
    return v2_case("slow_watch_burst", seed, i, base="stress_adversarial_bursts", lag=(0.0, 15.0)[i % 2])


def lag_jump(seed, i):
    rng = _make_rng("lag_jump", seed)
    sign = 1.0 if i % 2 == 0 else -1.0
    slope = sign * rng.uniform(0.15, 0.24)
    start = rng.uniform(72.0, 82.0) if sign > 0 else rng.uniform(102.0, 112.0)
    f, p = rng.uniform(0.22, 0.28), rng.uniform(0.0, TWO_PI)
    before, after = ((0.0, 15.0), (15.0, 0.0))[i // 2 % 2]
    return session("lag_jump", seed, rng, lambda t: start + slope * t + 0.8 * math.sin(TWO_PI * f * t + p),
                   seconds=100.0, zones=((25.0, 75.0),), lag=before, jump=(50.0, after),
                   kernel=("gamma2", "boxcar")[i // 4 % 2], sign=lambda t: sign)


# Shape attacks

DIPS = (38.0, 68.0)


def dips(name, seed, i, lag=(4.0, 10.0), kernel=None, **changes):
    rng = _make_rng(name, seed)
    if kernel is None:
        lag, kernel = rng.uniform(*lag), ("gamma2", "boxcar")[i % 2]
    rest, f, p = rng.uniform(66.0, 82.0), rng.uniform(0.22, 0.28), rng.uniform(0.0, TWO_PI)
    shape = [(c, rng.uniform(10.0, 16.0), -rng.uniform(8.0, 14.0)) for c in DIPS]

    def hr(t):
        return rest + sum(bump(t, *s) for s in shape) + 0.9 * math.sin(TWO_PI * f * t + p)

    return session(name, seed, rng, hr, seconds=100.0, zones=((25.0, 80.0),), lag=lag, kernel=kernel, **changes)


def one_dip(seed, i):
    return dips("one_dip", seed, i)


def one_dip_slow_watch(seed, i):
    return dips("one_dip_slow_watch", seed, i, lag=(10.0, 15.0))


def one_dip_uneven_watch(seed, i):
    return dips("one_dip_uneven_watch", seed, i, lag=(3.0, 15.0), kernel="uneven")


def breathing(name, seed, i, cycle, swing):
    rng = _make_rng(name, seed)
    lag = rng.uniform(4.0, 10.0)
    rest, w, a = rng.uniform(62.0, 84.0), TWO_PI / rng.uniform(*cycle), rng.uniform(*swing)
    p, q = rng.uniform(0.0, TWO_PI), rng.uniform(0.0, TWO_PI)
    return session(name, seed, rng, lambda t: rest + a * (math.sin(w * t + p) + 0.25 * math.sin(2.0 * w * t + q)),
                   seconds=100.0, zones=((25.0, 75.0),), lag=lag, kernel=("gamma2", "boxcar")[i % 2])


def guided_breathing(seed, i):
    return breathing("guided_breathing", seed, i, (16.0, 19.0), (4.0, 8.0))


def resonance_breathing(seed, i):
    return breathing("resonance_breathing", seed, i, (9.0, 11.0), (5.0, 10.0))


# Sample attacks

def lost_reading(seed, i):
    """The one_dip session of the same seed without the reading at each low point of the Watch trace."""
    case = one_dip(seed, i)
    data = case.data
    drop = set()
    for centre in DIPS:
        low = min((centre + 0.1 * k for k in range(251)), key=case.watch)
        drop.add(min(data.ref_times, key=lambda t: abs(t - low)))
    kept = [(t, b) for t, b in zip(data.ref_times, data.ref_bpms) if t not in drop]
    data.ref_times, data.ref_bpms = [t for t, _ in kept], [b for _, b in kept]
    data.anchors = [a for a in data.anchors if a.time_s not in drop]
    return case


def long_gaps(seed, i):
    rng = _make_rng("long_gaps/gaps", seed)
    gaps = [(s, s + rng.uniform(12.0, 15.0)) for s in (rng.uniform(32.0, 42.0), rng.uniform(62.0, 72.0))]
    return v2_case("long_gaps", seed, i, base="watch_workout_gaps", gaps=gaps)


# --- Noise windows ---------------------------------------------------------------------------


def motion(rng, radius, n=600, centre=None):
    """v2's coloured noise with a free pole radius."""
    w = TWO_PI * ((rng.uniform(65.0, 140.0) if centre is None else centre) / 60.0) / FS_HZ
    c1, c2, y1, y2, out = 2.0 * radius * math.cos(w), radius * radius, 0.0, 0.0, []
    for _ in range(300 + n):
        y1, y2 = c1 * y1 - c2 * y2 + rng.gauss(0.0, 1.0), y1
        out.append(y1)
    return unit(out[300:])


def unit(x):
    m = sum(x) / len(x)
    s = math.sqrt(sum((v - m) ** 2 for v in x) / len(x))
    return [(v - m) * (1.0 / s) for v in x]


def pink(rng, n=600):
    """1/f noise by Paul Kellet's filter."""
    poles = (0.99886, 0.99332, 0.96900, 0.86650, 0.55000, -0.7616)
    gains = (0.0555179, 0.0750759, 0.1538520, 0.3104856, 0.5329522, -0.0168980)
    b, last, out = [0.0] * 6, 0.0, []
    for _ in range(3000 + n):
        w = rng.gauss(0.0, 1.0)
        b = [p * v + g * w for p, v, g in zip(poles, b, gains)]
        out.append(sum(b) + last + 0.5362 * w)
        last = 0.115926 * w
    return unit(out[3000:])


def brown(rng, n=600):
    out, y = [], 0.0
    for _ in range(n):
        y += rng.gauss(0.0, 1.0)
        out.append(y)
    return unit(out)


def speck(rng, x):
    return [v + 0.30 * rng.gauss(0.0, 1.0) for v in x]


NOISE = {
    "white": lambda rng: [rng.gauss(0.0, 1.0) for _ in range(600)],
    "motion_46": lambda rng: speck(rng, motion(rng, 0.92)),
    "motion_23": lambda rng: speck(rng, motion(rng, 0.96)),
    "motion_14": lambda rng: speck(rng, motion(rng, 0.975)),
    "motion_9": lambda rng: speck(rng, motion(rng, 0.985)),
    "pink": lambda rng: speck(rng, pink(rng)),
    "brown": lambda rng: speck(rng, brown(rng)),
}
CALM = ([0.0, 5.0, 10.0, 15.0, 20.0, 25.0, 30.0], [72.0, 72.4, 71.8, 72.2, 71.9, 72.3, 72.1])


def weak_pulse(rng):
    """v2's low-SNR heart rate beside motion of about its own strength. Returns wave and readings."""
    rest, a, f = rng.uniform(60.0, 88.0), rng.uniform(1.5, 2.5), rng.uniform(0.18, 0.28)
    drift, p = rng.uniform(-0.04, 0.04), rng.uniform(0.0, TWO_PI)
    a2, psi, phi = rng.uniform(0.15, 0.28), rng.uniform(0.0, TWO_PI), rng.uniform(0.0, TWO_PI)
    offset = rng.choice((-1.0, 1.0)) * rng.uniform(12.0, 30.0)
    other = motion(rng, 0.96, centre=min(165.0, max(55.0, rest + offset)))
    level = rng.uniform(0.8, 1.4) * math.sqrt(0.5 * (1.0 + a2 * a2))
    wave = []
    for i in range(600):
        t = i / FS_HZ
        phi += TWO_PI / 60.0 * (rest + drift * (t - 10.0) + a * math.sin(TWO_PI * f * t + p)) / FS_HZ
        wave.append(math.sin(phi) + a2 * math.sin(2.0 * phi + psi) + level * other[i] + rng.gauss(0.0, 1.0))
    return wave, (CALM[0], [rest + drift * (t - 17.0) + rng.gauss(0.0, 0.70) for t in CALM[0]])


# --- Decisions and counting ------------------------------------------------------------------

REJECTED = PolicyDecision(False, "audit", None, None, None)


def judge(policy, camera, times, bpms, *, new_guard=True, strap=False, calibrated=7.0, anchor=None, causal=None):
    """The reviewed decision, unchanged."""
    return evaluate_policy(
        POLICY[policy], anchor_time=camera.window_mid if anchor is None else anchor[0],
        anchor_bpm=0.0 if anchor is None else anchor[1], cam_causal=causal or camera, cam_mid=camera,
        ref_times=times, ref_bpms=bpms, is_ecg=strap, tau_bench_cal=calibrated,
        align_ref_guard_to_hann_window=new_guard)


def decide(case, rule, opportunity, readings=None):
    policy, floor, new_guard = RULES[rule]
    t, bpm, causal, middle = opportunity
    d = case.data
    times, bpms = readings or (d.ref_times, d.ref_bpms)
    # Only the live rule reads the window that ends at the reading.
    camera = case.camera(causal if policy == "P1" else middle, floor)
    return judge(policy, camera, times, bpms, new_guard=new_guard, strap=d.is_ecg,
                 calibrated=d.tau_bench_cal, anchor=(t, bpm))


def is_wrong(decision):
    return decision.accepted and not abs(decision.error_bpm) <= WRONG_BPM


class Tally:
    """Counts per trial. Intervals resample whole trials."""

    def __init__(self):
        self.rows = []

    def add(self, decisions):
        ok = [d for d in decisions if d.accepted]
        self.rows.append((len(decisions), len(ok), sum(map(is_wrong, ok)), sum(abs(d.error_bpm) for d in ok)))

    @staticmethod
    def rates(rows):
        n, ok, bad, err = (sum(c) for c in zip(*rows))
        return {"accepted": 100.0 * ok / n, "wrong": 100.0 * bad / n,
                "wrong of accepted": 100.0 * bad / ok if ok else 0.0, "mean error": err / ok if ok else 0.0}

    def result(self):
        rng = random.Random(1)
        draws = [self.rates(rng.choices(self.rows, k=len(self.rows))) for _ in range(2000)]
        out = {"n": sum(r[0] for r in self.rows), "n accepted": sum(r[1] for r in self.rows),
               "n wrong": sum(r[2] for r in self.rows)}
        for k, v in self.rates(self.rows).items():
            xs = sorted(d[k] for d in draws)
            out[k] = (v, xs[49], xs[1949])
        return out


def wilson(k, n):
    z, p = 1.959964, k / n
    m = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return 100.0 * p, 100.0 * max(0.0, m - h), 100.0 * min(1.0, m + h)


PAIR = {"wrong": 4.0, "wrong of accepted": 10.0}
G2 = {"accepted": 15.0, "wrong of accepted": 10.0, "mean error": 1.25}
G3 = {"accepted": 75.0, "wrong of accepted": 5.0}
NC3 = {"wrong": 2.0, "wrong of accepted": 5.0, "mean error": 1.0}


def verdict(result, limits):
    """Worst of PASS, OPEN and FAIL. "accepted" is a lower limit for pairs and an upper one for noise."""
    worst = "PASS"
    for key, limit in limits.items():
        value, low, high = result[key]
        floor = key == "accepted" and "wrong" in result
        beyond, clear = (value < limit, high < limit) if floor else (value > limit, low > limit)
        if beyond:
            worst = "FAIL" if clear or worst == "FAIL" else "OPEN"
    return worst


def fmt(x):
    return f"{x[0]:.1f} [{x[1]:.1f}, {x[2]:.1f}]" if x[0] >= 10 else f"{x[0]:.2f} [{x[1]:.2f}, {x[2]:.2f}]"


LOCKED_RULES = tuple(r for r in RULES if r != "v2 with known lag")


def attack(make, seeds, *, clock="per_reading", rules=LOCKED_RULES):
    """Run every rule over the sessions of one attack. Also returns who is off, for v2."""
    tallies, off = {r: Tally() for r in rules}, []
    for i, seed in enumerate(seeds):
        case = make(seed, i)
        chances = getattr(case, clock)()
        for rule in rules:
            decisions = [decide(case, rule, c) for c in chances]
            tallies[rule].add(decisions)
            if rule == "v2":
                off += [(d.cam_bpm - case.truth(c[3]), d.ref_bpm - case.truth(c[3]))
                        for d, c in zip(decisions, chances) if is_wrong(d)]
    out = {rule: t.result() for rule, t in tallies.items()}
    if off:
        out["wrong pairs, mean distance from truth"] = {
            "camera": sum(abs(c) for c, _ in off) / len(off), "reference": sum(abs(r) for _, r in off) / len(off)}
    return out


def show(name, out, limits):
    a = out["v2"]
    print(f"{name:22s} {verdict(a, limits):4s} n={a['n']} accepted={fmt(a['accepted'])} wrong={fmt(a['wrong'])} "
          f"of accepted={fmt(a['wrong of accepted'])} mean error={fmt(a['mean error'])}")
    for rule, r in out.items():
        if rule != "v2" and "accepted" in r:
            print(f"    {rule:20s} accepted={r['accepted'][0]:5.1f} wrong={r['wrong'][0]:5.2f} "
                  f"of accepted={r['wrong of accepted'][0]:5.1f} mean error={r['mean error'][0]:.2f}")
    if "wrong pairs, mean distance from truth" in out:
        print("    wrong pairs, mean distance from truth:",
              {k: round(v, 2) for k, v in out["wrong pairs, mean distance from truth"].items()})


def run_pairs(attacks, seeds, clock="per_reading", rules=LOCKED_RULES):
    report = {}
    for make, limits in attacks:
        out = report[make.__name__] = attack(make, seeds, clock=clock, rules=rules)
        out["verdict"] = verdict(out["v2"], limits)
        show(make.__name__, {k: v for k, v in out.items() if k != "verdict"}, limits)
    return report


LAG = ((strap_rest, G3), (strap_as_watch, G2), (slow_watch_ramp, G2), (slow_watch_burst, PAIR), (lag_jump, PAIR))
SHAPE = tuple((f, PAIR) for f in (one_dip, guided_breathing, resonance_breathing, one_dip_slow_watch,
                                  one_dip_uneven_watch))


def run_lag(n, first, *_):
    return run_pairs(LAG, range(first, first + n))


def run_shape(n, first, *_):
    return run_pairs(SHAPE, range(first, first + n))


def noise_window(wave, readings=CALM):
    """v2, v2 with the old floor, and the halves check the web app makes today."""
    new = estimate_camera_window(wave, 0.0, half_mass_density_min=NEW)
    v2 = judge("P6", new, *readings)
    old, today = None, False
    if new.spectral_ok and new.half_spectral_ok and (new.tight_half_gate_ok or new.legacy_half_gate_ok):
        strict = estimate_camera_window(wave, 0.0, half_mass_density_min=OLD)
        old, today = judge("P6", strict, *readings), strict.half_spectral_ok and strict.legacy_half_gate_ok
    return new, v2, old, today


def run_noise(_, __, n, first):
    report = {}
    limits = {"white": {"accepted": 1.0, "cost": 1.0}, "motion_46": {"accepted": 3.0, "cost": 1.5}}
    for name, make in NOISE.items():
        k = cost = shipped = apart = 0
        for seed in range(first, first + n):
            new, v2, old, today = noise_window(make(_make_rng(name, seed)))
            shipped += today
            if v2.accepted:
                k += 1
                cost += not old.accepted
                apart += max(abs(new.bpm_h1 - new.bpm_full), abs(new.bpm_h2 - new.bpm_full)) > 5.0
        r = {"n": n, "accepted": wilson(k, n), "cost": wilson(cost, n), "today": wilson(shipped, n),
             "accepted with a half over 5 BPM from the full window": apart}
        r["verdict"] = verdict(r, limits.get(name, {"cost": 1.5}))
        report[name] = r
        print(f"{name:22s} {r['verdict']:4s} n={n} accepted={fmt(r['accepted'])} cost={fmt(r['cost'])} "
              f"today={fmt(r['today'])} half off full={apart}")
    tallies = {r: Tally() for r in ("v2", "v2 with old floor")}
    for seed in range(first, first + n):
        wave, readings = weak_pulse(_make_rng("weak_pulse_in_motion", seed))
        _, v2, old, _ = noise_window(wave, readings)
        tallies["v2"].add([v2])
        tallies["v2 with old floor"].add([old or REJECTED])
    out = {r: t.result() for r, t in tallies.items()}
    show("weak_pulse_in_motion", out, NC3)
    report["weak_pulse_in_motion"] = {**out, "verdict": verdict(out["v2"], NC3)}
    return report


def run_samples(n, first, *_):
    seeds = range(first, first + n)
    report = run_pairs(((lost_reading, PAIR), (long_gaps, {"wrong": 3.0})), seeds, "per_second",
                       ("v2", "v2 with old floor", "v2 with old guard", "v1", "v2 without guard", "calibrated"))
    for make in (one_dip, lost_reading):  # Per dip: does any window centred within 10 s give a wrong pair?
        hit = 0
        for i, seed in enumerate(seeds):
            case = make(seed, i)
            bad = [c[0] for c in case.per_second() if is_wrong(decide(case, "v2", c))]
            hit += sum(any(abs(m - centre) <= 10.0 for m in bad) for centre in DIPS)
        report[f"dips with a wrong accepted pair, {make.__name__}"] = wilson(hit, 2 * n)
        print(f"dips that leave at least one wrong accepted pair, {make.__name__}: {fmt(wilson(hit, 2 * n))} %")
    sparse = Tally()
    for i, seed in enumerate(seeds):
        case = v2_case("sparse", seed, i, base="steady_calm", cadence=(8.0, 10.0))
        sparse.add([decide(case, "v2", c) for c in case.per_second()])
    report["calm, a reading every 8 to 10 s"] = sparse.result()
    print("calm, a reading every 8 to 10 s: accepted", fmt(sparse.result()["accepted"]))
    return report


# --- Input checks ----------------------------------------------------------------------------


def late_reading(rows, rng):
    k = rng.randrange(5, len(rows) - 5)
    return rows[:k] + [rows[k + 1], rows[k]] + rows[k + 2:]


def backlog(rows, rng):
    size = rng.randint(3, 6)
    k = rng.randrange(4, len(rows) - size - 3)
    return rows[:k] + rows[k + size:k + size + 3] + rows[k:k + size] + rows[k + size + 3:]


def resend(rows, rng):
    return [r for row in rows for r in [row] * (2 if rng.random() < 0.5 else 1)]


def spoil(rows, k, kind):
    t, b = rows[k]
    bad = {"NaN BPM": (t, math.nan), "infinite BPM": (t, math.inf), "NaN time": (math.nan, b)}[kind]
    return rows[:k] + [bad] + rows[k + 1:], rows[:k] + rows[k + 1:]


def silent(damaged, clean):
    """Accepted although the clean list is rejected, or with a reference that moved by over 0.5 BPM."""
    return damaged.accepted and not (clean.accepted and abs(damaged.ref_bpm - clean.ref_bpm) <= 0.5)


def run_inputs(_, first, *__):
    report = {}
    count = {}

    def compare(name, case, chances, damaged, clean):
        for policy in ("v2", "calibrated"):
            c = count.setdefault((name, policy), [0, 0, 0, 0])
            for chance in chances:
                bad = decide(case, policy, chance, damaged(chance) if callable(damaged) else damaged)
                good = decide(case, policy, chance, clean)
                c[0] += 1
                c[1] += bad.accepted
                c[2] += silent(bad, good)
                c[3] += bad.accepted and not math.isfinite(bad.ref_bpm)

    split = lambda rows: ([t for t, _ in rows], [b for _, b in rows])
    for i, seed in enumerate(range(first, first + 20)):
        case = v2_case("short_burst_transient", seed, i, base="short_burst_transient", alternate=False)
        rows, chances = list(zip(case.data.ref_times, case.data.ref_bpms)), case.per_second()
        rng = _make_rng("inputs", seed)
        for damage in (late_reading, backlog):
            compare(damage.__name__, case, chances, split(damage(rows, rng)), split(rows))
        k = rng.randrange(6, len(rows) - 4)
        for kind in ("NaN BPM", "infinite BPM", "NaN time"):
            damaged, clean = spoil(rows, k, kind)
            compare(f"not_finite, {kind}", case, chances, split(damaged), split(clean))
        compare("early_call", case, chances,
                lambda c: split([r for r in rows if r[0] <= c[3]]), split(rows))
        far = v2_case("resend", seed, i, base="short_burst_transient", cadence=(8.0, 10.0), alternate=False)
        rows = list(zip(far.data.ref_times, far.data.ref_bpms))
        compare("resend", far, far.per_second(), split(resend(rows, rng)), split(rows))
    for (name, policy), (n, ok, changed, nonsense) in count.items():
        report[f"{name} / {policy}"] = {"windows": n, "accepted": ok, "silent changes": changed,
                                        "non-finite reference": nonsense, "verdict": "FAIL" if changed else "PASS"}
        print(f"{name:28s} {policy:11s} {'FAIL' if changed else 'PASS'} windows={n} accepted={ok} "
              f"silent changes={changed} non-finite reference={nonsense}")
    return report


# --- The web app's estimator -----------------------------------------------------------------

_TABLES = {}


def web_peak(wave, floor=OLD):
    """Port of peak() in webapp/public/camera.js: whole BPM from 30 to 210, None when unclear."""
    n = len(wave)
    if n not in _TABLES:
        steps = [math.pi * b / 900.0 for b in range(30, 211)]
        _TABLES[n] = ([0.5 - 0.5 * math.cos(TWO_PI * i / (n - 1)) for i in range(n)],
                      [([math.cos(s * i) for i in range(n)], [math.sin(s * i) for i in range(n)]) for s in steps])
    taper, waves = _TABLES[n]
    m = sum(wave) / n
    x = [(v - m) * w for v, w in zip(wave, taper)]
    power = [sum(map(mul, x, c)) ** 2 + sum(map(mul, x, s)) ** 2 for c, s in waves]
    best = max(power)
    k = power.index(best)
    rival = max(p for i, p in enumerate(power) if abs(i - k) > 10)
    return None if best < 1.6 * rival or best < floor * sum(power) or best <= 0 else k + 30


def web_camera(wave):
    """(BPM, v2's rule, v2's rule as JavaScript reads it without a null check, today's rule)."""
    full = web_peak(wave)
    if full is None or not 55 <= full <= 165:
        return None, False, False, False
    a, b = (web_peak(h, NEW) for h in (wave[:300], wave[300:]))
    careless = abs((b or 0) - (a or 0)) <= 2.5  # null - null is 0 in JavaScript.
    v2 = careless and a is not None and b is not None
    today = all(p is not None and abs(p - full) <= 5 for p in (web_peak(h) for h in (wave[:300], wave[300:])))
    return full, v2, careless, today


def shipped_peak(waves):
    """The real peak() from camera.js, run in node without helper threads."""
    source = (HERE.parents[2] / "webapp/public/camera.js").read_text(encoding="utf-8")
    body = source[source.index("function peak(wave)"):source.index("function estimate(")]
    script = ("const mean = x=>x.reduce((s,v)=>s+v,0)/x.length\n" + body +
              "const w = JSON.parse(require('fs').readFileSync(0))\n"
              "console.log(JSON.stringify([w.map(peak), Math.abs(peak(w[0].map(()=>0)) - peak(w[0].map(()=>0))) <= 2.5]))")
    done = subprocess.run(["node", "--single-threaded", "-e", script], input=json.dumps(waves),
                          capture_output=True, text=True, timeout=30, check=True)
    return json.loads(done.stdout)


def run_web(n, first, *noise):
    report = {}
    windows, first_noise = min(500, noise[0]), noise[1]
    for name in ("motion_46", "motion_23", "motion_14", "motion_9"):
        got = [web_camera(NOISE[name](_make_rng(name, s))) for s in range(first_noise, first_noise + windows)]
        r = report[name] = {k: wilson(sum(g[j] for g in got), windows)
                            for j, k in ((1, "v2"), (2, "v2 without a null check"), (3, "today"))}
        print(f"{name:22s} n={windows} " + " ".join(f"{k}={fmt(v)}" for k, v in r.items()))
    for make in (one_dip, guided_breathing):
        count = {"v2": [0, 0, 0], "today": [0, 0, 0]}
        for i, seed in enumerate(range(first, first + min(40, n))):
            case = make(seed, i)
            d = case.data
            for t, bpm, _, end in case.per_reading():
                full, v2, _, today = web_camera(d.cam_signal[(end - 20) * 30:end * 30])
                ref = hann_matched_reference(d.ref_times, d.ref_bpms, end - 20.0, float(end), 7.0)
                guard = evaluate_ref_guard(d.ref_times, d.ref_bpms, end - 13.0, end + 7.0, pre_s=0.0, post_s=0.0)
                for key, ok, against in (("v2", v2 and ref.ok and guard.ok, ref.bpm), ("today", today, bpm)):
                    count[key][0] += 1
                    count[key][1] += ok
                    count[key][2] += ok and abs(full - against) > WRONG_BPM
        report[make.__name__] = count
        print(make.__name__, {k: f"{w} wrong of {a} accepted of {t}" for k, (t, a, w) in count.items()})
    return report


# --- Repairs ---------------------------------------------------------------------------------


def middle_agrees(wave, start, camera):
    """R2: a third 10 s spectrum over the middle, all three within 2.5 BPM."""
    i = int(round(start * FS_HZ)) + 150
    third = hann_peak_bpm(wave[i:i + 300], nfft=512, mass_density_min=NEW)
    if not third.valid:
        return False
    xs = (camera.bpm_h1, third.bpm, camera.bpm_h2)
    return max(xs) - min(xs) <= 2.5


def no_long_step(times, start):
    inside = [t for t in times if start + 7.0 <= t <= start + 27.0]
    return all(b - a <= 8.0 for a, b in zip(inside, inside[1:]))


def repaired(case, chance):
    """v2's decision and the same decision under R1, R2 and R3."""
    base = decide(case, "v2", chance)
    if not base.accepted:
        return base, base, base, base
    start, camera = chance[3] - 20.0, case.camera(chance[3])
    r2 = middle_agrees(case.data.cam_signal, start, camera)
    return (base, base if camera.legacy_half_gate_ok else REJECTED, base if r2 else REJECTED,
            base if r2 and no_long_step(case.data.ref_times, start) else REJECTED)


def strap_means(case):
    """R4: 5 s means of the strap for the guard."""
    d, bins = case.data, {}
    for t, b in zip(d.ref_times, d.ref_bpms):
        bins.setdefault(int(t // 5), []).append((t, b))
    rows = [(sum(t for t, _ in v) / len(v), sum(b for _, b in v) / len(v)) for v in bins.values()]
    return [t for t, _ in rows], [b for _, b in rows]


def run_repairs(n, first, windows, first_noise):
    report, names = {}, ("v2", "R1", "R2", "R3")
    seeds = range(first + REPAIR_OFFSET, first + REPAIR_OFFSET + n)
    keep = [(b, lambda s, i, b=b: v2_case(b, s, i, base=b)) for b in
            ("steady_calm", "steady_hrv_noisy", "ramp_0p25", "stress_low_snr_cardiac")]
    hard = [(f.__name__, f) for f in (one_dip, guided_breathing, resonance_breathing, one_dip_slow_watch,
                                      one_dip_uneven_watch, slow_watch_burst, lost_reading)]
    for name, make in hard + keep:
        tallies = {r: Tally() for r in names}
        for i, seed in enumerate(seeds):
            case = make(seed, i)
            chances = case.per_second() if name == "lost_reading" else case.per_reading()
            for r, decisions in zip(names, zip(*(repaired(case, c) for c in chances))):
                tallies[r].add(decisions)
        out = report[name] = {r: t.result() for r, t in tallies.items()}
        for r in names:
            out[r]["verdict"] = verdict(out[r], PAIR)
        print(f"{name:24s}" + " | ".join(f"{r} {out[r]['verdict']} acc {out[r]['accepted'][0]:.1f} "
              f"wrong {out[r]['wrong'][0]:.2f} ({out[r]['wrong of accepted'][0]:.1f})" for r in names))
    for name in ("motion_46", "motion_23", "motion_14", "motion_9"):
        k = dict.fromkeys(names[:3], 0)
        for seed in range(first_noise + REPAIR_OFFSET, first_noise + REPAIR_OFFSET + windows):
            wave = NOISE[name](_make_rng(name, seed))
            camera, v2, _, _ = noise_window(wave)
            if v2.accepted:
                k["v2"] += 1
                k["R1"] += camera.legacy_half_gate_ok
                k["R2"] += middle_agrees(wave, 0.0, camera)
        report[name] = {r: wilson(v, windows) for r, v in k.items()}
        print(f"{name:24s}" + " | ".join(f"{r} {fmt(v)}" for r, v in report[name].items()))
    before, after = Tally(), Tally()
    for i, seed in enumerate(seeds):
        case = strap_rest(seed, i)
        means = strap_means(case)
        a, b = [], []
        for c in case.per_reading():
            a.append(decide(case, "v2", c))
            pair = judge("P5", case.camera(c[3]), case.data.ref_times, case.data.ref_bpms, strap=True)
            guard = evaluate_ref_guard(*means, c[3] - 20.0, float(c[3]), pre_s=0.0, post_s=0.0)
            b.append(pair if guard.ok else REJECTED)
        before.add(a)
        after.add(b)
    report["strap_rest"] = {"v2": before.result(), "R4": after.result()}
    for r, t in report["strap_rest"].items():
        print(f"strap_rest {r}: accepted={fmt(t['accepted'])} of accepted wrong={fmt(t['wrong of accepted'])}")
    return report


# --- After the locked run: why, and how far --------------------------------------------------


def with_lag(make, lag):
    """The same heart rate as an attack, seen by a Watch with this lag or, at None, by a declared strap."""
    def build(seed, i):
        old = make(seed, i)
        d, rng = old.data, _make_rng(f"{make.__name__}/after", seed)
        extra = dict(strap=True, watch_noise=0.15) if lag is None else {}
        return session(d.scenario_id, seed, rng, old.hr, seconds=d.duration_s, zones=old.zones, lag=lag or 0.0,
                       kernel=("gamma2", "boxcar")[i // 2 % 2], **extra)
    build.__name__ = f"{make.__name__}, " + ("declared strap" if lag is None else f"lag {lag:g} s")
    return build


def run_after(n, first, *_):
    seeds, report = range(first, first + n), {}
    for make in (one_dip, one_dip_uneven_watch, one_dip_slow_watch):  # Where in the dip do wrong pairs sit?
        near, far = [0, 0], [0, 0]
        for i, seed in enumerate(seeds):
            case = make(seed, i)
            for c in case.per_reading():
                bucket = near if min(abs(c[3] - 10 - x) for x in DIPS) <= 2.5 else far
                bucket[0] += is_wrong(decide(case, "v2", c))
                bucket[1] += 1
        report[f"{make.__name__}, wrong pairs by window centre"] = {"within 2.5 s of the dip": near, "elsewhere": far}
        print(f"{make.__name__:22s} wrong: {near[0]} of {near[1]} centred within 2.5 s of a dip, {far[0]} of {far[1]} elsewhere")
    by_lag = {0.0: [0, 0], 15.0: [0, 0]}
    for i, seed in enumerate(seeds):
        case = slow_watch_burst(seed, i)
        for d in (decide(case, "v2", c) for c in case.per_reading()):
            by_lag[case.data.tau_watch_true][0] += is_wrong(d)
            by_lag[case.data.tau_watch_true][1] += d.accepted
    report["slow_watch_burst, wrong of accepted by lag"] = by_lag
    print("slow_watch_burst, wrong of accepted:", ", ".join(f"{w} of {k} at {t:g} s" for t, (w, k) in by_lag.items()))
    known = ("v2", "v2 with known lag")
    report.update(run_pairs(((f, PAIR) for f in (strap_as_watch, slow_watch_ramp, slow_watch_burst, one_dip,
                                                 one_dip_slow_watch, guided_breathing)), seeds, rules=known))
    report.update(run_pairs(((with_lag(f, 12.0), PAIR) for f in (slow_watch_ramp, slow_watch_burst, one_dip,
                                                                guided_breathing)), seeds, rules=known))
    report.update(run_pairs(((with_lag(f, None), PAIR) for f in (slow_watch_ramp, slow_watch_burst, one_dip,
                                                                guided_breathing)), seeds,
                            rules=("v2", "v2 without guard")))
    return report


# --- Quick checks ----------------------------------------------------------------------------


def quiet(hr, lag, *, strap=False, kernel="gamma2"):
    """A noise-free session with a reading every 5 s."""
    return session("quiet", 6000, _make_rng("quiet", 6000), hr, seconds=80.0, zones=((25.0, 60.0),), lag=lag,
                   kernel=kernel, camera_noise=0.0, watch_noise=0.0, cadence=(5.0, 5.0), strap=strap)


MIDDLE = (40.0, 0.0, 50, 50)  # The camera window from 30 to 50 s.


class HarnessIsFaithful(unittest.TestCase):
    def test_reviewed_files_are_those_of_5e871ea(self):
        if changed_files():
            self.skipTest(f"Changed since the audit, AUDIT_REPORT.md no longer describes: {changed_files()}")

    def test_sessions_equal_v2_generator(self):
        for i, name in enumerate(("steady_calm", "ramp_0p25", "orthostatic_stand", "short_burst_transient",
                                  "watch_workout_gaps", "ecg_zero_lag_control", "stress_adversarial_bursts")):
            mine = v2_case(name, 6000 + i, i, base=name, alternate=False).data
            theirs = generate_trial(name, 6000 + i, i, balanced_lag_kernels=True)
            for field in ("cam_signal", "ref_times", "ref_bpms", "anchors", "tau_bench_cal", "is_ecg"):
                self.assertEqual(getattr(mine, field), getattr(theirs, field), (name, field))

    def test_counts_equal_v2_accounting(self):
        case = v2_case("short_burst_transient", 6001, 1, base="short_burst_transient", alternate=False)
        for rule, (policy, floor, new_guard) in RULES.items():
            theirs = {p.policy_id: Accumulator() for p in POLICY_SPECS}
            _evaluate_trial(case.data, POLICY_SPECS, theirs, half_mass_density_min=floor,
                            align_ref_guard_to_hann_window=new_guard)
            a, mine = theirs[POLICY[policy].policy_id], Tally()
            mine.add([decide(case, rule, c) for c in case.per_reading()])
            self.assertEqual(mine.rows[0][:3], (a.n_opp, a.n_accepted, a.n_gt2), rule)
            self.assertAlmostEqual(mine.rows[0][3], sum(a.abs_errors), places=9)

    def test_motion_noise_equals_v2_noise(self):
        mine = NOISE["motion_46"](random.Random(6000))
        for a, b in zip(mine, _synthesize_colored_motion_noise(600, random.Random(6000))):
            self.assertAlmostEqual(a, b, places=9)

    def test_limits_are_read_as_locked(self):
        r = {"accepted": (70.0, 60.0, 80.0), "wrong": (5.0, 3.0, 7.0), "wrong of accepted": (20.0, 11.0, 30.0)}
        self.assertEqual(verdict(r, {"wrong": 5.0}), "PASS")
        self.assertEqual(verdict(r, {"wrong": 4.0}), "OPEN")
        self.assertEqual(verdict(r, {"wrong": 4.0, "wrong of accepted": 10.0}), "FAIL")
        self.assertEqual(verdict(r, {"accepted": 75.0}), "OPEN")
        self.assertEqual(verdict(r, {"accepted": 85.0}), "FAIL")
        self.assertEqual(verdict({"accepted": (3.0, 2.0, 4.0), "cost": (2.0, 1.6, 2.5)}, {"cost": 1.5}), "FAIL")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_web_port_equals_shipped_peak(self):
        waves = [quiet(lambda t: 72.0, 7.0).data.cam_signal[:600]]
        waves += [NOISE[n](random.Random(6000 + k)) for k in range(3) for n in ("motion_9", "white")]
        waves += [w[:300] for w in waves]
        shipped, nulls_agree = shipped_peak(waves)
        self.assertEqual([web_peak(w) for w in waves], shipped)
        self.assertTrue(nulls_agree)  # Two failed halves pass Math.abs(a - b) <= 2.5 unless null is checked.


class WhatHolds(unittest.TestCase):
    def test_slow_ramp_is_right_for_lags_of_4_to_10_s(self):
        for lag in (4.0, 7.0, 10.0):
            d = decide(quiet(lambda t: 70.0 + 0.24 * t, lag), "v2", MIDDLE)
            self.assertTrue(d.accepted)
            self.assertLess(abs(d.error_bpm), 0.8)

    def test_v2_refuses_white_noise(self):
        self.assertFalse(any(noise_window(NOISE["white"](_make_rng("white", s)))[1].accepted
                             for s in range(6000, 6050)))

    def test_v2_refuses_a_reading_that_is_not_finite(self):
        d = quiet(lambda t: 72.0, 7.0).data
        rows = list(zip(d.ref_times, d.ref_bpms))
        k = next(i for i, (t, _) in enumerate(rows) if t > 44.0)
        camera = estimate_camera_window(d.cam_signal, 30.0, half_mass_density_min=NEW)
        for kind in ("NaN BPM", "infinite BPM", "NaN time"):
            damaged, _ = spoil(rows, k, kind)
            self.assertFalse(judge("P6", camera, *map(list, zip(*damaged))).accepted, kind)


class NeededBeforeIntegration(unittest.TestCase):
    """Each states what the apps need. AUDIT_REPORT.md has the rates."""

    def assertRightOrRejected(self, d, limit=WRONG_BPM):
        self.assertFalse(d.accepted and not abs(d.error_bpm) <= limit, d)

    @unittest.expectedFailure
    def test_dip_in_the_middle_of_the_window(self):
        for lag in (8.0, 10.0):
            self.assertRightOrRejected(decide(quiet(lambda t: 72.0 + bump(t, 40.0, 14.0, -10.0), lag), "v2", MIDDLE))

    @unittest.expectedFailure
    def test_guided_breathing(self):
        case = quiet(lambda t: 72.0 + 6.0 * math.cos(TWO_PI * (t - 40.0) / 17.5), 8.0)
        self.assertRightOrRejected(decide(case, "v2", MIDDLE))

    @unittest.expectedFailure
    def test_lag_of_0_or_15_s_on_the_steepest_allowed_ramp(self):
        for lag in (0.0, 15.0):
            self.assertRightOrRejected(decide(quiet(lambda t: 70.0 + 0.24 * t, lag), "v2", MIDDLE), 1.25)

    @unittest.expectedFailure
    def test_chest_strap_at_rest_is_usable(self):
        case = quiet(lambda t: 70.0 + 3.0 * math.sin(TWO_PI * 0.2 * t) + math.sin(TWO_PI * 0.1 * t), 0.0, strap=True)
        self.assertTrue(any(decide(case, "v2", c).accepted for c in case.per_reading()))

    @unittest.expectedFailure
    def test_new_floor_costs_little_on_narrow_motion(self):
        extra = 0
        for s in range(6000, 6100):
            _, v2, old, _ = noise_window(NOISE["motion_9"](_make_rng("motion_9", s)))
            extra += v2.accepted and not old.accepted
        self.assertLessEqual(extra, 1.5)

    @unittest.expectedFailure
    def test_hole_of_10_s_in_the_middle_is_refused(self):
        self.assertFalse(hann_matched_reference([9.0, 12.0, 22.0, 25.0], [72.0] * 4, 0.0, 20.0, 7.0).ok)

    @unittest.expectedFailure
    def test_a_copy_is_not_a_third_reading(self):
        self.assertFalse(hann_matched_reference([14.0, 20.0], [72.0] * 2, 0.0, 20.0, 7.0).ok)
        self.assertFalse(hann_matched_reference([14.0, 20.0, 20.0], [72.0] * 3, 0.0, 20.0, 7.0).ok)

    @unittest.expectedFailure
    def test_no_answer_before_the_watch_window_ends(self):
        # Camera window 0 to 20 s, Watch window 7 to 27 s, asked at 20 s.
        self.assertFalse(hann_matched_reference([9.0, 14.0, 19.0], [72.0] * 3, 0.0, 20.0, 7.0).ok)

    @unittest.expectedFailure
    def test_order_of_delivery_does_not_matter(self):
        case = quiet(lambda t: 72.0 + bump(t, 40.0, 12.0, 14.0), 7.0)
        rows = list(zip(case.data.ref_times, case.data.ref_bpms))
        for k in range(len(rows) - 1):
            late = rows[:k] + [rows[k + 1], rows[k]] + rows[k + 2:]
            for c in case.per_second():
                got = decide(case, "v2", c, tuple(map(list, zip(*late))))
                self.assertFalse(silent(got, decide(case, "v2", c)), (rows[k], c[0]))

    @unittest.expectedFailure
    def test_calibrated_policy_refuses_nan(self):
        d = quiet(lambda t: 72.0, 7.0).data
        k = next(i for i, t in enumerate(d.ref_times) if t > 44.0)
        d.ref_bpms[k] = math.nan
        self.assertFalse(judge("P7", estimate_camera_window(d.cam_signal, 30.0, half_mass_density_min=NEW),
                               d.ref_times, d.ref_bpms).accepted)


# --- Command line ----------------------------------------------------------------------------


def main(argv=None):
    families = {"lag": run_lag, "shape": run_shape, "noise": run_noise, "samples": run_samples,
                "inputs": run_inputs, "web": run_web, "repairs": run_repairs, "after": run_after}
    ap = argparse.ArgumentParser(description="Run one family of the locked audit attacks.")
    ap.add_argument("family", choices=families)
    ap.add_argument("--json", type=Path, help="also write the numbers here")
    ap.add_argument("--rehearse", action="store_true", help="few trials on unit-test seeds, not the locked ones")
    a = ap.parse_args(argv)
    if changed_files():
        sys.exit(f"Not the reviewed code, differs from 5e871ea: {', '.join(changed_files())}")
    if a.json and a.json.resolve().parent == HERE.resolve():
        sys.exit("Write results outside the reviewed folder")
    began = time.process_time()
    sizes = (4, 6000, 40, 6000) if a.rehearse else (TRIALS, FIRST_SEED, WINDOWS, FIRST_NOISE_SEED)
    report = families[a.family](*sizes)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (2**20 if sys.platform == "darwin" else 2**10)
    print(f"{a.family}: {time.process_time() - began:.1f} s CPU, {rss:.0f} MB")
    if a.json:
        a.json.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
