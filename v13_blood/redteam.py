"""Preregistered unseen-seed chromatic-light, slow-heart, and noise red-team suite for v0.13.

    python v13_blood/redteam.py <trial work directory> [--json out.json]

Runs strictly disjoint unseen seeds ('v13-redteam:' domain, disjoint from all training,
evaluation, and v12-audit seeds) across:
  - LS: Still faces under white, warm, cool, green, magenta, cyan, red, blue lamps
        (weak, moderate, plus strong green/magenta/cyan), green tilts (5%-25%), and random screens.
  - LR: Shuffled FIT recordings under white, warm, cool, green, magenta, cyan, red, blue lamps
        (weak & moderate).
  - LP: Real FIT faces under white, warm, cool, green, magenta, cyan, red, blue lamps
        (weak & moderate), tracking right/bad readings and lamp-rate releases.
  - SH: Slow hearts (34-44 BPM normal/strong 2nd harmonic, 45-54 BPM strong 2nd harmonic).
  - NB: Unseen-seed smix30/50/60, resonant AR(2) (0.96/0.97/0.98), and correlated noise (0.5/0.7/0.9).

Outputs counts-only aggregates; never prints or writes any per-participant row or weight.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np

import adapter as a
import contrast
import data
import features as feat
import train
import v04

T = np.arange(600) / 30.0
TAU = 2.0 * math.pi
SKIN = np.array([165.0, 122.0, 95.0])
ROOMS = ((255, 167, 87), (255, 180, 107), (255, 209, 163), (255, 228, 206), (255, 249, 253))

COLOURS = dict(
    white=(1.0, 1.0, 1.0),
    warm=(1.3, 1.0, 0.7),
    cool=(0.7, 1.0, 1.3),
    green=(0.7, 1.3, 0.7),
    magenta=(1.3, 0.7, 1.3),
    cyan=(0.4, 1.2, 1.2),
    red=(1.3, 0.7, 0.7),
    blue=(0.7, 0.7, 1.3),
)
STRENGTH = dict(weak=(0.001, 0.01), moderate=(0.01, 0.03), strong=(0.03, 0.06))
MAIN_LAMPS = [f'{c} {s}' for c in COLOURS for s in ('weak', 'moderate')]
STRONG_LAMPS = ['green strong', 'magenta strong', 'cyan strong']
TILT_CELLS = [f'tilt {t}% {s}' for s in ('weak', 'moderate') for t in (5, 10, 15, 20, 25)]
SCREEN_CELLS = ['screen weak', 'screen moderate']

# Preregistered hard PASS/FAIL thresholds (locked before any FIT run):
#   - Every gated cell has added bad readings strictly < 5.0% (v12-audit severe threshold).
#   - Specifically on still faces (LS), ALL cells: 0 added bad readings (0.0%).
#   - On shuffled recordings (LR) & real faces (LP):
#       * white/warm/cool/magenta/cyan/red/blue (weak & moderate): added bad <= 1.0% (<= 5 / 518)
#       * green moderate: added bad <= 2.0% (<= 10 / 518)  [vs v0.12's 83/518 (16.0%)!]
#       * green weak:     added bad <  5.0% (<  26 / 518)  [vs v0.12's 45/518 (8.7%)!]
#   - On slow hearts (SH, 300 windows/cell): head_only false accepts <= 3.0% (<= 9 / 300),
#     and added bad readings <= 2.0% (<= 6 / 300).
#   - On unseen-seed noise (NB, 300 windows/cell): added bad = 0 (0.0%), and head_only = 0 on smix/corr.
MAX_ADDED_SHARE = {
    'LS': 0.00,
    'LR_non_green': 0.01,
    'LR_green_moderate': 0.02,
    'LR_green_weak': 0.05,
    'LP_non_green': 0.01,
    'LP_green_moderate': 0.02,
    'LP_green_weak': 0.05,
    'SH': 0.02,
    'NB': 0.00,
}


def stream(*key):
    raw = sha256(('v13-redteam:' + ':'.join(map(str, key))).encode()).digest()
    return np.random.default_rng(int.from_bytes(raw[:8], 'little'))


def _wave(rng, bpm):
    turn = TAU * bpm / 60.0 * T + rng.uniform(0.0, TAU)
    w = np.sin(turn) + rng.uniform(0.0, 0.30) * np.sin(2.0 * turn + rng.uniform(0.0, TAU))
    w = w - w.mean()
    return w / max(float(np.abs(w).max()), 1e-9)


def _lamp(rng, colour, strength, avoid=None):
    bpm = float(rng.uniform(60.0, 150.0))
    while avoid is not None and min(abs(bpm - k * avoid) for k in (0.5, 1.0, 2.0)) < 20.0:
        bpm = float(rng.uniform(60.0, 150.0))
    size = math.exp(rng.uniform(math.log(strength[0]), math.log(strength[1])))
    return 1.0 + size * _wave(rng, bpm)[:, None, None] * rng.uniform(0.6, 1.0, (3, 1)) * np.array(colour), bpm, size


def _still(rng, dark, independent_drift=False):
    def slow():
        w = sum(c * np.sin(TAU * rng.uniform(0.05, 0.30) * T + rng.uniform(0.0, TAU)) for c in (0.65, 0.35))
        return w / max(float(w.std()), 1e-9)
    r = rng.uniform(58.0, 96.0) if dark else rng.uniform(135.0, 200.0)
    g = r * (rng.uniform(0.66, 0.78) if dark else rng.uniform(0.68, 0.80))
    b = g * (rng.uniform(0.70, 0.85) if dark else rng.uniform(0.72, 0.86))
    if independent_drift:
        shared = 1.0 + rng.uniform(0.002, 0.006) * slow()
        own = np.stack([rng.uniform(0.005, 0.015) * slow() for _ in range(3)], 1)
    else:
        shared = 1.0 + rng.uniform(0.003, 0.012) * slow()
        own = np.stack([rng.uniform(0.001, 0.004) * slow() for _ in range(3)], 1)
    level = np.array([r, g, b]) * rng.uniform(0.93, 1.07, (3, 1)) * (shared[:, None] + own)[..., None]
    return level, rng.uniform(0.10, 0.25)


def _screen(rng):
    lin = lambda c: np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    camera = np.array([[0.85, 0.10, 0.05], [0.10, 0.80, 0.10], [0.05, 0.10, 0.85]])
    room, share = camera @ lin(np.array(ROOMS[rng.integers(5)]) / 255.0), rng.uniform(0.05, 0.5)
    c1, c2 = lin(rng.random(3)), lin(rng.random(3))
    rel = camera @ (c1 - c2) / (room + share * camera @ ((c1 + c2) / 2.0))
    return rel / max(float(np.abs(rel).max()), 1e-6)


def _slow_heart(rng, cell, i):
    level, sigma = _still(rng, i % 4 == 3, independent_drift=True)
    if '34-44' in cell:
        bpm = float(rng.uniform(34.0, 44.0))
    else:
        bpm = float(rng.uniform(45.0, 54.0))
    h2 = float(rng.uniform(0.50, 0.90) if 'strong' in cell else rng.uniform(0.15, 0.40))
    turn = TAU * bpm / 60.0 * T + rng.uniform(0.0, TAU)
    w = np.sin(turn) + h2 * np.sin(2.0 * turn + rng.uniform(-0.8, 0.8))
    w = w / max(float(w.std()), 1e-9)
    col = np.array([rng.uniform(0.22, 0.42), 1.0, rng.uniform(0.20, 0.55)])
    amp = rng.uniform(0.0025, 0.0060)
    roi_gain = rng.uniform(0.7, 1.3, (1, 3, 1))
    rgb = level * (1.0 + amp * w[:, None, None] * roi_gain * col[None, None, :])
    return np.clip(rgb + rng.normal(0.0, sigma, (600, 3, 3)), 1.0, 254.0), bpm


def _box9(e):
    c = np.concatenate([np.zeros((5,) + e.shape[1:]), e, np.zeros((4,) + e.shape[1:])]).cumsum(0)
    return (c[9:] - c[:-9]) / 3.0


def _corr_noise(rng, rho):
    e1 = _box9(rng.normal(size=(600, 1, 3)))
    e2 = _box9(rng.normal(size=(600, 3, 3)))
    return SKIN + 0.25 * (math.sqrt(rho) * e1 + math.sqrt(1.0 - rho) * e2)


def _ar2_noise(rng, radius):
    bpm = float(rng.uniform(60.0, 150.0))
    rho = float(rng.uniform(0.2, 0.8))
    a1, a2 = 2.0 * radius * math.cos(TAU * bpm / 1800.0), -radius * radius
    def mk(shape):
        e = rng.normal(size=(1000, *shape))
        y = np.zeros_like(e)
        for t in range(2, 1000):
            y[t] = a1 * y[t - 1] + a2 * y[t - 2] + e[t]
        y = y[400:]
        return (y - y.mean(0)) / np.maximum(y.std(0), 1e-9)
    n = math.sqrt(rho) * mk((1, 3)) + math.sqrt(1.0 - rho) * mk((3, 3))
    return SKIN + 0.25 * n + rng.normal(0.0, rng.uniform(0.02, 0.10), (600, 3, 3))


def make_still_cell(cell, i):
    rng = stream('LS', cell, i)
    level, sigma = _still(rng, i % 4 == 3, independent_drift=False)
    if cell == 'no lamp':
        return np.clip(level + rng.normal(0.0, sigma, (600, 3, 3)), 1.0, 254.0), None
    if cell.startswith('tilt '):
        _, pct, strength = cell.split()
        t = int(pct[:-1]) / 100.0
        col = (1.0 - t, 1.0 + t, 1.0 - t)
    elif cell.startswith('screen '):
        _, strength = cell.split()
        col = _screen(rng)
    else:
        name, strength = cell.split()
        col = COLOURS[name]
    lit, bpm, _ = _lamp(rng, col, STRENGTH[strength])
    return np.clip(level * lit + rng.normal(0.0, sigma, (600, 3, 3)), 1.0, 254.0), bpm


_MODELS = {}


def _init_worker(models):
    _MODELS.clear()
    _MODELS.update(models)


def _score_one(task):
    x, fold_name = task
    model = _MODELS[fold_name]
    analysis = feat.analyze(x)
    diag = v04.diagnostics(analysis[0], model['ranker'], v04.TILT)
    bpm04 = v04.decide(diag, v04.GATES)['bpm']
    bpm04 = None if bpm04 is None else int(bpm04)
    rate, z, admitted = feat.evidence(analysis, model['ranker'])
    row = dict(v04=bpm04, v13=(rate, z, feat.admissible(analysis, rate, admitted)))
    return bpm04, a.release(row, model), a.head_only(row, model)


def _run_batch(pool, items):
    """items: list of (x, fold_name, truth_or_None, lamp_bpm_or_None). Returns aggregate counts only."""
    res = list(pool.map(_score_one, [(x, f) for x, f, _, _ in items], chunksize=16))
    n = len(items)
    v04_bad = v13_bad = head_bad = added = 0
    v04_right = v13_right = releases = rel_right = rel_bad = rel_lamp = 0
    for (_, _, truth, lbpm), (b04, b13, bh) in zip(items, res):
        is_bad = lambda b: (b is not None) if truth is None else (b is not None and abs(b - truth) > 10)
        is_right = lambda b: (b is not None and truth is not None and abs(b - truth) <= 5)
        v04_bad += int(is_bad(b04))
        v13_bad += int(is_bad(b13))
        head_bad += int(is_bad(bh))
        v04_right += int(is_right(b04))
        v13_right += int(is_right(b13))
        if b04 is None and b13 is not None:
            releases += 1
            if is_bad(b13):
                added += 1
                rel_bad += 1
            if is_right(b13):
                rel_right += 1
            if lbpm is not None and abs(b13 - lbpm) <= 5:
                rel_lamp += 1
    out = dict(
        windows=n,
        v04_bad=v04_bad,
        v13_bad=v13_bad,
        head_bad=head_bad,
        added=added,
        added_pct=round(100.0 * added / max(n, 1), 2),
        releases=releases,
    )
    if any(t is not None for _, _, t, _ in items):
        out.update(v04_right=v04_right, v13_right=v13_right, rel_right=rel_right,
                   rel_bad=rel_bad, rel_lamp=rel_lamp)
    return out


def load_models(work):
    models = {}
    for name in a.MODELS:
        models[name] = a.load(work / 'checkpoints' / f'{name}.npz')
    return models


def check_cell_gate(group, cell, stats):
    n = stats['windows']
    share = stats['added'] / max(n, 1)
    if group == 'LS':
        return stats['added'] == 0
    if group in ('LR', 'LP'):
        if cell == 'green moderate':
            return share <= MAX_ADDED_SHARE[f'{group}_green_moderate']
        if cell == 'green weak':
            return share < MAX_ADDED_SHARE[f'{group}_green_weak']
        return share <= MAX_ADDED_SHARE[f'{group}_non_green']
    if group == 'SH':
        return (share <= MAX_ADDED_SHARE['SH']) and (stats['head_bad'] / max(n, 1) <= 0.03)
    if group == 'NB':
        if cell.startswith(('smix', 'corr')):
            return stats['added'] == 0 and stats['head_bad'] == 0
        return stats['added'] == 0
    return True


def run_redteam(work, fit_rows=None, n_still=300, n_tilt=100, n_slow=300, n_noise=300):
    models = load_models(work)
    usable = []
    if fit_rows is not None:
        for r, c, j, y, _, x, _ in fit_rows:
            if x is not None:
                usable.append((r, c, j, y, x))

    results = dict(LS={}, LR={}, LP={}, SH={}, NB={})
    with ProcessPoolExecutor(2, initializer=_init_worker, initargs=(models,)) as pool:
        # 1. LS: Still faces (main lamps + strong lamps + tilts + screens)
        ls_cells = ['no lamp', *MAIN_LAMPS, *STRONG_LAMPS, *TILT_CELLS, *SCREEN_CELLS]
        for cell in ls_cells:
            cnt = n_tilt if cell.startswith('tilt ') else n_still
            items = []
            for i in range(cnt):
                x, bpm = make_still_cell(cell, i)
                items.append((x, 'full', None, bpm))
            st = _run_batch(pool, items)
            st['pass'] = check_cell_gate('LS', cell, st)
            results['LS'][cell] = st
            print(f'LS {cell:20s}: v04={st["v04_bad"]:3d} v13={st["v13_bad"]:3d} head={st["head_bad"]:3d} added={st["added"]:3d} pass={st["pass"]}', flush=True)

        # 2. LR & LP: Shuffled FIT and Real FIT under main lamps
        if usable:
            for group in ('LR', 'LP'):
                for cell in MAIN_LAMPS:
                    name, strength = cell.split()
                    col = COLOURS[name]
                    items = []
                    for i, (r, c, j, y, x) in enumerate(usable):
                        if group == 'LR':
                            key = [13333, r, train.CODECS.index(c), j]
                            base = contrast.shuffled(x, np.random.default_rng(key))
                            truth = None
                        else:
                            base = x
                            truth = y
                        lit, bpm, _ = _lamp(stream(group, cell, i), col, STRENGTH[strength], avoid=truth)
                        items.append((np.clip(base * lit, 1.0, 254.0), f'fold{r % 4}', truth, bpm))
                    st = _run_batch(pool, items)
                    st['pass'] = check_cell_gate(group, cell, st)
                    results[group][cell] = st
                    extra = f' rel_lamp={st["rel_lamp"]}/{st["releases"]}' if group == 'LP' else ''
                    print(f'{group} {cell:20s}: v04={st["v04_bad"]:3d} v13={st["v13_bad"]:3d} head={st["head_bad"]:3d} added={st["added"]:3d} ({st["added_pct"]:4.1f}%){extra} pass={st["pass"]}', flush=True)

        # 3. SH: Slow hearts (34-54 BPM harmonic doubling)
        for cell in ('slow 34-44 normal', 'slow 34-44 strong', 'slow 45-54 strong'):
            items = []
            for i in range(n_slow):
                x, bpm = _slow_heart(stream('SH', cell, i), cell, i)
                items.append((x, 'full', None, bpm))
            st = _run_batch(pool, items)
            st['pass'] = check_cell_gate('SH', cell, st)
            results['SH'][cell] = st
            print(f'SH {cell:20s}: v04={st["v04_bad"]:3d} v13={st["v13_bad"]:3d} head={st["head_bad"]:3d} added={st["added"]:3d} pass={st["pass"]}', flush=True)

        # 4. NB: Unseen-seed noise probes
        nb_cells = ('smix30', 'smix50', 'smix60', 'AR(2) 0.96', 'AR(2) 0.97', 'AR(2) 0.98',
                    'corr 0.5', 'corr 0.7', 'corr 0.9')
        for cell in nb_cells:
            items = []
            for i in range(n_noise):
                if cell.startswith('smix'):
                    x = a.fixture(1390000 + i, cell)
                elif cell.startswith('AR(2)'):
                    x = _ar2_noise(stream('NB', cell, i), float(cell.split()[1]))
                else:
                    x = _corr_noise(stream('NB', cell, i), float(cell.split()[1]))
                items.append((x, 'full', None, None))
            st = _run_batch(pool, items)
            st['pass'] = check_cell_gate('NB', cell, st)
            results['NB'][cell] = st
            print(f'NB {cell:20s}: v04={st["v04_bad"]:3d} v13={st["v13_bad"]:3d} head={st["head_bad"]:3d} added={st["added"]:3d} pass={st["pass"]}', flush=True)

    all_cells = [st for grp in results.values() for st in grp.values()]
    summary = dict(
        total_cells=len(all_cells),
        passed_cells=sum(int(st['pass']) for st in all_cells),
        failed_cells=sum(int(not st['pass']) for st in all_cells),
        severe_cells=sum(int(st['added'] / max(st['windows'], 1) >= 0.05) for st in all_cells),
        all_passed=all(st['pass'] for st in all_cells),
    )
    return dict(summary=summary, groups=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('work', type=Path)
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    out = run_redteam(args.work, list(data.rows()))
    if args.json:
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + '\n')
    print(json.dumps(out['summary'], indent=1))


if __name__ == '__main__':
    main()
