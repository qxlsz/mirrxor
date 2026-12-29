"""Local v0.10 ratchet adapter. See MANIFEST.md before use."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

import numpy as np
from safetensors.numpy import save

import candidate
import develop
from expand import FIT, ROOT
import fit as v08
import run
import train
import v04

BINARY = 'f2c5e20b3e5fd2829650bfb44dcf44cc875dbe00407517429482c00a078f1d0c'
RATCHET = '9a56a409114289e43703d7e7f75978d1dd430e3c9a5cc49793799cb0da070043'


def phase(x, p):
    waves = x[:, 4:216:9].reshape(200, 12, 2).mean(1)
    base = waves * np.exp(-2j*np.pi*p*np.arange(200)/600)[:, None]
    z = np.stack([np.hanning(100) @ base[i:i+100] for i in (0, 50, 100)])
    slope = np.angle((z[1:]*z[:-1].conj()).sum(0)) * 60/(2*np.pi*5)
    return np.clip(slope/2, -1, 1)


def features(x, b, p):
    pooled, full = b[1], b[3]

    def contrast(power, radius=2):
        left, right = power[p-radius], power[p+radius]
        return (right-left)/(right+left+1e-12)

    return np.array([contrast(pooled), contrast(full[:, 1:4].mean(1)),
                     contrast(full[:, 4:7].mean(1)), contrast(full[:, 10:].mean(1)),
                     contrast(pooled, 1), *phase(x, p)])


def shift(p, delta):
    return int(np.clip(p + np.rint(np.clip(delta, -2, 2)), 55, 165))


def interpolate(power, p):
    left, center, right = power[[p-3, p, p+3]]
    curvature = 2*center-left-right
    return shift(p, 1.5*(right-left)/curvature if curvature > 0 else 0)


def mirrored(values):
    n = len(values)
    x = np.zeros((2*n, 217), dtype='<f4')
    x[:n, :28] = np.tile(values, (1, 4))
    x[n:] = -x[:n]
    x[:, -1] = 1
    return x


def predictions(model, x, b):
    old, net = model
    p = None if x is None else v04.estimate(b, old)['bpm']
    if p is None:
        return None, None, None
    pair = mirrored([features(x, b, p)])
    a, c = run.predict(pair, net).ravel()
    return p, shift(p, a-c), interpolate(b[1], p)


def refit(records):
    return train.fit([(r, codec, j, y, v04.transform(b), [])
                      for r, codec, j, y, x, b in records])


def crossfit(records):
    for k in sorted({r[0] % 4 for r in records}):
        old = refit([r for r in records if r[0] % 4 != k])
        for rank, _, _, y, x, b in records:
            if rank % 4 != k:
                continue
            p = v04.estimate(b, old)['bpm']
            if p is not None:
                yield features(x, b, p), np.clip(y-p, -2, 2)/2


def batch(records):
    values, offsets = zip(*crossfit(records))
    idx = np.arange(4096) % len(values)
    y = np.asarray(offsets, dtype='<f4')[idx]
    return mirrored(np.asarray(values)[idx]), np.r_[y, -y][:, None]


def ranker_digest(old):
    return sha256(save({'ranker': old})).hexdigest()


def fit(work, data, commit):
    dest = work/'checkpoints'
    dest.mkdir()
    refs = work/'references'
    refs.mkdir()
    folds = {}
    for k in range(5):
        name = 'full' if k == 4 else f'fold{k}'
        ranks = [r for r in FIT if r % 4 != k]
        records = [row for row in data if row[0] in ranks and row[4] is not None]
        old = refit(records)
        np.save(refs/f'{name}.npy', old)
        path = dest/f'{name}.npz'
        stats = run.train(ROOT/'v07', *batch(records), run.initial(), path)
        print(name, stats, flush=True)
        folds[name] = dict(fit_participants=ranks, v04_sha256=ranker_digest(old),
                           checkpoint_sha256=develop.digest(path))
    v08.write(work/'freeze.json', dict(model='v10', commit=commit, lock=v08.LOCK,
                                      start_sha256=None, folds=folds))


def evaluate(work, data, commit):
    freeze = json.loads((work/'freeze.json').read_text())
    if freeze['commit'] != commit:
        raise ValueError('Source changed')
    models = {}
    for name, fold in freeze['folds'].items():
        path = work/'checkpoints'/f'{name}.npz'
        old = np.load(work/'references'/f'{name}.npy', allow_pickle=False)
        if (develop.digest(path) != fold['checkpoint_sha256']
                or ranker_digest(old) != fold['v04_sha256']):
            raise ValueError('Checkpoint changed')
        models[name] = old, run.load(path)

    windows, controls = [], []
    diagnostic = dict(windows=[], controls=[])

    def outputs(table, fold, x, b):
        p, corrected, parabola = predictions(models[fold], x, b)
        diagnostic[table].append(parabola)
        return dict(fold=fold, v04=p, v07=corrected)

    for rank, codec, j, label, x, b in data:
        windows.append(dict(participant=rank, window=j, codec=codec, label=label,
                            usable=x is not None, **outputs('windows', f'fold{rank % 4}', x, b)))
    for kind in ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60',
                 36, 39, 186, 60, 90, 120):
        for seed in range(100):
            rgb = v08.synthetic(seed, kind)
            x = run.patches(rgb.repeat(4, axis=1))
            controls.append(dict(kind=str(kind), seed=seed,
                                 **outputs('controls', 'full', x, candidate.features(rgb))))
    v08.write(work/'interpolation.json', diagnostic)
    v08.write(work/'pairs.json', dict(schema='v07-pairs/1', freeze=freeze,
                                     windows=windows, controls=controls))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('stage', choices=('train', 'eval'))
    parser.add_argument('--work', required=True, type=Path)
    parser.add_argument('--lock', required=True, choices=[v08.LOCK])
    parser.add_argument('--consent', required=True, action='store_true')
    args = parser.parse_args()
    if (os.environ.get('RATCHET_LOCK') != RATCHET or
            os.environ.get('RATCHET_WORK') != str(args.work) or
            develop.digest(ROOT/'v07') != BINARY or
            subprocess.check_output(['git', 'status', '--porcelain'])):
        parser.error('Expected locked ratchet, pinned binary and clean checkout')
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    stage = fit if args.stage == 'train' else evaluate
    stage(args.work, list(develop.rows()), commit)


if __name__ == '__main__':
    main()
