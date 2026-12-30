"""Private audit inputs only. Never publish these records."""
import json
import os
from pathlib import Path
from evaluate_context import (FRESH, REPLAY, TEST, PRIOR, PACKAGE, blocks, candidate,
                              paired_outputs, pulse, v04, examples, synthetic, verify)
from expand import FIT

GROUPS = dict(replay23=REPLAY, replay41=FRESH, independent=TEST)
SEEDS = dict(replay23=9000, replay41=10000, independent=11000)
DEST = Path('.private/windows')


def predictions(inputs, old, new):
    for x, (a, b) in zip(inputs, paired_outputs(inputs, old, new)):
        first = v04.estimate(x, new) if x is not None else None
        yield [p['bpm'] if p else None for p in (a, first, b)]


if __name__ == '__main__':
    os.umask(0o077)
    verify()
    DEST.mkdir()
    splits = dict(fit=FIT, pilot=[3, 5], **GROUPS)
    (DEST/'splits.json').write_text(json.dumps(splits))
    old, new = pulse.load_model(PRIOR/'checkpoint'), v04.load_model(PACKAGE/'checkpoint')
    models = {key: dict(windows=[], controls=[]) for key in ('prior', 'first', 'offline')}
    for group, ranks in GROUPS.items():
        for rank in ranks:
            for batch in blocks(list(examples([rank]))):
                outputs = predictions([row[4] for row in batch], old, new)
                for (_, codec, j, label, _, _), values in zip(batch, outputs):
                    for model, bpm in zip(models.values(), values):
                        model['windows'].append(dict(group=group, participant=rank, window=j,
                                                     codec=codec, label=label, bpm=bpm))
        for kind in ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60',
                     36, 39, 186, 60, 90, 120):
            for seeds in blocks(range(SEEDS[group], SEEDS[group]+100)):
                inputs = [candidate.features(synthetic(s, kind)) for s in seeds]
                for seed, values in zip(seeds, predictions(inputs, old, new)):
                    for model, bpm in zip(models.values(), values):
                        model['controls'].append(dict(group=group, kind=str(kind), seed=seed, bpm=bpm))
    for name, data in models.items():
        assert len(data['windows']) == 624 and len(data['controls']) == 3900
        (DEST/f'{name}.json').write_text(json.dumps(data))
