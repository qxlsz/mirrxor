"""NumPy reference and BloodTorch training wrapper for the v0.15 decoupled face release head."""
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np

D, H, N, STEPS = 24, 12, 4096, 400
SHAPES = dict(w=(D, H), b=(H,), v=(H, 1), u=(D, 1), c=(1,))


def initial(seed=1515):
    rng = np.random.default_rng(seed)
    out = dict(
        w=rng.uniform(.1, .35, (D, H)),
        b=rng.uniform(-.5, .5, H),
        v=rng.uniform(.4, .8, (H, 1)),
        u=rng.uniform(.1, .25, (D, 1)),
        c=np.zeros(1),
    )
    return {k: a.astype('<f4') for k, a in out.items()}


def score(x, p):
    """Higher means more pulse-like. Monotone non-decreasing in every facial physics feature."""
    h = x @ p['w']**2 + p['b']
    return (np.minimum(h, 0) @ p['v']**2 + x @ p['u']**2 + p['c'])[:, 0]


def loss(x, y, p):
    s = score(x, p).astype(float)
    return float(np.mean(np.logaddexp(0, np.where(y > 0, -s, s))))


def train(binary, x, y, start):
    """400 full-batch AdamW steps in BloodTorch. Returns parameters and verified losses."""
    x, y = np.asarray(x, '<f4'), np.asarray(y, '<f4')
    if x.shape != (N, D) or y.shape != (N,) or not np.isfinite(x).all() or not np.isin(y, (0, 1)).all():
        raise ValueError('Bad training batch')
    tmp_dir = os.environ.get('TMPDIR')
    with tempfile.TemporaryDirectory(dir=tmp_dir) as tmp:
        for name, a in dict(start, x=x, y=y).items():
            np.asarray(a, '<f4').tofile(Path(tmp)/name)
        lines = subprocess.check_output([str(Path(binary).resolve())], cwd=tmp, text=True)
    records = {}
    for line in lines.splitlines():
        key, bits = line.split(',')
        records.setdefault(key, []).append(int(bits))
    values = {k: np.asarray(v, '<u4').view('<f4') for k, v in records.items()}
    losses, fitted = values.pop('loss'), {k: values[k].reshape(s) for k, s in SHAPES.items()}
    if losses.shape != (STEPS+1,) or not all(np.isfinite(a).all() for a in (losses, *fitted.values())):
        raise ValueError('Training did not finish')
    np.testing.assert_allclose(losses[[0, -1]], [loss(x, y, start), loss(x, y, fitted)], rtol=1e-4, atol=1e-6)
    np.testing.assert_allclose(values['score'], score(x, fitted), rtol=1e-3, atol=1e-3)
    if not losses[-1] < losses[0]:
        raise ValueError('Loss did not fall')
    return fitted, dict(first=float(losses[0]), last=float(losses[-1]))
