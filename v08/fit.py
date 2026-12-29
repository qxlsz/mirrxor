"""Local nested FIT only. Run from repo root with PYTHONPATH=pulse:v07."""
import argparse
import json
import os
import subprocess
from hashlib import sha256

import numpy as np
from safetensors.numpy import save

import candidate
import develop as prior
from compare_expanded import synthetic
from expand import FIT, ROOT
import run
import train
import v04

START = '507e51df34ccaf23fccc04771a07877370882f52bf1c36e0f45a807b55b1579b'
NAMES = ('clean', 'robust', 'v08')
LOCK = 'cc0c6f55dfffc853120279a33dfcc814c5a996b256cffe58b3aecda5053abc49'
AUDIT = ROOT/'audit'


def robust_batch(records):
    x, y = prior.batch(records + [row for row in records if row[1] == '43'])
    rng = np.random.default_rng(808)
    x[:7168, :-1] += rng.normal(0, .08, (7168, 216))
    for i in range(64):
        kind = ('white', 'smooth', 'shared', 'mix50')[i % 4]
        patches = run.patches(synthetic(808000+i, kind).repeat(4, axis=1))
        offset = 7168+16*i
        x[offset:offset+16] = patches[rng.choice(200, 16, replace=False)]
    y[7168:] = 0
    return x, y


def train_pair(records, start, folder):
    # No checkpoint inputs other than one shared initialization. Keep the
    # endpoints in this invocation so no other fold can enter the midpoint.
    nets = {}
    for name, batch in zip(NAMES[:2], (prior.batch, robust_batch)):
        path = folder/f'{name}.npz'
        stats = run.train(ROOT/'v07', *batch(records), start, path)
        print(folder.name, name, stats, flush=True)
        nets[name] = run.load(path)
    nets['v08'] = tuple((a+b)*.5 for a, b in zip(nets['clean'], nets['robust']))
    return nets


def fit(data, start, folder):
    folds = {}
    for key in NAMES:
        (folder/key/'checkpoints').mkdir(parents=True)
    for k in range(5):
        name = 'full' if k == 4 else f'fold{k}'
        outer, inner, validation = prior.split(k)
        if (set(inner) & set(validation) or sorted(inner+validation) != outer
                or outer != [r for r in FIT if r % 4 != k]):
            raise ValueError('Participant split mismatch')

        def subset(ranks):
            return [r for r in data if r[0] in ranks and r[4] is not None]

        dest = folder/name
        dest.mkdir()
        tuning = train_pair(subset(inner), start, dest)
        valid = subset(validation)
        gates = {key: max((.25, .4, .55), key=lambda m: prior.utility(valid, net, m))
                 for key, net in tuning.items()}
        records = subset(outer)
        old = train.fit([(r, c, j, y, v04.transform(b), [])
                         for r, c, j, y, _, b in records])
        nets = train_pair(records, start, dest)
        hashes = {}
        for key, (w, v) in nets.items():
            path = folder/key/'checkpoints'/f'{name}.npz'
            np.savez(path, w=w, v=v, minimum=gates[key])
            hashes[key] = prior.digest(path)
        np.save(dest/'v04.npy', old)
        folds[name] = dict(fit_participants=outer,
                           v04_sha256=sha256(save({'ranker': old})).hexdigest(),
                           checkpoints=hashes)
    return folds


def restore(folder, folds):
    models = {}
    for name, fold in folds.items():
        old = np.load(folder/name/'v04.npy', allow_pickle=False)
        if sha256(save({'ranker': old})).hexdigest() != fold['v04_sha256']:
            raise ValueError('Baseline changed')
        nets, gates = {}, {}
        for key in NAMES:
            path = folder/key/'checkpoints'/f'{name}.npz'
            if prior.digest(path) != fold['checkpoints'][key]:
                raise ValueError('Frozen checkpoint changed')
            nets[key] = run.load(path)
            with np.load(path, allow_pickle=False) as f:
                gates[key] = float(f['minimum'])
        for a, b, m in zip(*nets.values()):
            np.testing.assert_array_equal((a+b)*.5, m)
        models[name] = old, nets, gates
    return models


def predictions(model, x, b):
    if x is None:
        return dict.fromkeys(('v04', *(NAMES if model is None else model[1])))
    old, nets, gates = model
    bpm = v04.estimate(b, old)['bpm']
    result = dict(v04=None if bpm is None else int(bpm))
    for key in nets:
        result[key] = prior.estimate(x, nets[key], gates[key])
    return result


def paired(data, models, seeds):
    windows, controls = [], []
    for rank, codec, j, label, x, b in data:
        fold = f'fold{rank % 4}'
        windows.append(dict(participant=rank, window=j, codec=codec, label=label,
                            fold=fold, usable=x is not None, **predictions(models[fold], x, b)))
    for kind in ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60',
                 36, 39, 186, 60, 90, 120):
        for seed in seeds:
            rgb = synthetic(seed, kind)
            x = run.patches(rgb.repeat(4, axis=1))
            controls.append(dict(kind=str(kind), seed=seed, fold='full',
                                 **predictions(models['full'], x, candidate.features(rgb))))
    return dict(windows=windows, controls=controls)


def trial(rows, folds, key, commit):
    def select(row):
        return dict({k: v for k, v in row.items() if k not in NAMES}, v07=row[key])

    manifest = {name: dict(fit_participants=f['fit_participants'],
                           v04_sha256=f['v04_sha256'],
                           checkpoint_sha256=f['checkpoints'][key])
                for name, f in folds.items()}
    freeze = dict(model='v08-'+key, commit=commit, lock=LOCK, start_sha256=START, folds=manifest)
    return dict(schema='v07-pairs/1', freeze=freeze,
                windows=list(map(select, rows['windows'])),
                controls=list(map(select, rows['controls'])))


def write(path, data):
    with path.open('x') as f:
        json.dump(data, f, allow_nan=False)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('--consent', action='store_true', required=True)
    parser.add_argument('--lock', required=True, choices=[LOCK])
    args = parser.parse_args()
    start = ROOT/'cpu.npz'
    if prior.digest(start) != START or subprocess.check_output(['git', 'status', '--porcelain']):
        parser.error('Expected verified CPU start and clean tree')
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    AUDIT.mkdir()
    data = list(prior.rows())
    folds = fit(data, run.load(start), AUDIT)
    write(AUDIT/'freeze.json', dict(commit=commit, lock=args.lock, folds=folds,
                                    binary=prior.digest(ROOT/'v07'), start=START))
    models = restore(AUDIT, folds)
    rows = paired(data, models, range(100))
    for key in NAMES:
        write(AUDIT/key/'pairs.json', trial(rows, folds, key, commit))
    fresh = paired([], models, range(880000, 880100))
    write(AUDIT/'fresh.json', fresh['controls'])
    restore(AUDIT, folds)


if __name__ == '__main__':
    main()
