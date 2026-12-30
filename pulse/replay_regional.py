"""Reproduce paired replay using the fixed participant-grouped selection."""
import hashlib
import json
from pathlib import Path

import numpy as np

from diagnose_peaks import GROUPS, batches, verify_all
from peak_metrics import constraints, summarize
from search_regional import options_for, infer, controls


def compare(rows, settings):
    options = list(options_for(rows))
    np.testing.assert_equal(infer(options, (0., 0., .9)),
                            np.array([row[5][2] for row in rows], dtype=float))
    return summarize(rows, infer(options, settings))


def verify_baselines(group, result):
    prior = json.loads(Path('v04-results.json').read_text())
    for c, cell in result.items():
        for k, model, which in [('expanded', 'first', 'prior'), ('single', 'first', 'candidate'),
                                ('offline', 'offline', 'candidate')]:
            original = prior[model]['independent' if group == 'replay49' else group][c][which]
            for name, n in cell[k].items():
                if original[name] != n:
                    raise ValueError((group, c, k, name))


def replay():
    verify_all()
    for line in Path('regional.sha256').read_text().splitlines():
        digest, filename = line.split()
        if hashlib.sha256(Path(filename).read_bytes()).hexdigest() != digest:
            raise ValueError(filename)
    dev = json.loads(Path('regional-development.json').read_text())
    settings = tuple(dev['settings'])
    all_rows = []
    result = {}
    for group, ranks in GROUPS.items():
        rows = list(batches(ranks))
        result[group] = compare(rows, settings)
        verify_baselines(group, result[group])
        all_rows.extend(rows)
    result['combined'] = compare(all_rows, settings)
    result['failures'] = constraints(result['combined'], False)
    result['controls'] = {str(seed): controls(seed, settings) for seed in (9000, 10000, 11000)}
    result['holdout_eligible'] = not (dev['failures'] or result['failures'])
    return result


if __name__ == '__main__':
    print(json.dumps(replay(), indent=2, allow_nan=False))
