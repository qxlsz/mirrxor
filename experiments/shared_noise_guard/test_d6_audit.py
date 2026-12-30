"""Red-team probes and regression tests of D6_multi_axis_guard, as locked in AUDIT_PLAN.md at cd2c375.

    python3 experiments/shared_noise_guard/test_d6_audit.py                   regression tests on a few seeds each
    D6_AUDIT_GATE=1 python3 experiments/shared_noise_guard/test_d6_audit.py   the same tests as a gate for a later guard
    python3 experiments/shared_noise_guard/test_d6_audit.py --probe spoofs    one probe group at full size

By default a test in `Defects` passes when the defect shows up as reported in AUDIT_REPORT.md. As a gate it demands
the limit from the plan. Every window is made from a seed. The reviewed modules are imported and never changed.
"""
from __future__ import annotations

import argparse
import cmath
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

FS, N, DC, TAU = dsp.FS, dsp.N_FRAMES, sc.BASE_RGB, sc.TWO_PI
GATE = os.environ.get("D6_AUDIT_GATE") == "1"
SEEDS = range(31000, 31300)
SWEEP_SEEDS = range(32000, 32100)
HARD = sc.SMOOTHED_SHARED_NEGATIVES + sc.SHUFFLED_ADVERSARIAL_NEGATIVES

# D6's ten limits, read from discriminators.py. `passes` must agree with the guard on every window.
LIMITS = dict(snr_full=12.0, local_snr=6.0, sub_agree=4, sub_snr_2nd=4.0, a_long=0.32,
              rho_chrom=0.04, cos_bvp2=0.82, cos_bvp3=0.65, c_roi=0.70, roi_med_snr=6.0)
# The limits of the first version (094fd5f), which had no local_snr.
FIRST = dict(snr_full=12.0, sub_agree=4, sub_snr_2nd=4.0, a_long=0.22, rho_chrom=0.06,
             cos_bvp2=0.80, cos_bvp3=0.85, delta_cos=0.02, c_roi=0.70, roi_med_snr=6.0)


def passes(ev, limits=LIMITS):
    return ev.amp >= 1e-4 and all(getattr(ev, name) >= limit for name, limit in limits.items())


def rng_for(probe, seed):
    digest = hashlib.sha256(f"d6_audit:v1:{probe}:{seed}".encode("ascii")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


# ---------------------------------------------------------------- colour

GREY = dsp.U_ILLUM
E1 = (0.0, math.sqrt(0.5), -math.sqrt(0.5))                       # first POS axis, G - B
E2 = (-2.0 / math.sqrt(6.0), 1.0 / math.sqrt(6.0), 1.0 / math.sqrt(6.0))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def colour_angle(v):
    """Angle of a relative colour change in the POS chrominance plane, in degrees from G - B."""
    return math.degrees(math.atan2(dot(v, E2), dot(v, E1)))


def turned(v, degrees):
    """The same colour change with another angle. Its brightness part and its size stay."""
    grey, size, a = dot(v, GREY), math.hypot(dot(v, E1), dot(v, E2)), math.radians(degrees)
    return tuple(grey * g + size * (math.cos(a) * x + math.sin(a) * y) for g, x, y in zip(GREY, E1, E2))


def pulse_colour(rng):
    """The author's box for pulse colours."""
    return (rng.uniform(0.28, 0.42), 1.0, rng.uniform(0.16, 0.28))


def tilted(rng, t):
    """Light whose green change is (1 + t) and whose red and blue changes are (1 - t)."""
    return tuple(w + rng.uniform(-0.02, 0.02) for w in (1.0 - t, 1.0 + t, 1.0 - t))


# Approximate sRGB colours of room light at 2700, 3000, 4000, 5000 and 6500 K.
ROOM = ((255, 167, 87), (255, 180, 107), (255, 209, 163), (255, 228, 206), (255, 249, 253))
CROSSTALK = ((0.85, 0.10, 0.05), (0.10, 0.80, 0.10), (0.05, 0.10, 0.85))
HALO = (((255, 69, 84), (8, 8, 10)), ((240, 54, 70), (250, 249, 246)))   # accent and page, dark and light theme


def linear(rgb):
    return [v / 255 / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in rgb]


def camera(rgb):
    return [dot(row, rgb) for row in CROSSTALK]


def screen(rng, pair=None):
    """Relative change per channel when a screen pulses between two colours in a lit room. The largest is 1."""
    room, share = camera(linear(rng.choice(ROOM))), rng.uniform(0.05, 0.5)
    a, b = [linear(p) for p in pair or [[255 * rng.random() for _ in range(3)] for _ in range(2)]]
    change, level = camera([x - y for x, y in zip(a, b)]), camera([(x + y) / 2 for x, y in zip(a, b)])
    rel = [d / (r + share * s) for d, r, s in zip(change, room, level)]
    top = max(map(abs, rel))
    return tuple(v / top for v in rel)


# ---------------------------------------------------------------- real pulses under stress

MODERATE = dict(mod=(0.0030, 0.0050), drift=4.0, h2=(0.15, 0.30), light=(0.0025, 0.0050), sensor=0.28,
                gain=(0.65, 1.35))
SUITES = {
    "pos_clean": dict(mod=(0.0045, 0.0075), drift=3.0, h2=(0.20, 0.35), light=(0.0008, 0.0018), sensor=0.22,
                      gain=(0.75, 1.25)),
    "pos_moderate_snr": MODERATE,
    "pos_low_snr": dict(mod=(0.0016, 0.0028), drift=3.0, h2=(0.15, 0.30), light=(0.0040, 0.0075), sensor=0.32,
                        gain=(0.70, 1.30)),
    "pos_high_common_starved": dict(MODERATE, shared=(0.020, 0.035)),
    "pos_low_common_starved": dict(MODERATE, local=(0.024, 0.036)),
}


def interp(at, xs, ys):
    """numpy.interp for sorted inputs."""
    out, j = [], 0
    for x in at:
        while j < len(xs) - 2 and xs[j + 1] <= x:
            j += 1
        if x <= xs[0]:
            out.append(ys[0])
        elif x >= xs[-1]:
            out.append(ys[-1])
        else:
            f = (x - xs[j]) / (xs[j + 1] - xs[j])
            out.append(ys[j] * (1.0 - f) + ys[j + 1] * f)
    return out


def pink(white):
    """The same draws with a 1/f spectrum and the same standard deviation (Kellet's three-pole filter)."""
    a = b = c = 0.0
    out = []
    for w in white:
        a, b, c = 0.99765 * a + 0.0990460 * w, 0.96300 * b + 0.2965164 * w, 0.57000 * c + 1.0526913 * w
        out.append(a + b + c + 0.1848 * w)
    mean, scale = sum(out) / len(out), dsp.std_pop(white) / dsp.std_pop(out)
    return [(v - mean) * scale for v in out]


def positive(suite, seed, pulse=1.0, clutter=1.0, angle=None, grey=None, ramp=0.0, swing=None, dead=None,
             burst=None, times=None, spectrum=None, vector=None):
    """The author's positive window, draw for draw. Each argument changes one thing and leaves the rest alone.

    pulse, clutter  strength of the pulse, and of the light clutter and sensor noise
    angle           colour angle of the pulse in degrees
    grey            (energy share, phase) of the brightness part of the pulse
    ramp, swing     heart rate change in BPM per second, or (BPM, Hz, phase) of a swing
    dead            region without a pulse
    burst           (shape, region gains, channel gains) of a movement, relative to the mean colour
    times           capture times. The window is then resampled to 30 Hz as in pulse.resample
    spectrum        function that recolours the sensor noise
    vector          pulse colour as relative R, G and B strength, at the author's strength in G
    """
    p, rng = SUITES[suite], sc._make_rng(suite, seed)
    shared = rng.uniform(*p["shared"]) if "shared" in p else 0.0
    local = rng.uniform(*p["local"]) if "local" in p else 0.0
    natural = not shared and not local
    bpm = rng.uniform(58.0, 152.0)
    drift = rng.uniform(-p["drift"], p["drift"])
    h2 = rng.uniform(*p["h2"])
    phi0, phi2 = rng.uniform(0.0, TAU), rng.uniform(-0.6, 0.6)
    mod = rng.uniform(*p["mod"])
    colour = pulse_colour(rng)
    slow = sc._slow_drift(rng, 0.08, 0.28)
    slow_amp = shared or rng.uniform(0.0025, 0.0045)
    local_amp = 0.0022 if natural else local
    light = sc._bandlimited_noise(rng)
    light_amp = rng.uniform(*p["light"])
    tilt = [1.0 + rng.uniform(-0.10, 0.10) for _ in range(3)]

    if ramp:                                        # keep the whole ramp between 58 and 152 BPM
        reach = 10.0 * abs(ramp)
        bpm, drift = 58.0 + reach + (bpm - 58.0) / 94.0 * (94.0 - 2.0 * reach), 20.0 * ramp
    grid = [i * (1.0 / FS) for i in range(N)]
    at = times or grid
    beat = [TAU * (bpm * t + drift * (t * t / 40.0 - t * 0.5)) / 60.0 + phi0 for t in at]
    if swing:
        size, hz, phase = swing
        beat = [b + size / 60.0 / hz * (math.cos(phase) - math.cos(TAU * hz * t + phase)) for b, t in zip(beat, at)]
    wave = [math.sin(b) + h2 * math.sin(2.0 * b + phi2) for b in beat]
    if vector:
        colour = tuple(v / vector[1] for v in vector)
    if angle is not None:
        colour = turned(colour, angle)
    side = None
    if grey:
        share, phase = grey
        chroma = [v - dot(colour, GREY) * g for v, g in zip(colour, GREY)]
        level = math.sqrt(dot(chroma, chroma) * share / (1.0 - share)) * GREY[0]
        colour, side = chroma, [level * math.sin(b + phase) for b in beat]
    if times:
        light, slow = interp(at, grid, light), interp(at, grid, slow)

    cube = []
    for r in range(3):
        gain = rng.uniform(*p["gain"])
        light_gain = rng.uniform(0.80, 1.20)
        slow_gain = rng.uniform(0.55, 1.45) if natural else 1.0
        own = sc._slow_drift(rng, 0.08 + 0.13 * r, 0.08 + 0.13 * r + 0.09) if local_amp else None
        own_tilt = [1.0 + rng.uniform(-0.08, 0.08) for _ in range(3)]
        if own and times:
            own = interp(at, grid, own)
        region = []
        for c in range(3):
            dc = DC[c]
            a, b = dc * mod * colour[c] * gain * pulse, dc * light_amp * tilt[c] * light_gain * clutter
            s = dc * slow_amp * slow_gain
            noise = sc._gauss_vec(rng, N, p["sensor"])
            if spectrum:
                noise = spectrum(noise)
            if r == dead:
                a = 0.0
            if own:
                k = dc * local_amp * own_tilt[c]
                x = [dc + a * w + b * i + s * d + k * o + clutter * n
                     for w, i, d, o, n in zip(wave, light, slow, own, noise)]
            else:
                x = [dc + a * w + b * i + s * d + clutter * n for w, i, d, n in zip(wave, light, slow, noise)]
            if side:
                k = dc * mod * gain * pulse
                x = [v + k * w for v, w in zip(x, side)]
            if burst:
                shape, regions, channels = burst
                k = dc * regions[r] * channels[c]
                x = [v + k * w for v, w in zip(x, shape)]
            region.append(interp(grid, times, x) if times else x)
        cube.append(region)
    return bpm, cube


BASE = "pos_moderate_snr"


def measured_angle(name, mean, spread):
    return lambda seed: positive(BASE, seed, angle=rng_for(name, seed).gauss(mean, spread))


def brightness_phase(seed):
    rng = rng_for("P3", seed)
    return positive(BASE, seed, grey=(rng.uniform(0.69, 0.83), rng.uniform(-math.pi, math.pi)))


def uneven_frames(seed):
    rng = rng_for("P6", seed)
    times = [i / FS + rng.uniform(-0.008, 0.008) for i in range(N)]
    return positive(BASE, seed, times=[t for i, t in enumerate(times) if i in (0, N - 1) or rng.random() >= 0.03])


def movement(seed):
    rng = rng_for("P7", seed)
    centre, hz, phase, size = rng.uniform(0, 20), rng.uniform(0.3, 3), rng.uniform(0, TAU), rng.uniform(0.01, 0.04)
    shape = [size * math.exp(-0.5 * ((i / FS - centre) / (2 / 3)) ** 2) * math.sin(TAU * hz * i / FS + phase)
             for i in range(N)]
    regions, channels = [rng.gauss(1, 0.3) for _ in range(3)], [rng.gauss(1, 0.1) for _ in range(3)]
    return positive(BASE, seed, burst=(shape, regions, channels))


def ramp(size):
    return lambda seed: positive(BASE, seed, ramp=rng_for(f"ramp{size}", seed).choice((-size, size)))


def swing(size, hz):
    return lambda seed: positive(BASE, seed, swing=(size, hz, rng_for(f"swing{size}", seed).uniform(0, TAU)))


PULSES = {
    "P0 none, clean": lambda s: positive("pos_clean", s),
    "P0 none, moderate": lambda s: positive(BASE, s),
    "P1 colour at 57 deg": lambda s: positive(BASE, s, angle=57.0),
    "P2 colour, UBFC-Phys rest": measured_angle("P2a", 96.6, 19.0),
    "P2 colour, CMU India": measured_angle("P2b", 109.6, 6.0),
    "P2 colour, CMU Sierra Leone": measured_angle("P2c", 115.5, 11.1),
    "P3 brightness part, any phase": brightness_phase,
    "P4 pulse / 3, clean": lambda s: positive("pos_clean", s, pulse=1 / 3),
    "P5 pulse / 5, clean": lambda s: positive("pos_clean", s, pulse=1 / 5),
    "P6 uneven frame times": uneven_frames,
    "P7 one 2 s movement": movement,
    "P8 ramp 0.5 BPM/s": ramp(0.5),
    "P9 ramp 1.0 BPM/s": ramp(1.0),
    "P10 one region lost": lambda s: positive(BASE, s, dead=rng_for("P10", s).randrange(3)),
    "P11 breathing swing 4 BPM": swing(4.0, 0.25),
    "-- ramp 1.5 BPM/s": ramp(1.5),
    "-- ramp 2.0 BPM/s": ramp(2.0),
    "-- slow breathing swing 8 BPM": swing(8.0, 0.1),
    "-- pulse / 4, clean": lambda s: positive("pos_clean", s, pulse=1 / 4),
    "-- pulse / 3, moderate": lambda s: positive(BASE, s, pulse=1 / 3),
    "-- pulse / 4, moderate": lambda s: positive(BASE, s, pulse=1 / 4),
    "-- pulse / 5, moderate": lambda s: positive(BASE, s, pulse=1 / 5),
}


# ---------------------------------------------------------------- spoofs without a pulse

def with_noise(rel, rng, sigma=0.22):
    """A window from relative colour changes rel[region][channel][frame]."""
    return [[[DC[c] * (1.0 + v) + rng.gauss(0.0, sigma) for v in rel[r][c]] for c in range(3)] for r in range(3)]


def lamp(rng, weights, strength=(0.008, 0.016), away_from=None):
    """The author's periodic light with other colour weights. Returns its rate and its relative change."""
    rate = rng.uniform(70.0, 140.0)
    while away_from is not None and abs(rate - away_from) < 15.0:
        rate = rng.uniform(70.0, 140.0)
    wave = sc._cardiac_wave(rng, rate, rng.uniform(-1.5, 1.5), rng.uniform(0.10, 0.25))
    size = rng.uniform(*strength)
    gains = [rng.uniform(0.85, 1.15) for _ in range(3)]
    return rate, [[[size * g * w * v for v in wave] for w in weights] for g in gains]


def bare_light(name, colour, strength=(0.008, 0.016)):
    def make(seed):
        rng = rng_for(name, seed)
        return None, with_noise(lamp(rng, colour(rng, seed), strength)[1], rng)
    return make


def light_on_face(name, colour, strength=(0.008, 0.016)):
    def make(seed):
        rng = rng_for(name, seed)
        bpm, face = positive(BASE, seed)
        rel = lamp(rng, colour(rng, seed), strength, away_from=bpm)[1]
        return bpm, [[[v * (1.0 + x) for v, x in zip(face[r][c], rel[r][c])] for c in range(3)] for r in range(3)]
    return make


def cycles(rng, per_minute, spread):
    """Phase from 0 to 1 per cycle. Every cycle has its own length."""
    phase, out = rng.random(), []
    length = 60.0 / per_minute * rng.gauss(1.0, spread)
    for _ in range(N):
        out.append(phase)
        phase += 1.0 / (FS * length)
        if phase >= 1.0:
            phase, length = phase - 1.0, 60.0 / per_minute * rng.gauss(1.0, spread)
    return out


GLOSS = tuple(DC[1] / v for v in DC)      # white light on top of this skin colour, relative to it


def nod(blood):
    """A nodding head. Both versions share every draw, one adds the slide over redder and paler skin."""
    def make(seed):
        rng = rng_for("nod", seed)
        phase = cycles(rng, rng.uniform(48.0, 90.0), rng.uniform(0.01, 0.04))
        h2, phi2 = rng.uniform(0.1, 0.3), rng.uniform(0.0, TAU)
        wave = [math.sin(TAU * p) + h2 * math.sin(2.0 * TAU * p + phi2) for p in phase]
        shade, slide, colour = rng.uniform(0.002, 0.010), rng.uniform(0.001, 0.005), pulse_colour(rng)
        gloss, forehead = shade * rng.uniform(0.0, 0.3), rng.choice((-1, 1))
        rel = []
        for r in range(3):
            a = shade * rng.uniform(0.6, 1.4) * (forehead if r == 0 else 1)
            b = gloss * rng.uniform(0.6, 1.4) * rng.choice((-1, 1))
            q = slide * rng.uniform(0.5, 1.5) * rng.choice((-1, 1)) * blood
            rel.append([[(a + b * GLOSS[c] + q * colour[c]) * w for w in wave] for c in range(3)])
        return None, with_noise(rel, rng)
    return make


def breathing(seed):
    rng = rng_for("S6", seed)
    phase = cycles(rng, rng.uniform(9.0, 24.0), 0.06)
    wave = [-math.cos(math.pi * p / 0.4) if p < 0.4 else math.cos(math.pi * (p - 0.4) / 0.6) for p in phase]
    shade, blood, colour = rng.uniform(0.005, 0.020), rng.uniform(0.0005, 0.003), pulse_colour(rng)
    rel = []
    for r in range(3):
        a, q = shade * rng.uniform(0.7, 1.3), blood * rng.uniform(0.7, 1.3)
        rel.append([[(a + q * colour[c]) * w for w in wave] for c in range(3)])
    return None, with_noise(rel, rng)


def codec(rng, rel, every, error=(0.0, 0.0, 0.0), fade=1.0, blocks=8, step=2.0):
    """Block means through an H.264-like quantizer. A block is held until its change reaches 5/6 of a step.

    A keyframe codes every block afresh, rounding towards mid-grey, and adds `error` in YCbCr, which then fades.
    """
    cube = []
    for r in range(3):
        gain = rng.uniform(0.7, 1.3)
        texture = [(rng.gauss(0, 3), rng.gauss(0, 1), rng.gauss(0, 1)) for _ in range(blocks)]
        coded = [[0.0, 0.0, 0.0] for _ in range(blocks)]
        out = ([], [], [])
        for t in range(N):
            red, green, blue = (DC[c] * (1.0 + rel[r][c][t]) for c in range(3))
            luma = 0.299 * red + 0.587 * green + 0.114 * blue
            source = (luma - 128.0, (blue - luma) / 1.772, (red - luma) / 1.402)
            left = gain * math.exp(-(t % every) / fade)
            total = [0, 0, 0]
            for b in range(blocks):
                have = coded[b]
                for k in range(3):
                    want = source[k] + texture[b][k] + rng.gauss(0.0, 0.5 if k == 0 else 0.25)
                    if t % every == 0:
                        have[k] = math.copysign(step * math.floor(abs(want) / step + 1 / 3), want)
                    elif abs(want - have[k]) >= step * 5 / 6:
                        gap = want - have[k]
                        have[k] += math.copysign(step * math.floor(abs(gap) / step + 1 / 6), gap)
                y, cb, cr = (have[k] + left * error[k] for k in range(3))
                for c, v in enumerate((y + 1.402 * cr, y - 0.344136 * cb - 0.714136 * cr, y + 1.772 * cb)):
                    total[c] += min(255, max(0, round(v + 128.0)))
            for c in range(3):
                out[c].append(total[c] / blocks)
        cube.append(list(out))
    return cube


def staircase(seed, pumping=False):
    rng = rng_for("S8" if pumping else "S7", seed)
    drift, size = sc._slow_drift(rng, 0.08, 0.35), rng.uniform(0.003, 0.009)
    rel = [[[size * g * v for v in drift]] * 3 for g in [rng.uniform(0.55, 1.45) for _ in range(3)]]
    if not pumping:
        return None, codec(rng, rel, every=250)
    every, error = rng.choice((12, 15, 20, 24, 30)), [rng.gauss(0, 1) for _ in range(3)]
    return None, codec(rng, rel, every, error, rng.uniform(2.0, 6.0))


def delayed_noise(seed):
    rng = rng_for("S9", seed)
    share, lag = rng.uniform(0.3, 0.7), rng.randint(1, 4)
    common = [dsp.boxcar_same(sc._gauss_vec(rng, N + 8), 9, 1.0 / 3.0) for _ in range(3)]
    cube = sc._base_cube()
    for r in range(3):
        for c in range(3):
            own = dsp.boxcar_same(sc._gauss_vec(rng), 9, 1.0 / 3.0)
            late = common[c][8 - r * lag:]
            cube[r][c] = [DC[c] + 0.25 * (share * a + (1.0 - share) * b) for a, b in zip(late, own)]
    return None, cube


def narrowband(seed, radius=0.98, most=40.0):
    """The author's neg_ar2_narrow_noise with a longer rhythm and a delay between regions."""
    rng = rng_for("S10", seed)
    hz = rng.uniform(65.0, 145.0) / 60.0
    lag = round(rng.uniform(0.0, most) / 360.0 * FS / hz)

    def noise(n):
        a1, a2, x, y, out = 2.0 * radius * math.cos(TAU * hz / FS), -radius * radius, 0.0, 0.0, []
        for t in range(600 + n):                                   # 600 frames to settle, longer than the author's 200
            x, y = y, a1 * y + a2 * x + rng.gauss(0.0, 1.0)
            if t >= 600:
                out.append(y)
        scale = 1.0 / max(dsp.std_pop(out), 1e-9)
        return [v * scale for v in out]

    common = [noise(N + 8) for _ in range(3)]
    mix = []
    for _ in range(3):
        row = [rng.gauss(0.0, 1.0) for _ in range(3)]
        mix.append([v / (math.sqrt(dot(row, row)) or 1.0) for v in row])
    size = rng.uniform(0.0035, 0.0065)
    cube = []
    for r in range(3):
        late, own = [s[8 - r * lag:] for s in common], [noise(N) for _ in range(3)]
        cube.append([[DC[c] * (1.0 + size * 0.5 * sum(m * (late[k][i] + own[k][i]) for k, m in enumerate(mix[c])))
                      + rng.gauss(0.0, 0.20) for i in range(N)] for c in range(3)])
    return None, cube


SPOOFS = {
    "S0 light in the pulse colour": bare_light("S0", lambda rng, s: pulse_colour(rng), (0.0030, 0.0075)),
    "S1 green light, tilt 30%": bare_light("S1", lambda rng, s: tilted(rng, 0.30)),
    "S2 magenta light, tilt 30%": bare_light("S2", lambda rng, s: tilted(rng, -0.30)),
    "S3 random screen colours": bare_light("S3", lambda rng, s: screen(rng)),
    "S4 nod, shading": nod(0),
    "S5 nod over redder skin": nod(1),
    "S6 breathing harmonics": breathing,
    "S7 codec staircase": staircase,
    "S8 keyframe pumping": lambda s: staircase(s, pumping=True),
    "S9 delayed smoothed noise": delayed_noise,
    "S10 narrowband noise": narrowband,
    "S11 live face, green light": light_on_face("S11", lambda rng, s: tilted(rng, 0.30)),
    "S12 live face, screen colours": light_on_face("S12", lambda rng, s: screen(rng)),
    "S13 dashboard halo": bare_light("S13", lambda rng, s: screen(rng, HALO[s % 2])),
}


# Added later: the same light at the strength of a pulse, 0.30 to 0.75%.
FAINT = (0.0030, 0.0075)
WEAK_LIGHT = {
    "S1 at pulse strength": bare_light("S1", lambda rng, s: tilted(rng, 0.30), FAINT),
    "S2 at pulse strength": bare_light("S2", lambda rng, s: tilted(rng, -0.30), FAINT),
    "S3 at pulse strength": bare_light("S3", lambda rng, s: screen(rng), FAINT),
    "S11 at pulse strength": light_on_face("S11", lambda rng, s: tilted(rng, 0.30), FAINT),
    "S12 at pulse strength": light_on_face("S12", lambda rng, s: screen(rng), FAINT),
}


# ---------------------------------------------------------------- the author's nine hard negatives with one knob turned

class Knob(random.Random):
    """The author's random source. Draws from the ranges in `swap` come from other ranges."""
    swap: dict = {}

    def uniform(self, a, b):
        return super().uniform(*self.swap.get((a, b), (a, b)))

    def randint(self, a, b):
        return super().randint(*self.swap.get((a, b), (a, b)))


@contextmanager
def knob(**swap):
    """Run the author's generators with other settings, in memory only."""
    ranges = {k: v for k, v in swap.items() if k not in ("width", "radius")}
    table = {}
    for name, factor in ranges.items():
        if name == "tilt":
            table[(-0.12, 0.12)] = (-0.12 * factor, 0.12 * factor)
        else:
            a, b = dict(block=(8, 20), jump=(12, 24))[name]
            table[(a, b)] = (round(a * factor), round(b * factor))

    def source(scenario, seed):
        digest = hashlib.sha256(f"shared_noise_guard:v1:{scenario}:{seed}".encode("ascii")).digest()
        rng = Knob(int.from_bytes(digest[:8], "big"))
        rng.swap = table
        return rng

    patches = [mock.patch.object(sc, "_make_rng", source)]
    if "width" in swap:
        width = swap["width"]
        patches.append(mock.patch.object(
            sc, "boxcar_same", lambda x, _w, _s: dsp.boxcar_same(x, width, 1.0 / math.sqrt(width))))
    if "radius" in swap:
        real = sc._ar2_noise
        patches.append(mock.patch.object(sc, "_ar2_noise", lambda rng, hz, _r: real(rng, hz, swap["radius"])))
    for p in patches:
        p.start()
    try:
        yield
    finally:
        for p in patches:
            p.stop()


def scrambled(seed, step=120.0):
    """The author's neg_roi_phase_scrambled with another phase step between regions."""
    rng = sc._make_rng("neg_roi_phase_scrambled", seed)
    bpm, phi0 = rng.uniform(65.0, 145.0), rng.uniform(0.0, TAU)
    mod, colour, omega = rng.uniform(0.0045, 0.0070), (0.35, 1.0, 0.22), TAU * (bpm / 60.0) / FS
    slow, slow_amp = sc._slow_drift(rng, 0.08, 0.25), rng.uniform(0.003, 0.005)
    strong, cube = rng.randrange(3), sc._base_cube()
    for r in range(3):
        phi = phi0 + r * (step / 120.0) * (TAU / 3.0)
        gain = rng.uniform(1.35, 1.60) if r == strong else rng.uniform(0.70, 0.90)
        for c in range(3):
            a, b = DC[c] * mod * colour[c] * gain, DC[c] * slow_amp
            for i in range(N):
                w = math.sin(omega * i + phi) + 0.20 * math.sin(2.0 * (omega * i + phi))
                cube[r][c][i] += a * w + b * slow[i] + rng.gauss(0.0, 0.22)
    return cube


def turned_generators(factor):
    """(generator, settings) for F4: one knob of each of the nine, moved by `factor`."""
    width = {0.8: 7, 1.2: 11}[factor]
    return [("neg_smix30", dict(width=width)), ("neg_smix50", dict(width=width)), ("neg_smix60", dict(width=width)),
            ("neg_illum_shared_band", dict(tilt=factor)), ("neg_ar2_narrow_noise", dict(radius=0.94 ** (1 / factor))),
            ("neg_block_shuffle_pulse", dict(block=factor)), ("neg_phase_jump_bvp", dict(jump=factor)),
            ("neg_periodic_illum", dict(tilt=factor)), ("neg_roi_phase_scrambled", dict(step=120.0 * factor))]


def negative(scenario, seed, **settings):
    if "step" in settings:
        return scrambled(seed, settings["step"])
    if settings:
        with knob(**settings):
            return sc.generate_trial(scenario, seed).rgb
    return sc.generate_trial(scenario, seed).rgb


# ---------------------------------------------------------------- scoring

@dataclasses.dataclass
class Look:
    """What the unchanged guard says about one window."""
    seed: int
    ev: dis.Evidence
    ok: bool
    reason: str
    score: float
    d0: dis.Decision
    first: bool
    true: float | None = None

    @property
    def error(self):
        return None if self.true is None else abs(self.ev.bpm - self.true)

    @property
    def right(self):
        return self.true is not None and self.error <= 5.0

    @property
    def wrong(self):
        return self.true is not None and self.error > 10.0

    @property
    def bad(self):
        """A reading that must not be released: any rate without a pulse, or one more than 10 BPM off."""
        return self.ok and (self.true is None or self.wrong)

    @property
    def d0_bad(self):
        return self.d0.accepted and (self.true is None or abs(self.d0.bpm - self.true) > 10.0)

    @property
    def d0_right(self):
        return self.d0.accepted and self.true is not None and abs(self.d0.bpm - self.true) <= 5.0

    @property
    def blockers(self):
        """D6's conditions that this window misses."""
        return [name for name, limit in LIMITS.items() if not getattr(self.ev, name) >= limit]


def look(cube, seed=0, true=None):
    ev = dis.extract_evidence(cube)
    out = dis.evaluate_all(ev)
    d6 = out["D6_multi_axis_guard"]
    if passes(ev) != d6.accepted and not GATE:
        raise AssertionError("LIMITS no longer match the guard")
    return Look(seed, ev, d6.accepted, d6.reason, d6.score, out["D0_v04_proxy"], passes(ev, FIRST), true)


def looks(make, seeds):
    out = []
    for seed in seeds:
        true, cube = make(seed)
        out.append(look(cube, seed, true))
    return out


def interval(k, n):
    """Exact 95% (Clopper-Pearson) interval for k of n, in percent."""
    def tail(p, lo, hi):
        return sum(math.exp(math.lgamma(n + 1) - math.lgamma(j + 1) - math.lgamma(n - j + 1)
                            + j * math.log(p) + (n - j) * math.log1p(-p)) for j in range(lo, hi + 1))

    def solve(f):
        a, b = 1e-12, 1.0 - 1e-12
        for _ in range(60):
            m = 0.5 * (a + b)
            a, b = (m, b) if f(m) else (a, m)
        return 0.5 * (a + b)
    low = 0.0 if k == 0 else solve(lambda p: tail(p, k, n) < 0.025)
    high = 1.0 if k == n else solve(lambda p: tail(p, 0, k) > 0.025)
    return 100 * low, 100 * high


def count(rows, test=lambda x: x.ok):
    return sum(1 for x in rows if test(x))


def share(rows, test=lambda x: x.ok):
    k, n = count(rows, test), len(rows)
    return f"{k}/{n} = {100 * k / n:.1f}% ({interval(k, n)[0]:.1f} to {interval(k, n)[1]:.1f})"


def yielded(rows, limits=None):
    """Share of windows accepted within 5 BPM, in percent. With `limits`, D6 is judged with those instead."""
    return 100 * count(rows, lambda x: x.right and (x.ok if limits is None else passes(x.ev, limits))) / len(rows)


def reasons(rows, most=3):
    return ", ".join(f"{r} {k}" for r, k in Counter(x.reason for x in rows if not x.ok).most_common(most)) or "-"


# ---------------------------------------------------------------- locked probe groups

def probe_spoofs(n):
    print(f"{'spoof':30s} {'D6':33s} {'D0':>4s} {'first':>5s}  D6 refuses for / D0 refuses for")
    scores = {}
    for name, make in SPOOFS.items():
        rows = looks(make, SEEDS[:n])
        first = count(rows, lambda x: x.first and (x.true is None or x.wrong))
        why = ", ".join(f"{r} {k}" for r, k in Counter(x.d0.reason for x in rows if not x.d0.accepted).most_common(2))
        print(f"{name:30s} {share(rows, lambda x: x.bad):33s} {count(rows, lambda x: x.d0_bad):4d} {first:5d}  "
              f"{reasons(rows)} / {why}")
        if rows[0].true is not None:
            print(f"{'':30s} D6 right {count(rows, lambda x: x.ok and x.right)}, "
                  f"D0 right {count(rows, lambda x: x.d0_right)}")
        print(f"{'':30s} seeds {[x.seed for x in rows if x.bad][:10]}", flush=True)
        scores[name.split()[0]] = [x.score for x in rows]
    good = [x.score for suite in SUITES for x in looks(lambda s: positive(suite, s), SEEDS[:min(n, 200)])]
    pooled = [v for i in range(1, 11) for v in scores[f"S{i}"]]
    print(f"ROC-AUC of D6, five positive suites against S1 to S10: {bench.roc_auc(good, pooled):.4f}")
    print("against one spoof: " + ", ".join(f"S{i} {bench.roc_auc(good, scores[f'S{i}']):.3f}" for i in range(11)))


def probe_pulses(n):
    print(f"{'stress':32s} {'yield':34s} {'peak right':>10s} {'wrong':>5s} {'D0 right':>8s}  withheld for")
    for name, make in PULSES.items():
        rows = looks(make, SEEDS[:n])
        print(f"{name:32s} {share(rows, lambda x: x.ok and x.right):34s} {count(rows, lambda x: x.right):10d} "
              f"{count(rows, lambda x: x.ok and x.wrong):5d} {count(rows, lambda x: x.d0_right):8d}  "
              f"{reasons(rows)}", flush=True)


def probe_weak(n):
    """What one limit on the height of the POS peak keeps at 1% false accepts on the same windows without a pulse."""
    for suite in ("pos_clean", BASE):
        blank = sorted((x.ev.snr_full for x in looks(lambda s: positive(suite, s, pulse=0.0), SEEDS[:n])), reverse=True)
        limit = blank[n // 100]
        for part in (1, 2, 3, 4, 5):
            rows = looks(lambda s: positive(suite, s, pulse=1 / part), SEEDS[:n])
            one = count(rows, lambda x: x.right and x.ev.snr_full > limit)
            print(f"{suite:18s} pulse / {part}: peak right {count(rows, lambda x: x.right):3d}, one limit {one:3d}, "
                  f"D6 {count(rows, lambda x: x.ok and x.right):3d} of {n}  {reasons(rows)}", flush=True)


BARS = {"pos_clean": 95, BASE: 95, "pos_low_snr": 70, "pos_high_common_starved": 90, "pos_low_common_starved": 90}


def probe_fragility(n):
    changes = {"unchanged": {}, "F1 pulse x 0.8": dict(pulse=0.8), "F2 clutter x 1.2": dict(clutter=1.2),
               "-- pulse x 1.2": dict(pulse=1.2), "-- clutter x 0.8": dict(clutter=0.8)}
    for label, change in changes.items():
        cells = []
        for suite, bar in BARS.items():
            rows = looks(lambda s: positive(suite, s, **change), SEEDS[:n])
            good = 100 * count(rows, lambda x: x.ok and x.right) / n
            cells.append(f"{suite[4:]} {good:.1f}{'' if good >= bar else ' BELOW ' + str(bar)}")
        print(f"{label:18s} " + ", ".join(cells), flush=True)


def probe_knobs(n):
    for factor in (0.8, 1.2):
        for scenario, settings in turned_generators(factor):
            rows = [look(negative(scenario, s, **settings), s) for s in SEEDS[:n]]
            print(f"F4 x {factor} {scenario:26s} {settings!s:32s} {share(rows)}", flush=True)


def moved(name, factor):
    """D6's limits with one of them moved. A cosine moves by a share of its angle."""
    value = LIMITS[name]
    if name in ("cos_bvp2", "cos_bvp3"):
        value = math.cos(math.acos(value) * (2.0 - factor))
    elif name == "sub_agree":
        value += 1 if factor > 1 else -1
    else:
        value *= factor
    return dict(LIMITS, **{name: value})


def probe_lock(n):
    """L2 to L4 on the nine hard negatives, and F3, all from one set of windows."""
    neg = {g: [look(negative(g, s), s) for s in SEEDS[:n]] for g in HARD}
    old = {g: [look(negative(g, s), s) for s in SEEDS[:100]] for g in sc.LEGACY_NEGATIVES}
    pos = {p: looks(lambda s: positive(p, s), SEEDS[:200]) for p in SUITES}
    print("L2, L4: accepted, first version, D0, highest score, share at 80% of the limit")
    for g, rows in neg.items():
        print(f"  {g:26s} {share(rows)}  first {count(rows, lambda x: x.first)}  "
              f"D0 {count(rows, lambda x: x.d0.accepted)}  "
              f"max {max(x.score for x in rows):.2f}  near {share(rows, lambda x: x.score >= 0.8)}  "
              f"max rho {max(x.ev.rho_chrom for x in rows):.4f}  max c_roi {max(x.ev.c_roi for x in rows):.2f}  "
              f"max a_long {max(x.ev.a_long for x in rows):.2f}")
    print("L3: accepted after deleting one condition, per generator")
    for name in LIMITS:
        rest = {k: v for k, v in LIMITS.items() if k != name}
        hits = {g: count(rows, lambda x: passes(x.ev, rest)) for g, rows in neg.items()}
        noticed = [f"{g[4:]} {k}" for g, k in hits.items() if k > 0.01 * n]
        verdict = "noticed by " + ", ".join(noticed) if noticed else f"UNNOTICED, most {max(hits.values())}"
        print(f"  {name:12s} {verdict}")
    print("F3: each limit moved by 20%")
    for name in LIMITS:
        for factor in (0.8, 1.2):
            limits = moved(name, factor)
            fa = {g: 100 * count(rows, lambda x: passes(x.ev, limits)) / len(rows)
                  for g, rows in {**old, **neg}.items()}
            keep = {p: yielded(rows, limits) for p, rows in pos.items()}
            broken = [f"{g} accepts {v:.1f}%" for g, v in fa.items() if v > 1.0]
            broken += [f"{p} keeps {v:.1f}% < {BARS[p]}" for p, v in keep.items() if v < BARS[p]]
            print(f"  {name:12s} {limits[name]:7.3f}  low_snr {keep['pos_low_snr']:5.1f}  "
                  f"{'; '.join(broken) or 'all bars hold'}")


def probe_sweeps(n):
    seeds = SWEEP_SEEDS[:n]

    def line(label, rows, bad=lambda x: x.ok):
        print(f"  {label:26s} {share(rows, bad)}", flush=True)
    for side, sign in (("green", 1), ("magenta", -1)):
        for t in (0.12, 0.16, 0.20, 0.24, 0.28, 0.32, 0.36, 0.40):
            make = bare_light(f"T1{side}", lambda rng, s: tilted(rng, sign * t))
            line(f"{side} light, tilt {t:.2f}", looks(make, seeds))
    for radius in (0.94, 0.96, 0.97, 0.98, 0.985, 0.99):
        line(f"pole radius {radius}", [look(negative("neg_ar2_narrow_noise", s, radius=radius), s) for s in seeds])
    for step in (10, 20, 30, 40, 50, 60, 90):
        line(f"region phase step {step}", [look(scrambled(s, step), s) for s in seeds])
    for factor in (1, 2, 3, 4, 6):
        line(f"block length x {factor}", [look(negative("neg_block_shuffle_pulse", s, block=factor), s) for s in seeds])
    for factor in (1, 2, 3, 4, 6):
        line(f"jump interval x {factor}", [look(negative("neg_phase_jump_bvp", s, jump=factor), s) for s in seeds])
    for degrees in (0, 10, 21, 35, 45, 50, 55, 60, 65, 70, 80, 90, 100, 110):
        rows = looks(lambda s: positive(BASE, s, angle=degrees), seeds)
        print(f"  pulse angle {degrees:3d}: yield {count(rows, lambda x: x.ok and x.right):3d}, peak right "
              f"{count(rows, lambda x: x.right):3d}, D0 right {count(rows, lambda x: x.d0_right):3d} of {n}  "
              f"{reasons(rows)}", flush=True)


def reproduce():
    """I1: the author's 1,700 trials against results.json. Wall time and the gate on it depend on the machine."""
    want = json.loads((HERE / "results.json").read_text())
    have = json.loads(json.dumps(bench.run_suite(range(13000, 13100))))
    print("runtime", have["runtime"], "published", want["runtime"])
    differ = [] if have["scenario_broadband_common"] == want["scenario_broadband_common"] else ["broadband common"]
    for name, row in want["discriminators"].items():
        for key in ("pooled", "roc_auc_all_neg", "roc_auc_hard_neg", "scenarios"):
            if have["discriminators"][name][key] != row[key]:
                differ.append(f"{name}.{key}")
    return differ


def fft_error(size):
    """I2: largest error of the reviewed FFT against a direct sum, relative to the largest value."""
    rng = rng_for("I2", size)
    x = [complex(rng.gauss(0, 1), rng.gauss(0, 1)) for _ in range(size)]
    turn = [cmath.exp(-1j * TAU * k / size) for k in range(size)]
    direct = [sum(v * turn[k * i % size] for i, v in enumerate(x)) for k in range(size)]
    return max(abs(a - b) for a, b in zip(dsp.fft_complex(x, size), direct)) / max(map(abs, direct))


def sixty_fps(seed, bpm=140.0):
    """20 s of a clear pulse at 60 frames per second."""
    rng = rng_for("I3", seed)
    return [[[DC[c] * (1.0 + 0.006 * w * math.sin(TAU * bpm / 60.0 * i / 60.0)) + rng.gauss(0.0, 0.22)
              for i in range(1200)] for c, w in enumerate((0.35, 1.0, 0.22))] for _ in range(3)]


def odd_inputs():
    """I3: what the guard does with input that it must never accept."""
    good = positive("pos_clean", 31000)[1]
    refused = dis.extract_evidence(nod(0)(31000)[1])

    def spoiled(value):
        cube = [[list(x) for x in region] for region in good]
        cube[1][1][100] = value
        return cube
    windows = {
        "one NaN sample": spoiled(math.nan), "one infinite sample": spoiled(math.inf),
        "only NaN": [[[math.nan] * N] * 3] * 3, "two regions": good[:2],
        "10 s window": [[x[:300] for x in region] for region in good],
        "30 s window": [[x + x[:300] for x in region] for region in good],
        "20 s at 60 frames per second, 140 BPM": sixty_fps(31000),
    }
    out = {}
    for name, cube in windows.items():
        try:
            d6 = dis.evaluate_all(dis.extract_evidence(cube))["D6_multi_axis_guard"]
            out[name] = f"ACCEPTED {d6.bpm:.1f} BPM" if d6.accepted else f"refused, {d6.reason}"
        except (IndexError, ValueError, ZeroDivisionError) as e:
            out[name] = f"refused by {type(e).__name__}"
    blank = dataclasses.replace(refused, **{name: math.nan for name in LIMITS})
    d6 = dis.evaluate_all(blank)["D6_multi_axis_guard"]
    out["refused window whose ten values are NaN"] = f"ACCEPTED {d6.bpm:.1f} BPM" if d6.accepted else "refused"
    return out


def changed_files():
    """I4: reviewed files whose SHA-256 differs from the table in AUDIT_PLAN.md."""
    table = dict(re.findall(r"^\| `([\w.]+)` \| `([0-9a-f]{64})` \|$", (HERE / "AUDIT_PLAN.md").read_text(), re.M))
    if len(table) != 11:
        raise AssertionError(f"expected 11 hashes, found {len(table)}")
    return [name for name, want in table.items() if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != want]


def probe_integrity(n):
    print("I1 differences from results.json:", reproduce() or "none")
    print("I2 relative error of the FFT:", {size: f"{fft_error(size):.1e}" for size in (512, 1024)})
    for name, result in odd_inputs().items():
        print(f"I3 {name:42s} {result}")
    print("I4 changed files:", changed_files() or "none")


# ---------------------------------------------------------------- added after the locked results were known

# Pulse colours of the optical model in docs/lighting-spectrum-cri-rppg.md at ee6c68f, and the one measured by
# de Haan and van Leest (2014) under a halogen lamp, as quoted there.
VECTORS = {"daylight D65": (0.43, 0.78, 0.45), "MacBook XDR display": (0.27, 0.85, 0.46),
           "2700 K lamp": (0.33, 0.80, 0.50), "low-CRI cool LED": (0.58, 0.73, 0.37),
           "blue dark-mode screen": (0.53, 0.76, 0.38), "measured, halogen": (0.33, 0.77, 0.53)}
COLOURS = dict(white=(255, 255, 255), green=(52, 199, 89), red=(255, 59, 48), blue=(0, 122, 255), yellow=(255, 204, 0),
               purple=(175, 82, 222), pink=(255, 45, 85), teal=(48, 176, 199))


def probe_later(n):
    """Follow-up questions. Exploratory: none of this was locked, and it reuses the locked seeds."""
    print("Condition that alone stops a window. Deleting it would release exactly these")
    names = {k: v for k, v in SPOOFS.items() if k.split()[0] in {f"S{i}" for i in (1, 2, 3, 4, 5, 6, 8, 9, 10)}}
    for title, group in (("spoofs", names), ("pulses", PULSES)):
        for name, make in group.items():
            rows = looks(make, SEEDS[:n])
            alone = Counter(x.blockers[0] for x in rows if len(x.blockers) == 1 and (title == "spoofs" or x.right))
            print(f"  {name:32s} {dict(alone.most_common(5))}", flush=True)
    print("Ramp in BPM per second: yield")
    for size in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        print(f"  {size}: {share(looks(ramp(size), SWEEP_SEEDS), lambda x: x.ok and x.right)}", flush=True)
    print("Page that pulses between black and one colour, S3 room light: accepted by D6, by D0")
    for name, rgb in COLOURS.items():
        rows = looks(bare_light("page" + name, lambda rng, s: screen(rng, (rgb, (0, 0, 0)))), SWEEP_SEEDS)
        print(f"  {name:8s} {share(rows)}  D0 {count(rows, lambda x: x.d0.accepted)}", flush=True)
    print("Pulse colours of our own optical model, and the measured one: yield")
    for name, vector in VECTORS.items():
        rows = looks(lambda s: positive(BASE, s, vector=vector), SEEDS[:n])
        print(f"  {name:22s} {colour_angle(vector):5.1f} deg  {share(rows, lambda x: x.ok and x.right)}  "
              f"D0 right {count(rows, lambda x: x.d0_right)}  {reasons(rows)}", flush=True)
    print("Sensor noise with the same strength and a 1/f spectrum: yield")
    for suite in SUITES:
        rows = looks(lambda s: positive(suite, s, spectrum=pink), SEEDS[:n])
        print(f"  {suite:26s} {share(rows, lambda x: x.ok and x.right)}  peak right {count(rows, lambda x: x.right)}  "
              f"D0 right {count(rows, lambda x: x.d0_right)}  {reasons(rows)}", flush=True)


def without_common_gate():
    """The reviewed module with the proxy's `common` limits taken out, compiled in memory only."""
    source = (HERE / "discriminators.py").read_text()
    for old, new in (("and 0.45 <= v04_common <= 0.90", ""), ("and 0.45 <= ev.v04_common <= 0.90", ""),
                     ("ev.v04_common < 0.45 or ev.v04_common > 0.90", "False")):
        if source.count(old) != 1:
            raise AssertionError(f"the reviewed source changed: {old}")
        source = source.replace(old, new)
    module = types.ModuleType(dis.__name__ + "_without_common")
    module.__package__ = dis.__package__
    sys.modules[module.__name__] = module
    exec(compile(source, module.__name__, "exec"), module.__dict__)
    return module


def probe_chain(n):
    """The three ways to combine D6 with the author's v0.4 proxy. The proxy gives the rate."""
    module = without_common_gate()
    print("v04: proxy as it is. A: D6 instead of the common gate. A+: A, but common <= 0.90 stays. B: proxy and D6")

    def row(name, make, seeds):
        total = Counter()
        for seed in seeds:
            true, cube = make(seed)
            ev = module.extract_evidence(cube)
            out = module.evaluate_all(ev)
            rest, d6 = out["D0_v04_proxy"], out["D6_multi_axis_guard"].accepted
            if not rest.accepted:
                continue
            low, high = ev.v04_common >= 0.45, ev.v04_common <= 0.90
            off = math.inf if true is None else abs(rest.bpm - true)
            kind = "bad" if off > 10.0 else "right" if off <= 5.0 else "near"
            for way, released in (("v04", low and high), ("A", d6), ("A+", d6 and high), ("B", d6 and low and high)):
                total[way, kind] += released
        cells = [f"{way:>3s} {total[way, 'bad']:3d} bad {total[way, 'right']:3d} right"
                 for way in ("v04", "A", "A+", "B")]
        print(f"  {name:32s} {' | '.join(cells)}  of {len(seeds)}", flush=True)
    for name, make in {**SPOOFS, **WEAK_LIGHT}.items():
        row(name, make, SEEDS[:n])
    for suite in SUITES:
        row(suite, lambda s: positive(suite, s), SEEDS[:200])
    for name, make in PULSES.items():
        if not name.startswith("P0"):
            row(name, make, SEEDS[:200])


PROBES = dict(spoofs=(probe_spoofs, 300), pulses=(probe_pulses, 200), weak=(probe_weak, 200),
              fragility=(probe_fragility, 200), knobs=(probe_knobs, 200), lock=(probe_lock, 300),
              sweeps=(probe_sweeps, 100), integrity=(probe_integrity, 100), later=(probe_later, 200),
              chain=(probe_chain, 300))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--probe", choices=PROBES, required=True)
    parser.add_argument("--seeds", type=int, help="seeds per row, default as in the plan")
    args = parser.parse_args()
    run, size = PROBES[args.probe]
    clock, cpu = time.perf_counter(), time.process_time()
    run(args.seeds or size)
    print(f"{args.probe}: {time.perf_counter() - clock:.1f} s wall, {time.process_time() - cpu:.1f} s CPU, "
          f"{bench.peak_rss_mb():.1f} MiB peak")


# ---------------------------------------------------------------- regression tests

class Harness(unittest.TestCase):
    """The probes change what they say they change, and nothing else."""

    def test_unstressed_windows_equal_the_authors(self):
        for suite in SUITES:
            for seed in (2003, 13007, 31000):
                trial = sc.generate_trial(suite, seed)
                self.assertTrue(positive(suite, seed) == (trial.true_bpm, trial.rgb), (suite, seed))

    def test_neutral_knobs_equal_the_authors(self):
        neutral = dict(neg_smix30=dict(width=9), neg_illum_shared_band=dict(tilt=1),
                       neg_ar2_narrow_noise=dict(radius=0.94), neg_block_shuffle_pulse=dict(block=1),
                       neg_phase_jump_bvp=dict(jump=1), neg_periodic_illum=dict(tilt=1),
                       neg_roi_phase_scrambled=dict(step=120.0))
        for scenario, settings in neutral.items():
            self.assertTrue(negative(scenario, 31000, **settings) == sc.generate_trial(scenario, 31000).rgb, scenario)
        self.assertIs(sc.boxcar_same, dsp.boxcar_same)

    def test_a_turned_colour_keeps_its_brightness_part_and_size(self):
        colour = (0.35, 1.0, 0.22)
        self.assertAlmostEqual(colour_angle(colour), 21.05, places=2)
        for degrees in (57.0, 96.6, 115.5):
            other = turned(colour, degrees)
            self.assertAlmostEqual(colour_angle(other), degrees)
            self.assertAlmostEqual(dot(other, GREY), dot(colour, GREY))
            self.assertAlmostEqual(dot(other, other), dot(colour, colour))

    @unittest.skipIf(GATE, "a later guard may change these files")
    def test_reviewed_files_are_unchanged(self):
        self.assertEqual(changed_files(), [])


class Holds(unittest.TestCase):
    """What the audit confirmed."""

    def test_fft_matches_a_direct_sum(self):
        for size in (512, 1024):
            self.assertLess(fft_error(size), 1e-12)

    def test_the_nine_negatives_are_refused_on_new_seeds(self):
        for scenario in HARD:
            self.assertEqual([s for s in SEEDS[:10] if look(negative(scenario, s)).ok], [], scenario)

    def test_shuffle_and_shared_noise_follow_v11(self):
        """v11/contrast.py: slow + (rgb - slow)[order]. v11/adapter.py: m * x[:, :1] + (1 - m) * x."""
        cube, state = positive(BASE, 31000)[1], random.Random(5)
        mixed, order, blocks, start = sc._block_shuffle_cube(cube, random.Random(5)), [], [], 0
        while start < N:
            blocks.append(range(start, min(start + state.randint(8, 20), N)))
            start = blocks[-1].stop
        state.shuffle(blocks)
        order = [i for block in blocks for i in block]
        x = cube[2][1]
        padded = x[22:0:-1] + x + x[-2:-24:-1]
        slow = [sum(padded[i:i + 45]) / 45 for i in range(N)]
        for i in range(N):
            self.assertAlmostEqual(mixed[2][1][i], slow[i] + x[order[i]] - slow[order[i]], places=9)
        for m in (0.3, 0.6):
            draw = random.Random(7)
            raw = [[[draw.gauss(0, 1) for _ in range(N)] for _ in range(3)] for _ in range(3)]
            smooth = [[[DC[c] + 0.25 * sum(v[max(0, i - 4):i + 5]) / 3 for i in range(N)] for c, v in enumerate(r)]
                      for r in raw]
            have = sc._smix_cube(random.Random(7), m)
            for i in range(N):
                self.assertAlmostEqual(have[2][0][i], m * smooth[0][0][i] + (1 - m) * smooth[2][0][i], places=9)

    def test_both_starved_suites_are_read(self):
        for suite in ("pos_high_common_starved", "pos_low_common_starved"):
            self.assertGreaterEqual(yielded(looks(lambda s: positive(suite, s), SEEDS[:12])), 90)

    def test_spoofs_that_are_refused(self):
        for name in ("S4 nod, shading", "S6 breathing harmonics", "S7 codec staircase", "S9 delayed smoothed noise"):
            self.assertEqual(count(looks(SPOOFS[name], SEEDS[:10])), 0, name)

    def test_stresses_that_are_tolerated(self):
        for name in ("P4 pulse / 3, clean", "P6 uneven frame times", "P7 one 2 s movement", "P8 ramp 0.5 BPM/s",
                     "P11 breathing swing 4 BPM"):
            self.assertGreaterEqual(yielded(looks(PULSES[name], SEEDS[:12])), 90, name)

    def test_no_stressed_pulse_gets_a_wrong_rate(self):
        for name, make in PULSES.items():
            self.assertEqual(count(looks(make, SEEDS[:4]), lambda x: x.bad), 0, name)


class Defects(unittest.TestCase):
    """What the audit found. `safe` is the limit from the plan."""

    def defect(self, safe, found):
        if GATE:
            self.assertTrue(safe, found)
        else:
            self.assertFalse(safe, f"no longer shows up, run with D6_AUDIT_GATE=1: {found}")

    def spoof(self, name, seeds):
        rows = looks(SPOOFS[name], seeds)
        bad = count(rows, lambda x: x.bad)
        self.defect(bad <= 0.01 * len(rows), f"{name}: {bad} of {len(rows)} released")

    def withheld(self, name, floor, seeds=SEEDS[:20]):
        got = yielded(looks(PULSES[name], seeds))
        self.defect(got >= floor, f"{name}: {got:.0f}% read, limit {floor}%")

    # Light. For the rarer ones, seeds that D6 accepted in the full run.
    def test_s1_green_light(self):
        self.spoof("S1 green light, tilt 30%", SEEDS[:10])

    def test_s2_magenta_light(self):
        self.spoof("S2 magenta light, tilt 30%", SEEDS[:10])

    def test_s3_random_screen_colours(self):
        self.spoof("S3 random screen colours", (31020, 31024, 31025, 31033, 31048, 31050, 31056, 31057))

    def test_s5_nod_over_redder_skin(self):
        self.spoof("S5 nod over redder skin", (31012, 31027, 31061, 31097, 31116, 31126, 31135, 31152))

    def test_s8_keyframe_pumping(self):
        self.spoof("S8 keyframe pumping", (31001, 31010, 31018, 31026, 31030, 31071))

    def test_s10_narrowband_noise(self):
        self.spoof("S10 narrowband noise", (31041, 31051, 31098, 31104, 31129, 31148, 31211, 31245))

    def test_s11_live_face_reads_the_green_light(self):
        self.spoof("S11 live face, green light", SEEDS[:10])

    def test_s12_live_face_reads_the_screen(self):
        self.spoof("S12 live face, screen colours", (31010, 31030, 31037, 31039, 31040, 31046, 31074, 31083))

    # Real pulses.
    def test_p1_pulse_colour_pos_was_designed_for(self):
        self.withheld("P1 colour at 57 deg", 90)

    def test_p2_pulse_colours_measured_on_real_faces(self):
        for name in ("P2 colour, UBFC-Phys rest", "P2 colour, CMU India", "P2 colour, CMU Sierra Leone"):
            self.withheld(name, 70, SEEDS[:12])

    def test_p3_brightness_part_with_any_phase(self):
        self.withheld("P3 brightness part, any phase", 90, SEEDS[:40])

    def test_p5_pulse_five_times_weaker(self):
        weak = yielded(looks(PULSES["P5 pulse / 5, clean"], SEEDS[:40]))
        twin = yielded(looks(PULSES["P0 none, clean"], SEEDS[:40]))
        self.defect(weak >= 60 and twin - weak <= 15, f"{weak:.0f}% against {twin:.0f}% for the unchanged pulse")

    def test_p9_heart_rate_changing_by_1_bpm_per_second(self):
        self.withheld("P9 ramp 1.0 BPM/s", 70)

    def test_p10_one_region_without_a_pulse(self):
        self.withheld("P10 one region lost", 70)

    # Small shifts of the author's own settings.
    def test_f1_f2_a_20_percent_weaker_signal(self):
        for change in (dict(pulse=0.8), dict(clutter=1.2)):
            got = yielded(looks(lambda s: positive("pos_low_snr", s, **change), SEEDS[:60]))
            self.defect(got >= 70, f"pos_low_snr {change}: {got:.0f}% read, limit 70%")

    @unittest.skipIf(GATE, "uses the limits of the reviewed version")
    def test_f3_long_lag_limit_has_no_room_either_way(self):
        got = yielded(looks(lambda s: positive("pos_low_snr", s), SEEDS[:60]), moved("a_long", 1.2))
        self.defect(got >= 70, f"limit 20% higher: pos_low_snr {got:.0f}% read")
        seeds = (31147, 31164, 31224, 31287)
        extra = [s for s in seeds if passes(look(negative("neg_phase_jump_bvp", s)).ev, moved("a_long", 0.8))]
        self.defect(not extra, f"limit 20% lower: neg_phase_jump_bvp accepted for {extra}")

    def test_f4_phase_jumps_20_percent_further_apart(self):
        found = [s for s in (31035, 31041, 31051) if look(negative("neg_phase_jump_bvp", s, jump=1.2)).ok]
        self.defect(not found, f"accepted for {found}")

    @unittest.skipIf(GATE, "uses the limits of the reviewed version")
    def test_l3_seven_conditions_can_go_without_any_negative_noticing(self):
        rows = [look(negative(g, s)) for g in HARD for s in SEEDS[:20]]
        silent = [k for k in LIMITS if not any(passes(x.ev, {a: b for a, b in LIMITS.items() if a != k}) for x in rows)]
        for name in ("snr_full", "local_snr", "sub_agree", "sub_snr_2nd", "cos_bvp2", "cos_bvp3", "roi_med_snr"):
            self.assertIn(name, silent)
        self.defect(not silent, f"unnoticed: {silent}")

    # Input that must never be accepted.
    def test_i3_wrong_length_wrong_frame_rate_and_nan(self):
        results = odd_inputs()
        for name in ("one NaN sample", "one infinite sample", "only NaN", "two regions", "10 s window"):
            self.assertTrue(results[name].startswith("refused"), (name, results[name]))
        for name in ("30 s window", "20 s at 60 frames per second, 140 BPM", "refused window whose ten values are NaN"):
            self.defect(results[name].startswith("refused"), f"{name}: {results[name]}")


if __name__ == "__main__":
    if "--probe" in sys.argv:
        main()
    else:
        unittest.main()
