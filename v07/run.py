"""Synthetic-only pretraining. Requires NumPy and compiled rankcuda."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np


def patches(rgb):
    # 600 x 3 regions x 2 rows x 2 columns x RGB at 30 Hz. Pool triples then remove shared brightness.
    x = rgb.reshape(200, 3, 12, 3).mean(1)
    x = x / x.mean(0) - 1
    x = x[:, :, 1:2] - x[:, :, [0, 2]]
    freq = np.fft.rfftfreq(200, .1)
    x = np.fft.irfft(np.fft.rfft(x, axis=0) *
                     ((freq >= .6) & (freq <= 3.3))[:, None, None], axis=0)
    x = np.clip(x / np.maximum(x.std(0), 1e-6), -3, 3)
    pad = np.pad(x.reshape(200, 24), ((4, 4), (0, 0)), mode='reflect')
    seq = np.lib.stride_tricks.sliding_window_view(pad, 9, axis=0)
    return np.column_stack([seq.reshape(200, 216) * .5, np.ones(200)]).astype('<f4')


def synthetic(seed=1729):
    rng = np.random.default_rng(seed)
    xs, ys = [], []
    t = np.arange(600)[:, None, None] / 30
    for _ in range(128):
        def wave(hz):
            return np.sin(2*np.pi*hz*t + rng.uniform(0, 2*np.pi))
        pulse = wave(rng.uniform(.92, 2.75))
        amp = rng.uniform(.001, .005, (1, 12, 1))
        motion = wave(rng.uniform(.4, 3)) * rng.normal(0, .002, (1, 3, 3))
        # Regional movement shared within a patch plus horizontal shading.
        motion = motion.repeat(4, axis=1) + wave(rng.uniform(.5, 3)) * (
            np.tile([-1, 1, -1, 1], 3)[None, :, None] * rng.normal(0, .001, (1, 1, 3)))
        rgb = (1 + .03*wave(.24) + amp*pulse*[.35, 1, .18] + motion +
               rng.normal(0, rng.uniform(.001, .006), (600, 12, 3))) * [160, 118, 92]
        idx = rng.choice(200, 64, replace=False)
        xs.append(patches(rgb)[idx])
        ys.append(pulse[1::3, 0][idx])
    return np.vstack(xs), np.vstack(ys).astype('<f4')


def initial():
    rng = np.random.default_rng(73)
    w = rng.normal(0, .045, (217, 16))
    w[-1] = .5
    return w.astype('<f4'), rng.normal(0, .08, (16, 1)).astype('<f4')


def load(path):
    with np.load(path, allow_pickle=False) as data:
        w, v = data['w'], data['v']
    if w.shape != (217, 16) or v.shape != (16, 1) or not all(
            a.dtype == '<f4' and np.isfinite(a).all() for a in (w, v)):
        raise ValueError('Invalid checkpoint')
    return w, v


def predict(x, weights):
    w, v = weights
    return (x @ w)**2 @ v


def train(binary, x, y, weights, output):
    w, v = weights
    with tempfile.TemporaryDirectory() as tmp:
        for name, a in dict(x=x, negative=-y, scale=1/len(x), w=w, v=v).items():
            np.asarray(a, dtype='<f4').tofile(Path(tmp)/name)
        lines = subprocess.check_output([Path(binary).resolve()], cwd=tmp, text=True)
    records = dict(loss=[], w=[], v=[])
    for line in lines.splitlines():
        key, bits = line.split(',')
        records[key].append(int(bits))

    def unpack(key, shape):
        return np.asarray(records[key], '<u4').view('<f4').reshape(shape)
    loss = unpack('loss', (100,))
    fitted = unpack('w', w.shape), unpack('v', v.shape)
    mse = lambda p: float(np.mean((predict(x, p)-y)**2))
    np.testing.assert_allclose(loss[0], mse(weights), rtol=.003)
    final = mse(fitted)
    if not (np.isfinite(loss).all() and final < loss[0]):
        raise ValueError('Training failed')
    np.savez(output, w=fitted[0], v=fitted[1])
    np.testing.assert_array_equal(predict(x, fitted), predict(x, load(output)))
    return dict(initial=float(loss[0]), last=float(loss[-1]), final=final, reload=True)


if __name__ == '__main__':
    os.umask(0o077)
    stats = train('./rankcuda', *synthetic(), initial(), 'checkpoint.npz')
    x, y = synthetic(1730)
    stats['validation'] = float(np.mean((predict(x, load('checkpoint.npz'))-y)**2))
    print(json.dumps(stats))
