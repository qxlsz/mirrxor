"""Locked Pulse v0.4 offline evaluation."""
import hashlib
import json
from pathlib import Path

import candidate
from compare_expanded import synthetic
from compare_v04 import (TEST, FRESH, REPLAY, PRIOR, PACKAGE, check, examples,
                         paired, train, pulse, v04, verify, compare)
from context_v04 import sequence, SETTINGS


def blocks(items):
    for start in range(0, len(items), 8):
        yield items[start:start+8]


def paired_outputs(inputs, old, new):
    prior = [candidate.estimate(x, old) if x is not None else None for x in inputs]
    return zip(prior, sequence(inputs, new, SETTINGS))


def evaluate(ranks, old, new):
    groups = {c: [] for c in train.CODECS}
    for rank in ranks:
        check(rank)
        for batch in blocks(list(examples([rank]))):
            codec = batch[0][1]
            assert [(r, c, j) for r, c, j, *_ in batch] == [(rank, codec, j) for j in range(8)]
            outputs = paired_outputs([row[4] for row in batch], old, new)
            for (_, _, _, label, _, flags), predictions in zip(batch, outputs):
                errors = [None if not p or p['bpm'] is None else p['bpm']-label for p in predictions]
                reasons = ['+'.join(p['reasons'] if p else flags) for p in predictions]
                groups[codec].append((rank, errors, reasons))
    assert all(len(g) == len(ranks)*8 for g in groups.values())
    return {c: paired(g) for c, g in groups.items()}


def controls(seeds, old, new):
    result = {}
    for kind in ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60', 36, 39, 186, 60, 90, 120):
        result[str(kind)] = group = {}
        predictions = [pair for batch in blocks(seeds) for pair in paired_outputs(
            [candidate.features(synthetic(seed, kind)) for seed in batch], old, new)]
        for i, name in enumerate(('v03', 'v04')):
            values = [p[i]['bpm'] for p in predictions if p[i]['bpm'] is not None]
            group[name] = dict(total=len(seeds), accepted=len(values))
            if kind in (60, 90, 120) and values:
                group[name]['mae'] = sum(abs(b-kind) for b in values)/len(values)
    return result


if __name__ == '__main__':
    verify()
    for line in Path('context.sha256').read_text().splitlines():
        digest, file = line.split()
        if hashlib.sha256(Path(file).read_bytes()).hexdigest() != digest:
            raise ValueError(file)
    old, new = pulse.load_model(PRIOR/'checkpoint'), v04.load_model(PACKAGE/'checkpoint')
    models = dict(v03=(candidate.estimate, old), v04=(v04.estimate, new))
    result = dict(first_replay41=compare(FRESH, models))
    for split, ranks in [('replay41', FRESH), ('replay23', REPLAY), ('independent', TEST)]:
        result[split] = evaluate(ranks, old, new)
    result['replay_controls'] = controls(range(10000, 10100), old, new)
    result['independent_controls'] = controls(range(11000, 11100), old, new)
    print(json.dumps(result, indent=2, allow_nan=False))
