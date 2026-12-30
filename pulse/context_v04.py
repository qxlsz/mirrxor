"""Offline, within-recording corroboration for Pulse v0.4."""
import numpy as np

import candidate
from pulse import BPM
import v04


def evidence(inputs, weights, tilt):
    data = v04.transform(inputs)
    return (data[0] @ weights) * np.clip(BPM / 90., .4, 1.5)**tilt


def corroboration(scores, index, bpm, radius, width):
    # Count only other structurally valid windows from this recording.
    near = abs(BPM-bpm) <= width
    support = []
    for j, s in enumerate(scores):
        if s is not None and 0 < abs(index-j) <= radius:
            support.append(s[near].max()/max(.2, s.max()))
    return max(support, default=0.)


def sequence(windows, weights, settings):
    tilt, gates, radius, width, threshold = settings
    scores = [None if x is None else evidence(x, weights, tilt) for x in windows]
    for i, x in enumerate(windows):
        if x is None:
            yield None
            continue
        row = v04.decide(v04.diagnostics(x, weights, tilt), gates)
        bpm = row['bpm']
        if bpm is not None and corroboration(scores, i, bpm, radius, width) < threshold:
            row.update(bpm=None, pos_bpm=None, reasons=['no_corroboration'])
        yield row


SETTINGS = (.5, (.04, .025, .09, 0), 7, 5, .9)


def predict(path, weights):
    import pulse
    batch = []
    for start, end, frames in pulse.windows(path):
        times = np.array([t-start for t, _, _ in frames])
        colors = np.stack([x if x is not None else np.full((3, 3), np.nan) for _, x, _ in frames])
        flags = set().union(*(f for _, _, f in frames))
        rgb = pulse.resample(times, colors, flags, end-start)
        batch.append((start, end, sorted(flags), candidate.features(rgb) if rgb is not None else None))
        if len(batch) == 8:
            yield from emit(batch, weights)
            batch = []
    yield from emit(batch, weights)


def emit(batch, weights):
    rows = sequence([x for _, _, _, x in batch], weights, SETTINGS)
    for (start, end, flags, _), row in zip(batch, rows):
        if row is None:
            row = dict(bpm=None, pos_bpm=None, reasons=flags, quality=0.)
        yield dict(start_s=start, end_s=end, **row)


if __name__ == '__main__':
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('--consent', required=True, action='store_true')
    args = parser.parse_args()
    if not args.path.is_file() or args.path.suffix.lower() not in {'.mp4', '.mov', '.avi', '.webm'}:
        parser.error('Provide a trusted local video')
    rows = list(predict(args.path, v04.load_model()))
    if not rows:
        parser.error('Empty video')
    print(json.dumps(rows, indent=2, allow_nan=False))
