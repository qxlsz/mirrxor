"""One local, witnessed v0.13 trial (chromatic-light-hardened BloodTorch release head). Never print rows."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

import numpy as np
from safetensors.numpy import save

import candidate
from compare_expanded import synthetic
import contrast
import data
from expand import FIT, ROOT
import features as feat
import head
import train
import v04

LOCK = 'cc0c6f55dfffc853120279a33dfcc814c5a996b256cffe58b3aecda5053abc49'
RATCHET = '9a56a409114289e43703d7e7f75978d1dd430e3c9a5cc49793799cb0da070043'
BINARY = '885b699bb1dbc424b9f7e57d926489c6684db83b30ebf792df0c87f6948dabc6'
MODELS = ('fold0', 'fold1', 'fold2', 'fold3', 'full')
KINDS = ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60', 36, 39, 186, 60, 90, 120)
HARD = ('smix30', 'smix50', 'smix60')       # smoothed noise partly shared between regions
LOCKED = range(100)                          # locked judge control seeds 0..99
FRESH = range(1310000, 1310100)              # fresh unseen evaluation seeds (disjoint from v11/v12/training)
HARD_V11 = range(1110000, 1110100)           # v0.11 smix seeds (exact v0.4 143/300 baseline cross-check)
SMOOTH = range(1300000, 1301000)             # 1,000 training smoothed-noise seeds (disjoint from eval)
SYNTH_LAMP = range(1302000, 1302400)         # 400 synthetic drifting-face + chromatic-lamp training seeds
SYNTH_AR2 = range(1303000, 1303200)          # 200 synthetic narrowband AR(2) training seeds
DRAWS = 3                                    # matched shuffled/implanted pairs per training attempt
LAMP_DRAWS = 3                               # training-fold-only chromatic lamp & slow-heart twins per attempt
MIX = (
    ('real', 1, 1024),
    ('pulse', 1, 1024),
    ('real', 0, 512),
    ('noise', 0, 640),
    ('smooth', 0, 448),
    ('lamp', 0, 448),
)
BUDGETS = dict(real=0.05, noise=0.03, smooth=0.02, lamp=0.01)
SHARES = dict(real=1/3, noise=1/9, smooth=0.6, lamp=0.05)
FEW = 5
NEVER = 1e9


# ---------------------------------------------------------------- inputs

def binary_path():
    env = os.environ.get('V13_BINARY')
    return Path(env) if env else (ROOT / 'v13')


def fixture(seed, kind):
    if kind in HARD:
        x, m = synthetic(seed, 'smooth'), int(kind[4:]) / 100.0
        return m * x[:, :1] + (1.0 - m) * x
    return synthetic(seed, kind)


def training_noise(seed):
    x = synthetic(seed, 'smooth')
    m = np.random.default_rng([37, seed]).uniform(.15, .75) if seed % 2 else 0.0
    return m * x[:, :1] + (1.0 - m) * x


def build(job):
    """Rebuild an input deterministically from its job spec. Controls are never stored on disk."""
    kind, value, key = job
    if kind == 'real':
        return value
    if kind == 'control':
        # Identical seed convention to v0.11/v0.12 so shuffled FIT suite matches v0.4's 109/518 baseline.
        return contrast.shuffled(value, np.random.default_rng([2222, *key]))
    if kind in ('noise', 'pulse'):
        return contrast.pair(value, np.random.default_rng([1212, *key]))[kind == 'pulse']
    if kind == 'lamp_real':
        r, c_idx, j, d, truth = key
        return contrast.lamp_on_real(value, np.random.default_rng([1313, r, c_idx, j, d]), truth)[0]
    if kind == 'lamp_shuf':
        return contrast.lamp_on_shuffled(value, np.random.default_rng([1313, *key]))[0]
    if kind == 'slow_heart':
        return contrast.slow_heart_twin(value, np.random.default_rng([1313, *key]))[0]
    if kind == 'synth_lamp':
        return contrast.synthetic_lamp_still(value)
    if kind == 'synth_ar2':
        return contrast.narrowband_ar2(value)
    return training_noise(value) if kind == 'smooth' else fixture(value, key)


def measure(task):
    """Frozen v0.4 decision and v0.13 chromatic-hardened physics evidence for each ranker given."""
    job, ranker_list = task
    analysis = feat.analyze(build(job))
    out = []
    for w in ranker_list:
        diag = v04.diagnostics(analysis[0], w, v04.TILT)
        bpm = v04.decide(diag, v04.GATES)['bpm']
        rate, z, agree = feat.evidence(analysis, w)
        out.append(dict(
            v04=None if bpm is None else int(bpm),
            misses=feat.failed(diag),
            v13=(rate, z, feat.admissible(analysis, rate, agree)),
        ))
    return out


def measured(tasks):
    with ProcessPoolExecutor(2) as pool:
        yield from pool.map(measure, tasks, chunksize=16)


# ---------------------------------------------------------------- fitting

def rankers(rows):
    """Frozen v0.4 recipe refitted without each rank group and each pair of groups."""
    base = [(r, c, j, y, v04.transform(candidate.features(x)), [])
            for r, c, j, y, _, x, _ in rows if x is not None]
    groups = [(), *((k,) for k in range(4)), *((k, j) for k in range(4) for j in range(k))]
    return {frozenset(g): train.fit([row for row in base if row[0] % 4 not in g]) for g in groups}


def outer(name):
    """Rank groups held out of a model. The full refit holds out none and scores fixtures only."""
    return () if name == 'full' else (int(name[-1]),)


def _pack(rows_list):
    if not rows_list:
        return dict(
            part=np.zeros(0, dtype=int),
            kind=np.zeros(0, dtype='<U8'),
            label=np.zeros(0, dtype=int),
            withheld=np.zeros(0, dtype=bool),
            z=np.zeros((0, head.D), dtype=float),
        )
    return dict(
        part=np.array([r[0] for r in rows_list], dtype=int),
        kind=np.array([r[1] for r in rows_list]),
        label=np.array([r[2] for r in rows_list], dtype=int),
        withheld=np.array([r[3] for r in rows_list], dtype=bool),
        z=np.array([r[4] for r in rows_list], dtype=float),
    )


def table(rows, weights):
    """Strictly nested evidence tables per model (both outer-train and per-cal-group inner-CV).

    For outer model `name` with held-out group O = outer(name) and training groups G = {0..3} \\ O:
      - `outer`: each group g in G is scored with ranker weights[O U {g}] (never saw O or g),
        used ONLY to fit the final head after threshold calibration.
      - `inner[c]` for each calibration group c in G: ALL rows (both inner-train G \\ {c} and
        inner-cal {c}, plus synthetic noise/lamps) are scored with ranker weights[O U {c}],
        which NEVER saw O AND NEVER saw c. This eliminates even the minor inner-ranker impurity
        noted in v12-audit (L4/item 8) while keeping >=14 participants in every ranker.
    No held-out participant ever enters any model's outer or inner tables.
    """
    tasks, notes = [], []
    # Pre-list exact ranker keys needed per participant group g
    def model_slots_for_group(g):
        # Return list of (dest_list_of_(model, cal_or_None, part), ranker_key)
        by_rkey = {}
        for name in MODELS:
            O = outer(name)
            if g in O:
                continue
            G = [q for q in range(4) if q not in O]
            # Outer slot: ranker excludes O U {g}
            rk_out = frozenset((*O, g))
            by_rkey.setdefault(rk_out, []).append((name, None, g))
            # Inner slots: for every calibration group c in G, ranker excludes O U {c}
            for c in G:
                rk_in = frozenset((*O, c))
                by_rkey.setdefault(rk_in, []).append((name, c, g))
        rkeys = list(by_rkey.keys())
        return [weights[rk] for rk in rkeys], [by_rkey[rk] for rk in rkeys]

    def model_slots_for_synth(idx):
        by_rkey = {}
        for name in MODELS:
            O = outer(name)
            G = [q for q in range(4) if q not in O]
            part = G[(idx // 2) % len(G)]
            rk_out = frozenset(O)
            by_rkey.setdefault(rk_out, []).append((name, None, part))
            for c in G:
                rk_in = frozenset((*O, c))
                by_rkey.setdefault(rk_in, []).append((name, c, part))
        rkeys = list(by_rkey.keys())
        return [weights[rk] for rk in rkeys], [by_rkey[rk] for rk in rkeys]

    for r, c, j, y, ambiguous, x, _ in rows:
        if x is None:
            continue
        g = r % 4
        sets, slots = model_slots_for_group(g)
        c_idx = train.CODECS.index(c)
        if ambiguous <= .5:
            tasks.append((('real', x, None), sets))
            notes.append(('real', y, slots))
        for d in range(DRAWS):
            key = (r, c_idx, j, d)
            rate = contrast.pair(x, np.random.default_rng([1212, *key]))[2]
            for kind in ('noise', 'pulse'):
                tasks.append(((kind, x, key), sets))
                notes.append((kind, rate, slots))
        # Training-fold-only chromatic flicker & slow-heart twins (strictly same participant group g)
        if ambiguous <= .5:
            tasks.append((('lamp_real', x, (r, c_idx, j, 0, y)), sets))
            notes.append(('lamp_real', y, slots))
        tasks.append((('lamp_shuf', x, (r, c_idx, j, 1)), sets))
        notes.append(('lamp', None, slots))
        if (r + c_idx + j) % 2 == 0:
            tasks.append((('slow_heart', x, (r, c_idx, j, 2)), sets))
        else:
            tasks.append((('lamp_shuf', x, (r, c_idx, j, 2)), sets))
        notes.append(('lamp', None, slots))

    for i, seed in enumerate(SMOOTH):
        sets, slots = model_slots_for_synth(i)
        tasks.append((('smooth', seed, None), sets))
        notes.append(('smooth', None, slots))
    for i, seed in enumerate(SYNTH_LAMP):
        sets, slots = model_slots_for_synth(i)
        tasks.append((('synth_lamp', seed, None), sets))
        notes.append(('lamp', None, slots))
    for i, seed in enumerate(SYNTH_AR2):
        sets, slots = model_slots_for_synth(i)
        tasks.append((('synth_ar2', seed, None), sets))
        notes.append(('lamp', None, slots))

    out = {
        n: dict(outer=[], inner={c: [] for c in range(4) if c not in outer(n)})
        for n in MODELS
    }
    for (kind, truth, slots), result in zip(notes, measured(tasks)):
        for dests, row in zip(slots, result):
            rate, z, admitted = row['v13']
            if not admitted:
                continue
            error = None if truth is None else abs(rate - truth)
            if kind in ('noise', 'smooth', 'lamp'):
                rec_kind, label = kind, 0
            elif kind == 'lamp_real':
                # Only a lamp negative when the lamp actually hijacked the rate away from truth!
                if error <= 10:
                    continue
                rec_kind, label = 'lamp', 0
            elif error <= 5 or (kind == 'real' and error > 10):
                rec_kind, label = kind, int(error <= 5)
            else:
                continue
            withheld = row['v04'] is None
            for name, cal, part in dests:
                bucket = out[name]['outer'] if cal is None else out[name]['inner'][cal]
                bucket.append((part, rec_kind, label, withheld, z))

    return {
        n: dict(
            outer=_pack(d['outer']),
            inner={c: _pack(v) for c, v in d['inner'].items()},
        )
        for n, d in out.items()
    }


def scaled(z, model):
    return ((z - model['mean']) / model['scale']).clip(-4.0, 4.0).astype('<f4')


def score(z, model):
    return head.score(scaled(z, model), model)


def fit_head(t, keep, binary):
    """Balanced batch (N=4096), z-score scaling, and one BloodTorch fit on kept training groups."""
    rng = np.random.default_rng(1313)
    xs, ys = [], []
    for kind, label, n in MIX:
        pool = np.flatnonzero(keep & (t['kind'] == kind) & (t['label'] == label))
        if len(pool) < FEW:
            pool = np.flatnonzero(keep & (t['label'] == label))
        xs.append(t['z'][np.resize(rng.permutation(pool), n)])
        ys.append(np.full(n, label))
    x = np.vstack(xs)
    model = dict(mean=x.mean(0), scale=np.maximum(x.std(0), 1e-6))
    params, stats = head.train(binary, scaled(x, model), np.concatenate(ys), head.initial())
    return dict(model, **params), stats


def _inv_softplus(y):
    y = float(y)
    return y if y > 30.0 else float(np.log(max(np.expm1(y), 1e-30)))


def tail_level(s, share, budget):
    """Softplus-mapped local upper-tail POT release threshold (identical to v0.12)."""
    s = np.sort(np.asarray(s, float))[::-1]
    if len(s) == 0:
        return -NEVER
    if len(s) < 6:
        return float(s[0] + 1.0)
    y = np.logaddexp(0.0, s)
    k = min(max(3, int(np.ceil(.08 * len(y)))), len(y) // 2)
    h_k = float(sum(1.0 / j for j in range(1, k + 1)))
    sigma_top = float(y[0] - y[k]) / h_k
    y_lvl = float(y[0]) + sigma_top * float(np.log(max(share / budget, 1.0)))
    return float(max(_inv_softplus(y_lvl), s[0] + 0.5))


def lamp_level(s, q=0.99, margin=0.35):
    """Robust high-quantile release threshold for the chromatic-lamp pool.

    Because the training lamp pool includes very weak green (0.7, 1.3, 0.7) lamps at
    0.12%-0.3% amplitude right next to the physiological blood cone, a single 100%-max
    extreme outlier must not extrapolate past real blood. The 99th percentile + 0.35 logit
    margin enforces <= 1% chromatic-lamp false accepts (5x tighter than the 5% severe bar)
    while remaining immune to single-sample boundary overlap.
    """
    s = np.sort(np.asarray(s, float))
    if len(s) == 0:
        return -NEVER
    if len(s) < 10:
        return float(s[-1] + margin)
    return float(np.quantile(s, q) + margin)


def fit_release(bundle, binary):
    """Strictly nested cross-fitted scores set the fold release threshold; final head fits all training groups."""
    t_out = bundle['outer']
    pools = dict(real=[], noise=[], smooth=[], lamp=[])
    right_held = []
    for c, t_in in sorted(bundle['inner'].items()):
        model, _ = fit_head(t_in, t_in['part'] != c, binary)
        mask_c = t_in['part'] == c
        if not mask_c.any():
            continue
        sc = score(t_in['z'][mask_c], model)
        k_c = t_in['kind'][mask_c]
        l_c = t_in['label'][mask_c]
        w_c = t_in['withheld'][mask_c]
        pools['real'].append(sc[(k_c == 'real') & (l_c == 0) & w_c])
        pools['noise'].append(sc[(k_c == 'noise') & (l_c == 0)])
        pools['smooth'].append(sc[(k_c == 'smooth') & (l_c == 0)])
        pools['lamp'].append(sc[(k_c == 'lamp') & (l_c == 0)])
        right_held.append(sc[(k_c == 'real') & (l_c == 1) & w_c])

    pools = {k: (np.concatenate(v) if v else np.zeros(0, float)) for k, v in pools.items()}
    right = np.concatenate(right_held) if right_held else np.zeros(0, float)
    levels = {
        'real': tail_level(pools['real'], SHARES['real'], BUDGETS['real']),
        'noise': tail_level(pools['noise'], SHARES['noise'], BUDGETS['noise']),
        'smooth': tail_level(pools['smooth'], SHARES['smooth'], BUDGETS['smooth']),
        'lamp': lamp_level(pools['lamp'], q=0.99, margin=0.35),
    }
    level = max(levels.values())
    if not np.isfinite(level) or level <= -NEVER / 2:
        level = 0.0
    model, stats = fit_head(t_out, np.ones(len(t_out['part']), bool), binary)
    model['level'] = np.array(level, dtype=float)
    note = dict(
        rows={f'{k}/{v}': int(((t_out['kind'] == k) & (t_out['label'] == v)).sum()) for k, v, _ in MIX},
        calibration={k: len(x) for k, x in pools.items()},
        pool_levels={k: round(float(v), 4) for k, v in levels.items()},
        level=round(float(level), 4),
        set_by=max(levels, key=levels.get),
        right_withheld=len(right),
        right_above_level=int((right >= level).sum()),
        **stats,
    )
    return model, note


def fit(work, rows, commit):
    binary = binary_path()
    weights = rankers(rows)
    tables = table(rows, weights)
    folds, notes = {}, {}
    (work / 'checkpoints').mkdir()
    for name in MODELS:
        ranker = weights[frozenset(outer(name))]
        model, notes[name] = fit_release(tables[name], binary)
        path = work / 'checkpoints' / f'{name}.npz'
        np.savez(path, ranker=ranker, **model)
        folds[name] = dict(
            fit_participants=[r for r in FIT if r % 4 not in outer(name)],
            v04_sha256=sha256(save({'ranker': ranker})).hexdigest(),
            checkpoint_sha256=digest(path),
        )
        print(name, 'fitted', flush=True)
    write(work / 'fit.json', notes)
    write(work / 'freeze.json', dict(model='v13', commit=commit, lock=LOCK, start_sha256=None, folds=folds))


# ---------------------------------------------------------------- scoring

def load(path):
    with np.load(path, allow_pickle=False) as f:
        model = {k: f[k] for k in f.files}
    if (set(model) != {'ranker', 'mean', 'scale', 'level', *head.SHAPES}
            or model['ranker'].shape != (35,)
            or any(model[k].shape != s for k, s in head.SHAPES.items())
            or not all(np.isfinite(a).all() for a in model.values())):
        raise ValueError('Invalid checkpoint')
    return model


def head_only(row, model):
    """Standalone v0.13 release head decision (ignoring whether v0.4 accepted)."""
    rate, z, admitted = row['v13']
    if not admitted:
        return None
    s = float(score(z[None], model)[0])
    return int(rate) if s >= float(model['level']) else None


def release(row, model):
    """v0.4's own reading always stands untouched. Only an abstention can be released."""
    if row['v04'] is not None:
        return row['v04']
    return head_only(row, model)


def evaluate(work, rows, commit):
    freeze = json.loads((work / 'freeze.json').read_text())
    if freeze['commit'] != commit:
        raise ValueError('Source changed')
    models = {}
    for name, fold in freeze['folds'].items():
        path = work / 'checkpoints' / f'{name}.npz'
        if digest(path) != fold['checkpoint_sha256']:
            raise ValueError('Checkpoint changed')
        models[name] = load(path)
        if sha256(save({'ranker': models[name]['ranker']})).hexdigest() != fold['v04_sha256']:
            raise ValueError('Ranker changed')
    tasks, notes = [], []

    def add(table_name, fold_name, job, **note):
        tasks.append((job, [models[fold_name]['ranker']]))
        notes.append((table_name, fold_name, note))

    windows = []
    tables = dict(windows=[], controls=[], fresh=[], hard_v11=[], paired=[])
    for r, c, j, y, ambiguous, x, flags in rows:
        note = dict(participant=r, window=j, codec=c, label=y, fold=f'fold{r % 4}',
                    usable=x is not None, flags=flags)
        windows.append(note)
        if x is not None:
            add('windows', note['fold'], ('real', x, None), at=len(windows) - 1)
            add('paired', note['fold'], ('control', x, (r, train.CODECS.index(c), j)),
                participant=r, window=j, codec=c)
    for kind in KINDS:
        for seed in LOCKED:
            add('controls', 'full', ('fixture', seed, kind), kind=str(kind), seed=seed)
    for kind in KINDS + HARD:
        for seed in FRESH:
            add('fresh', 'full', ('fixture', seed, kind), kind=str(kind), seed=seed)
    for kind in HARD:
        for seed in HARD_V11:
            add('hard_v11', 'full', ('fixture', seed, kind), kind=str(kind), seed=seed)

    for (name, fold_name, note), (row,) in zip(notes, measured(tasks)):
        model = models[fold_name]
        rate, z, admitted = row['v13']
        margin = float(score(z[None], model)[0] - float(model['level']))
        result = dict(
            v04=row['v04'],
            v13=release(row, model),
            head_only=head_only(row, model),
            rate=int(rate),
            admitted=bool(admitted),
            margin=round(margin, 5),
            misses=row['misses'],
        )
        if name == 'windows':
            windows[note['at']].update(result)
        else:
            tables[name].append(dict(note, **result))

    blank = dict(v04=None, v13=None, head_only=None, rate=None, admitted=False, margin=None, misses=None)
    windows = [dict(blank, **w) for w in windows]
    write(work / 'detail.json', dict(tables, windows=windows))
    write(work / 'pairs.json', dict(
        schema='v07-pairs/1',
        freeze=freeze,
        windows=[
            dict({k: w[k] for k in ('participant', 'window', 'codec', 'label', 'fold', 'usable', 'v04')},
                 v07=w['v13'])
            for w in windows
        ],
        controls=[
            dict(kind=c['kind'], seed=c['seed'], fold='full', v04=c['v04'], v07=c['v13'])
            for c in tables['controls']
        ],
    ))


# ---------------------------------------------------------------- command line

def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    with path.open('x') as f:
        json.dump(value, f, allow_nan=False)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('stage', choices=('train', 'eval'))
    parser.add_argument('--work', required=True, type=Path)
    parser.add_argument('--lock', required=True, choices=[LOCK])
    parser.add_argument('--consent', required=True, action='store_true')
    args = parser.parse_args()
    bin_file = binary_path()
    if (os.environ.get('RATCHET_LOCK') != RATCHET
            or os.environ.get('RATCHET_WORK') != str(args.work)
            or not bin_file.is_file()
            or digest(bin_file) != BINARY
            or subprocess.check_output(['git', 'status', '--porcelain'])):
        parser.error('Expected the locked ratchet, pinned v13 binary, and clean checkout')
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    (fit if args.stage == 'train' else evaluate)(args.work, list(data.rows()), commit)


if __name__ == '__main__':
    main()
