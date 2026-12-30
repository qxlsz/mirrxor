"""Train from scratch on MCD development subjects and two H.264 variants."""
from collections import Counter
import hashlib
import json

import numpy as np
from safetensors.numpy import save_file

from cache import CODECS
from prepare import ROOT, TRAIN
from pulse import BPM, GRID, HERE, estimate, features, load_model, power, resample


def examples(ranks):
    for rank in ranks:
        ppg = np.load(ROOT / f'{rank}.npy', allow_pickle=False)
        assert ppg.ndim == 1 and 5100 < len(ppg) < 5500 and np.isfinite(ppg).all()
        for codec in CODECS:
            with np.load(ROOT / f'{rank}-{codec}.npz') as record:
                for j in range(8):
                    ref = np.interp(GRID + 20*j, np.arange(len(ppg))/29.9, ppg)
                    spec = power(ref)[BPM]
                    assert spec.max() > 0
                    label = int(BPM[spec.argmax()])
                    flags = set(record[f'arr_{2*j+1}'].tolist())
                    rgb = resample(np.arange(598)/29.9, record[f'arr_{2*j}'], flags)
                    inputs = features(rgb) if rgb is not None else None
                    yield rank, codec, j, label, inputs, sorted(flags)


def fit(rows):
    # Ridge fit to a smoothed contact spectrum peak, sharing weights over BPM.
    x = np.vstack([i[0] for _, _, _, _, i, _ in rows])
    y = np.concatenate([np.exp(-.5*((BPM-label)/2)**2) for _, _, _, label, _, _ in rows])
    return np.linalg.solve(x.T @ x + .4*np.eye(x.shape[1]), x.T @ y).astype('float32')


if __name__ == '__main__':
    rows = [r for r in examples(TRAIN) if r[4] is not None]
    weights = fit(rows)
    dest = HERE / 'model.safetensors'
    save_file({'ranker': weights}, dest)
    config = dict(model_type='mirrxor_pulse_v03', window_seconds=20, sampling_hz=30,
                  search_bpm=[42, 180], output_bpm=[55, 165], training_people=len(set(r[0] for r in rows)),
                  training_windows=Counter(r[1] for r in rows),
                  sha256=hashlib.sha256(dest.read_bytes()).hexdigest())
    (HERE / 'config.json').write_text(json.dumps(config, indent=2) + '\n')
    print(config)
    reloaded = load_model()
    assert np.array_equal(weights, reloaded)
    for _, _, _, _, inputs, _ in rows:
        assert estimate(inputs, weights) == estimate(inputs, reloaded)
    print('Training reload parity passed')
