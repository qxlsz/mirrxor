"""Group-wise development search. No other recording or encode used for context."""
from itertools import product
import numpy as np
from context_v04 import corroboration, evidence
from fit_v04 import FIT, examples, folded, transformed, stats, train, v04, candidate


def select(rows):
    valid = [r for r in rows if r[4] is not None]
    old = folded(valid)
    new = folded(transformed(valid))
    codecs = np.array([row[1] for row in valid])
    masks = [codecs == c for c in train.CODECS]
    baseline = np.array([candidate.estimate(x, old[r % 4])['bpm']
                         for r, _, _, _, x, _ in valid], dtype=float)
    labels = np.array([row[3] for row in valid])
    reference = stats(abs(baseline-labels), [m & np.isfinite(baseline) for m in masks])
    print('v03', reference)
    winners = []
    for tilt in (0, .5, 1):
        diag = [v04.diagnostics(x, new[r % 4], tilt) for r, _, _, _, x, _ in valid]
        errors = abs(np.array([d[0][0] for d in diag])-labels)
        scores = {(r, c): [None]*8 for r in FIT for c in train.CODECS}
        for r, c, j, _, x, _ in valid:
            scores[r, c][j] = evidence(x, new[r % 4], tilt)
        bases = {}
        for gates in product((.04, .08, .12), (.025, .04), (0, .09, .15), (0, .03)):
            bases[gates] = np.array([v04.decide(d, gates)['bpm'] is not None for d in diag])
        for radius, width in product((1, 2, 4, 7), (5, 10, 15)):
            support = np.array([corroboration(scores[r, c], j, d[0][0], radius, width)
                                for (r, c, j, _, _, _), d in zip(valid, diag)])
            for threshold in (.25, .4, .5, .6, .7, .8, .9):
                for gates, base in bases.items():
                    mask = base & (support >= threshold)
                    s = stats(errors, [mask & m for m in masks])
                    if any(s[i][j] < .9 * reference[i][j] for i in range(2) for j in range(2)):
                        continue
                    score = sum(good - 4*bad - .02*total for _, good, bad, total in s)
                    winners.append((score, (tilt, gates, radius, width, threshold), s))
    print('context', max(winners))


if __name__ == '__main__':
    select(list(examples(FIT)))
