"""Locked prior and candidate comparison, only aggregate data leave memory."""
import hashlib
import json
from pathlib import Path

import candidate
from controls import fixture
from expand import FRESH, REPLAY
from fit_expanded import PACKAGE, examples
import pulse
import train


def summarize(errors):
    accepted = [abs(e) for e in errors if e is not None]
    n = len(accepted)
    good = sum(e <= 5 for e in accepted)
    return dict(total=len(errors), accepted=n, coverage=n/len(errors),
                within5=good, yield5=good/len(errors),
                mae=sum(accepted)/n if n else None,
                over10=sum(e > 10 for e in accepted))


def compare(ranks, models):
    rows = {c: [] for c in train.CODECS}
    for rank, codec, j, label, inputs, _ in examples(ranks):
        errors = []
        for scorer, weights in models.values():
            bpm = scorer(inputs, weights)['bpm'] if inputs is not None else None
            errors.append(bpm-label if bpm is not None else None)
        rows[codec].append((rank, j, errors))
    results = {}
    for codec, group in rows.items():
        assert len(group) == len(set((r, j) for r, j, _ in group)) == 8*len(ranks)
        result = {}
        for i, name in enumerate(models):
            result[name] = summarize([e[i] for _, _, e in group])
            result[name]['people_with_output'] = len({r for r, _, e in group if e[i] is not None})
        both = [e for _, _, e in group if None not in e]
        result['matched'] = len(both)
        result['matched_mae'] = {name: sum(abs(e[i]) for e in both)/len(both) if both else None
                                 for i, name in enumerate(models)}
        result['new_over10'] = sum(a is None and b is not None and abs(b) > 10
                                   for _, _, (a, b) in group)
        results[codec] = result
    return results


def synthetic(seed, kind):
    if kind in ('mix30', 'mix50', 'mix60'):
        mix = int(kind[3:])/100
        x = fixture(seed, 'white')
        return mix*x[:, :1] + (1-mix)*x
    return fixture(seed, kind)


def prior(inputs, weights):
    return pulse.estimate(inputs[:-1], weights)


def controls(seeds, models):
    results = {}
    for kind in ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60', 36, 39, 186, 60, 90, 120):
        inputs = [candidate.features(synthetic(seed, kind)) for seed in seeds]
        group = {}
        for name, (scorer, weights) in models.items():
            values = [scorer(x, weights)['bpm'] for x in inputs]
            accepted = [b for b in values if b is not None]
            group[name] = dict(total=len(seeds), accepted=len(accepted))
            if kind in (60, 90, 120) and accepted:
                group[name]['mae'] = sum(abs(b-kind) for b in accepted)/len(accepted)
        results[str(kind)] = group
    return results


if __name__ == '__main__':
    for manifest in ('freeze.sha256', 'expanded.sha256'):
        for line in Path(manifest).read_text().splitlines():
            digest, file = line.split()
            if hashlib.sha256(Path(file).read_bytes()).hexdigest() != digest:
                raise ValueError(file)
    models = dict(prior=(prior, pulse.load_model()),
                  candidate=(candidate.estimate, pulse.load_model(PACKAGE/'checkpoint')))
    print(json.dumps(dict(fresh=compare(FRESH, models), replay=compare(REPLAY, models),
                          fresh_controls=controls(range(10000, 10100), models),
                          replay_controls=controls(range(9000, 9100), models)), indent=2))
