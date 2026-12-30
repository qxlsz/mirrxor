"""Sub-window evidence for one 20 s attempt, from frozen v0.4 traces, features and ranker weights.

Label free. Every evidence value is oriented so that larger means more pulse-like.
"""
import numpy as np

import candidate
import pulse
from pulse import BPM
import v04

SPAN = 360                        # 12 s at 30 Hz
STARTS = (0, 60, 120, 180, 240)   # five sub-windows, 2 s apart, covering the 20 s attempt
TILT = np.clip(BPM/90., .4, 1.5)**v04.TILT
NAMES = ('height', 'separation', 'persistence', 'spread', 'worst', 'sub_contrast', 'sub_regions', 'sub_coherence',
         'full_height', 'full_separation', 'full_contrast', 'full_regions', 'full_mass', 'full_coherence',
         'full_support', 'full_colour')
SUB = 8                           # the first eight come from sub-windows
AGREE = 5                         # BPM between a sub-window pick and the consensus rate
NEEDED = 4                        # of five sub-windows


def features(x):
    """candidate.features for any even number of samples. Identical to it at 600 (tested)."""
    n = len(x)
    y = x.mean(1)
    y = y - y.mean(0)
    energy = np.maximum((y*y).sum(0), 1e-10)
    lag = max((abs((y[:-k]*y[k:]).sum(0))/energy).max() for k in (1, 2, 3))
    delta = np.diff(x, axis=0)
    floor = np.percentile(abs(delta[:, :, 1]-delta[:, :, 0]).mean(1), 10)
    light = x - x.mean(0)
    common = (light.mean(1).var(0) / np.maximum(1e-12, light.var((0, 1)))).max()
    raw = pulse.pos(x.mean(1))
    x = np.stack([np.convolve(np.pad(a, 2, mode='reflect'), np.ones(5)/5, 'valid')
                  for a in x.reshape(n, 9).T], 1).reshape(n, 3, 3)
    base = np.pad(x, ((22, 22), (0, 0), (0, 0)), mode='reflect').cumsum(0)
    norm = x / np.maximum(1, (base[44:] - base[:-44])/44) - 1
    r, g, b = norm.transpose(2, 0, 1)
    a, d = 3*r - 2*g, 1.5*r + g - 1.5*b
    chrom = a - d * (a.std(0) / np.maximum(1e-9, d.std(0)))
    trace = pulse.pos(x.mean(1))
    regions = np.stack([pulse.pos(c) for c in x.transpose(1, 0, 2)], 1)
    waves = np.column_stack([trace, regions, chrom, g, g-r, g-b, g-(r+b)/2])
    limit = 5 * np.median(abs(waves), 0) + 1e-8
    waves = waves.clip(-limit, limit)
    full = pulse.spectrum(waves)
    first, last = pulse.spectrum(waves[:n//2]), pulse.spectrum(waves[n//2:])
    pooled = pulse.spectrum(raw)
    cols = []
    for group in [slice(0, 1)] + [slice(i, i+3) for i in range(1, 19, 3)]:
        p = full[BPM, group]
        agreement = np.sqrt(first[BPM, group] * last[BPM, group])
        cols.extend([np.sqrt(p.mean(1)), np.sqrt(p.min(1)), p.max(1),
                     np.sqrt(agreement.mean(1)), full[2*BPM, group].mean(1)])
    fft = np.fft.rfft(waves[:, 1:4] * np.hanning(n)[:, None], 1800, axis=0)
    phase = abs(fft.mean(1))**2 / np.maximum(1e-15, (abs(fft)**2).mean(1))
    support = np.minimum(first, last)[:, 1:4].mean(1)
    return np.stack(cols, 1), pooled, trace.std(), full, floor, phase, support, common, lag


def chroma(rgb):
    """Spectra of G-R and G-B over 20 s, averaged over regions, with the v0.4 smoothing and local baseline."""
    x = np.stack([np.convolve(np.pad(a, 2, mode='reflect'), np.ones(5)/5, 'valid')
                  for a in rgb.mean(1).T], 1)
    base = np.stack([np.convolve(np.pad(a, 22, mode='reflect'), np.ones(45)/45, 'valid') for a in x.T], 1)
    r, g, b = (x/np.maximum(base, 1)-1).T
    pair = np.stack([g-r, g-b], 1)
    return np.fft.rfft((pair-pair.mean(0))*np.hanning(len(x))[:, None], 1800, axis=0)


def in_phase(spectra, rate):
    """Real coherence of G-R and G-B around a rate. Blood volume moves both together, so a pulse is near 1."""
    a, b = spectra[rate-3:rate+4].T
    return (a*b.conj()).sum().real/max(np.sqrt((abs(a)**2).sum()*(abs(b)**2).sum()), 1e-15)


def analyze(rgb):
    """The 20 s v0.4 inputs, those of the five sub-windows, each on its own samples, and the chroma spectra."""
    return candidate.features(rgb), [features(rgb[s:s+SPAN]) for s in STARTS], chroma(rgb)


def scores(inputs, weights):
    """The frozen v0.4 ranker score at every rate."""
    return (v04.transform(inputs)[0] @ weights) * TILT


def near(values, k, radius=3):
    return values[max(k-radius, 0):k+radius+1].max()


def contrast(power, rate, reach, gap, width):
    """Log of the peak near a rate over the mean local floor on both sides. Low-pass noise cannot inflate it."""
    around = np.arange(max(rate-width, 36), min(rate+width, 215)+1)
    floor = power[around[abs(around-rate) >= gap]].mean(0)
    return np.log(np.maximum(power[rate-reach:rate+reach+1].max(0), 1e-15)/np.maximum(floor, 1e-15))


def evidence(analysis, weights, subwindows=True):
    """Proposed rate, its evidence vector and how many sub-window picks lie near it.

    With sub-windows the rate is the peak of their trimmed mean score. Without them it is v0.4's own
    20 s pick, the first eight values are zero and the consensus rule does not apply.
    """
    whole, parts, colour = analysis
    full = scores(whole, weights)
    if subwindows:
        table = np.stack([scores(p, weights) for p in parts])
        consensus = np.sort(table, 0)[1:4].mean(0)   # drop the lowest and highest sub-window at every rate
        k = int(consensus.argmax())
    else:
        k = int(full.argmax())
    rate = int(BPM[k])
    rival = abs(BPM-rate) > 10
    z = np.zeros(len(NAMES))
    agree = len(STARTS)
    if subwindows:
        second = lambda values: np.sort(values)[1]   # tolerate one disturbed sub-window
        distance = np.sort(abs(BPM[table.argmax(1)]-rate))
        agree = int((distance <= AGREE).sum())
        z[:SUB] = [
            consensus[k], consensus[k]-consensus[rival].max(), second([near(t, k) for t in table]),
            -distance[:4].mean()/5, -min(distance[4], 30)/30,
            second([contrast(p[1], rate, 4, 15, 45) for p in parts]),
            second([np.median(contrast(p[3][:, 1:7], rate, 4, 15, 45)) for p in parts]),
            second([p[5][rate-4:rate+5].max() for p in parts])]
    _, pooled, _, traces, _, phase, support, _, _ = whole
    z[SUB:] = [
        near(full, k), near(full, k)-full[rival].max(),
        contrast(pooled, rate, 3, 12, 40), np.median(contrast(traces[:, 1:7], rate, 3, 12, 40)),
        pooled[rate-3:rate+4].sum(), phase[rate-2:rate+3].max(), support[rate-2:rate+3].sum(),
        in_phase(colour, rate)]
    return rate, z, agree


def admissible(analysis, rate, agree):
    """Frozen v0.4 validity checks, except the spatial one, plus sub-window consensus."""
    _, pooled, amp, _, floor, _, _, _, lag = analysis[0]
    still, _, _, _, _, edge, outside = candidate.GATES
    strongest = int(pooled[30:211].argmax())+30
    if amp < .0001 or floor < still or lag < .3:
        return False
    if strongest not in range(42, 181) and pooled[30:211].max() >= outside:
        return False
    if not 55 <= rate <= 165 or (rate < edge and pooled[rate-3:rate+4].sum() < .35):
        return False
    return agree >= NEEDED
