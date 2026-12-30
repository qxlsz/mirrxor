"""Second-order probes and regression tests of D7_multi_axis_guard, as locked in D7_AUDIT_PLAN.md at 22e152d.

    python3 experiments/shared_noise_guard/test_d7_audit.py                   regression tests on a few seeds each
    D7_AUDIT_GATE=1 python3 experiments/shared_noise_guard/test_d7_audit.py   the same tests as a gate for a later guard
    D7_AUDIT_GATE=1 python3 experiments/shared_noise_guard/test_d7_audit.py --repaired   the gate on D7 plus repairs
    python3 experiments/shared_noise_guard/test_d7_audit.py --probe blind     one probe group at full size

By default a test in `Defects` passes when the defect shows up as reported in D7_AUDIT_REPORT.md. As a gate it demands
the limit from the plan. Every window is made from a seed. The reviewed modules are imported and never changed.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
import dataclasses
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import time
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
if __package__ in (None, ""):
    sys.path.insert(0, str(HERE.parents[1]))

from experiments.shared_noise_guard import discriminators as dis  # noqa: E402
from experiments.shared_noise_guard import dsp  # noqa: E402
from experiments.shared_noise_guard import run_benchmark as bench  # noqa: E402
from experiments.shared_noise_guard import scenarios as sc  # noqa: E402
from experiments.shared_noise_guard import test_d6_audit as d6  # noqa: E402
from experiments.shared_noise_guard import test_d7_prospective as pro  # noqa: E402

FS, N, DC, TAU = dsp.FS, dsp.N_FRAMES, sc.BASE_RGB, sc.TWO_PI
GATE = os.environ.get("D7_AUDIT_GATE") == "1"
SEEDS, SWEEP = range(71000, 71300), range(72000, 72100)
STRONG, FAINT = (0.008, 0.016), (0.0030, 0.0075)
BASE = "pos_moderate_snr"
PULSE_CHROMA = math.hypot(d6.dot((0.35, 1.0, 0.22), d6.E1), d6.dot((0.35, 1.0, 0.22), d6.E2))

# D7's conditions, read from evaluate_d7. `passes` must agree with the guard on every window.
RULES = {
    "wall veto": lambda e: not (e.d7_bg_present and e.d7_bg_snr >= 14.0 and (
        e.d7_bg_coh_post >= 0.72 or (e.d7_bg_coh_raw >= 0.70 and e.d7_bg_eta < 0.35))),
    "snr": lambda e: e.d7_snr >= 12.0,
    "lsnr": lambda e: e.d7_lsnr >= 6.0,
    "sub_agree": lambda e: e.d7_sub_agree >= 4,
    "sub_snr_2nd": lambda e: e.d7_sub_snr_2nd >= 3.5,
    "plv8": lambda e: e.d7_plv8 >= 0.78,
    "ecoh8": lambda e: e.d7_ecoh8 >= 0.68,
    "a_nb": lambda e: e.d7_a_nb >= 0.48,
    "q_crest": lambda e: e.d7_max_q_crest <= 2.98,
    "h34": lambda e: not (e.d7_h34 > 0.14 and e.d7_snr >= 35.0),
    "rho_chrom": lambda e: e.d7_rho_chrom >= 0.04,
    "illum_flicker": lambda e: not (e.d7_rho_chrom < 0.13 and e.d7_illum_snr >= 55.0),
    "angle": lambda e: not 142.0 < e.d7_angle_deg < 178.0,
    "second oscillator": lambda e: e.d7_bg_present or not (e.d7_rival_snr >= 25.0 and e.d7_snr >= 150.0),
    "brighter than colour": lambda e: e.d7_bg_present or not (
        e.d7_illum_snr > 1.05 * e.d7_snr and e.d7_illum_snr >= 1500.0 and e.d7_a_norm >= 0.0070),
    "screen": lambda e: e.d7_bg_present or not (e.d7_rho_chrom > 0.62 and e.d7_zp_norm >= 0.0040),
    "amplitude": lambda e: e.d7_bg_present or (e.d7_zp_norm <= 0.0056 and e.d7_a_norm <= 0.0120),
    "amplitude, patch": lambda e: not e.d7_bg_present or (e.d7_zp_norm <= 0.0150 and e.d7_a_norm <= 0.0250),
    "c_pair": lambda e: e.d7_c_pair >= 0.82,
    "pair_snr": lambda e: e.d7_min_pair_snr >= 4.5,
    "chrom_cos": lambda e: e.d7_min_chrom_cos >= 0.58,
    "rgb_cos": lambda e: not (e.d7_min_rgb_cos < 0.45 and e.d7_illum_snr >= 12.0),
}


def blockers(ev):
    """The conditions of D7 that this window misses."""
    if not ((ev.d7_chrom_amp >= 1e-5 or ev.amp >= 1e-4) and 55.0 <= ev.d7_bpm <= 165.0):
        return ["flat or out of band"]
    return [name for name, rule in RULES.items() if not rule(ev)]


def rng_for(probe, seed):
    digest = hashlib.sha256(f"d7_audit:v1:{probe}:{seed}".encode("ascii")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


# ---------------------------------------------------------------- light on a face and on the wall behind it

FACES = ((96.6, 19.0), (109.6, 6.0), (115.5, 11.1))        # pulse angles on real faces, as in the D6 audit


def green(rng):
    return d6.tilted(rng, 0.30)


def face_colour(rng):
    """As much light change as the author's pulse, turned to an angle measured on real faces."""
    mean, spread = rng.choice(FACES)
    return d6.turned(d6.pulse_colour(rng), rng.gauss(mean, spread))


def slow_red_led(rng):
    """120 Hz ripple of a lamp whose red phosphor is too slow to follow. Green and blue follow."""
    return rng.uniform(0.15, 0.40), 1.0, rng.uniform(0.90, 1.10)


@dataclasses.dataclass
class Light:
    """A periodic light like the author's lamp: rate, drift in 20 s, second harmonic, phases, size, gains, colour."""
    rate: float
    drift: float
    h2: float
    phi0: float
    phi2: float
    size: float
    gains: list
    colour: tuple

    def angles(self, shift):
        times = [i * (1.0 / FS) + shift for i in range(N)]
        return [TAU * (self.rate * t + self.drift * (t * t / 40.0 - t * 0.5)) / 60.0 + self.phi0 for t in times]

    def change(self, shift=0.0):
        """Relative change per channel, `shift` seconds later."""
        wave = [math.sin(a) + self.h2 * math.sin(2.0 * a + self.phi2) for a in self.angles(shift)]
        return [[self.size * w * v for v in wave] for w in self.colour]


class TurningHue(Light):
    """The channels are 120 degrees out of step. `colour` holds their phases, `h2` the shared brightness."""

    def change(self, shift=0.0):
        turns = [complex(math.cos(p) + self.h2, math.sin(p)) for p in self.colour]
        scale = self.size * PULSE_CHROMA / math.sqrt(sum(abs(sum(a * z for a, z in zip(axis, turns))) ** 2
                                                         for axis in (d6.E1, d6.E2)))
        angles = self.angles(shift)
        return [[scale * (math.sin(a + p) + self.h2 * math.sin(a)) for a in angles] for p in self.colour]


def light(rng, colour, strength=STRONG, away=(), rates=(70.0, 140.0), drift=(-1.5, 1.5), h2=(0.10, 0.25), kind=Light):
    """One light. The draws come in the author's order. It stays 15 BPM away from the rates in `away`."""
    weights, rate = colour(rng), rng.uniform(*rates)
    while any(abs(rate - other) < 15.0 for other in away):
        rate = rng.uniform(*rates)
    shape = rng.uniform(*drift), rng.uniform(*h2), rng.uniform(0.0, TAU), rng.uniform(-0.6, 0.6)
    return kind(rate, *shape, rng.uniform(*strength), [rng.uniform(0.85, 1.15) for _ in range(3)], weights)


def turning_phases(rng):
    way = rng.choice((-1, 1))
    return tuple(way * c * TAU / 3.0 + math.radians(rng.uniform(-20.0, 20.0)) for c in range(3))


def lit(rng, lights, face=None):
    """A face under lights. Without `face` it is bare skin with sensor noise, like the author's."""
    rel = [[[0.0] * N for _ in range(3)] for _ in range(3)]
    for one in lights:
        for c, change in enumerate(one.change()):
            for r, gain in enumerate(one.gains):
                rel[r][c] = [x + gain * v for x, v in zip(rel[r][c], change)]
    if face is None:
        return d6.with_noise(rel, rng)
    return [[[v * (1.0 + x) for v, x in zip(face[r][c], rel[r][c])] for c in range(3)] for r in range(3)]


def wall(rng, lights=(), k=None, shift=0.0, tint=(1.0, 1.0, 1.0)):
    """The author's wall patch (test_d7_prospective._make_bg_wall) under any number of lights.

    k      change on the wall divided by the change on the face, per light. The author draws it from 0.5 to 1.5
    shift  seconds by which the wall runs ahead of the face
    tint   factor per channel that comes from other steady light at the wall
    """
    level = [rng.uniform(60.0, 210.0) for _ in range(3)]
    slow, slow_amp, own = sc._slow_drift(rng, 0.06, 0.25), rng.uniform(0.001, 0.004), rng.uniform(0.50, 1.50)
    rel = [[0.0] * N for _ in range(3)]
    for j, one in enumerate(lights):
        gain = own if k is None else k[j]
        for c, change in enumerate(one.change(shift)):
            rel[c] = [x + gain * tint[c] * v for x, v in zip(rel[c], change)]
    return [[level[c] * (1.0 + x + slow_amp * d) + rng.gauss(0.0, 0.22) for x, d in zip(rel[c], slow)]
            for c in range(3)]


def laptop_share(rng):
    """Light that reaches the wall, divided by light on the face, for a screen near the face."""
    return (rng.uniform(0.45, 0.70) / rng.uniform(1.2, 3.5)) ** 2


def other_steady_light(rng):
    low, high = math.log(0.4), math.log(2.5)
    return math.exp(rng.uniform(low, high)), 1.0, math.exp(rng.uniform(low, high))


# What the wall patch shows. `rng` draws the wall itself and `odd` what is odd about it, so walls differ in one thing.
def lit_wall(rng, odd, one):
    return wall(rng, [one])


def unlit_wall(rng, odd, one):
    return wall(rng)


def black_patch(rng, odd, one):
    return [[0.0] * N for _ in range(3)]


def white_patch(rng, odd, one):
    return [[255.0] * N for _ in range(3)]


def laptop_wall(rng, odd, one):
    return wall(rng, [one], k=[laptop_share(odd)])


def wall_at(share):
    return lambda rng, odd, one: wall(rng, [one], k=[share])


def row_lag(rng, odd, one):
    return wall(rng, [one], shift=odd.uniform(-0.033, 0.033))


def any_phase(rng, odd, one):
    return wall(rng, [one], shift=odd.uniform(-0.5, 0.5) * 60.0 / one.rate)


def any_phase_tinted(rng, odd, one):
    return wall(rng, [one], shift=odd.uniform(-0.5, 0.5) * 60.0 / one.rate, tint=other_steady_light(odd))


BLIND = {"unlit wall": unlit_wall, "black patch": black_patch, "white patch": white_patch}


def scene(tag, colour, strength=STRONG, live=False, patches=None, source=rng_for):
    """Windows under one light, each with several patches. The face is the same for all of them."""
    def make(seed):
        rng = source(tag, seed)
        true, face = d6.positive(BASE, seed) if live else (None, None)
        one = light(rng, colour, strength, away=(true,) if live else ())
        face = lit(rng, [one], face)
        state, out = rng.getstate(), {}
        for name, patch in (patches or {}).items():
            rng.setstate(state)
            out[name] = patch(rng, rng_for(f"{tag} patch", seed), one)
        return true, face, out
    return make


def second_light(live):
    """W5. A weak lamp reaches wall and face, a screen only the face."""
    def make(seed):
        rng = rng_for("W5", seed)
        true, face = d6.positive(BASE, seed) if live else (None, None)
        near = light(rng, d6.screen, away=(true,) if live else ())
        room = light(rng, d6.screen, (0.001, 0.003), away=(near.rate, true) if live else (near.rate,))
        face = lit(rng, [near, room], face)
        return true, face, {"sees the weak lamp only": wall(rng, [room])}
    return make


def two_lights(seed):
    """W6. A screen and a lamp, both on the face and on the wall, each with its own strength there."""
    rng = rng_for("W6", seed)
    true, face = d6.positive(BASE, seed)
    near = light(rng, d6.screen, away=(true,))
    room = light(rng, green, away=(near.rate, true))
    face = lit(rng, [near, room], face)
    k = [rng.uniform(0.5, 1.5), rng.uniform(0.5, 1.5)]
    return true, face, {"sees both": wall(rng, [near, room], k=k)}


def skin_in_patch(share):
    """W7. Part of the patch shows the face."""
    def make(seed):
        rng, (true, face) = rng_for("W7", seed), d6.positive(BASE, seed)
        plain = wall(rng)
        mixed = [[(1.0 - share) * w + share * (a + b + e) / 3.0 for w, a, b, e in
                  zip(plain[c], face[0][c], face[1][c], face[2][c])] for c in range(3)]
        return true, face, {f"{share:.0%} skin": mixed}
    return make


def moving_wall(seed):
    """W8. Something moves behind the user. The face does not see it."""
    rng, (true, face) = rng_for("W8", seed), d6.positive(BASE, seed)
    one = light(rng, d6.screen, rates=(55.0, 165.0))
    return true, face, {"moves": wall(rng, [one], k=[1.0])}


def dark_wall(rng):
    """W9. 16 pixels at a level of 3 to 20, rounded to 8 bits. The noise is half white and half 1/f."""
    out = []
    for _ in range(3):
        level, slow = rng.uniform(3.0, 20.0), d6.pink(sc._gauss_vec(rng, N, 0.22))
        out.append([sum(max(0, round(level + s + rng.gauss(0.0, 0.88))) for _ in range(16)) / 16.0 for s in slow])
    return out


def dark_skin(suite, part):
    """W9. A weak pulse, or none at part = 0, before two kinds of quiet wall."""
    def make(seed):
        true, face = d6.positive(suite, seed, pulse=part)
        patches = {"author's wall": wall(rng_for("W9 wall", seed)), "dark wall": dark_wall(rng_for("W9 dark", seed))}
        return (true if part else None), face, patches
    return make


def turning_hue(seed):
    """L4. No pulse turns its hue."""
    rng = rng_for("L4", seed)
    one = light(rng, turning_phases, FAINT, h2=(0.8, 2.0), kind=TurningHue)
    face = lit(rng, [one])
    return None, face, {"laptop": laptop_wall(rng, rng_for("L4 patch", seed), one)}


@contextmanager
def true_rate(low, high):
    """The author's pulse windows with another range of true rates. Every other draw stays."""
    def source(scenario, seed):
        digest = hashlib.sha256(f"shared_noise_guard:v1:{scenario}:{seed}".encode("ascii")).digest()
        rng = d6.Knob(int.from_bytes(digest[:8], "big"))
        rng.swap = {(58.0, 152.0): (low, high)}
        return rng
    with mock.patch.object(sc, "_make_rng", source):
        yield


def screen_at_double(seed):
    """L5. A faint screen at twice the pulse rate."""
    with true_rate(58.0, 72.0):
        true, face = d6.positive(BASE, seed)
    rng = rng_for("L5", seed)
    rate = 2.0 * true + rng.uniform(-10.0, 10.0)
    one = light(rng, d6.screen, FAINT, rates=(rate, rate))
    face = lit(rng, [one], face)
    return true, face, {"laptop": laptop_wall(rng, rng_for("L5 patch", seed), one)}


# ---------------------------------------------------------------- noise, motion and rate-following

def glide_for(seed):
    """0.5 to 1.5 BPM per second, up or down."""
    rng = rng_for("glide", seed)
    return rng.uniform(0.5, 1.5) * rng.choice((-1, 1))


def quiet(seed):
    return {"quiet wall": wall(rng_for("quiet wall", seed))}


def gliding_noise(seed, slope=None, source=rng_for, radius=0.98):
    """N1. The D6 audit's narrowband noise with a pitch that glides. A slope of 0 gives its window."""
    slope, rng = glide_for(seed) if slope is None else slope, source("S10", seed)
    hz = rng.uniform(65.0, 145.0) / 60.0
    lag = round(rng.uniform(0.0, 40.0) / 360.0 * FS / hz)

    def noise(n):
        x, y, out = 0.0, 0.0, []
        for t in range(600 + n):
            pitch = hz + slope * (max(t - 600, 0) / FS - 10.0) / 60.0
            x, y = y, 2.0 * radius * math.cos(TAU * pitch / FS) * y - radius * radius * x + rng.gauss(0.0, 1.0)
            if t >= 600:
                out.append(y)
        scale = 1.0 / max(dsp.std_pop(out), 1e-9)
        return [v * scale for v in out]

    common, mix = [noise(N + 8) for _ in range(3)], []
    for _ in range(3):
        row = [rng.gauss(0.0, 1.0) for _ in range(3)]
        mix.append([v / (math.sqrt(d6.dot(row, row)) or 1.0) for v in row])
    size, cube = rng.uniform(0.0035, 0.0065), []
    for r in range(3):
        late, own = [s[8 - r * lag:] for s in common], [noise(N) for _ in range(3)]
        cube.append([[DC[c] * (1.0 + size * 0.5 * sum(m * (late[k][i] + own[k][i]) for k, m in enumerate(mix[c])))
                      + rng.gauss(0.0, 0.20) for i in range(N)] for c in range(3)])
    return None, cube, quiet(seed)


def gliding_nod(seed, slope=None, source=rng_for):
    """N2. The D6 audit's nod over redder skin (S5) with a pace that glides. A slope of 0 gives its window."""
    slope = glide_for(seed) if slope is None else slope

    def cycles(rng, per_minute, spread):
        phase, out = rng.random(), []
        length = 60.0 / (per_minute - 10.0 * slope) * rng.gauss(1.0, spread)
        for i in range(N):
            out.append(phase)
            phase += 1.0 / (FS * length)
            if phase >= 1.0:
                phase, length = phase - 1.0, 60.0 / (per_minute + slope * (i / FS - 10.0)) * rng.gauss(1.0, spread)
        return out
    with mock.patch.object(d6, "cycles", cycles), mock.patch.object(d6, "rng_for", source):
        return None, d6.nod(1)(seed)[1], quiet(seed)


def gliding_led(seed):
    """N3. The ripple of a slow-red LED while the frame rate drifts."""
    slope, rng = glide_for(seed), rng_for("L3", seed)
    one = light(rng, slow_red_led, FAINT, drift=(20.0 * slope, 20.0 * slope))
    face = lit(rng, [one])
    return None, face, {"lit wall": wall(rng, [one])}


def covered(make, tag):
    """N4 and N5. One region shows flat skin with sensor noise."""
    def covered_window(seed):
        rng, cube = rng_for(f"covered {tag}", seed), list(make(seed))
        cube[rng.randrange(3)] = [[DC[c] + rng.gauss(0.0, 0.22) for _ in range(N)] for c in range(3)]
        return None, cube, quiet(seed)
    return covered_window


def chewing(seed):
    """N6. The nod's colours, but both cheeks move alike and the forehead moves less."""
    rng = rng_for("N6", seed)
    phase = d6.cycles(rng, rng.uniform(56.0, 130.0), rng.uniform(0.03, 0.08))
    h2, phi2 = rng.uniform(0.1, 0.3), rng.uniform(0.0, TAU)
    wave = [math.sin(TAU * p) + h2 * math.sin(2.0 * TAU * p + phi2) for p in phase]
    shade, slide, colour = rng.uniform(0.002, 0.010), rng.uniform(0.001, 0.005), d6.pulse_colour(rng)
    gloss, gloss_sign, slide_sign = shade * rng.uniform(0.0, 0.3), rng.choice((-1, 1)), rng.choice((-1, 1))
    rel = []
    for r in range(3):
        part = rng.uniform(0.0, 0.5) if r == 0 else 1.0
        a, b = shade * rng.uniform(0.6, 1.4) * part, gloss * rng.uniform(0.6, 1.4) * part * gloss_sign
        q = slide * rng.uniform(0.5, 1.5) * part * slide_sign
        rel.append([[(a + b * d6.GLOSS[c] + q * colour[c]) * w for w in wave] for c in range(3)])
    return None, d6.with_noise(rel, rng), quiet(seed)


# ---------------------------------------------------------------- rates at the edge, and good pulses

def heart(low, high, suite="pos_clean", **stress):
    """H1 and H3. The author's pulse with a true rate between `low` and `high`."""
    def make(seed):
        with true_rate(low, high):
            true, face = d6.positive(suite, seed, **stress)
        return true, face, quiet(seed)
    return make


def filmed(seed, bpm, fps, frames=None):
    """H2 and I4. A moderate pulse as a camera with `fps` frames per second sees it, with the same noise per second."""
    rng, p, n = rng_for("H2", seed), d6.MODERATE, frames or round(20.0 * fps)
    at, grid = [i / fps for i in range(n)], [i / FS for i in range(N)]
    drift, h2 = rng.uniform(-p["drift"], p["drift"]), rng.uniform(*p["h2"])
    phi0, phi2, mod, colour = rng.uniform(0, TAU), rng.uniform(-0.6, 0.6), rng.uniform(*p["mod"]), d6.pulse_colour(rng)
    beat = [TAU * (bpm * t + drift * (t * t / 40.0 - t * 0.5)) / 60.0 + phi0 for t in at]
    slow = d6.interp(at, grid, sc._slow_drift(rng, 0.08, 0.28))
    clutter = d6.interp(at, grid, sc._bandlimited_noise(rng))
    slow_amp, clutter_amp = rng.uniform(0.0025, 0.0045), rng.uniform(*p["light"])
    tilt, cube = [1.0 + rng.uniform(-0.10, 0.10) for _ in range(3)], []
    for _ in range(3):
        gain, shade, sway = rng.uniform(*p["gain"]), rng.uniform(0.80, 1.20), rng.uniform(0.55, 1.45)
        cube.append([[DC[c] * (1.0 + mod * gain * colour[c] * (math.sin(b) + h2 * math.sin(2.0 * b + phi2))
                               + clutter_amp * shade * tilt[c] * i + slow_amp * sway * s)
                      + rng.gauss(0.0, p["sensor"] * math.sqrt(fps / FS)) for b, i, s in zip(beat, clutter, slow)]
                     for c in range(3)])
    return bpm, cube


def paced_breathing(live):
    """H4. 21 regular breaths per minute with a strong third harmonic at 63."""
    def make(seed):
        rng = rng_for("H4", seed)
        phase, third, turn = d6.cycles(rng, 21.0, rng.uniform(0.0, 0.01)), rng.uniform(0.15, 0.30), rng.uniform(0, TAU)
        wave = [(-math.cos(math.pi * p / 0.4) if p < 0.4 else math.cos(math.pi * (p - 0.4) / 0.6))
                + third * math.sin(3.0 * TAU * p + turn) for p in phase]
        shade, blood, colour = rng.uniform(0.005, 0.020), rng.uniform(0.0005, 0.003), d6.pulse_colour(rng)
        rel = []
        for _ in range(3):
            a, q = shade * rng.uniform(0.7, 1.3), blood * rng.uniform(0.7, 1.3)
            rel.append([[(a + q * colour[c]) * w for w in wave] for c in range(3)])
        if not live:
            return None, d6.with_noise(rel, rng), quiet(seed)
        true, face = d6.positive(BASE, seed)
        return true, [[[v * (1.0 + x) for v, x in zip(face[r][c], rel[r][c])] for c in range(3)] for r in range(3)], \
            quiet(seed)
    return make


def cut_normal(rng, mean, spread, low, high):
    while True:
        value = rng.gauss(mean, spread)
        if low <= value <= high:
            return value


def breathing_swing(seed):
    """J3. The heart rate swings with the breath as much as it did in 635 students (Mortola 2024)."""
    rng = rng_for("J3", seed)
    swing = cut_normal(rng, 4.3, 2.6, 1.0, 10.0), cut_normal(rng, 13.8, 4.0, 7.0, 22.0) / 60.0, rng.uniform(0.0, TAU)
    return (*d6.positive("pos_clean", seed, swing=swing), quiet(seed))


def bright_pulse(low, high):
    """J2. A clean pulse with this much of its energy in plain brightness, at any phase."""
    def make(seed):
        rng = rng_for("J2", seed)
        grey = rng.uniform(low, high), rng.uniform(-math.pi, math.pi)
        return (*d6.positive("pos_clean", seed, grey=grey), quiet(seed))
    return make


def strong_pulse(times):
    """J1."""
    return lambda seed: (*d6.positive("pos_clean", seed, pulse=times), quiet(seed))


def plain(make):
    """A generator of the D6 audit, which returns (true rate, face)."""
    return lambda seed: (*make(seed), {})


# ---------------------------------------------------------------- scoring

def chain_module():
    """The reviewed module without the proxy's `common` gate, compiled in memory by the D6 audit's helper."""
    try:
        return d6.without_common_gate()
    except AssertionError:
        if GATE:
            return dis                          # a later guard may have rewritten the proxy
        raise


CHAIN = chain_module()


@dataclasses.dataclass
class Look:
    """What the guard says about one window without a patch, and with one."""
    seed: int
    true: float | None
    ev: dis.Evidence
    ok: bool
    reason: str
    d6_ok: bool
    rest_ok: bool                               # v0.4's other gates
    rest_bpm: float
    patched: dis.Evidence | None = None
    patch_ok: bool = False
    patch_reason: str = ""

    def ways(self):
        """(released, rate) for every way of using D7."""
        common = 0.45 <= self.ev.v04_common <= 0.90
        out = dict(alone=(self.ok, self.ev.d7_bpm), today=(self.rest_ok and common, self.rest_bpm),
                   swap=(self.rest_ok and self.ok, self.rest_bpm),
                   capped=(self.rest_ok and self.ok and self.ev.v04_common <= 0.90, self.rest_bpm))
        if self.patched is not None:
            close = abs(self.rest_bpm - self.patched.d7_bpm) <= 5.0
            hand = self.rest_ok and self.patch_ok
            out.update(patch=(self.patch_ok, self.patched.d7_bpm), hand=(hand, self.rest_bpm),
                       agree=(hand and close, self.rest_bpm), kept=(limits_kept(self.patched), self.patched.d7_bpm))
        return out

    def kind(self, way):
        released, rate = self.ways()[way]
        return judge(released, rate, self.true)


def judge(released, rate, true):
    if not released:
        return "held"
    off = math.inf if true is None else abs(rate - true)
    return "right" if off <= 5.0 else "bad" if off > 10.0 else "near"


def limits_kept(ev):
    """Repair 1: the four limits that a patch switches off stay on."""
    return RULES["wall veto"](ev) and not blockers(dataclasses.replace(ev, d7_bg_present=False))


def decide(ev):
    """The guard under test. Like the D6 audit's gate, this goes by the name in evaluate_all."""
    out = dis.evaluate_all(ev)["D7_multi_axis_guard"]
    if not GATE and out.accepted != (not blockers(ev)):
        raise AssertionError("RULES no longer match the guard")
    return out


def look(seed, true, face, fs=FS, module=None, **options):
    module = module or CHAIN
    ev = module.extract_evidence(face, fs=fs, **options)
    every, own = module.evaluate_all(ev), decide(ev)
    rest = every["D0_v04_proxy"]
    older = every.get("D6_legacy_multi_axis_guard", own)
    return Look(seed, true, ev, own.accepted, own.reason, older.accepted, rest.accepted, rest.bpm or ev.v04_bpm)


def look_with(base, face, patch, fs=FS):
    ev = dis.extract_evidence(face, fs=fs, bg_rgb=patch)
    own = decide(ev)
    return dataclasses.replace(base, patched=ev, patch_ok=own.accepted, patch_reason=own.reason)


def looks(make, seeds):
    """Score every window without a patch and with each patch it comes with. Returns {patch: [Look]}."""
    rows = {}
    for seed in seeds:
        true, face, patches = make(seed)
        base = look(seed, true, face)
        for name, patch in patches.items():
            rows.setdefault(name, []).append(look_with(base, face, patch))
        if not patches:
            rows.setdefault("", []).append(base)
    return rows


def count(rows, way, kind="bad"):
    return sum(x.kind(way) == kind for x in rows)


def patch_only(rows):
    """Bad readings that only the patch releases."""
    return [x.seed for x in rows if x.kind("patch") == "bad" and x.kind("alone") != "bad"]


def decided_by_one(rows, evidence, kind):
    """{condition: seeds of the windows that it alone keeps from being a `kind` reading}."""
    out = {}
    for x in rows:
        ev = evidence(x)
        missing = blockers(ev)
        if len(missing) == 1 and judge(True, ev.d7_bpm, x.true) == kind:
            out.setdefault(missing[0], []).append(x.seed)
    return out


def sizes(found):
    return {name: len(seeds) for name, seeds in found.items()}


def tally(rows):
    out = dict(n=len(rows), d6=sum(x.d6_ok for x in rows))
    for way in rows[0].ways():
        for kind in ("bad", "right"):
            out[f"{way}_{kind}"] = count(rows, way, kind)
    out["bad_seeds"] = [x.seed for x in rows if x.kind("alone") == "bad"][:12]
    out["reasons"] = dict(Counter(x.reason for x in rows if not x.ok).most_common(4))
    out["costs"] = sizes(decided_by_one(rows, lambda x: x.ev, "right"))
    out["stops"] = {name: seeds[:4] for name, seeds in decided_by_one(rows, lambda x: x.ev, "bad").items()}
    if rows[0].patched is not None:
        out["patch_only"], out["patch_only_seeds"] = len(patch_only(rows)), patch_only(rows)[:12]
        out["patch_bad_seeds"] = [x.seed for x in rows if x.kind("patch") == "bad"][:12]
        out["patch_reasons"] = dict(Counter(x.patch_reason for x in rows if not x.patch_ok).most_common(4))
    return out


RESULTS: dict = {}


def show(title, make, seeds):
    """Score one row for every patch it comes with, print it and keep the counts."""
    rows = looks(make, seeds)
    for patch, looked in rows.items():
        t = RESULTS[f"{title} | {patch}" if patch else title] = tally(looked)
        cells = [f"{way} {t[f'{way}_bad']:3d}/{t[f'{way}_right']:3d}"
                 for way in ("alone", "patch", "today", "swap", "capped", "hand", "agree", "kept") if f"{way}_bad" in t]
        extra = f"  by patch only {t['patch_only']}" if "patch_only" in t else ""
        print(f"{title:36s} {patch:24s} n={t['n']:3d} d6 {t['d6']:3d}  {'  '.join(cells)}{extra}", flush=True)
        why = f" | with patch {t['patch_reasons']}" if extra else ""
        print(f"{'':36s} held for {t['reasons']}{why}", flush=True)
    return rows


# ---------------------------------------------------------------- probe groups. "bad/right" counts

SPOOF_SCENES = {
    "S0 pulse colour, faint": dict(tag="S0", colour=d6.pulse_colour, strength=FAINT),
    "S3 random screen": dict(tag="S3", colour=d6.screen),
    "S3 random screen, faint": dict(tag="S3f", colour=d6.screen, strength=FAINT),
    "S11 live, green lamp": dict(tag="S11", colour=green, live=True),
    "S12 live, random screen": dict(tag="S12", colour=d6.screen, live=True),
    "S12 live, random screen, faint": dict(tag="S12f", colour=d6.screen, strength=FAINT, live=True),
    "S0 live, pulse colour": dict(tag="S0live", colour=d6.pulse_colour, strength=(0.0050, 0.0120), live=True),
}


def spoof(name, patches):
    return scene(patches=patches, **SPOOF_SCENES[name])


def probe_blind(n):
    """W1 and W2."""
    for name in ("S3 random screen", "S12 live, random screen"):
        show(f"W1 W2 {name}", spoof(name, {**BLIND, "laptop": laptop_wall}), SEEDS[:n])


def probe_far(n):
    """W2, reported only, and L1."""
    for name in ("S0 pulse colour, faint", "S0 live, pulse colour", "S3 random screen, faint",
                 "S12 live, random screen, faint"):
        show(f"W2 L1 {name}", spoof(name, {"laptop": laptop_wall}), SEEDS[:n])


def probe_lag(n):
    """W3 and W4 on bare skin."""
    lags = {"no lag": lit_wall, "33 ms": row_lag, "any phase": any_phase, "any phase, tinted": any_phase_tinted}
    for name in ("S0 pulse colour, faint", "S3 random screen", "S3 random screen, faint"):
        show(f"W3 W4 {name}", spoof(name, lags), SEEDS[:n])


def probe_lag_live(n):
    """W3, W4 and W10 on a live face."""
    for name in ("S11 live, green lamp", "S12 live, random screen", "S0 live, pulse colour"):
        show(f"W3 W4 W10 {name}", spoof(name, {"no lag": lit_wall, "33 ms": row_lag, "any phase": any_phase}),
             SEEDS[:n])


def probe_two(n):
    """W5 and W6."""
    show("W5 second light, bare", second_light(False), SEEDS[:n])
    show("W5 second light, live", second_light(True), SEEDS[:n])
    show("W6 two lights, live", two_lights, SEEDS[:min(n, 200)])


DARK = (("pos_clean", 1 / 5), (BASE, 1 / 3), ("pos_low_snr", 1.0))


def probe_patch(n):
    """W7 and W8."""
    show("W7 skin in the patch", skin_in_patch(0.10), SEEDS[:n])
    show("W8 moving wall", moving_wall, SEEDS[:n])


def probe_dark(n):
    """W9."""
    for suite, part in DARK:
        show(f"W9 {suite} pulse x {part:.2f}", dark_skin(suite, part), SEEDS[:min(n, 200)])


def probe_dark_still(n):
    """W9 without a pulse."""
    for suite, _ in DARK:
        show(f"W9 {suite} no pulse", dark_skin(suite, 0.0), SEEDS[:n])


LIGHT_ROWS = {
    "L2 measured pulse colour": scene("L2", face_colour, (0.005, 0.015), patches={"laptop": laptop_wall}),
    "L3 slow-red LED": scene("L3", slow_red_led, FAINT, patches={"lit wall": lit_wall}),
    "L4 turning hue": turning_hue,
    "L5 screen at twice the pulse": screen_at_double,
}


def probe_light(n):
    """L2 to L5."""
    for name, make in LIGHT_ROWS.items():
        show(name, make, SEEDS[:n])


GLIDES = {"N1 gliding noise": gliding_noise, "N2 gliding nod": gliding_nod, "N3 gliding LED": gliding_led}


def probe_glide(n):
    """N1 to N3, with and without rate-following."""
    for name, make in GLIDES.items():
        rows = next(iter(show(name, make, SEEDS[:n]).values()))
        still = [look(x.seed, None, make(x.seed)[1], allow_dechirp=False) for x in rows]
        RESULTS[f"{name}, no rate-following"] = tally(still)
        print(f"{'':36s} without rate-following: {count(still, 'alone')} bad", flush=True)


def smoothed(mix):
    return lambda seed: sc.generate_trial(f"neg_smix{mix}", seed).rgb


REGION_ROWS = {
    "N4 covered region, smix30": covered(smoothed(30), "30"),
    "N4 covered region, smix50": covered(smoothed(50), "50"),
    "N4 covered region, smix60": covered(smoothed(60), "60"),
    "N5 covered region, narrowband": covered(lambda seed: d6.narrowband(seed)[1], "narrow"),
    "N6 chewing": chewing,
}


def probe_regions(n):
    """N4 to N6."""
    for name, make in REGION_ROWS.items():
        show(name, make, SEEDS[:n])


def probe_hearts(n):
    """H1, H3 and H4."""
    for name, make in {"H1 34 to 44 BPM": heart(34.0, 44.0), "H1 45 BPM": heart(45.0, 45.0),
                       "H3 170 to 190 BPM": heart(170.0, 190.0), "H4 paced breathing": paced_breathing(False),
                       "H4 paced breathing, live": paced_breathing(True)}.items():
        show(name, make, SEEDS[:n])


def probe_fps(n):
    """H2."""
    for fps in (24.0, 30.0, 60.0):
        rows = []
        for seed in SEEDS[:n]:
            true, face = filmed(seed, 160.0, fps)
            rows.append(look(seed, true, face, fs=fps))
        t = RESULTS[f"H2 160 BPM at {fps:.0f} fps"] = tally(rows)
        print(f"H2 160 BPM at {fps:.0f} fps: right {t['alone_right']}, bad {t['alone_bad']} of {n}  {t['reasons']}",
              flush=True)


GOOD_ROWS = {
    "J1 pulse x 1.5": (strong_pulse(1.5), 90), "J1 pulse x 2": (strong_pulse(2.0), 90),
    "J2 brightness 69 to 83%": (bright_pulse(0.69, 0.83), 90),
    "J2 brightness 84 to 92%": (bright_pulse(0.84, 0.92), 70),
    "J3 breathing swing": (breathing_swing, 90),
}


def probe_good(n):
    """J1 to J3."""
    for name, (make, _) in GOOD_ROWS.items():
        rows = next(iter(show(name, make, SEEDS[:n]).values()))
        print(f"{'':36s} right rate, withheld by one condition alone: {tally(rows)['costs']}", flush=True)


STRESSES = {                                    # floors in percent, from D7_PLAN.md section 4.2
    "pos_clean": (lambda s: d6.positive("pos_clean", s), 95), BASE: (lambda s: d6.positive(BASE, s), 95),
    "pos_low_snr": (lambda s: d6.positive("pos_low_snr", s), 75),
    "pos_high_common_starved": (lambda s: d6.positive("pos_high_common_starved", s), 90),
    "pos_low_common_starved": (lambda s: d6.positive("pos_low_common_starved", s), 90),
    "F1 pulse x 0.8": (lambda s: d6.positive("pos_low_snr", s, pulse=0.8), 70),
    "F2 clutter x 1.2": (lambda s: d6.positive("pos_low_snr", s, clutter=1.2), 70),
    **{name: (d6.PULSES[name], floor) for name, floor in {
        "P1 colour at 57 deg": 90, "P2 colour, UBFC-Phys rest": 75, "P2 colour, CMU India": 75,
        "P2 colour, CMU Sierra Leone": 75, "P3 brightness part, any phase": 90, "P4 pulse / 3, clean": 90,
        "P5 pulse / 5, clean": 70, "P6 uneven frame times": 90, "P7 one 2 s movement": 80, "P8 ramp 0.5 BPM/s": 90,
        "P9 ramp 1.0 BPM/s": 80, "P10 one region lost": 85, "P11 breathing swing 4 BPM": 90}.items()}}


def probe_stress(n):
    """J4, which is also the pulse part of I2."""
    for name, (make, floor) in STRESSES.items():
        rows = show(f"J4 {name}", plain(make), SEEDS[:n])[""]
        if 100 * count(rows, "alone", "right") < floor * len(rows):
            print(f"{'':36s} BELOW {floor}%", flush=True)


def probe_spoofs(n):
    """The D6 audit's spoofs on new seeds: I2 and the swap rule."""
    for name, make in {**d6.SPOOFS, **d6.WEAK_LIGHT}.items():
        show(f"I2 {name}", plain(make), SEEDS[:n])


def probe_negatives(n):
    """The nine hard negatives and the two turned knobs on new seeds: I2 and the swap rule."""
    for scenario in d6.HARD:
        show(f"I2 {scenario}", plain(lambda s: (None, d6.negative(scenario, s))), SEEDS[:n])
    show("I2 phase jumps x 1.2", plain(lambda s: (None, d6.negative("neg_phase_jump_bvp", s, jump=1.2))), SEEDS[:n])
    show("I2 region step 96", plain(lambda s: (None, d6.negative("neg_roi_phase_scrambled", s, step=96.0))), SEEDS[:n])


def author_patch(make):
    def one(seed):
        true, face, patch = make(seed)
        return true, face, {"author's wall": patch}
    return one


PUBLISHED_PATCH = {
    "BG_S0": pro.make_bg_bare_lamp("bg_s0", lambda rng, s: d6.pulse_colour(rng), FAINT),
    "BG_S1": pro.make_bg_bare_lamp("bg_s1", lambda rng, s: d6.tilted(rng, 0.30)),
    "BG_S2": pro.make_bg_bare_lamp("bg_s2", lambda rng, s: d6.tilted(rng, -0.30)),
    "BG_S3": pro.make_bg_bare_lamp("bg_s3", lambda rng, s: d6.screen(rng)),
    "BG_WEAK_S1": pro.make_bg_bare_lamp("bg_ws1", lambda rng, s: d6.tilted(rng, 0.30), FAINT),
    "BG_WEAK_S2": pro.make_bg_bare_lamp("bg_ws2", lambda rng, s: d6.tilted(rng, -0.30), FAINT),
    "BG_WEAK_S3": pro.make_bg_bare_lamp("bg_ws3", lambda rng, s: d6.screen(rng), FAINT),
    "BG_S11_live": pro.make_bg_live_face_lamp("bg_s11", lambda rng, s: d6.tilted(rng, 0.30)),
    "BG_S12_live": pro.make_bg_live_face_lamp("bg_s12", lambda rng, s: d6.screen(rng)),
    "BG_S0_live": pro.make_bg_live_face_lamp("bg_s0f", lambda rng, s: d6.pulse_colour(rng), (0.0050, 0.0120)),
    "BG_clean": pro.make_bg_clean_face("pos_clean"), "BG_moderate": pro.make_bg_clean_face(BASE),
    "BG_low": pro.make_bg_clean_face("pos_low_snr"),
}


def probe_published_patch(n):
    """The author's patch rows on new seeds: I2."""
    for name, make in PUBLISHED_PATCH.items():
        show(f"I2 {name}", author_patch(make), SEEDS[:n])


def probe_sweep_wall(n):
    """How much of the light must reach the wall."""
    steps = {f"k {k:.2f}": wall_at(k) for k in (0.0, 0.02, 0.05, 0.10, 0.15, 0.20, 0.30, 0.50, 1.00)}
    for name in ("S0 pulse colour, faint", "S3 random screen", "S3 random screen, faint", "S12 live, random screen"):
        show(f"sweep {name}", spoof(name, steps), SWEEP[:n])


def probe_sweeps(n):
    for angle in range(0, 180, 15):
        show(f"sweep faint light at {angle} deg",
             scene("angle", lambda rng: d6.turned(d6.pulse_colour(rng), angle), FAINT), SWEEP[:n])
    for share in (0.02, 0.05, 0.10, 0.20, 0.30):
        show("sweep skin in the patch", skin_in_patch(share), SWEEP[:n])


def probe_sweep_hearts(n):
    for rate in range(30, 56, 2):
        show(f"sweep true rate {rate}", heart(rate, rate), SWEEP[:n])
    for times in (1.0, 1.2, 1.4, 1.6, 1.8, 2.0):
        show(f"sweep pulse x {times}", strong_pulse(times), SWEEP[:n])


# ---------------------------------------------------------------- integrity and claims

def attempt(face, **options):
    """The guard's answer to odd input."""
    try:
        out = decide(dis.extract_evidence(face, **options))
        return f"ACCEPTED {out.bpm:.1f} BPM" if out.accepted else f"refused, {out.reason}"
    except (IndexError, TypeError, ValueError, ZeroDivisionError, OverflowError) as e:
        return f"refused by {type(e).__name__}"


def spoiled(traces, value, at=(1, 100)):
    """A patch, or one region, with one sample replaced."""
    out = [list(x) for x in traces]
    out[at[0]][at[1]] = value
    return out


def broken_input():
    """I3. Input that must never be accepted."""
    true, face = d6.positive("pos_clean", 71000)
    patch = wall(rng_for("I3", 71000))
    patches = {
        "NaN in the patch": spoiled(patch, math.nan), "NaN as the first patch sample": spoiled(patch, math.nan, (0, 0)),
        "infinity in the patch": spoiled(patch, math.inf), "minus infinity in the patch": spoiled(patch, -math.inf),
        "patch of 599 frames": [x[:599] for x in patch], "patch of 1,200 frames": [x + x for x in patch],
        "patch with two channels": patch[:2], "patch with four channels": patch + patch[:1], "empty patch": [],
        "patch of empty channels": [[], [], []], "text in the patch": spoiled(patch, "wall"),
        "missing value in the patch": spoiled(patch, None), "one short patch of two": [patch, [x[:500] for x in patch]],
    }
    out = {name: attempt(face, bg_rgb=value) for name, value in patches.items()}
    faces = {"NaN in a face trace": spoiled(face[1], math.nan), "infinity in a face trace": spoiled(face[1], math.inf),
             "text in a face trace": spoiled(face[1], "skin")}
    out.update({name: attempt([face[0], value, face[2]], bg_rgb=patch) for name, value in faces.items()})
    zero = [[0.0] * N for _ in range(3)]
    out["two regions of constant zero"] = attempt([zero, zero, face[2]], bg_rgb=patch)
    out["three regions of constant zero"] = attempt([zero, zero, zero], bg_rgb=patch)
    return out


def odd_but_accepted():
    """Input that the plan of D7 refuses, or that no guard can tell apart. Reported only."""
    true, face = d6.positive("pos_clean", 71000)
    patch = wall(rng_for("I3", 71000))
    out = {"true or false as a face sample": attempt([face[0], spoiled(face[1], True), face[2]]),
           "text that reads as a number": attempt([face[0], spoiled(face[1], "122.0"), face[2]]),
           "negative colours": attempt([[[-v for v in x] for x in region] for region in face]),
           "colours from 0 to 1": attempt([[[v / 255.0 for v in x] for x in region] for region in face]),
           "true or false in the patch": attempt(face, bg_rgb=spoiled(patch, True)), "true rate of the window": true}
    for fps, bpm in ((60.0, 140.0), (24.0, 80.0)):
        seen = bpm * FS / fps
        rows = [look(s, seen, filmed(s, bpm, fps, frames=N)[1]) for s in SEEDS[:20]]
        out[f"600 frames filmed at {fps:.0f} fps, {bpm:.0f} BPM"] = (
            f"{count(rows, 'alone', 'right')} of 20 accepted near {seen:.0f} BPM")
    return out


def changed_files():
    """I5. Reviewed files whose SHA-256 differs from the table in D7_AUDIT_PLAN.md."""
    table = dict(re.findall(r"^\| `([\w.]+)` \| `([0-9a-f]{64})` \|$", (HERE / "D7_AUDIT_PLAN.md").read_text(), re.M))
    if len(table) != 17:
        raise AssertionError(f"expected 17 hashes, found {len(table)}")
    return [name for name, want in table.items() if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != want]


NUM = r"([\d.]+)"
# K1. (limit, where D7_PLAN.md sets it, where discriminators.py uses it)
LOCKED = (
    ("wall veto 1, wall contrast", rf"`bg_snr >= {NUM}` AND `bg_coh_post",
     rf"d7_bg_snr >= {NUM} and ev\.d7_bg_coh_post"),
    ("wall veto 1, colour match", rf"`bg_coh_post >= {NUM}`, OR", rf"d7_bg_coh_post >= {NUM}"),
    ("wall veto 2, wall contrast", rf"`bg_snr >= {NUM}` AND `bg_coh_raw", rf"d7_bg_snr >= {NUM} and ev\.d7_bg_coh_raw"),
    ("wall veto 2, colour match", rf"`bg_coh_raw >= {NUM}` AND", rf"d7_bg_coh_raw >= {NUM}"),
    ("wall veto 2, what is left", rf"`eta_bg < {NUM}`\.", rf"d7_bg_eta < {NUM}"),
    ("snr", rf"chrominance `snr_d` \| `>= {NUM}`", rf"not \(ev\.d7_snr >= {NUM}\)"),
    ("lsnr", rf"contrast `lsnr_d` \| `>= {NUM}`", rf"not \(ev\.d7_lsnr >= {NUM}\)"),
    ("sub-window distance", rf"\(t_m - 10\)\)\| <= {NUM}`", rf"abs\(sb_1d - f_exp\) <= {NUM}"),
    ("sub_agree", r"`>= (\d) / 5`", r"not \(ev\.d7_sub_agree >= (\d)\)"),
    ("sub_snr_2nd", rf"`sub_snr_2nd` \| `>= {NUM}`", rf"not \(ev\.d7_sub_snr_2nd >= {NUM}\)"),
    ("plv8", rf"`plv8 >= {NUM}`", rf"not \(ev\.d7_plv8 >= {NUM}\)"),
    ("ecoh8", rf"`ecoh8 >= {NUM}`", rf"not \(ev\.d7_ecoh8 >= {NUM}\)"),
    ("a_nb", rf"`a_nb` across lags `3\.0–7\.5 s` \| `>= {NUM}`", rf"not \(ev\.d7_a_nb >= {NUM}\)"),
    ("a_nb, half width in BPM", r"Dechirped `±(\d+) BPM` analytic", r"bw_bpm=(\d+)\.0, min_s"),
    ("a_nb, first lag", r"`a_nb` across lags `([\d.]+)–", rf"min_s={NUM}, max_s=7"),
    ("a_nb, last lag", r"`a_nb` across lags `3\.0–([\d.]+) s", r"min_s=2\.5, max_s=([\d.]+)\)"),
    ("q_crest", rf"`max_q_crest <= {NUM}`", rf"d7_max_q_crest > {NUM}"),
    ("h34", rf"`h34_m > {NUM}`", rf"d7_h34 > {NUM}"),
    ("h34, from this snr", rf"`h34_m > 0\.11` & `snr_d >= {NUM}`", rf"d7_h34 > 0\.14 and ev\.d7_snr >= {NUM}"),
    ("rho_chrom", rf"`rho_chrom >= {NUM}` and not", rf"not \(ev\.d7_rho_chrom >= {NUM}\)"),
    ("illum_flicker, colour share", rf"not \(`rho_chrom < {NUM}`", rf"d7_rho_chrom < {NUM}"),
    ("illum_flicker, brightness contrast", rf"`rho_chrom < 0\.13` & `illum_snr >= {NUM}`",
     rf"d7_rho_chrom < 0\.13 and ev\.d7_illum_snr >= {NUM}"),
    ("angle, from", rf"`not \({NUM} < theta_deg", rf"\({NUM} < ev\.d7_angle_deg"),
    ("angle, to", rf"theta_deg < {NUM}\)`", rf"ev\.d7_angle_deg < {NUM}\)"),
    ("screen, colour share", rf"not \(`rho_chrom > {NUM}`", rf"d7_rho_chrom > {NUM}"),
    ("screen, colour size", rf"`zp_norm >= {NUM}`\)", rf"d7_rho_chrom > 0\.62 and ev\.d7_zp_norm >= {NUM}"),
    ("largest colour change", rf"`zp_norm <= {NUM}`", rf"d7_zp_norm > {NUM} or ev\.d7_a_norm > 0\.0120"),
    ("largest change", rf"`a_norm <= {NUM}`", rf"d7_zp_norm > 0\.0056 or ev\.d7_a_norm > {NUM}"),
    ("c_pair", rf"`c_pair >= {NUM}`", rf"not \(ev\.d7_c_pair >= {NUM}\)"),
    ("pair_snr", rf"`min_pair_snr >= {NUM}`", rf"not \(ev\.d7_min_pair_snr >= {NUM}\)"),
    ("third region, contrast", rf"`roi_snr\[k\] >= {NUM}`", rf"d7_roi_snrs\[r\] >= {NUM} and abs"),
    ("third region, size", rf"`\|pr\[k\]\| >= {NUM} \*", rf"abs\(pr_d7\[r\]\) >= {NUM} \* max_pair_amp"),
    ("third region, direction", rf"`third_cos >= {NUM}`", rf"ev\.d7_third_cos >= {NUM}"),
    ("chrom_cos", rf"`min_chrom_cos >= {NUM}`", rf"d7_min_chrom_cos\) / {NUM}"),
    ("rgb_cos", rf"not \(`min_rgb_cos < {NUM}`", rf"d7_min_rgb_cos < {NUM}"),
    ("rgb_cos, from this contrast", rf"`min_rgb_cos < 0\.45` & `illum_snr >= {NUM}`",
     rf"d7_min_rgb_cos < 0\.45 and ev\.d7_illum_snr >= {NUM}"),
)


def limits_against_plan():
    """K1. [(limit, value in the plan, value in the code or None)]."""
    plan, code = (HERE / "D7_PLAN.md").read_text(), (HERE / "discriminators.py").read_text()
    out = []
    for name, in_plan, in_code in LOCKED:
        a, b = re.search(in_plan, plan), re.search(in_code, code)
        if a is None:
            raise AssertionError(f"not found in the plan: {name}")
        out.append((name, float(a.group(1)), None if b is None else float(b.group(1))))
    return out


def edited_module(old, new, name):
    """The reviewed module with one line changed, compiled in memory only."""
    source = (HERE / "discriminators.py").read_text()
    if source.count(old) != 1:
        raise AssertionError(f"the reviewed source changed: {old}")
    return compiled(source.replace(old, new), f"{dis.__name__}_{name}", dis.__package__)


def compiled(source, name, package):
    module = types.ModuleType(name)
    module.__package__ = package
    sys.modules[name] = module
    exec(compile(source, name, "exec"), module.__dict__)
    return module


def real_d6():
    """The D6 guard as it was at 7ce2ae1, taken from git and compiled in memory."""
    def source(name):
        return subprocess.run(["git", "show", f"7ce2ae1:experiments/shared_noise_guard/{name}.py"], cwd=HERE,
                              capture_output=True, text=True, check=True).stdout
    package = types.ModuleType("guard_at_7ce2ae1")
    package.__path__ = []
    sys.modules[package.__name__] = package
    package.dsp = compiled(source("dsp"), "guard_at_7ce2ae1.dsp", package.__name__)
    return compiled(source("discriminators"), "guard_at_7ce2ae1.discriminators", package.__name__)


def d6_column(seeds):
    """K3. Wrong readings of D6 on the report's live windows: as its table counts them, and with D6's own rate."""
    old, out = real_d6(), {}
    for name in ("S11 live face, green light", "S12 live face, screen colours"):
        total = Counter()
        for seed in seeds:
            true, face = d6.SPOOFS[name](seed)
            ev = dis.extract_evidence(face)
            table = dis.evaluate_all(ev)["D6_legacy_multi_axis_guard"]
            own = old.evaluate_all(old.extract_evidence(face))["D6_multi_axis_guard"]
            total["table bad"] += table.accepted and abs(table.bpm - true) > 10.0
            total["own bad"] += own.accepted and abs(own.bpm - true) > 10.0
            total["own right"] += own.accepted and abs(own.bpm - true) <= 5.0
            total["other decision"] += table.accepted != own.accepted
        out[name] = dict(total, n=len(seeds))
    return out


def harmonic_rule(seeds):
    """K4. The author's 70 BPM test with a strong second harmonic, with the rule and without it."""
    without = edited_module("if d7_bpm >= 110.0:", "if False:", "without_harmonic_rule")
    out = Counter()
    for seed in seeds:
        true, face = pro.make_harmonic_heavy_pulse(seed, 70.0)
        for name, module in (("with", dis), ("without", without)):
            got = module.evaluate_d7(module.extract_evidence(face))
            out[name] += got.accepted and abs(got.bpm - true) <= 2.0
    return dict(out)


def probe_conditions(n):
    """K2. Which conditions stop a bad reading that no other condition stops, over all published rows?"""
    stops, costs, seeds = Counter(), Counter(), SEEDS[:n]
    alone = {**d6.SPOOFS, **d6.WEAK_LIGHT, **{g: (lambda s, g=g: (None, d6.negative(g, s))) for g in d6.HARD},
             "jump": lambda s: (None, d6.negative("neg_phase_jump_bvp", s, jump=1.2)),
             "step": lambda s: (None, d6.negative("neg_roi_phase_scrambled", s, step=96.0))}
    for make in alone.values():
        rows = looks(plain(make), seeds)[""]
        stops.update(sizes(decided_by_one(rows, lambda x: x.ev, "bad")))
    for make in PUBLISHED_PATCH.values():
        rows = looks(author_patch(make), seeds)["author's wall"]
        stops.update(sizes(decided_by_one(rows, lambda x: x.patched, "bad")))
        costs.update(sizes(decided_by_one(rows, lambda x: x.patched, "right")))
    for make, _ in STRESSES.values():
        costs.update(sizes(decided_by_one(looks(plain(make), seeds)[""], lambda x: x.ev, "right")))
    for name in RULES:
        print(f"K2 {name:22s} alone stops {stops[name]:4d} bad readings, alone withholds {costs[name]:3d} right ones")
    idle = [name for name in RULES if not stops[name]]
    print(f"K2 {len(idle)} of {len(RULES)} conditions stop nothing on their own: {', '.join(idle)}")
    RESULTS["conditions"] = dict(stops=dict(stops), costs=dict(costs), idle=idle)


def probe_claims(n):
    for name, result in broken_input().items():
        print(f"I3 {name:38s} {result}")
    face = d6.positive("pos_clean", 71000)[1]
    same = dis.extract_evidence(face) == dis.extract_evidence(face, bg_rgb=None)
    zero = [look(s, t, [[[0.0] * N] * 3, f[1], f[2]]) for s in SEEDS[:20] for t, f in [d6.positive("pos_clean", s)]]
    print(f"I3 no patch equals None: {same}. One region of constant zero: {count(zero, 'alone', 'right')} of 20 right")
    for name, result in odd_but_accepted().items():
        print(f"I3 I4 {name:42s} {result}")
    print("I5 changed files:", changed_files() or "none")
    limits = limits_against_plan()
    changed = [(name, a, b) for name, a, b in limits if a != b]
    print(f"K1 {len(changed)} of {len(limits)} locked limits differ in the code:")
    for name, a, b in changed:
        print(f"     {name:36s} plan {a:g}  code {'removed' if b is None else format(b, 'g')}")
    print("K3", d6_column(range(41000, 41000 + n)))
    print("K4 accurate of", n, harmonic_rule(range(41000, 41000 + n)))
    RESULTS["claims"] = dict(changed=len(changed), limits=len(limits))


# ---------------------------------------------------------------- repairs, measured after the locked results were known

def mean_traces(face):
    """Relative change per channel of the mean over the regions, as extract_evidence builds it (lines 287 to 310)."""
    out = []
    for c in range(3):
        x = [(a + b + e) * (1.0 / 3.0) for a, b, e in zip(face[0][c], face[1][c], face[2][c])]
        out.append([v / max(m, 1.0) - 1.0 for v, m in zip(x, dsp.moving_mean_reflect(x, 45))])
    return out


def roundness(face, ev):
    """0 when the colour swings on a line, 1 when it runs round a circle."""
    e1, e2, _ = dis._chrom_2d_from_norms(mean_traces(face))
    basis = dsp.chirp_dft_basis(N, ev.d7_bpm / 60.0, ev.d7_slope_bpm_s)
    a, b = dsp.dft_with_basis(e1, basis), dsp.dft_with_basis(e2, basis)
    return 2.0 * abs((a * b.conjugate()).imag) / (abs(a) ** 2 + abs(b) ** 2)


def spectrum(face, ev):
    """The spectrum in which D7 looks for a second oscillator."""
    e1, e2, _ = dis._chrom_2d_from_norms(mean_traces(face))
    a, b = (dsp.dechirp_spectrum_1d(e, ev.d7_slope_bpm_s, 1024, 215)[1] for e in (e1, e2))
    return [x + y for x, y in zip(a, b)]


def strongest(power, low, high, skip=lambda bpm: False):
    bins = [k for k in range(math.ceil(dsp.bpm_to_bin(low, 1024)), math.floor(dsp.bpm_to_bin(high, 1024)) + 1)
            if not skip(dsp.bin_to_bpm(k, 1024))]
    return max(((power[k], dsp.bin_to_bpm(k, 1024)) for k in bins), default=(0.0, 0.0))


def has_twin(face, ev):
    """The second oscillator has a mirror image on the other side of the pulse line, as a swinging heart rate has."""
    power, rate = spectrum(face, ev), ev.d7_bpm
    size, rival = strongest(power, 55.0, 165.0, lambda bpm: any(abs(bpm - m * rate) <= 12.0 for m in (1.0, 2.0, 0.5)))
    twin = 2.0 * rate - rival
    return strongest(power, twin - 3.0, twin + 3.0)[0] >= 0.25 * size


def slower_line(face, ev):
    """A line at half the rate, below D7's range, that is stronger than the one D7 reads."""
    power, half = spectrum(face, ev), 0.5 * ev.d7_bpm
    slow, read = (strongest(power, rate - 3.0, rate + 3.0)[0] for rate in (half, 2.0 * half))
    return half < 55.0 and slow > read


def retimed(face, patch):
    """The wall, moved in time by the lag that fits the face best at the wall's strongest rhythm."""
    flat = [[v / max(m, 1.0) - 1.0 for v, m in zip(x, dsp.moving_mean_reflect(x, 45))] for x in patch]
    powers = [dsp.dechirp_spectrum_1d(x, 0.0, 1024, 215)[1] for x in flat]
    power = [sum(p) for p in zip(*[[v / max(dsp.median(q[24:120]), 1e-18) for v in q] for q in powers])]
    size, rate = strongest(power, 55.0, 165.0)
    if size < 3.0 * 14.0:
        return patch
    basis = dsp.dft_basis(N, rate / 60.0)
    turn = sum(dsp.dft_with_basis(a, basis) * dsp.dft_with_basis(b, basis).conjugate()
               for a, b in zip(mean_traces(face), flat))
    lag, grid = math.atan2(turn.imag, turn.real) / (TAU * rate / 60.0), [i / FS for i in range(N)]
    return [d6.interp([t + lag for t in grid], grid, x) for x in patch]


def thin_but_loose(ev):
    """Rate-following, or a region that adds little, leaves less evidence. Then the rhythm has to be steadier.

    Chosen on seeds 71000 to 71299 and checked on 73000 to 73299."""
    follows = abs(ev.d7_slope_bpm_s) >= 0.35 and ev.d7_ecoh8 < 0.92
    lost = ev.d7_third_amp_ratio < 0.35 and not (ev.d7_plv8 >= 0.90 and ev.d7_ecoh8 >= 0.80 and ev.d7_a_nb >= 0.75)
    return follows or lost


def left_over(ev, patch):
    """The reading is what remains of the wall's strongest rhythm after its removal, or half or twice that rhythm."""
    lines = []
    for x in patch:
        flat = [v / max(m, 1.0) - 1.0 for v, m in zip(x, dsp.moving_mean_reflect(x, 45))]
        power = dsp.dechirp_spectrum_1d(flat, 0.0, 1024, 215)[1]
        size, rate = strongest(power, 42.0, 180.0)
        lines.append((size / max(dsp.median(power[24:104]), 1e-18), rate))
    contrast, rate = max(lines)
    same, octave = abs(ev.d7_bpm - rate) <= 8.0, min(abs(ev.d7_bpm - m * rate) for m in (0.5, 2.0)) <= 3.0
    return (contrast >= 14.0 and (same or octave)) or (contrast >= 8.0 and same and ev.d7_bg_eta < 0.8)


def probe_wallfix(n):
    """The patch path with the four limits on, and also without what is left of the light. Added later, no gate."""
    cases = {f"{name}, laptop": (spoof(name, {"p": laptop_wall}), SEEDS[:300]) for name in
             ("S3 random screen", "S12 live, random screen", "S0 pulse colour, faint", "S0 live, pulse colour")}
    cases.update({f"S3 random screen, k {k}": (spoof("S3 random screen", {"p": wall_at(k)}), SWEEP)
                  for k in (0.15, 0.20, 0.30, 0.50)})
    cases.update({name: (author_patch(make), SEEDS[:200]) for name, make in PUBLISHED_PATCH.items()})
    print("bad/right: as it is | four limits on | four limits on and nothing left over")
    for name, (make, seeds) in cases.items():
        total, seeds = Counter(), seeds[:n]
        for seed in seeds:
            true, face, patches = make(seed)
            patch = next(iter(patches.values()))
            ev = dis.extract_evidence(face, bg_rgb=patch)
            kept = limits_kept(ev)
            for way, released in (("now", decide(ev).accepted), ("limits", kept),
                                  ("clean", kept and not left_over(ev, patch))):
                total[way, judge(released, ev.d7_bpm, true)] += 1
        RESULTS[f"wallfix | {name}"] = {f"{way}_{kind}": k for (way, kind), k in total.items()}
        print(f"{name:36s} n={len(seeds):3d}  " + "  ".join(
            f"{way} {total[way, 'bad']:3d}/{total[way, 'right']:3d}" for way in ("now", "limits", "clean")), flush=True)


def probe_edge(n):
    """Added later: S5 and S8 on many more new seeds, because both came out near the limit of D7's plan."""
    for name in ("S5 nod over redder skin", "S8 keyframe pumping"):
        ok = [s for s in range(73000, 73000 + n) if decide(dis.extract_evidence(d6.SPOOFS[name](s)[1])).accepted]
        RESULTS[f"edge | {name}"] = dict(n=n, alone_bad=len(ok), seeds=ok)
        low, high = d6.interval(len(ok), n)
        print(f"{name}: {len(ok)} of {n}, 95% interval {low:.1f} to {high:.1f}%", flush=True)


def probe_steady(n):
    """Added later: the steadier-rhythm rule on seeds that were not used to choose it."""
    seeds = range(73000, 73000 + n)
    rows = {**GLIDES, "N5 covered region, narrowband": REGION_ROWS["N5 covered region, narrowband"],
            **{name: plain(STRESSES[name][0]) for name in (
                "pos_clean", BASE, "pos_low_snr", "F1 pulse x 0.8", "P5 pulse / 5, clean", "P8 ramp 0.5 BPM/s",
                "P9 ramp 1.0 BPM/s", "P10 one region lost")}}
    for name, make in rows.items():
        total = Counter()
        for x in alone(make, seeds):
            total["now", x.kind("alone")] += 1
            total["steady", judge(x.ok and not thin_but_loose(x.ev), x.ev.d7_bpm, x.true)] += 1
        RESULTS[f"steady | {name}"] = {f"{way}_{kind}": k for (way, kind), k in total.items()}
        print(f"{name:32s} n={n}  " + "  ".join(f"{way} {total[way, 'bad']:3d}/{total[way, 'right']:3d}"
                                                for way in ("now", "steady")), flush=True)


def probe_repairs(n):
    """What four small changes would do. Added later, no gate."""
    seeds = SEEDS[:n]
    singles = {"L4 turning hue": turning_hue, "H1 34 to 44 BPM": heart(34.0, 44.0), **GLIDES,
               **{name: REGION_ROWS[name] for name in ("N5 covered region, narrowband", "N6 chewing")},
               "J3 breathing swing": breathing_swing,
               **{name: plain(STRESSES[name][0]) for name in (
                   "pos_clean", BASE, "pos_low_snr", "F1 pulse x 0.8", "P3 brightness part, any phase",
                   "P5 pulse / 5, clean", "P8 ramp 0.5 BPM/s", "P9 ramp 1.0 BPM/s", "P10 one region lost")},
               "S11 live, green lamp": spoof("S11 live, green lamp", None),
               "S12 live, random screen": spoof("S12 live, random screen", None),
               "S12 live, random screen, faint": spoof("S12 live, random screen, faint", None),
               "L5 screen at twice the pulse": screen_at_double, "H4 paced breathing, live": paced_breathing(True)}
    print("bad/right: as it is | colour path rounder than 0.7 withheld | stronger line at half the rate withheld | "
          "second oscillator with a mirror image let through | thin evidence needs a steadier rhythm")
    for name, make in singles.items():
        total, round_by = Counter(), []
        for seed in seeds:
            true, face, _ = make(seed)
            x = look(seed, true, face)
            missing = blockers(x.ev)
            ways = {"now": x.ok}
            ways["line"] = x.ok and roundness(face, x.ev) <= 0.7
            ways["half"] = x.ok and not slower_line(face, x.ev)
            ways["twin"] = x.ok or (missing == ["second oscillator"] and has_twin(face, x.ev))
            ways["steady"] = x.ok and not thin_but_loose(x.ev)
            for way, released in ways.items():
                total[way, judge(released, x.ev.d7_bpm, true)] += 1
            if x.ok:
                round_by.append(roundness(face, x.ev))
        cells = "  ".join(f"{way} {total[way, 'bad']:3d}/{total[way, 'right']:3d}"
                          for way in ("now", "line", "half", "twin", "steady"))
        RESULTS[f"repairs | {name}"] = {f"{way}_{kind}": k for (way, kind), k in total.items()}
        if round_by:
            cells += f"  roundness 50% {dsp.median(round_by):.2f}, 95% {dsp.percentile(round_by, 95):.2f}"
        print(f"{name:32s} n={n}  {cells}", flush=True)


def probe_retimed(n):
    """The wall re-timed before D7 sees it. Added later, no gate."""
    for name in ("S0 pulse colour, faint", "S3 random screen", "S11 live, green lamp", "S12 live, random screen",
                 "S0 live, pulse colour"):
        make = spoof(name, {"no lag": lit_wall, "33 ms": row_lag, "any phase": any_phase})

        def moved(seed):
            true, face, patches = make(seed)
            return true, face, {f"{k}, re-timed": retimed(face, patch) for k, patch in patches.items()}
        show(f"repair {name}", moved, SEEDS[:n])


def put_repairs_around_the_guard():
    """All repairs at once, in memory only. It shows that one guard can pass this gate and the D6 gate together.

    It was put together on the seeds of both gates. It is not a tested design, and no real face has seen it."""
    global CHAIN
    extract, judge_all, seen = dis.extract_evidence, dis.evaluate_all, {}

    def extract_evidence(rgb, *, fs=FS, bg_rgb=None, allow_dechirp=True):
        patches = [] if bg_rgb is None else [t if hasattr(t[0], "__len__") else [t] for t in bg_rgb if len(t)]
        if any(isinstance(v, bool) for region in [*rgb, *patches] for trace in region for v in trace):
            raise ValueError("true or false is not a colour")
        face, patch = dis._validate_and_prepare(rgb, fs, bg_rgb)
        if patch is not None:
            patch = retimed(face, patch)
        ev = extract(face, bg_rgb=patch, allow_dechirp=allow_dechirp)
        seen[id(ev)] = ev, face, patch
        return ev

    def evaluate_all(ev):
        out = judge_all(ev)
        same, face, patch = seen.get(id(ev), (None, None, None))
        if same is not ev or out["D7_multi_axis_guard"].reason == "nonfinite" or not ev.d7_bpm:
            return out
        missing = [] if RULES["wall veto"](ev) else ["wall veto"]
        missing += blockers(dataclasses.replace(ev, d7_bg_present=False))
        if missing == ["second oscillator"] and has_twin(face, ev):
            missing = []
        missing += [name for name, found in (
            ("turning hue", lambda: roundness(face, ev) > 0.7),
            ("line at half the rate", lambda: slower_line(face, ev)),
            ("rhythm not steady enough", lambda: thin_but_loose(ev)),
            ("left over from the wall", lambda: patch is not None and left_over(ev, patch))) if not missing and found()]
        own = dis.Decision(not missing, None if missing else ev.d7_bpm, out["D7_multi_axis_guard"].score,
                           missing[0] if missing else "ok")
        return dict(out, D7_multi_axis_guard=own, D6_multi_axis_guard=own)

    dis.extract_evidence, dis.evaluate_all, CHAIN = extract_evidence, evaluate_all, dis


PROBES = dict(blind=(probe_blind, 300), far=(probe_far, 300), lag=(probe_lag, 300), lag_live=(probe_lag_live, 200),
              two=(probe_two, 300), patch=(probe_patch, 200), dark=(probe_dark, 200),
              dark_still=(probe_dark_still, 300),
              light=(probe_light, 300), glide=(probe_glide, 300), regions=(probe_regions, 300),
              hearts=(probe_hearts, 300), fps=(probe_fps, 300), good=(probe_good, 200), stress=(probe_stress, 200),
              spoofs=(probe_spoofs, 200), negatives=(probe_negatives, 200),
              published_patch=(probe_published_patch, 200),
              sweep_wall=(probe_sweep_wall, 100), sweeps=(probe_sweeps, 100), sweep_hearts=(probe_sweep_hearts, 100),
              claims=(probe_claims, 200), conditions=(probe_conditions, 200), repairs=(probe_repairs, 200),
              retimed=(probe_retimed, 200), wallfix=(probe_wallfix, 300), edge=(probe_edge, 800),
              steady=(probe_steady, 300))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--probe", choices=PROBES, required=True)
    parser.add_argument("--seeds", type=int, help="seeds per row, default as in the plan")
    parser.add_argument("--json", type=Path, help="also write the counts to this file")
    args = parser.parse_args()
    run, size = PROBES[args.probe]
    clock, cpu = time.perf_counter(), time.process_time()
    run(args.seeds or size)
    print(f"{args.probe}: {time.perf_counter() - clock:.1f} s wall, {time.process_time() - cpu:.1f} s CPU, "
          f"{bench.peak_rss_mb():.1f} MiB peak")
    if args.json:
        args.json.write_text(json.dumps(RESULTS, indent=1) + "\n")


# ---------------------------------------------------------------- regression tests

class Harness(unittest.TestCase):
    """The probes change what they say they change, and nothing else."""

    def assertSameTraces(self, a, b):
        for x, y in zip(a, b):
            self.assertEqual(len(x), len(y))
            self.assertLess(max(abs(u - v) for u, v in zip(x, y)), 1e-9)

    def test_unlagged_walls_equal_the_authors(self):
        source = pro._prng
        for seed in (41000, 71003):
            for tag, colour, strength, live, author in (
                    ("bg_s3", d6.screen, STRONG, False, PUBLISHED_PATCH["BG_S3"]),
                    ("bg_s0", d6.pulse_colour, FAINT, False, PUBLISHED_PATCH["BG_S0"]),
                    ("bg_s12", d6.screen, STRONG, True, PUBLISHED_PATCH["BG_S12_live"])):
                true, face, patches = scene(tag, colour, strength, live, {"lit": lit_wall}, source)(seed)
                want_true, want_face, want_patch = author(seed)
                self.assertEqual(true, want_true)
                self.assertSameTraces(sum(face, []), sum(want_face, []))
                self.assertSameTraces(patches["lit"], want_patch)
        self.assertSameTraces(wall(source("w", 5)), pro._make_bg_wall(source("w", 5), None))

    def test_a_glide_of_zero_equals_the_d6_audit(self):
        self.assertSameTraces(sum(gliding_noise(71001, 0.0, d6.rng_for)[1], []), sum(d6.narrowband(71001)[1], []))
        self.assertSameTraces(sum(gliding_nod(71001, 0.0, d6.rng_for)[1], []), sum(d6.nod(1)(71001)[1], []))
        with true_rate(58.0, 152.0):
            moved = d6.positive("pos_clean", 71001)
        self.assertTrue(moved == d6.positive("pos_clean", 71001))

    def test_turning_hue_has_the_colour_size_of_a_pulse(self):
        one = TurningHue(75.0, 0.0, 1.2, 0.3, 0.0, 0.005, [1.0] * 3, (0.0, TAU / 3.0, 2.0 * TAU / 3.0))
        change = one.change()
        size = math.sqrt(sum(2.0 * sum(d6.dot(axis, x) ** 2 for x in zip(*change)) / N for axis in (d6.E1, d6.E2)))
        self.assertAlmostEqual(size, 0.005 * PULSE_CHROMA, places=6)

    @unittest.skipIf(GATE, "a later guard may change these files")
    def test_reviewed_files_are_unchanged(self):
        self.assertEqual(changed_files(), [])

    @unittest.skipIf(GATE, "uses the source of the reviewed version")
    def test_scoring_uses_the_unchanged_guard(self):
        for seed in SEEDS[:3]:
            for make in (LIGHT_ROWS["L2 measured pulse colour"], chewing, breathing_swing):
                face = make(seed)[1]
                a, b = dis.extract_evidence(face), CHAIN.extract_evidence(face)
                for field in dataclasses.fields(dis.Evidence):
                    if not field.name.startswith("v04"):
                        self.assertEqual(getattr(a, field.name), getattr(b, field.name), field.name)


def alone(make, seeds):
    """The windows without their patches."""
    return [look(seed, *make(seed)[:2]) for seed in seeds]


class Holds(unittest.TestCase):
    """What the audit confirmed. A later guard has to keep it."""

    def quiet(self, rows, way, name):
        self.assertEqual([x.seed for x in rows if x.kind(way) == "bad"], [], name)

    def test_a_lit_wall_stops_light_at_any_row_lag(self):
        for name in ("S0 pulse colour, faint", "S3 random screen"):
            make = spoof(name, {"lag": any_phase, "lag and tint": any_phase_tinted})
            for patch, rows in looks(make, SEEDS[:8]).items():
                self.quiet(rows, "patch", (name, patch))
        for name, make in (("L3", LIGHT_ROWS["L3 slow-red LED"]), ("N3", gliding_led)):
            self.quiet(looks(make, SEEDS[:8])["lit wall"], "patch", name)

    def test_a_lit_wall_gives_a_live_face_back(self):
        rows = [x for name in ("S11 live, green lamp", "S12 live, random screen", "S0 live, pulse colour")
                for x in looks(spoof(name, {"lit": lit_wall}), SEEDS[:10])["lit"]]
        self.quiet(rows, "patch", "live faces")
        self.assertGreaterEqual(count(rows, "patch", "right"), 0.85 * len(rows))

    def test_windows_that_a_single_condition_stops(self):
        """Take any of these conditions away, or loosen it enough, and a bad reading gets out."""
        narrow, nod = REGION_ROWS["N5 covered region, narrowband"], plain(d6.SPOOFS["S5 nod over redder skin"])
        pumping, faint = plain(d6.SPOOFS["S8 keyframe pumping"]), spoof("S3 random screen, faint", None)
        for condition, make, seeds in (
                ("amplitude", spoof("S3 random screen", None), (71010, 71022)),
                ("brighter than colour", spoof("S0 pulse colour, faint", None), (71008, 71010)),
                ("second oscillator", spoof("S12 live, random screen", None), (71011, 71095)),
                ("screen", plain(d6.WEAK_LIGHT["S3 at pulse strength"]), (71000, 71005)),
                ("illum_flicker", faint, (71012, 71043)), ("angle", faint, (71003, 71005)),
                ("sub_agree", plain(d6.WEAK_LIGHT["S11 at pulse strength"]), (71061, 71158)),
                ("plv8", heart(34.0, 44.0), (71202,)), ("ecoh8", narrow, (71034, 71043)),
                ("a_nb", plain(lambda s: (None, d6.negative("neg_ar2_narrow_noise", s))), (71034, 71191)),
                ("c_pair", narrow, (71091,)), ("pair_snr", heart(170.0, 190.0), (71114,)),
                ("chrom_cos", nod, (71031,)), ("rgb_cos", nod, (71018, 71024)),
                ("h34", pumping, (71028, 71059)), ("q_crest", pumping, (71065, 71104))):
            rows = alone(make, seeds)
            self.quiet(rows, "alone", condition)
            if not GATE:
                self.assertEqual([blockers(x.ev) for x in rows], [[condition]] * len(rows))

    def test_noise_with_a_covered_region(self):
        for name in ("N4 covered region, smix30", "N4 covered region, smix50", "N4 covered region, smix60"):
            self.quiet(alone(REGION_ROWS[name], SEEDS[:8]), "alone", name)

    def test_rates_outside_the_range(self):
        for name, make in {"45 BPM": heart(45.0, 45.0), "170 to 190 BPM": heart(170.0, 190.0),
                           "paced breathing": paced_breathing(False)}.items():
            self.quiet(alone(make, SEEDS[:8]), "alone", name)

    def test_160_bpm_at_three_frame_rates(self):
        for fps in (24.0, 30.0, 60.0):
            rows = [look(s, *filmed(s, 160.0, fps), fs=fps) for s in SEEDS[:5]]
            self.assertEqual(count(rows, "alone", "right"), 5, fps)

    def test_dark_skin_before_a_dark_wall(self):
        for patch, rows in looks(dark_skin("pos_low_snr", 1.0), SEEDS[:20]).items():
            self.assertGreaterEqual(count(rows, "patch", "right"), count(rows, "alone", "right") - 2, patch)
        for patch, rows in looks(dark_skin(BASE, 0.0), SEEDS[:8]).items():
            self.quiet(rows, "patch", patch)

    def test_no_good_pulse_gets_a_wrong_rate(self):
        for name, make in {**{k: v for k, (v, _) in GOOD_ROWS.items()}, "breathing": paced_breathing(True)}.items():
            for patch, rows in looks(make, SEEDS[:5]).items():
                self.quiet(rows, "alone", name)
                self.quiet(rows, "patch", name)

    def test_broken_input_is_refused(self):
        for name, result in broken_input().items():
            self.assertTrue(result.startswith("refused"), (name, result))
        face = d6.positive("pos_clean", 71000)[1]
        self.assertEqual(dis.extract_evidence(face), dis.extract_evidence(face, bg_rgb=None))


class Defects(unittest.TestCase):
    """What the audit found. `safe` is the limit from the plan, on seeds that D7 got wrong where it is rarely wrong."""

    def defect(self, safe, found):
        if GATE:
            self.assertTrue(safe, found)
        else:
            self.assertFalse(safe, f"no longer shows up, run with D7_AUDIT_GATE=1: {found}")

    @staticmethod
    def rare(*seeds):
        """Seeds that D7 got wrong. As a gate all 300 windows count, so that fitting a few seeds is not enough."""
        return SEEDS if GATE else seeds

    def released(self, name, rows, way="alone"):
        bad = [x.seed for x in rows if x.kind(way) == "bad"]
        self.defect(len(bad) <= 0.01 * len(rows), f"{name}: {len(bad)} of {len(rows)} released, limit 1%")

    def opened_by_patch(self, name, rows):
        opened = patch_only(rows)
        self.defect(len(opened) <= 0.01 * len(rows),
                    f"{name}: {len(opened)} of {len(rows)} released only because a patch was passed, limit 1%")

    # The wall patch.
    def test_w1_a_patch_that_sees_nothing_opens_the_guard(self):
        for name in ("S3 random screen", "S12 live, random screen"):
            for patch, rows in looks(spoof(name, BLIND), SEEDS[:10]).items():
                self.opened_by_patch(f"{name}, {patch}", rows)

    def test_w2_a_wall_at_laptop_distance_opens_the_guard(self):
        for name, seeds in (
                ("S3 random screen", self.rare(71000, 71005, 71008, 71009, 71022, 71044, 71066, 71179)),
                ("S12 live, random screen", self.rare(71011, 71014, 71017, 71036, 71037, 71044, 71045, 71046))):
            self.opened_by_patch(name, looks(spoof(name, {"laptop": laptop_wall}), seeds)["laptop"])

    def test_w5_a_patch_that_sees_another_light_opens_the_guard(self):
        for live in (False, True):
            rows = looks(second_light(live), (71004, 71005, 71006, 71007, 71012, 71015))
            self.opened_by_patch(f"second light, live {live}", rows["sees the weak lamp only"])

    def test_w4_a_row_lag_loses_the_live_face(self):
        for name in ("S11 live, green lamp", "S12 live, random screen", "S0 live, pulse colour"):
            rows = looks(spoof(name, {"lag": any_phase}), SEEDS[:15])["lag"]
            right = count(rows, "patch", "right")
            self.defect(right >= 0.85 * len(rows), f"{name}: {right} of {len(rows)} read, limit 85%")

    def test_the_removal_leaves_the_second_harmonic_of_the_light(self):
        for name, tag, colour, seeds in (("BG_WEAK_S3", "bg_ws3", d6.screen, (71149, 71182, 71187)),
                                         ("BG_S0", "bg_s0", d6.pulse_colour, (41049, 41113))):
            rows = looks(author_patch(PUBLISHED_PATCH[name]), seeds)["author's wall"]
            self.released(name, rows, "patch")
            if not GATE:
                for x in rows:
                    rng = pro._prng(tag, x.seed)
                    colour(rng)
                    self.assertAlmostEqual(x.patched.d7_bpm / rng.uniform(70.0, 140.0), 2.0, delta=0.03)

    # Noise, motion and colour.
    def test_n1_n2_rate_following_lets_gliding_rhythms_in(self):
        self.released("gliding nod",
                      alone(gliding_nod, self.rare(71080, 71086, 71093, 71149, 71152, 71213, 71281, 71293)))
        rows = looks(gliding_noise, self.rare(71012, 71048, 71056, 71066, 71086, 71241))["quiet wall"]
        self.released("gliding noise, quiet wall", rows, "patch")

    def test_n5_narrowband_noise_with_a_covered_region(self):
        self.released("narrowband", alone(REGION_ROWS["N5 covered region, narrowband"],
                                          self.rare(71016, 71067, 71109, 71111, 71125, 71162, 71172)))

    def test_l4_light_whose_hue_turns(self):
        self.released("turning hue", alone(turning_hue, SEEDS[:10]))

    # Pulses.
    def test_h1_slow_hearts_are_read_at_double_rate(self):
        self.released("34 to 44 BPM",
                      alone(heart(34.0, 44.0), (71003, 71006, 71007, 71008, 71009, 71011, 71012, 71013)))

    def test_j3_a_clean_pulse_that_swings_with_the_breath(self):
        rows = alone(breathing_swing, SEEDS[:40])
        right = count(rows, "alone", "right")
        self.defect(right >= 0.90 * len(rows), f"{right} of {len(rows)} read, limit 90%")

    def test_true_or_false_is_not_a_colour(self):
        results = odd_but_accepted()
        for name in ("true or false as a face sample", "true or false in the patch"):
            self.defect(results[name].startswith("refused"), f"{name}: {results[name]}")

    # Not part of the gate: another input, a measurement or the caller has to settle these.
    @unittest.skipIf(GATE, "needs a tracker of head and jaw, colour and rhythm do not settle it")
    def test_n6_s5_chewing_and_nodding(self):
        self.released("chewing", alone(chewing, (71010, 71019, 71028, 71037, 71042, 71062)))
        self.released("nod over redder skin",
                      alone(plain(d6.SPOOFS["S5 nod over redder skin"]), (71022, 71028, 71088, 71180, 71188)))

    @unittest.skipIf(GATE, "needs the strength and brightness share of real pulses")
    def test_j1_j2_strong_and_bright_pulses_are_withheld(self):
        for name, share in (("J1 pulse x 2", 0.90), ("J2 brightness 84 to 92%", 0.70)):
            rows = alone(GOOD_ROWS[name][0], SEEDS[:15])
            right = count(rows, "alone", "right")
            self.defect(right >= share * len(rows), f"{name}: {right} of {len(rows)} read")

    @unittest.skipIf(GATE, "concerns the caller, who has to compare the two rates")
    def test_w10_the_patch_approves_a_rate_that_another_model_got_wrong(self):
        rows = looks(spoof("S11 live, green lamp", {"lit": lit_wall}), SEEDS[:8])["lit"]
        self.released("v0.4 gives the rate", rows, "hand")
        self.assertEqual(count(rows, "agree"), 0)

    # Statements in D7_REPORT.md and D7_PLAN.md.
    @unittest.skipIf(GATE, "about the reviewed version")
    def test_k1_limits_changed_after_the_lock(self):
        changed = [name for name, a, b in limits_against_plan() if a != b]
        self.assertEqual((len(changed), len(LOCKED)), (19, 36))

    @unittest.skipIf(GATE, "about the reviewed version")
    def test_k3_the_d6_column_of_the_report_uses_the_rate_of_d7(self):
        try:
            row = d6_column(range(41000, 41025))["S12 live face, screen colours"]
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("needs git and commit 7ce2ae1")
        self.assertGreater(row["table bad"], 2 * row["own bad"])

    @unittest.skipIf(GATE, "about the reviewed version")
    def test_k4_the_harmonic_test_passes_without_the_harmonic_rule(self):
        result = harmonic_rule(range(41000, 41012))
        self.assertEqual(result["with"], result["without"])


if __name__ == "__main__":
    if "--probe" in sys.argv:
        main()
    elif "--repaired" in sys.argv:              # D7_AUDIT_GATE=1 for this gate, D6_AUDIT_GATE=1 for the older one
        if GATE == d6.GATE:
            sys.exit("set either D7_AUDIT_GATE=1 or D6_AUDIT_GATE=1")
        put_repairs_around_the_guard()
        unittest.main(module="__main__" if GATE else d6, argv=sys.argv[:1])
    else:
        unittest.main()
