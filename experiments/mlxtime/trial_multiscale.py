"""Compare 78abd65, 78abd65+near, and 78abd65+mscale on long loops, drop bursts, and controls.

python -m experiments.mlxtime.trial_multiscale retro
python -m experiments.mlxtime.trial_multiscale prospective
python -m experiments.mlxtime.trial_multiscale latency

Loads 77ecb4a (PulseDecoder) and 78abd65 (RepeatGuard) unmodified from git.
Never opens a camera, trained weights, or participant files.
"""
from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing
import os
import sys
from time import perf_counter

import cv2
import numpy as np

from .multiscale import HOLD, MultiScaleFingerprintDetector, MultiScaleRepeatGuard
from .near import NearRepeatDetector, NearRepeatGuard
from .synthetic import ONSET, Scene, through, timing
from .trial import CBR, Haar, LANDED, load
from .trial_near import (
    CRF20_ZL,
    EXACT_BPMS,
    EXACT_COMMIT,
    PushArm,
    _resize_cycle,
    _slow_drift_frames,
    _spatial_brightness_jitter,
    exact_guard_cls,
)

# Retrospective comparator set from a0e532b (seeds 51000..51007; exposed in prior trial).
RETRO_CASES = (
    ("loop_long_75_120_cbr", 51000, 8),
    ("loop_drop10_cbr", 51000, 8),
    ("loop_short_cbr", 51000, 8),
)

# Prospective fresh scenarios (seeds 61000+, locked before any 61000+ seed is run).
PROSPECTIVE_LONG_AND_BURST = (
    ("loop_long_75_120_cbr", 8),
    ("loop_long_121_300_cbr", 8),
    ("loop_long_301_540_cbr", 8),
    ("loop_long_combo", 8),
    ("loop_drop10_cbr", 8),
    ("loop_burst_short_cbr", 8),
    ("loop_burst_long_cbr", 8),
    ("loop_burst_jitter_cbr", 8),
    ("loop_vfr_long_cbr", 8),
)
PROSPECTIVE_SHORT_AND_REC = (
    ("loop_short_cbr", 8),
    ("loop_short_combo", 8),
    ("loop5_cbr", 8),
    ("loop_vfr_framelock_cbr", 8),
)
PROSPECTIVE_PROBES = (
    ("loop_25fps_burst_cbr", 8),
    ("loop_lowtex_cbr", 8),
    ("loop_beyond20s_cbr", 8),
)
PROSPECTIVE_CONTROLS = (
    ("periodic_exact", 8),
    ("periodic_cbr", 8),
    ("periodic_lownoise", 8),
    ("steady_cbr", 8),
    ("slow_drift", 8),
    ("slow_drift_cbr", 8),
    ("fast_motion_cbr", 8),
    ("jitter", 8),
    ("spatial_jitter_live", 8),
    ("spatial_jitter_cbr", 8),
    ("quiet", 8),
    ("low_texture", 8),
    ("low_texture_cbr", 8),
    ("vfr_cbr", 8),
    ("drop_cbr", 8),
    ("burst_cbr", 8),
    ("hiccup", 8),
)
CONTROL_NAMES = {name for name, _ in PROSPECTIVE_CONTROLS}


def arms(detector):
    cls = exact_guard_cls()
    exact = PushArm(cls(load(LANDED, detector)))
    near = PushArm(NearRepeatGuard(cls(load(LANDED, detector))))
    mscale = PushArm(MultiScaleRepeatGuard(cls(load(LANDED, detector))))
    return {
        EXACT_COMMIT: exact,
        EXACT_COMMIT + "+near": near,
        EXACT_COMMIT + "+mscale": mscale,
    }


def _fast_motion_frames(scene, person, times):
    out = []
    for t in times:
        f = scene.frame(t, person)
        h, w = f.shape[:2]
        dx = 3.5 * np.sin(2 * np.pi * t / 2.5) + 1.2 * np.sin(2 * np.pi * t / 1.1)
        dy = 2.0 * np.cos(2 * np.pi * t / 3.0)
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
                frames = list(through(frames, *CBR))
            yield from zip(times, frames, [bpm] * len(times), [False] * len(times))
            return
        if name in ("low_texture", "low_texture_cbr"):
            scene = Scene(seed, gain=1.0, region_noise=0.0)
            scene.grain *= 0.1
            bpm = EXACT_BPMS[seed % len(EXACT_BPMS)]
            a = scene.person(bpm, 5)
            times = timing("steady", rng, 42)
            frames = [scene.frame(t, a) for t in times]
            if name == "low_texture_cbr":
                frames = list(through(frames, *CBR))
            yield from zip(times, frames, [bpm] * len(times), [False] * len(times))
            return
        if name in ("slow_drift", "slow_drift_cbr", "fast_motion_cbr"):
            scene = Scene(seed)
            bpm = int(rng.integers(60, 101))
            a = scene.person(bpm, 10)
            times = timing("steady", rng, 42)
            frames = (
                _fast_motion_frames(scene, a, times)
                if name == "fast_motion_cbr"
                else _slow_drift_frames(scene, a, times)
            )
            if name.endswith("_cbr"):
                frames = list(through(frames, *CBR))
            yield from zip(times, frames, [bpm] * len(times), [False] * len(times))
            return
        if name in ("spatial_jitter_live", "spatial_jitter_cbr"):
            scene = Scene(seed)
            bpm = int(rng.integers(60, 101))
            a = scene.person(bpm, 5)
            times = timing("jitter", rng, 42)
            frames = [scene.frame(t, a) for t in times]
            if name == "spatial_jitter_cbr":
                frames = list(through(frames, *CBR))
            frames = _spatial_brightness_jitter(frames, seed + 80001)
            yield from zip(times, frames, [bpm] * len(times), [False] * len(times))
            return

        quiet = name == "quiet"
        scene = Scene(seed, *((0.36, 0) if quiet else ()))
        bpm = int(rng.integers(60, 101))
        a = scene.person(bpm, 5)
        timing_kind = name.removesuffix("_cbr")
        if timing_kind == "steady":
            timing_kind = "steady"
        times = timing(timing_kind, rng, 42)
        frames, held = [], 0
        for t in times:
            if held:
                held -= 1
            else:
                image = scene.frame(t, a)
                if name == "hiccup" and rng.random() < 0.01:
                    held = int(rng.integers(2, 11))
            frames.append(image)
        if name.endswith("_cbr"):
            frames = list(through(frames, *CBR))
        yield from zip(times, frames, [bpm] * len(times), [False] * len(times))
        return

    # Fault and boundary-probe scenarios.
    if name == "loop_25fps_burst_cbr":
        scene = Scene(seed)
        bpm = int(rng.integers(60, 101))
        a = scene.person(bpm, 5)
        times = np.arange(round((ONSET + 24) * 25)) / 25.0
        live = [scene.frame(t, a) for t in times if t < ONSET]
        later = times[len(live):]
        tail_len = int(rng.integers(75, 201))  # 3.0..8.0 s at 25 fps.
        tail = live[-tail_len:]
        after = [tail[i % len(tail)] for i in range(len(later))]
        frames = list(through(live + after, *CBR))
        truth = [None] * len(later)
        keep = [True] * len(live)
        phase = float(rng.uniform(0.0, 1.4))
        for t in later:
            keep.append(((t - ONSET + phase) % 1.4) >= 0.35)
        times = np.array([t for t, k in zip(times, keep) if k])
        frames = [f for f, k in zip(frames, keep) if k]
        truth = [v for v, k in zip(truth, keep[len(live):]) if k]
        all_truth = [bpm] * len(live) + truth
        yield from zip(times, frames, all_truth, [False] * len(times))
        return

    if name == "loop_lowtex_cbr":
        scene = Scene(seed, gain=1.0, region_noise=0.0)
        scene.grain *= 0.25
    else:
        scene = Scene(seed)
    bpm = int(rng.integers(60, 101))
    a = scene.person(bpm, 5)
    total = ONSET + (27 if name == "loop5_cbr" else 24)
    times = timing("steady", rng, total)
    live = [scene.frame(t, a) for t in times if t < ONSET]
    later = times[len(live):]
    truth = [None] * len(later)

    if name in ("loop_short_cbr", "loop_short_combo", "loop5_cbr", "loop_drop10_cbr", "loop_burst_short_cbr"):
        tail_len = int(rng.integers(11, 61))
    elif name == "loop_long_75_120_cbr":
        tail_len = int(rng.integers(75, 121))
    elif name == "loop_long_121_300_cbr":
        tail_len = int(rng.integers(121, 301))
    elif name == "loop_long_301_540_cbr":
        tail_len = int(rng.integers(301, 541))
    elif name == "loop_long_combo":
        tail_len = int(rng.integers(75, 301))
    elif name in ("loop_burst_long_cbr", "loop_burst_jitter_cbr", "loop_vfr_long_cbr", "loop_vfr_framelock_cbr"):
        tail_len = int(rng.integers(75, 241))
    elif name == "loop_lowtex_cbr":
        tail_len = int(rng.integers(75, 181))
    elif name == "loop_beyond20s_cbr":
        tail_len = int(rng.integers(620, 651))
    else:
        raise ValueError(f"Unknown scenario: {name}")

    tail = live[-tail_len:]
    after = [tail[i % len(tail)] for i in range(len(later))]
    if name == "loop5_cbr":
        back = int(np.searchsorted(later, ONSET + 5))
        after[back:] = [scene.frame(t, a) for t in later[back:]]
        truth[back:] = [bpm] * len(later[back:])

    frames = list(through(live + after, *CBR))

    if name in ("loop_short_combo", "loop_long_combo"):
        frames = _resize_cycle(frames)
        frames = _spatial_brightness_jitter(frames, seed + 70003)
        jr = np.random.default_rng(seed + 70004)
        times = times + np.r_[0, jr.uniform(-0.012, 0.012, len(times) - 1)]
    elif name == "loop_drop10_cbr":
        dr = np.random.default_rng(seed + 70005)
        keep = [True] * len(live) + [bool(dr.random() > 0.10) for _ in range(len(later))]
        times = np.array([t for t, k in zip(times, keep) if k])
        frames = [f for f, k in zip(frames, keep) if k]
        truth = [v for v, k in zip(truth, keep[len(live):]) if k]
    elif name in ("loop_burst_short_cbr", "loop_burst_long_cbr", "loop_burst_jitter_cbr"):
        keep = [True] * len(live)
        phase = float(rng.uniform(0.0, 1.4))
        for t in later:
            keep.append(((t - ONSET + phase) % 1.4) >= 0.35)
        times = np.array([t for t, k in zip(times, keep) if k])
        frames = [f for f, k in zip(frames, keep) if k]
        truth = [v for v, k in zip(truth, keep[len(live):]) if k]
        if name == "loop_burst_jitter_cbr":
            frames = _spatial_brightness_jitter(frames, seed + 70006)
            jr = np.random.default_rng(seed + 70007)
            times = times + np.r_[0, jr.uniform(-0.012, 0.012, len(times) - 1)]
    elif name == "loop_vfr_long_cbr":
        keep = [True] * len(live)
        for idx, t in enumerate(later):
            keep.append(((t - ONSET) % 6.0 < 3.0) or (idx % 2 == 0))
        times = np.array([t for t, k in zip(times, keep) if k])
        frames = [f for f, k in zip(frames, keep) if k]
        truth = [v for v, k in zip(truth, keep[len(live):]) if k]
    elif name == "loop_vfr_framelock_cbr":
        # Frame-locked loop: timestamps alternate 30 fps / 15 fps every 45 frames after onset.
        ts_after = ONSET + np.cumsum([1.0 / 15.0 if (i // 45) % 2 == 1 else 1.0 / 30.0 for i in range(len(later))])
        times = np.concatenate([times[:len(live)], ts_after])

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
    span = np.diff(t, append=t[-1] + 1.0 / 30.0)
    result = dict(scenario=name, seed=seed)
    numbers = {arm: np.nan_to_num(np.array(rows)[:, 0]) for arm, rows in shown.items()}

    for arm, rows in shown.items():
        bpm, start, _ = np.array(rows).T
        on, right = np.isfinite(bpm), np.abs(bpm - truth) <= 5
        guard_obj = tested[arm].obj
        if name in CONTROL_NAMES:
            after = t >= 20.5
            row = dict(
                right=float(span[after & right].sum() / span[after].sum()),
                wrong_s=float(span[on & ~(np.abs(bpm - truth) <= 10)].sum()),
                flips=int(np.count_nonzero(np.diff(on[after].astype(int)))),
                changed=int((numbers[arm] != numbers[EXACT_COMMIT]).sum()),
            )
            if hasattr(guard_obj, "triggers"):
                row["triggers"] = int(guard_obj.triggers)
                row["blocked_frames"] = int(guard_obj.blocked_frames)
        else:
            bad = on & (t > ONSET + HOLD) & ~(np.abs(bpm - truth) <= 10)
            only = start >= 100.0 + ONSET - 1e-6
            back = t[(t > ONSET + HOLD) & right]
            late2 = on & (t > ONSET + 2.0) & ~(np.abs(bpm - truth) <= 10)
            late3 = on & (t > ONSET + 3.0) & ~(np.abs(bpm - truth) <= 10)
            row = dict(
                ready=bool(right[(t > ONSET - 1) & (t < ONSET)].any()),
                stale_s=float(span[bad & ~only].sum()),
                new_s=float(span[bad & only].sum()),
                over_2s=float(span[late2].sum()),
                over_3s=float(span[late3].sum()),
                back_s=float(back[0] - ONSET) if len(back) else None,
            )
            if hasattr(guard_obj, "triggers"):
                row["triggers"] = int(guard_obj.triggers)
            if hasattr(guard_obj, "scale_hits"):
                row["scale_hits"] = dict(guard_obj.scale_hits)
        result[arm] = row
    return result


def summarize(rows):
    table = {}
    for name in dict.fromkeys(r["scenario"] for r in rows):
        group = [r for r in rows if r["scenario"] == name]
        ready = group if name in CONTROL_NAMES else [r for r in group if r[EXACT_COMMIT]["ready"]]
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
                over3 = [g["over_3s"] for g in got]
                back = [g["back_s"] for g in got if g["back_s"] is not None]
                entry = dict(
                    failed_055=sum(v > 0 for v in bad),
                    failed_2s=sum(v > 0 for v in over2),
                    failed_3s=sum(v > 0 for v in over3),
                    median_s=round(float(np.median(bad)), 2) if bad else None,
                    max_s=round(max(bad, default=0), 2),
                    stale_s=round(sum(g["stale_s"] for g in got), 2),
                    new_s=round(sum(g["new_s"] for g in got), 2),
                    recovered=len(back),
                    recovery_s=round(float(np.median(back)), 2) if back else None,
                )
                if got and "triggers" in got[0]:
                    entry["triggered_streams"] = sum(g["triggers"] > 0 for g in got)
                if got and "scale_hits" in got[0]:
                    agg = {}
                    for g in got:
                        for k, v in g["scale_hits"].items():
                            agg[k] = agg.get(k, 0) + v
                    entry["scale_hits"] = agg
                cell[arm] = entry
    return table


def latency_and_memory():
    """Measure fixed detector RAM (KB) and per-frame latency (ms) at 640x480."""
    cv2.setNumThreads(1)
    scene = Scene(0)
    a = scene.person(72, 90)
    frames = [cv2.resize(scene.frame(i / 30.0, a), (640, 480)) for i in range(900)]
    near_det = NearRepeatDetector()
    mscale_det = MultiScaleFingerprintDetector()
    near_bytes = sum(v.nbytes for v in near_det.__dict__.values() if isinstance(v, np.ndarray))
    mscale_bytes = mscale_det.memory_bytes()
    result = dict(
        load_average=round(os.getloadavg()[0], 1),
        memory_kb=dict(
            near_detector=round(near_bytes / 1024.0, 1),
            mscale_detector=round(mscale_bytes / 1024.0, 1),
        ),
    )

    spent_near = []
    for f in frames:
        t0 = perf_counter()
        near_det.step(f)
        spent_near.append(1000.0 * (perf_counter() - t0))
    result["near_detector_only"] = dict(
        zip(("p50", "p95", "p99", "max"), np.percentile(spent_near[300:], [50, 95, 99, 100]).round(3).tolist())
    )

    spent_ms = []
    for i, f in enumerate(frames):
        t0 = perf_counter()
        mscale_det.step(f, i / 30.0)
        spent_ms.append(1000.0 * (perf_counter() - t0))
    result["mscale_detector_only"] = dict(
        zip(("p50", "p95", "p99", "max"), np.percentile(spent_ms[300:], [50, 95, 99, 100]).round(3).tolist())
    )

    for arm, runner in arms(None).items():
        spent = []
        for i, f in enumerate(frames):
            t0 = perf_counter()
            runner.show(f, i / 30.0)
            spent.append(1000.0 * (perf_counter() - t0))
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
        print(json.dumps(latency_and_memory(), indent=1))
        return
    if cmd == ["retro"]:
        jobs = [(name, s) for name, start, count in RETRO_CASES for s in range(start, start + count)]
        print(json.dumps(dict(group="retrospective_51000", table=run_jobs(jobs)), indent=1))
        return
    if cmd == ["prospective"]:
        start = 61000
        jobs = (
            [(name, s) for name, n in PROSPECTIVE_LONG_AND_BURST for s in range(start, start + n)]
            + [(name, s) for name, n in PROSPECTIVE_SHORT_AND_REC for s in range(start, start + n)]
            + [(name, s) for name, n in PROSPECTIVE_PROBES for s in range(start, start + n)]
            + [(name, s) for name, n in PROSPECTIVE_CONTROLS for s in range(start, start + n)]
        )
        print(json.dumps(dict(group="prospective_61000", table=run_jobs(jobs)), indent=1))
        return
    if len(cmd) >= 2:
        first, count, *names = cmd
        seeds = range(int(first), int(first) + int(count))
        all_names = [
            n for n, _ in PROSPECTIVE_LONG_AND_BURST + PROSPECTIVE_SHORT_AND_REC + PROSPECTIVE_PROBES + PROSPECTIVE_CONTROLS
        ]
        jobs = [(name, s) for name in (names or all_names) for s in seeds]
        print(json.dumps(dict(seeds=[seeds[0], seeds[-1]], table=run_jobs(jobs)), indent=1))
        return
    sys.exit("Usage: trial_multiscale.py [retro | prospective | latency | <seed> <count> [scenarios...]]")


if __name__ == "__main__":
    main()
