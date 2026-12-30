"""Locked aggregate evaluation. Keep all predictions private."""
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

from compare_expanded import synthetic
from diagnose_peaks import (GROUPS, NAMES, PACKAGE, PRIOR, SETTINGS, batches, candidate,
                            pulse, sequence, v04, verify_all)
from fit_pairs import MODEL, gates, opportunities, predict, prepare
import pair_rank
from peak_metrics import summarize, transitions
from replay_regional import verify_baselines


def controls(start, weights, margin):
    base = v04.load_model(PACKAGE/'checkpoint')
    old = pulse.load_model(PRIOR/'checkpoint')
    result = {}
    for kind in ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60',
                 36, 39, 186, 60, 90, 120):
        target = kind if kind in (60, 90, 120) else None
        group = {k: dict(total=0, accepted=0, failures=0) for k in (*NAMES, 'proposed')}
        for offset in range(0, 100, 8):
            rgb = [synthetic(start+j, kind) for j in range(offset, min(offset+8, 100))]
            xs = [candidate.features(x) for x in rgb]
            for x, colors, offline in zip(xs, rgb, sequence(xs, base, SETTINGS)):
                values = (candidate.estimate(x, old)['bpm'], v04.estimate(x, base)['bpm'],
                          offline['bpm'], pair_rank.estimate(colors, base, weights, margin))
                assert (values[1] is None) == (values[3] is None)
                for counts, value in zip(group.values(), values):
                    counts['total'] += 1
                    counts['accepted'] += int(value is not None)
                    counts['failures'] += int(value != target)
        result[str(kind)] = group
    return result


def subsets(rows, output):
    estimates = np.array([r[5] for r in rows], dtype=float)
    labels = np.array([r[3] for r in rows])
    errors = abs(estimates-labels[:, None])
    target = np.array([r[0] in GROUPS['replay41'] for r in rows])
    new = np.array([r[1] == 'avi' for r in rows]) & ~(errors[:, 0] > 10)
    result = {}
    for i, name in enumerate(('target_five', 'new_single_avi', 'new_offline_avi')):
        mask = (target if not i else new) & (errors[:, i] > 10)
        counts = transitions(errors[mask, i], abs(output-labels)[mask])
        result[name] = {k: counts[k] for k in ('corrected', 'withheld', 'persistent', 'residual6to10')}
    return result


def run(development):
    verify_all()
    if not development:
        for line in Path('pair.sha256').read_text().splitlines():
            digest, file = line.split()
            if hashlib.sha256(Path(file).read_bytes()).hexdigest() != digest:
                raise ValueError(file)
    record = json.loads(Path('pair-development.json').read_text())
    margin = record['margin']
    weights = pair_rank.load_weights(MODEL, record['checkpoint_sha256'])
    if development:
        noise = controls(0, weights, margin)
        if any(row['proposed']['failures'] for row in noise.values()):
            record['failures'].append('controls')
        record['controls'] = noise
        return record
    rows, predictions, result = [], [], {}
    for group, ranks in GROUPS.items():
        block = list(batches(ranks))
        output = predict(block, prepare(block), [weights]*4, margin)
        result[group] = summarize(block, output)
        verify_baselines(group, result[group])
        rows.extend(block)
        predictions.extend(output)
    result['combined'] = summarize(rows, np.array(predictions))
    result['opportunities'] = opportunities(rows, predictions)
    result['subsets'] = subsets(rows, np.array(predictions))
    result['failures'] = gates(result['combined'])
    result['controls'] = {str(seed): controls(seed, weights, margin) for seed in (9000, 10000, 11000)}
    if any(kind['proposed']['failures'] for block in result['controls'].values() for kind in block.values()):
        result['failures'].append('controls')
    result['holdout_eligible'] = not (record['failures'] or result['failures'])
    return result


if __name__ == '__main__':
    if sys.argv[1:] not in (['development'], ['replay']):
        raise SystemExit('Specify development or replay')
    print(json.dumps(run(sys.argv[1] == 'development'), indent=2, allow_nan=False))
