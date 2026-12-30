"""Matched evaluation. Never emit participant identifiers or window records."""
from collections import Counter
import hashlib
import json
from pathlib import Path

import candidate
from compare_expanded import controls, summarize
from expand import FRESH, REPLAY
from fit_expanded import PACKAGE as PRIOR, examples
from fit_v04 import PACKAGE
import pulse
import train
import v04
from verify_pairs import check

TEST = list(range(49, 57))
MODELS = ('v03', 'v04')


def verify():
    for manifest in ('expanded.sha256', 'v04.sha256'):
        for line in Path(manifest).read_text().splitlines():
            digest, file = line.split()
            if hashlib.sha256(Path(file).read_bytes()).hexdigest() != digest:
                raise ValueError(file)


def metrics(errors):
    row = summarize(errors)
    if row['accepted'] == 1:
        row['mae'] = None
    return row


def paired(group):
    result = {}
    for i, name in enumerate(MODELS):
        row = metrics([e[i] for _, e, _ in group])
        row['people_with_output'] = len({r for r, e, _ in group if e[i] is not None})
        row['abstentions'] = Counter(reasons[i] for _, e, reasons in group if e[i] is None)
        assert sum(row['abstentions'].values()) + row['accepted'] == len(group)
        result[name] = row
    both = [e for _, e, _ in group if None not in e]
    result['matched'] = {name: metrics([e[i] for e in both]) if both else None
                         for i, name in enumerate(MODELS)}
    result['both_abstain'] = sum(e == [None, None] for _, e, _ in group)
    for i, key in enumerate(('lost', 'gained')):
        only = [e[i] for _, e, _ in group if e[i] is not None and e[1-i] is None]
        result[key] = metrics(only) if only else None
    changes = Counter()
    for _, (a, b), reasons in group:
        if a is not None and abs(a) > 10:
            if b is None:
                changes[reasons[1]] += 1
            else:
                changes['within5' if abs(b) <= 5 else 'over10' if abs(b) > 10 else '6_to_10'] += 1
    result['prior_over10_outcomes'] = changes
    return result


def compare(ranks, models):
    for rank in ranks:
        check(rank)
    groups = {c: {} for c in train.CODECS}
    diagnosis = Counter()
    for rank, codec, j, label, x, flags in examples(ranks):
        errors, reasons = [], []
        for scorer, weights in models.values():
            row = scorer(x, weights) if x is not None else dict(bpm=None, reasons=flags)
            errors.append(None if row['bpm'] is None else row['bpm']-label)
            reasons.append('+'.join(row['reasons']))
        if errors[0] is not None and abs(errors[0]) > 10:
            m = candidate.measurements(x, models['v03'][1], candidate.TILT)
            diagnosis['total'] += 1
            diagnosis['pooled_pos_also_over10'] += int(abs(m[1]-label) > 10)
            diagnosis['pos_mass_below_0.16'] += int(m[7] < .16)
            diagnosis['consensus_below_0.065'] += int(m[8] < .065)
            diagnosis['outside_output_range_label'] += int(not 55 <= label <= 165)
            diagnosis['underestimate'] += int(errors[0] < 0)
        groups[codec][rank, j] = rank, errors, reasons
    assert all(len(g) == len(ranks)*8 for g in groups.values())
    return dict(participants=len(ranks), excluded=0, prior_misses=diagnosis,
                codecs={c: paired(g.values()) for c, g in groups.items()})


if __name__ == '__main__':
    verify()
    models = dict(v03=(candidate.estimate, pulse.load_model(PRIOR/'checkpoint')),
                  v04=(v04.estimate, v04.load_model(PACKAGE/'checkpoint')))
    print(json.dumps(dict(replay41=compare(FRESH, models), replay23=compare(REPLAY, models),
                          independent=compare(TEST, models),
                          replay_controls=controls(range(10000, 10100), models),
                          independent_controls=controls(range(11000, 11100), models)),
                     indent=2, allow_nan=False))
