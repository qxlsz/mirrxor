"""Independently reproduce all 100 updates in NumPy after cleanup."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from temporal import pins, source


def reference(directory=source, hashes=pins):
    src = (directory / "run.py").read_bytes()
    if hashlib.sha256(src).hexdigest() != hashes["run.py"]:
        raise ValueError("trainer changed")
    trainer = {"__name__": "synthetic_reference"}
    exec(compile(src, "run.py", "exec"), trainer)  # noqa: S102 - exact pinned local source above
    x, y = trainer["synthetic"]()
    w, v = trainer["initial"]()
    losses = []
    for _ in range(100):
        h = x @ w
        residual = h**2 @ v - y
        losses.append(float(np.mean(residual**2)))
        grad = 2 * residual / len(x)
        dw = x.T @ ((grad @ v.T) * 2 * h)
        dv = (h**2).T @ grad
        w -= 0.025 * dw
        v -= 0.025 * dv
    weights = w, v

    def mse(x, y):
        return float(np.mean((trainer["predict"](x, weights) - y) ** 2))

    expected = [losses[0], losses[-1], mse(x, y), mse(*trainer["synthetic"](1730))]
    if not np.isfinite(losses + expected).all() or expected[2] >= expected[0]:
        raise ValueError("invalid reference")
    return trainer, weights, expected


def verify(folder, directory=source, hashes=pins):
    path = folder / "checkpoint.npz"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != (folder / "sha256").read_text().split()[0]:
        raise ValueError("checkpoint changed")
    metrics = json.loads((folder / "metrics.json").read_text())
    trainer, weights, expected = reference(directory, hashes)
    for actual, target, initial in zip(trainer["load"](path), weights, trainer["initial"](), strict=True):
        if np.array_equal(actual, initial):
            raise ValueError("unchanged parameter")
        np.testing.assert_allclose(actual, target, atol=1e-5, rtol=1e-4)
    keys = ["initial", "last", "final", "validation"]
    values = [float(metrics[k]) for k in keys]
    np.testing.assert_allclose(values, expected, atol=1e-5, rtol=1e-4, equal_nan=False)
    if not (metrics["reload"] is True and values[2] < values[0]):
        raise ValueError("invalid training")
    print(dict(zip(keys, values)), digest)


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
