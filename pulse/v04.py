"""Pulse v0.4 local research candidate. Use only with informed consent."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from safetensors.numpy import load

import candidate
import pulse
from pulse import BPM

HERE = Path(__file__).resolve().parent
TYPE = 'mirrxor_pulse_v04'
TILT = 1
GATES = (.12, .025, .15, .03)


def transform(inputs):
    # Replace seven harmonic columns with evidence at the proposed fundamental.
    x, pooled, _, full, _, phase, support, _, _ = inputs
    p = full[BPM]
    pos = p[:, 1:4].mean(1)
    chrom = p[:, 4:7].mean(1)
    color = p[:, 10:].mean(1)
    freq = BPM / 90.
    out = x.copy()
    out[:, 4::5] = np.column_stack([
        pooled[BPM], np.sqrt(pos * chrom), np.sqrt(pos * color),
        pos * phase[BPM], support[BPM], pos * freq, color * freq])
    return (out, *inputs[1:])


def diagnostics(inputs, weights, tilt):
    data = transform(inputs)
    values = candidate.measurements(data, weights, tilt)
    bpm = values[0]
    scores = (data[0] @ weights) * np.clip(BPM / 90., .4, 1.5)**tilt
    peak = scores.max()
    margin = peak - scores[abs(BPM - bpm) > 10].max()
    return values, peak, margin


def decide(diag, gates):
    values, peak, margin = diag
    mass, quality, minimum, separation = gates
    limits = list(candidate.GATES)
    limits[3:5] = mass, quality
    row = candidate.decide(values, limits)
    if row['bpm'] is not None and (peak < minimum or margin < separation):
        row.update(bpm=None, pos_bpm=None,
                   reasons=['weak_peak' if peak < minimum else 'competing_peak'])
    return row


def estimate(inputs, weights):
    return decide(diagnostics(inputs, weights, TILT), GATES)


def load_model(folder=HERE/'checkpoint'):
    config = json.loads((folder/'config.json').read_text())
    blob = (folder/'model.safetensors').read_bytes()
    if config['model_type'] != TYPE or hashlib.sha256(blob).hexdigest() != config['sha256']:
        raise ValueError('Wrong model or checksum')
    weights = load(blob)['ranker']
    if weights.shape != (35,) or weights.dtype != np.float32 or not np.isfinite(weights).all():
        raise ValueError('Invalid ranker')
    return weights


def predict(path, weights):
    for start, end, batch in pulse.windows(path):
        times = np.array([t-start for t, _, _ in batch])
        colors = np.stack([x if x is not None else np.full((3, 3), np.nan) for _, x, _ in batch])
        flags = set().union(*(f for _, _, f in batch))
        x = pulse.resample(times, colors, flags, end-start)
        row = (estimate(candidate.features(x), weights) if x is not None else
               dict(bpm=None, pos_bpm=None, reasons=sorted(flags), quality=0.))
        yield dict(start_s=start, end_s=end, **row)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('--consent', required=True, action='store_true')
    args = parser.parse_args()
    if not args.path.is_file() or args.path.suffix.lower() not in {'.mp4', '.mov', '.avi', '.webm'}:
        parser.error('Provide a trusted local video')
    rows = list(predict(args.path, load_model()))
    if not rows:
        parser.error('Empty video')
    print(json.dumps(rows, indent=2, allow_nan=False))
