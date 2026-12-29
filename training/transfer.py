"""Participant-separated transfer on the pinned v0.1 and v0.2 fixtures."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess

import experiment
from benchmark_v02 import CONDITIONS, input_digest, reference, timing
from mirror import analyze, windows
from prepare_v02 import ROOT

MCD = ROOT / "transfer"
TRAIN = ("a", "b", "rest", "d", "sample1", "sample2")
TEST = ("c", "e", "sample3", "sample4")
SUFFIX = dict(original="", crf28=".mid.mp4", crf43=".mp4")


def person(key):
    return ("empd", key) if key.startswith("sample") else ("mcd", "b" if key == "rest" else key)


def validate(train, test):
    if set(map(person, train)) & set(map(person, test)):
        raise ValueError("participant overlap")
    if Counter(train + test) != Counter(TRAIN + TEST):
        raise ValueError("incomplete or duplicated fixtures")


def verify():
    validate(TRAIN, TEST)
    digest = hashlib.sha256()
    for key in ("a", "b", "rest", "d", "c", "e"):
        for ext in ("avi", "npy"):
            with (MCD / f"{key}.{ext}").open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024**2), b""):
                    digest.update(chunk)
    if digest.hexdigest() != "646efa11918ef337f2773538f83063bbbe5bc7d6e6172272a3a3b0fa1a493c3d":
        raise ValueError("unexpected MCD inputs")
    if input_digest() != "72e0c2582b4259bb82f03297218b061babe3c1ab171659ece2fd4b2255b2ee6f":
        raise ValueError("unexpected EMPD inputs")


def extract(job):
    key, condition = job
    if person(key)[0] == "mcd":
        experiment.DATA = MCD
        return experiment.extract(key + SUFFIX[condition])
    src = ROOT / f"{key}.avi"
    stamps = timing(src)
    path = src
    if condition != "original":
        path = MCD / f"{key}-{condition}.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(src),
                        "-an", "-c:v", "libx264", "-preset", "fast", "-crf", condition[3:],
                        "-fps_mode", "passthrough", "-enc_time_base", "demux", str(path)], check=True)
        encoded = timing(path)
        if len(encoded) != len(stamps) or abs(encoded-stamps).max() > .04:
            raise ValueError("unaligned encode")
    start, end, batch = next(windows(path))
    if (start, end) != (0, 20):
        raise ValueError("incomplete EMPD window")
    x, _, flags = analyze(start, end, batch)
    return [(x, reference(src.with_suffix(".csv")), flags)]


def summarize(rows, models):
    scores = {name: experiment.score(rows, weights) for name, weights in models.items()}
    result = scores["pooled"].copy()
    result.pop("fitted")
    result.update({name: score["fitted"] for name, score in scores.items()})
    if result["accepted"] == 1:
        result["singleton_suppressed"] = True
        for name in ("pos", *models):
            result[name] = None
    return result


def report(data):
    validate(TRAIN, TEST)
    models, training, tests = {}, {}, {}
    for source in ("mcd", "empd", "pooled"):
        keys = [k for k in TRAIN if source in ("pooled", person(k)[0])]
        rows = [row for k in keys for row in data[k, "original"]]
        contributors = {person(k) for k in keys if any(not r[2] for r in data[k, "original"])}
        if not contributors:
            raise ValueError("empty training domain")
        model = experiment.fit(rows)
        models[source] = model["coefficients"]
        training[source] = dict(participants=len(set(map(person, keys))), contributing=len(contributors),
                                total=len(rows), accepted=model["training_windows"],
                                flags=dict(Counter(f for _, _, flags in rows for f in flags)))
    for target in ("mcd", "empd"):
        keys = [k for k in TEST if person(k)[0] == target]
        runs = {c: [row for k in keys for row in data[k, c]] for c in CONDITIONS}
        tests[target] = dict(participants=len(keys), conditions={c: summarize(r, models)
                             for c, r in runs.items()}, matched={})
        for c in CONDITIONS[1:]:
            if [r[1] for r in runs[c]] != [r[1] for r in runs["original"]]:
                raise ValueError("unmatched labels")
            pairs = [(a, b) for a, b in zip(runs["original"], runs[c]) if not a[2] and not b[2]]
            tests[target]["matched"][c] = {
                name: summarize([p[i] for p in pairs], models) if pairs else None
                for i, name in enumerate(("original", "encoded"))}
    return dict(training=training, tests=tests)


if __name__ == "__main__":
    os.umask(0o077)
    verify()
    jobs = [(k, "original") for k in TRAIN] + [(k, c) for k in TEST for c in CONDITIONS]
    with ProcessPoolExecutor(max_workers=4) as pool:
        results = report(dict(zip(jobs, pool.map(extract, jobs))))
    Path("training/results.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
