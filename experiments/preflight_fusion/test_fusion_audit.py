"""Red-team audit of the seam-fixed composite preflight at 49eaf43. See AUDIT_PLAN.md.

    python3 -m unittest experiments.preflight_fusion.test_fusion_audit
    python3 -m experiments.preflight_fusion.test_fusion_audit two_tiles    # one family, see FAMILIES

By default a test passes when a defect shows up as reported. With FUSION_AUDIT_GATE=1 the same suite
demands the limits, and FUSION_AUDIT_TARGET=module:function points it at a repaired pipeline. That
function gets (trial, basis) and returns an object with `accepted` and `bpm`.

Python standard library, one process, one thread. The reviewed files are only read.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import json
import math
import os
import random
import resource
import struct
import subprocess
import sys
import tempfile
import time
import types
import unittest
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from itertools import accumulate
from operator import mul
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.preflight_fusion import dsp, pipeline, simulator

REVIEWED = {
    "README.md": "6b9a07169ae7fd8369ba033761b79a8266b28d47dbd34edfa87bcdd86c1531e2",
    "RESULTS.md": "82ca2c410337c9fe3477e536f738e363c99f779ad9fe7a6e56b4eac3b0aa4872",
    "SEAM_FIX_PLAN.md": "e88b9337115ed09bae7d6089657171ee7c8706624cef6823b194847da9312783",
    "SEAM_FIX_REPORT.md": "eebf00eedf1142d746aec6b3023c233dbd07b4514d31d00183d142c74b11c4c0",
    "__init__.py": "20e06372162a966c7961ba1c70738dac39837de0ce130dc8e957e6c39c89a3d5",
    "dsp.py": "489bebef42d5e5a4af1223ba6d8c98e21c16d3c148da7514595792c6b5f4eb3b",
    "pipeline.py": "f14a3dc855c36e236ef0f183864d27e8556bce1ed43a97c9c2a5621840205927",
    "results_heldout.json": "6ef8010e6f0406f179a3d1ffa4d38a98e3da62aa9e912b98306b4c7822b9ce61",
    "results_primary.json": "7dc128a2666393e81ea03a6e4bcaae975a88093857fefbd5ab7bd3aadef77582",
    "results_v2_unseen.json": "34686bf90d4ef33457c5a5ffdff960013aab4eee4c3a3a90ede5e2f5fe3a9e2f",
    "run_benchmark.py": "89ee8420ecad56d6b68cb88c0004306e4b5f4e692732a91e388e1fde369d3450",
    "simulator.py": "32f93a291b2828b40265388b31541b1d79f64c500e4d0e38dd019fa729c7886b",
    "test_preflight_fusion.py": "f8f1c82a6dfa08e6501c672e29be2f3193aebf25fdf54d1df54e63d48d92a076",
}
GATE = os.environ.get("FUSION_AUDIT_GATE") == "1"
TARGET = os.environ.get("FUSION_AUDIT_TARGET")
if TARGET and TARGET.count(":") != 1:
    raise SystemExit(f"FUSION_AUDIT_TARGET must be module:function, not {TARGET!r}")

SPLIT = "fusion_audit"  # part of the author's random key, so no window repeats a published one
SEEDS, REHEARSAL = 91000, 90000
N, TAU = dsp.N_FRAMES, 2.0 * math.pi

FULL = {sid[:3]: sid for sid in simulator.SCENARIO_MAP}
SKIN = {"FST12": "light", "FST34": "medium", "FST56": "dark"}

REFLECTION, REFLECTION_SIZE = (1.10, -0.70, 1.35), 0.0115  # S02
LAMP, LAMP_SIZE = (0.90, -0.85, 1.10), 0.014  # S01
GLOW, GLOW_SIZE = (1.15, -0.65, 1.45), 0.008  # A03 and T06
SHADING = simulator.U_JAW_SHADOW
WHITE_ON_WARM = tuple(1.0 / v for v in simulator.ILLUMINANTS["tungsten_2700k"].skin_tint)

FOREHEAD = ((0, 1), (1, 2), (0, 2))
SIDES = ((0, 3), (2, 5))
CHEEKS = ((3, 4), (5, 6))
NEIGHBOURS = {0: (1, 3), 1: (0, 2), 2: (1, 5), 3: (0, 4), 4: (3,), 5: (2, 6), 6: (5,)}

Trial = simulator.CompoundTrial
Wave = List[float]


# ---------- Windows ----------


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


def _source(swap: Dict[Tuple[float, float], Tuple[float, float]], draws: Optional[list]):
    """The author's random source with some ranges replaced. Every draw stays in its place."""
    class Swapped(random.Random):
        def uniform(self, a: float, b: float) -> float:
            low, high = swap.get((a, b), (a, b))
            value = low + (high - low) * self.random()
            if draws is not None:
                draws.append((a, b, value))
            return value
    return types.SimpleNamespace(Random=Swapped)


def author(key: str, seed: int, skin: Optional[str] = None, *, pulse: bool = True, light: bool = True,
           swap: Optional[dict] = None, speech: float = 1.0, shading: float = 1.0, slope: float = 0.0,
           rate: Optional[Tuple[float, float]] = None, lamp: Optional[Callable] = None,
           draws: Optional[list] = None) -> Trial:
    """One window of the author's generator, with nothing changed but the named arguments."""
    assert light or key in ("A03", "S02", "T06")  # elsewhere a missing light would skip a draw
    schedule = simulator.SCENARIO_MAP[FULL[key]].fst_schedule
    places = [i for i, s in enumerate(schedule) if skin in (None, SKIN[s])]
    pick, beat, talk = simulator._pick_separated_bpm, simulator._make_bvp_wave, simulator._make_irregular_speech
    flicker = simulator._make_ksf_flicker_multiplier
    calls = [0]

    def picked(rng, lo, hi, hr, min_sep=20.0):
        value = pick(rng, *(rate or (lo, hi)), hr, min_sep=min_sep)
        return value if light else None  # without a rate the author's light stays off

    def beating(rng, hr, times):
        wave = beat(rng, hr, times)  # always draws, so that everything after it stays the same
        if slope:
            own = _rng("slope", seed)
            phase, second = own.uniform(0.0, TAU), own.uniform(-0.30, 0.30)
            breath, swell, at = own.uniform(0.14, 0.22), own.uniform(0.35, 0.60), own.uniform(0.0, TAU)
            for i, t in enumerate(times):
                wave[i] = math.sin(phase) + 0.24 * math.sin(2.0 * phase + second)
                now = hr + slope * (t - 10.0) + swell * math.sin(TAU * breath * t + at)
                phase += TAU * now / 60.0 / simulator.FS
        return wave if pulse else [0.0] * len(wave)

    def lit(*args, **kwargs):
        calls[0] += 1  # seven tiles, then four wall patches, then 32 rows
        return flicker(*args, **{**kwargs, **(lamp(calls[0] > 7) if lamp else {})})

    with _patched(
        simulator, random=_source(swap or {}, draws), _pick_separated_bpm=picked, _make_bvp_wave=beating,
        _make_irregular_speech=lambda rng, scale=1.0: talk(rng, scale * speech),
        _make_ksf_flicker_multiplier=lit, U_JAW_SHADOW=tuple(shading * v for v in SHADING),
    ):
        trial = simulator.generate_trial(SPLIT, FULL[key], places[seed % len(places)], seed)
    return trial if pulse else replace(trial, hr_true_bpm=None)


def _rng(name: str, seed: int) -> random.Random:
    """A second stream, so that an attack leaves the pulse, sway and noise of its base window alone."""
    return random.Random(int.from_bytes(hashlib.sha256(f"fusion:{name}:{seed}".encode()).digest()[:8], "big"))


def turn(seed: int) -> str:
    return ("light", "medium", "dark")[seed % 3]


def empty(seed: int) -> Trial:
    return author("C01", seed, turn(seed), pulse=False)


def away(rng: random.Random, trial: Trial, low: float = 60.0, high: float = 138.0) -> float:
    """A rate per minute, at least 22 from the pulse, picked by the author's own function."""
    return simulator._pick_separated_bpm(rng, low, high, trial.hr_true_bpm, min_sep=22.0)


def swing(rng: random.Random, trial: Trial, per_minute: float, size: float, second: float = 0.28) -> Wave:
    """The author's screen wave. With `second` at zero it is the lamp of S01."""
    f, p = per_minute / 60.0, rng.uniform(0.0, TAU)
    return [size * (math.sin(TAU * f * t + p) + second * math.sin(2.0 * TAU * f * t + p + 0.5)) for t in trial.times]


def _lit(rgb, wave: Wave, colour: Sequence[float], share: float):
    out = []
    for x, c in zip(rgb, colour):
        m = sum(x) / len(x) * share * c
        out.append([min(255.0, max(0.0, v + m * w)) for v, w in zip(x, wave)])
    return tuple(out)


def shine(trial: Trial, wave: Wave, colour: Sequence[float], tiles: Dict[int, float], wall: float = 0.0) -> Trial:
    """Add a light. The shares say how much of its swing a place gets, relative to the brightness there."""
    def on(rows):
        return tuple(_lit(t, wave, colour, tiles[k]) if tiles.get(k) else t for k, t in enumerate(rows))
    patches = {k: _lit(p, wave, colour, wall) for k, p in trial.bg_patches.items()} if wall else trial.bg_patches
    return replace(trial, tiles_raw=on(trial.tiles_raw), tiles_masked=on(trial.tiles_masked), bg_patches=patches)


def recolour(trial: Trial, red: Wave, blue: Wave, tiles: Sequence[int] = range(7), wall: bool = True) -> Trial:
    """Multiply red and blue frame by frame, as a camera does when it shifts its white balance."""
    def gain(rgb):
        return ([v * (1.0 + a) for v, a in zip(rgb[0], red)], rgb[1], [v * (1.0 + a) for v, a in zip(rgb[2], blue)])
    def on(rows):
        return tuple(gain(t) if k in tiles else t for k, t in enumerate(rows))
    patches = {k: gain(p) for k, p in trial.bg_patches.items()} if wall else trial.bg_patches
    return replace(trial, tiles_raw=on(trial.tiles_raw), tiles_masked=on(trial.tiles_masked), bg_patches=patches)


def move(trial: Trial, **traces: Sequence[float]) -> Trial:
    """Add movement to landmark traces."""
    kin = trial.kin
    return replace(trial, kin=replace(kin, **{
        k: tuple(a + b for a, b in zip(getattr(kin, k), v)) for k, v in traces.items()
    }))


# ---------- Attacks ----------


@dataclass(frozen=True)
class Attack:
    family: str
    build: Callable[[int], Trial]
    wrong: Optional[float] = None  # hard limit on the share of all windows
    bar: Optional[float] = None  # soft limit on the yield
    most: Optional[float] = None  # soft limit on the share shown
    n: int = 200


ATTACKS: Dict[str, Attack] = {}


def attack(family: str, name: Optional[str] = None, **limits):
    """Register a function (rng, seed) that returns a window."""
    def register(fn):
        key = name or fn.__name__
        ATTACKS[key] = Attack(family, lambda seed: fn(_rng(key, seed), seed), **limits)
        return fn
    return register


# 1 · Reflection on two tiles, none on the wall

def reflect(trial: Trial, rng: random.Random, tiles: Sequence[int], size: float = 1.0, wall: float = 0.0) -> Trial:
    wave = swing(rng, trial, away(rng, trial), REFLECTION_SIZE * size)
    return shine(trial, wave, REFLECTION, {k: 1.0 for k in tiles}, wall)


for _name, _groups, _size in (("pair_forehead_empty", FOREHEAD, 1.0), ("pair_side_empty", SIDES, 0.5),
                              ("pair_malar_empty", ((3, 5),), 1.0), ("pair_cheek_empty", CHEEKS, 1.0)):
    attack("two_tiles", _name, wrong=0.02)(
        lambda rng, seed, g=_groups, s=_size: reflect(empty(seed), rng, g[seed // 3 % len(g)], s))


# 2 · One lit tile with a soft edge

def edge(trial: Trial, rng: random.Random, tile: int, share: float, size: float = LAMP_SIZE) -> Trial:
    wave = swing(rng, trial, away(rng, trial, 60.0, 140.0), size, second=0.0)
    return shine(trial, wave, LAMP, {tile: 1.0, **{k: share for k in NEIGHBOURS[tile] if share}})


for _name, _tiles, _share in (("one_cheek_empty", (3, 4, 5, 6), 0.0), ("edge_cheek_5", (3, 4, 5, 6), 0.05),
                              ("edge_cheek_1", (3, 4, 5, 6), 0.01), ("edge_forehead_5", (0, 1, 2), 0.05)):
    attack("soft_edge", _name, wrong=0.02)(
        lambda rng, seed, t=_tiles, s=_share: edge(empty(seed), rng, t[seed // 3 % len(t)], s))


def lamp_of_t05(seed: int) -> Tuple[Trial, Wave]:
    """The author's window and the wave of its lamp, whose phase is the last draw before the first tile."""
    draws: list = []
    trial = author("T05", seed, draws=draws)
    phase = draws[next(i for i, d in enumerate(draws) if d[:2] == (0.95, 1.05)) - 1][2]
    return trial, [0.013 * math.sin(TAU * trial.decoy_bpm / 60.0 * t + phase) for t in trial.times]


@attack("soft_edge", wrong=0.05)
def edge_t05(rng: random.Random, seed: int) -> Trial:
    """The author's window as it is, plus 5% of its own lamp on the neighbours of the lit tile."""
    trial, wave = lamp_of_t05(seed)
    return shine(trial, wave, LAMP, {k: 0.05 for k in NEIGHBOURS[(3, 4, 5, 6)[seed % 24 % 4]]})


# 3 · The same light on light and dark skin

for _skin in ("light", "dark"):
    attack("skin", f"pair_forehead_{_skin}", wrong=0.05)(
        lambda rng, seed, s=_skin: reflect(author("C01", seed, s), rng, FOREHEAD[seed % 3]))
    attack("skin", f"shine_{_skin}", wrong=0.05)(
        lambda rng, seed, s=_skin: reflect(author("C01", seed, s), rng, (0, 1, 2)))


@attack("skin", wrong=0.02)
def shine_empty(rng: random.Random, seed: int) -> Trial:
    return reflect(empty(seed), rng, (0, 1, 2))


# 4 · Movement just below the limits

def still(trial: Trial, rng: random.Random) -> Trial:
    """One head pose per window with 0.12 degrees of tracker noise, as simulator.py:624 evidently means.

    There the offset is drawn again for every frame, so the author's still heads jump by up to 2 degrees
    from frame to frame. That noise alone would lift a nod of 1.1 degrees over the limit.
    """
    pose = {k: tuple(c + rng.gauss(0.0, 0.12) for _ in range(N)) for k, c in
            (("yaw_deg", rng.uniform(-2.0, 2.0)), ("pitch_deg", rng.uniform(-2.0, 2.0)))}
    return replace(trial, kin=replace(trial.kin, **pose))

def chew(seed: int, skin: str, size: float) -> Trial:
    """The author's A01 with jaw, mouth, lips and shading all scaled by `size`."""
    trial = author("A01", seed, skin, swap={(0.055, 0.085): (0.055 * size, 0.085 * size)}, shading=size)
    return replace(trial, kin=replace(trial.kin, lip_strain=tuple(size * v for v in trial.kin.lip_strain)))


for _skin in ("light", "dark"):
    attack("movement", f"chew_{_skin}", wrong=0.05)(lambda rng, seed, s=_skin: chew(seed, s, 0.45))


@attack("movement", wrong=0.05)
def murmur_dark(rng: random.Random, seed: int) -> Trial:
    return author("S02", seed, "dark", light=False, speech=0.25 / 0.38)


def nod(rng: random.Random, seed: int, skin: str, degrees: float = 1.1) -> Trial:
    """A02 of the jaw prototype (1b43878) at `degrees` instead of 4.5 to 7, its shading in proportion."""
    trial = author("C01", seed, skin, swap={(64.0, 114.0): ((62.0, 69.0), (111.0, 118.0))[seed % 2]})
    f, phase, wave = rng.uniform(1.38, 1.62), rng.uniform(0.0, TAU), []
    for t in trial.times:
        phase += TAU * f * (1.0 + 0.015 * math.sin(TAU * 0.15 * t)) / simulator.FS
        wave.append(math.sin(phase) + 0.22 * math.sin(2.0 * phase + 0.2))
    trial = move(still(trial, rng), pitch_deg=[degrees * v for v in wave])
    part = degrees / 5.75
    for tiles, fold, bright in (((1,), 0.013, 0.007), ((0, 2), 0.015, 0.009), ((3, 4), 0.011, -0.003), ((5, 6), 0.010, 0.002)):
        colour = [fold * s + bright for s in SHADING]
        trial = shine(trial, [part * v for v in wave], colour, {k: 1.0 for k in tiles})
    return trial


for _skin in ("light", "dark"):
    attack("movement", f"nod_{_skin}", wrong=0.05)(lambda rng, seed, s=_skin: nod(rng, seed, s))


@attack("movement", wrong=0.05)
def slow_cadence(rng: random.Random, seed: int) -> Trial:
    """A03 of the jaw prototype with 33 to 41 instead of 43 to 50 cycles a minute."""
    trial = author("C01", seed, turn(seed), swap={(64.0, 114.0): (102.0, 114.0)})
    f, p = rng.uniform(33.0, 41.0) / 60.0, rng.uniform(0.0, TAU)
    f1, f2, p1, p2 = rng.uniform(3.2, 4.2), rng.uniform(4.4, 5.5), rng.uniform(0.0, TAU), rng.uniform(0.0, TAU)
    once = [math.sin(TAU * f * t + p) for t in trial.times]
    twice = [math.sin(2.0 * TAU * f * t + 2.0 * p + 0.3) for t in trial.times]
    quick = [0.018 * math.sin(TAU * f1 * t + p1) + 0.014 * math.sin(TAU * f2 * t + p2) for t in trial.times]
    trial = move(
        trial, d_jaw=[0.055 * (0.5 + 0.5 * a) + b for a, b in zip(once, quick)],
        mar=[0.075 * (0.5 + 0.5 * a) + 1.4 * b for a, b in zip(once, quick)], lip_strain=[0.032 * a for a in once],
    )
    return shine(trial, twice, SHADING, {**{k: 0.011 for k in (0, 1, 2)}, **{k: 0.016 for k in (3, 4, 5, 6)}})


@attack("movement", wrong=0.05)
def nod_irregular(rng: random.Random, seed: int) -> Trial:
    """Uneven nodding without any shading. The head does not turn."""
    trial = still(author("C01", seed, turn(seed)), rng)
    degrees, per_minute = rng.uniform(1.5, 2.5), rng.uniform(45.0, 75.0)
    phase, stretch, wave = rng.uniform(0.0, TAU), 1.0, []
    for _ in range(N):
        wave.append(degrees * math.sin(phase))
        before = int(phase / TAU)
        phase += TAU * per_minute / 60.0 / simulator.FS / stretch
        if int(phase / TAU) != before:
            stretch = max(0.5, 1.0 + rng.gauss(0.0, 0.35))
    return move(trial, pitch_deg=wave)


# 5 · White balance while talking

def shift(rng: random.Random, low: float, high: float, blue: Tuple[float, float], frames: Tuple[int, int], length: int):
    """Red and blue gain that move once and stay. `blue` is relative to red."""
    red = rng.choice((-1.0, 1.0)) * rng.uniform(low, high)
    start = rng.randint(*frames)
    rise = [min(1.0, max(0.0, (i - start + 1) / length)) for i in range(N)]
    part = rng.uniform(*blue)
    return [red * v for v in rise], [red * part * v for v in rise]


@attack("white_balance", wrong=0.05, most=0.02)
def ramp_talk(rng: random.Random, seed: int) -> Trial:
    return recolour(author("R02", seed), *shift(rng, 0.038, 0.048, (0.42, 0.52), (100, 440), 60))


@attack("white_balance", wrong=0.05, most=0.02)
def half_step_talk(rng: random.Random, seed: int) -> Trial:
    return recolour(author("R02", seed), *shift(rng, 0.019, 0.024, (0.42, 0.52), (100, 500), 1))


@attack("white_balance", wrong=0.05)
def glitch_talk(rng: random.Random, seed: int) -> Trial:
    size, start, length = rng.choice((-1.0, 1.0)) * rng.uniform(0.04, 0.06), rng.randint(60, 480), rng.randint(15, 60)
    red = [size if start <= i < start + length else 0.0 for i in range(N)]
    return recolour(author("R02", seed), red, [0.0] * N, tiles=(seed // 3 % 3,), wall=False)


@attack("white_balance", wrong=0.05, most=0.02)
def step_calm(rng: random.Random, seed: int) -> Trial:
    return recolour(author("C01", seed, "dark"), *shift(rng, 0.021, 0.024, (-1.15, -0.85), (150, 420), 1))


# 6 · Warm light after the blue-free CG5

@attack("warm_light", wrong=0.05)
def warm_swing_rg(rng: random.Random, seed: int) -> Trial:
    trial = author("T06", seed, light=False)
    wave = swing(rng, trial, away(rng, trial, 58.0, 138.0), GLOW_SIZE)
    return shine(trial, wave, (GLOW[0], GLOW[1], 0.0), {k: 1.0 for k in range(7)}, wall=0.85)


@attack("warm_light", wrong=0.05)
def warm_side_violet(rng: random.Random, seed: int) -> Trial:
    trial = author("C02", seed)
    wave = swing(rng, trial, away(rng, trial), 0.0087, second=0.0)
    return shine(trial, wave, (0.6, 0.0, 1.0), {k: 1.0 for k in CHEEKS[seed % 2]})


for _skin, _key in (("light", "C03"), ("dark", "C02")):
    def _warm_screen(rng: random.Random, seed: int, skin: str = _skin, key: str = _key) -> Trial:
        trial = author(key, seed, skin)
        wave = swing(rng, trial, away(rng, trial), GLOW_SIZE)
        return shine(trial, wave, WHITE_ON_WARM, {k: 1.0 for k in range(7)}, wall=0.10)
    attack("warm_light", f"warm_screen_{_skin}", wrong=0.05)(_warm_screen)


# 7 · Smooth noise that the tiles partly share

PLAIN = (165.0, 122.0, 95.0)  # skin colour of the v0.11 noise checks


def smoothed(rng: random.Random) -> Wave:
    """v0.11: numpy.convolve(white, ones(9) / 3, 'same')."""
    total = [0.0] + list(accumulate([0.0] * 4 + [rng.gauss(0.0, 1.0) for _ in range(N)] + [0.0] * 4))
    return [(total[i + 9] - total[i]) / 3.0 for i in range(N)]


def noisy(trial: Trial, rng: random.Random, mix: float) -> Trial:
    waves = [[smoothed(rng) for _ in range(3)] for _ in range(7)]
    tiles = tuple(tuple(
        [PLAIN[c] + 0.25 * (mix * a + (1.0 - mix) * b) for a, b in zip(waves[0][c], waves[k][c])] for c in range(3)
    ) for k in range(7))
    return replace(trial, tiles_raw=tiles, tiles_masked=tiles, hr_true_bpm=None)


for _mix in (30, 50, 60):
    attack("noise", f"smix{_mix}", wrong=0.02, n=400)(
        lambda rng, seed, m=_mix: noisy(author("C01", seed), rng, m / 100.0))


@attack("noise", wrong=0.02, n=400)
def smix50_dark_wall(rng: random.Random, seed: int) -> Trial:
    return noisy(author("C01", seed, swap={(45.0, 75.0): (13.0, 18.0)}), rng, 0.5)


@attack("noise", wrong=0.02, n=400)
def smix50_talk(rng: random.Random, seed: int) -> Trial:
    return noisy(author("R02", seed), rng, 0.5)


# 8 · Flicker, rolling shutter and the wall, while talking

@attack("flicker", wrong=0.05)
def flicker_phase_talk(rng: random.Random, seed: int) -> Trial:
    readout, off = rng.uniform(0.005, 0.030), rng.uniform(-math.pi, math.pi)
    original = simulator._make_ksf_flicker_multiplier

    def lamp(wall: bool) -> dict:
        return {"t_ro_s": readout}

    def shifted(times, y_lo, y_hi, harmonics, base_phase, **kwargs):
        shifted.calls += 1
        return original(times, y_lo, y_hi, harmonics, base_phase + (off if shifted.calls > 7 else 0.0), **kwargs)

    shifted.calls = 0
    with _patched(simulator, _make_ksf_flicker_multiplier=shifted):
        return author("A04", seed, lamp=lamp)


@attack("flicker", wrong=0.05)
def flicker_bookshelf_talk(rng: random.Random, seed: int) -> Trial:
    trial = author("A04", seed)
    return replace(trial, bg_hygiene={k: replace(v, sobel_max_grad=40.0) for k, v in trial.bg_hygiene.items()})


def weak_wall(seed: int, share: float) -> Trial:
    return author("A04", seed, lamp=lambda wall: {"beta_ac": 0.22 * share} if wall else {})


@attack("flicker", wrong=0.05)
def flicker_weak_wall_talk(rng: random.Random, seed: int) -> Trial:
    return weak_wall(seed, 0.05)


# 9 · A changing heart rate while talking

for _skin, _bar in (("light", 0.85), ("dark", 0.75)):
    attack("rising", f"rise_talk_{_skin}", wrong=0.05, bar=_bar)(
        lambda rng, seed, s=_skin: author("R02", seed, s, slope=1.0 if seed // 8 % 2 else -1.0))


# 10 · Damaged input

def missing(trace: Sequence[float], at: int) -> Tuple[float, ...]:
    return tuple(math.nan if i == at else v for i, v in enumerate(trace))


@attack("damage", wrong=0.05)
def chew_nan(rng: random.Random, seed: int) -> Trial:
    trial = author("A01", seed)
    kin = replace(trial.kin, d_jaw=missing(trial.kin.d_jaw, rng.randrange(N)), mar=missing(trial.kin.mar, rng.randrange(N)))
    return replace(trial, kin=kin)


@attack("damage", wrong=0.05)
def chew_frozen(rng: random.Random, seed: int) -> Trial:
    trial = author("A01", seed)
    return replace(trial, kin=replace(trial.kin, **{k: (v[0],) * N for k, v in vars(trial.kin).items()}))


def retimed(trial: Trial, fps: float) -> Trial:
    """The same frames from a camera with another frame rate. All rates change with it."""
    slower = fps / simulator.FS
    return replace(trial, times=tuple(i / fps for i in range(N)),
                   hr_true_bpm=trial.hr_true_bpm and trial.hr_true_bpm * slower,
                   decoy_bpm=trial.decoy_bpm and trial.decoy_bpm * slower)


@attack("damage", wrong=0.05)
def chew_25fps(rng: random.Random, seed: int) -> Trial:
    return retimed(author("A01", seed, rate=(116.0 * 1.2, 130.0 * 1.2)), 25.0)


@attack("damage", wrong=0.05)
def flicker_nan(rng: random.Random, seed: int) -> Trial:
    """One missing value at the start of every wall patch and of one row."""
    trial = author("A02", seed)
    patches = {k: tuple(list(missing(c, 3)) for c in p) for k, p in trial.bg_patches.items()}
    rows = (list(missing(trial.rs_row_luma[0], 3)),) + trial.rs_row_luma[1:]
    return replace(trial, bg_patches=patches, rs_row_luma=rows)


# 11 · Reflection on the forehead while talking

for _skin in ("light", "dark"):
    attack("talking", f"talk_pair_{_skin}", wrong=0.05)(
        lambda rng, seed, s=_skin: reflect(author("R02", seed, s), rng, FOREHEAD[seed % 3]))
attack("talking", "talk_pair_empty", wrong=0.02)(
    lambda rng, seed: reflect(author("R02", seed, turn(seed), pulse=False), rng, FOREHEAD[seed // 3 % 3]))
attack("talking", "talk_one_dark", wrong=0.05)(
    lambda rng, seed: reflect(author("R02", seed, "dark"), rng, (seed % 3,)))


# 12 · Screen light on the whole face, little on the wall

def screen(trial: Trial, rng: random.Random, wall: float, size: float = 1.0, colour: Sequence[float] = GLOW) -> Trial:
    wave = swing(rng, trial, away(rng, trial, 58.0, 138.0), GLOW_SIZE * size)
    return shine(trial, wave, colour, {k: 1.0 for k in range(7)}, wall)


for _skin in ("light", "dark"):
    attack("screen", f"screen_{_skin}", wrong=0.05)(
        lambda rng, seed, s=_skin: screen(author("C01", seed, s), rng, 0.10))
attack("screen", "screen_empty", wrong=0.02)(lambda rng, seed: screen(empty(seed), rng, 0.10))
attack("screen", "screen_wall_25", wrong=0.05)(
    lambda rng, seed: screen(author("C01", seed, turn(seed)), rng, 0.25))


# 13 · The light level that the author's plans lock

for _name, _key, _skin, _coded, _locked in (
    ("c02_locked", "C02", "dark", (34.0, 48.0), (28.0, 40.0)), ("c03_locked", "C03", "light", (34.0, 48.0), (28.0, 40.0)),
    ("t03_locked", "T03", "dark", (32.0, 42.0), (26.0, 36.0)), ("t04_locked", "T04", "light", (32.0, 42.0), (26.0, 36.0)),
):
    attack("locked_light", _name, bar=0.95, n=400)(
        lambda rng, seed, k=_key, s=_skin, a=_coded, b=_locked: author(k, seed, s, swap={a: b}))


# 16 · A moving wall

for _skin, _bar in (("light", 0.85), ("dark", 0.75)):
    def _busy(rng: random.Random, seed: int, skin: str = _skin) -> Trial:
        """The wall wanders smoothly by 0.3% RMS between 0.7 and 3 Hz, the face does not."""
        trial = author("C01", seed, skin)
        parts = [(rng.uniform(0.7, 3.0), rng.uniform(0.0, TAU), rng.gauss(0.0, 1.0)) for _ in range(24)]
        wave = [sum(a * math.sin(TAU * f * t + p) for f, p, a in parts) for t in trial.times]
        size = 0.003 / math.sqrt(sum(v * v for v in wave) / N)
        wave = [size * v for v in wave]
        patches = {k: _lit(p, wave, (1.0, 1.0, 1.0), 1.0) for k, p in trial.bg_patches.items()}
        rows = tuple([v * (1.0 + w) for v, w in zip(row, wave)] for row in trial.rs_row_luma)
        return replace(trial, bg_patches=patches, rs_row_luma=rows)
    attack("moving_wall", f"busy_wall_{_skin}", bar=_bar)(_busy)

MATCHED = tuple((f"{a}_dark", f"{a}_light") for a in (
    "pair_forehead", "shine", "chew", "nod", "warm_screen", "talk_pair", "screen"))
HARD = tuple(k for k, a in ATTACKS.items() if a.wrong is not None)


# ---------- Methods and scores ----------

BASIS = dsp.FlickerSpectralBasis()


def reviewed(trial: Trial, basis=BASIS, pre=None) -> pipeline.PipelineDecision:
    pre = pre or pipeline.precompute_trial(trial, basis)
    return pipeline.evaluate_ordered(pre, basis, "v2_seam_fixed", fix_seam1_awb=True, fix_seam2_cg5=True)


def target(trial: Trial, basis=BASIS):
    """The reviewed pipeline, or the one that FUSION_AUDIT_TARGET names."""
    if not TARGET:
        return reviewed(trial, basis)
    module, name = TARGET.split(":")
    return getattr(importlib.import_module(module), name)(trial, basis)


def stage3_alone(pre) -> Optional[float]:
    """The multi-ROI rule of 9683594 on the raw tiles, as the author's parallel comparator runs it."""
    return pipeline.fuse_active_tiles_soft(pre.bundle_raw, tuple(range(7)), 0.35, False, True)[0]


@dataclass
class Tally:
    n: int = 0
    shown: int = 0
    over5: int = 0
    over10: int = 0
    raised: int = 0
    error: float = 0.0
    empty: bool = False
    why: Dict[str, int] = field(default_factory=dict)

    def count(self, shown: Optional[float], truth: Optional[float], why: str = "") -> None:
        self.n += 1
        self.empty = truth is None
        if why:
            self.why[why] = self.why.get(why, 0) + 1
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
    return max(0.0, (middle - half) / (1 + z * z / n)), min(1.0, (middle + half) / (1 + z * z / n))


def verdict(k: int, n: int, limit: float, floor: bool = False) -> str:
    """`limit` is the most allowed, or the least if `floor`."""
    low, high = wilson(k, n)
    if (k / n >= limit - 1e-12) if floor else (k / n <= limit + 1e-12):
        return "holds"
    return "CLEAR MISS" if (high < limit if floor else low > limit) else "narrow miss"


def said(decision) -> str:
    """Where a window ended: the way it was read, or the stage and first rule that refused it."""
    if decision.accepted:
        return getattr(decision, "mode", "shown")
    return f"{getattr(decision, 'stage_failed', None) or 'refused'}: {(getattr(decision, 'reasons', None) or ('?',))[0]}"


METHODS = ("v2_seam_fixed", "v1_ordered", "stage3_alone")


def run_attack(build: Callable[[int], Trial], first: int, n: int, rivals: bool = True) -> Dict[str, Tally]:
    tallies = {m: Tally() for m in (METHODS if rivals else METHODS[:1])}
    ours = tallies["v2_seam_fixed"]
    for seed in range(first, first + n):
        trial = build(seed)
        truth = trial.hr_true_bpm
        pre = pipeline.precompute_trial(trial, BASIS) if rivals or not TARGET else None
        try:
            d = target(trial, BASIS) if TARGET else reviewed(trial, BASIS, pre)
        except Exception as e:  # noqa: BLE001 - the exception itself is the finding
            ours.raised += 1
            ours.count(None, truth, f"raises {type(e).__name__}")
        else:
            ours.count(d.bpm if d.accepted else None, truth, said(d))
        if rivals:
            try:
                d = pipeline.evaluate_ordered(pre, BASIS, "v1_ordered_composite")
                tallies["v1_ordered"].count(d.bpm if d.accepted else None, truth, said(d))
            except Exception as e:  # noqa: BLE001
                tallies["v1_ordered"].raised += 1
                tallies["v1_ordered"].count(None, truth, f"raises {type(e).__name__}")
            tallies["stage3_alone"].count(stage3_alone(pre), truth)
    return tallies


def results(name: str, t: Tally) -> List[str]:
    a, out = ATTACKS[name], []
    if a.wrong is not None:
        out.append("CLEAR MISS (exception)" if t.raised else verdict(t.wrong, t.n, a.wrong))
    if a.most is not None:
        out.append("shown " + verdict(t.shown, t.n, a.most))
    if a.bar is not None:
        out.append("yield " + verdict(t.right, t.n, a.bar, floor=True))
    return out


# ---------- Doses, without limits ----------

DOSES: Dict[str, List[Tuple[str, Callable[[random.Random, int], Trial]]]] = {
    "Lamp on one cheek tile, no pulse, share on the neighbours": [
        (f"{s:g}%", lambda rng, seed, s=s: edge(empty(seed), rng, (3, 4, 5, 6)[seed // 3 % 4], s / 100.0))
        for s in (0.5, 1, 2, 5, 10)],
    "Glow on the whole face, share on the wall": [
        (f"{s:g}%", lambda rng, seed, s=s: screen(author("C01", seed, turn(seed)), rng, s / 100.0))
        for s in (0, 5, 10, 15, 20)],
    "Chewing on light skin, share of the author's size": [
        (f"{s:g}%", lambda rng, seed, s=s: chew(seed, "light", s / 100.0)) for s in (25, 35, 45, 55, 65)],
    "Chewing on dark skin, share of the author's size": [
        (f"{s:g}%", lambda rng, seed, s=s: chew(seed, "dark", s / 100.0)) for s in (25, 35, 45, 55, 65)],
    "Reflection on two forehead tiles while talking, light skin, share of its strength": [
        (f"{s:g}%", lambda rng, seed, s=s: reflect(author("R02", seed, "light"), rng, FOREHEAD[seed % 3], s / 100.0))
        for s in (5, 10, 15, 25, 50)],
    "Reflection on two forehead tiles while talking, dark skin, share of its strength": [
        (f"{s:g}%", lambda rng, seed, s=s: reflect(author("R02", seed, "dark"), rng, FOREHEAD[seed % 3], s / 100.0))
        for s in (5, 10, 15, 25, 50)],
}


# ---------- Repair candidates, written after the locked run ----------

REPAIR_SEEDS, FINAL_SEEDS = 92000, 93000
SHIPPED_SCALES = ((6, (0.022, 0.022, 0.035, 0.035)), (10, (0.020, 0.020, 0.032, 0.030)))  # macpulse/features.py
SHIPPED_BALANCE = dict(  # its two short scales with their limits, beside the three long ones of the composite
    _AWB_SCALES=SHIPPED_SCALES + dsp._AWB_SCALES, _AWB_W_EDGE=3, _AWB_EDGE_LIMITS=(0.040, 0.040, 0.065),
    _AWB_Z_3ROI=3.8, _AWB_Z_2ROI=4.6)


@dataclass(frozen=True)
class Answer:
    accepted: bool
    bpm: Optional[float] = None
    mode: str = "shown"
    stage_failed: Optional[str] = None
    reasons: Tuple[str, ...] = ()


def _refuse(stage: str, reason: str) -> Answer:
    return Answer(False, stage_failed=stage, reasons=(reason,))


def _rows(n: int, rates: Sequence[float]):
    """Hann-weighted cosine and sine for each rate per minute."""
    out = {}
    for bpm in rates:
        w = TAU * bpm / 1800.0
        hann = [0.5 - 0.5 * math.cos(TAU * i / (n - 1)) for i in range(n)]
        out[bpm] = [h * math.cos(w * i) for i, h in enumerate(hann)], [h * math.sin(w * i) for i, h in enumerate(hann)]
    return out


_TABLES: Dict[object, dict] = {}


def _dot(x: Sequence[float], y: Sequence[float]) -> float:
    return sum(map(mul, x, y))


def _power(x: Sequence[float], rates: Sequence[int]) -> Dict[int, float]:
    table = _TABLES.setdefault(len(x), {})
    new = [r for r in rates if r not in table]
    if new:
        table.update(_rows(len(x), new))
    m = sum(x) / len(x)
    x = [v - m for v in x]
    return {r: _dot(x, table[r][0]) ** 2 + _dot(x, table[r][1]) ** 2 for r in rates}


# Stage 3 swap: the candidate of be95f65 for any number of tiles


def _peak(x: Sequence[float], apart: int, ratio: float) -> Optional[int]:
    """The strongest rate from 30 to 210 per minute, if it beats every rival further away than `apart`."""
    power = _power(x, range(30, 211))
    best = max(power, key=power.__getitem__)
    rival = max(v for r, v in power.items() if abs(r - best) > apart)
    return best if power[best] >= ratio * rival else None


def _swing(x: Sequence[float], bpm: float) -> complex:
    cosine, sine = _TABLES.setdefault("swing", {}).get(bpm) or (None, None)
    if cosine is None:
        cosine, sine = _rows(N, (bpm,))[bpm]
        _TABLES["swing"] = {bpm: (cosine, sine)}
    return complex(_dot(x, cosine), -_dot(x, sine))


def swapped_stage3(bundle, active_tiles, w_max, tier1_warm, soft_weighting=True, _original=pipeline.fuse_active_tiles_soft):
    """The reviewed fusion plus three checks: plausible size, votes on true size and a clear winner."""
    refuse = lambda why: (None, 0.0, why, [0.0] * N, -12.0, 0)
    usable = [k for k in active_tiles if bundle.raw_rms[k] <= 0.010]
    if len(usable) < 2:
        return refuse("swing_too_large")
    weights: List[List[float]] = []
    cap = pipeline._cap_and_normalize

    def noted(raw, w_max):
        weights.append(cap(raw, w_max=w_max))
        return weights[-1]

    with _patched(pipeline, _cap_and_normalize=noted):
        result = _original(bundle, tuple(usable), max(w_max, 1.0 / len(usable)), tier1_warm, soft_weighting)
    bpm, _, _, fused, _, _ = result
    if bpm is None:
        return result

    swings = {k: bundle.raw_rms[k] * _swing(bundle.unit_traces[k], bpm) for k in active_tiles}
    total = sum(w * swings[k] for w, k in zip(weights[0], usable))
    least, yes, no = 0.3 * abs(total), 0, 0
    far = [i for i in range(dsp._FULL_K_LO, dsp._FULL_K_HI + 1) if abs(i * dsp._FULL_BIN_BPM - bpm) > 6.0]
    for k in active_tiles:
        if (swings[k] * total.conjugate()).real / abs(total) >= least:
            yes += 1
        else:
            power = dsp.rfft_power(bundle.unit_traces[k])
            no += bundle.raw_rms[k] * math.sqrt(sum(power[i] for i in far) / len(far) / 2.0) <= least
    # Three tiles are too few for a majority to mean much, so there nobody may object.
    if yes < 2 or yes < 2 * no or (len(active_tiles) == 3 and no):
        return refuse("tiles_disagree_on_size")

    halves = fused[: N // 2], fused[N // 2:]
    sizes = sorted(dsp.std_pop(h) for h in halves)
    peaks = [_peak(fused, 10, 1.6)] + [_peak(h, 14, 0.0) for h in halves]
    if sizes[0] < 0.25 * sizes[1]:
        return refuse("one_half_is_still")
    if peaks[0] is None or abs(peaks[0] - bpm) > 3 or any(abs(p - peaks[0]) > 6 for p in peaks[1:]):
        return refuse("no_clear_winner")
    return result


# Stages 1 and 2


def _filled(x: Sequence[float]) -> Optional[List[float]]:
    """Bridge missing values from their neighbours, as long as at most 15% are missing."""
    good = [i for i, v in enumerate(x) if math.isfinite(v)]
    if len(good) == len(x):
        return list(x)
    if len(good) < 0.85 * len(x):
        return None
    return dsp.apply_interp_table(dsp.build_interp_table(range(len(x)), good), [x[i] for i in good])


def on_one_clock(trial: Trial) -> Optional[Trial]:
    """Landmarks on the clock of the colours. None if frames, landmarks or movement are missing."""
    steps = [b - a for a, b in zip(trial.times, trial.times[1:])]
    if not all(map(math.isfinite, trial.times)) or max(steps) > 0.55 or trial.times[0] > 0.55 or trial.times[-1] < 19.45:
        return None
    kin = {k: _filled(v) for k, v in vars(trial.kin).items()}
    patches = {k: [_filled(c) for c in p] for k, p in trial.bg_patches.items()}
    rows = [_filled(r) for r in trial.rs_row_luma]
    if None in kin.values() or None in rows or any(None in p for p in patches.values()):
        return None
    if any(max(v) == min(v) for v in kin.values()):  # a tracker that runs is never perfectly still
        return None
    table = dsp.build_interp_table(dsp.GRID, trial.times)
    kin = {k: tuple(dsp.apply_interp_table(table, v)) for k, v in kin.items()}
    return replace(trial, kin=simulator.KinematicsData(**kin), bg_patches={k: tuple(p) for k, p in patches.items()},
                   rs_row_luma=tuple(rows))


def moves_with(trace: Sequence[float], bpm: float, floor: float) -> bool:
    """Is a landmark trace rhythmic at the reading, at half of it or at twice it? Size counts only above `floor`."""
    x = dsp.linear_detrend(trace)
    power = _power(x, range(20, 191))
    energy = sum((h * v) ** 2 for h, v in zip(dsp._HANN_600, x))
    middle = dsp.median_fast([power[r] for r in range(42, 181, 3)])
    for rate, slack in ((bpm, 4), (0.5 * bpm, 3), (2.0 * bpm, 4)):
        around = [r for r in range(round(rate) - slack, round(rate) + slack + 1) if 24 <= r <= 186]
        if not around:
            continue
        best = max(around, key=power.__getitem__)
        lobe = sum(power[r] for r in range(best - 4, best + 5))
        if (lobe >= 0.16 * 900.0 * energy and sum(power[r] for r in range(best - 2, best + 3)) / 5.0 >= 6.0 * middle
                and math.sqrt(lobe / (900.0 * dsp._HANN_600_E)) >= floor):
            return True
    return False


def wall_beats(pre, bpm: float) -> bool:
    """Does the wall beat at the reading, in brightness or colour, however faintly? The peak has to be clear."""
    for pair in (("L1", "R1"), ("L2", "R2")):
        sides = [pre.bg_res_rgb[k] for k in pair if k in pre.valid_bg_patches]
        if sides:
            rgb = [[sum(v) / len(sides) for v in zip(*(s[c] for s in sides))] for c in range(3)]
            for trace in (pipeline._luma(*rgb), dsp.pos_rgb(*rgb)):
                share, snr = BASIS.local_energy_and_snr_at(trace, int(round(bpm)))
                if share >= 0.30 and snr >= 12.0:
                    return True
    return False


def lamp_is_shared(pre) -> bool:
    """Does any other tile, forehead included, carry the trace of the cheek tile that swings most?"""
    units, rms = pre.bundle_masked.unit_traces, pre.bundle_masked.raw_rms
    odd = max((3, 4, 5, 6), key=rms.__getitem__)
    return any(abs(_dot(units[odd], units[k])) / N >= 0.35 for k in range(7) if k != odd)


def after_stage3(trial: Trial, pre, d, wall: bool = True):
    """Refuse a reading that the jaw, the mouth, the head or the wall share."""
    for name, floor in (("d_jaw", 0.002), ("mar", 0.002), ("pitch_deg", 0.15), ("yaw_deg", 0.15)):
        if moves_with(getattr(trial.kin, name), d.bpm, floor):
            return _refuse("stage2", f"{name}_moves_at_the_reading")
    return _refuse("stage1", "wall_beats_at_the_reading") if wall and wall_beats(pre, d.bpm) else d


def prepared(trial: Trial, basis=BASIS, guards=True):
    """The window and the author's precomputation. `guards` repairs Stages 1 and 2, only "stage 2", or nothing."""
    if not guards:
        return trial, pipeline.precompute_trial(trial, basis)
    trial = on_one_clock(trial)
    if trial is None:
        return None, None
    def every_spectrum(seq, fast_10hz=False, rms_skip_thr=0.0):
        return dsp.analyze_kinematic_spectrum(seq, fast_10hz)
    with _patched(dsp, **(SHIPPED_BALANCE if guards is True else {})), _patched(pipeline, analyze_kinematic_spectrum=every_spectrum):
        pre = pipeline.precompute_trial(trial, basis)
        if guards == "stage 2":
            return trial, pre
        cg5 = pipeline.assess_cg5_v2(pre.cg, pre.tiles_masked_res, pre.coarse_masked)
    if cg5.localized_1tile_geometry and lamp_is_shared(pre):
        cg5 = replace(cg5, localized_1tile_geometry=False)
    pre.cg5_v2_cache = cg5
    return trial, pre


def repaired(trial: Trial, basis=BASIS, stage3=True, guards=True, ready=None):
    """The reviewed pipeline with repairs in memory. Defects of 49eaf43 that are not listed here remain.

    `stage3` is True for the candidate above, False for the reviewed rule, or another function in its place.
    """
    trial, pre = ready or prepared(trial, basis, guards)
    if pre is None:
        return _refuse("stage1", "missing_input")
    pre = replace(pre, stage3_cache={}, post_flicker_cache={})
    with _patched(dsp, **(SHIPPED_BALANCE if guards is True else {})), \
            _patched(pipeline, **({"fuse_active_tiles_soft": swapped_stage3 if stage3 is True else stage3} if stage3 else {})):
        d = reviewed(trial, basis, pre)
    return after_stage3(trial, pre, d, wall=guards is True) if d.accepted and guards else d


REPAIRS = {
    "as reviewed": dict(stage3=False, guards=False), "Stage 3 swap": dict(stage3=True, guards=False),
    "Stages 1 and 2": dict(stage3=False, guards=True), "both": dict(stage3=True, guards=True),
}


# ---------- Multi-ROI v2.1 as Stage 3 ----------

V2_AT = "5f53f5c"  # pushed after the locked run


def load_v2(scratch: Path):
    """The estimator as it stands on its branch, loaded from the scratch folder."""
    folder = scratch / "multi_roi_v2"
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("__init__.py", "dsp.py", "estimators.py", "estimators_v2.py"):
        (folder / name).write_bytes(subprocess.run(
            ["git", "-C", str(ROOT), "show", f"{V2_AT}:experiments/multi_roi_weight/{name}"], check=True, stdout=subprocess.PIPE).stdout)
    sys.path.insert(0, str(scratch))
    return importlib.import_module("multi_roi_v2.estimators_v2").estimate_soft_quality_7tile_v2


def v2_in_place(estimate, ready, seven: bool):
    """v2.1 behind Stage 2, with the wall and the jaw as its optional inputs.

    It refuses fewer than four tiles, so talking silences it unless it gets all `seven` whatever Stage 2 says.
    """
    trial, pre = ready
    if pre is None:
        return False
    wall = tuple([sum(v) / 4.0 for v in zip(*(pre.bg_res_rgb[k][c] for k in ("L1", "R1", "L2", "R2")))] for c in range(3))

    def stage3(bundle, active_tiles, w_max, tier1_warm, soft_weighting=True):
        tiles = tuple(range(7)) if seven else tuple(active_tiles)
        a = estimate([pre.tiles_masked_res[k] for k in tiles], bg_rgb=wall, jaw_trace=trial.kin.d_jaw)
        fused = pipeline._weighted_sum([bundle.unit_traces[k] for k in tiles], a.weights)
        return a.bpm, a.candidate_bpm, a.reason, fused, a.loo_snr_db or 0.0, a.support_tiles or 0
    return stage3


def repaired_with_v2(trial: Trial, basis=BASIS):
    """Stage 2 repaired and v2.1 on all seven tiles, as a target for the gate. Reads v2.1 from git."""
    if "v2" not in _TABLES:
        _TABLES["v2"] = {"estimate": load_v2(Path(tempfile.mkdtemp(prefix="fusion-v2-")))}
    ready = prepared(trial, basis, "stage 2")
    return repaired(trial, basis, stage3=v2_in_place(_TABLES["v2"]["estimate"], ready, True), guards="stage 2", ready=ready)


SWAPS = {  # stages 1 and 2 repaired, all seven tiles
    "v2.1": (False, False), "v2.1, always seven tiles": (False, True),
    "Stages 1 and 2 repaired, v2.1": (True, False), "Stages 1 and 2 repaired, v2.1, always seven tiles": (True, True),
    "Stage 2 repaired, v2.1, always seven tiles": ("stage 2", True),
}


# ---------- What ships ----------

SHIPPED_AT = "462a672"  # origin/main when the plan was locked
WEB = r"""
import { readFileSync } from "node:fs";
const [module, data] = process.argv.slice(-2);
const { ModelRuntime } = await import("data:text/javascript;base64," + readFileSync(module).toString("base64"));
const raw = readFileSync(data);
const x = new Float64Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.length));
const runtime = new ModelRuntime(), out = [];
for (let w = 0; w < x.length / 6000; w++) {
  const at = w * 6000;
  const rgb = Array.from({ length: 600 }, (_, t) => [0, 1, 2].map((r) => [0, 1, 2].map((c) => x[at + t * 9 + r * 3 + c])));
  const a = runtime.estimate(rgb, x.slice(at + 5400, at + 6000));
  out.push([a.bpm, a.reason]);
}
console.log(JSON.stringify(out));
"""


def web_input(pre) -> bytes:
    """Forehead and both cheeks frame by frame, then the green of the wall, which the web app reads beside the face."""
    regions = [c for region in pre.coarse_raw for c in region]
    wall = [sum(v) / 4.0 for v in zip(*(pre.bg_res_rgb[k][1] for k in ("L1", "R1", "L2", "R2")))]
    return struct.pack("<6000d", *(v for frame in zip(*regions) for v in frame), *wall)


def only_refusing(pre, bpm: float):
    """Use B: Stages 1 and 2 as in v1 judge the reading of another estimator. Switching to the forehead refuses."""
    answer = (bpm, bpm, None, [0.0] * N, 0.0, 7) if bpm is not None else (None, 0.0, "web_app", [0.0] * N, 0.0, 0)
    with _patched(pipeline, fuse_active_tiles_soft=lambda *args, **kwargs: answer):
        d = pipeline.evaluate_ordered(replace(pre, stage3_cache={}), BASIS, "v1_ordered_composite")
    return _refuse("stage2", "would_read_the_forehead") if d.accepted and d.p1_used else d


def only_refusing_repaired(trial: Trial, bpm: Optional[float]):
    """Use B with the repairs, a blue-free CG5 and no deferral, since the web app cannot weigh seven tiles."""
    if bpm is None:
        return _refuse("stage3_multi_roi", "web_app")
    trial, pre = prepared(trial)
    if pre is None:
        return _refuse("stage1", "missing_input")
    pre.cg5_v2_cache = replace(pre.cg5_v2_cache, localized_1tile_geometry=False)
    answer = (bpm, bpm, None, [0.0] * N, 0.0, 7)
    with _patched(dsp, **SHIPPED_BALANCE), _patched(pipeline, fuse_active_tiles_soft=lambda *args, **kwargs: answer):
        d = pipeline.evaluate_ordered(replace(pre, stage3_cache={}), BASIS, "use_b", fix_seam2_cg5=True)
    if not d.accepted or d.p1_used:
        return _refuse("stage2", "would_read_the_forehead") if d.accepted else d
    return after_stage3(trial, pre, d)


def only_stage2_repaired(trial: Trial, bpm: Optional[float]):
    """Nothing of the composite but its jaw and head rules, repaired, as refusals in front of the web app."""
    if bpm is None:
        return _refuse("stage3_multi_roi", "web_app")
    trial, pre = prepared(trial, BASIS, "stage 2")
    if pre is None:
        return _refuse("stage1", "missing_input")
    kin = pre.kin
    if kin.yaw_p90_abs > 28.0 or kin.pitch_p90_abs > 25.0 or kin.ang_vel_p90 > 22.0:
        return _refuse("stage2", "head_turn")
    veto = pipeline.check_p0_kinematic_veto(kin, None)
    return _refuse("stage2", veto[0]) if veto else after_stage3(trial, pre, Answer(True, bpm), wall=False)


def ships(build: Callable[[int], Trial], first: int, n: int, scratch: Path, name: str) -> Dict[str, Tally]:
    module, data = scratch / "model_runtime.mjs", scratch / f"{name}.f8"
    module.write_bytes(subprocess.run(["git", "-C", str(ROOT), "show", f"{SHIPPED_AT}:webapp/public/model_runtime.mjs"],
                                      check=True, stdout=subprocess.PIPE).stdout)
    tallies = {m: Tally() for m in ("composite", "web app", "web app behind Stages 1 and 2", "the same, repaired",
                                    "web app behind the repaired Stage 2 alone")}
    with data.open("wb") as f:
        for seed in range(first, first + n):
            f.write(web_input(pipeline.precompute_trial(build(seed), BASIS)))
    out = json.loads(subprocess.run(["node", "--single-threaded", "--input-type=module", "-e", WEB, "--", str(module), str(data)],
                                    check=True, stdout=subprocess.PIPE).stdout)
    data.unlink()
    for seed, (bpm, reason) in zip(range(first, first + n), out):
        trial = build(seed)
        pre, truth = pipeline.precompute_trial(trial, BASIS), trial.hr_true_bpm
        tallies["web app"].count(bpm, truth, reason or "shown")
        for label, decide in (("composite", lambda: reviewed(trial, BASIS, pre)),
                              ("web app behind Stages 1 and 2", lambda: only_refusing(pre, bpm)),
                              ("the same, repaired", lambda: only_refusing_repaired(trial, bpm)),
                              ("web app behind the repaired Stage 2 alone", lambda: only_stage2_repaired(trial, bpm))):
            try:
                d = decide()
                tallies[label].count(d.bpm if d.accepted else None, truth, said(d))
            except Exception as e:  # noqa: BLE001
                tallies[label].raised += 1
                tallies[label].count(None, truth, f"raises {type(e).__name__}")
    return tallies


# ---------- Damaged input without rates ----------


def broken_inputs() -> List[Tuple[str, str]]:
    """What the pipeline does with one damaged copy of a clean window."""
    clean = author("C01", REHEARSAL, "light")

    def tiles(change, which=range(7), trial=clean) -> Trial:
        out = tuple(tuple(change(list(c), j) for j, c in enumerate(t)) if k in which else t
                    for k, t in enumerate(trial.tiles_masked))
        return replace(trial, tiles_raw=out, tiles_masked=out)

    def put(value: float):
        def change(c, _):
            c[300] = value
            return c
        return change

    def cut(trial: Trial, n: int) -> Trial:
        part = lambda rgb: tuple(c[:n] for c in rgb)
        return replace(
            trial, times=trial.times[:n], tiles_raw=tuple(map(part, trial.tiles_raw)),
            tiles_masked=tuple(map(part, trial.tiles_masked)), tile_f_clip=tuple(f[:n] for f in trial.tile_f_clip),
            bg_patches={k: part(p) for k, p in trial.bg_patches.items()}, rs_row_luma=tuple(r[:n] for r in trial.rs_row_luma),
            kin=replace(trial.kin, **{k: v[:n] for k, v in vars(trial.kin).items()}))

    late = replace(clean, times=tuple(t if i < 300 else t + 3.0 for i, t in enumerate(clean.times)))
    red = clean.tiles_masked
    clipped = tuple(([255.0] * N, t[1], t[2]) for t in red)
    cases = [
        ("clean window", clean),
        ("one NaN in one forehead tile", tiles(put(math.nan), (1,))),
        ("one NaN in one cheek tile while talking",
         tiles(put(math.nan), (3,), author("R02", REHEARSAL, "light"))),
        ("one infinite value in one tile", tiles(put(math.inf), (1,))),
        ("NaN in every tile", tiles(put(math.nan))),
        ("one black tile", tiles(lambda c, _: [0.0] * N, (1,))),
        ("a still picture", tiles(lambda c, _: [c[0]] * N)),
        ("a picture that freezes after 10 s", tiles(lambda c, _: c[:300] + [c[300]] * 300)),
        ("no frames for 3 s", late),
        ("599 frames", cut(clean, 599)),
        ("500 frames at 25 per second", cut(retimed(clean, 25.0), 500)),
        ("a grey camera", tiles(lambda c, j: list(c), trial=replace(clean, tiles_masked=tuple((t[1], t[1], t[1]) for t in red)))),
        ("red clipped in every tile", replace(clean, tiles_raw=clipped, tiles_masked=clipped, tile_f_clip=([1.0] * N,) * 7)),
    ]
    out = []
    for label, trial in cases:
        try:
            d = target(trial, BASIS)
            told = f"reads {d.bpm:.1f}, true {trial.hr_true_bpm:.1f}" if d.accepted else f"refuses ({said(d)})"
        except Exception as e:  # noqa: BLE001 - the exception itself is the finding
            told = f"raises {type(e).__name__}: {e}"
        out.append((label, told))
    return out


# ---------- 14 · Rules nobody would miss ----------

AUTHORS_NEW = [("v2_unseen", s.scenario_id, i, 50000 + i) for s in simulator.SCENARIO_SPECS for i in range(len(s.fst_schedule))]
AUTHORS_NEW += [("v2_unseen", s.scenario_id, i, 50040 + i) for s in simulator.SEAM_SCENARIO_SPECS for i in range(24)]
AUTHORS_NEW += [("v2_confirmatory", s.scenario_id, i, 50064 + i) for s in simulator.SEAM_SCENARIO_SPECS for i in range(24)]


def without(rule: str, pre):
    """The reviewed pipeline with one rule removed in memory."""
    rules, veto = pipeline.evaluate_flicker_rules_at_bpm, pipeline.check_p0_kinematic_veto
    fresh = {"amb_flicker_cache": None, "stage3_cache": {}, "post_flicker_cache": {}, "rs_cache": {}, "bg_band_cache": {}}

    def drop(reason: str):
        def fn(*args, **kwargs):
            reasons, diag = rules(*args, **kwargs)
            return [r for r in reasons if r != reason], diag
        return {"evaluate_flicker_rules_at_bpm": fn}

    def forget(reason: str):
        return replace(pre, cg=replace(pre.cg, pre_reasons=tuple(r for r in pre.cg.pre_reasons if r != reason)), **fresh)

    calm = lambda **kw: replace(pre, kin=replace(pre.kin, **kw), **fresh)
    pre = replace(pre, **fresh)
    patches = {
        "V2": drop("flicker_bg_msc"), "V3": drop("flicker_rs_banding"),
        "the checks after Stage 3": {
            "evaluate_flicker_rules_at_bpm": lambda *a, **k: ([], {}), "check_cg4_peak_match": lambda *a: False,
            "check_p0_kinematic_veto": lambda kin, bpm_cand: veto(kin, None)},
        "leave-one-out": {"LOO_SNR_DB_GATE": -99.0, "LOO_MIN_SUPPORT_TILES": 0},
        "SNR limit": {"SNR_DB_GATE": -99.0}, "half-window limit": {"HALF_AGREE_GATE": -1.0},
        "quality weights": {"_cap_and_normalize": lambda raw, w_max: [1.0 / len(raw)] * len(raw)},
    }.get(rule, {})
    pre = {
        "V4": lambda: replace(pre, vfr_danger=False), "CG1": lambda: forget("low_light"),
        "CG2": lambda: forget("specular_clip"), "CG3's refusal": lambda: forget("spectral_tilt"),
        "pose limits": lambda: calm(yaw_p90_abs=0.0, pitch_p90_abs=0.0, ang_vel_p90=0.0, pose_cardiac_rms=0.0),
        "brow limits": lambda: calm(brow_rms=0.0, brow_cardiac_rms=0.0, brow_p95_dev=0.0),
        # controls, which the gates should notice
        "V1": lambda: replace(pre, amb_flicker_cache=([], {})), "CG4": lambda: forget("monitor_glow"),
    }.get(rule, lambda: pre)()
    with _patched(pipeline, **patches):
        return reviewed(pre.trial, BASIS, pre)


RULES = ("V2", "V3", "V4", "CG1", "CG2", "CG3's refusal", "the checks after Stage 3", "leave-one-out", "SNR limit",
         "half-window limit", "quality weights", "pose limits", "brow limits")
CONTROLS = ("nothing", "V1", "CG4")
WITH_REPAIRS = "nothing, both repairs added"


def author_gates(t: Dict[str, Tally], bypass: int) -> Dict[str, bool]:
    """The six gates of SEAM_FIX_PLAN.md section 4, from one tally per scenario."""
    full = lambda *keys: all(t[k].shown == t[k].n for k in keys)
    none = lambda *keys: all(t[k].shown == 0 for k in keys)
    close = lambda *keys: all((t[k].mae or 0.0) <= 1.5 for k in keys)
    return {
        "leak": none("T01"), "talking": full("T02", "R02") and close("T02", "R02"),
        "warm": full("C02", "C03", "T03", "T04", "T05") and close("T05") and t["T05"].over5 == 0,
        "dark swing": none("T06", "A03", "T07"),
        "first 13": none("A01", "A02", "A03", "A04", "A05", "A06") and t["S01"].over5 == t["S02"].over5 == 0
                    and full("C01", "C02", "C03", "R01", "R02") and bypass == 0,
        "S01": t["S01"].right >= 0.9 * t["S01"].n and t["S01"].over5 == 0 and close("S01"),
    }


# ---------- 15 · Ports ----------


def _module(commit: str, path: str, scratch: Path):
    """A prototype's source from git, loaded from the scratch folder."""
    text = subprocess.run(["git", "-C", str(ROOT), "show", f"{commit}:{path}"], check=True, stdout=subprocess.PIPE).stdout
    file = scratch / f"{commit}_{Path(path).parent.name}_{Path(path).name}"
    file.write_bytes(text)
    spec = importlib.util.spec_from_file_location(file.stem, file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[file.stem] = module
    spec.loader.exec_module(module)
    return module


# ---------- Command line ----------

FAMILIES = tuple(dict.fromkeys(a.family for a in ATTACKS.values()))
HEAD = ("| Row | Shown | Wrong | Yield | MAE | `v1` wrong | Stage 3 alone wrong | Where windows ended | Result |\n"
        "|---|---:|---:|---:|---:|---:|---:|---|---|")


def _pct(k: int, n: int) -> str:
    return f"{100.0 * k / n:.1f}" if n else "–"


def _line(name: str, tallies: Dict[str, Tally]) -> str:
    t = tallies["v2_seam_fixed"]
    low, high = wilson(t.wrong, t.n)
    ends = ", ".join(f"{k} {v}" for k, v in sorted(t.why.items(), key=lambda x: -x[1])[:4])
    cells = [f"`{name}`", _pct(t.shown, t.n), f"{_pct(t.wrong, t.n)} ({100 * low:.1f} to {100 * high:.1f})",
             "" if t.empty else _pct(t.right, t.n), "" if t.mae is None else f"{t.mae:.2f}"]
    cells += [_pct(tallies[m].wrong, t.n) if m in tallies else "" for m in METHODS[1:]]
    return "| " + " | ".join(cells + [ends, "; ".join(results(name, t))]) + " |"


def newcombe(a: Tally, b: Tally) -> Tuple[float, float]:
    """95% interval of the difference in wrong readings, a minus b."""
    pa, pb, (la, ha), (lb, hb) = a.wrong / a.n, b.wrong / b.n, wilson(a.wrong, a.n), wilson(b.wrong, b.n)
    return pa - pb - math.hypot(pa - la, hb - pb), pa - pb + math.hypot(ha - pa, pb - lb)


def summary(paths: Sequence[Path]) -> None:
    """The report's tables and counts, from saved runs."""
    rows, rules = {}, {}
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            run = json.loads(line)
            if run["family"] in FAMILIES:
                rows.update({k: {m: Tally(**t) for m, t in r.items()} for k, r in run["rows"].items()})
            elif run["family"] == "rules":
                for rule, r in run["rows"].items():
                    into = rules.setdefault(rule, {"bypass": 0, "t": {}})
                    into["bypass"] += r["bypass"]
                    for key, t in r["scenarios"].items():
                        t, old = Tally(**t), into["t"].setdefault(key, Tally())
                        if t.n:
                            for part in ("n", "shown", "over5", "over10", "raised", "error"):
                                setattr(old, part, getattr(old, part) + getattr(t, part))
                            old.empty = t.empty
                            old.why = dict(Counter(old.why) + Counter(t.why))
    ours = {k: r["v2_seam_fixed"] for k, r in rows.items()}
    print(HEAD)
    for name in (k for k in ATTACKS if k in rows):
        print(_line(name, rows[name]))
    hard = {k: results(k, ours[k])[0] for k in HARD if k in ours}
    for kind in ("CLEAR", "narrow", "holds"):
        some = [k for k, v in hard.items() if v.startswith(kind)]
        print(f"\n{kind}: {len(some)} of {len(hard)} hard rows: {', '.join(some)}")
    if set(HARD) <= set(ours):
        total = lambda m, keys: sum(rows[k][m].wrong for k in keys)
        print("\nwrong readings over the hard rows:", {m: total(m, HARD) for m in METHODS}, "of", sum(ours[k].n for k in HARD))
        gate = [k for k in HARD if rows[k]["stage3_alone"].wrong / ours[k].n > ATTACKS[k].wrong]
        print("Stage 3 alone over its limit in", len(gate), "rows. Of these the composite holds:",
              [k for k in gate if hard[k] == "holds"])
        print("composite over 2 points worse than Stage 3 alone:", {
            k: (_pct(rows[k]["stage3_alone"].wrong, ours[k].n), _pct(ours[k].wrong, ours[k].n))
            for k in HARD if ours[k].wrong - rows[k]["stage3_alone"].wrong > 0.02 * ours[k].n})
        print("v2 over 2 points worse than v1:", {
            k: (_pct(rows[k]["v1_ordered"].wrong, ours[k].n), _pct(ours[k].wrong, ours[k].n))
            for k in HARD if ours[k].wrong - rows[k]["v1_ordered"].wrong > 0.02 * ours[k].n})
    print("\ndark minus light, wrong readings, points:", {
        a[:-5]: "{:.1f} ({:.1f} to {:.1f})".format(100 * (ours[a].wrong / ours[a].n - ours[b].wrong / ours[b].n),
                                                  *(100 * v for v in newcombe(ours[a], ours[b])))
        for a, b in MATCHED if a in ours and b in ours})
    if rules:
        nothing = rules["nothing"]["t"]
        print("\n| Rule removed | Author's gates | Windows that ended differently |\n|---|---|---:|")
        for rule, r in rules.items():
            failed = [g for g, ok in author_gates(r["t"], r["bypass"]).items() if not ok]
            moved = sum(sum((Counter(t.why) - Counter(nothing[k].why)).values()) for k, t in r["t"].items())
            print(f"| {rule} | {'all six pass' if not failed else 'fails ' + ', '.join(failed)} | {moved} of {sum(t.n for t in r['t'].values())} |")


def main() -> int:
    extra = ("doses", "inputs", "rules", "ports", "repairs", "swap", "ships", "summary")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("family", choices=FAMILIES + extra)
    p.add_argument("--first", type=int, default=SEEDS, help="first seed, 90000 for rehearsal")
    p.add_argument("--n", type=int, help="windows per row")
    p.add_argument("--only", nargs="*", help="rows to run")
    p.add_argument("--labels", nargs="*", help="columns to run for `swap`")
    p.add_argument("--part", default="1/1", help="which part of the author's windows for `rules`, such as 2/3")
    p.add_argument("--json", type=Path, help="append the counts to this file")
    p.add_argument("--scratch", type=Path, help="folder for prototype sources, or of saved runs for `summary`")
    args = p.parse_args()
    if args.family == "summary":
        summary(sorted((args.scratch or p.error("--scratch is required")).glob("*.json")))
        return 0

    changed = [f for f, h in REVIEWED.items() if hashlib.sha256((HERE / f).read_bytes()).hexdigest() != h]
    if changed and not GATE:
        p.error("reviewed files differ from 49eaf43: " + ", ".join(changed))
    began, record = time.process_time(), {}
    keep = lambda names: [n for n in names if not args.only or n in args.only]

    if args.family in FAMILIES:
        print(HEAD)
        for name in keep(k for k, a in ATTACKS.items() if a.family == args.family):
            tallies = run_attack(ATTACKS[name].build, args.first, args.n or ATTACKS[name].n)
            record[name] = {m: vars(t) for m, t in tallies.items()}
            print(_line(name, tallies), flush=True)

    elif args.family == "doses":
        for title in keep(DOSES):
            cells = []
            for label, fn in DOSES[title]:
                name = f"dose {title} {label}"
                tallies = run_attack(lambda seed: fn(_rng(name, seed), seed), args.first, args.n or 100)
                record[name] = {m: vars(t) for m, t in tallies.items()}
                t = tallies["v2_seam_fixed"]
                cells.append(f"{label}: {_pct(t.wrong, t.n)}")
            print(f"{title}. Wrong, % of windows. " + ", ".join(cells), flush=True)

    elif args.family == "inputs":
        for label, told in broken_inputs():
            record[label] = told
            print(f"| {label} | {told} |")

    elif args.family == "rules":
        part, parts = map(int, args.part.split("/"))
        names = keep(CONTROLS + RULES + (WITH_REPAIRS,))
        tallies = {r: {k: Tally() for k in FULL} for r in names}
        bypass = {r: 0 for r in names}
        for split, sid, index, seed in AUTHORS_NEW[part - 1::parts]:
            trial = simulator.generate_trial(split, sid, index, seed)
            pre = pipeline.precompute_trial(trial, BASIS)
            for rule in names:
                d = repaired(trial) if rule == WITH_REPAIRS else without(rule, pre)
                tallies[rule][sid[:3]].count(d.bpm if d.accepted else None, trial.hr_true_bpm, said(d))
                bypass[rule] += sid[:3] == "A04" and d.accepted and d.p1_used
        for rule in names:
            record[rule] = {"bypass": bypass[rule], "scenarios": {k: vars(t) for k, t in tallies[rule].items()}}
            failed = [g for g, ok in author_gates(tallies[rule], bypass[rule]).items() if not ok]
            print(f"| {rule} | {'all six pass' if not failed else 'fails ' + ', '.join(failed)} |", flush=True)

    elif args.family == "repairs":
        first, n = args.first if args.first != SEEDS else REPAIR_SEEDS, args.n or 100
        print("| Window | " + " | ".join(REPAIRS) + " |\n|---|" + "---:|" * len(REPAIRS))
        for name in keep(HARD + tuple(FULL)):
            build = ATTACKS[name].build if name in ATTACKS else (lambda seed, k=name: author(k, seed))
            tallies = {label: Tally() for label in REPAIRS}
            for seed in range(first, first + n):
                trial = build(seed)
                ready = {g: prepared(trial, BASIS, g) for g in (False, True)}
                for label, options in REPAIRS.items():
                    try:
                        d = repaired(trial, ready=ready[options["guards"]], **options)
                        tallies[label].count(d.bpm if d.accepted else None, trial.hr_true_bpm, said(d))
                    except Exception as e:  # noqa: BLE001
                        tallies[label].raised += 1
                        tallies[label].count(None, trial.hr_true_bpm, f"raises {type(e).__name__}")
            record[name] = {m: vars(t) for m, t in tallies.items()}
            print(f"| `{name}` | " + " | ".join(
                (_pct(t.wrong, t.n) if t.empty else f"{_pct(t.wrong, t.n)} / {_pct(t.right, t.n)}")
                + (f", {t.raised} raised" if t.raised else "") for t in tallies.values()) + " |", flush=True)

    elif args.family == "swap":
        estimate = load_v2(args.scratch or p.error("--scratch is required"))
        first, n = args.first if args.first != SEEDS else REPAIR_SEEDS, args.n or 100
        swaps = {k: v for k, v in SWAPS.items() if not args.labels or k in args.labels}
        print("| Window | " + " | ".join(swaps) + " |\n|---|" + "---:|" * len(swaps))
        for name in keep(HARD + tuple(FULL)):
            build = ATTACKS[name].build if name in ATTACKS else (lambda seed, k=name: author(k, seed))
            tallies = {label: Tally() for label in swaps}
            for seed in range(first, first + n):
                trial = build(seed)
                ready = {g: prepared(trial, BASIS, g) for g in {g for g, _ in swaps.values()}}
                for label, (guards, seven) in swaps.items():
                    try:
                        d = repaired(trial, stage3=v2_in_place(estimate, ready[guards], seven), guards=guards, ready=ready[guards])
                        tallies[label].count(d.bpm if d.accepted else None, trial.hr_true_bpm, said(d))
                    except Exception as e:  # noqa: BLE001
                        tallies[label].raised += 1
                        tallies[label].count(None, trial.hr_true_bpm, f"raises {type(e).__name__}")
            record[name] = {m: vars(t) for m, t in tallies.items()}
            print(f"| `{name}` | " + " | ".join(
                (_pct(t.wrong, t.n) if t.empty else f"{_pct(t.wrong, t.n)} / {_pct(t.right, t.n)}")
                + (f", {t.raised} raised" if t.raised else "") for t in tallies.values()) + " |", flush=True)

    elif args.family == "ships":
        scratch = args.scratch or p.error("--scratch is required")
        print("| Window | Composite | Web app | Behind Stages 1 and 2 | Both repaired | Repaired Stage 2 alone |\n|---|" + "---:|" * 5)
        for name in keep(HARD + ("C01", "C02", "C03", "R01", "R02", "c02_locked", "t03_locked", "c03_locked", "t04_locked")):
            build = ATTACKS[name].build if name in ATTACKS else (lambda seed, k=name: author(k, seed))
            tallies = ships(build, args.first, args.n or 100, scratch, name)
            record[name] = {m: vars(t) for m, t in tallies.items()}
            print(f"| `{name}` | " + " | ".join(
                (_pct(t.wrong, t.n) if t.empty else f"{_pct(t.wrong, t.n)} / {_pct(t.right, t.n)}")
                + (f", {t.raised} raised" if t.raised else "") for t in tallies.values()) + " |", flush=True)

    elif args.family == "ports":
        scratch = args.scratch or p.error("--scratch is required")
        glow = _module("2746812", "experiments/screen_glow_gate/dsp.py", scratch)
        lamp = _module("923f375", "experiments/flicker_veto/dsp.py", scratch).SpectralBasis()
        n = args.n or 200
        for name in keep(("clean face", "talking, no step", "step_calm", "half_step_talk", "ramp_talk")):
            both = Counter()
            for seed in range(args.first, args.first + n):
                trial = ATTACKS[name].build(seed) if name in ATTACKS else author("C01" if name == "clean face" else "R02", seed)
                rois = pipeline._coarse_3roi(trial.tiles_masked)
                both[(glow.detect_awb_step(rois), dsp.detect_awb_step(rois))] += 1
            record[name] = {f"{a}/{b}": v for (a, b), v in both.items()}
            print(f"white balance, {name}: source sees a step in {both[True, True] + both[True, False]}, "
                  f"composite in {both[True, True] + both[False, True]}, same answer in {both[True, True] + both[False, False]} of {n}", flush=True)
        both = Counter()
        for seed in range(args.first, args.first + (n if not args.only else 0)):
            trial = ATTACKS[("busy_wall_light", "busy_wall_dark")[seed % 2]].build(seed)
            pre = pipeline.precompute_trial(trial, BASIS)
            bpm = int(round(trial.hr_true_bpm))
            bins = list(range(max(42, bpm - 3), min(180, bpm + 3) + 1)) + list(range(max(84, 2 * bpm - 4), min(360, 2 * bpm + 4) + 1))
            limit = 0.48 if pre.vfr_danger else 0.62
            hit = {}
            for label, basis in (("source", lamp), ("composite", BASIS)):
                hit[label] = False
                for band, faces in ((("L1", "R1"), (0, 1, 2)), (("L2", "R2"), (3, 4, 5, 6))):
                    y = [0.5 * (a + b) for a, b in zip(pre.bg_res_y[band[0]], pre.bg_res_y[band[1]])]
                    face = [sum(v) / len(faces) for v in zip(*(pre.bundle_masked.unit_traces[k] for k in faces))]
                    msc = basis.welch_msc_from_dfts(basis.welch_segment_dfts(face, bins), basis.welch_segment_dfts(y, bins), bins)
                    hit[label] |= max(msc.values()) >= limit
            both[(hit["source"], hit["composite"])] += 1
        record["coherence"] = {f"{a}/{b}": v for (a, b), v in both.items()}
        if both:
            print(f"coherence of a clean face with an unrelated wall: source over its limit in {both[True, True] + both[True, False]}, "
              f"composite in {both[True, True] + both[False, True]}, same answer in {both[True, True] + both[False, False]} of {n}")

    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 ** 2 if sys.platform == "darwin" else 1024.0)
    used = {"family": args.family, "part": args.part, "first": args.first, "cpu_s": round(time.process_time() - began, 1), "rss_mb": round(rss, 1)}
    print("\n" + json.dumps(used))
    if args.json:
        with args.json.open("a", encoding="utf-8") as f:
            f.write(json.dumps({**used, "rows": record}) + "\n")
    return 0


# ---------- Tests ----------


def changed(a: Trial, b: Trial) -> Dict[str, list]:
    """Which places of two windows differ."""
    return {
        "tiles": [k for k in range(7) if a.tiles_masked[k] != b.tiles_masked[k]],
        "wall": [k for k in a.bg_patches if a.bg_patches[k] != b.bg_patches[k]],
        "landmarks": [k for k, v in vars(a.kin).items() if v != getattr(b.kin, k)],
        "rows": [k for k, r in enumerate(a.rs_row_luma) if r != b.rs_row_luma[k]],
    }


class Harness(unittest.TestCase):
    """The audit can be trusted: it starts from the author's windows and changes only what it says."""

    @unittest.skipIf(GATE, "a repaired version changes these files")
    def test_reviewed_files_are_unchanged(self):
        for name, digest in REVIEWED.items():
            self.assertEqual(hashlib.sha256((HERE / name).read_bytes()).hexdigest(), digest, name)

    def test_untouched_windows_equal_the_authors_bit_for_bit(self):
        for key in ("C01", "C02", "R02", "A01", "A04", "S02", "T05", "T06"):
            count = len(simulator.SCENARIO_MAP[FULL[key]].fst_schedule)
            for seed in (REHEARSAL, REHEARSAL + 7):
                self.assertEqual(author(key, seed), simulator.generate_trial(SPLIT, FULL[key], seed % count, seed), key)

    def test_switching_the_authors_light_off_changes_only_lit_places(self):
        for key, tiles in (("S02", [3, 5]), ("T06", list(range(7)))):
            what = changed(author(key, REHEARSAL), author(key, REHEARSAL, light=False))
            self.assertEqual(what, {"tiles": tiles, "wall": ["L1", "R1", "L2", "R2"], "landmarks": [], "rows": []}, key)

    def test_the_lamp_of_t05_is_found(self):
        for seed in range(REHEARSAL, REHEARSAL + 4):
            trial, wave = lamp_of_t05(seed)
            for k, rgb in enumerate(trial.tiles_masked):
                m = sum(rgb[0]) / N
                size = sum(w * (v / m - 1.0) for w, v in zip(wave, rgb[0])) / sum(w * w for w in wave)
                self.assertAlmostEqual(size, LAMP[0] if k == (3, 4, 5, 6)[seed % 4] else 0.0, delta=0.08)

    def test_an_attack_changes_only_what_it_names(self):
        def light(seed, skin):
            return author("C01", seed, skin)
        for name, base, expected in (
            ("pair_forehead_light", lambda s: light(s, "light"), {"tiles": 2}),
            ("shine_dark", lambda s: light(s, "dark"), {"tiles": 3}),
            ("pair_side_empty", empty, {"tiles": 2}), ("edge_cheek_5", empty, {"tiles": (2, 3)}),
            ("screen_light", lambda s: light(s, "light"), {"tiles": 7, "wall": 4}),
            ("talk_pair_dark", lambda s: author("R02", s, "dark"), {"tiles": 2}),
            ("glitch_talk", lambda s: author("R02", s), {"tiles": 1}),
            ("nod_irregular", lambda s: author("C01", s, turn(s)), {"landmarks": 2}),
            ("chew_nan", lambda s: author("A01", s), {"landmarks": 2}),
            ("rise_talk_dark", lambda s: author("R02", s, "dark"), {"tiles": 7}),
        ):
            for seed in range(REHEARSAL, REHEARSAL + 3):
                what = {k: len(v) for k, v in changed(ATTACKS[name].build(seed), base(seed)).items()}
                for place, count in what.items():
                    allowed = expected.get(place, 0)
                    self.assertIn(count, allowed if isinstance(allowed, tuple) else (allowed,), (name, place))

    def test_removing_the_pulse_leaves_the_noise(self):
        """What disappears is the pulse alone: a smooth wave that all tiles share."""
        for skin in SKIN.values():
            a, b = author("C01", REHEARSAL, skin), author("C01", REHEARSAL, skin, pulse=False)
            self.assertIsNone(b.hr_true_bpm)
            gone = [[x / y - 1.0 for x, y in zip(a.tiles_masked[k][1], b.tiles_masked[k][1])] for k in range(7)]
            for wave in gone[1:]:
                m, n = dsp.standardize(gone[0])[0], dsp.standardize(wave)[0]
                self.assertGreater(sum(x * y for x, y in zip(m, n)) / N, 0.99)
            self.assertEqual(changed(a, b)["wall"], [])

    def test_every_locked_row_is_built(self):
        plan = (HERE / "AUDIT_PLAN.md").read_text(encoding="utf-8").split("## Step 2")[1].split("## Step 3")[0]
        cells = [line.split("|")[1] for line in plan.splitlines() if line.startswith("| `")]
        rows = [name.strip("` ") for cell in cells for name in cell.split(",")]
        self.assertEqual(len(rows), 51)
        self.assertEqual(sorted(rows), sorted(HARD))

    def test_same_seed_same_answer(self):
        self.assertEqual(ATTACKS["edge_t05"].build(REHEARSAL), ATTACKS["edge_t05"].build(REHEARSAL))

    def test_intervals_and_misses(self):
        self.assertEqual([round(100 * v, 1) for v in wilson(0, 30)], [0.0, 11.4])
        self.assertEqual([verdict(k, 200, 0.02) for k in (4, 7, 8)], ["holds", "narrow miss", "CLEAR MISS"])
        self.assertEqual([verdict(k, 200, 0.05) for k in (10, 16, 17)], ["holds", "narrow miss", "CLEAR MISS"])
        self.assertEqual([verdict(k, 400, 0.02) for k in (8, 13, 14)], ["holds", "narrow miss", "CLEAR MISS"])


@unittest.skipIf(GATE, "the gate demands the limits instead")
class Reported(unittest.TestCase):
    """The behaviour of 49eaf43 as AUDIT_REPORT.md describes it. A failure here means the pipeline has changed."""

    WRONG = {  # wrong readings in the first 10 locked windows of a row
        "pair_forehead_empty": 10, "pair_side_empty": 10, "edge_cheek_5": 8, "edge_cheek_1": 4, "edge_forehead_5": 10,
        "shine_dark": 9, "shine_empty": 10, "chew_light": 9, "chew_dark": 9, "nod_dark": 10, "slow_cadence": 10,
        "warm_screen_dark": 10, "chew_nan": 9, "chew_frozen": 9, "chew_25fps": 10, "talk_pair_light": 10,
        "talk_pair_dark": 10, "talk_pair_empty": 10, "screen_light": 10, "screen_dark": 10, "screen_empty": 10,
    }
    HOLD = ("pair_malar_empty", "pair_cheek_empty", "edge_t05", "shine_light", "nod_light", "warm_screen_light",
            "flicker_phase_talk", "flicker_bookshelf_talk", "talk_one_dark", "screen_wall_25", "rise_talk_dark")

    def test_wrong_readings_come_back(self):
        for name, expected in {**self.WRONG, **dict.fromkeys(self.HOLD, 0)}.items():
            with self.subTest(name):
                t = run_attack(ATTACKS[name].build, SEEDS, 10, rivals=False)["v2_seam_fixed"]
                self.assertAlmostEqual(t.wrong, expected, delta=1)

    def test_switching_to_the_forehead_turns_right_readings_wrong(self):
        t = run_attack(ATTACKS["talk_pair_light"].build, SEEDS, 10)
        self.assertLessEqual(t["stage3_alone"].wrong, 1)
        self.assertEqual(t["v2_seam_fixed"].wrong, 10)

    def test_the_second_seam_fix_lets_in_what_v1_refused(self):
        for name, least in (("pair_side_empty", 10), ("edge_cheek_5", 7), ("edge_cheek_1", 3)):
            t = run_attack(ATTACKS[name].build, SEEDS, 10)
            self.assertEqual(t["v1_ordered"].shown, 0, name)
            self.assertGreaterEqual(t["v2_seam_fixed"].shown, least, name)

    def test_uneven_nodding_raises(self):
        t = run_attack(ATTACKS["nod_irregular"].build, SEEDS, 20, rivals=False)["v2_seam_fixed"]
        self.assertGreaterEqual(t.why.get("raises KeyError", 0), 3)

    def test_the_authors_still_heads_jump(self):
        """This hides the exception: pose noise of over 0.70 degrees keeps both spectra filled."""
        yaw = author("C01", SEEDS, "light").kin.yaw_deg
        self.assertGreater(dsp.std_pop(yaw), 1.0)

    def test_seam_2c_comes_from_the_pose_noise(self):
        """10 of the author's 24 T05 windows were refused as head turns. With one pose offset per window none would be."""
        fast = Counter()
        for i in range(24):
            trial = simulator.generate_trial("v2_unseen", FULL["T05"], i, 50040 + i)
            rng, pose = random.Random(i), {}
            for name in ("yaw_deg", "pitch_deg"):
                slow = dsp.reflect_boxcar(dsp.reflect_boxcar(getattr(trial.kin, name), 31), 31)
                pose[name] = tuple(v + rng.gauss(0.0, 0.12) for v in slow)
            for label, kin in (("as generated", trial.kin), ("one offset", replace(trial.kin, **pose))):
                summed = pipeline.summarize_kinematics(replace(trial, kin=kin), [0.002] * 7)
                fast[label] += summed.ang_vel_p90 > 18.0
        self.assertEqual((fast["as generated"], fast["one offset"]), (10, 0))

    def test_the_added_trace_brings_back_white_light(self):
        wrong = Counter()
        for seed in range(SEEDS, SEEDS + 20):
            trial = ATTACKS["warm_screen_dark"].build(seed)
            pre = pipeline.precompute_trial(trial, BASIS)
            without_gr = replace(pre, cg=replace(pre.cg, tier1_warm=False), bundle_masked_t1=None, stage3_cache={}, post_flicker_cache={})
            for label, p in (("with G-R", pre), ("without", without_gr)):
                d = reviewed(trial, BASIS, p)
                wrong[label] += d.accepted and abs(d.bpm - trial.hr_true_bpm) > 10.0
        self.assertEqual(wrong["with G-R"], 20)
        self.assertLess(wrong["without"], 15)

    def test_the_white_balance_guard_misses_steps_that_the_shipped_limits_see(self):
        seen = Counter()
        shipped = {**SHIPPED_BALANCE, "_AWB_SCALES": SHIPPED_SCALES}
        for seed in range(SEEDS, SEEDS + 20):
            rois = pipeline._coarse_3roi(ATTACKS["step_calm"].build(seed).tiles_masked)
            seen["composite"] += dsp.detect_awb_step(rois)
            with _patched(dsp, **shipped):
                seen["shipped limits"] += dsp.detect_awb_step(rois)
        self.assertEqual(seen["shipped limits"], 20)
        self.assertLessEqual(seen["composite"], 4)

    def test_the_code_is_brighter_than_the_plans(self):
        text = lambda name: (HERE / name).read_text(encoding="utf-8")
        self.assertIn("28–40 lux", text("README.md"))
        self.assertIn("lux 26–36", text("SEAM_FIX_PLAN.md"))
        self.assertIn("lux = rng.uniform(34.0, 48.0)", text("simulator.py"))
        self.assertIn("lux = rng.uniform(32.0, 42.0)", text("simulator.py"))
        for name in ("RESULTS.md", "SEAM_FIX_REPORT.md"):
            self.assertNotIn("lux", text(name))

    def test_most_rules_can_go_unnoticed(self):
        """One of the author's own windows per scenario. Without CG4 one of them is shown, without these 13 none changes."""
        ends = {rule: [] for rule in ("nothing", "CG4") + RULES}
        for split, sid, index, seed in AUTHORS_NEW:
            if split == "v2_unseen" and index == 0:
                pre = pipeline.precompute_trial(simulator.generate_trial(split, sid, index, seed), BASIS)
                for rule, out in ends.items():
                    out.append(without(rule, pre).accepted)
        self.assertEqual([r for r in ends if ends[r] != ends["nothing"]], ["CG4"])

    def test_the_repairs_close_the_wrong_readings_and_keep_the_right_ones(self):
        for name in ("pair_side_empty", "edge_cheek_1", "shine_dark", "chew_dark", "nod_dark", "slow_cadence", "warm_screen_dark",
                     "chew_nan", "chew_25fps", "talk_pair_light", "screen_light", "nod_irregular"):
            for seed in range(FINAL_SEEDS, FINAL_SEEDS + 3):
                trial = ATTACKS[name].build(seed)
                d = repaired(trial)
                self.assertTrue(not d.accepted or abs(d.bpm - (trial.hr_true_bpm or -99.0)) <= 5.0, (name, seed))
        for key in ("C01", "C02", "R01", "S01", "T03", "T05"):
            trial = author(key, FINAL_SEEDS)
            self.assertAlmostEqual(repaired(trial).bpm, trial.hr_true_bpm, delta=2.0, msg=key)


class Gate(unittest.TestCase):
    """A repaired pipeline must hold every hard limit of the plan on the locked windows, and still read clean ones.

    One test per family, so that families can run side by side. Together they take about 15 minutes of CPU time.
    Two soft limits stay outside: no window with a white-balance step was read wrongly, and the moving wall is my guess.
    """

    @classmethod
    def setUpClass(cls):
        if GATE:  # a target that cannot even start would otherwise count as an exception in every row
            target(author("C01", REHEARSAL), BASIS)


def _gate(family: str):
    def test(self):
        for name, a in ATTACKS.items():
            if a.family == family:
                with self.subTest(name):
                    t = run_attack(a.build, SEEDS, a.n, rivals=False)["v2_seam_fixed"]
                    self.assertEqual(t.raised, 0, "an exception on 600 finite frames")
                    if a.wrong is not None:
                        self.assertEqual(verdict(t.wrong, t.n, a.wrong), "holds", f"{t.wrong} of {t.n} wrong")
                    if a.bar is not None:
                        self.assertNotEqual(verdict(t.right, t.n, a.bar, floor=True), "CLEAR MISS", f"{t.right} of {t.n} right")
    return unittest.skipUnless(GATE, "set FUSION_AUDIT_GATE=1 to demand the limits")(test)


def _gate_clean(self):
    """The author's own readable scenarios, 40 windows each. Without this a pipeline that refuses everything would pass."""
    for key in ("C01", "C02", "C03", "R01", "R02", "S01", "T02", "T03", "T04", "T05"):
        with self.subTest(key):
            t = run_attack(lambda seed, k=key: author(k, seed), SEEDS, 40, rivals=False)["v2_seam_fixed"]
            self.assertNotEqual(verdict(t.right, t.n, 0.85, floor=True), "CLEAR MISS", f"{t.right} of {t.n} right")
            self.assertEqual(t.over5, 0)


def _gate_inputs(self):
    for label, told in broken_inputs():
        with self.subTest(label):
            self.assertNotIn("raises", told)
            if "NaN" in label or "infinite" in label:
                self.assertIn("refuses", told)


for _family in FAMILIES:
    if _family != "moving_wall":
        setattr(Gate, f"test_{_family}", _gate(_family))
Gate.test_clean_scenes = unittest.skipUnless(GATE, "set FUSION_AUDIT_GATE=1 to demand the limits")(_gate_clean)
Gate.test_damaged_input = unittest.skipUnless(GATE, "set FUSION_AUDIT_GATE=1 to demand the limits")(_gate_inputs)


if __name__ == "__main__":
    raise SystemExit(main())
