"""Compare hard reset vs fail-closed bounded recovery on synthetic tracking gaps and switches.

python -m experiments.mlxtime.gaps_trial 52000 24 missed
Loads unmodified decoders from git (39e2d83, 77ecb4a). Synthetic frames only.
No cameras, weights, identity recognition, retained imagery or participant files.
"""
from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing
import os
import sys
from time import perf_counter

import cv2
import numpy as np

from .fresh import HOLD
from .recovery import BoundedRecovery
from .synthetic import HEIGHT, ONSET, Scene, WIDTH, timing
from .trial import BEFORE, Guarded, Haar, LANDED, Plain, load

CONTROLS = "missed", "missed_5pct", "steady", "hiccup", "quiet", "drop"
LOSS_FAULTS = "loss", "loss_long", "loss_short_return", "miss_then_still", "loop", "partial"
SWITCH_FAULTS = (
    "handoff",
    "same_place_gap",
    "same_place_diff_miss",
    "same_place_twin_miss",
    "same_place_occluded",
    "swap",
)
ALL_SCENARIOS = CONTROLS + LOSS_FAULTS + SWITCH_FAULTS

# Fresh locked schedule (disjoint from Trial 10 dev 0-503, Pulse 9000-12099, Trial 10 final 41000-41029).
FRESH_START = 52000
FRESH_COUNTS = dict(
    missed=24,
    missed_5pct=16,
    steady=8,
    hiccup=8,
    quiet=8,
    drop=8,
    loss=12,
    loss_long=12,
    loss_short_return=12,
    miss_then_still=8,
    loop=12,
    partial=8,
    handoff=20,
    same_place_gap=20,
    same_place_diff_miss=20,
    same_place_twin_miss=16,
    same_place_occluded=12,
    swap=16,
)


def arms(detector):
    return {
        "77ecb4a": Plain(load(LANDED, detector)),
        "77ecb4a+guard": Guarded(load(LANDED, detector)),
        "39e2d83+guard": Guarded(load(BEFORE, detector)),
        "77ecb4a+recovery": Plain(BoundedRecovery(load(LANDED, detector))),
        "77ecb4a+recovery+guard": Guarded(BoundedRecovery(load(LANDED, detector))),
    }


def _other_bpm(rng, bpm):
    return bpm + int(rng.integers(24, 41)) * (1 if bpm < 84 else int(rng.choice([-1, 1])))


def stream(name, seed):
    """Yield capture time, BGR image, live person's BPM or None, and forced Haar miss flag."""
    rng = np.random.default_rng(seed)
    quiet = name == "quiet"
    scene = Scene(seed, *((.36, 0) if quiet else ()))
    bpm = int(rng.integers(60, 101))
    a = scene.person(bpm, 5)

    if name in CONTROLS:
        times, held = timing(name, rng, 42), 0
        slots = np.zeros(200, dtype=bool)
        if name == "missed":
            slots = rng.random(200) < .02
        elif name == "missed_5pct":
            slots = rng.random(200) < .05
        for i, t in enumerate(times):
            if held:
                held -= 1
            else:
                image = scene.frame(t, a)
                if name == "hiccup" and rng.random() < .01:
                    held = int(rng.integers(2, 11))
            yield t, image, bpm, bool(slots[int(t / .24)])
        return

    extra = 27 if name in ("loss_long", "loss_short_return") else 24
    times = timing("steady", rng, ONSET + extra)
    live = [scene.frame(t, a) for t in times if t < ONSET]
    later = times[len(live):]
    truth = [None] * len(later)
    misses = [False] * len(times)

    if name == "loss":
        after = [scene.frame(t, None) for t in later]
    elif name == "loss_long":
        gap = rng.uniform(.8, 2.0)
        there = later >= ONSET + gap
        after = [scene.frame(t, a if here else None) for t, here in zip(later, there)]
        truth = [bpm if here else None for here in there]
    elif name == "loss_short_return":
        gap = rng.uniform(.1, .5)
        there = later >= ONSET + gap
        after = [scene.frame(t, a if here else None) for t, here in zip(later, there)]
        truth = [bpm if here else None for here in there]
    elif name == "miss_then_still":
        # One 0.24 s detector miss immediately followed by a frozen still image.
        after = [live[-1]] * len(later)
        for idx, t in enumerate(times):
            if ONSET - .24 <= t < ONSET:
                misses[idx] = True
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
        other = _other_bpm(rng, bpm)
        empty = rng.uniform(.1, .5)
        b = scene.person(other, 155, a["skin"])
        there = later >= ONSET + empty
        after = [scene.frame(t, b if here else None) for t, here in zip(later, there)]
        truth = [other if here else None for here in there]
    elif name == "same_place_gap":
        other = _other_bpm(rng, bpm)
        empty = rng.uniform(.1, .5)
        b = dict(a, bpm=other, phase=rng.uniform(0, 2 * np.pi))
        there = later >= ONSET + empty
        after = [scene.frame(t, b if here else None) for t, here in zip(later, there)]
        truth = [other if here else None for here in there]
    elif name == "same_place_occluded":
        # Adversarial skin-toned occluder covering the face box during a 0.25-0.5 s gap
        # (guaranteed to hit at least one Haar check while keeping ROI mean RGB matched),
        # then an appearance-matched person B takes the exact same seat.
        other = _other_bpm(rng, bpm)
        empty = rng.uniform(.28, .48)
        b = dict(a, bpm=other, phase=rng.uniform(0, 2 * np.pi))
        (ax, ay), s = a["at"], a["size"]
        skin_bgr = np.float32(a["skin"][::-1])
        there = later >= ONSET + empty
        after = []
        for t, here in zip(later, there):
            if here:
                after.append(scene.frame(t, b))
            else:
                img = scene.frame(t, None).astype(np.float32)
                img[ay:ay + s, ax:ax + s] = skin_bgr + scene.rng.normal(0, 1.0, (s, s, 3)).astype(np.float32)
                after.append(np.clip(img, 0, 255).astype(np.uint8))
        truth = [other if here else None for here in there]
    elif name == "same_place_diff_miss":
        # Different synthetic person takes the same seat during a 0.24 s Haar miss (no empty frame).
        other = _other_bpm(rng, bpm)
        dx = int(rng.integers(-10, 11))
        dy = int(rng.integers(-8, 9))
        skin = np.float32([190, 145, 118]) + np.float32(rng.uniform(-15, 15))
        size = int(rng.integers(118, 138))
        ax, ay = a["at"]
        bx = int(np.clip(ax + dx, 2, WIDTH - size - 2))
        by = int(np.clip(ay + dy, 2, HEIGHT - size - 2))
        b = dict(skin=tuple(map(float, skin)), size=size, bpm=other,
                 at=(bx, by), phase=rng.uniform(0, 2 * np.pi))
        after = [scene.frame(t, b) for t in later]
        truth = [other] * len(later)
        for idx, t in enumerate(times):
            if ONSET <= t < ONSET + .24:
                misses[idx] = True
    elif name == "same_place_twin_miss":
        # Adversarial identical-appearance person replaces A during a 0.24 s Haar miss (no empty frame).
        other = _other_bpm(rng, bpm)
        b = dict(a, bpm=other, phase=rng.uniform(0, 2 * np.pi))
        after = [scene.frame(t, b) for t in later]
        truth = [other] * len(later)
        for idx, t in enumerate(times):
            if ONSET <= t < ONSET + .24:
                misses[idx] = True
    elif name == "swap":
        other = _other_bpm(rng, bpm)
        b = dict(a, bpm=other, phase=rng.uniform(0, 2 * np.pi))
        after = [scene.frame(t, b) for t in later]
        truth = [other] * len(later)
    else:
        raise ValueError(f"Unknown scenario: {name}")

    frames = live + after
    yield from zip(times, frames, [bpm] * len(live) + truth, misses)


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
            # Any reading not explained by the live person in view past the 0.55 s grace.
            bad = on & (t > ONSET + HOLD) & ~(abs(bpm - truth) <= 10)
            only = start >= 100 + ONSET - 1e-6
            # For loss_long / loss_short_return, also check premature recovery overlapping the loss.
            premature = on & (t > ONSET + HOLD) & ~only & (name in ("loss_long", "loss_short_return"))
            back = t[(t > ONSET + HOLD) & right]
            row = dict(
                ready=bool(right[(t > ONSET - 1) & (t < ONSET)].any()),
                stale_s=float(span[bad & ~only].sum()),
                new_s=float(span[bad & only].sum()),
                premature_s=float(span[premature].sum()),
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
                prem = [g["premature_s"] for g in got]
                back = [g["back_s"] for g in got if g["back_s"] is not None]
                cell[arm] = dict(
                    failed=sum(v > 0 for v in bad),
                    median_s=round(float(np.median(bad)), 2) if bad else None,
                    max_s=round(max(bad, default=0), 2),
                    stale_s=round(sum(g["stale_s"] for g in got), 2),
                    new_s=round(sum(g["new_s"] for g in got), 2),
                    premature_streams=sum(v > 0 for v in prem),
                    recovered=len(back),
                    recovery_s=round(float(np.median(back)), 2) if back else None,
                )
    return table


def latency():
    """Milliseconds per push at 640x480 with real Haar."""
    cv2.setNumThreads(1)
    scene = Scene(600)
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
