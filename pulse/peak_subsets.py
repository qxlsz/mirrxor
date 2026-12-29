"""Count outcomes on the five targets and on each model's added originals."""
import json
from pathlib import Path

import numpy as np

from diagnose_peaks import GROUPS, batches, verify_all
from peak_metrics import transitions
from search_regional import options_for, infer


def outcomes():
    verify_all()
    settings = json.loads(Path('regional-development.json').read_text())['settings']
    rows = [r for ranks in GROUPS.values() for r in batches(ranks)]
    after = infer(options_for(rows), settings)
    actual = np.array([r[3] for r in rows])
    before = abs(np.array([r[5] for r in rows], dtype=float)-actual[:, None])
    original = np.array([r[1] == 'avi' for r in rows])
    targets = np.array([r[0] in GROUPS['replay41'] for r in rows])
    new = original & ~(before[:, 0] > 10)
    result = {}
    for i, key in enumerate(('target_five', 'new_single_avi', 'new_offline_avi')):
        mask = (targets if i == 0 else new) & (before[:, i] > 10)
        counts = transitions(before[mask, i], abs(after-actual)[mask])
        result[key] = {k: counts[k] for k in ('corrected', 'residual6to10', 'withheld', 'persistent')}
    return result


if __name__ == '__main__':
    print(json.dumps(outcomes(), indent=2))
