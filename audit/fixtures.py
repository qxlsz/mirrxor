"""Synthetic per-window outcomes. Invented numbers, no relation to any recording."""
import random

from pulse_audit import CODECS, NEGATIVES, POSITIVES, SEEDS, WINDOWS

SPLITS = dict(fit=list(range(1, 9)), fresh=list(range(101, 105)), replay=list(range(201, 204)))
ACCEPT = {'avi': .6, '28': .35, '43': .1}


def model(seed=0, accept=ACCEPT, wild=.05, splits=SPLITS, shared_accepts=0):
    """One model's file. Labels depend only on participant and window, as on real pairs."""
    rng = random.Random(seed)
    windows = []
    for group in ('fresh', 'replay'):
        for person in splits[group]:
            for slot in range(WINDOWS):
                label = 70 + (person*7 + slot*3) % 60
                for codec in CODECS:
                    bpm = None
                    if rng.random() < accept[codec]:
                        error = rng.choice((-30, 25)) if rng.random() < wild else rng.randint(-4, 4)
                        bpm = label + error
                    windows.append(dict(group=group, participant=person, window=slot,
                                        codec=codec, label=label, bpm=bpm))
    controls = []
    for group, seeds in SEEDS.items():
        for kind in NEGATIVES + POSITIVES:
            for i, s in enumerate(seeds):
                bpm = int(kind) if kind in POSITIVES else None
                if kind == 'shared' and i < shared_accepts:
                    bpm = 77
                controls.append(dict(group=group, kind=kind, seed=s, bpm=bpm))
    return dict(windows=windows, controls=controls)


def clone(data):
    return dict(windows=[dict(r) for r in data['windows']],
                controls=[dict(r) for r in data['controls']])


def rows(data, **match):
    return [r for r in data['windows'] if all(r[k] == v for k, v in match.items())]
