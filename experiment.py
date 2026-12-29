"""Fit and test Mirror using local MCD-rPPG samples only."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import islice
import json
from pathlib import Path

import numpy as np
from mirror import BPM, WEIGHTS, analyze, windows, power

DATA = Path(".private")
TRAIN = ["a", "b", "rest", "d"]
TEST = ["c", "e"]


def extract(name):
    reference = np.load(DATA / (name.split(".")[0] + ".npy"), allow_pickle=False)
    assert reference.ndim == 1 and 5300 < len(reference) < 5500
    recording = DATA / (name if "." in name else name + ".avi")
    rows = []
    for start, end, batch in islice(windows(recording, 29.9 if name in ("rest", "d") else None), 8):
        # Synchronized PPG release has approximately one value per frame.
        t = np.arange(len(reference)) / 29.9
        segment = np.interp(start + np.arange(600)/30, t, reference)
        spectrum = power(segment)
        assert np.isfinite(spectrum).all() and spectrum.max() > 0
        label = int(BPM[spectrum.argmax()])
        X, quality, flags = analyze(start, end, batch)
        rows.append((X, label, flags))
    assert len(rows) == 8
    print(name, [(label, flags or int(BPM[X[:,0].argmax()])) for X,label,flags in rows], flush=True)
    return rows


def fit(rows):
    # Learn the same combination at every BPM, without a resting-rate prior.
    X, y = zip(*[(x, np.exp(-.5*((BPM-label)/2)**2))
                 for x, label, flags in rows if not flags])
    A = np.vstack(X)
    weights = np.linalg.solve(A.T @ A + .1*np.eye(A.shape[1]), A.T @ np.concatenate(y))
    return dict(version="0.1", features=["pos", "green", "green-red", "forehead", "image-left", "image-right"],
                training_windows=len(y), coefficients=weights.tolist())


def score(rows, weights):
    used = [(x, label) for x,label,flags in rows if not flags]
    result = dict(total=len(rows), accepted=len(used), coverage=len(used)/len(rows),
                  flags=dict(Counter(f for _,_,flags in rows for f in flags)))
    for name, w in [("pos", np.eye(6)[0]), ("fitted", weights)]:
        e = np.array([BPM[(x @ w).argmax()] - label for x,label in used])
        result[name] = dict(mae=float(abs(e).mean()), rmse=float(np.sqrt(np.mean(e**2)))) if len(e) else None
    return result


if __name__ == "__main__":
    degraded = [n + ".mp4" for n in TEST]
    moderate = [n + ".mid.mp4" for n in TEST]
    with ProcessPoolExecutor(max_workers=4) as pool:
        train = sum(pool.map(extract, TRAIN), [])
        model = fit(train)
        WEIGHTS.write_text(json.dumps(model, indent=2) + "\n")
        print(model, flush=True)
        names = TEST + degraded + moderate
        runs = dict(zip(names, pool.map(extract, names)))
    report = {group: score(sum((runs[n] for n in ids), []), model["coefficients"])
              for group, ids in [("held_out", TEST), ("crf28", moderate), ("crf43", degraded)]}
    print(report)
    Path("results.json").write_text(json.dumps(report, indent=2) + "\n")
