"""One local, witnessed v0.9 trial. See README for environment and scope."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np

import develop as prior
import fit as v08
import run
from expand import ROOT

BINARY = 'f2c5e20b3e5fd2829650bfb44dcf44cc875dbe00407517429482c00a078f1d0c'
RATCHET = '9a56a409114289e43703d7e7f75978d1dd430e3c9a5cc49793799cb0da070043'


def sinusoid(x, label):
    carrier = np.exp(2j*np.pi*label*np.arange(200)/600)
    phase = np.angle(carrier.conj() @ x[:, 4:216:9].mean(1))
    return np.real(carrier * np.exp(1j*phase))


def targets(records, teacher):
    reliable = {}
    for rank, codec, j, label, x, _ in records:
        if codec != 'avi':
            continue
        bpm = prior.estimate(x, teacher, .25)
        if bpm is None or abs(bpm-label) > 5:
            continue
        wave = run.predict(x, teacher).ravel().astype(float)
        if np.isfinite(wave).all() and wave.std() > 0:
            reliable[rank, j] = label, (wave-wave.mean())/(np.sqrt(2)*wave.std())

    for rank, codec, j, label, x, _ in records:
        if codec == 'avi':
            yield x, sinusoid(x, label)
        elif (rank, j) in reliable:
            expected, clean = reliable[rank, j]
            if label != expected:
                raise ValueError('Misaligned label')
            yield x, .5*(clean + sinusoid(x, label))


def batch(records, teacher):
    xs, ys = zip(*targets(records, teacher))
    rng = np.random.default_rng(909)
    idx = rng.choice(len(xs)*200, 7168, replace=False)
    blocks = [np.vstack(xs)[idx]]
    for i in range(64):
        kind = ('white', 'smooth', 'shared', 'mix50')[i % 4]
        x = run.patches(v08.synthetic(909000+i, kind).repeat(4, axis=1))
        blocks.append(x[rng.choice(200, 16, replace=False)])
    y = np.r_[np.concatenate(ys)[idx], np.zeros(1024)]
    return np.vstack(blocks), y[:, None].astype('<f4')


def student(records, start, folder):
    folder.mkdir()
    clean = [r for r in records if r[1] == 'avi']
    for name in ('teacher', 'student'):
        arrays = (prior.batch(clean) if name == 'teacher'
                  else batch(records, run.load(folder/'teacher.npz')))
        stats = run.train(ROOT/'v07', *arrays, start, folder/f'{name}.npz')
        print(folder.name, name, stats, flush=True)
    return run.load(folder/'student.npz')


def train(work, data, start, commit):
    # Fixed reference procedure also fits the frozen-settings v04 ranker.
    refs = v08.fit(data, start, work/'references')
    dest = work/'checkpoints'
    dest.mkdir()
    folds = {}
    for k in range(5):
        name = 'full' if k == 4 else f'fold{k}'
        outer, inner, validation = prior.split(k)
        if refs[name]['fit_participants'] != outer:
            raise ValueError('Reference split mismatch')

        def subset(ranks):
            return [r for r in data if r[0] in ranks and r[4] is not None]

        tuning = student(subset(inner), start, work/(name+'-inner'))
        valid = subset(validation)
        minimum = max((.25, .4, .55), key=lambda m: prior.utility(valid, tuning, m))
        w, v = student(subset(outer), start, work/(name+'-outer'))
        path = dest/f'{name}.npz'
        np.savez(path, w=w, v=v, minimum=minimum)
        folds[name] = dict(fit_participants=outer, v04_sha256=refs[name]['v04_sha256'],
                           checkpoint_sha256=prior.digest(path))
    v08.write(work/'refs.json', refs)
    v08.write(work/'freeze.json', dict(model='v09', commit=commit, lock=v08.LOCK,
                                      start_sha256=v08.START, folds=folds))


def evaluate(work, data, commit):
    freeze = json.loads((work/'freeze.json').read_text())
    if freeze['commit'] != commit:
        raise ValueError('Source changed')
    refs = v08.restore(work/'references', json.loads((work/'refs.json').read_text()))
    models = {}
    for name, fold in freeze['folds'].items():
        path = work/'checkpoints'/f'{name}.npz'
        if prior.digest(path) != fold['checkpoint_sha256']:
            raise ValueError('Checkpoint changed')
        old, nets, gates = refs[name]
        with np.load(path, allow_pickle=False) as saved:
            # Reuse the v08 single-encode exporter with one additional network.
            models[name] = (old, dict(v08=nets['v08'], v09=run.load(path)),
                            dict(v08=gates['v08'], v09=float(saved['minimum'])))

    rows = v08.paired(data, models, range(100))
    v08.write(work/'matched.json', rows)
    v08.write(work/'fresh.json', v08.paired([], models, range(990000, 990100))['controls'])
    for table in rows.values():
        for row in table:
            del row['v08']
            row['v07'] = row.pop('v09')
    v08.write(work/'pairs.json', dict(schema='v07-pairs/1', freeze=freeze, **rows))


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
            prior.digest(ROOT/'v07') != BINARY or
            subprocess.check_output(['git', 'status', '--porcelain'])):
        parser.error('Expected ratchet, verified executable and clean checkout')
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    if args.stage == 'train':
        subprocess.run([sys.executable, 'v07/check_cpu.py'], check=True)
        if prior.digest(ROOT/'cpu.npz') != v08.START:
            parser.error('Synthetic start mismatch')
        train(args.work, list(prior.rows()), run.load(ROOT/'cpu.npz'), commit)
    else:
        evaluate(args.work, list(prior.rows()), commit)


if __name__ == '__main__':
    main()
