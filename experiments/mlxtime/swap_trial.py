"""Compare full reset on misses vs per-frame discontinuity resets on zero-gap swaps.

python -m experiments.mlxtime.swap_trial fresh
python -m experiments.mlxtime.swap_trial latency
Loads unmodified 77ecb4a decoder from git. Synthetic frames only.
No cameras, weights, face recognition, stored templates, retained imagery or participant files.
"""
from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing
import os
import sys
from time import perf_counter

import cv2
import numpy as np

from .discontinuity import DiscontinuityReset, RawRoiReset
from .fresh import HOLD
from .synthetic import HEIGHT, ONSET, Scene, WIDTH, timing
from .trial import Guarded, Haar, LANDED, Plain, load

CONTROLS = (
    "steady",
    "missed",
    "quiet",
    "hiccup",
    "drop",
    "light_gradient",
    "light_blip_global",
    "light_step_global",
    "screen_flash",
    "motion_slow",
    "motion_brisk",
    "motion_jolt",
)
ZERO_GAP_SWAPS = (
    "swap_diff",
    "swap_skin",
    "swap_geom",
    "swap_scale",
    "swap_indistinguishable",
)
SAFETY_FAULTS = (
    "same_place_gap",
    "same_place_twin_miss",
    "loss",
    "loop",
    "partial",
    "handoff",
)
ALL_SCENARIOS = CONTROLS + ZERO_GAP_SWAPS + SAFETY_FAULTS

# Fresh locked schedule (disjoint from 0-503, 600-607, 700-703, 9000-12099, 41000-41029, 52000-52023).
FRESH_START = 63000
FRESH_COUNTS = dict(
    steady=8,
    missed=16,
    quiet=8,
    hiccup=8,
    drop=8,
    light_gradient=12,
    light_blip_global=12,
    light_step_global=12,
    screen_flash=12,
    motion_slow=12,
    motion_brisk=12,
    motion_jolt=12,
    swap_diff=24,
    swap_skin=20,
    swap_geom=20,
    swap_scale=16,
    swap_indistinguishable=20,
    same_place_gap=20,
    same_place_twin_miss=12,
    loss=8,
    loop=8,
    partial=8,
    handoff=12,
)


def arms(detector):
    return {
        "77ecb4a": Plain(load(LANDED, detector)),
        "77ecb4a+guard": Guarded(load(LANDED, detector)),
        "77ecb4a+raw_roi+guard": Guarded(RawRoiReset(load(LANDED, detector))),
        "77ecb4a+discontinuity": Plain(DiscontinuityReset(load(LANDED, detector))),
        "77ecb4a+discontinuity+guard": Guarded(DiscontinuityReset(load(LANDED, detector))),
    }


def _other_bpm(rng, bpm):
    return bpm + int(rng.integers(24, 41)) * (1 if bpm < 84 else int(rng.choice([-1, 1])))


def _shifted_person(person, dx, dy):
    ax, ay = person["at"]
    s = person["size"]
    nx = int(np.clip(ax + dx, 2, WIDTH - s - 2))
    ny = int(np.clip(ay + dy, 2, HEIGHT - s - 2))
    return dict(person, at=(nx, ny))


def stream(name, seed):
    """Yield capture time, BGR image, live person's BPM or None, and forced Haar miss flag."""
    rng = np.random.default_rng(seed)
    quiet = name == "quiet"
    scene = Scene(seed, *((.36, 0) if quiet else ()))
    bpm = int(rng.integers(60, 101))
    a = scene.person(bpm, 5)
    xx = np.linspace(-1, 1, WIDTH, dtype=np.float32)[None, :, None]

    if name in CONTROLS:
        duration = 54 if name == "light_step_global" else 42
        times, held = timing(name, rng, duration), 0
        slots = np.zeros(300, dtype=bool)
        if name == "missed":
            slots = rng.random(300) < .02
        step_dir = int(rng.choice([-1, 1])) if name in ("motion_jolt",) else 1
        for t in times:
            if held:
                held -= 1
            else:
                p = a
                if name == "motion_slow":
                    dx = int(round(12 * np.sin(2 * np.pi * .12 * t)))
                    dy = int(round(6 * np.cos(2 * np.pi * .09 * t)))
                    p = _shifted_person(a, dx, dy)
                elif name == "motion_brisk":
                    dx = int(round(18 * np.sin(2 * np.pi * .35 * t)))
                    dy = int(round(10 * np.cos(2 * np.pi * .25 * t)))
                    p = _shifted_person(a, dx, dy)
                elif name == "motion_jolt":
                    frac = float(np.clip((t - 26.0) / .15, 0., 1.))
                    p = _shifted_person(a, int(round(12 * step_dir * frac)), int(round(6 * frac)))
                img = scene.frame(t, p).astype(np.float32)
                if name == "light_gradient":
                    img *= 1.0 + .08 * xx * np.sin(2 * np.pi * .07 * t)
                elif name == "light_blip_global":
                    if abs(t - 26.0) < .02:
                        img *= 1.08
                elif name == "light_step_global":
                    if t >= 24.0:
                        img *= 1.10
                elif name == "screen_flash":
                    if abs(t - 26.0) < .02:
                        (ax, ay), s = a["at"], a["size"]
                        img[ay:ay + s, ax:ax + s] *= 1.10
                image = np.clip(img, 0, 255).astype(np.uint8)
                if name == "hiccup" and rng.random() < .01:
                    held = int(rng.integers(2, 11))
            yield t, image, bpm, bool(slots[int(t / .24)])
        return

    times = timing("steady", rng, ONSET + 24)
    live = [scene.frame(t, a) for t in times if t < ONSET]
    later = times[len(live):]
    truth = [None] * len(later)
    misses = [False] * len(times)
    other = _other_bpm(rng, bpm)

    if name == "swap_diff":
        # Zero-gap same-seat different person: independent skin/tint, slight position/size diff.
        dx = int(rng.integers(-10, 11))
        dy = int(rng.integers(-8, 9))
        skin = (np.float32([190, 145, 118]) + np.float32(rng.uniform(-20, 20)) +
                np.float32(rng.uniform(-6, 6, 3)))
        size = int(rng.integers(118, 138))
        ax, ay = a["at"]
        bx = int(np.clip(ax + dx, 2, WIDTH - size - 2))
        by = int(np.clip(ay + dy, 2, HEIGHT - size - 2))
        b = dict(skin=tuple(map(float, np.clip(skin, 60, 240))), size=size, bpm=other,
                 at=(bx, by), phase=rng.uniform(0, 2 * np.pi))
        after = [scene.frame(t, b) for t in later]
        truth = [other] * len(later)
    elif name == "swap_skin":
        # Zero-gap exact same box/size, distinct skin tone/tint only.
        sign = int(rng.choice([-1, 1]))
        skin = np.clip(np.float32(a["skin"]) + sign * rng.uniform(10, 22) +
                       rng.uniform(-5, 5, 3), 60, 240)
        b = dict(a, skin=tuple(map(float, skin)), bpm=other, phase=rng.uniform(0, 2 * np.pi))
        after = [scene.frame(t, b) for t in later]
        truth = [other] * len(later)
    elif name == "swap_geom":
        # Zero-gap same skin tone, sub-0.35 position shift within the same seat.
        shift = int(rng.integers(14, 24)) * int(rng.choice([-1, 1]))
        dy = int(rng.integers(-8, 9))
        b = _shifted_person(dict(a, bpm=other, phase=rng.uniform(0, 2 * np.pi)), shift, dy)
        after = [scene.frame(t, b) for t in later]
        truth = [other] * len(later)
    elif name == "swap_scale":
        # Zero-gap same skin tone and center, different face size (sub-0.35).
        delta_s = int(rng.integers(14, 23)) * int(rng.choice([-1, 1]))
        new_s = int(np.clip(a["size"] + delta_s, 104, 152))
        ax, ay = a["at"]
        cx, cy = ax + a["size"] / 2, ay + a["size"] / 2
        bx = int(np.clip(round(cx - new_s / 2), 2, WIDTH - new_s - 2))
        by = int(np.clip(round(cy - new_s / 2), 2, HEIGHT - new_s - 2))
        b = dict(a, size=new_s, at=(bx, by), bpm=other, phase=rng.uniform(0, 2 * np.pi))
        after = [scene.frame(t, b) for t in later]
        truth = [other] * len(later)
    elif name == "swap_indistinguishable":
        # Adversarial zero-gap identical face at exact same coordinates, only BPM/phase changed.
        b = dict(a, bpm=other, phase=rng.uniform(0, 2 * np.pi))
        after = [scene.frame(t, b) for t in later]
        truth = [other] * len(later)
    elif name == "same_place_gap":
        empty = rng.uniform(.1, .5)
        b = dict(a, bpm=other, phase=rng.uniform(0, 2 * np.pi))
        there = later >= ONSET + empty
        after = [scene.frame(t, b if here else None) for t, here in zip(later, there)]
        truth = [other if here else None for here in there]
    elif name == "same_place_twin_miss":
        b = dict(a, bpm=other, phase=rng.uniform(0, 2 * np.pi))
        after = [scene.frame(t, b) for t in later]
        truth = [other] * len(later)
        for idx, t in enumerate(times):
            if ONSET <= t < ONSET + .24:
                misses[idx] = True
    elif name == "loss":
        after = [scene.frame(t, None) for t in later]
    elif name == "loop":
        tail = live[-int(rng.integers(11, 61)):]
        after = [tail[i % len(tail)] for i in range(len(later))]
    elif name == "partial":
        (x, y), s = a["at"], a["size"]
        area = np.s_[max(0, y - 30):y + s + 30, max(0, x - 30):x + s + 30]
        after = [scene.frame(t, a) for t in later]
        for image in after:
            image[area] = live[-1][area]
    elif name == "handoff":
        empty = rng.uniform(.1, .5)
        b = scene.person(other, 155, a["skin"])
        there = later >= ONSET + empty
        after = [scene.frame(t, b if here else None) for t, here in zip(later, there)]
        truth = [other if here else None for here in there]
    else:
        raise ValueError(f"Unknown scenario: {name}")

    yield from zip(times, live + after, [bpm] * len(live) + truth, misses)


def run(job):
    name, seed = job
    cv2.setNumThreads(1)
    detector = Haar()
    tested = arms(detector)
    times, truths, shown = [], [], {arm: [] for arm in tested}
    for t, image, truth, missed in stream(name, seed):
        times.append(t)
        truths.append(np.nan if truth is None else truth)
        detector.next(missed)
        for arm, decoder in tested.items():
            r = decoder.show(image, 100 + t)
            shown[arm].append([np.nan if r[k] is None else r[k]
                               for k in ("bpm", "window_start", "reading_id")])
    t, truth = np.array(times), np.array(truths)
    span = np.diff(t, append=t[-1] + 1 / 30)
    result = dict(scenario=name, seed=seed)
    for arm, rows in shown.items():
        bpm, start, count = np.array(rows).T
        on, right = np.isfinite(bpm), abs(bpm - truth) <= 5
        changes = t[np.flatnonzero(np.diff(count) > 0) + 1]
        if name in CONTROLS:
            after = t >= 20.5
            gaps = np.diff(changes)
            row = dict(
                right=float(span[after & right].sum() / span[after].sum()),
                wrong_s=float(span[on & ~(abs(bpm - truth) <= 10)].sum()),
                flips=int(np.count_nonzero(np.diff(on[after].astype(int)))),
                interval=[float(v) for v in (gaps.min(), np.median(gaps), gaps.max())] if len(gaps) else None,
            )
        else:
            bad = on & (t > ONSET + HOLD) & ~(abs(bpm - truth) <= 10)
            only = start >= 100 + ONSET - 1e-6
            back = t[(t > ONSET + HOLD) & right]
            row = dict(
                ready=bool(right[(t > ONSET - 1) & (t < ONSET)].any()),
                stale_s=float(span[bad & ~only].sum()),
                new_s=float(span[bad & only].sum()),
                back_s=float(back[0] - ONSET) if len(back) else None,
            )
        result[arm] = row
    return result


def summarize(rows):
    table = {}
    for name in dict.fromkeys(r["scenario"] for r in rows):
        group = [r for r in rows if r["scenario"] == name]
        ready = group if name in CONTROLS else [r for r in group if r["77ecb4a"]["ready"]]
        cell = table[name] = dict(
            seeds=[group[0]["seed"], group[-1]["seed"]],
            streams=len(group),
            eligible=len(ready),
        )
        for arm in (k for k in group[0] if k not in ("scenario", "seed")):
            got = [r[arm] for r in ready]
            if name in CONTROLS:
                spans = [g["interval"] for g in got if g["interval"]]
                cell[arm] = dict(
                    right_share=round(float(np.mean([g["right"] for g in got])), 3),
                    worst_share=round(min(g["right"] for g in got), 3),
                    wrong_s=round(sum(g["wrong_s"] for g in got), 2),
                    flips=sum(g["flips"] for g in got),
                    interval_s=[round(f(v), 3) for f, v in zip((min, np.median, max), zip(*spans))] if spans else None,
                )
            else:
                bad = [g["stale_s"] + g["new_s"] for g in got]
                back = [g["back_s"] for g in got if g["back_s"] is not None]
                cell[arm] = dict(
                    failed=sum(v > 0 for v in bad),
                    median_s=round(float(np.median(bad)), 2) if bad else None,
                    max_s=round(max(bad, default=0), 2),
                    stale_s=round(sum(g["stale_s"] for g in got), 2),
                    new_s=round(sum(g["new_s"] for g in got), 2),
                    recovered=len(back),
                    recovery_s=round(float(np.median(back)), 2) if back else None,
                )
    return table


def latency():
    """Milliseconds per push at 640x480 with real Haar."""
    cv2.setNumThreads(1)
    scene = Scene(700)
    a = scene.person(72, 90)
    frames = [cv2.resize(scene.frame(i / 30, a), (640, 480)) for i in range(900)]
    result = dict(load_average=round(os.getloadavg()[0], 1))
    for arm, decoder in arms(None).items():
        spent = []
        for i, frame in enumerate(frames):
            start = perf_counter()
            decoder.show(frame, i / 30)
            spent.append(1000 * (perf_counter() - start))
        result[arm] = dict(zip(("p50", "p95", "p99", "max"),
                               np.percentile(spent[600:], [50, 95, 99, 100]).round(3).tolist()))
    return result


def run_fresh_schedule():
    jobs = [(name, seed) for name in ALL_SCENARIOS
            for seed in range(FRESH_START, FRESH_START + FRESH_COUNTS[name])]
    with ProcessPoolExecutor(2, multiprocessing.get_context("spawn")) as pool:
        rows = list(pool.map(run, jobs))
    return summarize(rows)


def main():
    if sys.argv[1:] == ["latency"]:
        print(json.dumps(latency(), indent=1))
        return
    if sys.argv[1:] == ["fresh"]:
        print(json.dumps(dict(start=FRESH_START, table=run_fresh_schedule()), indent=1))
        return
    first, count, *names = sys.argv[1:]
    seeds = range(int(first), int(first) + int(count))
    if set(seeds) & set(range(9000, 12100)):
        sys.exit("Seeds 9000 to 12099 are reserved by the Pulse protocol")
    jobs = [(name, seed) for name in names or ALL_SCENARIOS for seed in seeds]
    with ProcessPoolExecutor(2, multiprocessing.get_context("spawn")) as pool:
        print(json.dumps(dict(seeds=[seeds[0], seeds[-1]], table=summarize(list(pool.map(run, jobs)))), indent=1))


if __name__ == "__main__":
    main()
