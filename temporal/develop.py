"""Local development only. Never stage this file or MCD data remotely."""
import argparse
import json
import os
from pathlib import Path
from unittest.mock import patch

import numpy as np

import candidate
import controls
from expand import FIT
import pulse
import train as reference
import v04
import run


def rows(comparator):
    if FIT != [1, 2, 4, *range(6, 23), *range(33, 41)]:
        raise ValueError('Unexpected development split')
    # Reuse the frozen timing, contact labels and structural checks only.
    with patch.object(reference, 'features', lambda rgb: rgb):
        for rank, codec, j, label, rgb, _ in reference.examples(FIT):
            if rgb is not None:
                baseline = candidate.features(rgb) if comparator else None
                yield rank, codec, j, label, run.patches(rgb), baseline


def batch(data):
    xs, ys = [], []
    for _, _, _, label, x, _ in data:
        # Supervise frequency from contact. Infer unknown phase from the
        # center chroma samples in this training window, never from test data.
        carrier = np.exp(2j*np.pi*label*np.arange(200)/600)
        phase = np.angle(carrier.conj() @ x[:, 4:54:9].mean(1))
        xs.append(x)
        ys.append(np.real(carrier * np.exp(1j*phase)))
    idx = np.random.default_rng(234).choice(len(xs)*200, 8192, replace=False)
    return np.vstack(xs)[idx], np.concatenate(ys)[idx, None].astype('<f4')


def estimate(x, weights):
    wave = run.predict(x, weights).ravel()

    def spectrum(y):
        return abs(np.fft.rfft((y-y.mean())*np.hanning(len(y)), n=600))**2

    p = spectrum(wave)
    bpm = int(p[30:211].argmax()) + 30
    if not 55 <= bpm <= 165 or p[bpm-3:bpm+4].sum() < .25*p[30:211].sum():
        return None
    for half in np.split(wave, 2):
        if abs(int(spectrum(half)[30:211].argmax()) + 30 - bpm) > 10:
            return None
    return bpm


def fit(data, start, folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    stats = {}
    for fold in range(5):
        subset = [r for r in data if r[0] % 4 != fold]
        name = 'full' if fold == 4 else f'fold{fold}'
        stats[name] = run.train('.private/temporal', *batch(subset), start,
                                folder/f'{name}.npz')
    return stats


def metrics(y, pred, people):
    mask = np.isfinite(pred)
    e = abs(y[mask]-pred[mask])
    n = len(e)
    return dict(accepted=n, abstain=224-n, within5=int(sum(e <= 5)),
                over10=int(sum(e > 10)),
                mae=float(e.mean()) if len(set(people[mask])) >= 5 else None)


def score(data, folder):
    nets = [run.load(folder/f'fold{k}.npz') for k in range(4)]
    # Frozen v0.4 settings with fold-specific refits, avoiding in-sample scores.
    old = [reference.fit([(r, c, j, y, v04.transform(b), [])
                          for r, c, j, y, _, b in data if r % 4 != k])
           for k in range(4)]
    result = {}
    for codec in reference.CODECS:
        rows_c = [row for row in data if row[1] == codec]
        y = np.array([row[3] for row in rows_c])
        people = np.array([row[0] for row in rows_c])
        baseline = np.array([v04.estimate(b, old[r % 4])['bpm']
                             for r, _, _, _, _, b in rows_c], float)
        net = np.array([estimate(x, nets[r % 4]) for r, _, _, _, x, _ in rows_c], float)
        both = np.isfinite(net) & np.isfinite(baseline)
        matched = dict(count=int(both.sum()))
        if len(set(people[both])) >= 5:
            for name, pred in [('v04', baseline), ('temporal', net)]:
                matched[name] = float(abs(y[both]-pred[both]).mean())
        result[codec] = dict(scheduled=224, structural=224-len(y),
                             v04=metrics(y, baseline, people), temporal=metrics(y, net, people),
                             matched_mae=matched)
    full = run.load(folder/'full.npz')
    result['controls'] = {}
    for kind in ('flat', 'white', 'smooth', 'shared', 36, 39, 186, 60, 90, 120):
        values = [estimate(run.patches(controls.fixture(seed, kind)), full)
                  for seed in range(100)]
        result['controls'][str(kind)] = dict(accepted=sum(v is not None for v in values),
                                             exact=values.count(kind))
    return result


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('--consent', action='store_true', required=True)
    parser.add_argument('mode', choices=['fit', 'score'])
    parser.add_argument('folder', type=Path)
    parser.add_argument('--start', type=Path)
    args = parser.parse_args()
    if args.mode == 'fit' and not args.start:
        parser.error('fit needs a synthetic --start checkpoint')
    data = list(rows(comparator=args.mode == 'score'))
    output = (fit(data, run.load(args.start), args.folder)
              if args.mode == 'fit' else score(data, args.folder))
    print(json.dumps(output, indent=2, allow_nan=False))
