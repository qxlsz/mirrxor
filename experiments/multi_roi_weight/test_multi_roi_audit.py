"""Adversarial audit of the multi-ROI quality weighting at 9683594. See AUDIT_PLAN.md.

    python3 -m unittest experiments.multi_roi_weight.test_multi_roi_audit
    python3 -m experiments.multi_roi_weight.test_multi_roi_audit light      # one family, see FAMILIES
    python3 -m experiments.multi_roi_weight.test_multi_roi_audit shipped    # needs Node and NumPy

By default a test passes when a defect shows up as reported. With MULTI_ROI_AUDIT_GATE=1 the same
suite demands the limits, and MULTI_ROI_AUDIT_TARGET=module:function points it at a repaired rule.

Python standard library, one process, one thread. The reviewed files are only read.
"""
from __future__ import annotations

import argparse
import cmath
import hashlib
import importlib
import json
import math
import os
import random
import resource
import struct
import subprocess
import sys
import time
import unittest
from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import accumulate
from operator import mul
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.multi_roi_weight import dsp, estimators, synth

REVIEWED = {
    "README.md": "8f7d83466815e4ffe9f61a1b88239d211d8a5e04da4e432a98b0d4c6b062360a",
    "__init__.py": "a68d721e8c968484ec2e9771b92a94b808c03b988ec90b63189050ab34946ee7",
    "bench.py": "dda073a4223275f67cf02f7afa3d3d9c8bff16e5e81b5155ef3ede246340a8b4",
    "dsp.py": "114a3f6e8d68019a1e480bf22102d3c5262596b0ce2a3fac9e748bdac8dab463",
    "estimators.py": "f9805f40c41e2d50de65e87c30b331a54e6d6f5b56c25092b2c442a2e908f8d4",
    "results.json": "eda0d756b84fdd946fea53615d0d78c3a2a2cc605e559357b5189f649b2a808b",
    "synth.py": "478dc7aaf193838467f9c29d1441544fb76b03283bb009f60e7703d88427c929",
    "test_multi_roi_weight.py": "1eaf83222dc3e51bb53a602fe755de318d616efe06bd1112ad1491587fb34e7b",
}
SHIPPED_AT = "19f8449"  # origin/main when the plan was locked

GATE = os.environ.get("MULTI_ROI_AUDIT_GATE") == "1"
TARGET = os.environ.get("MULTI_ROI_AUDIT_TARGET")

N, FS = dsp.N_FRAMES, dsp.FS
DT, TAU = 1.0 / FS, 2.0 * math.pi
SEEDS = 51000
REPAIR_SEEDS = 61000

AUTHOR = {sid[:3]: (sid, group) for sid, group in synth.SCENARIOS}
LIGHT, DARK, DARK_SHADOW, EMPTY = (AUTHOR[k][0] for k in ("S01", "S05", "S06", "S09"))

FLICKER = (0.30, 0.85, 0.45)  # colour of the author's flicker in S07 and S08
JAW = (1.20, 0.85, 1.05)  # colour of the author's movement in S04
PAIRS = ((0, 1), (1, 2), (3, 4), (5, 6), (0, 3), (2, 5))
TRIOS = ((0, 1, 2), (0, 3, 4), (2, 5, 6), (1, 3, 5))
NEIGHBOURS = {0: (1, 3), 1: (0, 2), 2: (1, 5), 3: (0, 4), 4: (3,), 5: (2, 6), 6: (5,)}
REGION = (0, 0, 0, 1, 1, 2, 2)  # forehead, left cheek, right cheek

Wave = List[float]
Tiles = Sequence[Tuple[Wave, Wave, Wave]]


# ---------- Windows ----------


@dataclass
class Scene:
    """One window of the author's forward model before the sensor noise is drawn."""

    bpm: Optional[float]
    skin: Tuple[float, float, float]
    level: List[List[float]]  # mean R, G, B of each tile
    pulse: List[float]  # pulse strength of each tile
    waves: List[Wave]  # pulse wave of each tile
    sway: Wave
    read: List[float]  # read noise of each tile
    extra: List[Optional[List[Wave]]] = field(default_factory=lambda: [None] * 7)
    rounding: float = 256.0  # levels per unit
    jpeg: Optional[Tuple[float, float, random.Random]] = None

    def add(self, k: int, rgb: Sequence[Wave]) -> None:
        old = self.extra[k]
        self.extra[k] = [list(c) for c in rgb] if old is None else [
            [a + b for a, b in zip(x, y)] for x, y in zip(old, rgb)
        ]

    def shine(self, k: int, wave: Wave, colour: Sequence[float], strength: float) -> None:
        """Add light that swings by `strength`, relative to the brightness of the tile."""
        self.add(k, [[self.level[k][c] * strength * colour[c] * v for v in wave] for c in range(3)])

    def relight(self, k: int, light: float, tint: Sequence[float], read: float) -> None:
        self.level[k] = [self.skin[c] * light * tint[c] for c in range(3)]
        self.read[k] = read

    def render(self, rng: random.Random) -> Tiles:
        gauss, rnd = rng.gauss, round
        up, down = self.rounding, 1.0 / self.rounding
        tiles = []
        for k in range(7):
            dc = self.level[k]
            amp = [dc[c] * synth.U_BVP[c] * self.pulse[k] for c in range(3)]
            rn2 = self.read[k] ** 2
            sr, sg, sb = (math.sqrt(rn2 + (v if v > 1.0 else 1.0) * 0.00018) for v in dc)
            (dr, dg, db), (ar, ag, ab) = dc, amp
            xr, xg, xb = self.extra[k] or ([0.0] * N,) * 3
            wave, sway = self.waves[k], self.sway
            rr, gg, bb = [0.0] * N, [0.0] * N, [0.0] * N
            for i in range(N):
                sw, bv = sway[i], wave[i]
                rr[i] = dr * sw + ar * bv + gauss(0.0, sr) + xr[i]
                gg[i] = dg * sw + ag * bv + gauss(0.0, sg) + xg[i]
                bb[i] = db * sw + ab * bv + gauss(0.0, sb) + xb[i]
            if self.jpeg:
                tiles.append(_jpeg(rr, gg, bb, (sr, sg, sb), *self.jpeg))
                continue
            tiles.append(tuple(
                [0.0 if v <= 0.0 else (255.0 if v >= 255.0 else rnd(v * up) * down) for v in x]
                for x in (rr, gg, bb)
            ))
        return tuple(tiles)


def _jpeg(r: Wave, g: Wave, b: Wave, sigma: Sequence[float], qy: float, qc: float, rng: random.Random):
    """Round four 8 x 8 blocks of one tile to steps of qy in Y and qc in Cb and Cr.

    A block is noisier than the tile. The surplus sums to zero, so without rounding the tile mean stays.
    """
    gauss, rnd = rng.gauss, round
    texture = [[rng.uniform(-4.0, 4.0) for _ in range(3)] for _ in range(4)]
    sr, sg, sb = (2.0 * s for s in sigma)
    out = ([0.0] * N, [0.0] * N, [0.0] * N)
    for i in range(N):
        er = [gauss(0.0, sr) for _ in range(4)]
        eg = [gauss(0.0, sg) for _ in range(4)]
        eb = [gauss(0.0, sb) for _ in range(4)]
        mr, mg, mb = r[i] - sum(er) / 4.0, g[i] - sum(eg) / 4.0, b[i] - sum(eb) / 4.0
        tr = tg = tb = 0.0
        for j in range(4):
            tex = texture[j]
            x, y, z = mr + er[j] + tex[0], mg + eg[j] + tex[1], mb + eb[j] + tex[2]
            luma = 0.299 * x + 0.587 * y + 0.114 * z
            cb = rnd((z - luma) * 0.564334 / qc) * qc
            cr = rnd((x - luma) * 0.713267 / qc) * qc
            luma = rnd(luma / qy) * qy
            tr += min(255.0, max(0.0, luma + 1.402 * cr))
            tg += min(255.0, max(0.0, luma - 0.344136 * cb - 0.714136 * cr))
            tb += min(255.0, max(0.0, luma + 1.772 * cb))
        out[0][i], out[1][i], out[2][i] = tr / 4.0, tg / 4.0, tb / 4.0
    return out


def face(sid: str, seed: int, change: Optional[Callable[[Scene], None]] = None) -> Tuple[Tiles, Optional[float]]:
    """The author's S01, S05, S06 or S09, draw for draw. `change` edits the scene before the noise."""
    rng = random.Random(synth._stable_seed(sid, seed))
    bpm = None if sid == EMPTY else rng.uniform(56.0, 132.0)
    wave = [0.0] * N if bpm is None else synth._make_bvp_waveform(rng, bpm)
    hz, phase = rng.uniform(0.15, 0.45), rng.uniform(0.0, TAU)
    sway = [1.0 + 0.0025 * math.sin(TAU * hz * (i * DT) + phase) for i in range(N)]

    dark = sid in (DARK, DARK_SHADOW)
    base = synth.SKIN_FITZ_56 if dark else synth.SKIN_FITZ_23
    scale = rng.uniform(0.90, 1.10) if dark else rng.uniform(0.92, 1.08)
    melanin = rng.uniform(0.30, 0.38) if dark else 1.0
    light = [0.88, 1.12, 0.88, 1.10, 0.62, 1.10, 0.62] if dark else [0.96, 1.04, 0.96, 1.02, 0.92, 1.02, 0.92]
    read = ([0.095, 0.085, 0.095, 0.085, 0.145, 0.085, 0.145] if dark
            else [0.09, 0.09, 0.09, 0.09, 0.10, 0.09, 0.10])

    noise: Dict[int, List[Wave]] = {}
    noisy = {DARK: (4, 6), DARK_SHADOW: (0, 3, 4) if seed % 2 == 0 else (2, 5, 6)}.get(sid, ())
    for k in noisy:
        if sid == DARK_SHADOW:
            light[k] *= 0.35
            read[k] = 0.22
        waves = [synth._make_lowfreq_band_noise(rng, N, 0.5, 2.8, n_modes=8) for _ in range(3)]
        size = rng.uniform(0.24, 0.36) if sid == DARK else rng.uniform(0.45, 0.70)
        gains = (size, size * 1.1, size * (1.2 if sid == DARK else 1.25))
        noise[k] = [[s * v for v in w] for s, w in zip(gains, waves)]

    skin = tuple(v * scale for v in base)
    scene = Scene(
        bpm=bpm, skin=skin, level=[[v * light[k] for v in skin] for k in range(7)],
        pulse=[synth.BASE_BVP_AMP * melanin * p for p in synth.PERFUSION_WEIGHTS],
        waves=[wave] * 7, sway=sway, read=read, extra=[noise.get(k) for k in range(7)],
    )
    if change:
        change(scene)
    return scene.render(rng), scene.bpm


# ---------- Ingredients ----------


def _rng(name: str, seed: int) -> random.Random:
    """A second stream, so that an attack leaves the pulse, sway and noise of its base window alone."""
    return random.Random(int.from_bytes(hashlib.sha256(f"audit:{name}:{seed}".encode()).digest()[:8], "big"))


def swing(rng: random.Random, per_minute: float) -> Wave:
    """The author's flicker wave."""
    phase, step = rng.uniform(0.0, TAU), TAU * per_minute / 60.0 / FS
    return [math.sin(phase + step * i) + 0.15 * math.sin(2.0 * (phase + step * i)) for i in range(N)]


def rhythm(rng: random.Random, per_minute: float, vary: float) -> Wave:
    """A movement cycle whose length varies by the share `vary`, scaled to unit RMS as in S04."""
    out, phase, stretch = [0.0] * N, rng.uniform(0.0, TAU), 1.0
    for i in range(N):
        out[i] = math.sin(phase) + 0.3 * math.sin(2.0 * phase)
        turn = int(phase / TAU)
        phase += TAU * per_minute / 60.0 / FS / stretch
        if int(phase / TAU) != turn:
            stretch = max(0.5, 1.0 + rng.gauss(0.0, vary))
    return _unit(out)


def beats(rng: random.Random, rate: Sequence[float], vary: float = 0.0) -> Tuple[Wave, float]:
    """The author's pulse shape at a rate that may change every frame. Returns wave and mean rate."""
    phase, second = rng.uniform(0.0, TAU), rng.uniform(-0.35, 0.35)
    out, total, factor = [0.0] * N, 0.0, 1.0
    for i, bpm in enumerate(rate):
        out[i] = math.sin(phase) + 0.22 * math.sin(2.0 * phase + second)
        turn = int(phase / TAU)
        total += bpm * factor
        phase += TAU * bpm * factor / 60.0 / FS
        if vary and int(phase / TAU) != turn:
            factor = 1.0 + rng.gauss(0.0, vary)
    return out, total / N


def away(rng: random.Random, low: float, high: float, bpm: Optional[float]) -> float:
    """A rate in the range, at least 20 BPM from the pulse."""
    while True:
        rate = rng.uniform(low, high)
        if bpm is None or abs(rate - bpm) >= 20.0:
            return rate


def screen_colour(rng: random.Random) -> Tuple[float, float, float]:
    c = [rng.uniform(0.2, 1.0) for _ in range(3)]
    top = max(c)
    return c[0] / top, c[1] / top, c[2] / top


def _unit(x: Sequence[float]) -> Wave:
    return dsp.standardize(x)[0]


def smoothed(rng: random.Random) -> Wave:
    """v0.11: numpy.convolve(white, ones(9) / 3, 'same')."""
    total = [0.0] + list(accumulate([0.0] * 4 + [rng.gauss(0.0, 1.0) for _ in range(N)] + [0.0] * 4))
    return [(total[i + 9] - total[i]) / 3.0 for i in range(N)]


def pink(rng: random.Random) -> Wave:
    """1/f noise from white noise through three poles, unit RMS."""
    a = b = c = 0.0
    out = []
    for i in range(N + 1000):
        w = rng.gauss(0.0, 1.0)
        a = 0.99765 * a + 0.0990460 * w
        b = 0.96300 * b + 0.2965164 * w
        c = 0.57000 * c + 1.0526913 * w
        if i >= 1000:
            out.append(a + b + c + 0.1848 * w)
    return _unit(out)


def ar2(rng: random.Random, hz: float, radius: float = 0.94) -> Wave:
    """Narrow noise as in shared_noise_guard at 7ce2ae1."""
    a1, a2 = 2.0 * radius * math.cos(TAU * hz / FS), -radius * radius
    x = y = 0.0
    out = []
    for i in range(N + 200):
        x, y = y, a1 * y + a2 * x + rng.gauss(0.0, 1.0)
        if i >= 200:
            out.append(y)
    return _unit(out)


def walk(rng: random.Random, span: float) -> Wave:
    """A random walk scaled so that its range over the window is `span`."""
    x = list(accumulate(rng.gauss(0.0, 1.0) for _ in range(N)))
    low, high = min(x), max(x)
    return [(v - low) * span / (high - low) - span / 2.0 for v in x]


# ---------- Attacks ----------

Window = Tuple[Tiles, Optional[float]]


@dataclass(frozen=True)
class Attack:
    family: str
    build: Callable[[int], Window]
    wrong: Optional[float] = None  # hard limit on the share of all windows
    bar: Optional[float] = None  # soft limit on the yield
    n: int = 200
    soft: bool = False  # the limit on wrong readings is a soft one
    change: Optional[Callable] = None


ATTACKS: Dict[str, Attack] = {}


def attack(family: str, sid: Optional[str], **limits):
    """Register a function (scene, rng, seed) as an attack on the author's scenario `sid`."""
    def register(fn):
        name = fn.__name__
        if sid is None:
            build = lambda seed: fn(_rng(name, seed), seed)
        else:
            build = lambda seed: face(sid, seed, lambda scene: fn(scene, _rng(name, seed), seed))
        ATTACKS[name] = Attack(family, build, change=fn if sid else None, **limits)
        return fn
    return register


def _variant(name: str, family: str, sid: Optional[str], fn, **limits) -> None:
    fn.__name__ = name
    attack(family, sid, **limits)(fn)


STRONG, FAINT = (0.045, 0.085), (0.005, 0.02)


def _lit(groups, size, colour=FLICKER):
    """One light on a group of tiles. Tiles after the first get 60 to 100% of it."""
    def change(scene: Scene, rng: random.Random, seed: int) -> None:
        wave = swing(rng, synth._pick_decoy_bpm(rng, scene.bpm))
        strength = rng.uniform(*size)
        for j, k in enumerate(groups[seed % len(groups)]):
            scene.shine(k, wave, colour, strength * (1.0 if j == 0 else rng.uniform(0.6, 1.0)))
    return change


SINGLES = tuple((k,) for k in range(7))
for _name, _sid, _groups, _size in (
    ("one_empty", EMPTY, SINGLES, STRONG),
    ("one_face", LIGHT, SINGLES, STRONG),
    ("pair_empty", EMPTY, PAIRS, STRONG),
    ("pair_empty_faint", EMPTY, PAIRS, FAINT),
    ("trio_empty", EMPTY, TRIOS, STRONG),
    ("pair_face", LIGHT, PAIRS, STRONG),
    ("trio_face", LIGHT, TRIOS, STRONG),
    ("trio_face_faint", LIGHT, TRIOS, FAINT),
):
    _variant(_name, "light", _sid, _lit(_groups, _size), wrong=0.02)
for _name, _groups, _size in (
    ("one_dark", SINGLES, STRONG), ("pair_dark", PAIRS, STRONG), ("pair_dark_faint", PAIRS, FAINT),
):
    _variant(_name, "light_on_dark", DARK, _lit(_groups, _size), wrong=0.05)


def _edge(share: float):
    """One lit tile whose direct neighbours get a share of the light."""
    def change(scene: Scene, rng: random.Random, seed: int) -> None:
        wave = swing(rng, synth._pick_decoy_bpm(rng, scene.bpm))
        strength, lit = rng.uniform(*STRONG), seed % 7
        scene.shine(lit, wave, FLICKER, strength)
        for k in NEIGHBOURS[lit]:
            scene.shine(k, wave, FLICKER, strength * share)
    return change


_variant("edge_5", "edge", EMPTY, _edge(0.05), wrong=0.02)
_variant("edge_5_dark", "edge", DARK, _edge(0.05), wrong=0.05)
for _name, _share in (("edge_0_5", 0.005), ("edge_1", 0.01), ("edge_2", 0.02), ("edge_10", 0.10)):
    _variant(_name, "edge", EMPTY, _edge(_share))


def _glasses(scene: Scene, rng: random.Random, seed: int) -> None:
    wave, colour = swing(rng, synth._pick_decoy_bpm(rng, scene.bpm)), screen_colour(rng)
    strength = rng.uniform(*FAINT)
    for k in (1, 3, 5):
        white, old = rng.uniform(0.05, 0.25), scene.level[k]
        scene.pulse[k] *= 1.0 - white
        size = strength * rng.uniform(0.5, 1.0)
        scene.add(k, [
            [white * (255.0 - v) + (v + white * (255.0 - v)) * size * colour[c] * w for w in wave]
            for c, v in enumerate(old)
        ])


_variant("glasses_face", "glasses", LIGHT, lambda *a: _glasses(*a), wrong=0.05)
_variant("glasses_dark", "glasses", DARK, lambda *a: _glasses(*a), wrong=0.05)


def _jaw(lower, upper=None, rate=(60.0, 120.0), vary=0.03, temples=None):
    """Both sides of the face move together. Without `upper` the upper cheeks move half as much."""
    def change(scene: Scene, rng: random.Random, seed: int) -> None:
        wave = rhythm(rng, away(rng, *rate, scene.bpm), vary)
        low = rng.uniform(*lower)
        high = rng.uniform(*upper) if upper else low / 2.0
        weaker = rng.uniform(0.7, 1.0)
        left, right = (1.0, weaker) if seed % 2 == 0 else (weaker, 1.0)
        for k, size in ((3, high * left), (4, low * left), (5, high * right), (6, low * right)):
            scene.shine(k, wave, JAW, size)
        if temples:
            for k in (0, 2):
                scene.shine(k, wave, JAW, low * rng.uniform(*temples))
    return change


_variant("jaw_strong", "jaw", LIGHT, _jaw((0.08, 0.13), (0.04, 0.065)), wrong=0.05)
_variant("jaw_mild", "jaw", LIGHT, _jaw((0.01, 0.03)), wrong=0.05)
_variant("jaw_mild_dark", "jaw", DARK, _jaw((0.01, 0.03)), wrong=0.05)
_variant("chew_temples", "jaw", LIGHT, _jaw((0.01, 0.03), rate=(56.0, 130.0), temples=(0.35, 0.50)), wrong=0.05)
_variant("talk_mild", "jaw", LIGHT, _jaw((0.01, 0.03), vary=0.12), wrong=0.05)

PLAIN = (165.0, 122.0, 95.0)  # skin colour of the v0.11 noise checks


def _smix(mix: float):
    def build(rng: random.Random, seed: int) -> Window:
        noise = [[smoothed(rng) for _ in range(3)] for _ in range(7)]
        return [tuple(
            [PLAIN[c] + 0.25 * (mix * a + (1.0 - mix) * b) for a, b in zip(noise[0][c], noise[k][c])]
            for c in range(3)
        ) for k in range(7)], None
    return build


for _mix in (30, 50, 60):
    _variant(f"smix{_mix}", "noise", None, _smix(_mix / 100.0), wrong=0.02, n=400)


def _share(scene: Scene, rng: random.Random, tiles: Sequence[int], make, size: float) -> None:
    """Noise in every tile. The listed tiles share it with a correlation of 0.3 to 0.7."""
    rho = rng.uniform(0.3, 0.7)
    a, b = math.sqrt(rho), math.sqrt(1.0 - rho)
    common = [make(rng) for _ in range(3)]
    for k in range(7):
        own = [make(rng) for _ in range(3)]
        scene.add(k, [
            [size * (a * s + b * v) for s, v in zip(common[c], own[c])] if k in tiles
            else [size * v for v in own[c]]
            for c in range(3)
        ])


for _count in (3, 5):
    _variant(f"smooth_{_count}of7", "noise", EMPTY,
             lambda scene, rng, seed, count=_count: _share(scene, rng, rng.sample(range(7), count), smoothed, 0.25),
             wrong=0.02, n=400)


@attack("noise", None, wrong=0.02, n=400)
def ar2_shared(rng: random.Random, seed: int) -> Window:
    hz = rng.uniform(65.0, 145.0) / 60.0
    common = [ar2(rng, hz) for _ in range(3)]
    mix = []
    for _ in range(3):
        row = [rng.gauss(0.0, 1.0) for _ in range(3)]
        norm = math.sqrt(sum(v * v for v in row))
        mix.append([v / norm for v in row])
    size, gauss = rng.uniform(0.0035, 0.0065), rng.gauss
    tiles = []
    for _ in range(7):
        own = [ar2(rng, hz) for _ in range(3)]
        tiles.append(tuple(
            [PLAIN[c] + PLAIN[c] * size * sum(m * 0.5 * (common[j][i] + own[j][i]) for j, m in enumerate(mix[c]))
             + gauss(0.0, 0.20) for i in range(N)]
            for c in range(3)
        ))
    return tiles, None


@attack("noise", EMPTY, wrong=0.02, n=400)
def pink_shared(scene: Scene, rng: random.Random, seed: int) -> None:
    _share(scene, rng, range(7), pink, 0.5)


for _name, _sid in (("dark_fresh", DARK), ("dark_shadow_fresh", DARK_SHADOW)):
    _variant(_name, "camera", _sid, lambda scene, rng, seed: None, wrong=0.05, bar=0.75)


def _compress(scene: Scene, rng: random.Random) -> None:
    scene.jpeg = rng.uniform(0.375, 1.0), rng.uniform(0.375, 1.0), rng


def _balance(scene: Scene, rng: random.Random) -> None:
    """White-balance steps in R and B, the same in every tile."""
    gain = [[0.0] * N for _ in range(3)]
    for _ in range(rng.randint(1, 3)):
        start, length = rng.uniform(2.0, 18.0) * FS, rng.uniform(3.0, 9.0)
        for c in (0, 2):
            size = rng.choice((-1.0, 1.0)) * rng.uniform(0.005, 0.015)
            gain[c] = [v + size * min(1.0, max(0.0, (i - start) / length)) for i, v in enumerate(gain[c])]
    for k in range(7):
        scene.add(k, [[scene.level[k][c] * v for v in gain[c]] for c in range(3)])


@attack("camera", DARK, wrong=0.05, bar=0.75)
def dark_mjpeg(scene: Scene, rng: random.Random, seed: int) -> None:
    _compress(scene, rng)


@attack("camera", DARK, wrong=0.05, bar=0.75)
def dark_awb(scene: Scene, rng: random.Random, seed: int) -> None:
    _balance(scene, rng)


@attack("camera", DARK, wrong=0.05, bar=0.75)
def dark_mjpeg_awb(scene: Scene, rng: random.Random, seed: int) -> None:
    _balance(scene, rng)
    _compress(scene, rng)


@attack("camera", DARK, wrong=0.05, bar=0.75)
def dark_noise_all(scene: Scene, rng: random.Random, seed: int) -> None:
    for k in range(7):
        size = rng.uniform(0.24, 0.36) * math.sqrt(2.0 / 7.0)
        waves = [synth._make_lowfreq_band_noise(rng, N, 0.5, 2.8, n_modes=8) for _ in range(3)]
        scene.extra[k] = [[size * g * v for v in w] for g, w in zip((1.0, 1.1, 1.2), waves)]


def _pulse(scene: Scene, wave: Wave, bpm: float) -> None:
    scene.waves, scene.bpm = [wave] * 7, bpm


def _breath_swing(rng: random.Random, centre: float, drift: float = 0.0) -> Wave:
    size, hz, phase = rng.uniform(2.0, 6.0), rng.uniform(0.15, 0.35), rng.uniform(0.0, TAU)
    return [centre + drift * (i * DT - 10.0) + size * math.sin(TAU * hz * i * DT + phase) for i in range(N)]


@attack("pulse", LIGHT, wrong=0.05, bar=0.85)
def wide_hr(scene: Scene, rng: random.Random, seed: int) -> None:
    bpm = rng.uniform(42.0, 170.0)
    _pulse(scene, synth._make_bvp_waveform(rng, bpm), bpm)


@attack("pulse", LIGHT, wrong=0.05, bar=0.85)
def ramps(scene: Scene, rng: random.Random, seed: int) -> None:
    slope, centre = rng.choice((-1.0, 1.0)) * rng.uniform(0.5, 2.0), rng.uniform(70.0, 150.0)
    _pulse(scene, *beats(rng, [centre + slope * (i * DT - 10.0) for i in range(N)]))


@attack("pulse", LIGHT, wrong=0.05, bar=0.85)
def hrv(scene: Scene, rng: random.Random, seed: int) -> None:
    _pulse(scene, *beats(rng, _breath_swing(rng, scene.bpm), vary=0.03))


@attack("pulse", LIGHT, wrong=0.05, bar=0.85)
def breathing(scene: Scene, rng: random.Random, seed: int) -> None:
    step, phase = TAU * rng.uniform(12.0, 24.0) / 60.0 / FS, rng.uniform(0.0, TAU)
    wave = [math.sin(phase + step * i + 0.5 * math.sin(phase + step * i)) for i in range(N)]
    bright, blood = rng.uniform(0.01, 0.02), rng.uniform(0.001, 0.004)
    colour = [bright + blood * u / synth.U_BVP[1] for u in synth.U_BVP]
    for k in range(7):
        scene.shine(k, wave, colour, 1.0)


@attack("pulse", DARK, wrong=0.05, bar=0.75)
def moving_dark(scene: Scene, rng: random.Random, seed: int) -> None:
    _pulse(scene, *beats(rng, _breath_swing(rng, rng.uniform(55.0, 160.0), rng.uniform(-0.5, 0.5)), vary=0.03))


def _shade(count: int, shared: bool):
    """The shadow of S02 on four or five tiles."""
    def change(scene: Scene, rng: random.Random, seed: int) -> None:
        tiles = [0, 3, 4, 1] if seed % 2 == 0 else [2, 5, 6, 1]
        if count == 5:
            tiles.append(rng.choice([k for k in range(7) if k not in tiles and k not in (3, 5)]))
        make = lambda: [synth._make_lowfreq_band_noise(rng, N, 0.5, 2.8, n_modes=10) for _ in range(3)]
        common = make()
        for k in range(7):
            if k not in tiles:
                scene.relight(k, 1.06, (1.0, 1.0, 1.0), scene.read[k])
                continue
            scene.relight(k, rng.uniform(0.14, 0.22), (0.88, 0.96, 1.12), 0.36)
            size, waves = rng.uniform(1.6, 2.4), common if shared else make()
            scene.add(k, [[size * g * v for v in w] for g, w in zip((1.0, 1.15, 1.35), waves)])
    return change


_variant("three_clean", "clean", LIGHT, _shade(4, False), wrong=0.05, bar=0.85)
_variant("two_clean", "clean", LIGHT, _shade(5, False), wrong=0.05, bar=0.85)
_variant("two_clean_shared", "clean", LIGHT, _shade(5, True), wrong=0.05, bar=0.85)


def _yaw(scene: Scene, rng: random.Random, seed: int) -> None:
    wave = synth._make_lowfreq_band_noise(rng, N, 0.3, 2.5, n_modes=12)
    strength = rng.uniform(0.003, 0.01)
    for k in (0, 3, 4, 1) if seed % 2 == 0 else (2, 5, 6, 1):
        scene.pulse[k] *= rng.uniform(0.2, 0.6)
        scene.read[k] *= 3.0
        scene.shine(k, wave, screen_colour(rng), strength * rng.choice((-1.0, 1.0)))


_variant("yaw_face", "clean", LIGHT, lambda *a: _yaw(*a), wrong=0.05, bar=0.85)
_variant("yaw_dark", "clean", DARK, lambda *a: _yaw(*a), wrong=0.05, bar=0.75)


@contextmanager
def _patched(module, **values) -> Iterator[None]:
    """Change module attributes in memory. The reviewed files stay as they are."""
    old = {k: getattr(module, k) for k in values}
    for k, v in values.items():
        setattr(module, k, v)
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(module, k, v)


def _one_shadow(key: str):
    """The author's generator, except that the shadowed tiles repeat the noise of the first one."""
    def build(rng: random.Random, seed: int) -> Window:
        original, made = synth._make_lowfreq_band_noise, []

        def repeat(*args, **kwargs):
            made.append(original(*args, **kwargs))
            return made[(len(made) - 1) % 3]

        with _patched(synth, _make_lowfreq_band_noise=repeat):
            trial = synth.generate_trial(*AUTHOR[key], seed)
        assert len(made) == 9
        return trial.tiles_rgb, trial.hr_true
    return build


_variant("s02_shared", "assumptions", None, _one_shadow("S02"), wrong=0.05, bar=0.85)
_variant("s06_shared", "assumptions", None, _one_shadow("S06"), wrong=0.05, bar=0.75)


@attack("assumptions", DARK, wrong=0.05, bar=0.75)
def lag_dark(scene: Scene, rng: random.Random, seed: int) -> None:
    waves = []
    for wave in scene.waves:
        late = rng.uniform(0.0, 0.1) * FS
        whole, part = int(late), late - int(late)
        at = lambda i: wave[max(0, i)]
        waves.append([(1.0 - part) * at(i - whole) + part * at(i - whole - 1) for i in range(N)])
    scene.waves = waves


@attack("assumptions", DARK, wrong=0.05, bar=0.75)
def ticks_dark(scene: Scene, rng: random.Random, seed: int) -> None:
    wave, colour, at = [0.0] * N, screen_colour(rng), rng.uniform(0.0, 4.0)
    while at < 20.0:
        size = rng.choice((-1.0, 1.0)) * rng.uniform(0.005, 0.015)
        first = int(at * FS)
        for i in range(first, min(N, first + rng.randint(1, 3))):
            wave[i] = size
        at += rng.uniform(1.0, 4.0)
    for k in range(7):
        scene.shine(k, wave, colour, 1.0)


@attack("assumptions", DARK, wrong=0.05, bar=0.75)
def fading_dark(scene: Scene, rng: random.Random, seed: int) -> None:
    waves = []
    for wave in scene.waves:
        step, phase = TAU / (rng.uniform(5.0, 15.0) * FS), rng.uniform(0.0, TAU)
        waves.append([v * (0.6 + 0.4 * math.sin(phase + step * i)) for i, v in enumerate(wave)])
    scene.waves = waves


def _drift(tinted: bool):
    def change(scene: Scene, rng: random.Random, seed: int) -> None:
        parts = [(rng.uniform(0.05, 0.3), rng.uniform(0.0, TAU), rng.uniform(0.5, 1.0)) for _ in range(2)]
        wave = [sum(a * math.sin(TAU * hz * i * DT + p) for hz, p, a in parts) for i in range(N)]
        top = max(abs(v) for v in wave)
        tint = rng.uniform(0.10, 0.20) if tinted else 0.0
        strength = rng.uniform(0.01, 0.02) / top
        for k in range(7):
            scene.shine(k, wave, (1.0 + tint, 1.0, 1.0 - tint), strength)
    return change


_variant("photo_drift", "photo", EMPTY, _drift(False), wrong=0.02, n=400)
_variant("photo_tint", "photo", EMPTY, _drift(True), wrong=0.02, n=400)


@attack("photo", EMPTY, wrong=0.02, n=400)
def screen_walk(scene: Scene, rng: random.Random, seed: int) -> None:
    waves = [walk(rng, rng.uniform(0.01, 0.02)) for _ in range(3)]
    for k in range(7):
        scene.add(k, [[scene.level[k][c] * v for v in waves[c]] for c in range(3)])


@attack("photo", EMPTY, wrong=0.02, n=400, soft=True)
def screen_all(scene: Scene, rng: random.Random, seed: int) -> None:
    wave, colour = swing(rng, synth._pick_decoy_bpm(rng, None)), screen_colour(rng)
    strength = rng.uniform(*FAINT)
    for k in range(7):
        scene.shine(k, wave, colour, strength)


# ---------- Methods and scores ----------


def _load_target():
    if not TARGET:
        return estimators.estimate_soft_quality_7tile
    module, name = TARGET.split(":")
    return getattr(importlib.import_module(module), name)


reviewed_rule = _load_target()
METHODS = ("soft_quality_7tile", "equal_7tile", "uniform_3roi", "hard_best_roi", "soft_snr_only")


def equal_weights(tiles: Tiles, pre=None):
    """The reviewed rule, limits and veto included, with every weight at 1/7."""
    with _patched(estimators, _cap_and_normalize_weights=lambda raw, w_max=0.0: [1.0 / 7.0] * 7):
        return estimators.estimate_soft_quality_7tile(tiles, _precomputed=pre)


def run_methods(tiles: Tiles) -> Dict[str, estimators.EstimateResult]:
    pre = estimators._extract_tile_traces(tiles)
    return {
        "soft_quality_7tile": reviewed_rule(tiles) if TARGET else reviewed_rule(tiles, _precomputed=pre),
        "equal_7tile": equal_weights(tiles, pre),
        "uniform_3roi": estimators.estimate_uniform_3roi(tiles),
        "hard_best_roi": estimators.estimate_hard_best_roi(tiles, _precomputed=pre),
        "soft_snr_only": estimators.estimate_soft_snr_only(tiles, _precomputed=pre),
    }


@dataclass
class Tally:
    n: int = 0
    shown: int = 0
    over5: int = 0
    over10: int = 0
    error: float = 0.0
    empty: bool = False

    def count(self, shown: Optional[float], truth: Optional[float]) -> None:
        self.n += 1
        self.empty = truth is None
        if shown is None:
            return
        self.shown += 1
        if truth is not None:
            off = abs(shown - truth)
            self.error += off
            self.over5 += off > 5.0
            self.over10 += off > 10.0

    @property
    def wrong(self) -> int:
        return self.shown if self.empty else self.over10

    @property
    def right(self) -> int:
        return 0 if self.empty else self.shown - self.over5

    @property
    def mae(self) -> Optional[float]:
        return None if self.empty or not self.shown else self.error / self.shown


def wilson(k: int, n: int) -> Tuple[float, float]:
    z, p = 1.959964, k / n
    middle, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (middle - half) / (1 + z * z / n), (middle + half) / (1 + z * z / n)


def verdict(k: int, n: int, limit: float, floor: bool = False) -> str:
    """`limit` is the most allowed, or the least if `floor`."""
    low, high = wilson(k, n)
    if (k / n >= limit - 1e-12) if floor else (k / n <= limit + 1e-12):
        return "holds"
    return "CLEAR MISS" if (high < limit if floor else low > limit) else "narrow miss"


def run_attack(name: str, first: int = SEEDS, n: Optional[int] = None) -> Dict[str, Tally]:
    a = ATTACKS[name]
    tallies = {m: Tally() for m in METHODS}
    for seed in range(first, first + (n or a.n)):
        tiles, bpm = a.build(seed)
        for m, r in run_methods(tiles).items():
            tallies[m].count(r.bpm, bpm)
    return tallies


# ---------- Checks that are not attacks ----------


def author_gates(scores: Dict[str, Dict[str, Tally]], method: str) -> Dict[str, bool]:
    """G1 to G4 as locked in README section 5, from tallies per scenario and method."""
    def pool(keys: str, m: str) -> float:
        rows = [scores[k][m] for k in keys.split()]
        return sum(t.right for t in rows) / sum(t.n for t in rows)

    def rate(key: str, m: str) -> float:
        return scores[key][m].wrong / scores[key][m].n

    one = 1.0 / 30.0 + 1e-9
    light, dark = "S02 S03 S04", "S05 S06"
    return {
        "G1": pool(light, method) >= 0.85 and pool(light, method) - pool(light, "uniform_3roi") >= 0.15,
        "G2": pool(dark, method) >= 0.75 and pool(dark, method) - pool(dark, "uniform_3roi") >= 0.10
              and pool(dark, method) - pool(dark, "hard_best_roi") >= 0.25,
        "G3": rate("S08", method) <= min(one, rate("S08", "uniform_3roi") + 1e-9)
              and rate("S07", method) <= one and pool("S07", method) >= 0.85,
        "G4": pool("S01", method) >= 29.0 / 30.0 - 1e-9 and (scores["S01"][method].mae or 9.0) <= 1.5
              and pool("S01", "uniform_3roi") - pool("S01", method) <= one and rate("S09", method) <= one,
    }


def author_window(key: str, seed: int) -> Window:
    trial = synth.generate_trial(*AUTHOR[key], seed)
    return trial.tiles_rgb, trial.hr_true


def author_scores(first: int, n: int) -> Dict[str, Dict[str, Tally]]:
    """The author's nine scenarios. A flicker lock and a reading over 10 BPM off are the same in S07."""
    scores = {}
    for key in AUTHOR:
        scores[key] = {m: Tally() for m in METHODS}
        for seed in range(first, first + n):
            tiles, bpm = author_window(key, seed)
            for m, r in run_methods(tiles).items():
                scores[key][m].count(r.bpm, bpm)
    return scores


def any_window(name: str, seed: int) -> Window:
    return author_window(name, seed) if name in AUTHOR else ATTACKS[name].build(seed)


def locked_noise(sid: str, seed: int, read: float, rounding: float = 256.0) -> Window:
    def change(scene: Scene) -> None:
        scene.read, scene.rounding = [read] * 7, rounding
    return face(sid, seed, change)


KNOBS = {
    "SNR_DB_GATE": (-3.5, -1.5),
    "HALF_AGREE_GATE": (0.096, 0.144),
    "LOO_SNR_DB_GATE": (-5.5, -3.5),
    "LOO_TILE_MASS_MIN": (0.112, 0.168),
    "LOO_MIN_SUPPORT_TILES": (1, 3),
    "MAX_TILE_WEIGHT": (0.28, 0.42),
}


def broken_inputs() -> List[Tuple[str, str]]:
    """What the reviewed rule does with damaged input. The clean window reads correctly."""
    tiles, bpm = face(LIGHT, 50000)
    clean = [tuple(list(c) for c in t) for t in tiles]

    def spoil(k: int, fn) -> Tiles:
        return [tuple(fn(list(c)) for c in t) if j == k else t for j, t in enumerate(clean)]

    def hit(value: float):
        def fn(c):
            c[300] = value
            return c
        return fn

    def cut(n: int) -> Tiles:
        return [tuple((c * 3)[:n] for c in t) for t in clean]

    def slow_camera(scene: Scene) -> None:
        """At 25 frames per second the same pulse covers 1.2 times as much of its cycle per frame."""
        _pulse(scene, synth._make_bvp_waveform(_rng("slow", 0), bpm * 30.0 / 25.0), bpm)

    cases = [
        ("clean window", clean),
        ("one NaN in one tile", spoil(1, hit(float("nan")))),
        ("one infinite value in one tile", spoil(1, hit(float("inf")))),
        ("NaN in every tile", [tuple(hit(float("nan"))(list(c)) for c in t) for t in clean]),
        ("one black tile", spoil(1, lambda c: [0.0] * N)),
        ("300 frames", cut(300)), ("450 frames", cut(450)), ("599 frames", cut(599)), ("601 frames", cut(601)),
        ("25 frames per second", face(LIGHT, 50000, slow_camera)[0]),
        ("six tiles", clean[:6]),
    ]
    out = [("true rate", f"{bpm:.1f}")]
    for label, x in cases:
        try:
            r = reviewed_rule(x)
            said = f"reads {r.bpm:.1f}" if r.bpm is not None else f"refuses ({r.reason})"
        except Exception as e:  # noqa: BLE001 - the exception itself is the finding
            said = f"raises {type(e).__name__}: {e}"
        out.append((label, said))
    return out


# ---------- Repair candidates ----------


def _power(x: Sequence[float], rows) -> List[float]:
    return [sum(map(mul, x, c)) ** 2 + sum(map(mul, x, s)) ** 2 for c, s in rows]


def _rows(n: int):
    """Hann-weighted cosine and sine at 30 to 210 BPM, as the web app evaluates them."""
    hann = [0.5 - 0.5 * math.cos(TAU * i / (n - 1)) for i in range(n)]
    out = []
    for bpm in range(30, 211):
        w = TAU * bpm / 1800.0
        out.append(([h * math.cos(w * i) for i, h in enumerate(hann)], [h * math.sin(w * i) for i, h in enumerate(hann)]))
    return out


_ROWS: Dict[int, list] = {}


def _spectrum(x: Sequence[float]) -> List[float]:
    if len(x) not in _ROWS:
        _ROWS[len(x)] = _rows(len(x))
    m = sum(x) / len(x)
    return _power([v - m for v in x], _ROWS[len(x)])


def extract(tiles: Tiles):
    """As in the reviewed code, but keeps the strength each trace had before scaling."""
    traces, metrics, powers, rms = [], [], [], []
    for r, g, b in tiles:
        unit, strength = dsp.standardize(dsp.bandpass_cardiac(dsp.pos_rgb(r, g, b)))
        m, p = dsp.spectral_metrics_with_power(unit)
        traces.append(unit)
        metrics.append(m)
        powers.append(p)
        rms.append(strength)
    return traces, metrics, powers, rms


def repaired(tiles: Tiles, parts, checks: Sequence[str] = (), equal: bool = False) -> Optional[float]:
    """The reviewed rule plus further checks by name. Returns a rate or None."""
    traces, metrics, powers, rms = parts
    # size: a tile whose trace swings by over 1% before scaling gets no weight
    usable = ["size" not in checks or v <= 0.01 for v in rms]
    if sum(usable) < (2 if "votes" in checks else 4):
        return None
    original = estimators._cap_and_normalize_weights

    def weigh(raw, w_max=estimators.MAX_TILE_WEIGHT):
        return original([(1.0 if equal else v) if ok else 0.0 for v, ok in zip(raw, usable)], w_max)

    with _patched(estimators, _cap_and_normalize_weights=weigh):
        result = estimators.estimate_soft_quality_7tile(tiles, _precomputed=(traces, metrics, powers))
    if result.bpm is None:
        return None
    fused = estimators._weighted_sum_traces(traces, result.weights)
    step = TAU * result.bpm / 1800.0
    turn = [h * cmath.exp(-1j * step * i) for i, h in enumerate(dsp._HANN_CACHE[N])]
    at_rate = [sum(map(mul, t, turn)) for t in traces]  # each scaled trace at the chosen rate

    if "majority" in checks:
        whole = sum(map(mul, fused, turn)).conjugate()
        agree = [k for k in range(7) if usable[k] and dsp.snr_at_bpm(powers[k], result.bpm)[2] >= 0.14
                 and abs(cmath.phase(at_rate[k] * whole)) <= math.pi / 3.0]
        if len(agree) < 4 or len({REGION[k] for k in agree}) < 2:
            return None

    if "everywhere" in checks or "votes" in checks:
        # A pulse has about the same size in every patch of skin, a stray light does not.
        # Compare true sizes: the part of each tile's swing that is in step with the fused swing.
        swings = [v * z for v, z in zip(rms, at_rate)]
        total = sum(w * z for w, z in zip(result.weights, swings))
        inline = [(z * total.conjugate()).real / abs(total) for z in swings]
        least = 0.3 * abs(total)
        if "everywhere" in checks:
            kept = sorted(v for v, ok in zip(inline, usable) if ok)
            half = len(kept) // 2
            if (kept[half] if len(kept) % 2 else 0.5 * (kept[half - 1] + kept[half])) < least:
                return None
        else:
            # A tile counts against the reading only if it is quiet enough to have shown it.
            bins = range(dsp._FULL_K_LO, dsp._FULL_K_HI + 1)
            far = [i for i in bins if abs(i * dsp._FULL_BIN_BPM - result.bpm) > 6.0]
            yes = sum(v >= least for v in inline)
            no = sum(
                v < least and rms[k] * math.sqrt(sum(powers[k][i] for i in far) / len(far) / 2.0) <= least
                for k, v in enumerate(inline)
            )
            if yes < 2 or yes < 2 * no:
                return None

    if "winner" in checks or "web peak" in checks:
        web = "web peak" in checks
        whole = _peak(fused, 3, 10, 1.6, 0.30 if web else 0.0)
        if whole is None:
            return None
        for part in (fused[: N // 2], fused[N // 2:]):
            half = _peak(part, 6, 14, 1.4 if web else 0.0, 0.32 if web else 0.0)
            if half is None or abs(half - whole) > 6:
                return None
    return result.bpm


def _peak(x: Sequence[float], width: int, apart: int, ratio: float, share: float) -> Optional[int]:
    """peakOf() of the web app: the strongest rate from 30 to 210 BPM, if it beats its rivals."""
    power = _spectrum(x)
    best = max(range(181), key=power.__getitem__)
    rival = max(v for i, v in enumerate(power) if abs(i - best) > apart)
    local = sum(power[max(0, best - width): best + width + 1])
    return best + 30 if power[best] >= ratio * rival and local >= share * sum(power) else None


REPAIRS = {
    "as reviewed": dict(),
    "majority": dict(checks=("majority",)),
    "clear winner": dict(checks=("winner",)),
    "plausible size": dict(checks=("size",)),
    "all three": dict(checks=("majority", "winner", "size")),
    "all three, equal weights": dict(checks=("majority", "winner", "size"), equal=True),
}
REPAIR_ROWS = ("pair_empty", "trio_empty", "pair_empty_faint", "edge_5", "pair_dark", "trio_face", "glasses_dark",
               "jaw_mild", "chew_temples", "smix50", "ar2_shared", "screen_walk", "s06_shared")


# ---------- Added after the locked run ----------

LATER_SEEDS = 62000
LATER = {
    "as reviewed": dict(),
    "same size everywhere": dict(checks=("everywhere",)),
    "with plausible size": dict(checks=("everywhere", "size")),
    "and clear winner": dict(checks=("everywhere", "size", "winner")),
    "the same, equal weights": dict(checks=("everywhere", "size", "winner"), equal=True),
}
FINAL_SEEDS = 63000
FINAL = {
    "as reviewed": dict(),
    "votes": dict(checks=("votes",)),
    "votes and size": dict(checks=("votes", "size")),
    "and clear winner": dict(checks=("votes", "size", "winner")),
    "and the web app's peak check": dict(checks=("votes", "size", "web peak")),
    "the same, equal weights": dict(checks=("votes", "size", "web peak"), equal=True),
}
LADDER_ROWS = ("one_face", "pair_face", "trio_face", "trio_face_faint", "glasses_face", "jaw_mild", "talk_mild")


def weaker_pulse(name: str, seed: int, share: float) -> Window:
    """A row on the light face with every pulse scaled by `share`."""
    def change(scene: Scene) -> None:
        scene.pulse = [v * share for v in scene.pulse]
        ATTACKS[name].change(scene, _rng(name, seed), seed)
    return face(LIGHT, seed, change)


def half_lit(seed: int) -> Window:
    """`pair_empty` with the light on for only the first or the last 10 s."""
    def change(scene: Scene) -> None:
        ATTACKS["pair_empty"].change(scene, _rng("pair_empty", seed), seed)
        keep = range(N // 2) if seed % 2 == 0 else range(N // 2, N)
        for k, extra in enumerate(scene.extra):
            if extra:
                scene.extra[k] = [[v if i in keep else 0.0 for i, v in enumerate(c)] for c in extra]
    return face(EMPTY, seed, change)


# ---------- What ships today ----------

WEB = r"""
import { readFileSync } from "node:fs";
const load = (f) => import("data:text/javascript;base64," + readFileSync(f).toString("base64"));
const [module, data] = process.argv.slice(-2);
const { ModelRuntime } = await load(module);
const raw = readFileSync(data);
const x = new Float64Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.length));
const runtime = new ModelRuntime(), out = [];
for (let w = 0; w < x.length / 5400; w++) {
  const rgb = Array.from({ length: 600 }, (_, t) =>
    [0, 1, 2].map((r) => [0, 1, 2].map((c) => x[w * 5400 + t * 9 + r * 3 + c])));
  const a = runtime.estimate(rgb);
  out.push([a.bpm, a.reason]);
}
console.log(JSON.stringify(out));
"""

MAC = r"""
import json, sys
import numpy as np
sys.path.insert(0, sys.argv[1])
from macpulse import features as f
out = []
for x in np.fromfile(sys.argv[2], "<f8").reshape(-1, 600, 3, 3):
    flags = set()
    rgb = f.resample(np.arange(600) / 30, x, flags)
    if rgb is None:
        out.append([None, "+".join(sorted(flags))])
        continue
    data = f.features(rgb)
    row = f._decide(f.measurements(data, data[1][f.BPM]), f.BASE_GATES)
    out.append([row["bpm"], (row["reasons"] or [None])[0]])
print(json.dumps(out))
"""


def three_regions(tiles: Tiles) -> bytes:
    """Forehead, left and right cheek as in the author's uniform baseline, frame by frame."""
    groups = ((0, 1, 2), (3, 4), (5, 6))
    means = [[sum(v) / len(g) for v in zip(*(tiles[k][c] for k in g))] for g in groups for c in range(3)]
    return struct.pack("<5400d", *(v for frame in zip(*means) for v in frame))


def shipped(windows: Iterator[Window], scratch: Path, python: str) -> Dict[str, Tally]:
    """Run the web app's and the Mac app's own code on the same windows, one after the other."""
    module, data = scratch / "model_runtime.mjs", scratch / "windows.f8"
    module.write_bytes(subprocess.run(["git", "-C", str(ROOT), "show", f"{SHIPPED_AT}:webapp/public/model_runtime.mjs"],
                                      check=True, stdout=subprocess.PIPE).stdout)
    truth = []
    with data.open("wb") as f:
        for tiles, bpm in windows:
            f.write(three_regions(tiles))
            truth.append(bpm)
    out = {}
    for name, command in (
        ("web", ["node", "--input-type=module", "-e", WEB, "--", str(module), str(data)]),
        ("mac", [python, "-B", "-c", MAC, str(ROOT), str(data)]),
    ):
        said = json.loads(subprocess.run(command, check=True, stdout=subprocess.PIPE).stdout)
        assert len(said) == len(truth)
        out[name] = Tally()
        for (bpm, _), t in zip(said, truth):
            out[name].count(bpm, t)
    data.unlink()
    return out


# ---------- Command line ----------

FAMILIES = tuple(dict.fromkeys(a.family for a in ATTACKS.values()))


def _pct(k: int, n: int) -> str:
    return f"{100.0 * k / n:.1f}"


def _line(name: str, tallies: Dict[str, Tally]) -> str:
    a, t = ATTACKS[name], tallies["soft_quality_7tile"]
    cells = [f"`{name}`", _pct(t.shown, t.n)]
    if t.empty:
        cells += [f"**{_pct(t.wrong, t.n)}**", "–", "–", "–"]
    else:
        cells += [f"**{_pct(t.over10, t.n)}**", _pct(t.over5, t.n), _pct(t.right, t.n),
                  "–" if t.mae is None else f"{t.mae:.2f}"]
    cells += [_pct(tallies[m].wrong, t.n) for m in METHODS[1:]]
    result = []
    if a.wrong is not None:
        result.append(verdict(t.wrong, t.n, a.wrong) + (" (soft)" if a.soft else ""))
    if a.bar is not None:
        result.append("yield " + verdict(t.right, t.n, a.bar, floor=True))
    return "| " + " | ".join(cells + ["; ".join(result) or "no limit"]) + " |"


HEAD = ("| Row | Shown | Wrong | Over 5 BPM | Yield | MAE | Equal weights | Uniform 3-ROI | Hard best | SNR only | Result |\n"
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")


def summary(path: Path) -> None:
    """Verdict inputs from a saved run: misses, weights against equal weights, and wrong readings among those shown."""
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        run = json.loads(line)
        if run["family"] in FAMILIES:
            rows.update({n: {m: Tally(**t) for m, t in r.items()} for n, r in run["rows"].items()})
    ours = {n: r["soft_quality_7tile"] for n, r in rows.items()}
    results = {n: verdict(t.wrong, t.n, ATTACKS[n].wrong) for n, t in ours.items() if ATTACKS[n].wrong is not None}
    hard = {n: v for n, v in results.items() if not ATTACKS[n].soft}
    print(f"{len(hard)} hard rows:", {v: [n for n in hard if hard[n] == v] for v in ("CLEAR MISS", "narrow miss", "holds")})
    print("soft limit on wrong readings:", {n: v for n, v in results.items() if ATTACKS[n].soft})
    bars = {n: verdict(t.right, t.n, ATTACKS[n].bar, floor=True) for n, t in ours.items() if ATTACKS[n].bar is not None}
    print(f"{len(bars)} yield bars:", {v: [n for n in bars if bars[n] == v] for v in ("CLEAR MISS", "narrow miss", "holds")})
    gap = {n: round(100.0 * (t.wrong - rows[n]["equal_7tile"].wrong) / t.n, 1) for n, t in ours.items()}
    print("quality minus equal weights, wrong, points:", {n: g for n, g in sorted(gap.items(), key=lambda x: -x[1]) if abs(g) > 2.0})
    print("wrong among readings shown, %:", {n: round(100.0 * t.over10 / t.shown, 1) for n, t in ours.items()
                                              if not t.empty and t.shown >= 20 and t.over10 > 0.02 * t.shown})


def main() -> int:
    extra = ("locked", "thresholds", "equal", "inputs", "fresh", "knobs", "repairs", "shipped", "summary",
             "later", "final", "ladder", "reasons")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("family", choices=FAMILIES + extra)
    p.add_argument("--first", type=int, help="first seed, 50000 for rehearsal")
    p.add_argument("--n", type=int, help="windows per row")
    p.add_argument("--only", nargs="*", help="rows to run")
    p.add_argument("--json", type=Path, help="append the counts to this file")
    p.add_argument("--scratch", type=Path, help="folder for the shipped run")
    p.add_argument("--numpy", default=sys.executable, help="Python with NumPy for the shipped run")
    args = p.parse_args()

    changed = [f for f, h in REVIEWED.items() if hashlib.sha256((HERE / f).read_bytes()).hexdigest() != h]
    if changed and not GATE:
        p.error("reviewed files differ from 9683594: " + ", ".join(changed))
    began, first = time.process_time(), args.first if args.first is not None else SEEDS
    keep = lambda names: [n for n in names if not args.only or n in args.only]
    record: Dict[str, object] = {}

    def save(name: str, tallies: Dict[str, Tally]) -> None:
        record[name] = {m: vars(t) for m, t in tallies.items()}

    if args.family == "summary":
        summary(args.json or p.error("--json is required"))
        return 0

    if args.family in FAMILIES:
        print(HEAD)
        for name in keep(n for n, a in ATTACKS.items() if a.family == args.family):
            tallies = run_attack(name, first, args.n)
            save(name, tallies)
            print(_line(name, tallies), flush=True)

    elif args.family == "locked":
        print("| Scenario | Read noise, DN | Rounding | Quality yield | Quality wrong | Equal yield | Uniform yield | Hard best yield |\n"
              "|---|---:|---|---:|---:|---:|---:|---:|")
        doses = [("author", 256.0), (0.12, 256.0), (0.17, 256.0), (0.22, 256.0), (0.28, 256.0), (0.28, 1.0)]
        for read, rounding in doses:
            for key in keep(("S01", "S05", "S06")):
                tallies = {m: Tally() for m in METHODS}
                for seed in range(first, first + (args.n or 100)):
                    tiles, bpm = (face(AUTHOR[key][0], seed) if read == "author"
                                  else locked_noise(AUTHOR[key][0], seed, read, rounding))
                    for m, r in run_methods(tiles).items():
                        tallies[m].count(r.bpm, bpm)
                save(f"{key} {read} {rounding:g}", tallies)
                t = tallies["soft_quality_7tile"]
                print("| " + " | ".join([key, str(read), "1/256" if rounding > 1 else "whole", _pct(t.right, t.n), _pct(t.wrong, t.n)]
                                        + [_pct(tallies[m].right, t.n) for m in METHODS[1:4]]) + " |", flush=True)

    elif args.family in ("fresh", "equal"):
        first, n = (first, args.n or 100) if args.family == "fresh" else (0, args.n or 30)
        scores = author_scores(first, n)
        print(f"Seeds {first} to {first + n - 1}\n\n| Scenario | " + " | ".join(METHODS) + " |\n|---|" + "---:|" * len(METHODS))
        for key, tallies in scores.items():
            save(key, tallies)
            print(f"| {key} | " + " | ".join(
                f"{_pct(t.wrong, t.n)} accepted" if t.empty else f"{_pct(t.right, t.n)}, {_pct(t.wrong, t.n)} wrong"
                for t in tallies.values()) + " |")
        for m in METHODS[:2]:
            print(m, author_gates(scores, m))

    elif args.family == "thresholds":
        variants = [("as reviewed", {})] + [(f"{k} {v}", {k: v}) for k, pair in KNOBS.items() for v in pair]
        scores = {label: {key: {m: Tally() for m in METHODS} for key in AUTHOR} for label, _ in variants}
        for key in AUTHOR:
            for seed in range(args.n or 30):
                tiles, bpm = author_window(key, seed)
                pre = estimators._extract_tile_traces(tiles)
                for label, values in variants:
                    with _patched(estimators, **values):
                        for m, r in (
                            ("soft_quality_7tile", estimators.estimate_soft_quality_7tile(tiles, _precomputed=pre)),
                            ("uniform_3roi", estimators.estimate_uniform_3roi(tiles)),
                            ("hard_best_roi", estimators.estimate_hard_best_roi(tiles, _precomputed=pre)),
                        ):
                            scores[label][key][m].count(r.bpm, bpm)
        print("| Change | G1 | G2 | G3 | G4 | S05 yield | S06 yield |\n|---|---|---|---|---|---:|---:|")
        for label, _ in variants:
            gates = author_gates(scores[label], "soft_quality_7tile")
            t5, t6 = (scores[label][k]["soft_quality_7tile"] for k in ("S05", "S06"))
            print(f"| {label} | " + " | ".join("pass" if v else "**fail**" for v in gates.values())
                  + f" | {_pct(t5.right, t5.n)} | {_pct(t6.right, t6.n)} |")

    elif args.family == "inputs":
        for label, said in broken_inputs():
            print(f"| {label} | {said} |")

    elif args.family == "knobs":
        # Evaluate once with the limits open, then apply every combination of limits to the same windows.
        nulls = ("one_empty", "pair_empty", "trio_empty", "edge_5", "smix50", "ar2_shared", "screen_walk")
        n, rows = args.n or 100, {}
        for name in nulls + ("dark_fresh", "dark_shadow_fresh"):
            rows[name] = []
            for seed in range(first, first + n):
                tiles, bpm = ATTACKS[name].build(seed)
                r = estimators.estimate_soft_quality_7tile(tiles)
                rows[name].append((r, bpm))
        print("| SNR limit | Veto limit | Supporters | " + " | ".join(rows) + " |\n|---:|---:|---:|" + "---:|" * len(rows))
        for snr in (-2.5, 0.0, 3.0):
            for loo in (-4.5, 0.0):
                for support in (2, 3, 4, 5):
                    cells = []
                    for name, results in rows.items():
                        shown = [(r, b) for r, b in results if estimators.BPM_EDGE_LO <= r.candidate_bpm <= estimators.BPM_EDGE_HI
                                 and r.half_agree >= estimators.HALF_AGREE_GATE and r.snr_db >= snr
                                 and r.loo_snr_db >= loo and r.support_tiles >= support]
                        good = [1 for r, b in shown if b is None or abs(r.candidate_bpm - b) <= 5.0]
                        cells.append(_pct(len(good), n))
                    print(f"| {snr:g} | {loo:g} | {support} | " + " | ".join(cells) + " |")

    elif args.family in ("repairs", "later", "final"):
        every = tuple(n for n, a in ATTACKS.items() if a.wrong is not None) + tuple(AUTHOR)
        options_of, names, start = {
            "repairs": (REPAIRS, REPAIR_ROWS + tuple(AUTHOR), REPAIR_SEEDS),
            "later": (LATER, every, LATER_SEEDS),
            "final": (FINAL, every, FINAL_SEEDS),
        }[args.family]
        first, n = args.first if args.first is not None else start, args.n or 100
        print("| Window | " + " | ".join(options_of) + " |\n|---|" + "---:|" * len(options_of))
        for name in keep(names):
            tallies = {label: Tally() for label in options_of}
            for seed in range(first, first + n):
                tiles, bpm = any_window(name, seed)
                parts = extract(tiles)
                for label, options in options_of.items():
                    tallies[label].count(repaired(tiles, parts, **options), bpm)
            save(name, tallies)
            print(f"| {name} | " + " | ".join(
                _pct(t.wrong, t.n) if t.empty else f"{_pct(t.wrong, t.n)}, {_pct(t.right, t.n)}" for t in tallies.values()) + " |", flush=True)

    elif args.family == "ladder":
        first, n, shares = args.first if args.first is not None else LATER_SEEDS, args.n or 100, (1.0, 0.75, 0.5, 0.35)
        print("| Row | " + " | ".join(f"Pulse {s:.0%}" for s in shares) + " |\n|---|" + "---:|" * len(shares))
        for name in keep(LADDER_ROWS):
            tallies = {f"{share}": Tally() for share in shares}
            for share in shares:
                for seed in range(first, first + n):
                    tiles, bpm = weaker_pulse(name, seed, share)
                    tallies[f"{share}"].count(estimators.estimate_soft_quality_7tile(tiles).bpm, bpm)
            save(name, tallies)
            print(f"| `{name}` | " + " | ".join(f"{_pct(t.wrong, t.n)}, {_pct(t.right, t.n)}" for t in tallies.values()) + " |", flush=True)

    elif args.family == "reasons":
        for name in keep(tuple(AUTHOR) + tuple(n for n, a in ATTACKS.items() if a.wrong is not None)):
            said: Dict[str, int] = {}
            for seed in range(30) if name in AUTHOR else range(first, first + (args.n or 100)):
                reason = estimators.estimate_soft_quality_7tile(any_window(name, seed)[0]).reason or "shown"
                said[reason] = said.get(reason, 0) + 1
            record[name] = said
            print(f"| {name} | " + ", ".join(f"{k} {v}" for k, v in sorted(said.items(), key=lambda x: -x[1])) + " |", flush=True)

    elif args.family == "shipped":
        scratch = args.scratch or p.error("--scratch is required")
        print("| Window | Quality weighting | Web app today | Mac app today |\n|---|---:|---:|---:|")
        for name in keep(tuple(AUTHOR) + tuple(n for n, a in ATTACKS.items() if a.wrong is not None)):
            seeds = range(30) if name in AUTHOR else range(first, first + (args.n or 100))
            mine = Tally()

            def windows() -> Iterator[Window]:
                for seed in seeds:
                    tiles, bpm = any_window(name, seed)
                    mine.count(estimators.estimate_soft_quality_7tile(tiles).bpm, bpm)
                    yield tiles, bpm

            tallies = {"soft_quality_7tile": mine, **shipped(windows(), scratch, args.numpy)}
            save(name, tallies)
            print(f"| {name} | " + " | ".join(
                _pct(t.wrong, t.n) if t.empty else f"{_pct(t.wrong, t.n)}, {_pct(t.right, t.n)}" for t in tallies.values()) + " |", flush=True)

    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 ** 2 if sys.platform == "darwin" else 1024.0)
    used = {"family": args.family, "cpu_s": round(time.process_time() - began, 1), "rss_mb": round(rss, 1)}
    print("\n" + json.dumps(used))
    if args.json:
        with args.json.open("a", encoding="utf-8") as f:
            f.write(json.dumps({**used, "rows": record}) + "\n")
    return 0


# ---------- Tests ----------


class Harness(unittest.TestCase):
    """The audit can be trusted: it starts from the author's windows and changes only what it says."""

    @unittest.skipIf(GATE, "a repaired version changes these files")
    def test_reviewed_files_are_unchanged(self):
        for name, digest in REVIEWED.items():
            self.assertEqual(hashlib.sha256((HERE / name).read_bytes()).hexdigest(), digest, name)

    def test_windows_equal_the_authors_bit_for_bit(self):
        for key in ("S01", "S05", "S06", "S09"):
            for seed in (0, 7, 50001):
                self.assertEqual(face(AUTHOR[key][0], seed), author_window(key, seed), (key, seed))

    def test_an_attack_keeps_pulse_sway_and_noise(self):
        for name, sid, touched in (("pair_empty", EMPTY, PAIRS), ("trio_face", LIGHT, TRIOS)):
            for seed in range(50000, 50004):
                tiles, base = ATTACKS[name].build(seed)[0], face(sid, seed)[0]
                changed = tuple(k for k in range(7) if tiles[k] != base[k])
                self.assertEqual(changed, tuple(sorted(touched[seed % len(touched)])))

    def test_shared_shadow_changes_only_the_shadow(self):
        for name, key in (("s02_shared", "S02"), ("s06_shared", "S06")):
            tiles, base = ATTACKS[name].build(50000)[0], author_window(key, 50000)[0]
            self.assertEqual([k for k in range(7) if tiles[k] != base[k]], [3, 4])
            self.assertLess(dsp.pearson_corr(base[0][1], base[3][1]), 0.3)
            self.assertGreater(dsp.pearson_corr(tiles[0][1], tiles[3][1]), 0.8)

    def test_jpeg_blocks_without_rounding_give_the_base_window(self):
        def fine(scene: Scene) -> None:
            scene.jpeg = 1e-7, 1e-7, random.Random(1)
        for tile, base in zip(face(DARK, 50000, fine)[0], face(DARK, 50000)[0]):
            for x, y in zip(tile, base):
                gap = [p - q for p, q in zip(x, y)]
                self.assertLess(max(gap) - min(gap), 0.005)

    def test_every_locked_row_is_built(self):
        plan = (HERE / "AUDIT_PLAN.md").read_text(encoding="utf-8").split("## Step 3")[0]
        for name in ATTACKS:
            self.assertTrue(name.startswith("edge_") or f"`{name}`" in plan, name)

    def test_same_seed_same_answer(self):
        self.assertEqual(ATTACKS["glasses_dark"].build(50002), ATTACKS["glasses_dark"].build(50002))

    def test_intervals_and_misses(self):
        self.assertEqual([round(100 * v, 1) for v in wilson(0, 30)], [0.0, 11.4])
        self.assertEqual([verdict(k, 200, 0.02) for k in (4, 7, 8)], ["holds", "narrow miss", "CLEAR MISS"])
        self.assertEqual([verdict(k, 200, 0.05) for k in (10, 16, 17)], ["holds", "narrow miss", "CLEAR MISS"])
        self.assertEqual([verdict(k, 200, 0.75, floor=True) for k in (150, 140, 130)], ["holds", "narrow miss", "CLEAR MISS"])


@unittest.skipIf(GATE, "the gate demands the limits instead")
class Reported(unittest.TestCase):
    """The behaviour of 9683594 as AUDIT_REPORT.md describes it. A failure here means the rule has changed."""

    WRONG = {  # wrong readings in the first 20 locked windows of a row
        "pair_empty": 19, "trio_empty": 20, "edge_5": 20, "edge_5_dark": 12, "pair_dark": 15, "glasses_dark": 14,
        "jaw_mild_dark": 19, "chew_temples": 15, "ar2_shared": 7, "one_empty": 0, "pair_face": 0, "jaw_strong": 0,
    }

    def test_wrong_readings_come_back(self):
        for name, expected in self.WRONG.items():
            with self.subTest(name):
                t = Tally()
                for seed in range(SEEDS, SEEDS + 20):
                    tiles, bpm = ATTACKS[name].build(seed)
                    t.count(reviewed_rule(tiles).bpm, bpm)
                self.assertAlmostEqual(t.wrong, expected, delta=1)

    def test_light_on_for_half_the_window_is_shown(self):
        shown = sum(reviewed_rule(half_lit(seed)[0]).bpm is not None for seed in range(SEEDS, SEEDS + 20))
        self.assertGreaterEqual(shown, 8)

    def test_white_pixels_and_rare_jumps_go_unseen(self):
        clean = face(LIGHT, 50000)[0][1]
        factor = lambda rgb: estimators._tile_saturation_and_stability(*rgb, 1.0)[0]
        white = [[0.6 * v + 0.4 * 255.0 for v in c] for c in clean]
        jumps = [[v * (1.1 if i % 40 == 20 and i < 560 else 1.0) for i, v in enumerate(c)] for c in clean]
        self.assertGreater(factor(white), 0.99)
        self.assertGreater(factor(jumps), 0.99)

    def test_wrong_lengths_raise_instead_of_refusing(self):
        tiles = face(LIGHT, 50000)[0]
        for n in (450, 599):
            with self.assertRaises(KeyError):
                reviewed_rule([tuple(c[:n] for c in t) for t in tiles])

    def test_equal_weights_do_as_well_on_light_skin(self):
        for key in ("S02", "S03", "S04", "S07", "S08"):
            for seed in range(5):
                tiles, bpm = author_window(key, seed)
                ours, equal = reviewed_rule(tiles).bpm, equal_weights(tiles).bpm
                if bpm is None:
                    self.assertEqual((ours, equal), (None, None))
                else:
                    self.assertLess(max(abs(ours - bpm), abs(equal - bpm)), 1.0)

    def test_voting_closes_the_stray_light_rows(self):
        for name in ("pair_empty", "trio_empty", "edge_5", "pair_dark"):
            for seed in range(FINAL_SEEDS, FINAL_SEEDS + 5):
                tiles, bpm = ATTACKS[name].build(seed)
                said = repaired(tiles, extract(tiles), ("votes", "size", "winner"))
                self.assertTrue(said is None or (bpm is not None and abs(said - bpm) <= 10.0), (name, seed))


@unittest.skipUnless(GATE, "set MULTI_ROI_AUDIT_GATE=1 to demand the limits, about 5 minutes")
class Gate(unittest.TestCase):
    """A repaired rule must hold every hard limit and every yield bar of the plan on the locked windows."""

    def test_every_limit_holds(self):
        for name, a in ATTACKS.items():
            if a.wrong is None or a.soft:  # no rule that sees only colours can hold the soft one
                continue
            with self.subTest(name):
                t = Tally()
                for seed in range(SEEDS, SEEDS + a.n):
                    tiles, bpm = a.build(seed)
                    t.count(reviewed_rule(tiles).bpm, bpm)
                self.assertEqual(verdict(t.wrong, t.n, a.wrong), "holds", f"{t.wrong} of {t.n} wrong")
                if a.bar is not None:
                    self.assertEqual(verdict(t.right, t.n, a.bar, floor=True), "holds", f"{t.right} of {t.n} right")


if __name__ == "__main__":
    raise SystemExit(main())
