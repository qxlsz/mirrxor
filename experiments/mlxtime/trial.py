"""Compare decoder versions on synthetic freezes, loops, face switches and uneven timing.

python -m experiments.mlxtime.trial 41000 20 still loop > part.json
Loads both decoder versions from git. Never opens a camera, weights or participant files.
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

from .fresh import FreshDecoder, HOLD
from .synthetic import ONSET, Scene, through, timing

BEFORE, LANDED = "39e2d83", "77ecb4a"
# Mean amplitude spectrum over the seven feature groups. Stands in for the withheld weights.
RANKER = np.tile(np.float32([1, 1, 0, 1, 0]) / 21, 7)
FAULTS = "still", "loop", "loop5", "partial", "still_cbr", "loop_cbr", "handoff", "swap"
CONTROLS = "steady", "vfr", "drop", "burst", "jitter", "hiccup", "missed", "quiet", "resent"
CBR = ("-c:v libx264 -preset fast -tune zerolatency -g 30 "
       "-b:v 300k -maxrate 300k -bufsize 150k").split()


@lru_cache
def module(commit):
    package = ModuleType("macpulse_" + commit)
    package.__path__ = []
    sys.modules[package.__name__] = package
    for name in ("features", "weights", "decoder"):
        source = subprocess.run(["git", "show", f"{commit}:macpulse/{name}.py"], check=True, text=True,
                                capture_output=True, cwd=Path(__file__).parent).stdout
        code = ModuleType(f"{package.__name__}.{name}")
        code.__package__ = package.__name__
        sys.modules[code.__name__] = code
        exec(compile(source, f"{commit}:macpulse/{name}.py", "exec"), code.__dict__)
        setattr(package, name, code)
    code.load_weights = lambda _: RANKER
    return code


def load(commit, detector=None):
    """The unmodified PulseDecoder from a commit, with the stand-in ranker."""
    decoder = module(commit).PulseDecoder(None)
    decoder.detector = detector or decoder.detector
    return decoder


class Haar:
    """OpenCV's real cascade, run once per image and shared by every arm."""
    missed = False

    def __init__(self):
        self.cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        self.found = None

    def next(self, missed):
        self.found, self.missed = None, missed

    def detectMultiScale(self, *args, **kwargs):
        if self.found is None:
            self.found = self.cascade.detectMultiScale(*args, **kwargs)
        return () if self.missed else self.found


class Plain:
    def __init__(self, decoder):
        self.show = decoder.push


class Guarded(FreshDecoder):
    def show(self, frame, t):
        self.push(frame, t)
        return self.read(t)


def arms(detector):
    return {commit + suffix: kind(load(commit, detector)) for commit in (BEFORE, LANDED)
            for suffix, kind in (("", Plain), ("+guard", Guarded))}


def stream(name, seed):
    """Yield capture time, image, rate of the live person in view or None, and detector dropout."""
    rng = np.random.default_rng(seed)
    quiet = name == "quiet"
    scene = Scene(seed, *((.36, 0) if quiet else ()))
    bpm = int(rng.integers(60, 101))
    a = scene.person(bpm, 5)
    if name in CONTROLS:
        times, held = timing(name, rng, 42), 0
        missing = rng.random(200) < (.02 if name == "missed" else 0)
        # A sensor slower than its feed. The feed fills in by sending images again.
        sensor = (15, 24, 25)[seed % 3]
        drawn = np.floor(times*sensor + 1e-6) / sensor if name == "resent" else times
        for i, t in enumerate(times):
            if held:
                held -= 1
            elif i == 0 or drawn[i] != drawn[i-1]:
                image = scene.frame(drawn[i], a)
                if name == "hiccup" and rng.random() < .01:
                    held = int(rng.integers(2, 11))  # At most 0.33 s of repeats, then a new image.
            yield t, image, bpm, missing[int(t/.24)]
        return
    times = timing(name, rng, ONSET + (27 if name == "loop5" else 24))
    live = [scene.frame(t, a) for t in times if t < ONSET]
    later = times[len(live):]
    truth = [None] * len(later)
    if name.startswith("still"):
        after = [live[-1]] * len(later)
    elif name.startswith("loop"):
        tail = live[-int(rng.integers(11, 61)):]
        after = [tail[i % len(tail)] for i in range(len(later))]
        if name == "loop5":
            back = int(np.searchsorted(later, ONSET+5))
            after[back:] = [scene.frame(t, a) for t in later[back:]]
            truth[back:] = [bpm] * len(later[back:])
    elif name == "partial":
        (x, y), s = a["at"], a["size"]
        area = np.s_[max(0, y-30):y+s+30, max(0, x-30):x+s+30]
        after = [scene.frame(t, a) for t in later]
        for image in after:
            image[area] = live[-1][area]
    else:
        # A new person with the same skin tone and a clearly different rate.
        other = bpm + int(rng.integers(24, 41)) * (1 if bpm < 84 else rng.choice([-1, 1]))
        empty = rng.uniform(.1, .5) if name == "handoff" else 0
        b = (scene.person(other, 155, a["skin"]) if name == "handoff"
             else dict(a, bpm=other, phase=rng.uniform(0, 2*np.pi)))
        there = later >= ONSET + empty
        after = [scene.frame(t, b if here else None) for t, here in zip(later, there)]
        truth = [other if here else None for here in there]
    frames = live + after
    if name.endswith("cbr"):
        frames = through(frames, *CBR)
    yield from zip(times, frames, [bpm]*len(live) + truth, [False]*len(times))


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
            r = decoder.show(image, 100+t)
            shown[arm].append([np.nan if r[k] is None else r[k] for k in ("bpm", "window_start", "reading_id")])
    t, truth = np.array(times), np.array(truths)
    span = np.diff(t, append=t[-1] + 1/30)
    result = dict(scenario=name, seed=seed)
    numbers = {arm: np.nan_to_num(np.array(rows)[:, 0]) for arm, rows in shown.items()}
    for arm, rows in shown.items():
        bpm, start, count = np.array(rows).T
        on, right = np.isfinite(bpm), abs(bpm-truth) <= 5
        changes = t[np.flatnonzero(np.diff(count) > 0) + 1]
        if name in CONTROLS:
            after = t >= 20.5
            gaps = np.diff(changes)
            row = dict(right=float(span[after & right].sum() / span[after].sum()),
                       wrong_s=float(span[on & ~(abs(bpm-truth) <= 10)].sum()),
                       flips=int(np.count_nonzero(np.diff(on[after].astype(int)))),
                       changed=int((numbers[arm] != numbers[arm.removesuffix("+guard")]).sum()),
                       interval=[float(v) for v in (gaps.min(), np.median(gaps), gaps.max())] if len(gaps) else None)
        else:
            # A number that no live person in view explains, after the decoder's own tolerance.
            bad = on & (t > ONSET+HOLD) & ~(abs(bpm-truth) <= 10)
            only = start >= 100+ONSET-1e-6
            back = t[(t > ONSET+HOLD) & right]
            row = dict(ready=bool(right[(t > ONSET-1) & (t < ONSET)].any()),
                       stale_s=float(span[bad & ~only].sum()), new_s=float(span[bad & only].sum()),
                       back_s=float(back[0]-ONSET) if len(back) else None)
        result[arm] = row
    return result


def summarize(rows):
    table = {}
    for name in dict.fromkeys(r["scenario"] for r in rows):
        group = [r for r in rows if r["scenario"] == name]
        # A stream can only show a stale number if the original decoder was reading.
        ready = group if name in CONTROLS else [r for r in group if r[BEFORE]["ready"]]
        cell = table[name] = dict(streams=len(group), eligible=len(ready))
        for arm in (k for k in group[0] if k not in ("scenario", "seed")):
            got = [r[arm] for r in ready]
            if name in CONTROLS:
                spans = [g["interval"] for g in got if g["interval"]]
                cell[arm] = dict(right_share=round(float(np.mean([g["right"] for g in got])), 3),
                                 worst_share=round(min(g["right"] for g in got), 3),
                                 wrong_s=round(sum(g["wrong_s"] for g in got), 2),
                                 flips=sum(g["flips"] for g in got), changed=sum(g["changed"] for g in got),
                                 interval_s=[round(f(v), 3) for f, v in zip((min, np.median, max), zip(*spans))] if spans else None)
            else:
                bad = [g["stale_s"] + g["new_s"] for g in got]
                back = [g["back_s"] for g in got if g["back_s"] is not None]
                cell[arm] = dict(failed=sum(v > 0 for v in bad), median_s=round(float(np.median(bad)), 2) if bad else None,
                                 max_s=round(max(bad, default=0), 2),
                                 stale_s=round(sum(g["stale_s"] for g in got), 2),
                                 new_s=round(sum(g["new_s"] for g in got), 2),
                                 recovered=len(back), recovery_s=round(float(np.median(back)), 2) if back else None)
    return table


def latency():
    """Milliseconds per push at the app's 640x480 preset with real Haar, on a possibly busy machine."""
    cv2.setNumThreads(1)
    scene = Scene(0)
    a = scene.person(72, 90)
    frames = [cv2.resize(scene.frame(i/30, a), (640, 480)) for i in range(900)]
    result = dict(load_average=round(os.getloadavg()[0], 1))
    for arm, decoder in arms(None).items():
        spent = []
        for i, frame in enumerate(frames):
            start = perf_counter()
            decoder.show(frame, i/30)
            spent.append(1000 * (perf_counter()-start))
        result[arm] = dict(zip(("p50", "p95", "p99", "max"), np.percentile(spent[600:], [50, 95, 99, 100]).round(3).tolist()))
    return result


def main():
    if sys.argv[1:] == ["latency"]:
        print(json.dumps(latency(), indent=1))
        return
    first, count, *names = sys.argv[1:]
    seeds = range(int(first), int(first)+int(count))
    if set(seeds) & set(range(9000, 12100)):
        sys.exit("Seeds 9000 to 12099 are reserved by the Pulse protocol")
    jobs = [(name, seed) for name in names or FAULTS+CONTROLS for seed in seeds]
    with ProcessPoolExecutor(2, multiprocessing.get_context("spawn")) as pool:
        print(json.dumps(dict(seeds=[seeds[0], seeds[-1]], table=summarize(list(pool.map(run, jobs)))), indent=1))


if __name__ == "__main__":
    main()
