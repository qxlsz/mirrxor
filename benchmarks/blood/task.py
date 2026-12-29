"""Deterministic synthetic stand-in for the Pulse 0.3 ranker fit. No real data.

pulse/train.py fits one 35-weight ranker shared over 139 BPM candidates by
solving (X'X + 0.4 I) w = X'y, where every 20 s window contributes a 139 x 35
block of spectral features and a Gaussian bump (sigma 2 BPM) at its label.
This module generates blocks of the same shape, sign and row order from an
integer generator and states that objective as a loss frameworks can descend:

    loss(w) = mean((X w - y)^2) + (RIDGE / ROWS) * sum(w^2)

It has the same minimizer as the committed solve. Everything here is float64
NumPy over the FP32 fixture and serves as the reference for every framework.
"""
import hashlib
from pathlib import Path

import numpy as np

BPM = np.arange(42, 181)        # pulse.BPM
WINDOWS = 385                   # windows in pulse/config.json: 126 + 126 + 133
FEATURES = 35                   # 7 trace groups x 5 statistics
ROWS = WINDOWS * len(BPM)       # 53,515
RIDGE = 0.4                     # pulse/train.py
SEED = 20261228
STEPS = 200
WARMUP = 5                      # steps excluded from the warm median
# Fixed step size. 1 / largest Hessian eigenvalue is 0.19747; see test_blood.py.
RATE = np.float32(0.19)
PENALTY = np.float32(RIDGE / ROWS)
FILES = ('x.f32', 'y.f32', 'w0.f32')


def uniform(stream, count):
    """SplitMix64 in wrapping uint64, so every platform draws the same values."""
    with np.errstate(over='ignore'):
        z = (np.uint64(SEED) + np.uint64(stream) * np.uint64(0xD1B54A32D192ED03)
             + np.arange(1, count + 1, dtype=np.uint64) * np.uint64(0x9E3779B97F4A7C15))
        z = (z ^ (z >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
        z = (z ^ (z >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
        z ^= z >> np.uint64(31)
    return (z >> np.uint64(11)).astype(np.float64) * 2.0**-53


def bump(center, width):
    return np.exp(-.5 * ((BPM[None, :] - center[:, None]) / width)**2)


def generate():
    """Returns X [ROWS, 35], y [ROWS], w0 [35] in FP32 and the window labels."""
    labels = 55 + np.floor(uniform(1, WINDOWS) * 111).astype(int)      # output_bpm 55..165
    rival = 42 + np.floor(uniform(2, WINDOWS) * 139)                   # a competing peak
    snr = .2 + .8 * uniform(3, WINDOWS)
    noise = uniform(4, WINDOWS * len(BPM) * FEATURES).reshape(WINDOWS, len(BPM), FEATURES)
    gains = .5 + uniform(5, 7)
    x = np.empty((WINDOWS, len(BPM), FEATURES))
    for group in range(7):
        n = noise[:, :, 5*group:5*group+5]
        power = gains[group] * (snr[:, None] * bump(labels, 3.)
                                + (1 - snr[:, None]) * bump(rival + group - 3, 4.)) + .15 * n[:, :, 0]
        # Same statistics order as pulse.features: mean, min, max, split-half agreement, harmonic.
        x[:, :, 5*group] = np.sqrt(power)
        x[:, :, 5*group+1] = np.sqrt(power * n[:, :, 1])
        x[:, :, 5*group+2] = power * (1 + n[:, :, 2])
        x[:, :, 5*group+3] = np.sqrt(power * (.5 + .5 * n[:, :, 3]))
        x[:, :, 5*group+4] = snr[:, None] * np.exp(-.5 * ((2*BPM[None, :] - labels[:, None]) / 4.)**2) + .1 * n[:, :, 4]
    y = bump(labels, 2.)                                               # pulse/train.py target
    w0 = (uniform(6, FEATURES) - .5) * .02
    return (x.reshape(ROWS, FEATURES).astype('<f4'), y.reshape(ROWS).astype('<f4'),
            w0.astype('<f4'), labels)


def write(folder):
    """Writes the three little-endian FP32 files and returns their SHA-256 digests."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    x, y, w0, _ = generate()
    digests = {}
    for name, values in zip(FILES, (x, y, w0)):
        (folder / name).write_bytes(values.tobytes())
        digests[name] = hashlib.sha256(values.tobytes()).hexdigest()
    return digests


def read(folder):
    folder = Path(folder)
    x = np.fromfile(folder / 'x.f32', '<f4').reshape(ROWS, FEATURES)
    return x, np.fromfile(folder / 'y.f32', '<f4'), np.fromfile(folder / 'w0.f32', '<f4')


def loss(x, y, w):
    x, y, w = (np.asarray(a, np.float64) for a in (x, y, w))
    return float(np.mean((x @ w - y)**2) + RIDGE / ROWS * (w @ w))


def sequential_loss(x, y, w):
    """The FP32 loss when every sum adds one element at a time, left to right."""
    pred = np.zeros(ROWS, np.float32)
    for column in range(FEATURES):
        pred += x[:, column] * w[column]
    r = pred - y
    fit = np.cumsum(r * r, dtype=np.float32)[-1] / np.float32(ROWS)
    return float(fit + np.cumsum(w * w, dtype=np.float32)[-1] * PENALTY)


def gradient(x, y, w):
    x, y, w = (np.asarray(a, np.float64) for a in (x, y, w))
    return 2 / ROWS * (x.T @ (x @ w - y) + RIDGE * w)


def solve(x, y):
    """The committed closed form, pulse/train.py fit()."""
    x, y = np.asarray(x, np.float64), np.asarray(y, np.float64)
    return np.linalg.solve(x.T @ x + RIDGE * np.eye(FEATURES), x.T @ y)


def curvature(x):
    """Largest and smallest eigenvalue of the Hessian of loss."""
    x = np.asarray(x, np.float64)
    values = np.linalg.eigvalsh(2 / ROWS * (x.T @ x + RIDGE * np.eye(FEATURES)))
    return float(values[-1]), float(values[0])


def descend(x, y, w0, steps=STEPS, dtype=np.float64):
    """Reference trajectory: loss before each update, first gradient, final weights."""
    x, y, w = np.asarray(x, dtype), np.asarray(y, dtype), np.asarray(w0, dtype).copy()
    rate, ridge, losses, first = dtype(RATE), dtype(RIDGE), [], None
    for _ in range(steps):
        r = x @ w - y
        losses.append(float(np.mean(r * r) + ridge / dtype(ROWS) * (w @ w)))
        g = dtype(2) / dtype(ROWS) * (x.T @ r + ridge * w)
        first = g.copy() if first is None else first
        w -= rate * g
    return losses, first, w


def within(x, w, labels, tolerance=2):
    """Share of windows whose top-scoring BPM is within tolerance of the label."""
    scores = (np.asarray(x, np.float64) @ np.asarray(w, np.float64)).reshape(WINDOWS, len(BPM))
    return float(np.mean(abs(BPM[scores.argmax(1)] - labels) <= tolerance))
