"""Grouped FIT comparison. No contact inputs to prediction."""
import hashlib
import json
import os
import subprocess

import numpy as np
from safetensors.numpy import save

import candidate
from compare_expanded import synthetic
from contact_fit import targets
from expand import FIT, ROOT
import hybrid as h
import run
import spectral
import train
import v04

RULE = 'waveform-v06-spectral'
LOCK = '45b5b56bffd4c6cfbb7338b1631a22d77d1302cea10132db82f6480903faf20c'


def fit(data, spectra, k):
    people = [r for r in FIT if r % 4 != k]
    usable = [row for row in data if row[0] in people and row[4] is not None]
    base = train.fit([(r, c, j, y, v04.transform(b), []) for r, c, j, y, _, b in usable])
    paired = [(x, spectra[r, j]) for r, _, j, _, x, _ in usable if (r, j) in spectra]
    indices = np.random.default_rng(234).choice(len(paired), 256, replace=False)
    w = spectral.learn(np.stack([spectral.design(paired[i][0]) for i in indices]),
                       np.stack([paired[i][1] for i in indices]))
    return (base, w), people


def predict(x, b, weights):
    a = None if x is None else v04.estimate(b, weights[0])['bpm']
    return dict(v04=a, hybrid=None if a is None else spectral.bpm(x, weights[1]))


def evaluate(lock):
    os.umask(0o077)
    if not __debug__ or lock != LOCK or subprocess.check_output(['git', 'status', '--porcelain']):
        raise ValueError('Require locked audit, clean tree and integrity checks')
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    spectra, labels, stats = targets()
    data = list(h.development())
    assert all(labels[r, j] == y for r, _, j, y, _, _ in data)
    folds, rows, controls = {}, [], []
    for k in range(5):
        fold = 'full' if k == 4 else f'fold{k}'
        (base, w), people = fit(data, spectra, k)
        folds[fold] = h.provenance((base, (w, np.empty(0))), people, RULE)
        if k == 4:
            if hashlib.sha256(save({'ranker': base})).hexdigest() != h.BASE:
                raise ValueError('Full baseline mismatch')
            for kind in h.KINDS:
                for seed in range(100):
                    rgb = synthetic(seed, kind)
                    controls.append(dict(kind=str(kind), seed=seed, fold=fold,
                                         **predict(run.patches(rgb), candidate.features(rgb), (base, w))))
        else:
            for r, c, j, y, x, b in data:
                if r % 4 == k:
                    assert r not in people
                    rows.append(dict(participant=r, window=j, codec=c, label=y,
                                     structural=x is None, fold=fold, **predict(x, b, (base, w))))
    # The legacy reporter expects an optional standalone arm. Leave it empty
    # and export only the two actual predictions to the independent audit.
    result = h.report([dict(row, temporal=None) for row in rows],
                      [dict(row, temporal=None) for row in controls])
    for cell in [result['pooled'], *result['encodes'].values()]:
        for key in ('temporal', 'temporal_vs_single', 'shared'):
            del cell[key]
    for cell in result['controls'].values():
        del cell['temporal']
    freeze = dict(model=RULE, commit=commit, lock=lock, folds=folds)
    for row in rows:
        del row['structural']
    with (ROOT/'waveform-pairs.json').open('x') as f:
        json.dump(dict(schema='hybrid-pairs/1', freeze=freeze,
                       windows=rows, controls=controls), f, allow_nan=False)
    return dict(commit=commit, audit_lock=lock, binary=h.sha(ROOT/'spectral'),
                reference=stats, **result)


if __name__ == '__main__':
    print(json.dumps(evaluate(h.arguments().lock), indent=2, allow_nan=False))
