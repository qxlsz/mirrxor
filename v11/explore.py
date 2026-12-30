"""After the run, exploratory. Written once the outcome was known. Counts only, frozen files only.

    python v11/explore.py <trial work directory>      (PYTHONPATH=pulse:v07:v11, private checkout)

Fits nothing and tries no other rule or level. It asks how withheld windows rank under the frozen
heads, and what the shuffled accepts of v0.4 are worth.
"""
from collections import Counter
import json
from pathlib import Path
import sys

import numpy as np

import adapter as a
import data
import evidence
import v04


def side(rate, label):
    error = abs(rate-label)
    return 'within5' if error <= 5 else 'over10' if error > 10 else '6to10'


def ranking(work, rows):
    models = {n: a.load(work/'checkpoints'/f'{n}.npz') for n in a.MODELS}
    out, margin, people = {c: dict(withheld=Counter(), passed=Counter()) for c in a.train.CODECS}, [], []
    only = dict(withheld=Counter(), passed=Counter())
    stale = {c: dict(usable=0, original=0, shuffled=0) for c in a.train.CODECS}
    for r, c, j, y, _, x, _ in rows:
        if x is None:
            continue
        model = models[f'fold{r % 4}']
        analysis = evidence.analyze(x)
        misses = a.failed(v04.diagnostics(analysis[0], model['ranker'], v04.TILT))
        copy = a.build(('control', x, (r, a.train.CODECS.index(c), j)))
        limit = a.candidate.GATES[0]
        stale[c]['usable'] += 1
        stale[c]['original'] += int(analysis[0][4] < limit)
        stale[c]['shuffled'] += int(a.candidate.features(copy)[4] < limit)
        if not misses:
            continue
        rate, z, agree = evidence.evidence(analysis, model['ranker'])
        result = side(rate, y)
        cells = [out[c]] + ([only] if misses == ['spatial_correlation'] else [])
        for cell in cells:
            cell['withheld'][result] += 1
        if evidence.admissible(analysis, rate, agree):
            for cell in cells:
                cell['passed'][result] += 1
            margin.append((float(a.score(z[None], model)[0]-model['level']), result, r))
    right = np.array([m for m, s, _ in margin if s == 'within5'])
    wrong = np.array([m for m, s, _ in margin if s == 'over10'])
    return dict(encodes=out, only_spatial=only, stale_chroma=stale,
                right_ranked_above_wrong=round(float((right[:, None] > wrong[None]).mean()), 2),
                right_above_every_wrong=int((right > wrong.max()).sum()),
                median_right_below_level=round(float(-np.median(right)), 1),
                released=int((right >= 0).sum()))


def shuffled(detail):
    label = {(r['participant'], r['window'], r['codec']): r['label'] for r in detail['windows']}
    out = {c: dict(copies=0, accepted=0, within5=0, over10=0) for c in a.train.CODECS}
    rates = []
    for r in detail['paired']:
        cell = out[r['codec']]
        cell['copies'] += 1
        if r['v04'] is not None:
            result = side(r['v04'], label[r['participant'], r['window'], r['codec']])
            cell['accepted'] += 1
            cell['within5'] += int(result == 'within5')
            cell['over10'] += int(result == 'over10')
            rates.append(r['v04'])
    every = np.array(list(label.values()))
    chance = float(np.mean([(abs(every-q) <= 5).mean() for q in rates]))
    return dict(encodes=out, chance_within5=round(chance, 2))


def main():
    work = Path(sys.argv[1])
    detail = json.loads((work/'detail.json').read_text())
    print(json.dumps(dict(ranking=ranking(work, list(data.rows())), v04_on_shuffled_copies=shuffled(detail)), indent=1))


if __name__ == '__main__':
    main()
