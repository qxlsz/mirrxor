"""Local FIT-only adaptation. All predictions and fitted parameters are private."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

import numpy as np
from safetensors.numpy import save

import candidate
from compare_expanded import synthetic
from expand import FIT, ROOT
import pulse
import run
import train
import v04


def rows():
    if FIT != [1, 2, 4, *range(6, 23), *range(33, 41)]:
        raise ValueError("Unexpected development split")
    times = np.arange(598)/29.9
    for rank in FIT:
        ppg = np.load(ROOT/f'{rank}.npy', allow_pickle=False)
        if ppg.ndim != 1 or not 5100 < len(ppg) < 5500 or not np.isfinite(ppg).all():
            raise ValueError('Bad contact trace')
        for codec in train.CODECS:
            with np.load(ROOT/f'patch-{rank}-{codec}.npz') as record:
                for j in range(8):
                    ref = np.interp(pulse.GRID + 20*j, np.arange(len(ppg))/29.9, ppg)
                    spec = pulse.power(ref)[pulse.BPM]
                    if not spec.max() > 0:
                        raise ValueError('No reference peak')
                    label = int(pulse.BPM[spec.argmax()])
                    raw = record[f'arr_{2*j}']
                    flags = set(record[f'arr_{2*j+1}'].tolist())
                    rgb = pulse.resample(times, raw[:, :3], flags)
                    x = old = None
                    if rgb is not None:
                        old = candidate.features(rgb)
                        ok = np.isfinite(raw[:, :3]).all((1, 2))
                        pixels = np.stack([np.interp(pulse.GRID, times[ok], v)
                                           for v in raw[ok, 3:].reshape(-1, 36).T], 1)
                        x = run.patches(pixels.reshape(600, 3, 2, 2, 3))
                    yield rank, codec, j, label, x, old


def batch(data):
    xs, ys = [], []
    for _, _, _, label, x, _ in data:
        # Weak supervision: training contact frequency, phase from center pixels.
        carrier = np.exp(2j*np.pi*label*np.arange(200)/600)
        phase = np.angle(carrier.conj() @ x[:, 4:216:9].mean(1))
        xs.append(x)
        ys.append(np.real(carrier * np.exp(1j*phase)))
    idx = np.random.default_rng(234).choice(len(xs)*200, 8192, replace=False)
    return np.vstack(xs)[idx], np.concatenate(ys)[idx, None].astype('<f4')


def estimate(x, weights, minimum):
    wave = run.predict(x, weights).ravel()

    def spectrum(y):
        return abs(np.fft.rfft((y-y.mean())*np.hanning(len(y)), n=600))**2

    p = spectrum(wave)
    bpm = int(p[30:211].argmax()) + 30
    if not 55 <= bpm <= 165 or p[bpm-3:bpm+4].sum() < minimum*p[30:211].sum():
        return None
    for half in np.split(wave, 2):
        if abs(int(spectrum(half)[30:211].argmax()) + 30 - bpm) > 10:
            return None
    return bpm


def split(k):
    outer = [r for r in FIT if r % 4 != k]
    validation = outer[::4]
    return outer, [r for r in outer if r not in validation], validation


def utility(rows, weights, minimum):
    score = 0
    for _, _, _, y, x, _ in rows:
        bpm = estimate(x, weights, minimum)
        if bpm is not None:
            error = abs(y-bpm)
            score += (error <= 5) - 4*(error > 10) - .02*error
    return score


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def fit(data, start, folder):
    models, folds = {}, {}
    for k in range(5):
        name = 'full' if k == 4 else f'fold{k}'
        outer, inner, validation = split(k)

        def subset(ranks):
            return [r for r in data if r[0] in ranks and r[4] is not None]

        tmp = folder/'inner.npz'
        run.train(ROOT/'v07', *batch(subset(inner)), start, tmp)
        tuning = run.load(tmp)
        tmp.unlink()
        minimum = max((.25, .4, .55), key=lambda m: utility(subset(validation), tuning, m))
        records = subset(outer)
        old = train.fit([(r, c, j, y, v04.transform(b), [])
                         for r, c, j, y, _, b in records])
        dest = folder/f'{name}.npz'
        stats = run.train(ROOT/'v07', *batch(records), start, dest)
        w, v = run.load(dest)
        np.savez(dest, w=w, v=v, minimum=minimum)
        with np.load(dest, allow_pickle=False) as saved:
            models[name] = old, run.load(dest), float(saved['minimum'])
        folds[name] = dict(checkpoint_sha256=digest(dest),
                           v04_sha256=sha256(save({'ranker': old})).hexdigest(),
                           fit_participants=outer)
        print(name, stats, flush=True)
    return models, folds


def predictions(model, x, b):
    old, net, minimum = model
    if x is None:
        return dict(v04=None, v07=None)
    bpm = v04.estimate(b, old)['bpm']
    return dict(v04=None if bpm is None else int(bpm), v07=estimate(x, net, minimum))


def paired(data, models):
    windows, controls = [], []
    for rank, codec, j, label, x, b in data:
        fold = f'fold{rank % 4}'
        windows.append(dict(participant=rank, window=j, codec=codec, label=label,
                            fold=fold, usable=x is not None, **predictions(models[fold], x, b)))
    for kind in ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60',
                 36, 39, 186, 60, 90, 120):
        for seed in range(100):
            rgb = synthetic(seed, kind)
            x = run.patches(rgb.repeat(4, axis=1))
            controls.append(dict(kind=str(kind), seed=seed, fold='full',
                                 **predictions(models['full'], x, candidate.features(rgb))))
    return dict(windows=windows, controls=controls)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('--consent', action='store_true', required=True)
    parser.add_argument('mode', choices=['cpu', 'gpu'])
    parser.add_argument('--start', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--lock', required=True)
    args = parser.parse_args()
    if digest(args.start) != args.sha256 or subprocess.check_output(['git', 'status', '--porcelain']):
        parser.error('Verify synthetic checkpoint and use clean tree')
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    folder = ROOT/args.mode
    folder.mkdir(mode=0o700)
    data = list(rows())
    models, folds = fit(data, run.load(args.start), folder)
    freeze = dict(model='v07-'+args.mode, commit=commit, lock=args.lock,
                  start_sha256=args.sha256, folds=folds)
    output = dict(schema='v07-pairs/1', freeze=freeze, **paired(data, models))
    (folder/'pairs.json').write_text(json.dumps(output, allow_nan=False))
