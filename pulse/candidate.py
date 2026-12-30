"""Pulse v0.3 expanded research candidate. Local consented video only."""
import argparse
from pathlib import Path
import json

import numpy as np

import pulse
from pulse import BPM

TILT = .5
GATES = (.005, .4, .012, .12, .04, 63, .12)


def features(rgb):
    # Check for temporal structure independently of spatial agreement.
    y = rgb.mean(1)
    y -= y.mean(0)
    energy = np.maximum((y*y).sum(0), 1e-10)
    lag = max((abs((y[:-k]*y[k:]).sum(0))/energy).max() for k in (1, 2, 3))
    return (*pulse.features(rgb), lag)


def measurements(inputs, weights, tilt):
    x, pooled, amp, full, floor, phase, support, common, lag = inputs
    # Reduce preference for low-frequency motion near the search boundary.
    scores = (x @ weights) * np.clip(BPM / 90., .4, 1.5)**tilt
    bpm = int(BPM[scores.argmax()])
    raw = int(BPM[pooled[BPM].argmax()])
    local = full[bpm-3:bpm+4].sum(0)
    return (bpm, raw, amp, floor, common, phase[bpm-2:bpm+3].max(),
            support[bpm-2:bpm+3].sum(), pooled[bpm-3:bpm+4].sum(),
            float(np.median(local[1:7])), local[:7].max(),
            int(pooled[30:211].argmax())+30, pooled[30:211].max(), lag)


def decide(values, gates):
    bpm, raw, amp, floor, common, phase, support, mass, quality, peak, strongest, height, lag = values
    chroma, coherence, halves, pooled, consensus, edge, outside = gates
    reason = None
    if amp < .0001:
        reason = 'flat'
    elif strongest not in range(42, 181) and height >= outside:
        reason = 'outside_band'
    elif floor < chroma:
        reason = 'stale_chroma'
    elif not 55 <= bpm <= 165 or (bpm < edge and mass < .35):
        reason = 'edge'
    elif lag < .3:
        reason = 'temporal_noise'
    elif common < .45 or common > .90:
        reason = 'spatial_correlation'
    elif phase < coherence or support < halves:
        reason = 'unstable'
    elif mass < pooled:
        reason = 'pos_disagreement'
    elif quality < consensus or peak < .13:
        reason = 'weak_consensus'
    return dict(bpm=None if reason else bpm, pos_bpm=None if reason else raw,
                quality=round(quality, 6), reasons=[reason] if reason else [])


def estimate(inputs, weights):
    return decide(measurements(inputs, weights, TILT), GATES)


def predict(path, weights):
    for start, end, batch in pulse.windows(path):
        times = np.array([t-start for t, _, _ in batch])
        colors = np.stack([x if x is not None else np.full((3, 3), np.nan) for _, x, _ in batch])
        flags = set().union(*(f for _, _, f in batch))
        x = pulse.resample(times, colors, flags, end-start)
        row = (estimate(features(x), weights) if x is not None else
               dict(bpm=None, pos_bpm=None, reasons=sorted(flags), quality=0.))
        yield dict(start_s=start, end_s=end, **row)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('--consent', required=True, action='store_true')
    args = parser.parse_args()
    if not args.path.is_file() or args.path.suffix.lower() not in {'.mp4', '.mov', '.avi', '.webm'}:
        parser.error('Provide a trusted local video')
    rows = list(predict(args.path, pulse.load_model(pulse.HERE / 'checkpoint')))
    if not rows:
        parser.error('Empty video')
    print(json.dumps(rows, indent=2, allow_nan=False))
