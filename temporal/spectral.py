"""Private CPU training and reference-free 10 Hz pulse trace."""
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from expand import ROOT


def design(x):
    patches = x[:, :54].astype(float)
    z = np.fft.rfft((patches-patches.mean(0))*np.hanning(200)[:, None], axis=0)[14:61]
    return np.stack([z.real, z.imag], axis=1)


def initial():
    w = np.zeros((54, 1))
    w[4::9] = 1/6
    return w


def learn(x, target):
    if x.shape != (256, 47, 2, 54) or target.shape != (256, 47):
        raise ValueError('Incorrect spectral batch')
    with tempfile.TemporaryDirectory(dir=ROOT) as d:
        for name, value in dict(w=initial(), x=x, negative=-target,
                                scale=1/256, epsilon=1e-6).items():
            np.asarray(value, dtype='<f4').tofile(Path(d)/name)
        bits = subprocess.check_output([(ROOT/'spectral').resolve()], cwd=d, text=True)
    w = np.array(bits.splitlines(), dtype='<u4').view('<f4').reshape(54, 1)
    if not np.isfinite(w).all():
        raise ValueError('Nonfinite filter')
    return w


def trace(x, w):
    return (x[:, :54] @ w).ravel()


def bpm(x, w):
    y = trace(x, w)
    z = np.fft.rfft((y-y.mean())*np.hanning(200), n=600)
    return int(abs(z[55:166]).argmax()) + 55
