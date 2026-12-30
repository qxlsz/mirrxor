"""Experimental offline regional peak support. No contact inputs at inference."""
import numpy as np

from context_v04 import evidence, SETTINGS
from pulse import BPM
import v04


def peaks(scores):
    local = np.flatnonzero((scores > np.r_[-np.inf, scores[:-1]]) &
                           (scores >= np.r_[scores[1:], -np.inf]))
    selected = []
    for k in local[np.argsort(-scores[local], kind='stable')]:
        if all(abs(k-j) > 5 for j in selected):
            selected.append(k)
    return selected


def regional_support(x, bpm):
    # Normalize separately so that a loud region cannot outvote the others.
    spectra = x[3][BPM, 1:4]
    best = spectra.max(0)
    local = spectra[abs(BPM-bpm) <= 5].max(0)
    ratios = local / np.maximum(best, 1e-12)
    return float(np.median(ratios))


def eligible(x, bpm, peak):
    # Same quality limits as offline v0.4, evaluated at a specified maximum.
    _, pooled, amp, full, floor, phase, support, common, lag = x
    local = full[bpm-3:bpm+4].sum(0)
    values = (bpm, int(BPM[pooled[BPM].argmax()]), amp, floor, common,
              phase[bpm-2:bpm+3].max(), support[bpm-2:bpm+3].sum(),
              pooled[bpm-3:bpm+4].sum(), float(np.median(local[1:7])),
              local[:7].max(), int(pooled[30:211].argmax())+30, pooled[30:211].max(), lag)
    return v04.decide((values, peak, 0), SETTINGS[1])['bpm'] is not None


def proposals(inputs, weights):
    # Keep only the same recording and encode in a block.
    if not 1 <= len(inputs) <= 8:
        raise ValueError('Expected one recording block')
    scores = [None if x is None else evidence(x, weights, SETTINGS[0]) for x in inputs]
    for i, (x, s) in enumerate(zip(inputs, scores)):
        options = []
        if x is not None:
            for k in peaks(s)[:5]:
                bpm = int(BPM[k])
                if s[k] < SETTINGS[1][2]:
                    continue
                near = abs(BPM-bpm) <= SETTINGS[3]
                other = max((t[near].max()/max(.2, t.max()) for j, t in enumerate(scores)
                             if i != j and t is not None), default=0.)
                options.append((bpm, s[k], max(0., other), regional_support(x, bpm),
                                eligible(x, bpm, s[k])))
        yield options


def choose(options, settings):
    if not options:
        return None
    blend, strength, threshold = settings
    scored = []
    for bpm, score, other, regional, passed in options:
        support = (1-blend)*other + blend*regional
        scored.append((score * support**strength, support, bpm, passed))
    _, support, bpm, passed = max(scored, key=lambda p: p[0])
    return bpm if passed and support >= threshold else None


def sequence(inputs, weights, settings):
    return [choose(options, settings) for options in proposals(inputs, weights)]
