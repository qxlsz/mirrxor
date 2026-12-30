"""Deterministic RGB-region fixture and stress controls, independent of Haar."""
import json
import numpy as np
from pulse import GRID, estimate, features, load_model


def fixture(seed=123, kind=90):
    rng = np.random.default_rng(seed)
    rgb = np.zeros((600, 3, 3)) + [165., 122., 95.]
    if kind == 'flat':
        return rgb
    noise = rng.normal(size=rgb.shape)
    if kind == "shared":
        noise = .8*noise[:, :1] + .2*noise
    if kind == "smooth":
        noise = np.stack([np.convolve(v, np.ones(9)/3, 'same')
                          for v in noise.reshape(600, 9).T], 1).reshape(rgb.shape)
    if isinstance(kind, int):
        pulse = np.sin(2*np.pi*kind/60*GRID + rng.uniform(0, 2*np.pi))
        rgb += pulse[:, None, None] * [.12, .55, .08]
    return rgb + .25 * noise


def controls(weights, seeds):
    result = {}
    for kind in ('flat', 'white', 'smooth', "shared", 36, 39, 186, 60, 90, 120):
        values = [estimate(features(fixture(seed, kind)), weights)['bpm'] for seed in seeds]
        accepted = [v for v in values if v is not None]
        row = dict(total=len(values), accepted=len(accepted))
        if kind in (60, 90, 120) and accepted:
            row['mae'] = float(np.mean(abs(np.array(accepted)-kind)))
        result[str(kind)] = row
    return result


if __name__ == '__main__':
    print(json.dumps(controls(load_model(), range(9000, 9100)), indent=2))
