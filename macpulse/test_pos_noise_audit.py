"""Adversarial audit of the Mac POS noise fix at 04641c2. See AUDIT_POS_PLAN.md.

    python -m unittest macpulse.test_pos_noise_audit                          a few seeds per row
    MAC_POS_AUDIT_GATE=1 python -m unittest macpulse.test_pos_noise_audit     the same tests as a gate
    python -m macpulse.test_pos_noise_audit 1 2 --log run.jsonl               families of the plan at full size

By default a test passes when the result is as reported. As a gate it demands the limits, and
MAC_POS_AUDIT_TARGET=module:function points it at a repaired rule. A rule that takes `background` is also given
the green level of the wall behind the face, as the browser's estimator is.

NumPy only, one process, one thread. The reviewed files are only read.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
from dataclasses import dataclass
import functools
import hashlib
import importlib
import inspect
import json
import math
import os
from pathlib import Path
import re
import resource
import shutil
import subprocess
import sys
import time
import types
import unittest
import warnings

import numpy as np

from macpulse import features as signal

ROOT = Path(__file__).resolve().parents[1]
REVIEWED = {
    "macpulse/features.py": "df2f791ff3ec78530fb0542c12e7a47b907b7108009011390e77fa0cf94117ff",
    "macpulse/pos_decoder.py": "f0270424da7180dc41734da361a6901efefcb7b3799f00a426a17371ad6d8539",
    "macpulse/test_pos_noise_guard.py": "85d9d2fd07dc9299240cc93568772d08d2b61147fc949a1db446c598d5a2a5d2",
    "docs/mac-camera-preflight.md": "f9b544d250e543addc234ab7c42044f081cc53f6d33a1667c958241d322e2822",
}
GATE = os.environ.get("MAC_POS_AUDIT_GATE") == "1"
TARGET = os.environ.get("MAC_POS_AUDIT_TARGET")
REHEARSAL, LOCKED = 300000, 301000  # repairs: 303000 to 304299, then 309000 onward to score them

N, FS, TAU = 600, 30.0, 2.0 * math.pi
GRID = np.arange(N) / FS


# ---------------------------------------------------------------- the two rules


def main_rule(rgb):
    """`POSDecoder.estimate` at ff7b5dc, line for line. 04641c2 left every function it calls as it was."""
    if np.isfinite(rgb).all():
        data = signal.features(rgb)
        scores = data[1][signal.BPM]
        values = signal.measurements(data, scores)
        if np.isfinite(scores).all() and np.isfinite(values).all():
            return signal._decide(values, signal.BASE_GATES), scores
    return dict(bpm=None, quality=None, reasons=["non_finite_input"]), np.full(len(signal.BPM), np.nan)


@functools.cache
def new_rule():
    """The reviewed rule, or the one that MAC_POS_AUDIT_TARGET names."""
    if not TARGET:
        return signal.estimate_pos
    module, name = TARGET.split(":")
    return globals()[name] if module == "macpulse.test_pos_noise_audit" else getattr(importlib.import_module(module), name)


@dataclass
class Window:
    rgb: np.ndarray  # frames x 3 regions x 3 channels
    bpm: float | None = None  # true mean rate, None without a pulse
    times: np.ndarray | None = None  # capture times, 30 per second if None
    wall: np.ndarray | None = None  # green level behind the face


def read(rule, window):
    """What the app would show: the shared resampling step, then the rule. Returns rate, reason and peak."""
    flags = set()
    times = GRID if window.times is None else window.times
    rgb = signal.resample(times, window.rgb, flags)
    if rgb is None:
        return None, "+".join(sorted(flags)), None
    if "background" in inspect.signature(rule).parameters:
        row, scores = rule(rgb, background=window.wall)
    else:
        row, scores = rule(rgb)
    peak = int(signal.BPM[scores.argmax()]) if np.isfinite(scores).all() else None
    return row["bpm"], "+".join(row["reasons"]), peak


# ---------------------------------------------------------------- the author's recipes, draw for draw

PLAIN = np.array([165.0, 122.0, 95.0])
TONES = {1: ((218.0, 178.0, 155.0), 1.00), 2: ((195.0, 150.0, 122.0), 0.95), 3: ((165.0, 122.0, 95.0), 0.90),
         4: ((138.0, 96.0, 70.0), 0.82), 5: ((108.0, 74.0, 54.0), 0.70), 6: ((82.0, 56.0, 41.0), 0.58)}
AUTHOR_COLOUR = (0.12 / 165.0, 0.55 / 122.0, 0.08 / 95.0)
U_BVP = np.array([-0.28, -0.84, -0.46]) / np.linalg.norm([-0.28, -0.84, -0.46])


def rng_for(name, seed):
    """A second stream, so that a change leaves every draw of the author's recipe alone."""
    digest = hashlib.sha256(f"mac_pos_audit:{name}:{seed}".encode("ascii")).digest()
    return np.random.default_rng(int.from_bytes(digest[:8], "big"))


def unit(x):
    x = x - x.mean()
    return x / max(1e-9, float(x.std()))


def ar1(rng, tau, std):
    keep = math.exp(-1.0 / (FS * tau))
    kick = std * math.sqrt(1.0 - keep * keep)
    draws = rng.standard_normal(N + 1)
    x, out = std * float(draws[0]), []
    for step in (kick * draws[1:]).tolist():
        out.append(x)
        x = keep * x + step
    return np.array(out)


def ar2(rng, hz, radius, burn=200, n=N):
    a1, a2 = 2.0 * radius * math.cos(TAU * hz / FS), -(radius * radius)
    x = y = 0.0
    out = []
    for step in rng.standard_normal(n + burn).tolist():
        x, y = y, a1 * y + a2 * x + step
        out.append(y)
    return unit(np.array(out[burn:]))


class Face:
    """`_clean_face`. Change the parts, then render."""

    def __init__(self, seed, scene="still", tone=None):
        rng = self.rng = np.random.default_rng(seed)
        self.tone = tone or seed % 6 + 1
        base, mel = TONES[self.tone]
        base = np.array(base)
        offset = np.array([[3.5, 2.0, 1.5], [-1.5, -1.0, -0.5], [-2.0, -1.0, -1.0]]) * (base / PLAIN)
        self.level = base[None, :] + offset
        self.pulse = np.array(AUTHOR_COLOUR) * mel
        breath, strength = rng.uniform(0.20, 0.33), rng.uniform(0.55, 1.00)
        self.sensor = rng.uniform(0.14, 0.24) if self.tone >= 5 else rng.uniform(0.25, 0.45)
        shared, own = rng.uniform(0.001, 0.002) * mel, rng.uniform(0.0008, 0.0018) * mel
        room = ar1(rng, 4.0, 0.005)
        self.light = np.stack([room + ar1(rng, 3.0, 0.0035) for _ in range(3)], axis=1)
        self.warm, self.green = np.zeros((N, 3)), np.zeros((N, 3))
        angle = rng.uniform(0.0, math.pi)
        com = ar1(rng, 0.3, shared)
        for r in range(3):
            ow = ar1(rng, 0.3, own)
            a2 = angle + rng.uniform(-0.6, 0.6)
            self.warm[:, r] = com * math.cos(angle) + ow * math.cos(a2)
            self.green[:, r] = com * math.sin(angle) + ow * math.sin(a2)
        if scene == "breathing":
            size, sec = rng.uniform(0.01, 0.025), rng.uniform(0.35, 0.60)
            pa, pb, ang = rng.uniform(0.0, TAU, 3)
            chest = np.sin(TAU * breath * GRID + pa) + sec * np.sin(2.0 * TAU * breath * GRID + pb)
            for r in range(3):
                k = size * rng.uniform(0.4, 1.0)
                self.light[:, r] += k * chest
                self.warm[:, r] += 0.12 * k * chest * math.cos(ang)
                self.green[:, r] += 0.12 * k * chest * math.sin(ang)
        bpm = (58, 66, 74, 82, 92, 104)[int(rng.integers(0, 6))] + rng.uniform(-2.0, 2.0)
        wander = 2.0 if scene == "restless" else 1.0
        fast, slow = wander * rng.uniform(1.0, 4.0), wander * rng.uniform(1.0, 3.0)
        pa, pb, self.ha, self.hb = rng.uniform(0.0, TAU, 4)
        self.h2, self.h3 = rng.uniform(0.15, 0.35), rng.uniform(0.03, 0.10)
        self.rates = bpm + fast * np.sin(TAU * breath * GRID + pa) + slow * np.sin(TAU * 0.095 * GRID + pb)
        self.start = rng.uniform(0.0, TAU)
        self.gain = strength * rng.uniform(0.90, 1.15, size=(1, 3, 1))
        self.lamp = self.swing = self.added = None

    @property
    def bpm(self):
        return float(self.rates.mean())

    def colour(self, rgb):
        """Another pulse colour at the same strength in green."""
        self.pulse = np.array(rgb) / rgb[1] * self.pulse[1]
        return self

    def rate(self, centre, slope=0.0):
        """The same wander around another rate, which may rise or fall by `slope` BPM per second."""
        self.rates = self.rates - self.rates.mean() + centre + slope * (GRID - 10.0)
        return self

    def beat(self):
        return self.start + np.cumsum(TAU * self.rates / (60.0 * FS))

    def render(self, times=None, wall=None):
        beat, light, warm, green = self.beat(), self.light, self.warm, self.green
        if times is not None:
            on = lambda x: np.stack([np.interp(times, GRID, v) for v in x.T], axis=1)
            beat, light, warm, green = np.interp(times, GRID, beat), on(light), on(warm), on(green)
        wave = np.sin(beat) + self.h2 * np.sin(2.0 * beat + self.ha) + self.h3 * np.sin(3.0 * beat + self.hb)
        v = (1.0 + light[:, :, None] + np.array([1.0, 0.0, -1.0]) * warm[:, :, None]
             + np.array([-0.5, 1.0, -0.5]) * green[:, :, None] + self.gain * self.pulse * wave[:, None, None])
        if self.swing is not None:  # brightness at the pulse rate: size per region, phase
            size, phase = self.swing
            v = v + size * np.sin(beat + phase)[:, None, None]
        if self.lamp is not None:
            v = v * (1.0 + self.lamp)
        x = self.level[None, :, :] * v
        if self.added is not None:
            x = x + self.added
        rgb = np.clip(x + self.rng.normal(0.0, self.sensor, size=(len(beat), 3, 3)), 1.0, 254.0)
        return Window(rgb, self.bpm, times, quiet_wall(self.tone, self.start) if wall is None else wall)


def lit_wall(rng, change, share):
    """Green level behind the face. The wall gets `share` times the relative change on the face."""
    return rng.uniform(60.0, 200.0) * (1.0 + share * change) + rng.normal(0.0, 0.1, len(change))


def quiet_wall(*key):
    rng = rng_for("wall", key)
    return lit_wall(rng, 0.003 * np.sin(TAU * rng.uniform(0.02, 0.1) * GRID), 1.0)


STRONG, WEAK = (0.008, 0.030), (0.0015, 0.006)
ON_WALL = (0.5, 1.5)


def flicker(rng, tint, size, avoid=None, gains=(0.90, 1.10), regions=(0, 1, 2)):
    """Relative change (frames, regions, channels) of a lamp as in `_periodic_illum`. A complex tint is out of step."""
    while True:
        rate = rng.uniform(60.0, 150.0)
        if avoid is None or abs(rate - avoid) >= 20.0:
            break
    turn = TAU * rate * GRID / 60.0 + rng.uniform(0.0, TAU)
    turn = np.exp(1j * turn) + rng.uniform(0.0, 0.2) * np.exp(1j * (2.0 * turn + rng.uniform(-0.6, 0.6)))
    turn = (turn - turn.mean()) / turn.imag.std()
    rel = rng.uniform(*size)
    gain = np.zeros(3)
    gain[list(regions)] = rng.uniform(*gains, size=len(regions))
    return rel * gain[None, :, None] * (np.asarray(tint)[None, None, :] * turn[:, None, None]).imag, rel * turn.imag


def author_lamp(seed, tint=None, size=None):
    """`_periodic_illum`. The tint may be replaced and the strength moved to another range."""
    rng = np.random.default_rng(seed)
    base = np.array(TONES[int(rng.integers(1, 7))][0]) * rng.uniform(0.92, 1.08, size=(3, 1))
    bpm, phi0, h2, phi2 = (rng.uniform(*r) for r in ((60.0, 150.0), (0.0, TAU), (0.0, 0.2), (-0.6, 0.6)))
    ang = TAU * bpm * GRID / 60.0 + phi0
    wave = unit(np.sin(ang) + h2 * np.sin(2.0 * ang + phi2))
    rel = rng.uniform(*STRONG)
    own = rng.uniform(0.92, 1.08, size=(1, 1, 3))
    if size:
        rel = size[0] + (rel - STRONG[0]) / (STRONG[1] - STRONG[0]) * (size[1] - size[0])
    if tint is not None:
        own = np.reshape(tint, (1, 1, 3))
    gain = rng.uniform(0.90, 1.10, size=(1, 3, 1))
    rgb = np.clip(base[None] * (1.0 + rel * gain * own * wave[:, None, None])
                  + rng.normal(0.0, 0.15, size=(N, 3, 3)), 5.0, 250.0)
    return Window(rgb, None, wall=lit_wall(rng_for("lit", seed), rel * wave, rng_for("share", seed).uniform(*ON_WALL)))


def s09(seed, noise=1.0, sway=1.0, whole=False, n=N):
    """`_s09_pure_noise`, optionally with other strengths, whole numbers or more frames."""
    rng = np.random.default_rng(seed)
    skin = PLAIN * rng.uniform(0.92, 1.08)
    level = np.array([0.9867, 0.97, 0.97])[:, None] * skin[None, :]
    hz, phase = rng.uniform(0.15, 0.45), rng.uniform(0.0, TAU)
    slow = 1.0 + 0.0025 * sway * np.sin(TAU * hz * (np.arange(n) / FS) + phase)
    sigma = np.array([0.09 / math.sqrt(3.0), 0.095 / math.sqrt(2.0), 0.095 / math.sqrt(2.0)])
    grain = rng.normal(0.0, 1.0, size=(n, 3, 3)) * sigma[None, :, None] * noise
    rgb = np.clip(level[None, :, :] * slow[:, None, None] + grain, 0.0, 255.0)
    return Window(np.round(rgb) if whole else rgb, None, wall=quiet_wall("s09", seed))


def s09_published(seed):
    """`S09` of be95f65 averaged to three regions. The author's test recipe leaves out its shot noise."""
    rng = np.random.default_rng(seed)
    skin = np.array([185.0, 138.0, 112.0]) * rng.uniform(0.92, 1.08)
    hz, phase = rng.uniform(0.15, 0.45), rng.uniform(0.0, TAU)
    slow = 1.0 + 0.0025 * np.sin(TAU * hz * GRID + phase)
    rgb = np.empty((N, 3, 3))
    for r, tiles in enumerate((((0.96, 0.09), (1.04, 0.09), (0.96, 0.09)), ((1.02, 0.09), (0.92, 0.10)),
                               ((1.02, 0.09), (0.92, 0.10)))):
        level = np.mean([light for light, _ in tiles]) * skin
        sigma = np.sqrt(sum(noise ** 2 + 0.00018 * light * skin for light, noise in tiles)) / len(tiles)
        rgb[:, r] = level * slow[:, None] + rng.normal(0.0, 1.0, size=(N, 3)) * sigma
    return Window(rgb, None, wall=quiet_wall("s09", seed))


def smix(seed, mix):
    """`_smix_noise`."""
    raw = np.random.default_rng(seed).normal(0.0, 1.0, size=(N, 3, 3))
    smooth = np.stack([np.convolve(v, np.ones(9) / 3.0, "same") for v in raw.reshape(N, 9).T], axis=1).reshape(N, 3, 3)
    mixed = mix * smooth[:, :1, :] + (1.0 - mix) * smooth
    return Window(np.clip(PLAIN[None, None, :] + 0.25 * mixed, 0.0, 255.0), None, wall=quiet_wall("smix", seed))


def narrow_noise(seed, shared=0.5, radius=(0.92, 0.96), size=(0.005, 0.015), n=N):
    """`_ar2_colored_noise`, optionally with a rhythm that lasts longer."""
    rng = np.random.default_rng(seed)
    base = np.array(TONES[int(rng.integers(1, 7))][0]) * rng.uniform(0.92, 1.08, size=(3, 1))
    hz, rad = rng.uniform(65.0, 145.0) / 60.0, rng.uniform(*radius)
    burn = 200 if radius[1] <= 0.96 else 1000
    make = lambda: np.stack([ar2(rng, hz, rad, burn, n) for _ in range(3)], axis=1)
    common, own = make(), np.stack([make() for _ in range(3)], axis=1)
    rel = rng.uniform(*size)
    rgb = base[None] * (1.0 + rel * (shared * common[:, None, :] + (1.0 - shared) * own))
    return Window(np.clip(rgb + rng.normal(0.0, 0.15, size=(n, 3, 3)), 5.0, 250.0), None, wall=quiet_wall("ar2", seed))


def phase_jumps(seed, every=(25, 55), n=N):
    """`_phase_jump_bvp`, optionally with longer pieces between the jumps."""
    rng = np.random.default_rng(seed)
    base = np.array(TONES[int(rng.integers(1, 7))][0]) * rng.uniform(0.92, 1.08, size=(3, 1))
    bpm, rel = rng.uniform(62.0, 145.0), rng.uniform(0.005, 0.009)
    colour = U_BVP * rng.uniform(0.85, 1.15, size=3)
    colour /= np.linalg.norm(colour)
    grid, wave, i = np.arange(n) / FS, np.empty(n), 0
    while i < n:
        end = min(n, i + int(rng.integers(*every)))
        wave[i:end] = np.sin(TAU * bpm * grid[i:end] / 60.0 + rng.uniform(0.0, TAU))
        i = end
    rgb = base[None] * (1.0 + rel * colour[None, None, :] * wave[:, None, None])
    return Window(np.clip(rgb + rng.normal(0.0, 0.18, size=(n, 3, 3)), 5.0, 250.0), None, wall=quiet_wall("jump", seed))


def edge(seed, spill=0.05):
    """`_edge_localized_flicker`: one lit region whose neighbour gets the share `spill` of the light."""
    rng = np.random.default_rng(seed)
    bpm, phi = rng.uniform(62.0, 140.0), rng.uniform(0.0, TAU)
    ang = TAU * bpm * GRID / 60.0 + phi
    wave = np.sin(ang) + 0.15 * np.sin(2.0 * ang)
    strength, colour = rng.uniform(0.03, 0.06), np.array([0.30, 0.85, 0.45])[None, :]
    out = np.broadcast_to(PLAIN[None, None, :], (N, 3, 3)).copy()
    lit = seed % 3
    out[:, lit, :] += PLAIN * strength * colour * wave[:, None]
    out[:, (lit + 1) % 3, :] += PLAIN * (spill * strength) * colour * wave[:, None]
    rgb = np.clip(out + rng.normal(0.0, 0.08, size=(N, 3, 3)), 1.0, 254.0)
    return Window(rgb, None, wall=lit_wall(rng_for("edge", seed), 0.85 * strength * wave, 0.3))


# ---------------------------------------------------------------- colours of real light


def _spectra():
    """Lamps, camera curves and rooms of docs/lighting-spectrum-cri-rppg.md at ee6c68f, table 1."""
    wl = np.arange(400.0, 681.0)
    bump = lambda mid, width: np.exp(-0.5 * ((wl - mid) * 2.0 * math.sqrt(2.0 * math.log(2.0)) / width) ** 2)
    fall = lambda x: 1.0 / (1.0 + np.exp(x))
    glow = lambda kelvin: wl ** -5.0 / (np.exp(1.438777e7 / (wl * kelvin)) - 1.0)
    lamps = {
        "daylight": glow(6500.0),
        "tungsten": glow(2700.0),
        "cool LED": bump(450, 22) + 0.62 * bump(558, 110) * fall((wl - 625) / 18),
        "LED 4500 K": 0.55 * bump(450, 22) + 0.28 * bump(485, 35) + 0.55 * bump(545, 85) + 0.65 * bump(625, 75),
        "warm LED": 0.20 * bump(450, 22) + 0.60 * bump(590, 130),
        "MacBook": bump(455, 22) + 0.72 * bump(532, 40) + 1.15 * bump(631, 12),
        "OLED": 0.95 * bump(455, 28) + 0.75 * bump(527, 38) + 0.85 * bump(612, 42),
        "green screen": 0.72 * bump(532, 40),
    }
    camera = np.stack([0.90 * bump(605, 75) + 0.12 * bump(650, 55) + 0.05 * bump(535, 50),
                       bump(535, 85) + 0.06 * bump(465, 50) + 0.06 * bump(605, 50),
                       0.85 * bump(460, 75) + 0.08 * bump(530, 50)])
    camera = camera * fall((410 - wl) / 6) * fall((wl - 665) / 6)
    return {k: camera @ v / (v @ bump(555, 100)) for k, v in lamps.items()}


SEEN = _spectra()
ROOMS = ("daylight", "tungsten", "cool LED", "LED 4500 K", "warm LED")


def lamp_in_room(lamp, room, share=0.3):
    """Relative change per channel when `lamp` flickers and gives `share` of the light by lux. The largest is 1."""
    v = share * SEEN[lamp] / (share * SEEN[lamp] + (1.0 - share) * SEEN[room])
    return v / v.max()


# Pulse colours by light, table 1 of the same document. Halogen is measured (de Haan and van Leest 2014).
BY_LIGHT = {
    "daylight": (0.43, 0.78, 0.45), "tungsten": (0.33, 0.80, 0.50), "led4500": (0.39, 0.80, 0.46),
    "macbook": (0.27, 0.85, 0.46), "oled": (0.34, 0.80, 0.50), "nightshift": (0.20, 0.82, 0.54),
    "darkmode": (0.53, 0.76, 0.38), "halogen": (0.33, 0.77, 0.53), "cool_led": (0.58, 0.73, 0.37),
    "author": AUTHOR_COLOUR,
}
E1 = np.array([0.0, 1.0, -1.0]) / math.sqrt(2.0)  # first POS axis, green minus blue
E2 = np.array([-2.0, 1.0, 1.0]) / math.sqrt(6.0)
# Median angle, its spread, and the brightness share of the energy at the pulse rate (Kaur et al. 2026).
# The share for speaking is not printed. It is set to the value of the same people at rest.
REAL_FACES = {"rest": (96.6, 19.0, 0.83), "speaking": (109.6, 9.6, 0.83),
              "india": (109.6, 6.0, 0.69), "sierra_leone": (115.5, 11.1, 0.78)}


def random_screen(rng):
    """S3 of 382ef87: a screen that pulses between two random colours in a lit room. The largest change is 1."""
    room = np.array(((255, 167, 87), (255, 180, 107), (255, 209, 163), (255, 228, 206), (255, 249, 253))[rng.integers(5)])
    linear = lambda v: np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    mix = np.array(((0.85, 0.10, 0.05), (0.10, 0.80, 0.10), (0.05, 0.10, 0.85)))
    a, b = linear(rng.random(3)), linear(rng.random(3))
    v = mix @ (a - b) / (mix @ linear(room / 255.0) + rng.uniform(0.05, 0.5) * (mix @ (a + b)) / 2.0)
    return v / np.abs(v).max()


# ---------------------------------------------------------------- rows


@dataclass(frozen=True)
class Row:
    family: int
    build: object  # seed -> Window
    n: int = 300
    limit: float | None = 0.01  # most wrong readings, rules H4 and C1
    face: bool = False  # an ordinary face, rules H5 and C2
    floor: float | None = None  # least yield, rule C2
    demand: bool = True  # the gate asks for it
    added: bool = False  # not in the locked plan, does not count for the verdict


ROWS: dict[str, Row] = {}


def add(name, family, build, **rules):
    if rules.get("face"):
        rules.setdefault("n", 200)
    ROWS[name] = Row(family, build, **rules)


def tilted(rng, colour):
    return np.array(colour) + rng.uniform(-0.02, 0.02, 3)


LAMPS = {"white": (1.0, 1.0, 1.0), "warm": (1.3, 1.0, 0.7), "cool": (0.7, 1.0, 1.3),
         "magenta": (1.3, 0.7, 1.3), "green": (0.7, 1.3, 0.7)}


def lamp_on_face(name, seed, colour, size, share=ON_WALL, regions=(0, 1, 2), gains=(0.90, 1.10)):
    rng, face = rng_for(name, seed), Face(seed)
    tint = colour(rng) if callable(colour) else tilted(rng, colour)
    face.lamp, wave = flicker(rng, tint, size, face.bpm, gains, regions)
    return face.render(wall=lit_wall(rng, wave * abs(np.asarray(tint)[1]), rng.uniform(*share)))


for _name, _colour in LAMPS.items():
    for _word, _size in (("strong", STRONG), ("weak", WEAK)):
        _row = f"{_name}_{_word}"
        add(_row, 1, lambda s, r=_row, c=_colour, z=_size: author_lamp(s, tilted(rng_for(r, s), c), z))
        add(_row + "_face", 2, lambda s, r=_row, c=_colour, z=_size: lamp_on_face(r, s, c, z))

WHITE_PAIRS = [(a, b) for a in SEEN if a != "green screen" for b in ROOMS if a != b]


def screen_light(name, seed, colour, size, share=(0.02, 0.20)):
    """A screen as the only thing that changes. The wall gets little of it (3c4e57e audit plan, section 2)."""
    window, rng = author_lamp(seed, colour, size), rng_for(name, seed)
    ripple = (window.rgb[:, :, 1].mean(1) / window.rgb[:, :, 1].mean() - 1.0)
    window.wall = lit_wall(rng, ripple, rng.uniform(*share))
    return window


add("room_lamps", 3, lambda s: author_lamp(s, lamp_in_room(*WHITE_PAIRS[s % len(WHITE_PAIRS)])))
add("screen_green", 3, lambda s: screen_light("green", s, lamp_in_room("green screen", ROOMS[s % 5]), WEAK), demand=False)
add("screen_green_face", 3, lambda s: lamp_on_face("screen_green", s, lamp_in_room("green screen", ROOMS[s % 5]), WEAK,
                                                   share=(0.02, 0.20)), demand=False)


def screen_random(seed):
    rng = rng_for("screen_random", seed)
    change, wave = flicker(rng, random_screen(rng), (0.008 / math.sqrt(2.0), 0.016 / math.sqrt(2.0)), gains=(0.85, 1.15))
    rgb = PLAIN * (1.0 + change) + rng.normal(0.0, 0.22, size=(N, 3, 3))
    return Window(rgb, None, wall=lit_wall(rng, change[:, :, 1].mean(1), rng.uniform(*ON_WALL)))


def ksf_ripple(seed):
    """Mains ripple folded into the pulse band. The slow red phosphor damps red and shifts it by 80 degrees."""
    rng = rng_for("ksf_ripple", seed)
    red = rng.uniform(0.16, 0.19) * np.exp(1j * math.radians(80.0) * rng.choice((-1.0, 1.0)))
    change, wave = flicker(rng, (red, 1.0, rng.uniform(0.9, 1.1)), (0.005, 0.030))
    base = np.array(TONES[int(rng.integers(1, 7))][0])
    rgb = np.clip(base * (1.0 + change) + rng.normal(0.0, 0.15, size=(N, 3, 3)), 5.0, 250.0)
    return Window(rgb, None, wall=lit_wall(rng, wave, rng.uniform(*ON_WALL)))


add("screen_random", 3, screen_random)
add("ksf_ripple", 3, ksf_ripple)

for _mix in (30, 40, 50, 60, 70, 80, 90):
    add(f"smix{_mix}", 4, lambda s, m=_mix: smix(s, m / 100.0))

add("narrow_author", 5, lambda s: narrow_noise(s, 0.8 if s % 2 else 0.5))
for _radius in (97, 98, 99):
    add(f"narrow_{_radius}", 5, lambda s, r=_radius / 100.0: narrow_noise(s, 0.8 if s % 2 else 0.5, (r, r)), demand=_radius < 99)
# The white-balance guard stops most noise of the author's strength. These are as weak as a pulse.
for _name, _radius in (("author", (0.92, 0.96)), ("97", (0.97, 0.97)), ("98", (0.98, 0.98)), ("99", (0.99, 0.99))):
    add(f"narrow_{_name}_weak", 5, lambda s, r=_radius: narrow_noise(s, 0.8 if s % 2 else 0.5, r, WEAK),
        demand=_name in ("author", "97"), added=True)


def one_over_f(seed):
    """`s09` plus 0.5 DN of 1/f noise with a correlation of 0.3 to 0.7 between the regions."""
    window, rng = s09(seed), rng_for("one_over_f", seed)
    f = np.maximum(np.fft.rfftfreq(N, 1 / FS), 1 / 20.0)[:, None]
    make = lambda k: np.fft.irfft(np.fft.rfft(rng.standard_normal((N, k)), axis=0) / np.sqrt(f), N, axis=0)
    rho = rng.uniform(0.3, 0.7)
    common, own = make(3), make(9).reshape(N, 3, 3)
    x = math.sqrt(rho) * common[:, None, :] + math.sqrt(1.0 - rho) * own
    window.rgb = np.clip(window.rgb + 0.5 * x / x.std(), 0.0, 255.0)
    return window


def illum_shared_band(seed):
    """`neg_illum_shared_band` of the browser suite (b6e6284), the locked control missing from the results."""
    rng = rng_for("illum_shared_band", seed)
    low = np.convolve(rng.standard_normal(N), np.ones(9) / 9.0, "same")
    low = low - np.convolve(np.pad(low, 22, mode="reflect"), np.ones(45) / 45.0, "valid")
    base = np.array(TONES[int(rng.integers(1, 7))][0]) * rng.uniform(0.92, 1.08, size=(3, 1))
    change = rng.uniform(0.008, 0.025) * rng.uniform(0.65, 1.0, size=(1, 3, 1)) * rng.uniform(0.88, 1.12, size=(1, 1, 3))
    rgb = base[None] * (1.0 + change * unit(low)[:, None, None]) + rng.normal(0.0, 0.25, size=(N, 3, 3))
    return Window(np.clip(rgb, 5.0, 250.0), None, wall=quiet_wall("band", seed))


add("s09", 6, s09, n=1000, limit=0.001)
add("s09_published", 6, s09_published, n=1000, limit=0.001, added=True)
add("s09_quiet", 6, lambda s: s09(s, noise=0.3))
add("s09_loud", 6, lambda s: s09(s, noise=5.0))
add("s09_still", 6, lambda s: s09(s, sway=0.0))
add("s09_sway", 6, lambda s: s09(s, sway=8.0))
add("s09_whole", 6, lambda s: s09(s, noise=3.0, whole=True))
add("one_over_f", 6, one_over_f)
add("illum_shared_band", 6, illum_shared_band)

add("jumps_author", 7, phase_jumps, n=1000)
add("jumps_2_to_3_s", 7, lambda s: phase_jumps(s, (60, 91)), demand=False)


def shuffled(name, seed, shortest, longest):
    """A still face whose slow part stays and whose rest is cut into blocks and mixed (v0.11)."""
    window, rng = Face(seed).render(), rng_for(name, seed)
    x = window.rgb
    slow = np.stack([np.convolve(np.pad(v, 22, mode="reflect"), np.ones(45) / 45.0, "valid") for v in x.reshape(N, 9).T],
                    axis=1).reshape(N, 3, 3)
    cuts = [0]
    while cuts[-1] < N:
        cuts.append(min(N, cuts[-1] + int(rng.integers(shortest, longest + 1))))
    blocks = [np.arange(a, b) for a, b in zip(cuts, cuts[1:])]
    order = np.concatenate([blocks[k] for k in rng.permutation(len(blocks))])
    return Window(np.clip(slow + (x - slow)[order], 1.0, 254.0), None, wall=window.wall)


# No rule tried here refuses blocks of 1 and 2 s, so the gate does not ask for it.
for _row, _a, _b, _rules in (("frames", 1, 1, {}), ("blocks_0_5s", 8, 20, {}), ("blocks_1s", 30, 30, dict(demand=False)),
                             ("blocks_2s", 60, 60, dict(demand=False)), ("blocks_3s", 90, 90, dict(limit=None)),
                             ("blocks_5s", 150, 150, dict(limit=None)), ("blocks_10s", 300, 300, dict(limit=None))):
    add("shuffled_" + _row, 8, lambda s, r=_row, a=_a, b=_b: shuffled(r, s, a, b), **_rules)

for _light, _colour in BY_LIGHT.items():
    add("pulse_" + _light, 9, lambda s, c=_colour: Face(s).colour(c).render(), face=True,
        floor=None if _light == "cool_led" else 0.85, demand=_light != "cool_led")


def as_on_real_faces(name, seed):
    """A daylight pulse turned to a measured angle, with the measured share of brightness at any phase."""
    mean, spread, share = REAL_FACES[name]
    rng, face = rng_for(name, seed), Face(seed).colour(BY_LIGHT["daylight"])
    size = float(np.linalg.norm(face.pulse - face.pulse.mean()))
    angle = math.radians(rng.normal(mean, spread))
    face.pulse = size * (math.cos(angle) * E1 + math.sin(angle) * E2)
    face.swing = face.gain * size * math.sqrt(share / (1.0 - share) / 3.0), rng.uniform(0.0, TAU)
    return face.render()


def with_brightness(seed, share):
    face = Face(seed).colour(BY_LIGHT["daylight"])
    face.pulse = face.pulse + share * face.pulse[1]
    return face.render()


for _group in REAL_FACES:
    add("real_" + _group, 10, lambda s, g=_group: as_on_real_faces(g, s), face=True, demand=False)
for _share in (20, 40, 80):
    add(f"brightness_{_share}", 10, lambda s, b=_share / 100.0: with_brightness(s, b), face=True)

for _tone in TONES:
    for _scene in ("still", "breathing", "restless"):
        add(f"tone{_tone}_{_scene}", 11, lambda s, t=_tone, k=_scene: Face(s, k, t).render(), n=100, face=True, demand=False)


def dark(seed, noise=False, pulse=1.0, warm=False):
    face = Face(seed, tone=5 + seed % 2)
    if noise:  # the noise of tones I to IV
        face.sensor = 0.25 + (face.sensor - 0.14) / 0.10 * 0.20
    face.gain = face.gain * pulse
    if warm:  # 2700 K, and a camera that corrects only part of it
        face.colour(BY_LIGHT["tungsten"])
        face.level = face.level * np.array([1.10, 0.80, 0.35])
    return face.render()


add("dark_even_noise", 11, lambda s: dark(s, noise=True), face=True)
add("dark_half_pulse", 11, lambda s: dark(s, pulse=0.5), face=True)
add("dark_warm_room", 11, lambda s: dark(s, warm=True), face=True)


def moving_rate(name, seed, slope=0.0, swing=0.0, hz=(0.2, 0.3)):
    rng, face = rng_for(name, seed), Face(seed)
    face.rate(rng.uniform(75.0, 130.0), slope * rng.choice((-1.0, 1.0)))
    if swing:
        face.rates = face.rates.mean() + swing * np.sin(TAU * rng.uniform(*hz) * GRID + rng.uniform(0.0, TAU))
    return face.render()


add("ramp_0_5", 12, lambda s: moving_rate("ramp_0_5", s, 0.5), face=True, floor=0.90)
add("ramp_1_0", 12, lambda s: moving_rate("ramp_1_0", s, 1.0), face=True, floor=0.70)
add("ramp_1_5", 12, lambda s: moving_rate("ramp_1_5", s, 1.5), face=True, demand=False)
add("breath_swing", 12, lambda s: moving_rate("breath_swing", s, swing=6.0), face=True)
add("slow_swing", 12, lambda s: moving_rate("slow_swing", s, swing=6.0, hz=(0.1, 0.1)), face=True)


def rate_between(name, seed, low, high, notch=False):
    rng, face = rng_for(name, seed), Face(seed)
    if notch:
        face.h2 = rng.uniform(0.3, 0.8)
    return face.rate(rng.uniform(low, high)).render()


add("hearts_45_52", 13, lambda s: rate_between("slow", s, 45.0, 52.0, notch=True))
add("hearts_168_185", 13, lambda s: rate_between("above", s, 168.0, 185.0))
add("hearts_56_62", 13, lambda s: rate_between("rest", s, 56.0, 62.0), face=True, floor=0.85)
add("hearts_135_165", 13, lambda s: rate_between("fast", s, 135.0, 165.0), face=True, floor=0.85)


def filmed(name, seed, fps):
    rng, face = rng_for(name, seed), Face(seed)
    if fps == "uneven":
        times = GRID + rng.uniform(-0.008, 0.008, N)
        times = times[(rng.random(N) >= 0.03) | (np.arange(N) % (N - 1) == 0)]
    else:
        rate = rng.uniform(*fps) if isinstance(fps, tuple) else fps
        times = np.arange(int(20.0 * rate)) / rate
    return face.render(np.clip(times, 0.0, 20.0))


for _row, _fps in (("fps_60", 60.0), ("fps_24", 24.0), ("fps_uneven", "uneven"), ("fps_16_20", (16.0, 20.0))):
    add(_row, 14, lambda s, r=_row, f=_fps: filmed(r, s, f), face=True, floor=0.80)

MOUTH = np.array([1.20, 0.85, 1.05])  # colour of jaw movement in be95f65


def band_noise(rng, low, high, modes, shape):
    out = np.zeros((N,) + shape)
    for _ in range(modes):
        hz, phase, size = rng.uniform(low, high, shape), rng.uniform(0.0, TAU, shape), rng.uniform(0.5, 1.3, shape)
        out += size * np.sin(TAU * hz * GRID.reshape((N,) + (1,) * len(shape)) + phase)
    return out / out.std(axis=0)


def rhythm(rng, low, high, vary):
    """A movement whose cycles differ in length by the share `vary`, unit RMS."""
    pace, phase, stretch, out = rng.uniform(low, high), rng.uniform(0.0, TAU), 1.0, np.empty(N)
    for i in range(N):
        out[i] = math.sin(phase) + 0.3 * math.sin(2.0 * phase)
        turn = int(phase / TAU)
        phase += TAU * pace / 60.0 / FS / stretch
        if int(phase / TAU) != turn:
            stretch = max(0.5, 1.0 + rng.normal(0.0, vary))
    return unit(out)


def one_region(name, seed):
    rng, face = rng_for(name, seed), Face(seed)
    r = int(rng.integers(3)) if name != "chewing" else int(rng.integers(1, 3))
    face.gain, face.level = face.gain.copy(), face.level.copy()
    if name == "covered":
        face.gain[0, r] = 0.0
        face.level[r] *= 0.4
    elif name == "dark_noisy":
        face.level[r] *= rng.uniform(0.14, 0.22)
        face.added = np.zeros((N, 3, 3))
        face.added[:, r] = rng.uniform(1.6, 2.4) * band_noise(rng, 0.5, 2.8, 10, (3,)) * np.array([1.0, 1.15, 1.35])
    else:
        wave = rhythm(rng, 60.0, 120.0, 0.03) if name == "chewing" else band_noise(rng, 0.8, 2.4, 10, ())
        face.lamp = np.zeros((N, 3, 3))
        face.lamp[:, r] = rng.uniform(0.01, 0.05) * wave[:, None] * MOUTH
    return face.render()


for _row in ("covered", "dark_noisy", "moving", "chewing"):
    add("one_" + _row, 15, lambda s, r=_row: one_region(r, s), face=True, floor=0.70 if _row == "covered" else None,
        demand=_row == "covered")

for _spill in (20, 30, 50, 100):
    add(f"edge_{_spill}", 16, lambda s, k=_spill / 100.0: edge(s, k))


def pair_face(seed):
    pair = ((0, 1), (0, 2), (1, 2))[seed % 3]
    colour = np.array([0.30, 0.85, 0.45]) / 0.85
    return lamp_on_face("pair_face", seed, lambda rng: colour, WEAK, regions=pair, gains=(0.6, 1.0), share=(0.0, 0.0))


add("pair_face", 16, pair_face, demand=False)


def chew(seed, pulse):
    rng, face = rng_for("chew", seed), Face(seed)
    if not pulse:
        face.gain = face.gain * 0.0
    wave = rhythm(rng, 56.0, 130.0, 0.03)
    size = rng.uniform(0.005, 0.030) * np.array([rng.uniform(0.0, 0.5), 1.0, rng.uniform(0.7, 1.0)])
    face.lamp = size[None, :, None] * wave[:, None, None] * MOUTH
    window = face.render()
    return window if pulse else Window(window.rgb, None, wall=window.wall)


def nod(seed):
    """S5 of 382ef87: shading, gloss, and a slide over redder and paler skin. No pulse."""
    rng = rng_for("nod", seed)
    pace, spread, phase, turns = rng.uniform(48.0, 90.0), rng.uniform(0.01, 0.04), rng.random(), []
    length = 60.0 / pace * rng.normal(1.0, spread)
    for _ in range(N):
        turns.append(phase)
        phase += 1.0 / (FS * length)
        if phase >= 1.0:
            phase, length = phase - 1.0, 60.0 / pace * rng.normal(1.0, spread)
    turns = TAU * np.array(turns)
    wave = np.sin(turns) + rng.uniform(0.1, 0.3) * np.sin(2.0 * turns + rng.uniform(0.0, TAU))
    shade, slide = rng.uniform(0.002, 0.010), rng.uniform(0.001, 0.005)
    blood = np.array([rng.uniform(0.28, 0.42), 1.0, rng.uniform(0.16, 0.28)])
    gloss, forehead = shade * rng.uniform(0.0, 0.3), rng.choice((-1.0, 1.0))
    size = np.stack([shade * rng.uniform(0.6, 1.4) * (forehead if r == 0 else 1.0)
                     + gloss * rng.uniform(0.6, 1.4) * rng.choice((-1.0, 1.0)) * PLAIN[1] / PLAIN
                     + slide * rng.uniform(0.5, 1.5) * rng.choice((-1.0, 1.0)) * blood for r in range(3)])
    rgb = PLAIN * (1.0 + size[None] * wave[:, None, None]) + rng.normal(0.0, 0.22, size=(N, 3, 3))
    return Window(rgb, None, wall=quiet_wall("nod", seed))


add("chew_empty", 17, lambda s: chew(s, False))
add("chew_face", 17, lambda s: chew(s, True))
add("nod", 17, nod, demand=False)


def own_camera(name, seed, pulse=0.0025, colour="daylight", noise=0.12, dark_skin=False, slope=0.0, lamp=None):
    """Family 23, added at the end: a second simulator that shares nothing with the author's recipes."""
    rng = rng_for("own_" + name, seed)
    level = np.array([75.0, 52.0, 40.0] if dark_skin else [190.0, 140.0, 115.0])
    bpm = rng.uniform(75.0, 120.0) if slope else rng.uniform(58.0, 110.0)
    beat = np.cumsum(TAU * (bpm + slope * rng.choice((-1.0, 1.0)) * (GRID - 10.0)) / (60.0 * FS)) + rng.uniform(0.0, TAU)
    change = pulse * (np.sin(beat) + 0.25 * np.sin(2.0 * beat + 0.6))[:, None, None] * np.array(BY_LIGHT[colour]) / BY_LIGHT[colour][1]
    if lamp:
        flash = np.sin(TAU * rng.uniform(60.0, 144.0) / 60.0 * GRID)
        change = rng.uniform(0.002, 0.006) * flash[:, None, None] * np.array(LAMPS[lamp])
    slow = 2e-4 * np.cumsum(rng.standard_normal((N, 1, 1)), axis=0) + 1e-4 * np.cumsum(rng.standard_normal((N, 3, 1)), axis=0)
    x = level * (1.0 + change + slow)
    x = np.clip(x + rng.standard_normal(x.shape) * np.sqrt(noise ** 2 + 2e-4 * x), 0.0, 255.0)
    wall = lit_wall(rng, change[:, 0, 1], rng.uniform(*ON_WALL)) if lamp else quiet_wall("own", name, seed)
    return Window(x, None if lamp or not pulse else bpm, wall=wall)


for _row, _rules in {
    "noise": dict(pulse=0.0), "white": dict(lamp="white"), "green": dict(lamp="green"),
    "clear": {}, "noisy": dict(noise=0.4), "weak_noisy": dict(pulse=0.0015, noise=0.4),
    "dark": dict(dark_skin=True), "dark_noisy": dict(dark_skin=True, noise=0.25),
    "ramp_1_0": dict(slope=1.0), "ramp_1_0_noisy": dict(slope=1.0, noise=0.4), "ramp_1_5": dict(slope=1.5),
}.items():
    add("own_" + _row, 23, lambda s, r=_row, k=_rules: own_camera(r, s, **k), n=200, added=True, demand=False,
        face=_row not in ("noise", "white", "green"))


# ---------------------------------------------------------------- a starting point for the repair


def _swing(x, k):
    """Largest relative RMS swing of any channel in any region at `k` per minute."""
    x = x / np.maximum(1.0, x.mean(axis=0)) - 1.0
    hann = np.hanning(N)
    turn = np.exp(-1j * TAU * k / 1800.0 * np.arange(N)) * hann
    return float(np.abs(np.tensordot(turn, x - x.mean(axis=0), axes=(0, 0))).max()) * math.sqrt(2.0) / hann.sum()


def _coherence(wave, rate, slope):
    """The 2 s coherence of features.py:446-455, along a rate that changes by `slope` BPM per second."""
    grid = signal._POS_BLK_GRID
    x = wave[grid]
    x = (x - x.mean(axis=1, keepdims=True)) * np.hanning(60)
    z = (x * np.exp(-1j * TAU / 1800.0 * (rate * grid + slope * 15.0 * (grid / FS - 10.0) ** 2))).sum(axis=1)
    a, b = z[:-2], z[2:]
    return float((b * a.conj()).real.sum() / max(1e-18, 0.5 * float((abs(a) ** 2 + abs(b) ** 2).sum())))


def loosened(rgb, background=None, least=0.50):
    """First candidate: the reviewed rule without the checks that repeat its coherence test.

    Chosen on seeds 303000 to 304299 after the locked run. Good on simulated windows, not on real faces.
    """
    row, scores = signal.estimate_pos(rgb)
    if row["reasons"] and row["reasons"][0] in ("non_finite_input", "non_finite_score", "awb_step", "flat"):
        return row, scores
    refuse = lambda why: (dict(bpm=None, pos_bpm=None, quality=row["quality"], reasons=[why]), scores)
    x, waves, pooled, power = _pos_waves(rgb)
    k = 30 + int(power[30:211].argmax())
    if not 55 <= k <= 165:
        return refuse("outside_band")
    if power[k] < 1.4 * power[30:211][abs(signal._POS_BPM_FULL - k) > 10].max():
        return refuse("competing_peak")
    if sum(abs(30 + int(signal._pos_power(w, signal._POS_HANN_600)[30:211].argmax()) - k) <= 5 for w in waves) < 2:
        return refuse("weak_consensus")
    why = _added_checks(x, waves, pooled, power, k, background, least)
    return refuse(why) if why else (dict(bpm=k, pos_bpm=k, quality=row["quality"], reasons=[]), scores)


def repaired(rgb, background=None, least=0.50):
    """Second candidate: the rule on main, plus checks at main's own rate.

    It can only withhold what main shows, so it cannot open a new hole. Chosen on seeds 303000 to 304299 after the
    locked run and after one look at the first candidate on real faces. A starting point for a new plan, not a fix.
    `least` has to be set on real recordings: at 0.50 it still refuses most real pulses.
    """
    row, scores = signal.estimate_pos(rgb)  # for its input and white-balance checks
    if row["reasons"] and row["reasons"][0] in ("non_finite_input", "awb_step"):
        return row, scores
    row, scores = main_rule(np.asarray(rgb, dtype=np.float64))
    if row["bpm"] is None:
        return row, scores
    x, waves, pooled, power = _pos_waves(rgb)
    k = row["bpm"]
    away = abs(signal.BPM - k) > 10
    why = "competing_peak" if power[k - 1: k + 2].max() < 1.2 * power[signal.BPM][away].max() else None
    why = why or _added_checks(x, waves, pooled, power, k, background, least)
    return (dict(row, bpm=None, pos_bpm=None, reasons=[why]) if why else row), scores


def _pos_waves(rgb):
    """Smoothed POS per region, their mean and its spectrum, as features.py:355-369 computes them."""
    x = np.asarray(rgb, dtype=np.float64)
    smooth = np.stack([np.convolve(np.pad(v, 2, mode="reflect"), np.ones(5) / 5.0, "valid") for v in x.reshape(N, 9).T],
                      axis=1).reshape(N, 3, 3)
    waves = np.stack([signal.pos(smooth[:, r]) for r in range(3)])
    pooled = waves.mean(axis=0)
    return x, waves, pooled, signal._pos_power(pooled, signal._POS_HANN_600)


def _added_checks(x, waves, pooled, power, k, background, least):
    """Regions in step, size, wall, colour and coherence at the rate `k`. Returns why to refuse, or None."""
    if pooled.std() < 0.6 * waves.std(axis=1).mean():
        return "weak_consensus"
    sizes = sorted(math.sqrt(float(signal._pos_power(w, signal._POS_HANN_600)[k - 2: k + 3].sum())) for w in waves)
    if sizes[2] > 3.5 * sizes[1] or _swing(x, k) > 0.01:
        return "spatial_correlation"
    if background is not None:  # model_runtime.mjs:1621-1628
        wall, _, _ = signal._pos_peak_of(np.asarray(background), signal._POS_HANN_600, 0.25, 1.4)
        if wall is not None and abs(wall - k) <= 5:
            return "stale_chroma"
    # Skin also brightens and darkens with the pulse. With a quiet wall in view, colour need not rule that out.
    bright, green_red, green, _ = colour_at(x, k)
    limits = (0.95, 1.30, 0.42) if background is None else (0.99, 1.15, 0.36)
    if bright > limits[0] or green_red < limits[1] or green < limits[2]:
        return "stale_chroma"
    a, b, c = (math.log(max(1e-30, float(power[i]))) for i in (k - 1, k, k + 1))
    rate = k + float(np.clip(0.5 * (a - c) / (a - 2.0 * b + c), -0.5, 0.5)) if abs(a - 2.0 * b + c) > 1e-12 else float(k)
    low = max(30, k - 20)  # the drift that the two halves show near this rate
    first, last = (low + int(signal._pos_power(half, signal._POS_HANN_300)[low: min(210, k + 20) + 1].argmax())
                   for half in (pooled[:300], pooled[300:]))
    slope = float(np.clip((last - first) / 10.0, -2.0, 2.0)) if max(abs(first - k), abs(last - k)) <= 12 else 0.0
    return None if max(_coherence(pooled, rate, 0.0), _coherence(pooled, rate, slope)) >= least else "unstable"


# ---------------------------------------------------------------- scores and the locked rules


def wilson(k, n):
    z, p = 1.959964, k / n
    middle, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (middle - half) / (1 + z * z / n), (middle + half) / (1 + z * z / n)


def mcnemar(b, c):
    """Two-sided exact test on the windows where only one of the two rules is wrong."""
    n = b + c
    return 1.0 if n == 0 else min(1.0, 2.0 * sum(math.comb(n, k) for k in range(max(b, c), n + 1)) / 2.0 ** n)


def grade(shown, truth):
    """`wrong`, `right`, `near` (5 to 10 BPM off) or `none`."""
    if shown is None:
        return "none"
    if truth is None or abs(shown - truth) > 10.0:
        return "wrong"
    return "right" if abs(shown - truth) <= 5.0 else "near"


def record(window):
    """One line of the log: the truth, and what both rules said."""
    (new, why, peak), (old, old_why, _) = read(new_rule(), window), read(main_rule, window)
    return dict(bpm=window.bpm, new=new, why=why, peak=peak, main=old, main_why=old_why)


@dataclass
class Score:
    n: int
    wrong: int
    right: int
    shown: int
    main_wrong: int
    main_right: int
    main_shown: int
    only_new_wrong: int
    only_main_wrong: int
    why: Counter

    @classmethod
    def of(cls, lines):
        a = [grade(x["new"], x["bpm"]) for x in lines]
        b = [grade(x["main"], x["bpm"]) for x in lines]
        pairs = list(zip(a, b))
        return cls(len(lines), a.count("wrong"), a.count("right"), len(a) - a.count("none"),
                   b.count("wrong"), b.count("right"), len(b) - b.count("none"),
                   sum(x == "wrong" != y for x, y in pairs), sum(y == "wrong" != x for x, y in pairs),
                   Counter(x["why"] for x in lines if x["new"] is None))

    def misses(self, limit):
        return wilson(self.wrong, self.n)[0] > limit

    def worse_than_main(self):
        return (self.wrong - self.main_wrong > 0.02 * self.n
                and mcnemar(self.only_new_wrong, self.only_main_wrong) < 0.01)

    def silenced(self):
        return self.main_wrong <= 0.05 * self.n and self.right < 0.5 * self.main_right


def findings(row, s):
    """The locked rules H4, H5, C1 and C2 for one row."""
    out = []
    if row.limit is not None and s.misses(row.limit):
        out.append("H4" if s.worse_than_main() else "C1")
    if row.face:
        if s.silenced():
            out.append("H5")
        if s.main_right - s.right > 0.10 * s.n or (row.floor and wilson(s.right, s.n)[1] < row.floor):
            out.append("C2")
    return out


def run(name, first=LOCKED, n=None):
    row = ROWS[name]
    return [dict(row=name, seed=seed, **record(row.build(seed))) for seed in range(first, first + (n or row.n))]


HEAD = ("| Row | Wrong, new | Wrong, main | Right, new | Right, main | Shown, new | Rule | Refused most often for |\n"
        "|---|---:|---:|---:|---:|---:|---|---|")


def line(name, s):
    pct = lambda k: f"{100.0 * k / s.n:.1f}"
    why = ", ".join(f"{k} {pct(v)}" for k, v in s.why.most_common(2))
    cells = [f"`{name}`" + (" (added)" if ROWS[name].added else "")]
    cells += [pct(v) for v in (s.wrong, s.main_wrong, s.right, s.main_right, s.shown)]
    return "| " + " | ".join(cells + [" ".join(findings(ROWS[name], s)) or "-", why]) + " |"


# ---------------------------------------------------------------- 18 · broken input


def good_pulse():
    """The author's 90 BPM fixture. Both rules read it."""
    rng = np.random.default_rng(42)
    noise = rng.normal(size=(N, 3, 3))
    beat = np.sin(TAU * 1.5 * GRID + rng.uniform(0.0, TAU))
    return PLAIN + beat[:, None, None] * np.array([0.12, 0.55, 0.08]) + 0.25 * noise


def broken_inputs():
    """(label, input, rate that must be read or None)."""
    good = good_pulse()

    def with_value(value, where=(120, 1, 1)):
        x = good.copy()
        x[where] = value
        return x

    flat = lambda value: np.full((N, 3, 3), value, dtype=float)
    channel, region = good.copy(), good.copy()
    channel[:, :, 2] = 0.0
    region[:, 1] = 0.0
    frozen, holed = good.copy(), good.astype(object)
    frozen.flags.writeable = False
    holed[5, 0, 0] = None
    cases = [(f"one {v}", with_value(v), None) for v in (np.nan, np.inf, -np.inf, -0.01, 255.01, 1e300, -1e300)]
    cases += [(f"last value {v}", with_value(v, (-1, 2, 2)), None) for v in (np.nan, -1e-9, 255.0000001)]
    cases += [(f"all {v}", flat(v), None) for v in (0.0, 1.0, 255.0, np.nan)]
    cases += [("constant skin", np.broadcast_to(PLAIN, (N, 3, 3)).copy(), None),
              ("skin with noise of 1e-9", PLAIN + 1e-9 * np.random.default_rng(1).normal(size=(N, 3, 3)), None),
              ("skin with noise of 1e-300", np.zeros((N, 3, 3)) + 1e-300 * np.random.default_rng(1).random((N, 3, 3)), None),
              ("saturated with noise", np.clip(254.9 + 0.2 * np.random.default_rng(2).normal(size=(N, 3, 3)), 0, 255), None)]
    cases += [(f"{k} frames", np.resize(good, (k, 3, 3)), None) for k in (0, 1, 10, 599, 601, 1200)]
    cases += [("one region", good[:, 0], None), ("no region axis", good.reshape(N, 9), None), ("a number", 5.0, None),
              ("four regions", np.concatenate([good, good[:, :1]], axis=1), None), ("nothing", None, None),
              ("empty list", [], None), ("text", "abc", None), ("a dict", {"rgb": 1}, None),
              ("ragged list", [[1.0], [1.0, 2.0]], None), ("None inside", holed, None)]
    cases += [("booleans", good > 100.0, None), ("complex numbers", good + 1j, None),
              ("huge integers", [[[10 ** 400] * 3] * 3] * N, None)]
    cases += [("blue channel at 0", channel, "any"), ("one region at 0", region, "any")]
    cases += [("good pulse", good, 90), ("as nested list", good.tolist(), 90), ("as float32", good.astype(np.float32), 90),
              ("as whole numbers", np.round(good * 1.0).astype(np.uint8), "any"), ("Fortran order", np.asfortranarray(good), 90),
              ("read-only", frozen, 90), ("big endian", good.astype(">f8"), 90), ("reversed view", good[::-1], 90)]
    return cases


def try_input(rule, x):
    """What happened: the row, an exception, warnings, and whether the input was changed."""
    before = x.tobytes() if isinstance(x, np.ndarray) and x.dtype != object else None
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            row, scores = rule(x)
            said = row["bpm"] if row["bpm"] is not None else "+".join(row["reasons"])
            shape_ok = np.shape(scores) == (len(signal.BPM),)
        except Exception as error:  # noqa: BLE001 - the exception itself is the finding
            said, shape_ok = f"raises {type(error).__name__}", True
    changed = before is not None and x.tobytes() != before
    return said, [str(w.message) for w in caught], changed, shape_ok


# ---------------------------------------------------------------- 19 · real faces


def colour_at(rgb, bpm):
    """Brightness share, green over red, green share and colour angle at a rate, as features.py:416-426 has them."""
    k = int(round(bpm))
    x = rgb.mean(axis=1)
    x = x / np.maximum(1.0, x.mean(axis=0)) - 1.0
    z = np.fft.rfft((x - x.mean(axis=0)) * np.hanning(N)[:, None], n=1800, axis=0)[k - 2: k + 3]
    p = (abs(z) ** 2).sum(axis=0)
    u, v = z @ E1, z @ E2
    angle = 0.5 * math.atan2(2.0 * float((u * v.conj()).real.sum()), float((abs(u) ** 2 - abs(v) ** 2).sum()))
    return (float((abs(z.sum(axis=1)) ** 2).sum() / 3.0 / p.sum()), math.sqrt(p[1] / p[0]), float(p[1] / p.sum()),
            math.degrees(angle) % 180.0)


def real_windows():
    """MCD-rPPG windows (CC BY 4.0) from the shared cache: person by order, colours, rate of the finger sensor."""
    folder = Path(os.environ.get("XDG_CACHE_HOME", "")) / "mcd_green" / "extracted"
    people = {}
    for path in sorted(folder.glob("*.npz")):
        with np.load(path, allow_pickle=False) as clip:
            person = people.setdefault(int(clip["pid"]), len(people))
            for i, (rgb, bpm) in enumerate(zip(clip["rgb"], clip["bpm"])):
                yield person, path.stem.endswith("after"), i, np.asarray(rgb, dtype=np.float64), float(bpm)


def real_faces():
    """One line per window and light. Persons are numbered in order, their identifiers are never written."""
    for k, (person, after, i, rgb, bpm) in enumerate(real_windows()):
        for light in (None, "white", "green"):
            x = rgb
            if light:
                rng = rng_for("real_" + light, k)
                x = np.clip(rgb * (1.0 + flicker(rng, tilted(rng, LAMPS[light]), WEAK, bpm)[0]), 0.0, 255.0)
            said = record(Window(x, bpm))
            yield dict(row="faces" if light is None else f"faces_{light}", seed=k, person=person, after=after,
                       colour=colour_at(rgb, bpm), **said)


ROWS["faces"] = Row(19, None, face=True, demand=False)
ROWS["faces_white"] = Row(19, None, face=True, demand=False)
ROWS["faces_green"] = Row(19, None, demand=False)


# ---------------------------------------------------------------- 20 · the browser's estimator at ff7b5dc

BROWSER = r"""
import { openSync, readFileSync, readSync } from "node:fs";
const [module, data] = process.argv.slice(-2);
const { ModelRuntime } = await import("data:text/javascript;base64," + readFileSync(module).toString("base64"));
const file = openSync(data), x = new Float64Array(5400), runtime = new ModelRuntime(), out = [];
while (readSync(file, x, 0, 43200) === 43200) {  // one window at a time
  const rgb = Array.from({ length: 600 }, (_, t) =>
    [0, 1, 2].map((r) => [0, 1, 2].map((c) => x[t * 9 + r * 3 + c])));
  const a = runtime.estimate(rgb);
  out.push([a.bpm, a.reason]);
}
console.log(JSON.stringify(out));
"""
BROWSER_ROWS = ("pulse_author", "pulse_daylight", "pulse_tungsten", "dark_half_pulse", "green_weak", "green_weak_face",
                "magenta_weak_face", "jumps_author", "smix50", "narrow_97_weak", "s09_published", "edge_30")
BROWSER_SUITE = "b6e6284:experiments/browser_v1/physics_sim.py"  # 6 kinds of pulse, 13 controls


def browser_windows(first, n):
    """(row, window) for Mac and browser. Real faces and the browser project's own scenarios come last."""
    for name in BROWSER_ROWS:
        for seed in range(first, first + n):
            yield name, ROWS[name].build(seed)
    for _, _, _, rgb, bpm in real_windows():
        yield "faces", Window(rgb, bpm)
    source = subprocess.run(["git", "-C", str(ROOT), "show", BROWSER_SUITE], stdout=subprocess.PIPE, check=True).stdout
    suite = types.ModuleType("physics_sim")
    sys.modules["physics_sim"] = suite
    exec(compile(source, BROWSER_SUITE, "exec"), suite.__dict__)
    for name in suite.ALL_SCENARIOS:
        for seed in range(first, first + n):
            trial = suite.generate_scenario(name, seed)
            yield name, Window(trial.rgb, trial.true_bpm)


def dump_for_browser(scratch, first, n):
    """Write the windows and what the Mac rules say. Node runs afterwards, on its own."""
    lines = []
    with (scratch / "windows.f8").open("wb") as f:
        for name, window in browser_windows(first, n):
            f.write(np.ascontiguousarray(window.rgb, "<f8").tobytes())
            lines.append(dict(row=name, **record(window)))
    (scratch / "mac.json").write_text(json.dumps(lines))
    (scratch / "browser.mjs").write_text(BROWSER)
    print(f"{len(lines)} windows. Now:\n  node --single-threaded --max-semi-space-size=2 {scratch}/browser.mjs "
          f"{ROOT}/webapp/public/model_runtime.mjs {scratch}/windows.f8 > {scratch}/browser.json")


def compare_with_browser(scratch):
    lines, said = json.loads((scratch / "mac.json").read_text()), json.loads((scratch / "browser.json").read_text())
    assert len(lines) == len(said)
    print("| Windows | n | Mac right / wrong | Browser right / wrong | Only Mac shows | Only browser shows | Rates differ |\n"
          "|---|---:|---:|---:|---:|---:|---:|")
    for name in dict.fromkeys(x["row"] for x in lines):
        pairs = [(x, b) for x, (b, _) in zip(lines, said) if x["row"] == name]
        mac, web = ([grade(v, x["bpm"]) for x, v in pairs] for pairs in
                    ([(x, x["new"]) for x, _ in pairs], [(x, b) for x, b in pairs]))
        both = [(x["new"], b) for x, b in pairs]
        print(f"| `{name}` | {len(pairs)} | {mac.count('right')} / {mac.count('wrong')} "
              f"| {web.count('right')} / {web.count('wrong')} | {sum(a is not None and b is None for a, b in both)} "
              f"| {sum(a is None and b is not None for a, b in both)} "
              f"| {sum(None not in (a, b) and a != b for a, b in both)} |")


# ---------------------------------------------------------------- 21 · sessions

DISPLAY_DIPS = frozenset(("awb_step", "weak_consensus", "weak_peak", "competing_peak", "pos_disagreement", "unstable",
                          "spatial_correlation", "temporal_noise", "edge", "outside_band"))  # mac_app/app.py:24
SESSION = 3600  # two minutes, 101 readings


def long_lamp(seed):
    rng = rng_for("session_lamp", seed)
    t = np.arange(SESSION) / FS
    base = np.array(TONES[int(rng.integers(1, 7))][0]) * rng.uniform(0.92, 1.08, size=(3, 1))
    wave = np.sin(TAU * rng.uniform(60.0, 150.0) / 60.0 * t + rng.uniform(0.0, TAU)) * math.sqrt(2.0)
    size = rng.uniform(*WEAK) * rng.uniform(0.9, 1.1, size=(1, 3, 1)) * tilted(rng, LAMPS["green"])
    return base[None] * (1.0 + size * wave[:, None, None]) + rng.normal(0.0, 0.15, size=(SESSION, 3, 3))


SESSIONS = {"noise": lambda s: s09(s, noise=2.0, n=SESSION).rgb, "jumps": lambda s: phase_jumps(s, n=SESSION).rgb,
            "narrow_97_weak": lambda s: narrow_noise(s, radius=(0.97, 0.97), size=WEAK, n=SESSION).rgb,
            "green_weak": long_lamp}


def session(rule, frames):
    """Share of the seconds with a false number on screen, held for up to 20 s as the app does."""
    held, on, any_reading = None, 0, False
    starts = range(0, len(frames) - N + 1, int(FS))
    for second, first in enumerate(starts):
        shown, why, _ = read(rule, Window(frames[first: first + N]))
        if shown is not None:
            held, any_reading = second, True
        elif why not in DISPLAY_DIPS:
            held = None
        on += held is not None and second - held < 20
    return on / len(starts), any_reading


# ---------------------------------------------------------------- 22 · would the author's tests notice?

CHECKS = (
    ("colour range 0 to 255", "or float(arr.min()) < 0.0\n        or float(arr.max()) > 255.0", ""),
    ("white-balance step", "if detect_awb_step(arr):", "if False:"),
    ("flat signal", "if amp < 1e-4:", "if False:"),
    ("largest swing 4%", "if amp > 0.04 or amp < 0.65 * mean_reg_amp:", "if amp < 0.65 * mean_reg_amp:"),
    ("regions in step 0.65", "if amp > 0.04 or amp < 0.65 * mean_reg_amp:", "if amp > 0.04:"),
    ("peak share 26%", "_pos_peak_of(pooled, _POS_HANN_600, 0.26, 1.6)", "_pos_peak_of(pooled, _POS_HANN_600, 0.0, 1.6)"),
    ("rival ratio 1.6", "_pos_peak_of(pooled, _POS_HANN_600, 0.26, 1.6)", "_pos_peak_of(pooled, _POS_HANN_600, 0.26, 0.0)"),
    ("rates 55 to 165", "if not (55 <= bpm <= 165):", "if False:"),
    ("both halves agree", "        h1_bpm is None\n        or h2_bpm is None\n        or abs(h1_bpm - bpm) > 6\n"
                          "        or abs(h2_bpm - bpm) > 6\n", "        False\n"),
    ("two of three regions", "if roi_matches < 2:", "if False:"),
    ("region size 3.5", "if s_amps[2] > 3.5 * max(s_amps[1], 1e-12):", "if False:"),
    ("brightness share 95%", "        or p_illum > 0.95 * p_tot\n", ""),
    ("green over red 1.3", "        or p_g < 1.69 * p_r\n", ""),
    ("green share 42%", "        or p_g < 0.42 * p_tot\n", ""),
    ("phase coherence 0.55", "if not math.isfinite(phase_coh) or phase_coh < 0.55:", "if False:"),
)


def author_tests(scratch):
    """Run the author's test file on copies of the reviewed code that lack one check each, and on the old rule."""
    copy = scratch / "copy"
    for part in ("macpulse", "mac_app"):
        shutil.copytree(ROOT / part, copy / part, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    path = copy / "macpulse" / "features.py"
    source = path.read_text()
    old = inspect.getsource(main_rule).replace("signal.", "").replace("def main_rule", "def estimate_pos")
    versions = [("nothing removed", source)]
    for label, before, after in CHECKS:
        assert source.count(before) == 1, label
        versions.append((label, source.replace(before, after)))
    versions.append(("everything, the old rule instead", source + "\n\n" + old))
    print("| Removed | Author's tests that fail |\n|---|---|")
    for label, text in versions:
        path.write_text(text)
        done = subprocess.run([sys.executable, "-B", "-m", "unittest", "-v", "macpulse.test_pos_noise_guard"], cwd=copy,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ, PYTHONPATH=""))
        failed = re.findall(r"^(?:FAIL|ERROR): (\w+)", done.stdout, re.M)
        print(f"| {label} | {', '.join(f'`{f}`' for f in dict.fromkeys(failed)) or '**none**'} |", flush=True)
    shutil.rmtree(copy)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", nargs="+", help="family numbers or row names. 18 to 22 have their own tables")
    parser.add_argument("--first", type=int, default=LOCKED)
    parser.add_argument("--n", type=int)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--scratch", type=Path, help="empty folder for 20 and 22")
    args = parser.parse_args()
    began = time.process_time()
    names = [r for w in args.what for r in (ROWS if w.isdigit() else (w,)) if not w.isdigit() or ROWS[r].family == int(w)]

    def log(lines):
        if args.log:
            with args.log.open("a") as f:
                f.writelines(json.dumps(x) + "\n" for x in lines)

    if "18" in args.what:
        print("| Input | New rule | Warnings | Main |\n|---|---|---|---|")
        for label, x, _ in broken_inputs():
            said, warned, changed, shape_ok = try_input(new_rule(), x)
            print(f"| {label} | {said}{', input changed' if changed else ''}{'' if shape_ok else ', bad scores'} "
                  f"| {len(warned)} | {try_input(main_rule, x)[0]} |")
        return
    if "20" in args.what:
        ready = (args.scratch / "browser.json").exists()
        compare_with_browser(args.scratch) if ready else dump_for_browser(args.scratch, args.first, args.n or 100)
        return
    if "22" in args.what:
        author_tests(args.scratch)
        return
    if "21" in args.what:
        print("| Session | New, sessions with a false number | New, time on screen | Main, sessions | Main, time |\n"
              "|---|---:|---:|---:|---:|")
        for name, make in SESSIONS.items():
            films = [make(seed) for seed in range(args.first, args.first + (args.n or 20))]
            cells = []
            for rule in (new_rule(), main_rule):
                seen = [session(rule, film) for film in films]
                cells += [f"{sum(b for _, b in seen)} of {len(seen)}", f"{100.0 * np.mean([a for a, _ in seen]):.0f}%"]
            print(f"| {name} | " + " | ".join(cells) + " |", flush=True)
        return
    print(HEAD)
    if "19" in args.what:
        lines = list(real_faces())
        log(lines)
        for name in ("faces", "faces_white", "faces_green"):
            print(line(name, Score.of([x for x in lines if x["row"] == name])))
        names = []
    for name in names:
        lines = run(name, args.first, args.n)
        log(lines)
        print(line(name, Score.of(lines)), flush=True)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1 << 20)
    print(f"\n{time.process_time() - began:.0f} s of CPU time, {peak:.0f} MB", file=sys.stderr)


# ---------------------------------------------------------------- tests

REPORTED = {  # wrong and right readings of the reviewed rule in the first 40 locked windows
    "white_weak": (0, 0), "white_weak_face": (0, 36), "warm_weak": (0, 0), "warm_weak_face": (0, 36),
    "cool_weak": (0, 0), "cool_weak_face": (0, 36), "magenta_strong": (0, 0), "magenta_strong_face": (0, 0),
    "magenta_weak": (0, 0), "magenta_weak_face": (0, 5), "green_strong": (5, 0), "green_strong_face": (8, 0),
    "green_weak": (40, 0), "green_weak_face": (17, 6), "room_lamps": (0, 0), "screen_green": (40, 0),
    "screen_green_face": (20, 2), "screen_random": (4, 0), "ksf_ripple": (12, 0), "smix30": (0, 0), "smix50": (0, 0),
    "smix70": (0, 0), "smix90": (0, 0), "narrow_author": (0, 0), "narrow_author_weak": (0, 0), "s09": (0, 0),
    "s09_published": (0, 0), "s09_loud": (0, 0), "s09_sway": (0, 0), "s09_whole": (0, 0), "one_over_f": (0, 0),
    "illum_shared_band": (0, 0), "jumps_author": (0, 0), "jumps_2_to_3_s": (7, 0), "shuffled_frames": (0, 0),
    "shuffled_blocks_0_5s": (0, 0), "shuffled_blocks_1s": (6, 0), "shuffled_blocks_2s": (9, 0),
    "pulse_daylight": (0, 21), "pulse_tungsten": (0, 29), "pulse_macbook": (0, 31), "pulse_nightshift": (0, 33),
    "pulse_darkmode": (0, 11), "pulse_halogen": (0, 27), "pulse_cool_led": (0, 2), "pulse_author": (0, 36),
    "real_rest": (0, 3), "real_speaking": (0, 0), "real_india": (0, 0), "real_sierra_leone": (0, 0),
    "brightness_20": (0, 15), "brightness_40": (0, 6), "brightness_80": (0, 0), "dark_even_noise": (0, 18),
    "dark_half_pulse": (0, 8), "dark_warm_room": (0, 14), "ramp_0_5": (0, 34), "ramp_1_0": (0, 4), "ramp_1_5": (0, 0),
    "breath_swing": (0, 36), "slow_swing": (0, 26), "hearts_45_52": (0, 0), "hearts_168_185": (0, 0),
    "hearts_56_62": (0, 38), "hearts_135_165": (0, 33), "fps_60": (0, 37), "fps_24": (0, 37), "fps_uneven": (0, 37),
    "fps_16_20": (0, 33), "one_covered": (0, 18), "one_dark_noisy": (0, 0), "one_moving": (0, 5),
    "one_chewing": (0, 5), "edge_20": (0, 0), "edge_30": (40, 0), "edge_50": (27, 0), "edge_100": (0, 0),
    "pair_face": (3, 16), "chew_empty": (0, 0), "chew_face": (0, 0), "nod": (4, 0),
}


class Harness(unittest.TestCase):
    """Is this audit about the reviewed code, and is only one thing changed per row?"""

    @unittest.skipIf(TARGET or GATE, "a repaired rule may change the files")
    def test_reviewed_files_are_unchanged(self):
        for name, digest in REVIEWED.items():
            self.assertEqual(hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), digest, name)

    def test_recipes_are_the_authors(self):
        """Without a change, every rebuilt recipe gives the author's window bit for bit."""
        from macpulse import test_pos_noise_guard as author
        for seed in range(REHEARSAL, REHEARSAL + 6):
            pairs = [(author._s09_pure_noise(seed), s09(seed)), (author._periodic_illum(seed), author_lamp(seed)),
                     (author._smix_noise(seed, 0.5), smix(seed, 0.5)), (author._edge_localized_flicker(seed), edge(seed)),
                     (author._ar2_colored_noise(seed, 0.8), narrow_noise(seed, 0.8)),
                     (author._phase_jump_bvp(seed), phase_jumps(seed)), (author._controls_fixture(42, 90), None)]
            pairs += [(author._clean_face(seed, scene, tone)[0], Face(seed, scene, tone).render())
                      for scene in ("still", "breathing", "restless") for tone in TONES]
            for theirs, ours in pairs:
                np.testing.assert_array_equal(theirs, good_pulse() if ours is None else ours.rgb)

    def test_a_repair_leaves_the_v04_path_alone(self):
        """H2: everything `PulseDecoder` uses in features.py is the source of ff7b5dc."""
        shown = subprocess.run(["git", "-C", str(ROOT), "show", "ff7b5dc:macpulse/features.py"],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if shown.returncode:
            self.skipTest("ff7b5dc is not in this clone")
        parts = lambda text: {ast.unparse(node) for node in ast.parse(text).body}
        self.assertLessEqual(parts(shown.stdout), parts((ROOT / "macpulse" / "features.py").read_bytes()))


class Rule(unittest.TestCase):
    """Default: the reviewed rule still behaves as reported. Gate: the limits of the plan."""

    WINDOWS = 100 if GATE else 40

    def check(self, *families):
        for name, row in ROWS.items():
            if row.family not in families or (GATE and not row.demand) or (not GATE and name not in REPORTED):
                continue
            with self.subTest(name):
                s = Score.of(run(name, LOCKED, self.WINDOWS))
                if not GATE:
                    wrong, right = REPORTED[name]
                    self.assertLessEqual(abs(s.wrong - wrong), 2, f"{s.wrong} wrong, reported {wrong}")
                    self.assertLessEqual(abs(s.right - right), 2, f"{s.right} right, reported {right}")
                    continue
                if row.limit is not None:
                    self.assertFalse(s.misses(row.limit), f"{s.wrong} of {s.n} wrong, main {s.main_wrong}")
                if row.face:
                    self.assertGreaterEqual(wilson(s.right, s.n)[1], 0.5 * s.main_right / s.n,
                                            f"reads {s.right} of {s.n}, main {s.main_right}")

    def test_light_is_not_a_pulse(self):
        """H4: green light, the ripple of slow red phosphor and light on two regions are read. With a wall in view a
        rule can refuse them."""
        self.check(1, 2, 3, 16)

    def test_noise_and_decoys_are_refused(self):
        self.check(4, 5, 6, 7, 8)

    def test_ordinary_pulses_are_read(self):
        """H5: other pulse colours, a visible heartbeat in brightness, dark skin, a rate that moves, a covered region."""
        self.check(9, 10, 11, 12, 14, 15)

    def test_rates_outside_the_range_and_movement(self):
        self.check(13, 17)

    def test_real_faces(self):
        """H5 on 179 windows of 12 people: 6 right and none wrong, where main has 46 right and 8 wrong."""
        lines = [x for x in real_faces() if x["row"] == "faces"]
        if not lines:
            self.skipTest("the MCD-rPPG windows are not in XDG_CACHE_HOME")
        s = Score.of(lines)
        self.assertEqual((s.n, s.main_right, s.main_wrong), (179, 46, 8))
        if GATE:
            self.assertGreaterEqual(s.right, 0.5 * s.main_right, f"reads {s.right} of 179, main {s.main_right}")
            self.assertLessEqual(s.wrong, s.main_wrong)
        else:
            self.assertEqual((s.right, s.wrong), (6, 0))

    def test_broken_input_is_refused(self):
        """H3. Complex numbers and integers beyond a float are left out, no caller can send them."""
        for label, x, rate in broken_inputs():
            if label in ("complex numbers", "huge integers"):
                continue
            with self.subTest(label):
                said, warned, changed, shape_ok = try_input(new_rule(), x)
                self.assertFalse(warned or changed or not shape_ok)
                if rate is None:
                    self.assertTrue(isinstance(said, str) and not said.startswith("raises"), said)
                elif rate != "any":
                    self.assertEqual(said, rate)

    def test_the_noise_test_can_fail(self):
        """The author's pure-noise windows must leak on the old rule, or they cannot guard against its bug."""
        from macpulse import test_pos_noise_guard as author
        leaks = sum(main_rule(author._s09_pure_noise(seed))[0]["bpm"] is not None for seed in range(210000, 210060))
        published = sum(main_rule(s09_published(seed).rgb)[0]["bpm"] is not None for seed in range(210000, 210060))
        self.assertGreater(published, 6)
        self.assertGreater(leaks, 6) if GATE else self.assertEqual(leaks, 0)


if __name__ == "__main__":
    main()
