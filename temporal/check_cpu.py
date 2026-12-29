"""Check native GradTape updates against explicit NumPy derivatives."""
import json
import os
import numpy as np

import run


def reference(x, y):
    w, v = run.initial()
    for _ in range(100):
        h = x @ w
        residual = h**2 @ v - y
        dw = x.T @ (2*h*(residual @ v.T))
        dv = (h**2).T @ residual
        w -= (.05/len(x))*dw
        v -= (.05/len(x))*dv
    return w, v


if __name__ == '__main__':
    os.umask(0o077)
    x, y = run.synthetic()
    path = '.private/cpu.npz'
    stats = run.train('.private/temporal', x, y, run.initial(), path)
    weights = run.load(path)
    for got, expected in zip(weights, reference(x, y)):
        np.testing.assert_allclose(got, expected, atol=2e-6, rtol=1e-5)
    x, y = run.synthetic(1730)
    stats['validation'] = float(np.mean((run.predict(x, weights)-y)**2))
    print(json.dumps(stats))
