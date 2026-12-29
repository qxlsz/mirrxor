"""Private FIT experiment. Only aggregate output may leave the workspace."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from unittest.mock import patch

import numpy as np
from safetensors.numpy import save

import candidate
from compare_expanded import synthetic
import develop
from expand import FIT, ROOT
from peak_metrics import metrics, transitions
import run
import train
import v04
from verify_pairs import check

START = ROOT/'checkpoint.npz'
SHA = '7d3c8d9c8dcf43d70778f065202244fafca7f32df4d08bd15395ba4a58282e1e'
BASE = 'bb462c2e874836ea2586222c3cbe80c4e6b9f4c6714c86438db1c4b128d1531a'
OUT = ROOT/'hybrid'
KINDS = ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60',
         36, 39, 186, 60, 90, 120)
RULE = 'hybrid-v05-both'
MODELS = ('v04', 'temporal', 'hybrid')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def development():
    if FIT != [1, 2, 4, *range(6, 23), *range(33, 41)]:
        raise ValueError('FIT drift')
    for rank in FIT:
        check(rank)
    with patch.object(train, 'features', lambda rgb: rgb):
        for r, c, j, y, rgb, _ in train.examples(FIT):
            x, b = (None, None) if rgb is None else (run.patches(rgb), candidate.features(rgb))
            yield r, c, j, y, x, b


def fit(data, excluded, start, path):
    if any(row[0] not in FIT for row in data):
        raise ValueError('Non-FIT participant')
    people = [r for r in FIT if r % 4 not in excluded]
    subset = [row for row in data if row[0] in people and row[4] is not None]
    assert set(people).isdisjoint(r for r in FIT if r % 4 in excluded)
    assert all(r in FIT and r % 4 not in excluded for r, *_ in subset)
    base = train.fit([(r, c, j, y, v04.transform(b), [])
                      for r, c, j, y, _, b in subset])
    run.train(ROOT/'temporal', *develop.batch(subset), start, path)
    return (base, run.load(path)), people


def provenance(weights, people, rule):
    base, (w, v) = weights
    h = hashlib.sha256(rule.encode() + b'\0')
    for a in (base, w, v):
        h.update(np.asarray(a, dtype='<f4').tobytes())
    return dict(checkpoint_sha256=h.hexdigest(), fit_participants=people)


def choose(base, temporal):
    return base if base is None or temporal is None else temporal


def predict(x, b, weights):
    if x is None:
        return None, None
    return v04.estimate(b, weights[0])['bpm'], develop.estimate(x, weights[1])


def counts(rows):
    y = np.array([r['label'] for r in rows])
    errors = abs(np.array([[r[k] for r in rows] for k in MODELS], float) - y)
    a, t, h = errors
    assert np.array_equal(np.isfinite(a), np.isfinite(h))
    both = np.isfinite(a) & np.isfinite(t)
    result = dict(structural=sum(r['structural'] for r in rows),
                  changed=sum(r['hybrid'] != r['v04'] for r in rows),
                  vs_single=transitions(a, h), temporal_vs_single=transitions(a, t),
                  shared={k: metrics(e[both]) for k, e in zip(MODELS, errors)})
    for key, e in zip(MODELS, errors):
        m = metrics(e)
        result[key] = dict(**m, coverage=m['accepted']/len(rows), yield5=m['within5']/len(rows))
    return result


def report(rows, controls):
    assert {(r['participant'], r['codec'], r['window']) for r in rows} == {
        (p, c, j) for p in FIT for c in train.CODECS for j in range(8)}
    assert len(rows) == 672 and len(controls) == 1300
    assert len({(r['participant'], r['window'], r['label']) for r in rows}) == 224
    cells = {c: counts([r for r in rows if r['codec'] == c]) for c in train.CODECS}
    failures = []
    for (c, cell), expected in zip(cells.items(), [(53,101,95,1), (53,53,49,3), (48,4,1,2)]):
        a, h = cell['v04'], cell['hybrid']
        assert (cell['structural'], a['accepted'], a['within5'], a['over10']) == expected
        if h['within5'] < a['within5']:
            failures.append(c + '_yield')
        if h['over10'] > a['over10']:
            failures.append(c + '_large')
    total = counts(rows)
    if total['hybrid']['over10'] >= total['v04']['over10']:
        failures.append('pooled_large')
    if total['vs_single']['new_from_accurate']:
        failures.append('accurate_to_large')
    noise = {}
    for kind in KINDS:
        group = [r for r in controls if r['kind'] == str(kind)]
        assert {r['seed'] for r in group} == set(range(100))
        target = kind if kind in (60, 90, 120) else None
        noise[str(kind)] = {k: dict(accepted=sum(r[k] is not None for r in group),
                                    failures=sum(r[k] != target for r in group)) for k in MODELS}
        if noise[str(kind)]['hybrid']['failures']:
            failures.append('control_' + str(kind))
    return dict(encodes=cells, pooled=total, controls=noise, failures=failures)


def evaluate(lock, name=RULE, filename='pairs.json', selector=None):
    os.umask(0o077)
    if not re.fullmatch('[a-f0-9]{64}', lock):
        raise ValueError('Provide the independent audit lock digest')
    if not __debug__ or sha(START) != SHA or subprocess.check_output(['git', 'status', '--porcelain']):
        raise ValueError('Require integrity checks, verified start and clean source')
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    OUT.mkdir(mode=0o700, exist_ok=True)
    data, start = list(development()), run.load(START)
    folds, rows, controls, rules = {}, [], [], {}
    for k in range(5):
        fold = 'full' if k == 4 else f'fold{k}'
        weights, people = fit(data, {k}, start, OUT/f'{fold}.npz')
        if k == 4 and hashlib.sha256(save({'ranker': weights[0]})).hexdigest() != BASE:
            raise ValueError('Full v0.4 checkpoint differs from pulse/v04.sha256')
        assert set(people) == set(FIT) - {r for r in FIT if r % 4 == k}
        rule, decide = (name, choose) if selector is None else selector(
            [row for row in data if row[0] in people], k, start)
        folds[fold] = provenance(weights, people, rule)
        rules[fold] = rule

        def outputs(x, b):
            a, t = predict(x, b, weights)
            h = decide(a, t) if selector is None else decide(a, t, x, weights[1])
            assert (h is None) == (a is None)
            return dict(fold=fold, v04=a, temporal=t, hybrid=h)

        if k == 4:
            for kind in KINDS:
                for seed in range(100):
                    rgb = synthetic(seed, kind)
                    controls.append(dict(kind=str(kind), seed=seed,
                                         **outputs(run.patches(rgb), candidate.features(rgb))))
        else:
            for r, c, j, y, x, b in data:
                if r % 4 == k:
                    assert r not in people
                    rows.append(dict(participant=r, window=j, codec=c, label=y,
                                     structural=x is None, **outputs(x, b)))
    result = report(rows, controls)
    freeze = dict(model=name, commit=commit, lock=lock, folds=folds)
    def export(items):
        return [{k: v for k, v in row.items() if k != 'structural'}
                for row in items]
    with (OUT/filename).open('x') as f:
        json.dump(dict(schema='hybrid-pairs/1', freeze=freeze,
                       windows=export(rows), controls=export(controls)), f, allow_nan=False)
    result.update(commit=commit, synthetic=SHA, binary=sha(ROOT/'temporal'), v04_full=BASE,
                  audit_lock=lock, rules=rules,
                  checkpoints={k: v['checkpoint_sha256'] for k, v in folds.items()})
    return result


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument('--consent', action='store_true', required=True)
    parser.add_argument('--lock', required=True)
    return parser.parse_args()


if __name__ == '__main__':
    print(json.dumps(evaluate(arguments().lock), indent=2, allow_nan=False))
