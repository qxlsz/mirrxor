"""Pinned 28-participant FIT development rows, with resampled 3-ROI face + non-skin bg sidecars."""
import os
from pathlib import Path
import numpy as np

from expand import FIT, ROOT
import pulse
import train

BG_MIN_VALID_FRAC = 0.10


def fit_root(root=None):
    if root is not None:
        return Path(root)
    env = os.environ.get('V14_FIT_ROOT')
    return Path(env) if env else ROOT


def contact(ppg, j):
    """Locked label, and strongest rival contact peak > 10 BPM away as a fraction of the peak."""
    spec = pulse.power(np.interp(pulse.GRID + 20 * j, np.arange(len(ppg)) / 29.9, ppg))[pulse.BPM]
    if not spec.max() > 0:
        raise ValueError('No reference peak')
    label = int(pulse.BPM[spec.argmax()])
    return label, float(spec[abs(pulse.BPM - label) > 10].max() / spec.max())


def resample_bg(times, bg_raw, bg_vf):
    """Deterministically resample 598-frame non-skin background RGB onto pulse.GRID (600, 3).

    Returns (bg_rgb_600x3 or None, bg_valid_frac_scalar in [0, 1]).
    If frame coverage < 0.85, max gap > 0.55 s, or mean valid pixel fraction < BG_MIN_VALID_FRAC,
    returns (None, bg_valid_frac_scalar) so downstream features cleanly adopt exact neutral 0.0.
    """
    valid = np.isfinite(bg_raw).all(1)
    cov = float(valid.mean())
    vf_mean = float(np.mean(bg_vf)) if len(bg_vf) else 0.0
    eff = float(vf_mean * cov)
    if cov < 0.85 or eff < BG_MIN_VALID_FRAC:
        return None, eff
    if np.diff(np.r_[0.0, times[valid], 20.0]).max() > 0.55:
        return None, eff
    bg_600 = np.stack([np.interp(pulse.GRID, times[valid], bg_raw[valid, c]) for c in range(3)], 1)
    if not np.isfinite(bg_600).all():
        return None, 0.0
    return bg_600, eff


def rows(root=None):
    base = fit_root(root)
    if FIT != [1, 2, 4, *range(6, 23), *range(33, 41)]:
        raise ValueError('Unexpected development split')
    times = np.arange(598) / 29.9
    for rank in FIT:
        ppg = np.load(base / f'{rank}.npy', allow_pickle=False)
        if ppg.ndim != 1 or not 5100 < len(ppg) < 5500 or not np.isfinite(ppg).all():
            raise ValueError('Bad contact trace')
        for codec in train.CODECS:
            with np.load(base / f'patch-{rank}-{codec}.npz') as record, \
                 np.load(base / f'bg-{rank}-{codec}.npz') as bg_rec:
                for j in range(8):
                    flags = set(record[f'arr_{2 * j + 1}'].tolist())
                    rgb = pulse.resample(times, record[f'arr_{2 * j}'][:, :3], flags)
                    bg_raw = bg_rec[f'bg_rgb_{j}']
                    bg_vf = bg_rec[f'bg_valid_frac_{j}']
                    bg_meta = bg_rec[f'bg_meta_{j}'].tolist()
                    bg_rgb, bg_valid = (None, float(np.mean(bg_vf))) if rgb is None else resample_bg(times, bg_raw, bg_vf)
                    yield (rank, codec, j, *contact(ppg, j), rgb, sorted(flags), bg_rgb, bg_valid, bg_meta)
