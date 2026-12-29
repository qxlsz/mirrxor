"""Local grouped FIT abstention experiment. Emit counts only."""
import argparse
from functools import lru_cache
import hashlib
import json

import numpy as np
from safetensors.numpy import save

import candidate
from cache import CODECS
from compare_expanded import synthetic
from expand import FIT, ROOT
from fit_expanded import blood_fit, examples
from fit_v04 import transformed
from regions_fit import inventory
from signal_fit import BASE
import v04
from verify_pairs import check

GROUPS = frozenset(range(4))
KINDS = ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60',
         36, 39, 186, 60, 90, 120)
SOFT = {'unstable', 'pos_disagreement', 'weak_consensus', 'weak_peak', 'competing_peak'}


def observe(x, weights):
    if x is None:
        return None, False, None
    diag = v04.diagnostics(x, weights, v04.TILT)
    decision = v04.decide(diag, v04.GATES)
    values, peak, margin = diag
    bpm, raw, _, _, _, phase, support, mass, quality, local, _, _, lag = values
    accepted = decision['bpm'] is not None
    assert not accepted or decision['bpm'] == bpm
    # candidate.decide checks all six hard gates before the soft ones.
    if not accepted and decision['reasons'][0] not in SOFT:
        return bpm, False, None
    evidence = np.array([peak, margin, phase, support, mass, quality, local,
                         abs(bpm-raw), lag])
    assert np.isfinite(evidence).all()
    return bpm, accepted, evidence


def sigmoid(z):
    return np.exp(-np.logaddexp(0, -z))


def logistic(samples):
    x, y = map(np.asarray, zip(*samples))
    mean, scale = x.mean(0), np.maximum(x.std(0), 1e-10)
    a = np.column_stack((np.ones(len(y)), (x-mean)/scale))
    penalty = np.diag([0.] + [5.]*x.shape[1])
    w = np.zeros(a.shape[1])
    for _ in range(50):
        p = sigmoid(a @ w)
        grad = a.T @ (p-y) + penalty @ w
        if np.max(abs(grad)) < 1e-8:
            return lambda e: float(sigmoid(w[0] + ((e-mean)/scale) @ w[1:]))
        w -= np.linalg.solve((a.T * (p*(1-p))) @ a + penalty, grad)
    raise ValueError('Logistic fit did not converge')


def select(additions):
    best = (0, np.inf)
    for t in (.90, .925, .95, .975, .99):
        errors = [err for p, err in additions if p >= t]
        if not any(err > 10 for err in errors):
            best = max(best, (sum(err <= 5 for err in errors), t))
    return best[1]


def pipeline(rows, binary):
    usable = transformed([row for row in rows if row[4] is not None])

    @lru_cache(None)
    def ranker(groups):
        return blood_fit([row for row in usable if row[0] % 4 in groups], binary)

    def excluded(groups, fold):
        assert fold not in groups
        weights = ranker(groups)
        for rank, codec, _, label, x, _ in rows:
            if rank % 4 == fold:
                bpm, accepted, e = observe(x, weights)
                yield codec, None if bpm is None else abs(bpm-label), accepted, e

    @lru_cache(None)
    def confidence(groups):
        return logistic([(e, err <= 5) for g in sorted(groups)
                         for _, err, _, e in excluded(groups-{g}, g) if e is not None])

    def threshold(groups):
        additions = []
        for g in sorted(groups):
            inner = groups-{g}
            score = confidence(inner)
            additions.extend((score(e), err) for _, err, accepted, e in excluded(inner, g)
                             if not accepted and e is not None)
        return select(additions)

    results, models = [], []
    for fold in [*sorted(GROUPS), None]:
        groups = GROUPS-{fold}
        score, t = confidence(groups), threshold(groups)
        models.append((ranker(groups), score, t))
        if fold is None:
            assert hashlib.sha256(save({'ranker': ranker(groups)})).hexdigest() == BASE
            continue
        for codec, err, accepted, e in excluded(groups, fold):
            recovered = not accepted and e is not None and score(e) >= t
            results.append((codec, err, accepted, e is not None, recovered))
    return results, models


def counts(rows):
    def metrics(errors):
        return dict(accepted=len(errors), within5=sum(e <= 5 for e in errors),
                    over10=sum(e > 10 for e in errors))

    old, new, withheld, eligible, added = [], [], [], [], []
    for _, err, accepted, allowed, recovered in rows:
        assert not recovered or (allowed and not accepted and err is not None)
        if accepted:
            old.append(err)
        elif err is not None:
            withheld.append(err)
            if allowed:
                eligible.append(err)
        if recovered:
            added.append(err)
        if accepted or recovered:
            new.append(err)
    return dict(scheduled=len(rows), structural=len(rows)-len(old)-len(withheld),
                usable_withheld=len(withheld), withheld_hits=sum(e <= 5 for e in withheld),
                eligible=len(eligible), eligible_hits=sum(e <= 5 for e in eligible),
                baseline=metrics(old), candidate=metrics(new), additions=metrics(added),
                lost_within5=0)


def controls(models):
    out = {}
    for kind in KINDS:
        target = kind if kind in (60, 90, 120) else None
        totals = np.zeros((2, 5), dtype=int)
        for seed in range(100):
            x = candidate.features(synthetic(seed, kind))
            for i, (weights, score, t) in enumerate(models):
                bpm, accepted, e = observe(x, weights)
                new = accepted or (e is not None and score(e) >= t)
                totals[int(i == 4)] += [1, accepted, new, (bpm if accepted else None) != target,
                                        (bpm if new else None) != target]
        out[str(kind)] = {k: dict(zip(('attempts', 'baseline', 'candidate',
                                      'baseline_failures', 'failures'), vals))
                          for k, vals in zip(('outer', 'full'), totals.tolist())}
    return out


def evaluate(binary):
    if not __debug__:
        raise ValueError('Assertions required')
    for rank, avi, npy in inventory():
        for suffix, digest in [('avi', avi), ('npy', npy)]:
            assert hashlib.sha256((ROOT/f'{rank}.{suffix}').read_bytes()).hexdigest() == digest
        check(rank)
    rows = list(examples(FIT))
    labels = {(r, j): y for r, c, j, y, _, _ in rows}
    assert len(rows) == 672 and len(labels) == 224
    for codec in CODECS:
        assert {(r, j): y for r, c, j, y, _, _ in rows if c == codec} == labels
    results, models = pipeline(rows, binary)
    encodes = {c: counts([row for row in results if row[0] == c]) for c in CODECS}
    for c, expected in zip(CODECS, [(101, 95, 1), (53, 49, 3), (4, 1, 2)]):
        assert encodes[c]['scheduled'] == 224
        assert tuple(encodes[c]['baseline'].values()) == expected
    pooled, noise = counts(results), controls(models)
    passed = (pooled['additions']['within5'] > 0 and not pooled['additions']['over10']
              and not any(v['failures'] for group in noise.values() for v in group.values()))
    return dict(encodes=encodes, pooled=pooled, controls=noise, passed=passed,
                disabled_outer=sum(t == np.inf for _, _, t in models[:-1]),
                disabled_full=models[-1][2] == np.inf)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--consent', required=True, action='store_true')
    parser.add_argument('--binary', required=True)
    print(json.dumps(evaluate(parser.parse_args().binary), indent=2, allow_nan=False))
