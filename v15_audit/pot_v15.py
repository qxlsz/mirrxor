"""Why v0.15's thresholds rose, and whether a steadier rule exists. Diagnosis after the lock, part D of AUDIT_PLAN.md. Prints counts only.

    selftest --source S --old O --binary B       tests on invented data
    replay   H --repo R --old O --binary B --out F    the one run of the locked v0.12 trainer. Kept only if all five digests are the published ones
    rankers  H --source S --mine P               the eleven ridge rankers of the recipe, checked against the stored ones
    bank     H --source S --old O --mine P --what W   evidence of one set of windows under every ranker: real, draws:TAG or smooth:SEED
    fit      H --source S --mine P --binary B --recipe C --runs N,N,...    heads and thresholds of a recipe with other synthetic seeds
    swap     H --source S --mine P --binary B --part k/n    D1  all 32 mixtures of the two recipes with the two locked sets of seeds
    redraw   H --source S --mine P --binary B    D3  v0.12's own heads, only the false inputs behind its thresholds drawn again
    judge    H --source S --mine P --v12 F --repo R    D1 to D5 and the rules P1 to P3, Z1 to Z3

Nothing here touches the verdict on v0.15, and nothing chooses a seed or a threshold for later use. Fits on FIT are allowed for this part only (coordinator, 2026-12-30).
Every head written here is deleted at the end of the audit. The evidence and the trainer are the author's own, so that both recipes come back to the last digit.
S is a clean clone at 495c67c, O one at 2360bab, F the replayed v0.12 checkpoints, P the private folder of audit_v15.py.
"""
import argparse
from collections import Counter
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np

import audit_v15 as A

KEYS = [frozenset(g) for g in ((), (0,), (1,), (2,), (3,), (0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))]        # groups a ranker has not seen
AT = {k: i for i, k in enumerate(KEYS)}
DRAWS = 3
MIX = (('real', 1, 1024), ('real', 0, 768), ('pulse', 1, 1024), ('noise', 0, 640), ('smooth', 0, 640))
SHARES, BUDGETS = dict(real=1/3, noise=1/9, smooth=.6), dict(real=.05, noise=.03, smooth=.02)
# A recipe: which colours implanted pulses have, whether rows over the cap count in training and calibration, whether inner rankers are blind for the calibration group
OLD, NEW = ('old', False, False), ('new', True, True)
RECIPES = [(c, k, n) for c in ('old', 'new') for k in (False, True) for n in (False, True)]
name_of = lambda r: f'{r[0]} colours, {"cap" if r[1] else "no cap"}, {"nested" if r[2] else "shared"} rankers'
code_of = lambda r: f'{r[0]}-{int(r[1])}{int(r[2])}'
LOCKED = dict(v12=dict(draws=1212, smooth=1200000, head=1212), v15=dict(draws=1212, smooth=1500000, head=1515))
RUNS = int(os.environ.get('POT_RUNS', 60))                               # fewer for a rehearsal
fresh = lambda n: dict(draws=50000+n, smooth=3000000+1000*n, head=70000+n)        # seeds nobody has used


def outer(name):
    return () if name == 'full' else (int(name[-1]),)


# ================================================================ the author's evidence

def tools(source, old):
    """The locked v0.15 modules, with the cap taken out of `admissible`, and v0.12's implants."""
    adapter, features, v04 = A.author(source)
    features.COMMON_MAX = 9.
    import contrast
    if old is None:
        return adapter, features, v04, contrast, None
    spec = importlib.util.spec_from_file_location('contrast_v12', Path(old)/'v12/contrast.py')
    before = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(before)
    return adapter, features, v04, contrast, before


def evidence(kit, xs, rankers, decide=False):
    """Rate, values, admission before the cap and `common` of each window under each ranker. `decide`: also whether v0.4 is silent."""
    _, features, v04, *_ = kit
    rate, z, free, common, silent = [], [], [], [], []
    for x in xs:
        an = features.analyze(x)
        said = [features.evidence(an, w) for w in rankers]
        rate.append([r for r, _, _ in said])
        z.append([v for _, v, _ in said])
        free.append([features.admissible(an, r, n) for r, _, n in said])
        common.append(float(an[0][7]))
        if decide:
            silent.append([v04.decide(v04.diagnostics(an[0], w, v04.TILT), v04.GATES)['bpm'] is None for w in rankers])
    out = dict(rate=np.array(rate, np.int16), z=np.array(z), free=np.array(free, bool), common=np.array(common))
    return dict(out, silent=np.array(silent, bool)) if decide else out


def fit_rows(kit, folder):
    """The author's own rows of FIT, usable ones only."""
    import data
    return [r for r in data.rows(folder) if r[5] is not None]


def cmd_rankers(a):
    kit = tools(a.source, None)
    made = kit[0].rankers(fit_rows(kit, a.held/'fit'))
    np.savez(a.mine/'rankers.npz', all=np.array([made[k] for k in KEYS]))
    stored = A.models(a.held)
    return {n: A.tensor_digest(made[frozenset(outer(n))]) == A.tensor_digest(stored[n]['ranker']) for n in A.MODELS}


def cmd_bank(a):
    kit = tools(a.source, a.old)
    adapter, _, _, new, old = kit
    rankers = np.load(a.mine/'rankers.npz')['all']
    what, _, tag = a.what.partition(':')
    (a.mine/'bank').mkdir(exist_ok=True)
    if what == 'smooth':
        out = evidence(kit, (adapter.training_noise(s) for s in range(int(tag), int(tag)+1000)), rankers)
    else:
        rows = fit_rows(kit, a.held/'fit')
        if what == 'real':
            out = evidence(kit, (r[5] for r in rows), rankers, decide=True)
            out.update(rank=np.array([r[0] for r in rows]), codec=np.array([r[1] for r in rows]), window=np.array([r[2] for r in rows]), label=np.array([r[3] for r in rows]), rival=np.array([r[4] for r in rows]))
        else:
            made = [draw(new, old, r, d, int(tag)) for r in rows for d in range(DRAWS)]
            parts = {k: evidence(kit, (m[k] for m in made), rankers) for k in ('noise', 'old', 'new')}
            out = {f'{k}_{f}': v for k, p in parts.items() for f, v in p.items()}
            out.update(truth=np.array([m['truth'] for m in made]), row=np.repeat(np.arange(len(rows)), DRAWS), draw=np.tile(np.arange(DRAWS), len(rows)))
    np.savez(a.mine/'bank'/f'{what}{tag}.npz', **out)
    return {a.what: {k: list(v.shape) for k, v in out.items() if k.endswith('rate')}}


def draw(new, old, r, d, tag):
    """One shuffled copy of a window, and the same copy with a pulse in either colour range."""
    key = [tag, r[0], A.CODECS.index(r[1]), r[2], d]
    noise, blue, truth = new.pair(r[5], np.random.default_rng(key))
    plain, green, same = old.pair(r[5], np.random.default_rng(key))
    if same != truth or not np.array_equal(plain, noise):
        raise ValueError('The two versions disagree about more than the colour')
    return dict(noise=noise, new=blue, old=green, truth=truth)


# ================================================================ the recipe, with every part that changed as a switch

class Bank:
    """Evidence of real windows, of shuffled copies with and without pulses, and of smoothed noise."""

    def __init__(self, folder, draws, smooth):
        read = lambda name: dict(np.load(folder/'bank'/f'{name}.npz'))
        self.real, self.draws, self.smooth = read('real'), read(f'draws{draws}'), read(f'smooth{smooth}')
        self.group = self.real['rank'] % 4


def table(bank, held_out, of_group, of_noise, recipe):
    """Training rows of one model in the author's order. `of_group`, `of_noise`: which ranker scores the rows of a group and the smoothed noise."""
    colour, cap, _ = recipe
    groups, rows = [g for g in range(4) if g not in held_out], []

    def add(kind, source, prefix, k, use, label, part, order):
        use = use & source[prefix+'free'][:, k] & (~np.array(cap) | (source[prefix+'common'] <= A.CAP))
        silent = source['silent'][:, k] if kind == 'real' else np.zeros(len(use), bool)
        rows.append((order[use], part[use], np.full(use.sum(), kind), label[use].astype(int), silent[use], source[prefix+'z'][use, k]))
    real, d = bank.real, bank.draws
    for g in groups:
        k = AT[of_group(g)]
        off = abs(real['rate'][:, k]-real['label'])
        order = np.arange(len(off))*10.
        add('real', real, '', k, (bank.group == g) & (real['rival'] <= .5) & ((off <= 5) | (off > 10)), off <= 5, bank.group, order)
        mine, part = bank.group[d['row']] == g, bank.group[d['row']]
        add('noise', d, 'noise_', k, mine, np.zeros(len(mine)), part, order[d['row']]+1+2*d['draw'])
        hit = abs(d[f'{colour}_rate'][:, k]-d['truth']) <= 5
        add('pulse', d, f'{colour}_', k, mine & hit, np.ones(len(mine)), part, order[d['row']]+2+2*d['draw'])
    n = len(bank.smooth['common'])
    add('smooth', bank.smooth, '', AT[of_noise], np.ones(n, bool), np.zeros(n), np.array(groups)[(np.arange(n)//2) % len(groups)], 1e7+np.arange(n))
    order = np.argsort(np.concatenate([r[0] for r in rows]), kind='stable')
    return {k: np.concatenate([r[i] for r in rows])[order] for i, k in enumerate(('order', 'part', 'kind', 'label', 'silent', 'z')) if i}


def tables(bank, name, recipe):
    """The table for the final head, and one for the inner heads of each calibration group."""
    out_ = outer(name)
    final = table(bank, out_, lambda g: frozenset((*out_, g)), frozenset(out_), recipe)
    groups = [g for g in range(4) if g not in out_]
    if not recipe[2]:
        return final, dict.fromkeys(groups, final)
    return final, {c: table(bank, out_, lambda g, c=c: frozenset((*out_, c)), frozenset((*out_, c)), recipe) for c in groups}


def fit_head(kit, t, keep, binary, seed):
    """The author's balanced batch, scaling and BloodTorch fit, with the seed as an argument."""
    import head
    rng, xs, ys = np.random.default_rng(seed), [], []
    for kind, label, n in MIX:
        pool = np.flatnonzero(keep & (t['kind'] == kind) & (t['label'] == label))
        if len(pool) < 5:
            pool = np.flatnonzero(keep & (t['label'] == label))
        xs.append(t['z'][np.resize(rng.permutation(pool), n)])
        ys.append(np.full(n, label))
    x = np.vstack(xs)
    model = dict(mean=x.mean(0), scale=np.maximum(x.std(0), 1e-6))
    params, _ = head.train(binary, kit[0].scaled(x, model), np.concatenate(ys), head.initial(seed))
    return dict(model, **params)


def score(z, model):
    """Score before any threshold."""
    return A.margin(z, dict(model, level=0.))


def pools(t, inner, group):
    """Scores of the false inputs of one calibration group under a head that never saw the group."""
    use = (t['part'] == group) & (t['label'] == 0)
    s = score(t['z'][use], inner)
    kind, silent = t['kind'][use], t['silent'][use]
    return dict(real=s[(kind == 'real') & silent], noise=s[kind == 'noise'], smooth=s[kind == 'smooth'])


def threshold(kit, parts):
    """The locked rule: the highest of three extrapolated levels."""
    joined = {k: np.concatenate([p[k] for p in parts]) for k in SHARES}
    levels = {k: kit[0].tail_level(v, SHARES[k], BUDGETS[k]) for k, v in joined.items()}
    level = max(levels.values())
    return (level if np.isfinite(level) and level > -5e8 else 0.), levels, joined


def fit_model(kit, bank, name, recipe, binary, seed):
    final, inner = tables(bank, name, recipe)
    heads = {c: fit_head(kit, t, t['part'] != c, binary, seed) for c, t in inner.items()}
    level, levels, joined = threshold(kit, [pools(t, heads[c], c) for c, t in inner.items()])
    return dict(final=fit_head(kit, final, np.ones(len(final['part']), bool), binary, seed), inner=heads, level=level, levels=levels, tops={k: float(v.max()) if len(v) else None for k, v in joined.items()},
                sizes={k: len(v) for k, v in joined.items()})


def save(path, made):
    """Diagnostic heads. They stay in the scratch folder and are deleted with it."""
    flat = {f'{n}/{part}/{k}': v for n, m in made.items() for part, h in (('final', m['final']), *((str(c), h) for c, h in m['inner'].items())) for k, v in h.items()}
    path.parent.mkdir(exist_ok=True)
    np.savez(path, note=json.dumps({n: {k: m[k] for k in ('level', 'levels', 'tops', 'sizes')} for n, m in made.items()}), **flat)


def restore(path):
    with np.load(path) as f:
        note, out = json.loads(str(f['note'])), {}
        for n, m in note.items():
            out[n] = dict(m, inner={})
        for k in f.files:
            if k != 'note':
                n, part, field = k.split('/')
                spot = out[n].setdefault('final', {}) if part == 'final' else out[n]['inner'].setdefault(int(part), {})
                spot[field] = f[k]
    return out


def cmd_fit(a):
    kit = tools(a.source, None)
    recipe = next(r for r in RECIPES if code_of(r) == a.recipe)
    for n in map(int, a.runs.split(',')):
        seeds = fresh(n)
        bank = Bank(a.mine, seeds['draws'], seeds['smooth'])
        save(a.mine/'heads'/f'{a.recipe}-{n}.npz', {m: fit_model(kit, bank, m, recipe, a.binary, seeds['head']) for m in A.MODELS})
    return {a.recipe: a.runs}


def cmd_swap(a):
    """Every mixture: three parts of the recipe, the smoothed noise and the head's seed, each from v0.12 or from v0.15."""
    kit = tools(a.source, None)
    todo = [(r, s, h) for r in RECIPES for s in ('v12', 'v15') for h in ('v12', 'v15')]
    for r, s, h in A.portion(todo, a.part):
        bank = Bank(a.mine, 1212, LOCKED[s]['smooth'])
        save(a.mine/'heads'/f'swap-{code_of(r)}-{s}-{h}.npz', {m: fit_model(kit, bank, m, r, a.binary, LOCKED[h]['head']) for m in A.MODELS})
    return dict(part=a.part)


def cmd_redraw(a):
    """v0.12's recipe with its own seeds, one kind of seed replaced at a time. `pools`: the heads stay as they are, only the false inputs behind the thresholds are new."""
    kit, bank0 = tools(a.source, None), Bank(a.mine, 1212, LOCKED['v12']['smooth'])
    first = restore(a.mine/'heads'/f'swap-{code_of(OLD)}-v12-v12.npz')
    todo = [(kind, n) for kind in ('pools', 'head', 'smooth', 'draws') for n in range(a.each)]
    for kind, n in A.portion(todo, a.part):
        seeds = dict(LOCKED['v12'], **({} if kind == 'pools' else {kind: fresh(n)[kind]}))
        if kind == 'pools':
            other = Bank(a.mine, fresh(n)['draws'], fresh(n)['smooth'])
            made = {}
            for m in A.MODELS:
                _, inner = tables(other, m, OLD)
                level, levels, joined = threshold(kit, [pools(t, first[m]['inner'][c], c) for c, t in inner.items()])
                made[m] = dict(first[m], level=level, levels=levels, tops={k: float(v.max()) if len(v) else None for k, v in joined.items()}, sizes={k: len(v) for k, v in joined.items()})
        else:
            bank = bank0 if kind == 'head' else Bank(a.mine, seeds['draws'], seeds['smooth'])
            made = {m: fit_model(kit, bank, m, OLD, a.binary, seeds['head']) for m in A.MODELS}
        save(a.mine/'heads'/f'redraw-{kind}-{n}.npz', made)
    return dict(part=a.part)


# ================================================================ the one replay of v0.12

def cmd_replay(a):
    """The locked trainer, unchanged, in its own clean clone. The result is kept only if every checkpoint has the published digest."""
    if A.digest(a.binary) != 'f22ca91cae7c68a70603a99d9bdb13c89c4ac45464547b6596ec3e9c9e108bc5' or subprocess.check_output(['git', '-C', str(a.old), 'rev-parse', 'HEAD'], text=True).strip() != '2360bab700d32653f52ffe4b2465d8ab124d9c24':
        raise SystemExit('Not the locked trainer')
    if a.out.exists():
        raise SystemExit('One replay only')
    text = (a.old/'v12/adapter.py').read_text()
    lock, ratchet = (text.split(f'{k} = \'')[1].split("'")[0] for k in ('\nLOCK', '\nRATCHET'))
    a.out.mkdir(parents=True)
    env = dict(os.environ, V12_FIT_ROOT=str(a.held/'fit'), V12_BINARY=str(a.binary.resolve()), RATCHET_LOCK=ratchet, RATCHET_WORK=str(a.out), PYTHONPATH=':'.join(str(a.old/d) for d in ('pulse', 'v07', 'v12')))
    subprocess.run([sys.executable, 'v12/adapter.py', 'train', '--work', str(a.out), '--lock', lock, '--consent'], cwd=a.old, env=env, check=True, stdout=subprocess.DEVNULL)
    want = json.loads(A.published(a.repo, 'v12/evidence/v0.12.json'))['freeze']['folds']
    same = {n: A.digest(a.out/'checkpoints'/f'{n}.npz') == want[n]['checkpoint_sha256'] for n in A.MODELS}
    notes, published = A.load(a.out/'fit.json'), json.loads(A.published(a.repo, 'v12/evidence/results.json'))['fits']
    equal = {n: all(notes[n][k] == published[n][k] for k in published[n]) for n in A.MODELS}
    if not all(same.values()):
        shutil.rmtree(a.out)
    return dict(digests_equal_published=same, fold_records_equal_published=equal, kept=all(same.values()))


# ================================================================ D1 to D5

class Bench:
    """What a set of heads and thresholds does: on FIT, on the negatives, under the author's lamps."""

    def __init__(self, folder, stored):
        real, mine = dict(np.load(folder/'bank/real.npz')), A.load(folder/'score.json')
        k = np.array([AT[frozenset((r % 4,))] for r in real['rank'].tolist()])
        row = np.arange(len(k))
        self.fold = np.array([f'fold{r % 4}' for r in real['rank'].tolist()])
        self.rate, self.z, self.free, self.silent = (real[f][row, k] for f in ('rate', 'z', 'free', 'silent'))
        self.common, self.label, self.person, self.codec = (real[f] for f in ('common', 'label', 'rank', 'codec'))
        said = {(r['participant'], r['codec'], r['window']): r for r in mine['windows'] if r['usable']}
        rows = [said[key] for key in zip(real['rank'].tolist(), real['codec'].tolist(), real['window'].tolist())]
        if any((r['rate'], r['free'], r['v04'] is None) != (int(q), bool(f), bool(s)) for r, q, f, s in zip(rows, self.rate, self.free, self.silent)):
            raise SystemExit('The bank and the second implementation disagree')
        self.v04 = np.array([-1 if r['v04'] is None else r['v04'] for r in rows])
        s = np.array([r['s'] for r in rows])
        self.walled, self.lost = A.RULES['both'](s)[:, 1], A.RULES['both'](s)[:, 0] & (self.v04 >= 0)
        off = abs(self.rate-self.label)
        self.right, self.wrong = self.silent & self.free & (off <= 5), self.silent & self.free & (off > 5)
        self.negatives = {n: A.table_of(v, None if n == 'paired' else 'full') for n, v in mine['suites'].items()}
        self.kinds = {n: np.array([q.get('kind', '') for q in v]) for n, v in mine['suites'].items()}
        self.cells = A.all_cells(folder)

    def on_fit(self, margin):
        """Counts of releases for margins of the 518 windows."""
        up = margin >= 0
        capped = up & (self.common <= A.CAP)
        out = dict(right=A.count(up & self.right), wrong=A.count(up & self.wrong), right_cap=A.count(capped & self.right), wrong_cap=A.count(capped & self.wrong),
                   right_all=A.count(capped & self.right & ~self.walled), wrong_all=A.count(capped & self.wrong & ~self.walled))
        return dict(out, net=out['right_all']-A.count(self.lost & A.right(self.v04, self.label)))

    def margins(self, z, names, models):
        out = np.empty(len(z))
        for n in set(names.tolist()):
            out[names == n] = models(n, z[names == n])
        return out

    def everywhere(self, models, lamps=True):
        """`models(name, z)` gives margins. Releases on FIT, negatives read by the head, and total bad readings under the author's lamps with the wall behind everything."""
        out = self.on_fit(self.margins(self.z, self.fold, models))
        read = 0
        for n, t in self.negatives.items():
            m = self.margins(t['z'], t['model'], models)
            read += A.count((m >= 0) & (t['free'] == 1) & (t['common'] <= A.CAP) & ~np.isin(self.kinds[n], A.POSITIVE))
        out['negatives'] = read
        if lamps:
            for group in ('LP moderate', 'LS moderate', 'LP weak'):
                for cell, r in self.cells[group].items():
                    m = self.margins(r['z'], r['model'], models)
                    gone = A.RULES['both'](r['s'])
                    head = np.where((r['free'] == 1) & (r['common'] <= A.CAP) & (m >= 0) & ~gone[:, 1], r['rate'], -1)
                    both = np.where(r['v04'] >= 0, np.where(gone[:, 0], -1, r['v04']), head)
                    out.setdefault(group, {})[cell] = A.percent(A.count(A.wrong(both, r['truth'])), len(m))
        return out


def spread(values):
    v = np.asarray(values, float)
    cut = lambda q: round(float(np.percentile(v, q)), 2)
    return dict(runs=len(v), mean=round(float(v.mean()), 2), sd=round(float(v.std(ddof=1)), 2) if len(v) > 1 else None, min=cut(0), p10=cut(10), median=cut(50), p90=cut(90), max=cut(100))


def lamp_gates(cells):
    """The author's limits for moderate lamps, and for weak ones on recordings."""
    lp, ls, weak = (cells[g] for g in ('LP moderate', 'LS moderate', 'LP weak'))
    top = lambda g, share, colours=A.SEVEN: max(g[f'{share} {c}'] for c in colours)
    lit = ('share_12', 'share_25', 'share_50')
    return dict(LP_mod=top(lp, 'share_06') <= 8 and all(top(lp, s) <= 5 for s in lit), LS_mod=top(ls, 'share_06') <= 4 and all(top(ls, s) <= 1 for s in lit),
                LP_weak=all(top(weak, s, A.TINTED) <= cut for s, cut in zip(lit, (25, 18, 15))))


def needed(folder, runs, models, bench, skip=()):
    """The threshold each fold would need for the locked budgets, counted on fresh false inputs instead of extrapolated.

    The rule allows budget/share false releases in its own pool: 1/30 of one among 1,000 smoothed windows, 0.27 of one among the copies of the three training groups.
    Smoothed noise comes from every run except `skip`, copies are those of the people a fold has never seen.
    """
    out = {}
    for fold in A.FOLDS:
        k, g = AT[frozenset(outer(fold))], outer(fold)[0]
        high = dict(noise=[], smooth=[])
        seen = dict(noise=0, smooth=0)
        for n in runs:
            if n in skip:
                continue
            for kind, (z, ok, total) in BANKS[n][fold].items():
                high[kind].append(models(fold, z)[ok] if len(z) else np.zeros(0))
                seen[kind] += total
        copies = 3*sum(int(f % 4 != g) for f in bench.person)
        allowed = dict(smooth=BUDGETS['smooth']/SHARES['smooth']*seen['smooth']/1000, noise=BUDGETS['noise']/SHARES['noise']*seen['noise']/copies)
        cut = {}
        for kind, v in high.items():
            v = np.sort(np.concatenate(v))[::-1]
            cut[kind] = float(np.interp(allowed[kind], np.arange(len(v)), v))          # so many false releases stay above it
        out[fold] = dict(cut, level=max(cut.values()))
    return out


BANKS = {}


def load_banks(folder, runs, cap):
    """Per run and fold: values of the false inputs that a final head may be shown, and which of them it may decide."""
    group = np.load(folder/'bank/real.npz')['rank'] % 4
    for n in runs:
        s = fresh(n)
        d, m = np.load(folder/'bank'/f'draws{s["draws"]}.npz'), np.load(folder/'bank'/f'smooth{s["smooth"]}.npz')
        part, dz, df, dc = group[d['row']], d['noise_z'], d['noise_free'], d['noise_common']
        mz, mf, mc = m['z'], m['free'], m['common']
        BANKS[n] = {}
        for fold in A.FOLDS:
            k, g = AT[frozenset(outer(fold))], outer(fold)[0]
            a, b = (part == g) & df[:, k] & (dc <= cap), mf[:, k] & (mc <= cap)
            BANKS[n][fold] = dict(noise=(dz[a, k], np.ones(a.sum(), bool), int((part == g).sum())), smooth=(mz[b, k], np.ones(b.sum(), bool), len(mc)))


def together(made, kit, folder, runs, recipe, rule):
    """Ten heads as one. `mean`: each keeps its own locked threshold, the margins are averaged. `ranks`: scores are averaged, and the threshold is the highest score that any
    false input of the ten pools reaches under the ten inner heads that never saw its group. No extrapolation, no fitted tail."""
    if rule == 'mean':
        return lambda n, z: np.mean([score(z, m[n]['final'])-m[n]['level'] for m in made], 0)
    level = {}
    for name in A.MODELS:
        top = -np.inf
        for run in runs:
            s = fresh(run)
            _, inner = tables(Bank(folder, s['draws'], s['smooth']), name, recipe)
            for c, t in inner.items():
                use = (t['part'] == c) & (t['label'] == 0) & ((t['kind'] != 'real') | t['silent'])
                top = max(top, float(np.mean([score(t['z'][use], m[name]['inner'][c]) for m in made], 0).max()))
        level[name] = top
    return lambda n, z: np.mean([score(z, m[n]['final']) for m in made], 0)-level[n]


def cmd_steady(a):
    """D5 for one recipe and one block of ten runs."""
    kit, bench = tools(a.source, None), Bench(a.mine, None)
    recipe = next(r for r in RECIPES if code_of(r) == a.recipe)
    k, _ = map(int, a.part.split('/'))
    runs = range(10*(k-1), 10*k)
    made = [restore(a.mine/'heads'/f'{a.recipe}-{n}.npz') for n in runs]
    out = {rule: bench.everywhere(together(made, kit, a.mine, runs, recipe, rule)) for rule in ('mean', 'ranks')}
    # the same margins kept per window, for the resampling of people
    for rule in out:
        m = bench.margins(bench.z, bench.fold, together(made, kit, a.mine, runs, recipe, rule))
        out[rule]['released'] = ((m >= 0) & (bench.common <= A.CAP) & bench.silent & bench.free & ~bench.walled).tolist()
    (a.mine/'steady').mkdir(exist_ok=True)
    (a.mine/'steady'/f'{a.recipe}-{k}.json').write_text(json.dumps(out, default=lambda v: v.item()))
    return {a.recipe: {rule: {q: v[q] for q in ('right_all', 'wrong_all', 'net', 'negatives')} for rule, v in out.items()}}


def cmd_single(a):
    """D2: one recipe, its share of the 60 runs, each head with its own locked threshold and with the one it needed."""
    bench, runs = Bench(a.mine, None), range(RUNS)
    recipe = next(r for r in RECIPES if code_of(r) == a.recipe)
    load_banks(a.mine, runs, A.CAP if recipe[1] else 9.)
    out = {}
    for n in A.portion(list(runs), a.part):
        m = restore(a.mine/'heads'/f'{a.recipe}-{n}.npz')
        plain = lambda name, z: score(z, m[name]['final'])
        cut = needed(a.mine, runs, plain, bench, skip=(n,))
        out[n] = dict(bench.everywhere(lambda name, z: plain(name, z)-m[name]['level']), level={k: v['level'] for k, v in m.items()}, levels={k: v['levels'] for k, v in m.items()}, tops={k: v['tops'] for k, v in m.items()},
                      needed={f: v['level'] for f, v in cut.items()}, at_needed=bench.on_fit(bench.margins(bench.z, bench.fold, lambda name, z: plain(name, z)-cut[name]['level'])))
    (a.mine/'single').mkdir(exist_ok=True)
    (a.mine/'single'/f'{a.recipe}-{a.part.replace("/", "of")}.json').write_text(json.dumps(out, default=lambda v: v.item()))
    return {a.recipe: len(out)}


def singles(folder, code):
    out = {}
    for p in sorted((folder/'single').glob(f'{code}-*.json')):
        out.update(json.loads(p.read_text()))
    return [out[str(n)] for n in range(RUNS)]


def chance_to_pass(bench, released, people, draws=20000):
    """How often a trial on other people would pass the ratchet's yield gates, if they were like these: a gain, no encode loses a reading or a right one, no more large errors."""
    rng, names = A.stream('power', people), np.unique(bench.person)
    lost, new = bench.lost, np.asarray(released, bool)
    near, far = lambda v: abs(v-bench.label) <= 5, lambda v: abs(v-bench.label) > 10
    delta = np.zeros((len(names), 3, 3))                                   # person, encode, change in readings, right ones, large errors
    for i, p in enumerate(names):
        for j, c in enumerate(A.CODECS):
            use = (bench.person == p) & (bench.codec == c)
            delta[i, j] = [(use & new).sum()-(use & lost).sum(), (use & new & near(bench.rate)).sum()-(use & lost & near(bench.v04)).sum(), (use & new & far(bench.rate)).sum()-(use & lost & far(bench.v04)).sum()]
    everyone = np.concatenate([delta, np.zeros((len(A.FIT)-len(names), 3, 3))])          # people without a usable window
    total = everyone[rng.integers(0, len(everyone), (draws, people))].sum(1)
    ok = (total[:, :, 1].sum(1) > 0) & (total[:, :, :2] >= 0).all((1, 2)) & (total[:, :, 2] <= 0).all(1)
    return round(100*float(ok.mean()), 1)


def cmd_judge(a):
    """All of part D in numbers over runs, never over one person."""
    kit, bench = tools(a.source, None), Bench(a.mine, None)
    old, same = A.replayed(a.v12, a.repo)
    stored = A.models(a.held)
    level = lambda m: {n: round(float(v['level']), 4) for n, v in m.items()}
    heads = {'v0.12, replayed': old, 'v0.15, held': stored}
    fits = {'v0.12, replayed': {n: f['level'] for n, f in json.loads(A.published(a.repo, 'v12/evidence/results.json'))['fits'].items()}, 'v0.15, held': {n: f['level'] for n, f in A.load(A.work(a.held)/'fit.json').items()}}
    out = dict(replay=same, stored={n: dict(bench.everywhere(lambda name, z, m=m: A.margin(z, m[name])), level=level(m)) for n, m in heads.items()})

    # The two recipes, rebuilt with their own seeds
    mixed = {}
    for r in RECIPES:
        for s in ('v12', 'v15'):
            for h in ('v12', 'v15'):
                m = restore(a.mine/'heads'/f'swap-{code_of(r)}-{s}-{h}.npz')
                mixed[(*r, s, h)] = dict(bench.on_fit(bench.margins(bench.z, bench.fold, lambda name, z: score(z, m[name]['final'])-m[name]['level'])), level=level(m), levels={n: {k: round(v, 4) for k, v in q['levels'].items()} for n, q in m.items()})
    ends = {'v0.12, replayed': (*OLD, 'v12', 'v12'), 'v0.15, held': (*NEW, 'v15', 'v15')}
    out['engine'] = {n: dict(levels_equal_published=all(abs(mixed[k]['level'][m]-fits[n][m]) < 2e-4 for m in A.MODELS), same_releases=all(mixed[k][q] == out['stored'][n][q] for q in ('right', 'wrong', 'right_cap', 'right_all'))) for n, k in ends.items()}
    brief = lambda v: dict(levels=[v['level'][f] for f in A.FOLDS], right=v['right'], right_cap=v['right_cap'], right_all=v['right_all'], wrong_all=v['wrong_all'])
    parts = ('colours', 'cap', 'nested', 'smooth seeds', 'head seed')
    first, last = ends['v0.12, replayed'], ends['v0.15, held']
    change = lambda k, i, end: tuple(end[j] if j == i else v for j, v in enumerate(k))
    out['D1'] = {'v0.12': brief(mixed[first]), 'v0.15': brief(mixed[last]), **{f'v0.12 with v0.15\'s {p}': brief(mixed[change(first, i, last)]) for i, p in enumerate(parts)}, **{f'v0.15 with v0.12\'s {p}': brief(mixed[change(last, i, first)]) for i, p in enumerate(parts)}}
    fold_mean = lambda v: float(np.mean([v['level'][f] for f in A.FOLDS]))
    out['D1']['mean effect over the 32 mixtures'] = {p: {q: round(float(np.mean([f(mixed[k]) for k in mixed if k[i] == last[i]])-np.mean([f(mixed[k]) for k in mixed if k[i] == first[i]])), 2)
                                                         for q, f in (('level', fold_mean), ('right', lambda v: v['right']), ('right_cap', lambda v: v['right_cap']))} for i, p in enumerate(parts)}
    out['D1']['mixtures with no release'] = dict(before_the_cap=sum(v['right'] == 0 for v in mixed.values()), after_it=sum(v['right_cap'] == 0 for v in mixed.values()), mixtures=len(mixed))

    # D2: sixty fresh sets of seeds
    single = {r: singles(a.mine, code_of(r)) for r in RECIPES}
    seen = lambda v, q: [x[q] for x in v]
    out['D2'] = {}
    for r, v in single.items():
        gates = [lamp_gates(x) for x in v]
        out['D2'][name_of(r)] = dict(**{q: spread(seen(v, q)) for q in ('right', 'right_cap', 'right_all', 'net')}, wrong_all=spread(seen(v, 'wrong_all')), runs_without_a_right_release=sum(x['right'] == 0 for x in v), runs_with_net_4_or_more=sum(x['net'] >= 4 for x in v),
                                     negatives_read=spread(seen(v, 'negatives')), runs_that_read_no_negative=sum(x['negatives'] == 0 for x in v), fold_level=spread([x['level'][f] for x in v for f in A.FOLDS]),
                                     by_fold={f: spread([x['level'][f] for x in v]) for f in A.FOLDS}, set_by=dict(Counter(max(x['levels'][f], key=x['levels'][f].get) for x in v for f in A.FOLDS)),
                                     runs_that_pass_the_lamp_limits={g: sum(q[g] for q in gates) for g in gates[0]})
    pair = [x['right']-y['right'] for x, y in zip(single[OLD], single[NEW])]
    capped = [x['right_cap']-y['right_cap'] for x, y in zip(single[OLD], single[NEW])]
    levels = [fold_mean(y)-fold_mean(x) for x, y in zip(single[OLD], single[NEW])]
    out['D2']['v0.12 minus v0.15, same seeds'] = dict(right=spread(pair), right_cap=spread(capped), v015_level_minus_v012=spread(levels), runs_where_v012_releases_more=sum(p > 0 for p in pair), runs_where_v015_releases_more=sum(p < 0 for p in pair))
    grid = lambda f: np.array([[f(x) for x in single[r]] for r in RECIPES])
    out['D2']['effect of one part, mean over the others'] = {p: {q: dict(mean=round(float(d.mean()), 2), runs_in_that_direction=int(max((d > 0).sum(), (d < 0).sum())), runs=len(d)) for q, d in ((q, np.mean([g[RECIPES.index(tuple(NEW[j] if j == i else v for j, v in enumerate(r)))]-g[RECIPES.index(r)]
                                                              for r in RECIPES if r[i] == OLD[i]], 0)) for q, g in (('level', grid(fold_mean)), ('right', grid(lambda x: x['right'])), ('right_cap', grid(lambda x: x['right_cap']))))} for i, p in enumerate(parts[:3])}
    published_ = [out['stored'][n]['right'] for n in ends]
    place = lambda value, v: dict(value=value, runs_below=int(np.sum(np.array(v) < value)), runs_equal=int(np.sum(np.array(v) == value)), runs=len(v))
    out['D2']['where the published runs lie'] = {'v0.12: right releases': place(published_[0], seen(single[OLD], 'right')), 'v0.15: right releases': place(published_[1], seen(single[NEW], 'right')),
                                                 **{f'{n}: {f}': place(fits[k][f], [x['level'][f] for x in single[r]]) for n, k, r in (('v0.12', 'v0.12, replayed', OLD), ('v0.15', 'v0.15, held', NEW)) for f in A.FOLDS}}

    # D3: which seeds make the noise
    out['D3'] = {}
    for kind in ('pools', 'head', 'smooth', 'draws'):
        v = []
        for n in range(a.each):
            m = restore(a.mine/'heads'/f'redraw-{kind}-{n}.npz')
            v.append(dict(bench.on_fit(bench.margins(bench.z, bench.fold, lambda name, z: score(z, m[name]['final'])-m[name]['level'])), level=level(m)))
        out['D3'][kind] = dict(right=spread(seen(v, 'right')), level_sd_within_a_fold=round(float(np.sqrt(np.mean([np.var([x['level'][f] for x in v], ddof=1) for f in A.FOLDS]))), 2), runs_with_12_or_more=sum(x['right'] >= 12 for x in v), runs_without_any=sum(x['right'] == 0 for x in v))

    # D4: what the thresholds should have been
    out['D4'] = {}
    for n, m in heads.items():
        cap = A.CAP if n.startswith('v0.15') else 9.
        BANKS.clear()
        load_banks(a.mine, range(RUNS), cap)
        plain = lambda name, z, m=m: A.margin(z, m[name])+float(m[name]['level'])
        cut = needed(a.mine, range(RUNS), plain, bench)
        out['D4'][n] = dict(stored=[round(float(m[f]['level']), 2) for f in A.FOLDS], needed={f: {k: round(v, 2) for k, v in cut[f].items()} for f in A.FOLDS},
                            releases_as_stored=bench.on_fit(bench.margins(bench.z, bench.fold, lambda name, z: A.margin(z, m[name]))), releases_at_needed=bench.on_fit(bench.margins(bench.z, bench.fold, lambda name, z: plain(name, z)-cut[name]['level'])))
    for r in (OLD, NEW):
        miss = [x['level'][f]-x['needed'][f] for x in single[r] for f in A.FOLDS]
        out['D4'][f'60 runs, {name_of(r)}'] = dict(rule_minus_needed=spread(miss), folds_set_too_low=sum(v < 0 for v in miss), folds=len(miss), needed_level=spread([x['needed'][f] for x in single[r] for f in A.FOLDS]),
                                                  needed_sd_within_a_fold=round(float(np.sqrt(np.mean([np.var([x['needed'][f] for x in single[r]], ddof=1) for f in A.FOLDS]))), 2),
                                                  rule_sd_within_a_fold=round(float(np.sqrt(np.mean([np.var([x['level'][f] for x in single[r]], ddof=1) for f in A.FOLDS]))), 2),
                                                  right_at_needed=spread([x['at_needed']['right'] for x in single[r]]), right_cap_at_needed=spread([x['at_needed']['right_cap'] for x in single[r]]), net_at_needed=spread([x['at_needed']['net'] for x in single[r]]))

    # D5: steadier rules
    blocks = {r: [json.loads((a.mine/'steady'/f'{code_of(r)}-{k}.json').read_text()) for k in range(1, RUNS//10+1)] for r in RECIPES}
    out['D5'] = {}
    for r, v in blocks.items():
        out['D5'][name_of(r)] = {'one head': dict(right_all=spread(seen(single[r], 'right_all')), net=spread(seen(single[r], 'net')), wrong_all=max(seen(single[r], 'wrong_all')), negatives=spread(seen(single[r], 'negatives')))}
        for rule in ('mean', 'ranks'):
            x = [b[rule] for b in v]
            gates = [lamp_gates(q) for q in x]
            out['D5'][name_of(r)][f'ten heads, {rule}'] = dict(right_all=spread(seen(x, 'right_all')), net=spread(seen(x, 'net')), wrong_all=max(seen(x, 'wrong_all')), negatives=spread(seen(x, 'negatives')), blocks_that_pass_the_lamp_limits={g: sum(q[g] for q in gates) for g in gates[0]},
                                                               always_released=int(np.all([q['released'] for q in x], 0).sum()), ever_released=int(np.any([q['released'] for q in x], 0).sum()))

    # Z3: would a trial on people like these pass?
    m12 = bench.margins(bench.z, bench.fold, lambda name, z: A.margin(z, old[name]))
    active = (m12 >= 0) & (bench.common <= A.CAP) & bench.silent & bench.free & ~bench.walled
    main = blocks[NEW]
    out['power'] = {'v0.12\'s head, cap, wall': {str(n): chance_to_pass(bench, active, n) for n in (28, 56, 112, 224)},
                    'ten heads, ranks, v0.15\'s recipe': {str(n): round(float(np.mean([chance_to_pass(bench, b['ranks']['released'], n) for b in main])), 1) for n in (28, 56, 112, 224)}}

    v12, v15 = seen(single[OLD], 'right'), seen(single[NEW], 'right')
    ranks = [b['ranks'] for b in main]
    lit = [lamp_gates(q) for q in ranks]
    better = sum(p > 0 for p in pair)
    out['rules'] = dict(
        P1=dict(lucky=float(np.mean(np.array(v12) < published_[0])) >= .9, runs_below_12=int(np.sum(np.array(v12) < published_[0])), runs=RUNS),
        P2=dict(holds=float(np.mean(np.array(v12) <= 1)) >= .1, runs_with_at_most_one=int(np.sum(np.array(v12) <= 1)), v015_runs_with_at_most_one=int(np.sum(np.array(v15) <= 1))),
        P3=dict(holds=float(np.median(pair)) >= 3 and better >= .8*RUNS, median_difference=float(np.median(pair)), runs_where_v012_releases_more=better),
        Z1=dict(holds=float(np.std(seen(ranks, 'right_all'), ddof=1)) <= 2 and min(seen(ranks, 'net')) >= 4 and max(seen(ranks, 'wrong_all')) == 0 and sum(q['negatives'] for q in ranks) <= .2*len(ranks),
                sd=round(float(np.std(seen(ranks, 'right_all'), ddof=1)), 2), net=[min(seen(ranks, 'net')), max(seen(ranks, 'net'))], wrong=max(seen(ranks, 'wrong_all')), negatives=sum(q['negatives'] for q in ranks), blocks=len(ranks)),
        Z2=dict(holds=all(all(q.values()) for q in lit), blocks={g: sum(q[g] for q in lit) for g in lit[0]}),
        Z3=dict(holds=out['power']['v0.12\'s head, cap, wall']['28'] >= 80, percent=out['power']['v0.12\'s head, cap, wall']['28']))
    return out


# ================================================================ tests on invented data

class Selftest(unittest.TestCase):
    source = old = binary = None

    @classmethod
    def setUpClass(cls):
        cls.kit = tools(cls.source, cls.old)
        adapter = cls.kit[0]
        ranks = [r for g in range(4) for r in range(1000+g, 1000+g+12, 4)]
        cls.rows = sorted((row for r in ranks for row in A.invented(r, 0, 2) if row[5] is not None), key=lambda r: r[0])
        cls.weights = adapter.rankers(cls.rows)
        cls.rankers = [cls.weights[k] for k in KEYS]
        cls.folder = Path(tempfile.mkdtemp())
        (cls.folder/'bank').mkdir()
        real = evidence(cls.kit, (r[5] for r in cls.rows), cls.rankers, decide=True)
        real.update(rank=np.array([r[0] for r in cls.rows]), label=np.array([r[3] for r in cls.rows]), rival=np.array([r[4] for r in cls.rows]))
        np.savez(cls.folder/'bank/real.npz', **real)
        made = [draw(cls.kit[3], cls.kit[4], r, d, 1212) for r in cls.rows for d in range(DRAWS)]
        out = {f'{k}_{f}': v for k in ('noise', 'old', 'new') for f, v in evidence(cls.kit, (m[k] for m in made), cls.rankers).items()}
        np.savez(cls.folder/'bank/draws1212.npz', truth=np.array([m['truth'] for m in made]), row=np.repeat(np.arange(len(cls.rows)), DRAWS), draw=np.tile(np.arange(DRAWS), len(cls.rows)), **out)
        for start in (1200000, 1500000):
            np.savez(cls.folder/f'bank/smooth{start}.npz', **evidence(cls.kit, (adapter.training_noise(s) for s in range(start, start+160)), cls.rankers))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder)

    def same(self, mine, theirs):
        for k, other in (('part', 'part'), ('kind', 'kind'), ('label', 'label'), ('z', 'z')):
            if k == 'z':
                np.testing.assert_allclose(mine[k], theirs[other], rtol=0, atol=1e-12)
            else:
                self.assertEqual(mine[k].tolist(), theirs[other].tolist())
        real = mine['kind'] == 'real'
        self.assertEqual(mine['silent'][real].tolist(), theirs['withheld'][real].tolist())

    def author15(self):
        """The locked tables of v0.15, on the same people and with the cap in place."""
        adapter, features = self.kit[:2]
        features.COMMON_MAX, adapter.SMOOTH, adapter.measured = A.CAP, range(1500000, 1500160), lambda tasks: map(adapter.measure, tasks)
        try:
            return adapter.table(self.rows, self.weights)
        finally:
            features.COMMON_MAX = 9.

    def test_v015_comes_back(self):
        """Tables, thresholds and heads of the locked v0.15 code, from the switches."""
        theirs, bank = self.author15(), Bank(self.folder, 1212, 1500000)
        for name in ('fold0', 'full'):
            final, inner = tables(bank, name, NEW)
            self.same(final, theirs[name]['outer'])
            for c, t in inner.items():
                self.same(t, theirs[name]['inner'][c])
        model, note = self.kit[0].fit_release(theirs['fold1'], self.binary)
        mine = fit_model(self.kit, bank, 'fold1', NEW, self.binary, 1515)
        self.assertAlmostEqual(mine['level'], float(model['level']), places=3)
        self.assertEqual(mine['sizes'], note['calibration'])
        for k in 'wbvuc':
            np.testing.assert_allclose(mine['final'][k], model[k], atol=2e-4)

    def test_v012_comes_back(self):
        """The same against the locked v0.12 code, run in its own process."""
        path = self.folder/'v12.npz'
        np.savez(path, **{f'x{i}': r[5] for i, r in enumerate(self.rows)}, note=json.dumps([[r[0], r[1], r[2], r[3], r[4]] for r in self.rows]))
        program = '''
import sys, json, numpy as np
sys.path[:0] = [sys.argv[1]+'/'+d for d in ('v12', 'pulse', 'v07')]
import adapter
f = np.load(sys.argv[2])
rows = [(*n, f[f'x{i}'], []) for i, n in enumerate(json.loads(str(f['note'])))]
adapter.SMOOTH, adapter.measured = range(1200000, 1200160), lambda tasks: map(adapter.measure, tasks)
t = adapter.table(rows, adapter.rankers(rows))
out = {f'{n}/{k}': v for n in ('fold2', 'full') for k, v in t[n].items()}
model, note = adapter.fit_release(t['fold2'], sys.argv[3])
np.savez(sys.argv[4], **out, **{f'model/{k}': v for k, v in model.items()}, note=json.dumps(note['calibration']))
'''
        subprocess.run([sys.executable, '-c', program, str(self.old), str(path), str(self.binary), str(self.folder/'out.npz')], check=True)
        with np.load(self.folder/'out.npz') as f:
            theirs, bank = {k: f[k] for k in f.files}, Bank(self.folder, 1212, 1200000)
        for name in ('fold2', 'full'):
            final, inner = tables(bank, name, OLD)
            self.same(final, {k: theirs[f'{name}/{k}'] for k in ('part', 'kind', 'label', 'z', 'withheld')})
            self.assertTrue(all(t is final for t in inner.values()))
        mine = fit_model(self.kit, bank, 'fold2', OLD, self.binary, 1212)
        self.assertAlmostEqual(mine['level'], float(theirs['model/level']), places=3)
        self.assertEqual(mine['sizes'], json.loads(str(theirs['note'])))
        for k in 'wbvuc':
            np.testing.assert_allclose(mine['final'][k], theirs[f'model/{k}'], atol=2e-4)

    def test_every_switch_does_something(self):
        bank, seen = Bank(self.folder, 1212, 1500000), set()
        for r in RECIPES:
            final, inner = tables(bank, 'fold3', r)
            seen.add((round(float(final['z'].sum()), 6), round(sum(float(t['z'].sum()) for t in inner.values()), 6)))
        self.assertEqual(len(seen), len(RECIPES))

    def test_heads_survive_the_disk_and_the_rules_are_right(self):
        bank = Bank(self.folder, 1212, 1500000)
        made = {'fold1': fit_model(self.kit, bank, 'fold1', NEW, self.binary, 7)}
        save(self.folder/'heads/a.npz', made)
        back = restore(self.folder/'heads/a.npz')['fold1']
        self.assertEqual(back['level'], made['fold1']['level'])
        z = tables(bank, 'fold1', NEW)[0]['z'][:50]
        np.testing.assert_array_equal(score(z, back['final']), score(z, made['fold1']['final']))
        self.assertEqual(sorted(back['inner']), [0, 2, 3])
        np.testing.assert_allclose(score(z, back['final']), self.kit[0].score(z, made['fold1']['final']), atol=1e-4)

    def test_ten_heads_as_one(self):
        """With the same head twice, the average is that head. The rank rule puts the threshold at the highest false input that the inner heads never saw."""
        spot = Path(tempfile.mkdtemp(dir=self.folder))
        (spot/'bank').mkdir()
        for name, other in (('real', 'real'), ('draws50000', 'draws1212'), ('smooth3000000', 'smooth1500000')):
            os.link(self.folder/f'bank/{other}.npz', spot/f'bank/{name}.npz')
        bank, names = Bank(spot, 50000, 3000000), A.MODELS
        one = fit_model(self.kit, bank, 'fold2', NEW, self.binary, 5)
        made, z = {n: one for n in names}, tables(bank, 'fold2', NEW)[0]['z']
        mean = together([made, made], self.kit, spot, [0], NEW, 'mean')
        np.testing.assert_allclose(mean('fold2', z), score(z, one['final'])-one['level'], atol=1e-9)
        try:
            A.MODELS = ('fold2',)
            ranks = together([made, made], self.kit, spot, [0], NEW, 'ranks')
        finally:
            A.MODELS = names
        top = max(v for t, h, c in ((t, one['inner'][c], c) for c, t in tables(bank, 'fold2', NEW)[1].items()) for v in (score(t['z'], h)[(t['part'] == c) & (t['label'] == 0) & ((t['kind'] != 'real') | t['silent'])]).tolist())
        np.testing.assert_allclose(ranks('fold2', z), score(z, one['final'])-top, atol=1e-9)
        self.assertAlmostEqual(top, max(v for v in one['tops'].values() if v is not None), places=9)


class Rules(unittest.TestCase):
    def test_needed_counts_instead_of_guessing(self):
        """Scores spread evenly from 0 to 1: the level is where the allowed number of false releases stays above it."""
        class Few:
            person = np.repeat(A.FIT, 18)
        try:
            for n in range(5):
                BANKS[n] = {f: dict(noise=(np.linspace(0, 1, 5000)[:, None], np.ones(5000, bool), 10000), smooth=(np.linspace(0, .5, 3000)[:, None], np.ones(3000, bool), 60000)) for f in A.FOLDS}
            cut = needed(None, range(5), lambda name, z: z[:, 0], Few(), skip=(2,))
        finally:
            BANKS.clear()
        copies = 3*18*sum(r % 4 != 0 for r in A.FIT)
        self.assertAlmostEqual(cut['fold0']['noise'], 1-.27*40000/copies/20000, delta=3e-3)          # 4 runs of 5,000 scores
        self.assertAlmostEqual(cut['fold0']['smooth'], .5*(1-240/30/12000), delta=1e-3)
        self.assertEqual(cut['fold0']['level'], cut['fold0']['noise'])

    def test_chance_to_pass(self):
        """All win: always. One encode always loses: never. Half of the people win and half lose in one encode: rarely with many people."""
        class Few:
            person, codec = np.repeat(A.FIT, 3), np.tile(A.CODECS, 28)
            label = rate = np.full(84, 80)
            v04, lost = np.full(84, -1), np.zeros(84, bool)
        bench = Few()
        self.assertEqual(chance_to_pass(bench, np.ones(84, bool), 28, 500), 100)
        self.assertEqual(chance_to_pass(bench, np.zeros(84, bool), 28, 500), 0)
        bench.v04, bench.lost = np.where(bench.codec == '28', 80, -1), bench.codec == '28'
        self.assertEqual(chance_to_pass(bench, bench.codec == 'avi', 28, 500), 0)
        bench.lost = (bench.codec == '28') & (np.arange(84) < 6)                       # two of 28 people lose one CRF 28 reading, two others win one
        bench.v04 = np.where(bench.lost, 80, -1)
        self.assertTrue(40 < chance_to_pass(bench, (bench.codec == 'avi') | (bench.codec == '28') & (np.arange(84) >= 78), 28, 4000) < 80)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    needs = dict(replay='repo old binary out', rankers='source mine', bank='source old mine what', fit='source mine binary recipe runs', swap='source mine binary part', redraw='source mine binary part each',
                 single='mine recipe part', steady='source mine recipe part', judge='source mine v12 repo each')
    for name, words in needs.items():
        p = sub.add_parser(name)
        p.add_argument('held', type=Path)
        for w in words.split():
            p.add_argument(f'--{w}', **(dict(default='1/1') if w == 'part' else dict(type=int, default=30) if w == 'each' else dict(required=True, type=str if w in ('what', 'recipe', 'runs') else Path)))
    p = sub.add_parser('selftest')
    for w in ('source', 'old', 'binary'):
        p.add_argument(f'--{w}', type=Path, required=True)
    p.add_argument('--only', default='')
    a = parser.parse_args()
    if a.command == 'selftest':
        Selftest.source, Selftest.old, Selftest.binary = a.source, a.old, a.binary
        names = [case(n) for case in (Selftest, Rules) for n in unittest.defaultTestLoader.getTestCaseNames(case) if a.only in n]
        done = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(names))
        raise SystemExit(not (names and done.wasSuccessful()))
    print(json.dumps(globals()['cmd_'+a.command](a), indent=1, default=lambda v: v.item()))


if __name__ == '__main__':
    main()
