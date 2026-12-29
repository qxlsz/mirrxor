"""Synthetic per-window outcomes. Invented numbers, no relation to any recording.

Baseline files are laid out to reproduce the published v0.4 group counts exactly,
so the full audit path runs without private data. Which window holds which
outcome is arbitrary and identical for every seed-free call.
"""
import temporal_audit as audit

LOCK = audit.load_lock()
FROZEN = audit.published(LOCK)
CHECKPOINT = 'c'*64


def label(person, slot):
    return 70 + (person*7 + slot*3) % 60


def baseline(name, lock=LOCK, frozen=FROZEN):
    """Per-window file with the published counts: within 5 first, then 6-10, then over 10."""
    windows = []
    for group, ranks in lock['groups'].items():
        slots = [(p, w) for w in range(lock['windows']) for p in ranks]
        for codec in lock['codecs']:
            cell = frozen[name]['groups'][group][codec]
            mid = cell['accepted']-cell['within5']-cell['over10']
            errors = [(-1) ** i * (i % 5) for i in range(cell['within5'])] + [7]*mid
            errors += [(-1) ** i * 20 for i in range(cell['over10'])]
            errors += [None]*cell['abstained']
            for (person, slot), error in zip(slots, errors):
                truth = label(person, slot)
                windows.append(dict(group=group, participant=person, window=slot, codec=codec,
                                    label=truth, bpm=None if error is None else truth+error))
    controls = []
    for group, seeds in lock['control_seeds'].items():
        block = frozen[name]['controls'][str(seeds.start)]
        for kind in lock['kinds']:
            hits = block[kind]['accepted']
            for i, seed in enumerate(seeds):
                bpm = int(kind) if kind in lock['positives'] else 77 if i < hits else None
                controls.append(dict(group=group, kind=kind, seed=seed, bpm=bpm))
    return dict(windows=windows, controls=controls)


def freeze(**changes):
    return dict(dict(model='synthetic temporal fixture', commit='a'*40, checkpoint_sha256=CHECKPOINT,
                     lock=LOCK['id'], fit_participants=list(LOCK['fit'])), **changes)


def candidate(source, **changes):
    """A frozen candidate whose outputs start as a copy of another file."""
    return dict(clone(source), freeze=freeze(**changes))


def clone(data):
    return dict(windows=[dict(r) for r in data['windows']],
                controls=[dict(r) for r in data['controls']])


def rows(data, **match):
    return [r for r in data['windows'] if all(r[k] == v for k, v in match.items())]


def error(row):
    return None if row['bpm'] is None else row['bpm']-row['label']
