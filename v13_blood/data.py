"""Pinned 28-participant FIT development rows, with resampled 3-ROI colour traces. FIT only."""
import os
from pathlib import Path
import numpy as np

from expand import FIT, ROOT
import pulse
import train


def fit_root(root=None):
    if root is not None:
        return Path(root)
    env = os.environ.get('V13_FIT_ROOT')
    return Path(env) if env else ROOT


def contact(ppg, j):
    """Locked label, and strongest rival contact peak > 10 BPM away as a fraction of the peak."""
    spec = pulse.power(np.interp(pulse.GRID + 20*j, np.arange(len(ppg))/29.9, ppg))[pulse.BPM]
    if not spec.max() > 0:
        raise ValueError('No reference peak')
    label = int(pulse.BPM[spec.argmax()])
    return label, float(spec[abs(pulse.BPM - label) > 10].max() / spec.max())


def rows(root=None):
    base = fit_root(root)
    if FIT != [1, 2, 4, *range(6, 23), *range(33, 41)]:
        raise ValueError('Unexpected development split')
    times = np.arange(598) / 29.9
    for rank in FIT:
        ppg = np.load(base/f'{rank}.npy', allow_pickle=False)
        if ppg.ndim != 1 or not 5100 < len(ppg) < 5500 or not np.isfinite(ppg).all():
            raise ValueError('Bad contact trace')
        for codec in train.CODECS:
            with np.load(base/f'patch-{rank}-{codec}.npz') as record:
                for j in range(8):
                    flags = set(record[f'arr_{2*j+1}'].tolist())
                    rgb = pulse.resample(times, record[f'arr_{2*j}'][:, :3], flags)
                    yield (rank, codec, j, *contact(ppg, j), rgb, sorted(flags))
