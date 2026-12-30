"""One local, witnessed v0.14 trial (BloodTorch face-vs-background illumination release head).

Never prints or writes any per-participant row, participant ID, or FIT-trained weight to git.
Implements 100% strictly nested inner-CV (zero outer-fold AND zero inner-calibration-group
ranker leakage), training-fold-only illuminated-room + dim-wall chromatic lamp negative twins,
and moving-background / passerby positive robustness twins.
"""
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
BINARY = 'e9c9ee7485ccfe135dc3b4186cebfee9f84f1ccf75ef6931536a5d586e32dd59'
MODELS = ('fold0', 'fold1', 'fold2', 'fold3', 'full')
KINDS = ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60', 36, 39, 186, 60, 90, 120)
HARD = ('smix30', 'smix50', 'smix60')       # smoothed noise partly shared between regions
LOCKED = range(100)                          # locked judge control seeds 0..99
FRESH = range(1410000, 1410100)              # fresh unseen evaluation seeds (disjoint from v11/v12/v13/training)
HARD_V11 = range(1110000, 1110100)           # v0.11 smix seeds (exact v0.4 143/300 baseline cross-check)
SMOOTH = range(1400000, 1401000)             # 1,000 training smoothed-noise seeds (disjoint from eval)
SYNTH_LAMP = range(1402000, 1402400)         # 400 synthetic still-face + illuminated bg lamp training seeds
DRAWS = 3                                    # matched shuffled/implanted pairs per training attempt
MIX = (
    ('real', 1, 896),
    ('pulse', 1, 768),
    ('passerby', 1, 384),
    ('real', 0, 512),
    ('noise', 0, 512),
    ('smooth', 0, 448),
    ('lamp_bg', 0, 576),
)
BUDGETS = dict(real=0.05, noise=0.03, smooth=0.02, lamp_room=0.01)
SHARES = dict(real=1 / 3, noise=1 / 9, smooth=0.6, lamp_room=0.10)
FEW = 5
NEVER = 1e9


# ---------------------------------------------------------------- inputs

def binary_path():
    env = os.environ.get('V14_BINARY')
    return Path(env) if env else (ROOT / 'v14')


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
    """Rebuild (face_rgb, bg_rgb, bg_valid) deterministically from job spec."""
    kind, value, key = job
    if kind == 'real':
        rgb, bg_rgb, bg_valid = value
        return rgb, bg_rgb, bg_valid
    if kind == 'control':
        # Identical face seed convention to v0.11/v0.12/v0.13 so shuffled FIT matches v0.4's 109/518 baseline.
        rgb, bg_rgb, bg_valid = value
        sh_face = contrast.shuffled(rgb, np.random.default_rng([2222, *key]))
        sh_bg = None if bg_rgb is None else contrast.shuffled_bg(bg_rgb, np.random.default_rng([2223, *key]))
        return sh_face, sh_bg, bg_valid
    if kind in ('noise', 'pulse'):
        rgb, bg_rgb, bg_valid = value
        face = contrast.pair(rgb, np.random.default_rng([1212, *key]))[kind == 'pulse']
        bg_out = None if bg_rgb is None else contrast.shuffled_bg(bg_rgb, np.random.default_rng([1415, *key]))
        return face, bg_out, bg_valid
    if kind == 'passerby_real':
        rgb, bg_rgb, truth = value
        bg_out = contrast.passerby_bg(bg_rgb, np.random.default_rng([1416, *key]), avoid_bpm=truth)
        return rgb, bg_out, 1.0
    if kind == 'passerby_pulse':
        rgb, bg_rgb = value
        _, face, rate = contrast.pair(rgb, np.random.default_rng([1212, *key]))
        bg_out = contrast.passerby_bg(bg_rgb, np.random.default_rng([1417, *key]), avoid_bpm=rate)
        return face, bg_out, 1.0
    if kind == 'lamp_real':
        rgb, bg_rgb, mode, truth = value
        f_out, b_out, _, _ = contrast.lamp_twin_on_attempt(
            rgb, bg_rgb, np.random.default_rng([1418, *key]), mode=mode, avoid_bpm=truth)
        return f_out, b_out, 1.0
    if kind == 'lamp_shuf':
        rgb, bg_rgb, mode = value
        sh_face = contrast.shuffled(rgb, np.random.default_rng([1419, *key]))
        sh_bg = contrast.shuffled_bg(bg_rgb, np.random.default_rng([1420, *key]))
        f_out, b_out, _, _ = contrast.lamp_twin_on_attempt(
            sh_face, sh_bg, np.random.default_rng([1421, *key]), mode=mode)
        return f_out, b_out, 1.0
    if kind == 'synth_lamp':
        f_out, b_out, _ = contrast.synthetic_lamp_still(value)
        return f_out, b_out, 1.0
    if kind == 'smooth':
        # Half with quiet independent background, half with None (neutral 0.0)
        bg = contrast.quiet_wall(np.random.default_rng([1422, value])) if (value % 2 == 0) else None
        return training_noise(value), bg, (1.0 if bg is not None else 0.0)
    # Standard synthetic fixture (eval controls/fresh/hard_v11): no background patch (bg=None -> neutral 0.0)
    return fixture(value, key), None, 0.0


def measure(task):
    """Frozen v0.4 decision and v0.14 face-vs-background physics evidence for each ranker given."""
    job, ranker_list = task
    rgb, bg_rgb, bg_valid = build(job)
    analysis = feat.analyze(rgb, bg_rgb, bg_valid)
    out = []
    for w in ranker_list:
        diag = v04.diagnostics(analysis[0], w, v04.TILT)
        bpm = v04.decide(diag, v04.GATES)['bpm']
        rate, z, agree = feat.evidence(analysis, w)
        out.append(dict(
            v04=None if bpm is None else int(bpm),
            misses=feat.failed(diag),
            v14=(rate, z, feat.admissible(analysis, rate, agree)),
        ))
    return out


def measured(tasks):
    with ProcessPoolExecutor(2) as pool:
        yield from pool.map(measure, tasks, chunksize=16)


# ---------------------------------------------------------------- fitting

def rankers(rows):
    """Frozen v0.4 recipe refitted without each rank group and each pair of groups."""
    base = [(r, c, j, y, v04.transform(candidate.features(x)), [])
            for r, c, j, y, _, x, *_ in rows if x is not None]
    groups = [(), *((k,) for k in range(4)), *((k, j) for k in range(4) for j in range(k))]
    return {frozenset(g): train.fit([row for row in base if row[0] % 4 not in g]) for g in groups}


def outer(name):
    """Rank groups held out of a model. The full refit holds out none and scores fixtures only."""
    return () if name == 'full' else (int(name[-1]),)


def _pack(rows_list):
    if not rows_list:
        return dict(
            part=np.zeros(0, dtype=int),
            kind=np.zeros(0, dtype='<U10'),
            label=np.zeros(0, dtype=int),
            withheld=np.zeros(0, dtype=bool),
            is_room=np.zeros(0, dtype=bool),
            z=np.zeros((0, head.D), dtype=float),
        )
    return dict(
        part=np.array([r[0] for r in rows_list], dtype=int),
        kind=np.array([r[1] for r in rows_list]),
        label=np.array([r[2] for r in rows_list], dtype=int),
        withheld=np.array([r[3] for r in rows_list], dtype=bool),
        is_room=np.array([r[4] for r in rows_list], dtype=bool),
        z=np.array([r[5] for r in rows_list], dtype=float),
    )


def table(rows, weights):
    """Strictly nested evidence tables per model (both outer-train and per-cal-group inner-CV).

    For outer model `name` with held-out group O = outer(name) and training groups G = {0..3} \\ O:
      - `outer`: each group g in G is scored with ranker weights[O U {g}], used ONLY to fit the
        final BloodTorch head after thresholds are calibrated.
      - `inner[c]` for each calibration group c in G: ALL rows (inner-train G \\ {c}, inner-cal {c},
        and synthetic rows) are scored with ranker weights[O U {c}], which NEVER saw O AND NEVER
        saw c — guaranteeing strict zero leakage verified by bit-for-bit swap invariance.
    """
    tasks, notes = [], []

    def model_slots_for_group(g):
        by_rkey = {}
        for name in MODELS:
            O = outer(name)
            if g in O:
                continue
            G = [q for q in range(4) if q not in O]
            rk_out = frozenset((*O, g))
            by_rkey.setdefault(rk_out, []).append((name, None, g))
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

    for r, c, j, y, ambiguous, x, _, bg_rgb, bg_valid, _ in rows:
        if x is None:
            continue
        g = r % 4
        sets, slots = model_slots_for_group(g)
        c_idx = train.CODECS.index(c)
        if ambiguous <= .5:
            tasks.append((('real', (x, bg_rgb, bg_valid), None), sets))
            notes.append(('real', y, False, slots))
            # Moving-background / passerby positive robustness twin on real attempt
            tasks.append((('passerby_real', (x, bg_rgb, y), (r, c_idx, j, 0)), sets))
            notes.append(('passerby_real', y, False, slots))
        for d in range(DRAWS):
            key = (r, c_idx, j, d)
            rate = contrast.pair(x, np.random.default_rng([1212, *key]))[2]
            for kind in ('noise', 'pulse'):
                tasks.append(((kind, (x, bg_rgb, bg_valid), key), sets))
                notes.append((kind, rate, False, slots))
        # Moving-background / passerby positive twin on implanted pulse (d=0)
        key0 = (r, c_idx, j, 0)
        rate0 = contrast.pair(x, np.random.default_rng([1212, *key0]))[2]
        tasks.append((('passerby_pulse', (x, bg_rgb), key0), sets))
        notes.append(('passerby_pulse', rate0, False, slots))

        # Training-fold-only illuminated-room & dim-wall chromatic lamp negative twins
        if ambiguous <= .5:
            tasks.append((('lamp_real', (x, bg_rgb, 'room', y), (r, c_idx, j, 0)), sets))
            notes.append(('lamp_real', y, True, slots))
            tasks.append((('lamp_real', (x, bg_rgb, 'wall', y), (r, c_idx, j, 1)), sets))
            notes.append(('lamp_real', y, False, slots))
        tasks.append((('lamp_shuf', (x, bg_rgb, 'room'), (r, c_idx, j, 2)), sets))
        notes.append(('lamp_bg', None, True, slots))
        tasks.append((('lamp_shuf', (x, bg_rgb, 'wall'), (r, c_idx, j, 3)), sets))
        notes.append(('lamp_bg', None, False, slots))

    for i, seed in enumerate(SMOOTH):
        sets, slots = model_slots_for_synth(i)
        tasks.append((('smooth', seed, None), sets))
        notes.append(('smooth', None, False, slots))
    for i, seed in enumerate(SYNTH_LAMP):
        sets, slots = model_slots_for_synth(i)
        is_room = (seed % 3 != 0)
        tasks.append((('synth_lamp', seed, None), sets))
        notes.append(('lamp_bg', None, is_room, slots))

    out = {
        n: dict(outer=[], inner={c: [] for c in range(4) if c not in outer(n)})
        for n in MODELS
    }
    for (kind, truth, is_room, slots), result in zip(notes, measured(tasks)):
        for dests, row in zip(slots, result):
            rate, z, admitted = row['v14']
            if not admitted:
                continue
            error = None if truth is None else abs(rate - truth)
            if kind in ('noise', 'smooth', 'lamp_bg'):
                rec_kind, label = kind, 0
            elif kind == 'lamp_real':
                # Only a lamp negative when the lamp actually hijacked the rate away from truth
                if error <= 10:
                    continue
                rec_kind, label = 'lamp_bg', 0
            elif kind in ('passerby_real', 'passerby_pulse'):
                if error > 5:
                    continue
                rec_kind, label = 'passerby', 1
            elif error <= 5 or (kind == 'real' and error > 10):
                rec_kind, label = kind, int(error <= 5)
            else:
                continue
            withheld = row['v04'] is None
            for name, cal, part in dests:
                bucket = out[name]['outer'] if cal is None else out[name]['inner'][cal]
                bucket.append((part, rec_kind, label, withheld, is_room, z))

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
    rng = np.random.default_rng(1414)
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
    """Softplus-mapped local upper-tail POT release threshold (identical formula to v0.12)."""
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


def fit_release(bundle, binary):
    """Strictly nested inner-CV calibration; final head fits all training groups in `outer`."""
    inner = bundle['inner']
    cal_parts, cal_kinds, cal_labels, cal_withheld, cal_room, cal_scores = [], [], [], [], [], []
    for g in sorted(inner.keys()):
        tg = inner[g]
        model, _ = fit_head(tg, tg['part'] != g, binary)
        mask = tg['part'] == g
        cal_parts.append(tg['part'][mask])
        cal_kinds.append(tg['kind'][mask])
        cal_labels.append(tg['label'][mask])
        cal_withheld.append(tg['withheld'][mask])
        cal_room.append(tg['is_room'][mask])
        cal_scores.append(score(tg['z'][mask], model))
    kinds = np.concatenate(cal_kinds)
    labels = np.concatenate(cal_labels)
    withheld = np.concatenate(cal_withheld)
    is_room = np.concatenate(cal_room)
    held = np.concatenate(cal_scores)

    pools = dict(
        real=held[(kinds == 'real') & (labels == 0) & withheld],
        noise=held[(kinds == 'noise') & (labels == 0)],
        smooth=held[(kinds == 'smooth') & (labels == 0)],
        lamp_room=held[(kinds == 'lamp_bg') & (labels == 0) & is_room],
    )
    levels = {k: tail_level(x, SHARES[k], BUDGETS[k]) for k, x in pools.items()}
    level = max(levels.values())
    if not np.isfinite(level) or level <= -NEVER / 2:
        level = 0.0

    t_out = bundle['outer']
    model, stats = fit_head(t_out, np.ones(len(t_out['part']), bool), binary)
    model['level'] = np.array(level, dtype=float)
    right = held[(kinds == 'real') & (labels == 1) & withheld]
    note = dict(
        rows={f'{k}/{v}': int(((t_out['kind'] == k) & (t_out['label'] == v)).sum()) for k, v, _ in MIX},
        calibration={k: int(len(x)) for k, x in pools.items()},
        pool_levels={k: round(float(v), 4) for k, v in levels.items()},
        level=round(float(level), 4),
        set_by=max(levels, key=levels.get),
        right_withheld=int(len(right)),
        right_above_level=int((right >= level).sum()),
        **stats,
    )
    return model, note


def summarize_bg(rows):
    """Aggregate-only background extraction coverage stats across the 672 attempts (zero IDs)."""
    all_vf = [float(r[8]) for r in rows]
    usable_rows = [r for r in rows if r[5] is not None]
    usable_vf = [float(r[8]) for r in usable_rows]
    usable_has_bg = sum(r[7] is not None for r in usable_rows)
    by_codec = {}
    for c in train.CODECS:
        cr = [r for r in rows if r[1] == c]
        cu = [r for r in cr if r[5] is not None]
        cvf = [float(r[8]) for r in cu]
        by_codec[c] = dict(
            attempts=len(cr),
            usable=len(cu),
            usable_with_valid_bg=int(sum(r[7] is not None for r in cu)),
            bg_valid_frac_min=round(float(min(cvf)), 4) if cvf else 0.0,
            bg_valid_frac_p10=round(float(np.percentile(cvf, 10)), 4) if cvf else 0.0,
            bg_valid_frac_median=round(float(np.median(cvf)), 4) if cvf else 0.0,
            bg_valid_frac_p90=round(float(np.percentile(cvf, 90)), 4) if cvf else 0.0,
            bg_valid_frac_max=round(float(max(cvf)), 4) if cvf else 0.0,
        )
    return dict(
        all_attempts=len(rows),
        usable_attempts=len(usable_rows),
        usable_with_valid_bg=int(usable_has_bg),
        all_bg_valid_frac_min=round(float(min(all_vf)), 4) if all_vf else 0.0,
        all_bg_valid_frac_median=round(float(np.median(all_vf)), 4) if all_vf else 0.0,
        all_bg_valid_frac_max=round(float(max(all_vf)), 4) if all_vf else 0.0,
        usable_bg_valid_frac_min=round(float(min(usable_vf)), 4) if usable_vf else 0.0,
        usable_bg_valid_frac_p10=round(float(np.percentile(usable_vf, 10)), 4) if usable_vf else 0.0,
        usable_bg_valid_frac_median=round(float(np.median(usable_vf)), 4) if usable_vf else 0.0,
        usable_bg_valid_frac_p90=round(float(np.percentile(usable_vf, 90)), 4) if usable_vf else 0.0,
        usable_bg_valid_frac_max=round(float(max(usable_vf)), 4) if usable_vf else 0.0,
        fallback_top_windows=int(sum(1 for r in usable_rows if r[9][3] > 0.5)),
        median_selected_tiles=round(float(np.median([r[9][0] for r in usable_rows])), 1) if usable_rows else 0.0,
        by_codec=by_codec,
    )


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
    write(work / 'bg_stats.json', summarize_bg(rows))
    write(work / 'fit.json', notes)
    write(work / 'freeze.json', dict(model='v14', commit=commit, lock=LOCK, start_sha256=None, folds=folds))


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
    """Standalone v0.14 release head decision (ignoring whether v0.4 accepted)."""
    rate, z, admitted = row['v14']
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
    for r, c, j, y, ambiguous, x, flags, bg_rgb, bg_valid, _ in rows:
        note = dict(participant=r, window=j, codec=c, label=y, fold=f'fold{r % 4}',
                    usable=x is not None, flags=flags,
                    bg_valid_frac=round(float(bg_valid), 4), bg_used=bg_rgb is not None)
        windows.append(note)
        if x is not None:
            add('windows', note['fold'], ('real', (x, bg_rgb, bg_valid), None), at=len(windows) - 1)
            add('paired', note['fold'], ('control', (x, bg_rgb, bg_valid), (r, train.CODECS.index(c), j)),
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
        rate, z, admitted = row['v14']
        margin = float(score(z[None], model)[0] - float(model['level']))
        result = dict(
            v04=row['v04'],
            v14=release(row, model),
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

    blank = dict(v04=None, v14=None, head_only=None, rate=None, admitted=False, margin=None, misses=None)
    windows = [dict(blank, **w) for w in windows]
    write(work / 'detail.json', dict(tables, windows=windows))
    write(work / 'pairs.json', dict(
        schema='v07-pairs/1',
        freeze=freeze,
        windows=[
            dict({k: w[k] for k in ('participant', 'window', 'codec', 'label', 'fold', 'usable', 'v04')},
                 v07=w['v14'])
            for w in windows
        ],
        controls=[
            dict(kind=c['kind'], seed=c['seed'], fold='full', v04=c['v04'], v07=c['v14'])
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
        parser.error('Expected the locked ratchet, pinned v14 binary, and clean checkout')
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    (fit if args.stage == 'train' else evaluate)(args.work, list(data.rows()), commit)


if __name__ == '__main__':
    main()
