"""Paired FIT-only projection experiment. See SIGNATURE.md."""
import argparse
import hashlib
import json
from unittest.mock import patch

import numpy as np
from safetensors.numpy import save

from cache import CODECS
import candidate
from context_v04 import evidence
from controls import fixture
from expand import FIT, ROOT
from fit_v04 import folded
from pulse import BPM
from regions_fit import inventory
from signal_fit import BASE, peaks
import train
import v04
from verify_pairs import check


def project(rgb):
    x = rgb.mean(1)
    x = x / np.maximum(x.mean(0), 1e-12) - 1
    fft = np.fft.rfft(x * np.hanning(len(x))[:, None], 1800, axis=0)[BPM]
    cov = (fft.conj().T @ fft).real / len(BPM)
    direction = np.array([.33, .77, .53])
    w = np.linalg.solve(cov + np.eye(3)*max(.05*cov.trace()/3, 1e-12), direction)
    power = abs(fft @ (w / (w @ direction)))**2
    return power / power.sum() if power.sum() else power


def scaled(x):
    high = abs(x).max()
    return x / high if high else x


def five(scores):
    top = peaks(scores)
    local = len(top)
    if local < 5:
        for i in np.argsort(-scores, kind='stable'):
            if all(abs(BPM[i]-b) > 10 for b in top):
                top.append(int(BPM[i]))
                if len(top) == 5:
                    break
    assert len(top) == 5
    return top, local


def infer(rgb, weights):
    if rgb is None:
        return None
    x = candidate.features(rgb)
    old = v04.estimate(x, weights)['bpm']
    scores = evidence(x, weights, v04.TILT)
    base, n = five(scores)
    assert old is None or old == base[0]
    top, m = five(.75*scaled(scores) + .25*scaled(project(rgb)))
    new = top[0] if old is not None and 55 <= top[0] <= 165 else old
    return (base, n, old), (top, m, new)


def summarize(pred, labels):
    # Axes are rotation, arm, then oracle hit, accurate reading, large miss.
    totals = np.zeros((len(FIT), 2, 3), dtype=int)
    gains = np.zeros(3, dtype=int)
    losses = gains.copy()
    filled = np.zeros(2, dtype=int)
    fill_hits = filled.copy()
    supported = filled.copy()
    accepted = changed = usable = rescued = out_of_range = 0
    for (r, j), pair in pred.items():
        if pair is None:
            continue
        usable += 1
        old, new = (arm[2] for arm in pair)
        assert (old is None) == (new is None)
        accepted += old is not None
        changed += old != new
        out_of_range += old is not None and not 55 <= pair[1][0][0] <= 165
        refs = np.roll([labels[p, j] for p in FIT], -FIT.index(r))
        flags = np.zeros_like(totals)
        for a, (top, n, reading) in enumerate(pair):
            hit = abs(np.subtract.outer(refs, top)) <= 5
            flags[:, a, 0] = hit.any(1)
            filled[a] += n < 5
            fill_hits[a] += hit[0].any() and not hit[0, :n].any()
            if reading is not None:
                flags[:, a, 1] = abs(reading-refs) <= 5
                flags[:, a, 2] = abs(reading-refs) > 10
        if flags[0, 0, 2]:
            supported += flags[0, :, 0]
            rescued += int(flags[0, 1, 0] and not flags[0, 0, 0])
        totals += flags
        delta = flags[0, 1]-flags[0, 0]
        gains += delta > 0
        losses += delta < 0
    result = dict(scheduled=len(pred), usable=usable, accepted=accepted,
                  changed=changed, range_fallback=out_of_range,
                  filled=filled.tolist(), fill_hits=fill_hits.tolist(),
                  supported=supported.tolist(), rescued=rescued,
                  actual=totals[0].tolist(), gains=gains.tolist(), losses=losses.tolist())
    shifted = totals[1:, :, :2]
    result['shift_max'] = shifted.max(0).tolist()
    result['shift_sum'] = shifted.sum(0).tolist()
    return result


def noise(weights):
    result = {}
    for kind in ('flat', 'white', 'smooth', 'shared'):
        pairs = [infer(fixture(seed, kind), weights) for seed in range(9000, 9100)]
        result[kind] = [sum(pair[a][2] is not None for pair in pairs) for a in range(2)]
    return result


def evaluate():
    if not __debug__:
        raise ValueError('Require assertions')
    for rank, avi, npy in inventory():
        for suffix, digest in [('avi', avi), ('npy', npy)]:
            assert hashlib.sha256((ROOT/f'{rank}.{suffix}').read_bytes()).hexdigest() == digest
        check(rank)
    with patch.object(train, 'features', lambda rgb: rgb):
        rows = list(train.examples(FIT))
    assert [(r, c, j) for r, c, j, *_ in rows] == [
        (r, c, j) for r in FIT for c in CODECS for j in range(8)]
    labels = {(r, j): y for r, c, j, y, *_ in rows}
    assert all(labels[r, j] == y for r, c, j, y, *_ in rows)
    usable = [(r, c, j, y, v04.transform(candidate.features(rgb)), flags)
              for r, c, j, y, rgb, flags in rows if rgb is not None]
    full = train.fit(usable)
    assert hashlib.sha256(save({'ranker': full})).hexdigest() == BASE
    models = folded(usable)
    result = {}
    for c, expected in zip(CODECS, [(101, 95, 1), (53, 49, 3), (4, 1, 2)]):
        pred = {(r, j): infer(rgb, models[r % 4])
                for r, codec, j, _, rgb, _ in rows if codec == c}
        report = summarize(pred, labels)
        assert (report['accepted'], *report['actual'][0][1:]) == expected
        result[c] = report
    return dict(encodes=result, noise=noise(full))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--consent', action='store_true', required=True)
    parser.parse_args()
    print(json.dumps(evaluate(), indent=2, allow_nan=False))
