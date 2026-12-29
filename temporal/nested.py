"""One nested FIT alternative. See HYBRID.md for the decision rule."""
import json
import numpy as np

import hybrid as h

RULE = 'hybrid-v05-concentration'
LEVELS = (25, 35, 45, 55, 65, 100)


def concentration(x, weights, bpm):
    if bpm is None:
        return 0.
    wave = h.run.predict(x, weights).ravel()
    p = abs(np.fft.rfft((wave-wave.mean())*np.hanning(len(wave)), n=600))**2
    return float(100*p[bpm-3:bpm+4].sum()/p[30:211].sum())


def apply(a, t, support, level):
    return h.choose(a, t) if level < 100 and support >= level else a


def objective(items, level):
    # Lexicographic safety, yield, precision, conservative tie break.
    losses = []
    for y, a, t, score in items:
        e = abs(apply(a, t, score, level) - y)
        losses.append((abs(a-y) <= 5 and e > 10, e > 10, e > 5, e))
    return (*map(sum, zip(*losses)), -level)


def select(data, outer, start):
    allowed = {r for r in h.FIT if r % 4 != outer}
    assert {r[0] for r in data} == allowed
    items, validated = [], set()
    for inner in sorted({r % 4 for r in allowed}):
        weights, people = h.fit(data, {outer, inner}, start, h.OUT/f'inner{outer}-{inner}.npz')
        held = {r for r in allowed if r % 4 == inner}
        assert set(people) == allowed - held and not validated.intersection(held)
        validated.update(held)
        for r, _, _, y, x, b in data:
            if r in held:
                a, t = h.predict(x, b, weights)
                if a is not None:
                    items.append((y, a, t, concentration(x, weights[1], t)))
    assert validated == allowed and items
    level = min(LEVELS, key=lambda threshold: objective(items, threshold))

    def decide(a, t, x, net):
        return apply(a, t, concentration(x, net, t), level)

    return f'{RULE}-{level}', decide


if __name__ == '__main__':
    result = h.evaluate(h.arguments().lock, RULE, 'alternative.json', select)
    print(json.dumps(result, indent=2, allow_nan=False))
