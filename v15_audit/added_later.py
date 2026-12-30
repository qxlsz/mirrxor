"""Checks added after the locked results of the v0.15 audit were known. They explain and suggest, they decide nothing. Prints counts only.

    selftest                                     tests on invented data
    rebuilt  H --mine P --repo R --out F         v0.12's five heads from pot_v15.py, checked against v0.12's published thresholds and counts
    active   H --mine P --repo R --v12 F         part A of audit_v15.py with these heads
    whatif   H --mine P --repo R --v12 F --judge J    the locked judge's private opinion with these heads
    busy     H --mine P                          the author's failing cells, by what else blinks on the wall
    folds    H --mine P --source S               which change costs which fold its releases, and the noise window that lifts fold 0
    full     H --mine P --v12 F --repo R --source S    what the models fitted on everybody release. New people would get these, not the fold models
    counted  H --mine P --recipe C --part k/n    one head whose threshold is counted on a large bank of false inputs from training people only, instead of extrapolated
    summary  H --mine P                          `counted` as distributions over runs
    candidate H --mine P --source S --recipe C   ten heads as one, behind the locked veto and behind `narrow`: releases on FIT, negatives, the author's lamps
    chance                                       how often independent walls reach the limits of the new rules
    more     H --mine P --part k/n               a third repair of the veto on every stored window: my lamps, the author's cells, clean windows
    veto     H --mine P --v12 F --repo R         all wall rules side by side: right windows lost, lamps let through, gates, readings on FIT

The plan wanted v0.12's checkpoints from one replay with all five published digests. The replay gave two. NumPy's sums are not repeatable to the last bit, and the digest covers it. The coordinator allowed no second replay, but the
heads that part D rebuilds from v0.12's own recipe and seeds. They are not digest-exact, so whatever rests on them is a diagnosis and not a locked rule.

The locked value multiplies the swing of face and wall in every piece, so one loud moment on the wall can decide it. The planned repair `phases` drops both swings and
then misses a lamp that burns in bursts. The one here, `follow`, drops only the wall's: each piece counts as much as the face swings in it, and the wall gives only the angle. It uses
the limits of `phases`, taken from random angles before any recording was read.

`narrow` answers another weakness. A piece of 2.5 s listens 48 BPM to either side of the rate, so any second rhythm on the wall drowns the lamp. Eight Slepian tapers over the whole 20 s listen 13.5 BPM to either side (Thomson 1982). They
are independent like eight pieces, so chance follows the same formula and the limit stays 0.694. They have no pieces, hence no alias at 24 BPM, and need no second value. The locked harness stays as frozen at c562906.
"""
import argparse
from collections import Counter
import json
import multiprocessing
from pathlib import Path
import unittest

import numpy as np

import audit_v15 as A

A.RULES['follow'] = lambda s: (s[..., 6] >= .7247) & (s[..., 7] >= .6728)
A.RULES['narrow'] = lambda s: s[..., 8] >= A.LIMIT8
RULES = ('none', 'c8', 'both', 'phases', 'calm', 'follow', 'narrow')


def slepian(n=600, half_width=4.5, count=8):
    """The `count` sequences of n samples with the most energy within `half_width`/n of their frequency, from their tridiagonal matrix."""
    t = np.arange(n)
    side = t[1:]*(n-t[1:])/2
    return np.linalg.eigh(np.diag(((n-1-2*t)/2)**2*np.cos(A.TAU*half_width/n))+np.diag(side, 1)+np.diag(side, -1))[1][:, ::-1][:, :count].T


TAPERS = slepian()


def cmd_rebuilt(a):
    """Write the heads as checkpoints and compare what they do with what v0.12 published."""
    import pot_v15 as D
    made, rankers = D.restore(a.mine/'heads'/f'swap-{D.code_of(D.OLD)}-v12-v12.npz'), np.load(a.mine/'rankers.npz')['all']
    a.out.mkdir()
    for n, m in made.items():
        np.savez(a.out/f'{n}.npz', ranker=rankers[D.AT[frozenset(D.outer(n))]], level=np.array(m['level']), **m['final'])
    old = json.loads(A.published(a.repo, 'v12/evidence/results.json'))
    want = json.loads(A.published(a.repo, 'v12/evidence/v0.12.json'))['freeze']['folds']
    models, mine = {n: A.checkpoint(a.out/f'{n}.npz')[0] for n in A.MODELS}, A.load(a.mine/'score.json')
    plain, alone = A.Reader(models, cap=9., rule='none'), A.Reader(models, cap=9., rule='none')
    fit = A.on_fit(mine, plain)
    card = lambda c, key: {k: old['windows'][c][key][k] for k in ('accepted', 'within5', 'over10')}
    out = dict(rankers_equal_published={n: A.tensor_digest(models[n]['ranker']) == want[n]['v04_sha256'] for n in A.MODELS},
               thresholds_equal_to_4_digits={n: round(float(models[n]['level']), 4) == old['fits'][n]['level'] for n in A.MODELS},
               pool_levels_equal_to_4_digits={n: all(abs(v-old['fits'][n]['pool_levels'][k]) < 1e-4 for k, v in made[n]['levels'].items()) for n in A.MODELS},
               pool_sizes_equal={n: made[n]['sizes'] == old['fits'][n]['calibration'] for n in A.MODELS},
               file_digests_equal={n: A.digest(a.out/f'{n}.npz') == want[n]['checkpoint_sha256'] for n in A.MODELS},
               readings_equal={c: {k: fit['encodes'][c][k] for k in ('accepted', 'within5', 'over10')} == card(c, 'v12') for c in (*A.CODECS, 'all')},
               people_equal=fit['encodes']['all']['people'] == old['windows']['all']['v12']['participants'], releases=[fit['releases'], old['moves']['all']['released']])
    r = A.table_of(mine['windows'])
    head = alone(r)['head']
    out['head_alone_equal'] = {c: dict(accepted=A.count(use & (head >= 0)), within5=A.count(use & A.right(head, r['truth'])), over10=A.count(use & A.wrong(head, r['truth']))) == card(c, 'head_only') for c, use in ((c, r['codec'] == c) for c in A.CODECS)}
    for suite in ('controls', 'hard_v11', 'paired'):                      # the same inputs in both trials. The fresh ones have other seeds
        t = A.table_of(mine['suites'][suite], None if suite == 'paired' else 'full')
        said, kinds = alone(t), np.array([q.get('kind', 'shuffled') for q in mine['suites'][suite]])
        out[f'{suite}_equal'] = all(A.count((said[k] >= 0) & (kinds == kind)) == old['noise'][suite][name]['kinds'][kind]['accepted'] for k, name in (('both', 'v12'), ('head', 'head_only')) for kind in set(kinds.tolist()))
    flat = lambda v: all(map(flat, v.values())) if isinstance(v, dict) else v[0] == v[1] if isinstance(v, list) else bool(v)
    out['usable'] = all(flat(v) for k, v in out.items() if k != 'file_digests_equal')
    (a.out/'proof.json').write_text(json.dumps(out))
    return out


def rebuilt(folder, repo):
    """Stands in for `replayed` of the locked harness. Refuses heads that did not reproduce v0.12's published thresholds and counts."""
    proof = json.loads((Path(folder)/'proof.json').read_text())
    return {n: A.checkpoint(Path(folder)/f'{n}.npz')[0] for n in A.MODELS}, {"rebuilt head reproduces v0.12's published thresholds and counts": proof['usable']}


def cmd_active(a):
    A.replayed = rebuilt
    return A.cmd_active(a)


def cmd_whatif(a):
    A.replayed = rebuilt
    return A.cmd_whatif(a)


def rhythm(key, label):
    """Rate of the second rhythm in the author's passer-by, or None. The draws of `passer_by`, in its order."""
    rng = A.stream('LP_pb', *key, domain='v15-redteam')
    for _ in range(2):
        rng.uniform(), rng.uniform(), rng.uniform()
    rng.uniform(size=(1, 3))
    for _ in range(int(rng.integers(1, 4))):
        rng.uniform(), rng.uniform(), rng.uniform(size=3)
    rng.normal(size=(600, 3)), rng.uniform()
    if rng.random() >= .5:
        return None
    bpm = rng.uniform(55, 165)
    for _ in range(20):
        if A.far(bpm, label):
            break
        bpm = rng.uniform(55, 165)
    return bpm


def cmd_busy(a):
    """v0.4's bad readings in the author's cells of lamp and passer-by, and how many the veto leaves."""
    held, cells, reader, out = A.usable(a.held), A.all_cells(a.mine), A.Reader(None), {}
    for cell, r in cells['LP busy'].items():
        share, colour = cell.split()
        before, after = A.wrong(r['v04'], r['truth']), A.wrong(reader(r)['both'], r['truth'])
        for i, w in enumerate(held):
            other = rhythm((share, colour, w['rank'], w['codec'], w['window']), w['label'])
            gap = None if other is None else abs(other-r['bpm'][i])
            name = 'no second rhythm' if gap is None else 'within 10 BPM of the lamp' if gap <= 10 else '10 to 48 BPM away' if gap <= 48 else 'further away'
            row = out.setdefault(share, {}).setdefault(name, dict(windows=0, bad_readings_of_v04=0, left_by_the_veto=0))
            row['windows'] += 1
            row['bad_readings_of_v04'] += int(before[i])
            row['left_by_the_veto'] += int(after[i])
    return out


def cmd_folds(a):
    """Right releases by fold for the mixtures around both versions. Then the pool of smoothed noise that sets fold 0's threshold, with and without its highest window."""
    import pot_v15 as D
    bench, kit, out = D.Bench(a.mine, None), D.tools(a.source, None), dict(mixtures={}, fold0={})
    parts = ('colours', 'cap', 'nested rankers', 'smoothed noise', 'head seed')
    first, last = (*D.OLD, 'v12', 'v12'), (*D.NEW, 'v15', 'v15')

    def releases(k):
        m = D.restore(a.mine/'heads'/f'swap-{D.code_of(k[:3])}-{k[3]}-{k[4]}.npz')
        margin = bench.margins(bench.z, bench.fold, lambda n, z: D.score(z, m[n]['final'])-m[n]['level'])
        return dict(levels={f: round(m[f]['level'], 2) for f in A.FOLDS}, set_by={f: max(m[f]['levels'], key=m[f]['levels'].get) for f in A.FOLDS},
                    right={f: A.count((margin >= 0) & bench.right & (bench.fold == f)) for f in A.FOLDS}, under_the_cap=A.count((margin >= 0) & bench.right & (bench.common <= A.CAP)))
    change = lambda k, other, *which: tuple(other[i] if parts[i] in which else v for i, v in enumerate(k))
    pair = ('nested rankers', 'smoothed noise')
    out['right_picks'] = {f: A.count(bench.right & (bench.fold == f)) for f in A.FOLDS}
    for name, k in (('v0.12', first), *((f"v0.12 with v0.15's {p}", change(first, last, p)) for p in parts), (f"v0.12 with v0.15's {' and '.join(pair)}", change(first, last, *pair)),
                    ('v0.15', last), *((f"v0.15 with v0.12's {p}", change(last, first, p)) for p in parts), (f"v0.15 with v0.12's {' and '.join(pair)}", change(last, first, *pair))):
        out['mixtures'][name] = releases(k)
    for s in ('v12', 'v15'):
        bank, made = D.Bank(a.mine, 1212, D.LOCKED[s]['smooth']), D.restore(a.mine/'heads'/f'swap-{D.code_of(D.OLD)}-{s}-v12.npz')['fold0']
        v = np.sort(np.concatenate([D.pools(t, made['inner'][c], c)['smooth'] for c, t in D.tables(bank, 'fold0', D.OLD)[1].items()]))[::-1]
        rule = lambda v: round(kit[0].tail_level(v, D.SHARES['smooth'], D.BUDGETS['smooth']), 2)
        out['fold0'][f"smoothed noise of {'v0.12' if s == 'v12' else 'v0.15'}"] = dict(windows=len(v), three_highest=v[:3].round(2).tolist(), level=rule(v), level_without_the_highest=rule(v[1:]))
    return out


def cmd_full(a):
    """Right picks released by the models that were fitted on all 28 people, on these same people. That flatters them."""
    import pot_v15 as D
    real, kit = dict(np.load(a.mine/'bank/real.npz')), D.tools(a.source, None)
    off = abs(real['rate'][:, 0]-real['label'])                            # ranker 0 has seen everybody
    pick, cap, z = real['silent'][:, 0] & real['free'][:, 0], real['common'] <= A.CAP, real['z'][:, 0]
    card = lambda m: dict(released=A.count(pick & (off <= 5) & (m >= 0)), released_under_the_cap=A.count(pick & cap & (off <= 5) & (m >= 0)), wrong=A.count(pick & (off > 5) & (m >= 0)))
    out = dict(right_picks=A.count(pick & (off <= 5)), right_picks_under_the_cap=A.count(pick & cap & (off <= 5)), stored={})
    for name, heads in (('v0.12, rebuilt', rebuilt(a.v12, a.repo)[0]), ('v0.15, held', A.models(a.held))):
        out['stored'][name] = dict(level=round(float(heads['full']['level']), 2), **card(A.margin(z, heads['full'])))
    names = A.MODELS
    for recipe in (D.OLD, D.NEW):
        made = {n: D.restore(a.mine/'heads'/f'{D.code_of(recipe)}-{n}.npz') for n in range(D.RUNS)}
        one = [card(D.score(z, m['full']['final'])-m['full']['level']) for m in made.values()]
        spot = out[D.name_of(recipe)] = dict(one_head=dict(level=D.spread([m['full']['level'] for m in made.values()]), **{k: D.spread([c[k] for c in one]) for k in ('released', 'released_under_the_cap')}, wrong=max(c['wrong'] for c in one)))
        try:
            A.MODELS = ('full',)
            for rule in ('mean', 'ranks'):
                ten = [card(D.together([made[n] for n in range(10*k, 10*k+10)], kit, a.mine, range(10*k, 10*k+10), recipe, rule)('full', z)) for k in range(D.RUNS//10)]
                spot[f'ten heads, {rule}'] = dict({k: D.spread([c[k] for c in ten]) for k in ('released', 'released_under_the_cap')}, wrong=max(c['wrong'] for c in ten))
        finally:
            A.MODELS = names
    return out


def light(x):
    """The three parts of `analyse` that the wall values need."""
    rel = A.relative(x)[1]
    return dict(whole=dict(pooled=A.spectrum(A.pos(x.mean(1)))), colour=A.bands(rel), mix=rel.mean(1))


def newer(a, rels, rate):
    """`follow` for 8 and for 5 pieces: the angle between face and wall, each piece weighted by the swing of the face. Then `narrow`: the locked value over tapers."""
    hz, out = A.fine(a['whole']['pooled'], rate), []
    for count in (8, 5):
        take = A.pieces(count, hz)
        f, w = take@a['mix'], take@rels
        turn, size = (f*w.conj()).sum(2), np.sqrt((abs(f)**2).sum(1))
        out.append(abs((size*turn/(abs(turn)+A.TINY)).sum(1))/(size.sum()+A.TINY))
    beat = a['colour'][rate-2:rate+3].mean(1)
    p = (abs(beat)**2).sum(0)
    take = TAPERS*np.exp(-1j*A.TAU*hz*A.T)
    take = take-take.mean(1, keepdims=True)
    f, w = take@a['mix'], take@rels
    out.append(A.coherence(f*w.conj(), (abs(f)**2).sum(0), (abs(w)**2).sum(1), p/p.sum() if p.sum() > A.TINY else np.ones(3)/3))
    return np.stack(out, 1)


def both_rates(a, rels, v04, rate):
    """The three values at v0.4's reading and at the head's rate, K x 2 x 3."""
    return np.stack([newer(a, rels, r) if r >= 0 else np.zeros((len(rels), 3)) for r in (v04, rate)], 1)


def _more(job):
    kind, key, v04, rate = job
    if kind == 'hard':
        x, walls, *_ = A.hard(*key, A._held)
        return both_rates(light(x), A.seen_walls(walls.reshape(-1, 600, 3)), v04, rate).reshape(walls.shape[:2]+(2, 3))
    if kind == 'cell':
        x, wall, *_ = A.red_team(*key, A._held)
        return both_rates(light(x), A.seen_walls(wall[None]), v04, rate)[0]
    w = A._held[key[0]]                                                    # clean: its own wall, then 20 walls of others
    return newer(light(w['x']), A.seen_walls([w['wall']]+[A._held[q]['wall'] for q in key[1]]), v04 if v04 >= 0 else rate)


def cmd_chance(a):
    """F4 again for the new rules: independent walls against a steady pulse."""
    out = {}
    for kind in ('grey noise', 'coloured noise', 'passer-by', 'mains'):
        got = []
        for n in range(24):
            rng = A.stream('chance', kind, n)
            face, _, bpm = A.pulsing(rng, n % 4 == 3)
            if kind.endswith('noise'):
                walls = 120+rng.normal(0, .3, (500, 600, 1 if kind[0] == 'g' else 3))*np.ones(3)
            else:
                walls = np.array([(A.passer_by if kind == 'passer-by' else A.mains)(A.quiet(rng), rng) for _ in range(500)])
            got.append(np.concatenate([np.zeros((500, 6)), newer(light(face), A.seen_walls(walls), int(round(bpm)))], 1))
        s = np.concatenate(got)
        out[kind] = dict(walls=len(s), **{f'{rule}_percent': round(100*float(A.RULES[rule](s).mean()), 2) for rule in ('follow', 'narrow')})
    return out


def stored(folder):
    """Every stored window of the locked run: file, row and what is needed to build it again."""
    for path in sorted(folder.glob('lamps-*.npz')):
        _, faces, kind, _ = path.stem.split('-')
        with np.load(path) as f:
            for n, (cell, i, v04, rate) in enumerate(zip(f['kind'].tolist(), f['index'].tolist(), f['v04'].tolist(), f['rate'].tolist())):
                yield path.name, n, ('hard', (faces, kind.replace('_', ' '), *cell.split(), int(i)), int(v04), int(rate))
    for path in sorted(folder.glob('cells-*.npz')):
        group = path.stem.split('-')[1].replace('_', ' ')
        with np.load(path) as f:
            for n, (cell, i, v04, rate) in enumerate(zip(f['kind'].tolist(), f['index'].tolist(), f['v04'].tolist(), f['rate'].tolist())):
                yield path.name, n, ('cell', (group, cell, int(i)), int(v04), int(rate))


def clean_jobs(held, mine):
    """The windows of F1 with the same 20 walls of others."""
    decided = {(r['participant'], r['codec'], r['window']): r for r in mine['windows']}
    for i, w in enumerate(held):
        r = decided[w['rank'], w['codec'], w['window']]
        if r['v04'] is None and not r['free']:
            continue
        other = [q for q, v in enumerate(held) if v['rank'] != w['rank']]
        drawn = A.stream('strangers', w['rank'], w['codec'], w['window'], domain='v15-redteam').choice(other, 20, replace=False)
        yield i, r, ('clean', (i, [int(q) for q in drawn]), -1 if r['v04'] is None else r['v04'], r['rate'])


def cmd_more(a):
    held = A.usable(a.held)
    todo = A.portion(list(stored(a.mine)), a.part)
    A._share({}, A.lean(held))
    names, rows, values = [t[0] for t in todo], [t[1] for t in todo], [_more(t[2]) for t in todo]
    wide = np.array([v.shape == (2, 3) for v in values])
    out = dict(name=np.array(names), row=np.array(rows), wide=wide, cells=np.array([v for v, w in zip(values, wide) if w], np.float32))
    for size in sorted({v.shape for v in values if v.shape != (2, 3)}):
        use = [v.shape == size for v in values]
        out[f'lamps{size[0]}'] = np.array([v for v, u in zip(values, use) if u], np.float32)
        out[f'at{size[0]}'] = np.flatnonzero(use)
    (a.mine/'more').mkdir(exist_ok=True)
    np.savez(a.mine/'more'/f'{a.part.replace("/", "of")}.npz', **out)
    return {a.part: len(todo)}


def extended(folder):
    """The stored tables with the three new values behind the six old ones."""
    new = {}
    for p in sorted((folder/'more').glob('*.npz')):
        with np.load(p) as f:
            names, rows = f['name'].tolist(), f['row'].tolist()
            for k, v in zip(np.flatnonzero(f['wide']), f['cells']):
                new[names[k], rows[k]] = v
            for key in (k for k in f.files if k.startswith('lamps')):
                for k, v in zip(f['at'+key[5:]], f[key]):
                    new[names[k], rows[k]] = v

    class Longer(dict):
        pass
    old = A.rows_of

    def rows_of(*paths):
        r = old(*paths)
        if Path(paths[0]).name.startswith(('lamps-', 'cells-')):
            extra = np.array([new[Path(p).name, n] for p in paths for n in range(len(np.load(p)['rate']))])
            r['s'] = np.concatenate([r['s'], extra], -1)
        return r
    A.rows_of = rows_of


def cmd_counted(a):
    """The locked budgets, but counted. Shuffled copies: 60 sets of the calibration group's own windows under the inner head that never saw this group. Smoothed noise: 59,000 fresh windows under the final head.

    Nobody who is scored takes part. `full` is judged on the people it was fitted on, which flatters it.
    """
    import pot_v15 as D
    held = A.usable(a.held)
    extended(a.mine)
    s = wall_values_of_fit(a, held)
    bench, recipe = D.Bench(a.mine, None), next(r for r in D.RECIPES if D.code_of(r) == a.recipe)
    cap, real = A.CAP if recipe[1] else 9., np.load(a.mine/'bank/real.npz')
    group, copies, noise = real['rank'] % 4, {}, {}
    keys = {(m, c): D.AT[frozenset((*D.outer(m), c))] for m in A.MODELS for c in range(4) if c not in D.outer(m)}
    for n in range(D.RUNS):
        seeds = D.fresh(n)
        with np.load(a.mine/'bank'/f'draws{seeds["draws"]}.npz') as d:
            part, z, free, common = group[d['row']], d['noise_z'], d['noise_free'], d['noise_common'] <= cap
            for (m, c), k in keys.items():
                copies.setdefault((m, c), []).append(z[(part == c) & free[:, k] & common, k])
        with np.load(a.mine/'bank'/f'smooth{seeds["smooth"]}.npz') as d:
            for m in A.MODELS:
                k = D.AT[frozenset(D.outer(m))]
                noise.setdefault(m, []).append(d['z'][d['free'][:, k] & (d['common'] <= cap), k])
    copies = {k: np.concatenate(v) for k, v in copies.items()}
    level_at = lambda scores, allowed: float(np.interp(allowed, np.arange(len(scores)), np.sort(scores)[::-1]))
    off = abs(real['rate'][:, 0]-real['label'])
    pick, own = real['silent'][:, 0] & real['free'][:, 0], real['z'][:, 0]
    out = {}
    for n in A.portion(list(range(D.RUNS)), a.part):
        made, level = D.restore(a.mine/'heads'/f'{a.recipe}-{n}.npz'), {}
        for m in A.MODELS:
            loud = np.concatenate([D.score(copies[m, c], h) for c, h in made[m]['inner'].items()])
            soft = np.concatenate([D.score(v, made[m]['final']) for q, v in enumerate(noise[m]) if q != n])
            level[m] = max(level_at(loud, D.BUDGETS['noise']/D.SHARES['noise']*D.RUNS), level_at(soft, D.BUDGETS['smooth']/D.SHARES['smooth']*(D.RUNS-1)))
        margin = D.score(own, made['full']['final'])
        card = lambda cut: A.count(pick & (off <= 5) & (real['common'] <= A.CAP) & (margin >= cut))
        models = lambda q, z: D.score(z, made[q]['final'])-level[q]
        walls = {rule: behind(bench, s, models, rule) for rule in ('phases', 'narrow', 'both')}      # the locked rule last, since it stays on the bench
        out[n] = dict(bench.everywhere(models), walls=walls, level=level, full_under_the_cap=card(level['full']), full_as_locked=card(made['full']['level']), wrong_by_full=A.count(pick & (off > 5) & (margin >= level['full'])))
    (a.mine/'counted').mkdir(exist_ok=True)
    (a.mine/'counted'/f'{a.recipe}-{a.part.replace("/", "of")}.json').write_text(json.dumps(out, default=lambda v: v.item()))
    return dict(runs=len(out))


def cmd_summary(a):
    """The runs of `counted` as distributions, beside the locked rule on the same heads."""
    import pot_v15 as D
    out = {}
    for r in D.RECIPES:
        files = sorted((a.mine/'counted').glob(f'{D.code_of(r)}-*.json'))
        if not files:
            continue
        runs = {}
        for p in files:
            runs.update(json.loads(p.read_text()))
        v, locked = [runs[str(n)] for n in range(D.RUNS)], D.singles(a.mine, D.code_of(r))
        gates = [D.lamp_gates(x) for x in v]
        within = lambda rows: round(float(np.sqrt(np.mean([np.var([x['level'][f] for x in rows], ddof=1) for f in A.FOLDS]))), 2)
        out[D.name_of(r)] = dict(level_sd_within_a_fold=dict(counted=within(v), locked=within(locked)), fold_level=D.spread([x['level'][f] for x in v for f in A.FOLDS]),
                                 **{k: dict(counted=D.spread([x[k] for x in v]), locked=D.spread([x[k] for x in locked])) for k in ('right', 'right_cap', 'right_all', 'net')},
                                 runs_with_net_4_or_more=dict(counted=sum(x['net'] >= 4 for x in v), locked=sum(x['net'] >= 4 for x in locked)), wrong=max(x['wrong_all'] for x in v), negatives_read=D.spread([x['negatives'] for x in v]),
                                 runs_that_read_no_negative=sum(x['negatives'] == 0 for x in v), runs_that_pass_the_lamp_limits={g: sum(q[g] for q in gates) for g in gates[0]},
                                 behind={rule: dict(net=D.spread([x['walls'][rule]['net'] for x in v]), net_by_encode={c: round(float(np.mean([x['walls'][rule]['net_by_encode'][c] for x in v])), 2) for c in A.CODECS},
                                                    runs_with_net_4_or_more=sum(x['walls'][rule]['net'] >= 4 for x in v), wrong=max(x['walls'][rule]['wrong'] for x in v), worst_busy_percent=max(x['walls'][rule]['busy_at_50'] for x in v),
                                                    runs_that_pass_the_lamp_limits={g: sum(x['walls'][rule][g] for x in v) for g in ('LP_mod', 'LS_mod', 'LP_weak')},
                                                    **{name: {k: round(float(np.mean([x['walls'][rule][key][k] for x in v])), 1) for k in ('28', '56', '112', '224')} for name, key in
                                                       (('percent_that_would_pass_the_yield_gates', 'passes_with'), ('percent_that_would_pass_against_v04_with_the_veto', 'passes_against_v04_with_the_veto'))}) for rule in ('both', 'phases', 'narrow')},
                                 full=dict(level=D.spread([x['level']['full'] for x in v]), counted=D.spread([x['full_under_the_cap'] for x in v]), locked=D.spread([x['full_as_locked'] for x in v]), wrong=max(x['wrong_by_full'] for x in v)))
    return out


def with_new_values(held, mine):
    """The scored FIT windows with the three new wall values behind the six old ones."""
    at = {(h['rank'], h['codec'], h['window']): h for h in held}
    for r in mine['windows']:
        if r['rate'] is not None:
            h = at[r['participant'], r['codec'], r['window']]
            r['s'] = np.concatenate([r['s'], both_rates(light(h['x']), A.seen_walls([h['wall']]), -1 if r['v04'] is None else r['v04'], r['rate'])[0]], 1).tolist()
    for v in mine['suites'].values():
        for r in v:
            r['s'] = np.concatenate([r['s'], np.zeros((2, 3))], 1).tolist()     # controls have no wall, shuffled copies are not used here
    return mine


def wall_values_of_fit(a, held):
    """The nine wall values of every usable FIT window, in the order of the evidence bank."""
    by = {(r['participant'], r['codec'], r['window']): r['s'] for r in with_new_values(held, A.load(a.mine/'score.json'))['windows'] if r['rate'] is not None}
    real = np.load(a.mine/'bank/real.npz')
    return np.array([by[k] for k in zip(real['rank'].tolist(), real['codec'].tolist(), real['window'].tolist())])


def behind(bench, s, models, rule):
    """What heads with thresholds do when `rule` stands in for the locked veto: FIT, negatives, the author's lamps, and his lamps with a passer-by."""
    import pot_v15 as D
    locked = A.RULES['both']
    bench.walled, bench.lost = A.RULES[rule](s)[:, 1], A.RULES[rule](s)[:, 0] & (bench.v04 >= 0)
    try:
        A.RULES['both'] = A.RULES[rule]                                     # the bench asks for the locked name
        got = bench.everywhere(models)
    finally:
        A.RULES['both'] = locked
    worst = 0.
    for cell, r in bench.cells['LP busy'].items():
        if cell.startswith('share_50'):
            gone, m = A.RULES[rule](r['s']), bench.margins(r['z'], r['model'], models)
            head = np.where((r['free'] == 1) & (r['common'] <= A.CAP) & (m >= 0) & ~gone[:, 1], r['rate'], -1)
            worst = max(worst, A.percent(A.count(A.wrong(np.where(r['v04'] >= 0, np.where(gone[:, 0], -1, r['v04']), head), r['truth'])), len(m)))
    new = (bench.margins(bench.z, bench.fold, models) >= 0) & (bench.common <= A.CAP) & bench.silent & bench.free & ~bench.walled
    net = {c: A.count(new & bench.right & (bench.codec == c))-A.count(bench.lost & A.right(bench.v04, bench.label) & (bench.codec == c)) for c in A.CODECS}
    out = dict(right=got['right_all'], wrong=got['wrong_all'], net=got['net'], net_by_encode=net, negatives=got['negatives'], busy_at_50=worst, **D.lamp_gates(got),
               passes_with={str(n): D.chance_to_pass(bench, new, n, 4000) for n in (28, 56, 112, 224)})
    lost, bench.lost = bench.lost, np.zeros(len(new), bool)                 # the same heads measured against v0.4 with the veto instead of v0.4
    out['passes_against_v04_with_the_veto'] = {str(n): D.chance_to_pass(bench, new, n, 4000) for n in (28, 56, 112, 224)}
    bench.lost = lost
    return out


def cmd_candidate(a):
    import pot_v15 as D
    held, out = A.usable(a.held), {}
    extended(a.mine)
    kit, bench, s = D.tools(a.source, None), D.Bench(a.mine, None), wall_values_of_fit(a, held)
    recipe = next(r for r in D.RECIPES if D.code_of(r) == a.recipe)
    for how in ('mean', 'ranks'):
        for k in range(D.RUNS//10):
            runs = range(10*k, 10*k+10)
            models = D.together([D.restore(a.mine/'heads'/f'{a.recipe}-{n}.npz') for n in runs], kit, a.mine, runs, recipe, how)
            for rule in ('both', 'narrow'):
                out.setdefault(f'{how}, {rule}', []).append(behind(bench, s, models, rule))
    return {D.name_of(recipe): out}


def cmd_veto(a):
    held, mine = A.usable(a.held), A.load(a.mine/'score.json')
    extended(a.mine)
    A._share({}, A.lean(held))
    # F1 again: right windows lost to their own wall and to walls of others
    walls, out = {}, {}
    for i, r, job in clean_jobs(held, mine):
        a_, rate = light(held[i]['x']), r['rate'] if r['v04'] is None else r['v04']
        walls[i] = np.concatenate([A.alike(a_, A.seen_walls([held[i]['wall']]+[held[q]['wall'] for q in job[1][1]]), rate), _more(job)], 1)
        near = abs(rate-r['label']) <= 5
        r['group'] = ('right reading' if near else 'off') if r['v04'] is not None else 'right pick' if near and r['common'] <= A.CAP else 'right pick over the cap' if near else 'off'
        r['at'] = i
    seen = [r for r in mine['windows'] if 'group' in r]
    out['clean'] = {rule: {g: dict(windows=len(v := [r for r in seen if r['group'] == g]), own_wall=int(sum(A.RULES[rule](walls[r['at']][:1]).sum() for r in v)),
                                   walls_of_others_percent=round(100*float(np.mean([A.RULES[rule](walls[r['at']][1:]).mean() for r in v])), 2)) for g in ('right reading', 'right pick', 'right pick over the cap')} for rule in RULES}
    mine = with_new_values(held, mine)
    heads = {'no head': None, 'v0.15': A.models(a.held)}
    old, same = rebuilt(a.v12, a.repo)
    if not all(same.values()):
        raise SystemExit('Not v0.12')
    heads['v0.12'] = old
    readers = {(h, rule): A.Reader(m, rule=rule) for h, m in heads.items() for rule in RULES}
    cells = A.all_cells(a.mine)
    fit = {k: A.on_fit(mine, r) for k, r in readers.items()}
    out['fit'] = {f'{h}, {rule}': {k: v[k] for k in ('encodes', 'total', 'releases', 'released_right', 'released_wrong', 'withheld', 'withheld_right')} for (h, rule), v in fit.items()}
    out['author'] = {}
    for (h, rule), r in readers.items():
        record = A.red_record(cells, fit[h, rule], r)
        out['author'][f'{h}, {rule}'] = dict(gates=record['gates'], busy={s: {c: v['v15_bad_pct'] for c, v in record['lamp_plus_passerby'][s].items()} for s in A.SHARE},
                                             worst={g: {s: max(v['v15_bad_pct'] for v in record[g][s].values()) for s in A.SHARE} for g in ('real_moderate', 'real_weak', 'still_moderate', 'still_weak')})
    out['lamps'] = {}
    for faces, kind, cell, r in A.lamp_tables(a.mine):
        colour, strength = cell.split()
        if colour in A.TINTED:
            spot = out['lamps'].setdefault(f'{faces} {strength}', {}).setdefault(kind, {})
            for (h, rule), reader in readers.items():
                bad = A.wrong(reader(r)['both'], r['truth']).sum(0)
                spot[f'{h}, {rule}'] = (np.array(spot.get(f'{h}, {rule}', np.zeros(len(A.SHARES), int)))+bad).tolist()
            spot['windows'] = spot.get('windows', 0)+len(r['rate'])
    out['wall_shares'] = list(map(str, A.SHARES))
    return out


class Selftest(unittest.TestCase):
    def test_second_rhythm(self):
        """The rate read from the random stream is the one that stands on the wall."""
        found = 0
        for i in range(12):
            key, wall = ('share_50', 'green', 1, 'avi', i), np.full((600, 3), 120.)
            other, made = rhythm(key, 80), A.passer_by(wall, A.stream('LP_pb', *key, domain='v15-redteam'), 80)
            if other is not None:
                rel = A.relative(made)[1].mean(1)
                peak = A.fourier((rel-rel.mean())*A.hann(600))
                found += abs(int(40+abs(peak[40:200]).argmax())-other) < 6
        self.assertGreater(found, 2)

    def test_light_is_enough(self):
        rng = np.random.default_rng(3)
        for _ in range(6):
            face, wall, bpm = A.pulsing(rng, False)
            rate = int(round(bpm))
            np.testing.assert_allclose(A.alike(light(face), A.seen_walls([wall]), rate), A.alike(A.analyse(face), A.seen_walls([wall]), rate), atol=1e-12)

    def test_follow_sees_bursts_and_loud_walls(self):
        """A lamp in bursts and a wall with one loud moment, both at a share of 25%. The locked value misses the second altogether, `phases` some of the first. `follow` sees every burst and most of the others."""
        hits = {r: Counter() for r in ('both', 'phases', 'follow')}
        for i in range(40):
            x, walls, _, bpm, _ = A.hard('still', 'bursts', 'green', 'moderate', i, [])
            rng = np.random.default_rng(i)
            face, wall = A.still(rng, False), A.quiet(rng)
            lamp = A.Lamp(rng, A.COLOURS['green'], (.02, .021))
            loud = 1+.05*np.exp(-.5*((A.T-8.7)/.5)**2)*np.sin(A.TAU*lamp.bpm/60*A.T+rng.uniform(0, A.TAU))
            for name, a, w, r in (('bursts', light(x), walls[0, 6], bpm), ('loud', light(lamp.on_face(face)), lamp.on_wall(wall, .25)*loud[:, None], lamp.bpm)):
                s = np.concatenate([A.alike(a, A.seen_walls([w]), int(round(r))), newer(a, A.seen_walls([w]), int(round(r)))], 1)[0]
                for rule in hits:
                    hits[rule][name] += int(A.RULES[rule](s))
        self.assertEqual(hits['follow']['bursts'], 40)
        self.assertGreater(hits['follow']['loud'], 24)
        self.assertLess(hits['both']['loud'], 5)
        self.assertLess(hits['phases']['bursts'], 38)

    def test_chance(self):
        """Independent walls behind a steady pulse: at most 1 in 100."""
        rng, seen = np.random.default_rng(4), []
        for n in range(6):
            face, _, bpm = A.pulsing(rng, False)
            walls = 120+rng.normal(0, .3, (400, 600, 1))*np.ones(3)
            seen.append(np.concatenate([np.zeros((400, 6)), newer(light(face), A.seen_walls(walls), int(round(bpm)))], 1))
        for rule in ('follow', 'narrow'):
            self.assertLess(A.RULES[rule](np.concatenate(seen)).mean(), .015)

    def test_tapers(self):
        """Orthogonal, energy inside the band, and a second rhythm 24 BPM away that fools eight pieces but not eight tapers."""
        np.testing.assert_allclose(TAPERS@TAPERS.T, np.eye(8), atol=1e-10)
        spectrum = abs(np.fft.rfft(TAPERS, 6000, axis=1))**2
        inside = np.fft.rfftfreq(6000, 1/30) <= 4.5/20
        self.assertGreater((spectrum[:, inside].sum(1)/spectrum.sum(1)).min(), .9)
        rng, fooled = np.random.default_rng(9), Counter()
        for _ in range(40):
            face, wall, bpm = A.pulsing(rng, False)
            fan = wall*(1+.03*np.sin(A.TAU*(bpm+(24 if bpm < 130 else -24))/60*A.T+rng.uniform(0, 6))[:, None])
            a, rate = light(face), int(round(bpm))
            s = np.concatenate([A.alike(a, A.seen_walls([fan]), rate), newer(a, A.seen_walls([fan]), rate)], 1)[0]
            for rule in ('c8', 'narrow'):
                fooled[rule] += int(A.RULES[rule](s))
        self.assertGreater(fooled['c8'], 24)
        self.assertLess(fooled['narrow'], 3)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('selftest')
    sub.add_parser('chance')
    needs = dict(rebuilt='mine repo out', active='mine repo v12', whatif='mine repo v12 judge', more='mine part', veto='mine repo v12', busy='mine', full='mine repo v12 source', folds='mine source', candidate='mine source recipe', counted='mine recipe part', summary='mine')
    for name, words in needs.items():
        p = sub.add_parser(name)
        p.add_argument('held', type=Path)
        for w in words.split():
            p.add_argument(f'--{w}', **(dict(default='1/1') if w == 'part' else dict(required=True, type=str if w == 'recipe' else Path)))
    a = parser.parse_args()
    if a.command == 'selftest':
        raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Selftest)).wasSuccessful())
    print(json.dumps(globals()['cmd_'+a.command](a), indent=1, default=lambda v: v.item()))


if __name__ == '__main__':
    main()
