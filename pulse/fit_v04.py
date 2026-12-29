"""Grouped development and local BloodTorch fit for Pulse v0.4."""
import hashlib
from itertools import product
import json
import os
from pathlib import Path
import shutil
import sys

import numpy as np
from safetensors.numpy import save_file

import candidate
from expand import FIT, ROOT
from fit_expanded import blood_fit, examples
import train
import v04

PACKAGE = ROOT/'v04'
FILES = ('v04.py', 'candidate.py', 'pulse.py', 'video.py', 'controls.py', 'requirements.txt')


def transformed(rows):
    return [(r, c, j, y, v04.transform(x), flags) for r, c, j, y, x, flags in rows]


def folded(rows):
    return [train.fit([row for row in rows if row[0] % 4 != k]) for k in range(4)]


def stats(errors, masks):
    return tuple((len(e), int(np.sum(e <= 5)), int(np.sum(e > 10)), int(e.sum()))
                 for e in (errors[m] for m in masks))


def validate(rows):
    old = folded(rows)
    new = folded(transformed(rows))
    codecs = np.array([row[1] for row in rows])
    masks = [codecs == c for c in train.CODECS]
    baseline = np.array([candidate.estimate(x, old[r % 4])['bpm']
                         for r, _, _, _, x, _ in rows], dtype=float)
    labels = np.array([row[3] for row in rows])
    reference = stats(abs(baseline-labels), [m & np.isfinite(baseline) for m in masks])
    print('v03', reference)
    winners = []
    for tilt in (0, .5, 1, 1.5):
        diag = [v04.diagnostics(x, new[r % 4], tilt) for r, _, _, _, x, _ in rows]
        errors = abs(np.array([d[0][0] for d in diag])-labels)
        peak = np.array([d[1] for d in diag])
        margin = np.array([d[2] for d in diag])
        for mass, quality in product((.04, .08, .12), (.025, .04, .06)):
            base = np.array([v04.decide(d, (mass, quality, 0, 0))['bpm'] is not None
                             for d in diag])
            for minimum, separation in product((0, .06, .09, .12, .15, .18, .21, .24),
                                               (0, .015, .03, .045, .06, .09, .12)):
                mask = base & (peak >= minimum) & (margin >= separation)
                s = stats(errors, [mask & m for m in masks])
                if any(s[i][j] < .9 * reference[i][j] for i in range(2) for j in range(2)):
                    continue
                score = sum(good - 4*bad - .02*total for _, good, bad, total in s)
                winners.append((score, tilt, (mass, quality, minimum, separation), s))
    print('v04', max(winners))


def package(rows, binary):
    weights = blood_fit(transformed(rows), binary)
    checkpoint = PACKAGE/'checkpoint'
    checkpoint.mkdir(parents=True)
    for name in FILES:
        shutil.copyfile(name, PACKAGE/name)
    model = checkpoint/'model.safetensors'
    save_file({'ranker': weights}, model)
    config = json.loads(Path('config.json').read_text())
    config.update(model_type=v04.TYPE, entrypoint='v04.py', training_people=len({r[0] for r in rows}),
                  training_windows={c: sum(r[1] == c for r in rows) for c in train.CODECS},
                  sha256=hashlib.sha256(model.read_bytes()).hexdigest())
    (checkpoint/'config.json').write_text(json.dumps(config, indent=2)+'\n')
    reloaded = v04.load_model(checkpoint)
    np.testing.assert_array_equal(weights, reloaded)
    for _, _, _, _, x, _ in rows:
        assert v04.estimate(x, weights) == v04.estimate(x, reloaded)
    print(config)


if __name__ == '__main__':
    os.umask(0o077)
    rows = [r for r in examples(FIT) if r[4] is not None]
    if sys.argv[1:] == ['--validate']:
        validate(rows)
    else:
        package(rows, sys.argv[1])
