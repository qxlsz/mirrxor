"""Reproduce frozen aggregate results. Keep inputs and row-level logs private."""
from collections import Counter
import json
import os
import subprocess
import time

import av
import numpy as np
import torch

from mirrxor import load_model, predict
from prepare_v02 import ROOT

CONDITIONS = ("original", "crf28", "crf43")
METHODS = {"pos": ("pos_bpm", "pos_reasons"), "rhythmformer": ("bpm", "reasons")}


def input_digest():
    # Ordered fixture digest binds each canonical subject slot to one reference
    # and its source packets. Container metadata can vary between FFmpeg builds.
    import hashlib
    digest = hashlib.sha256()
    digest.update((ROOT / "empd.csv").read_bytes())
    for n in range(1, 5):
        digest.update((ROOT / f"sample{n}.csv").read_bytes())
        with av.open(str(ROOT / f"sample{n}.avi")) as video:
            for index, packet in enumerate(video.demux(video=0)):
                if index == 600:
                    break
                digest.update(bytes(packet))
    return digest.hexdigest()


def timing(path):
    with av.open(str(path)) as video:
        stamps = np.array([f.time for f in video.decode(video=0)], dtype=float)
    stamps -= stamps[0]
    if (not np.isfinite(stamps).all() or len(stamps) < 600 or stamps[-1] < 20
            or np.diff(stamps).min() <= 0 or np.diff(stamps).max() > .05
            or abs(stamps[:600] - np.arange(600)/30).max() >= .05):
        raise ValueError("Invalid video timing")
    return stamps


def reference(path):
    count, ppg = np.loadtxt(path, delimiter=",", skiprows=1).T
    if (not np.array_equal(count, np.arange(4080)) or not np.isfinite(ppg).all()
            or np.ptp(ppg[:1200]) == 0):
        raise ValueError("Invalid reference")
    y = ppg[:1200]
    power = abs(np.fft.rfft((y-y.mean())*np.hanning(len(y)), n=3600))**2
    return int(42+power[42:181].argmax())


def evaluate(n, model):
    src = ROOT / f"sample{n}.avi"
    target = reference(src.with_suffix(".csv"))
    original = timing(src)
    rows = {}
    for condition in CONDITIONS:
        path = src
        if condition != "original":
            path = ROOT / f"sample{n}-{condition}.mp4"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(src),
                            "-an", "-c:v", "libx264", "-preset", "fast", "-crf", condition[3:],
                            "-fps_mode", "passthrough", "-enc_time_base", "demux", str(path)], check=True)
        stamps = original if path == src else timing(path)
        if len(stamps) != len(original) or abs(stamps-original).max() > .04:
            raise ValueError("Unaligned encode")
        start = time.perf_counter()
        row = next(predict(path, model))
        if row["start_s"] != 0 or row["end_s"] != 20:
            raise ValueError("Invalid window")
        rows[condition] = dict(row, target=target, elapsed=time.perf_counter()-start,
                               drift_ms=1000*abs(stamps[:600]-np.arange(600)/30).max(),
                               encode_ms=1000*abs(stamps-original).max(),
                               gap_ms=1000*np.diff(stamps).max())
        print(n, condition, row["reasons"], row["pos_reasons"], flush=True)
    return rows


def stats(errors):
    return dict(n=len(errors), mae=float(np.mean(np.abs(errors))) if errors else None,
                bias=float(np.mean(errors)) if errors else None,
                over_10=sum(abs(e)>10 for e in errors))


def paired(a, b):
    ids = sorted(a.keys() & b.keys())
    left = stats([a[i] for i in ids])
    right = stats([b[i] for i in ids])
    return dict(first=left, second=right,
                delta_mae=right["mae"]-left["mae"] if ids else None,
                delta_bias=right["bias"]-left["bias"] if ids else None)


def summarize(records):
    result = dict(participants=len(records), windows_per_participant=1, conditions={}, changes={})
    errors = {}
    for c in CONDITIONS:
        rows = [r[c] for r in records]
        entry = result["conditions"][c] = {}
        for key in ("drift_ms", "gap_ms", "encode_ms"):
            entry["max_"+key] = round(max(r[key] for r in rows), 5)
        entry["mean_inference_seconds"] = round(float(np.mean([r["elapsed"] for r in rows])), 3)
        for m, (field, reason) in METHODS.items():
            err = errors[c, m] = {i:r[field]-r["target"] for i,r in enumerate(rows) if r[field] is not None}
            entry[m] = dict(stats(list(err.values())), coverage=len(err)/len(rows),
                            abstentions=len(rows)-len(err),
                            reasons=dict(Counter(x for r in rows for x in r[reason])))
            if c != "original":
                result["changes"][m+"_original_to_"+c] = paired(errors["original", m], err)
        entry["pos_to_rhythmformer"] = paired(errors[c, "pos"], errors[c, "rhythmformer"])
    # Hold both methods and both encodes to exactly the same participant set.
    result["both_methods_matched_changes"] = {}
    for c in CONDITIONS[1:]:
        ids = set.intersection(*(set(errors[k, m]) for k in ("original", c) for m in METHODS))
        result["both_methods_matched_changes"][c] = {
            m: paired({i: errors["original", m][i] for i in ids},
                      {i: errors[c, m][i] for i in ids}) for m in METHODS}
    common = set.intersection(*(set(e) for e in errors.values()))
    result["all_conditions_matched"] = {
        c:{m:stats([errors[c,m][i] for i in common]) for m in METHODS} for c in CONDITIONS}
    return result


if __name__ == "__main__":
    os.umask(0o077)
    subprocess.run(["shasum", "-a", "256", "-c", "freeze-v02.sha256"], check=True)
    if input_digest() != "72e0c2582b4259bb82f03297218b061babe3c1ab171659ece2fd4b2255b2ee6f":
        raise ValueError("Unexpected EMPD sample, order or labels")
    torch.set_num_threads(4)
    model = load_model()
    records = []
    for n in range(1, 5):
        records.append(evaluate(n, model))
        (ROOT / "records.json").write_text(json.dumps(records, allow_nan=False))
    with open("results-v02.json", "w") as out:
        print(json.dumps(summarize(records), indent=2, allow_nan=False), file=out)
