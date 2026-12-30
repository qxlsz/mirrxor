"""Grouped development diagnostics and BloodTorch CPU refit."""
from collections import Counter
import hashlib
from itertools import product
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from unittest.mock import patch

import numpy as np
from safetensors.numpy import save_file

import candidate
from expand import FIT, ROOT
import pulse
import train

PACKAGE = ROOT / 'expanded'


def examples(ranks):
    # Append one diagnostic while preserving the exact frozen feature tuple as prefix.
    with patch.object(train, 'features', candidate.features):
        yield from train.examples(ranks)


def blood_fit(rows, binary):
    stream = b''.join(struct.pack('<Q', label) + features[0].astype('<f8').tobytes()
                      for _, _, _, label, features, _ in rows)
    csv = subprocess.check_output([binary, '--consent'], input=stream)
    weights = np.array(csv.strip().split(b','), dtype=np.float32)
    np.testing.assert_array_equal(weights, train.fit(rows))
    return weights


def validate(rows):
    folds = [train.fit([r for r in rows if r[0] % 4 != fold]) for fold in range(4)]
    for tilt in (0, .5, 1, 1.5, 2):
        data = [(codec, label, candidate.measurements(inputs, folds[rank % 4], tilt))
                for rank, codec, _, label, inputs, _ in rows]
        best = None
        for gates in product((.005, .022), (.4, .6), (.012, .025), (.08, .12, .16),
                             (.04, .065), (55, 63, 68), (0, .12, .25)):
            errors = {c: [] for c in train.CODECS}
            for codec, label, m in data:
                bpm = candidate.decide(m, gates)['bpm']
                if bpm is not None:
                    errors[codec].append(abs(bpm-label))
            stats = [(len(e), sum(x <= 5 for x in e), sum(x > 10 for x in e), sum(e))
                     for e in errors.values()]
            score = sum(good - 1.5*bad - .015*total for _, good, bad, total in stats)
            best = max(best or (score, gates, stats), (score, gates, stats))
        print(tilt, best, flush=True)


def package(rows, weights):
    PACKAGE.mkdir()
    for name in ('candidate.py', 'video.py', 'pulse.py', 'controls.py', 'requirements.txt'):
        shutil.copyfile(name, PACKAGE / name)
    checkpoint = PACKAGE / 'checkpoint'
    checkpoint.mkdir()
    model = checkpoint / 'model.safetensors'
    save_file({'ranker': weights}, model)
    config = json.loads(Path('config.json').read_text())
    config.update(entrypoint='candidate.py', training_people=len({r[0] for r in rows}),
                  training_windows=Counter(r[1] for r in rows),
                  sha256=hashlib.sha256(model.read_bytes()).hexdigest())
    (checkpoint / 'config.json').write_text(json.dumps(config, indent=2)+'\n')
    reloaded = pulse.load_model(checkpoint)
    np.testing.assert_array_equal(weights, reloaded)
    for _, _, _, _, inputs, _ in rows:
        assert candidate.estimate(inputs, weights) == candidate.estimate(inputs, reloaded)
    print(config)


if __name__ == '__main__':
    os.umask(0o077)
    rows = [r for r in examples(FIT) if r[4] is not None]
    if sys.argv[1:] == ['--validate']:
        validate(rows)
    else:
        package(rows, blood_fit(rows, sys.argv[1]))
