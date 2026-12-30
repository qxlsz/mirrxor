"""Why does frozen single-window v0.4 withhold? Run before the v0.11 lock. Counts only.

Refits v0.4 on the locked rank-modulo folds, checks its tracked counts, then tabulates the reason for
every abstention and how far the withheld v0.4 pick was from contact. The fixture part shows what the
spatial gate protects against. No v0.11 feature is computed on FIT, nothing new is trained and no
replay or holdout file is opened. Run from a private source checkout with PYTHONPATH=pulse:v07:v11.
"""
from collections import Counter
from hashlib import sha256
import json
import os

import numpy as np
from safetensors.numpy import save

import candidate
from compare_expanded import synthetic
from data import rows
import train
import v04

TRACKED = {'avi': (101, 95, 1), '28': (53, 49, 3), '43': (4, 1, 2)}
STRUCTURAL = {'avi': 53, '28': 53, '43': 48}
FROZEN = 'bb462c2e874836ea2586222c3cbe80c4e6b9f4c6714c86438db1c4b128d1531a'


def failed(diag):
    """Every frozen v0.4 gate the window misses, in the order v0.4 checks them."""
    (bpm, _, amp, floor, common, phase, support, mass, quality, peak, strongest, height, lag), top, margin = diag
    limits = list(candidate.GATES)
    limits[3:5] = v04.GATES[:2]
    chroma, coherence, halves, pooled, consensus, edge, outside = limits
    checks = dict(
        flat=amp < .0001, outside_band=strongest not in range(42, 181) and height >= outside,
        stale_chroma=floor < chroma, edge=not 55 <= bpm <= 165 or (bpm < edge and mass < .35),
        temporal_noise=lag < .3, spatial_correlation=common < .45 or common > .90,
        unstable=phase < coherence or support < halves, pos_disagreement=mass < pooled,
        weak_consensus=quality < consensus or peak < .13, weak_peak=top < v04.GATES[2],
        competing_peak=margin < v04.GATES[3])
    return [k for k, v in checks.items() if v]


def burst(rgb):
    """Share of fast colour energy in the busiest 4 of 20 seconds. Label free."""
    pooled = rgb.mean(1)
    fast = np.diff(pooled/pooled.mean(0), axis=0, prepend=pooled[:1]/pooled.mean(0))
    energy = np.sort((fast**2).sum(1).reshape(20, 30).sum(1))
    return energy[-4:].sum()/energy.sum()


def where(pick, label):
    error = abs(pick-label)
    return 'within5' if error <= 5 else 'over10' if error > 10 else '6to10'


def windows(data, models):
    out = {}
    for codec in train.CODECS:
        cell = dict(structural=Counter(), first={}, only={}, picks=Counter(), burst={}, harmonic=0, unclear=0,
                    spatial=Counter())
        accepted, people = [], set()
        for rank, c, _, y, ambiguous, rgb, flags, b in data:
            if c != codec:
                continue
            cell['unclear'] += int(ambiguous > .5)
            if b is None:
                cell['structural'].update(['+'.join(flags)])
                continue
            diag = v04.diagnostics(b, models[rank % 4], v04.TILT)
            misses, pick = failed(diag), diag[0][0]
            reason = v04.decide(diag, v04.GATES)['reasons']
            if reason != misses[:1]:
                raise ValueError('Gate replay differs from v0.4')
            result = where(pick, y)
            half = cell['burst'].setdefault('accepted' if not misses else 'withheld '+result, [0, 0])
            half[0] += int(burst(rgb) > .5)
            half[1] += 1
            if not misses:
                accepted.append(result)
                people.add(rank)
                continue
            cell['first'].setdefault(misses[0], Counter())[result] += 1
            if len(misses) == 1:
                cell['only'].setdefault(misses[0], Counter())[result] += 1
            cell['picks'][result] += 1
            if 'spatial_correlation' in misses:
                cell['spatial']['below 0.45' if b[7] < .45 else 'above 0.90'] += 1
            cell['harmonic'] += int(result == 'over10' and min(abs(2*pick-y), abs(pick-2*y)) <= 8)
        cell['v04'] = len(accepted), accepted.count('within5'), accepted.count('over10')
        cell['people'] = sorted(people)
        if cell['v04'] != TRACKED[codec] or sum(cell['structural'].values()) != STRUCTURAL[codec]:
            raise ValueError('v0.4 did not reproduce its tracked counts')
        cell['several_faces'] = sum(n for k, n in cell['structural'].items() if 'multiple_faces' in k)
        out[codec] = cell
    out['people'] = len(set().union(*(c.pop('people') for c in out.values())))
    return out


def fixtures(full):
    """Seeds outside every training and evaluation block. Smoothed noise is the family that matters."""
    out = Counter()
    for seed in range(740000, 740200):
        out['smoothed noise that misses only the spatial gate'] += failed(
            v04.diagnostics(candidate.features(synthetic(seed, 'smooth')), full, v04.TILT)) == ['spatial_correlation']
    for share in (0, .3, .5, .6, .7):
        for seed in range(770000, 770200):
            x = synthetic(seed, 'smooth')
            x = share*x[:, :1] + (1-share)*x
            out[f'v0.4 accepts smoothed noise shared {share}'] += v04.estimate(candidate.features(x), full)['bpm'] is not None
    return dict(out, inputs_each=200)


def main():
    os.umask(0o077)
    data = [(*r, None if r[5] is None else candidate.features(r[5])) for r in rows()]
    usable = [(r, c, j, y, v04.transform(b), []) for r, c, j, y, _, _, _, b in data if b is not None]
    full = train.fit(usable)
    if sha256(save({'ranker': full})).hexdigest() != FROZEN:
        raise ValueError('The full refit is not the frozen v0.4 checkpoint')
    out = windows(data, [train.fit([row for row in usable if row[0] % 4 != k]) for k in range(4)])
    out['fixtures'] = fixtures(full)
    print(json.dumps(out, indent=1, sort_keys=True))


if __name__ == '__main__':
    main()
