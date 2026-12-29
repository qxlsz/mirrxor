"""Compare 77ecb4a, 78abd65 exact RepeatGuard, and NearRepeatGuard on synthetic streams.

python -m experiments.mlxtime.trial_near retro
python -m experiments.mlxtime.trial_near prospective
python -m experiments.mlxtime.trial_near latency

Loads 77ecb4a (PulseDecoder) and 78abd65 (RepeatGuard) unmodified from git.
Never opens a camera, trained weights, or participant files.
"""
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from types import ModuleType

import cv2
import numpy as np

from .near import HOLD, NearRepeatDetector, NearRepeatGuard
from .synthetic import ONSET, Scene, through, timing
from .trial import CBR, Haar, LANDED, Plain, load

EXACT_COMMIT = "78abd65"
CRF20_ZL = "-c:v libx264 -preset fast -tune zerolatency -crf 20 -g 30".split()

# Prospective fresh scenarios (locked before any 51000+ seed is run).
PROSPECTIVE_FAULTS = (
    ("loop_cbr", 12),
    ("loop_crf20", 8),
    ("loop_resize", 8),
    ("loop_up640", 8),
    ("loop_jitter", 8),
    ("loop_combo", 12),
    ("loop5_cbr", 8),
    ("still_cbr", 8),
)
PROSPECTIVE_PROBES = (
    ("loop_drop10_cbr", 8),
    ("loop_long_cbr", 8),
)
PROSPECTIVE_CONTROLS = (
    ("periodic_exact", 8),
    ("periodic_cbr", 8),
    ("periodic_lownoise", 8),
    ("steady", 8),
    ("steady_cbr", 8),
    ("quiet", 8),
    ("slow_drift", 8),
    ("slow_drift_cbr", 8),
    ("vfr", 8),
    ("drop", 8),
    ("burst", 8),
    ("jitter", 8),
    ("hiccup", 8),
    ("missed", 8),
)
RETRO_CASES = (
    ("loop_cbr", 41000, 8),
    ("still_cbr", 41000, 8),
)
CONTROL_NAMES = {name for name, _ in PROSPECTIVE_CONTROLS}
EXACT_BPMS = (72, 75, 90, 100)  # Exact integer periods at 30 fps: 25, 24, 20, 18 frames.


@lru_cache
def exact_guard_cls(commit=EXACT_COMMIT):
    """Load RepeatGuard unmodified from git without touching any app files."""
    src = subprocess.run(["git", "show", f"{commit}:mac_app/capture.py"],
                         check=True, text=True, capture_output=True,
                         cwd=Path(__file__).parent).stdout
    mod = ModuleType("mac_app_capture_" + commit)
    exec(compile(src, f"{commit}:mac_app/capture.py", "exec"), mod.__dict__)
    return mod.RepeatGuard


class PushArm:
    def __init__(self, obj):
        self.obj = obj
        self.show = obj.push


def arms(detector):
    cls = exact_guard_cls()
    base = Plain(load(LANDED, detector))
    exact = PushArm(cls(load(LANDED, detector)))
    near = PushArm(NearRepeatGuard(cls(load(LANDED, detector))))
    return {LANDED: base, EXACT_COMMIT: exact, EXACT_COMMIT + "+near": near}


def _resize_cycle(frames, mid=(240, 180)):
    h, w = frames[0].shape[:2]
    return [cv2.resize(cv2.resize(f, mid, interpolation=cv2.INTER_AREA),
                       (w, h), interpolation=cv2.INTER_LINEAR) for f in frames]


def _spatial_brightness_jitter(frames, seed, max_shift=.35, max_gain=.8):
    jr = np.random.default_rng(seed)
    h, w = frames[0].shape[:2]
    out = []
    for f in frames:
        dx, dy = jr.uniform(-max_shift, max_shift, 2)
        m = np.float32([[1, 0, dx], [0, 1, dy]])
        warped = cv2.warpAffine(f, m, (w, h), borderMode=cv2.BORDER_REFLECT)
        shifted = np.clip(warped.astype(np.float32) + jr.uniform(-max_gain, max_gain), 0, 255)
        out.append(shifted.astype(np.uint8))
    return out


def _slow_drift_frames(scene, person, times):
    out = []
    for t in times:
        f = scene.frame(t, person)
        h, w = f.shape[:2]
        dx = 1.0 * np.sin(2 * np.pi * t / 5.0)
        dy = 0.7 * np.cos(2 * np.pi * t / 6.0)
        m = np.float32([[1, 0, dx], [0, 1, dy]])
        out.append(cv2.warpAffine(f, m, (w, h), borderMode=cv2.BORDER_REFLECT))
    return out


def stream(name, seed):
    """Yield (capture_time, frame_bgr, truth_bpm_or_None, detector_missed)."""
    rng = np.random.default_rng(seed)
    if name in CONTROL_NAMES:
        if name in ("periodic_exact", "periodic_cbr", "periodic_lownoise"):
            if name == "periodic_lownoise":
                scene = Scene(seed, gain=1.0, region_noise=0.0)
                scene.grain *= 0.2
            else:
                scene = Scene(seed)
            bpm = EXACT_BPMS[seed % len(EXACT_BPMS)]
            a = scene.person(bpm, 5)
            times = timing("steady", rng, 42)
            frames = [scene.frame(t, a) for t in times]
            if name == "periodic_cbr":
                frames = through(frames, *CBR)
            yield from zip(times, frames, [bpm] * len(times), [False] * len(times))
            return
        if name in ("slow_drift", "slow_drift_cbr"):
            scene = Scene(seed)
            bpm = int(rng.integers(60, 101))
            a = scene.person(bpm, 10)
            times = timing("steady", rng, 42)
            frames = _slow_drift_frames(scene, a, times)
            if name == "slow_drift_cbr":
                frames = through(frames, *CBR)
            yield from zip(times, frames, [bpm] * len(times), [False] * len(times))
            return
        quiet = name == "quiet"
        scene = Scene(seed, *((.36, 0) if quiet else ()))
        bpm = int(rng.integers(60, 101))
        a = scene.person(bpm, 5)
        timing_kind = "steady" if name == "steady_cbr" else name
        times = timing(timing_kind, rng, 42)
        missing = rng.random(200) < (.02 if name == "missed" else 0)
        frames, held = [], 0
        for t in times:
            if held:
                held -= 1
            else:
                image = scene.frame(t, a)
                if name == "hiccup" and rng.random() < .01:
                    held = int(rng.integers(2, 11))
            frames.append(image)
        if name == "steady_cbr":
            frames = through(frames, *CBR)
        for t, image in zip(times, frames):
            yield t, image, bpm, bool(missing[int(t / .24)])
        return

    # Fault and limit-probe scenarios.
    scene = Scene(seed)
    bpm = int(rng.integers(60, 101))
    a = scene.person(bpm, 5)
    total = ONSET + (27 if name == "loop5_cbr" else 24)
    times = timing("steady", rng, total)
    live = [scene.frame(t, a) for t in times if t < ONSET]
    later = times[len(live):]
    truth = [None] * len(later)

    if name == "still_cbr":
        after = [live[-1]] * len(later)
    elif name == "loop_long_cbr":
        tail_len = int(rng.integers(75, 121))
        tail = live[-tail_len:]
        after = [tail[i % len(tail)] for i in range(len(later))]
    else:
        tail_len = int(rng.integers(11, 61))
        tail = live[-tail_len:]
        after = [tail[i % len(tail)] for i in range(len(later))]
        if name == "loop5_cbr":
            back = int(np.searchsorted(later, ONSET + 5))
            after[back:] = [scene.frame(t, a) for t in later[back:]]
            truth[back:] = [bpm] * len(later[back:])

    frames = live + after
    if name == "loop_crf20":
        frames = list(through(frames, *CRF20_ZL))
    else:
        frames = list(through(frames, *CBR))

    if name == "loop_resize":
        frames = _resize_cycle(frames)
    elif name == "loop_up640":
        frames = [cv2.resize(f, (640, 480), interpolation=cv2.INTER_LINEAR) for f in frames]
    elif name == "loop_jitter":
        frames = _spatial_brightness_jitter(frames, seed + 70001)
        jr = np.random.default_rng(seed + 70002)
        times = times + np.r_[0, jr.uniform(-.012, .012, len(times) - 1)]
    elif name == "loop_combo":
        frames = _resize_cycle(frames)
        frames = _spatial_brightness_jitter(frames, seed + 70003)
        jr = np.random.default_rng(seed + 70004)
        times = times + np.r_[0, jr.uniform(-.012, .012, len(times) - 1)]
    elif name == "loop_drop10_cbr":
        dr = np.random.default_rng(seed + 70005)
        keep = [True] * len(live) + [bool(dr.random() > .10) for _ in range(len(later))]
        times = np.array([t for t, k in zip(times, keep) if k])
        frames = [f for f, k in zip(frames, keep) if k]
        truth = [v for v, k in zip(truth, keep[len(live):]) if k]

    all_truth = [bpm] * len(live) + truth
    yield from zip(times, frames, all_truth, [False] * len(times))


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
        for arm, runner in tested.items():
            r = runner.show(image, 100.0 + t)
            shown[arm].append([
                np.nan if r[k] is None else float(r[k])
                for k in ("bpm", "window_start", "reading_id")
            ])
    t, truth = np.array(times), np.array(truths)
    span = np.diff(t, append=t[-1] + 1 / 30)
    result = dict(scenario=name, seed=seed)
    numbers = {arm: np.nan_to_num(np.array(rows)[:, 0]) for arm, rows in shown.items()}
    near_guard = tested[EXACT_COMMIT + "+near"].obj

    for arm, rows in shown.items():
        bpm, start, count = np.array(rows).T
        on, right = np.isfinite(bpm), np.abs(bpm - truth) <= 5
        if name in CONTROL_NAMES:
            after = t >= 20.5
            row = dict(
                right=float(span[after & right].sum() / span[after].sum()),
                wrong_s=float(span[on & ~(np.abs(bpm - truth) <= 10)].sum()),
                flips=int(np.count_nonzero(np.diff(on[after].astype(int)))),
                changed=int((numbers[arm] != numbers[EXACT_COMMIT]).sum()),
            )
            if arm == EXACT_COMMIT + "+near":
                row["triggers"] = int(near_guard.triggers)
                row["blocked_frames"] = int(near_guard.blocked_frames)
        else:
            bad = on & (t > ONSET + HOLD) & ~(np.abs(bpm - truth) <= 10)
            only = start >= 100.0 + ONSET - 1e-6
            back = t[(t > ONSET + HOLD) & right]
            late2 = on & (t > ONSET + 2.0) & ~(np.abs(bpm - truth) <= 10)
            row = dict(
                ready=bool(right[(t > ONSET - 1) & (t < ONSET)].any()),
                stale_s=float(span[bad & ~only].sum()),
                new_s=float(span[bad & only].sum()),
                over_2s=float(span[late2].sum()),
                back_s=float(back[0] - ONSET) if len(back) else None,
            )
            if arm == EXACT_COMMIT + "+near":
                row["triggers"] = int(near_guard.triggers)
        result[arm] = row
    return result


def summarize(rows):
    table = {}
    for name in dict.fromkeys(r["scenario"] for r in rows):
        group = [r for r in rows if r["scenario"] == name]
        ready = group if name in CONTROL_NAMES else [r for r in group if r[LANDED]["ready"]]
        seeds = [r["seed"] for r in group]
        cell = table[name] = dict(seeds=[min(seeds), max(seeds)], streams=len(group), eligible=len(ready))
        for arm in (k for k in group[0] if k not in ("scenario", "seed")):
            got = [r[arm] for r in ready]
            if name in CONTROL_NAMES:
                entry = dict(
                    right_share=round(float(np.mean([g["right"] for g in got])), 4),
                    worst_share=round(min(g["right"] for g in got), 4),
                    wrong_s=round(sum(g["wrong_s"] for g in got), 2),
                    flips=sum(g["flips"] for g in got),
                    changed_vs_exact=sum(g["changed"] for g in got),
                )
                if "triggers" in got[0]:
                    entry["false_stop_streams"] = sum(g["triggers"] > 0 for g in got)
                    entry["total_triggers"] = sum(g["triggers"] for g in got)
                    entry["blocked_frames"] = sum(g["blocked_frames"] for g in got)
                cell[arm] = entry
            else:
                bad = [g["stale_s"] + g["new_s"] for g in got]
                over2 = [g["over_2s"] for g in got]
                back = [g["back_s"] for g in got if g["back_s"] is not None]
                entry = dict(
                    failed_055=sum(v > 0 for v in bad),
                    failed_2s=sum(v > 0 for v in over2),
                    median_s=round(float(np.median(bad)), 2) if bad else None,
                    max_s=round(max(bad, default=0), 2),
                    stale_s=round(sum(g["stale_s"] for g in got), 2),
                    new_s=round(sum(g["new_s"] for g in got), 2),
                    recovered=len(back),
                    recovery_s=round(float(np.median(back)), 2) if back else None,
                )
                if got and "triggers" in got[0]:
                    entry["triggered_streams"] = sum(g["triggers"] > 0 for g in got)
                cell[arm] = entry
    return table


def latency():
    """Milliseconds per push on 640x480 frames: standalone detector and full guarded pipeline."""
    cv2.setNumThreads(1)
    scene = Scene(0)
    a = scene.person(72, 90)
    frames = [cv2.resize(scene.frame(i / 30, a), (640, 480)) for i in range(900)]
    result = dict(load_average=round(os.getloadavg()[0], 1))

    # 1. Standalone NearRepeatDetector overhead (excluding decoder & Haar).
    det = NearRepeatDetector()
    spent = []
    for f in frames:
        t0 = perf_counter()
        det.step(f)
        spent.append(1000 * (perf_counter() - t0))
    result["near_detector_only"] = dict(
        zip(("p50", "p95", "p99", "max"), np.percentile(spent[300:], [50, 95, 99, 100]).round(3).tolist())
    )

    # 2. Full push with real Haar + MLX Metal ranker across all three arms.
    for arm, runner in arms(None).items():
        spent = []
        for i, f in enumerate(frames):
            t0 = perf_counter()
            runner.show(f, i / 30)
            spent.append(1000 * (perf_counter() - t0))
        result[arm] = dict(
            zip(("p50", "p95", "p99", "max"), np.percentile(spent[600:], [50, 95, 99, 100]).round(3).tolist())
        )
    return result


def run_jobs(jobs):
    for _, seed in jobs:
        if 9000 <= seed <= 12099:
            sys.exit("Seeds 9000 to 12099 are reserved by the Pulse protocol")
    with ProcessPoolExecutor(2, multiprocessing.get_context("spawn")) as pool:
        return summarize(list(pool.map(run, jobs)))


def main():
    cmd = sys.argv[1:]
    if cmd == ["latency"]:
        print(json.dumps(latency(), indent=1))
        return
    if cmd == ["retro"]:
        jobs = [(name, s) for name, start, count in RETRO_CASES for s in range(start, start + count)]
        print(json.dumps(dict(group="retrospective_41000", table=run_jobs(jobs)), indent=1))
        return
    if cmd == ["prospective"]:
        start = 51000
        jobs = (
            [(name, s) for name, n in PROSPECTIVE_FAULTS for s in range(start, start + n)]
            + [(name, s) for name, n in PROSPECTIVE_PROBES for s in range(start, start + n)]
            + [(name, s) for name, n in PROSPECTIVE_CONTROLS for s in range(start, start + n)]
        )
        print(json.dumps(dict(group="prospective_51000", table=run_jobs(jobs)), indent=1))
        return
    if len(cmd) >= 2:
        first, count, *names = cmd
        seeds = range(int(first), int(first) + int(count))
        all_names = [n for n, _ in PROSPECTIVE_FAULTS + PROSPECTIVE_PROBES + PROSPECTIVE_CONTROLS]
        jobs = [(name, s) for name in (names or all_names) for s in seeds]
        print(json.dumps(dict(seeds=[seeds[0], seeds[-1]], table=run_jobs(jobs)), indent=1))
        return
    sys.exit("Usage: trial_near.py [retro | prospective | latency | <seed> <count> [scenarios...]]")


if __name__ == "__main__":
    main()
