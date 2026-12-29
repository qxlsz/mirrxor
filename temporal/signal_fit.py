"""Grouped paired diagnostic. Print only aggregate results."""
import argparse
import hashlib
import json
from unittest.mock import patch

import numpy as np
from safetensors.numpy import save

import candidate
from cache import CODECS
from expand import FIT, ROOT
from pulse import BPM
import train
import v04

FIXED = ('fixed28', 'fixed43')
BASE = 'bb462c2e874836ea2586222c3cbe80c4e6b9f4c6714c86438db1c4b128d1531a'


def peaks(scores):
    padded = np.r_[-np.inf, scores, -np.inf]
    local = np.flatnonzero((scores > padded[:-2]) & (scores >= padded[2:]))
    chosen = []
    for i in local[np.argsort(-scores[local], kind='stable')]:
        if all(abs(BPM[i]-b) > 10 for b in chosen):
            chosen.append(int(BPM[i]))
            if len(chosen) == 5:
                break
    return chosen


def predict(x, w, rerank=False):
    design, pooled = v04.transform(x)[:2]
    scores = (design @ w) * np.clip(BPM/90., .4, 1.5)**v04.TILT
    power = np.convolve(pooled[BPM], np.ones(7), 'same')
    accepted = v04.estimate(x, w)['bpm']
    if rerank:
        scores *= 1 + power
    top = peaks(scores)
    if not rerank:
        assert accepted in (None, top[0])
    return top, power, None if accepted is None else top[0]


def score(predictions, labels, keys):
    valid = sorted(k for k in keys if predictions[k] is not None)
    n = len(valid)
    totals = np.zeros((len(FIT), 4))
    accepted = accurate = large = rescued = rejected = wrong = 0
    for k in valid:
        r, j = k
        top, mass, bpm = predictions[k]
        refs = np.roll([labels[p, j] for p in FIT], -FIT.index(r))
        assert refs[0] == labels[k]
        hit = abs(np.subtract.outer(refs, top)) <= 5
        totals[:, 0] += mass[refs-BPM[0]]
        for col, limit in enumerate((1, 3, 5), 1):
            totals[:, col] += hit[:, :limit].any(1)
        rescued += int(not hit[0, 0] and hit[0].any())
        if bpm is None:
            rejected += int(hit[0, 0])
        else:
            accepted += 1
            accurate += int(hit[0, 0])
            large += int(abs(bpm-labels[k]) > 10)
            wrong += int(not hit[0, 0] and hit[0].any())
    people = len({k[0] for k in valid})
    result = dict(scheduled=len(keys), usable=n, people=people, accepted=accepted,
                  within5=accurate, over10=large, top5_rescues=rescued,
                  accepted_rescues=wrong, accurate_abstentions=rejected,
                  hits=totals[0, 1:].astype(int).tolist())
    if people >= 10:
        totals[:, 0] /= n
        result.update(mass=round(totals[0, 0], 6),
                      shifted_mean=totals[1:].mean(0).round(6).tolist(),
                      shifted_max=totals[1:].max(0).round(6).tolist())
    return result


def paired(a, b, labels):
    def flags(x, y):
        if x is None:
            return np.zeros(6, dtype=int)
        top, _, bpm = x
        return np.array([1, abs(top[0]-y) <= 5, min(abs(p-y) for p in top) <= 5,
                         bpm is not None, bpm is not None and abs(bpm-y) <= 5,
                         bpm is not None and abs(bpm-y) > 10], dtype=int)
    delta = np.stack([flags(b[k], y)-flags(a[k], y) for k, y in labels.items()])
    return dict(gained=(delta > 0).sum(0).tolist(), lost=(delta < 0).sum(0).tolist())


def mass_direction(a, b, labels):
    """One vote per participant with shared usable windows."""
    changes = []
    for person in FIT:
        diffs = [b[k][1][y-BPM[0]] - a[k][1][y-BPM[0]]
                 for k, y in labels.items() if k[0] == person]
        if diffs:
            changes.append(np.mean(diffs))
    return dict(lower=int(np.sum(np.array(changes) < 0)),
                higher=int(np.sum(np.array(changes) > 0)))


def tracking():
    records = []
    for rank in FIT:
        with np.load(ROOT/f'{rank}-tracking.npz') as f:
            records.append(np.stack([f[c] for c in CODECS[1:]]))
    out = {}
    for c, rows in zip(CODECS[1:], np.stack(records).transpose(1, 0, 2, 3)):
        src, enc, both, iou = rows.sum((0, 1))
        assert both > 0 and src <= 224*598 and enc <= 224*598
        out[c] = dict(source=int(src), independent=int(enc), both=int(both),
                      mean_iou=round(float(iou/both), 6))
    return out


def evaluate():
    if not __debug__ or FIT != [1, 2, 4, *range(6, 23), *range(33, 41)]:
        raise ValueError('Require FIT and assertions')
    arms = CODECS + FIXED
    with patch.object(train, 'features', candidate.features), patch.object(train, 'CODECS', arms):
        rows = list(train.examples(FIT))
    labels = {(r, j): y for r, c, j, y, x, _ in rows}
    assert len(labels) == 224 and all(labels[r, j] == y for r, c, j, y, x, _ in rows)
    usable = [(r, c, j, y, v04.transform(x), []) for r, c, j, y, x, _ in rows
              if c in CODECS and x is not None]
    assert hashlib.sha256(save({'ranker': train.fit(usable)})).hexdigest() == BASE
    weights = [train.fit([row for row in usable if row[0] % 4 != fold]) for fold in range(4)]

    def run(c, rerank=False):
        pred = {(r, j): None if x is None else predict(x, weights[r % 4], rerank)
                for r, codec, j, y, x, _ in rows if codec == c}
        assert pred.keys() == labels.keys()
        return pred

    preds = {c: run(c) for c in arms}
    common = [k for k in labels if all(p[k] is not None for p in preds.values())]
    full = {c: score(p, labels, labels) for c, p in preds.items()}
    for c, expected in zip(CODECS, [(101, 95, 1), (53, 49, 3), (4, 1, 2)]):
        assert tuple(full[c][m] for m in ('accepted', 'within5', 'over10')) == expected
    matched = {c: score(p, labels, common) for c, p in preds.items()}
    pairs, shared = {}, {}
    subset = {k: labels[k] for k in common}
    for a, b in [('avi', c) for c in arms[1:]] + list(zip(CODECS[1:], FIXED)):
        pairs[a+'_'+b] = paired(preds[a], preds[b], labels)
        shared[a+'_'+b] = dict(**paired(preds[a], preds[b], subset),
                               **mass_direction(preds[a], preds[b], subset))
    result = dict(tracking=tracking(), full=full, common=matched,
                  pairs=pairs, common_pairs=shared, remedy=None)
    ref = matched['28']
    if matched['fixed28']['hits'][0] >= ref['hits'][0]+5:
        result['remedy'] = 'smoothing_required'
    elif ref['top5_rescues'] >= 5 and ref['hits'][2] > ref['shifted_mean'][3]:
        result['remedy'] = 'rerank'
        for c in CODECS:
            new = run(c, True)
            changes = paired(preds[c], new, labels)
            assert changes['gained'][3] == changes['lost'][3] == 0
            changes['changed_readings'] = sum(new[k][2] != preds[c][k][2]
                                              for k in labels if new[k] is not None)
            pairs[c+'_rerank'] = changes
            full[c+'_rerank'] = score(new, labels, labels)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--consent', action='store_true', required=True)
    parser.parse_args()
    print(json.dumps(evaluate(), indent=2, allow_nan=False))
