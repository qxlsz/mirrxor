"""Experimental within-window preference scorer. Inputs are resampled RGB only."""
import numpy as np
from safetensors.numpy import load

import candidate
from context_v04 import evidence
import pulse
from pulse import BPM
from regional import peaks
import v04


def analyze(rgb):
    pooled = rgb.mean(1)
    # Short rolling baseline for color contrasts, separate from v0.4 features.
    baseline = np.stack([np.convolve(np.pad(c, 22, mode='reflect'), np.ones(45)/45, 'valid')
                         for c in pooled.T], axis=1)
    r, g, b = (pooled/np.maximum(baseline, 1)-1).T
    a, d = 3*r-2*g, 1.5*r+g-1.5*b
    traces = np.column_stack([pulse.pos(pooled), g-r, g-b, a-d*a.std()/max(d.std(), 1e-10)])
    blocks = traces.reshape(5, 120, 4)
    blocks = (blocks-blocks.mean(1, keepdims=True))*np.hanning(120)[None, :, None]
    # Absolute sample offsets keep the five complex phases comparable.
    phase = np.fft.rfft(blocks, n=1800, axis=1)[:, BPM]
    phase *= np.exp(-2j*np.pi*np.arange(5)[:, None]*120*BPM/1800)[:, :, None]
    short = np.stack([pulse.power(traces[i:i+240])[BPM] for i in range(0, 361, 90)])
    return phase, short, pulse.power(traces)


def descriptors(inputs, analysis, weights):
    scores = evidence(inputs, weights, v04.TILT)
    phase, short, power = analysis
    rows, rates = [], []
    for k in peaks(scores)[:5]:
        bpm = int(BPM[k])
        if not 55 <= bpm <= 165:
            continue
        z = phase[:, k]
        amp = abs(z)
        unit = z / np.maximum(amp, 1e-12)
        near = abs(BPM-bpm) <= 12
        local = BPM[near][short[:, near].argmax(1)]
        at = power[bpm]
        half = power[round(bpm/2)]
        double = power[bpm*2]
        channels = [
            abs(unit.mean(0)),
            (unit[1:]*unit[:-1].conj()).real.mean(0),
            amp.min(0)/np.maximum(amp.max(0), 1e-12),
            np.mean(abs(local-bpm) <= 5, axis=0),
            np.std(local, axis=0)/12,
            at/np.maximum(at+half, 1e-12),
            double/np.maximum(at+double, 1e-12)]
        rows.append(np.r_[scores[k], scores[k]/max(scores.max(), .01),
                          inputs[1][bpm], inputs[6][bpm], np.ravel(channels)])
        rates.append(bpm)
    return np.array(rates, dtype=int), np.array(rows, dtype=float).reshape(-1, 32)


def decide(rates, features, weights, margin):
    if not len(rates):
        raise ValueError('Accepted base peak missing')
    preference = (features-features[0]) @ weights
    best = int(preference.argmax())
    return int(rates[best] if preference[best] > margin else rates[0])


def estimate(rgb, base, weights, margin):
    x = candidate.features(rgb)
    original = v04.estimate(x, base)['bpm']
    if original is None:
        return None
    rates, features = descriptors(x, analyze(rgb), base)
    if rates[0] != original:
        raise ValueError('Base peak mismatch')
    return decide(rates, features, weights, margin)


def load_weights(path, digest):
    import hashlib
    blob = path.read_bytes()
    if hashlib.sha256(blob).hexdigest() != digest:
        raise ValueError('Pair checkpoint checksum mismatch')
    w = load(blob)['pair']
    if w.shape != (32,) or w.dtype != np.float32 or not np.isfinite(w).all():
        raise ValueError('Invalid preference weights')
    return w
