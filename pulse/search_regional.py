"""Prespecified grouped search using only the 28 FIT participants."""
from itertools import product
import json

import numpy as np

import candidate
from compare_expanded import synthetic
from diagnose_peaks import FIT, PACKAGE, batches, v04, verify_all
from peak_metrics import constraints, summarize
from regional import proposals, choose, sequence


def options_for(rows):
    for start in range(0, len(rows), 8):
        block = rows[start:start+8]
        assert len({row[:2] for row in block}) == 1
        assert [r[2] for r in block] == list(range(8))
        yield from proposals([r[4] for r in block], block[0][7])


def infer(options, settings):
    return np.array([choose(o, settings) for o in options], dtype=float)


def controls(start, settings):
    weights = v04.load_model(PACKAGE/'checkpoint')
    counts = {}
    for kind in ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60',
                 36, 39, 186, 60, 90, 120):
        outputs = []
        for offset in range(0, 100, 8):
            xs = [candidate.features(synthetic(start+j, kind))
                  for j in range(offset, min(offset+8, 100))]
            outputs.extend(sequence(xs, weights, settings))
        expected = kind if kind in (60, 90, 120) else None
        counts[str(kind)] = dict(total=len(outputs), accepted=sum(y is not None for y in outputs),
                                 failures=sum(y != expected for y in outputs))
    return counts


def search():
    verify_all()
    rows = list(batches(FIT, development=True))
    options = list(options_for(rows))
    parity = infer(options, (0., 0., .9))
    np.testing.assert_equal(parity, np.array([r[5][2] for r in rows], dtype=float))
    labels = np.array([row[3] for row in rows])
    best = None
    passing = 0
    for settings in product((.1, .25, .4, .55, .7, .85, 1.),
                            (0., .25, .5, 1., 2.), np.arange(5, 20)/20):
        y = infer(options, settings)
        result = summarize(rows, y)
        issues = constraints(result, True)
        retention = any(k.endswith(('_accepted', '_within5')) for k in issues)
        errors = abs(y-labels)
        passing += int(not issues)
        key = (bool(issues), retention, sum(errors > 10), -sum(errors <= 5),
               np.nansum(errors), settings)
        if best is None or key < best[0]:
            best = key, result, issues
    key, result, issues = best
    settings = key[-1]
    noise = controls(0, settings)
    if any(c['failures'] for c in noise.values()):
        issues.append('controls')
    return dict(settings=settings, passing_participant_settings=passing,
                failures=issues, development=result, controls=noise)


if __name__ == '__main__':
    print(json.dumps(search(), indent=2, allow_nan=False))
