"""MirrXor Pulse 0.3. Local, consented research video only."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from safetensors.numpy import load
from video import windows

HERE = Path(__file__).resolve().parent
BPM = np.arange(42, 181)
GRID = np.arange(600) / 30


def pos(rgb):
    # 1.6 s temporal normalization and overlap-add at 30 Hz.
    chunks = np.lib.stride_tricks.sliding_window_view(rgb, 48, axis=0)
    r, g, b = (chunks / np.maximum(chunks.mean(axis=2, keepdims=True), 1)).transpose(1, 0, 2)
    s, d = g - b, g + b - 2*r
    pulse = s + (s.std(1) / np.maximum(d.std(1), 1e-9))[:, None] * d
    pulse -= pulse.mean(1, keepdims=True)
    out = np.zeros(len(rgb))
    for i in range(48):
        out[i:i+len(pulse)] += pulse[:, i]
    return out / 48


def resample(times, colors, flags, duration=20):
    valid = np.isfinite(colors).all((1, 2))
    if duration < 19.9:
        flags.add('short')
    if len(times) < 300:
        flags.add('low_fps')
    if valid.sum() < .85 * len(times):
        flags.add('face')
    if np.diff(np.r_[0, times[valid], 20]).max() > .55:
        flags.add('gap')
    if flags:
        return None
    x = np.stack([np.interp(GRID, times[valid], v)
                  for v in colors[valid].reshape(-1, 9).T], 1).reshape(600, 3, 3)
    # Smooth rapid lighting flicker before checking large motion.
    smooth = np.stack([np.convolve(np.pad(a, 3, mode="reflect"), np.ones(7)/7, "valid")
                       for a in x.mean(1).T], 1)
    if np.percentile(abs(np.diff(smooth, axis=0)), 95) > 3:
        flags.add('color_jump')
        return None
    return x


def power(x):
    wave = (x - x.mean(axis=0)) * np.hanning(len(x)).reshape((-1,) + (1,)*(x.ndim-1))
    return abs(np.fft.rfft(wave, n=1800, axis=0))**2


def spectrum(x):
    p = power(x)
    return p / np.maximum(1e-15, p[BPM].sum(0))


def features(x):
    # Suppress slow illumination changes and winsorize abrupt ROI transients.
    delta = np.diff(x, axis=0)
    chroma_floor = np.percentile(abs(delta[:, :, 1]-delta[:, :, 0]).mean(1), 10)
    # Evaluate common-mode color variation across the three ROIs.
    light = x
    light = light - light.mean(0)
    common = (light.mean(1).var(0) / np.maximum(1e-12, light.var((0, 1)))).max()
    raw = pos(x.mean(1))
    x = np.stack([np.convolve(np.pad(a, 2, mode="reflect"), np.ones(5)/5, "valid")
                  for a in x.reshape(600, 9).T], 1).reshape(600, 3, 3)
    base = np.pad(x, ((22, 22), (0, 0), (0, 0)), mode='reflect').cumsum(0)
    norm = x / np.maximum(1, (base[44:] - base[:-44])/44) - 1
    r, g, b = norm.transpose(2, 0, 1)
    a, d = 3*r - 2*g, 1.5*r + g - 1.5*b
    chrom = a - d * (a.std(0) / np.maximum(1e-9, d.std(0)))
    trace = pos(x.mean(1))
    regions = np.stack([pos(c) for c in x.transpose(1, 0, 2)], 1)
    waves = np.column_stack([trace, regions, chrom, g, g-r, g-b, g-(r+b)/2])
    limit = 5 * np.median(abs(waves), 0) + 1e-8
    waves = waves.clip(-limit, limit)
    full = spectrum(waves)
    first, last = spectrum(waves[:300]), spectrum(waves[300:])
    pooled = spectrum(raw)
    groups = [slice(0, 1)] + [slice(i, i+3) for i in range(1, 19, 3)]
    cols = []
    for group in groups:
        p = full[BPM, group]
        agreement = np.sqrt(first[BPM, group] * last[BPM, group])
        cols.extend([np.sqrt(p.mean(1)), np.sqrt(p.min(1)), p.max(1),
                     np.sqrt(agreement.mean(1)), full[2*BPM, group].mean(1)])
    # Fraction of regional POS power surviving coherent spatial averaging.
    fft = np.fft.rfft(waves[:, 1:4] * np.hanning(len(x))[:, None], 1800, axis=0)
    phase = abs(fft.mean(1))**2 / np.maximum(1e-15, (abs(fft)**2).mean(1))
    support = np.minimum(first, last)[:, 1:4].mean(1)
    return np.stack(cols, 1), pooled, trace.std(), full, chroma_floor, phase, support, common


def estimate(inputs, weights):
    x, pooled, amp, full, chroma_floor, phase, support, common = inputs
    scores = x @ weights
    i = scores.argmax()
    bpm = int(BPM[i])
    baseline = int(BPM[pooled[BPM].argmax()])
    local = full[bpm-3:bpm+4].sum(0)
    quality = float(np.median(local[1:7]))
    reason = None
    if amp < .0001:
        reason = 'flat'
    elif np.argmax(pooled[30:211]) + 30 not in range(42, 181):
        reason = 'outside_band'
    elif chroma_floor < .022:
        reason = "stale_chroma"
    elif not 55 <= bpm <= 165:
        reason = "edge"
    elif common < .47 or common > .999999:
        reason = "uncorrelated"
    elif phase[bpm-2:bpm+3].max() < .60 or support[bpm-2:bpm+3].sum() < .025:
        reason = "unstable"
    elif pooled[bpm-3:bpm+4].sum() < .16:
        reason = "pos_disagreement"
    elif quality < .065 or local[:7].max() < .16:
        reason = 'weak_consensus'
    return dict(bpm=None if reason else bpm, pos_bpm=None if reason else baseline,
                quality=round(quality, 6), reasons=[reason] if reason else [])


def load_model(folder=HERE):
    config = json.loads((folder / 'config.json').read_text())
    blob = (folder / 'model.safetensors').read_bytes()
    if config['model_type'] != 'mirrxor_pulse_v03' or hashlib.sha256(blob).hexdigest() != config['sha256']:
        raise ValueError('Wrong model or checksum')
    weights = load(blob)['ranker']
    if weights.shape != (35,) or weights.dtype != np.float32 or not np.isfinite(weights).all():
        raise ValueError('Invalid ranker')
    return weights


def predict(path, weights):
    for start, end, batch in windows(path):
        times = np.array([t-start for t, _, _ in batch])
        colors = np.stack([x if x is not None else np.full((3, 3), np.nan) for _, x, _ in batch])
        flags = set().union(*(f for _, _, f in batch))
        x = resample(times, colors, flags, end-start)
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
    rows = list(predict(args.path, load_model()))
    if not rows:
        parser.error('Empty video')
    print(json.dumps(rows, indent=2, allow_nan=False))
