"""Checks added after the locked results of the v0.14 audit were known. They explain, they decide nothing. Prints counts only.

    cause   H --mine P             where the lamp twins sit that set the thresholds: faint light, or restless walls?
    couple  H --mine P             the walls that move with the heart: how strongly, in which colours, and whether people in the patch do it
    better  H --mine P --v12 F     v0.12's head behind the veto with a patch without people: releases, false vetoes, lamps on recordings
    ceiling H --mine P             how well C8 could notice a lamp as weak as the pulse if the wall had no noise at all
    tiles   RANK... --mine P --index F   the original videos once more, one at a time and deleted at once: colour sums of all 72 tiles
    origin  H --mine P             light, shaking or shadow? How the swing at the heart rate is spread over the picture, and what makes the wall noisy
    colour  H --mine P --v12 F     a tried repair: the same coherence, but on the colour swing of face and wall instead of red, green and blue
    anchor  H --mine P --v12 F     one wall rule for every reading, v0.4's own included: lamps stopped, right readings lost, and the counts the ratchet looks at
    whatif  H --mine P --v12 F --judge J    what the locked judge would say to v0.15 as proposed and to the one rule. Private, nothing is recorded
    flicker H --mine P             mains light in the wall trace, and whether it explains the coupling with the heart
    pixels  H --mine P --v12 F     v0.12's head, the veto and the one rule on lamps that went through pixels and encoder, against the same lamps over traces

F is the replayed v0.12 checkpoint folder. Nothing is fitted. The locked harness (audit_v14.py, video_v14.py) stays as frozen at 464976a.
"""
import argparse
from collections import Counter
import json
import math
import multiprocessing
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

import audit_v14 as A


def ripple(seen, hz, colour=(0, 1, 0)):
    """The wall's own swing near a rate, in percent of its brightness: amplitude in 2.5 s pieces, root mean square over the eight."""
    z = A.segments(seen['rel']@np.array(colour, float)[:, None], 8, hz)
    return 100*2*math.sqrt(A.power(z)/8)/A.hann(75).sum()


def cmd_cause(a):
    """The twins of the locked run again, in the same order, now with the noise of the wall they lie on."""
    held, stored = A.usable(a.held), A.models(a.held)
    t = A.rows_of(a.mine/'twins.npz')
    level = {n: float(stored[n]['level']) for n in A.MODELS}
    calm = {n: max(v for k, v in f['pool_levels'].items() if k != 'lamp_room') for n, f in A.load(A.work(a.held)/'fit.json').items()}
    first = [i for i, w in enumerate(held) if w['rival'] <= .5]
    at = first+list(range(len(held)))
    noise, person = np.full(len(t['rate']), np.nan), np.full(len(t['rate']), -1)
    for row, i in enumerate(at):
        w, face = held[i], row < len(first)
        wall = w['wall'] if face else A.shuffled_wall(w['wall'], np.random.default_rng([1420, w['rank'], A.CODECS.index(w['codec']), w['window'], 2]))
        noise[row], person[row] = ripple(A.view(wall), t['bpm'][row]/60), w['rank']
    seeds = np.repeat(A.SEEDS, len(A.MODELS))
    walls = {}
    for row, seed in enumerate(seeds, len(at)):
        if seed not in walls:                                              # the calm wall of the synthetic twin, before the lamp
            rng = np.random.default_rng([1414, 77, seed])
            A.still(rng, seed % 4 == 3, ((.66, .80),)*2, ((.70, .86),)*2, (.002, .010), (.002, .010))
            walls[seed] = A.view(A.quiet(rng))
        noise[row] = ripple(walls[seed], t['bpm'][row]/60)
    ok = (t['admitted'] == 1) & ~((t['kind'] == 'face') & (abs(t['rate']-t['truth']) <= 10))
    score = t['margin']+np.array([level[m] for m in t['model']])
    swing = 100*t['size']*t['share']
    ratio = swing/noise
    use = np.flatnonzero(ok)
    order = use[np.argsort(-score[use])]
    real = np.isin(t['kind'], ('face', 'copy'))
    cut = lambda q: order[:max(1, round(q*len(order)))]
    middle = lambda v: round(float(np.median(v)), 3) if len(v) >= 30 else None                # nothing about fewer than 30 rows but counts
    typical = float(np.median(noise[use[real[use]]]))
    describe = lambda i: dict(rows=len(i), on_recordings=int(real[i].sum()), people=len(set(person[i][person[i] >= 0].tolist())), median_wall_swing_percent=middle(swing[i]), median_noise_of_the_wall_percent=middle(noise[i]),
                              median_ratio=middle(ratio[i]), ratio_under_3=int((ratio[i] < 3).sum()), ratio_under_10=int((ratio[i] < 10).sum()), swing_under_0_1_percent=int((swing[i] < .1).sum()),
                              wall_noisier_than_the_median_recording=int((noise[i] > typical).sum()))
    mine = [r for r in A.load(a.mine/'score.json')['windows'] if r['usable'] and r['v04'] is None and r['admitted'] and abs(r['rate']-r['label']) <= 5]
    out = dict(all_twins=describe(use), on_recordings=describe(use[real[use]]), synthetic=describe(use[~real[use]]), top_1_percent=describe(cut(.01)), top_8_percent=describe(cut(.08)), levels={})
    for name, keep in {'all': ratio > -1, 'wall swing at least 0.1%': swing >= .1, 'wall swing at least 3 times its noise': ratio >= 3, 'at least 5 times': ratio >= 5, 'at least 10 times': ratio >= 10}.items():
        got = {n: round(A.tail(score[ok & keep & (t['model'] == n)], .10, .01), 2) for n in A.FOLDS}
        bar = {n: max(calm[n], got[n]) for n in A.FOLDS}
        out['levels'][name] = dict(rows=int((ok & keep).sum()), lamp_level=got, right_picks_above=sum(r['margin']+level[r['fold']] >= bar[r['fold']] for r in mine))
    return out


def decisions(a):
    return {(r['participant'], r['codec'], r['window']): r for r in A.load(a.mine/'score.json')['windows']}


def key(w):
    return w['rank'], w['codec'], w['window']


def on_grid(colour):
    """A raw patch trace on the 30 Hz grid, or None. As `wall_of` in video_v14.py."""
    good, times = np.isfinite(colour).all(1), np.arange(598)/29.9
    return None if good.mean() < .85 or A.gappy(times, good) else A.lerp(A.T, times[good], colour[good])


def videos(a):
    return {rank: A.rows_of(a.mine/'video'/f'{rank}.npz') for rank in A.FIT}


def clear_walls(a, held):
    """The patch without tiles that hold a person, per usable window, or None."""
    files = videos(a)
    return [on_grid(files[w['rank']][f'{w["codec"]}:clear'][w['window']]) for w in held]


share = lambda m: round(100*float(np.mean(m)), 1) if len(m) else None
two = lambda v: round(float(v), 2)


def cmd_couple(a):
    held, decided = A.usable(a.held), decisions(a)
    clear, files = clear_walls(a, held), videos(a)
    rows = []
    for i, w in enumerate(held):
        r = decided[key(w)]
        if not (r['admitted'] and abs(r['rate']-r['label']) <= 5):
            continue
        mix, seen, free = A.relative(w['x'])[1].mean(1), A.view(w['wall']), A.view(clear[i])
        sums = A.bands(mix)[r['rate']-2:r['rate']+3]
        c8 = lambda v: A.wall_values(mix, sums, v, r['rate'], r['hz'])[1] if v else np.nan
        f = A.segments(mix, 8, r['hz'])
        swing = lambda v: (A.segments(v['rel'], 8, r['hz'])*f[:, 1:2].conj()).sum(0)/A.power(f[:, 1:2]) if v else np.full(3, np.nan)
        strangers = [c8(A.view(clear[k])) for k in A.strangers(i, held, 10, A.stream('clear strangers', i))]
        rows.append(dict(person=w['rank'], codec=w['codec'], pick=r['v04'] is None, c8=c8(seen), free=c8(free), strangers=np.nanmean([v >= A.LIMIT8 for v in strangers]), wall=swing(seen), freed=swing(free),
                         tint=[abs((f[:, c]*f[:, 1].conj()).sum())/A.power(f[:, 1]) for c in (0, 2)], face=100*2*math.sqrt(A.power(f[:, 1:2])/8)/A.hann(75).sum(), common=r['common'],
                         people=float(files[w['rank']]['avi:person'][w['window']])))
    hot, cold = [r for r in rows if r['c8'] >= A.LIMIT8], [r for r in rows if r['c8'] < A.LIMIT8]
    many = lambda v, test: sum(bool(test(r)) for r in v)                    # counts only, the group over the limit is small
    out = dict(clean_right_windows=len(rows), over_the_limit=len(hot), of_them_right_picks=sum(r['pick'] for r in hot), people=len({r['person'] for r in hot}), encodes=dict(Counter(r['codec'] for r in hot)),
               spatial_limit_missed=sum(r['common'] > .90 for r in hot),
               the_same_windows_without_people_in_the_patch=dict(over_the_limit=sum(r['free'] >= A.LIMIT8 for r in hot), no_such_patch=sum(np.isnan(r['free']) for r in hot)))
    size = lambda r: abs(r['wall'])
    tests = dict(wall_swings_by_10_percent_of_the_face_or_more=lambda r: size(r)[1] >= .10, by_40_percent_or_more=lambda r: size(r)[1] >= .40, within_20_degrees_of_the_face=lambda r: abs(math.degrees(np.angle(r['wall'][1]))) <= 20,
                 all_three_colours_within_a_factor_of_1_5=lambda r: size(r).max() <= 1.5*size(r).min(), face_swings_by_1_percent_or_more=lambda r: r['face'] >= 1, face_red_swings_by_half_of_green_or_more=lambda r: r['tint'][0] >= .5,
                 over_1_percent_of_the_patch_on_a_person=lambda r: r['people'] > .01)
    out['windows_over_the_limit'] = dict(windows=len(hot), **{k: many(hot, t) for k, t in tests.items()})
    out['the_other_windows'] = dict(windows=len(cold), **{k: many(cold, t) for k, t in tests.items()})
    for name, v in (('all clean right windows', rows), ('right picks', [r for r in rows if r['pick']])):
        both = [r for r in v if not np.isnan(r['free'])]
        out[name] = dict(windows=len(both), locked_patch_over_limit=sum(r['c8'] >= A.LIMIT8 for r in both), without_people_over_limit=sum(r['free'] >= A.LIMIT8 for r in both), without_people_walls_of_others_percent=round(100*float(np.mean([r['strangers'] for r in both])), 1))
    # Away from the pulse, as in H4
    rates, got = np.arange(60, 151, 6), dict(locked=[], without_people=[])
    for i, w in enumerate(held):
        mix = A.relative(w['x'])[1].mean(1)
        sums, both = A.bands(mix), dict(locked=A.view(w['wall']), without_people=A.view(clear[i]))
        for r in rates:
            if both['without_people'] and all(abs(r-k*w['label']) > 10 for k in (.5, 1, 2)):
                for n, v in both.items():
                    got[n].append(A.wall_values(mix, sums[r-2:r+3], v, int(r), r/60)[1])
    out['away_from_the_pulse'] = {n: dict(pairs=len(v), over_limit_percent=share(np.array(v) >= A.LIMIT8), median=two(np.median(v))) for n, v in got.items()}
    return out


def cmd_better(a):
    held, stored, decided = A.usable(a.held), A.models(a.held), decisions(a)
    old, same = A.replayed(a.v12, a.repo)
    if not all(same.values()):
        raise SystemExit('Not the published checkpoints')
    combo, clear = A.Combination(stored, old), clear_walls(a, held)
    out = {}
    right = [(i, w, decided[key(w)]) for i, w in enumerate(held) if decided[key(w)]['v04'] is None and decided[key(w)]['admitted'] and abs(decided[key(w)]['rate']-w['label']) <= 5]
    wrong = [(i, w, decided[key(w)]) for i, w in enumerate(held) if decided[key(w)]['v04'] is None and decided[key(w)]['admitted'] and abs(decided[key(w)]['rate']-w['label']) > 5]
    z = np.array([r['z'][:24] for _, _, r in right])
    names = [A.own(w) for _, w, _ in right]
    m12 = combo.face(z, names)
    gone = m12 >= 0

    def through(wall, w, r):
        mix = A.relative(w['x'])[1].mean(1)
        return A.wall_values(mix, A.bands(mix)[r['rate']-2:r['rate']+3], A.view(wall), r['rate'], r['hz'])
    for name, walls in (('locked patch', [w['wall'] for w in held]), ('patch without people', clear)):
        got = [through(walls[i], w, r) for i, w, r in right]
        values, c8 = np.concatenate([z, [v for v, _ in got]], 1), np.array([c for _, c in got])
        pen = combo.penalty(values, names)
        other = [(k, *through(walls[q], w, r)) for k, (i, w, r) in enumerate(right) for q in A.strangers(i, held, 20, A.stream('strangers', i)) if walls[q] is not None]
        oz = np.array([np.concatenate([z[k], v]) for k, v, _ in other])
        open_, oc = combo.penalty(oz, [names[k] for k, _, _ in other]), np.array([c for _, _, c in other])
        stop = lambda p: 100*float((np.asarray(p)[:, None] > m12[gone][None]).mean())
        whose, at = [w['rank'] for _, w, _ in right], np.array([k for k, _, _ in other])
        gap = dict(frozen=np.array([stop(pen[k:k+1])-stop(open_[at == k]) for k in range(len(right))]), coherence=100*np.array([(c8[k] >= A.LIMIT8)-np.mean(oc[at == k] >= A.LIMIT8) for k in range(len(right))]))
        worse = [combo.margins([np.concatenate([r['z'][:24], through(walls[i], w, r)[0]])], [A.own(w)], [0.], 'frozen')[0] >= 0 for i, w, r in wrong]
        out[name] = dict(right_picks_without_a_wall=sum(walls[i] is None for i, _, _ in right), releases=int(gone.sum()), clear_v012s_threshold_by_less_than={str(q): int((m12[gone] < q).sum()) for q in (.02, .5, 1)}, survive=dict(frozen=int((pen[gone] <= m12[gone]).sum()), coherence=int((c8[gone] < A.LIMIT8).sum())), wrong_or_unsure_added=int(sum(worse)),
                         stops_right_picks_percent=dict(frozen=dict(own_wall=round(stop(pen), 1), walls_of_others=round(stop(open_), 1)), coherence=dict(own_wall=share(c8 >= A.LIMIT8), walls_of_others=share(oc >= A.LIMIT8))),
                         gap_in_points={n: dict(mean=round(float(v.mean()), 1), interval=[round(q, 1) for q in A.resampled(v, whose, lambda q: float(q.mean()))]) for n, v in gap.items()}, people=len(set(whose)))
    # The author's lamps on recordings, with either patch behind the same faces
    out['lamps on recordings'] = {}
    for group in (g for g in A.GROUPS if g.startswith('LP')):
        cells = A.by_cell(a.mine/f'cells-{group}.npz')
        made = {n: dict(added={}, limit={}) for n in ('locked patch', 'patch without people')}
        for cell, r in cells.items():
            m = combo.face(r['z'], r['model'])
            bad = (r['v04'] < 0) & (r['admitted'] == 1) & (m >= 0) & (abs(r['rate']-r['truth']) > 10)
            stop = {'locked patch': combo.penalty(r['z'], r['model']) > m, 'patch without people': np.zeros(len(m), bool)}
            for i in np.flatnonzero(bad):
                w = dict(held[i], wall=clear[i])
                x, wall, _, _ = A.red_team(group, cell, i, {i: w})
                mix, rate = A.relative(x)[1].mean(1), int(r['rate'][i])
                v = A.wall_values(mix, A.bands(mix)[rate-2:rate+3], A.view(wall), rate, float(r['hz'][i]))[0]
                stop['patch without people'][i] = combo.penalty([np.concatenate([r['z'][i][:24], v])], [str(r['model'][i])])[0] > m[i]
            for n, s in stop.items():
                made[n]['added'][cell], made[n]['limit'][cell] = int((bad & ~s).sum()), int((bad & ~s & (r['common'] <= .90)).sum())
        out['lamps on recordings'][group] = {n: dict(added_bad=sum(v['added'].values()), worst_cell_percent=round(100*max(v['added'].values())/518, 1), with_the_spatial_limit=sum(v['limit'].values()), worst_cell_with_it_percent=round(100*max(v['limit'].values())/518, 1)) for n, v in made.items()}
        out['lamps on recordings'][group]['windows'] = 518*len(cells)
    return out


CHROMA = np.stack([A.GREEN, A.SIDE], 1)                                    # the two colour axes at right angles to white


def colour_c8(mix, seen, hz):
    """C8 as locked, on two colour axes. Light that swings red, green and blue alike drops out of both sides."""
    if seen is None:
        return 0.
    f, w = A.segments(mix@CHROMA, 8, hz), A.segments(seen['rel']@CHROMA, 8, hz)
    cross, size = f*w.conj(), (abs(f)**2).sum(0)
    whole = abs(cross.sum())/(math.sqrt(A.power(f)*A.power(w))+A.TINY)
    single = abs(cross.sum(0))/(np.sqrt(size*(abs(w)**2).sum(0))+A.TINY)
    return max(whole, float(size@single/(size.sum()+A.TINY)))


def _colour(job):
    """One lamp of the locked curve again: colour coherence at every wall share, calm and busy."""
    faces, colour, strength, i, rate, hz = job
    rng = A.stream('curve', faces, colour, strength, i)
    if faces == 'real':
        w = A._held[i]
        x, wall, truth = w['x'], w['wall'], w['label']
    else:
        x, wall, truth = A.still(rng, i % 4 == 3), A.quiet(rng), None
    lamp = A.Lamp(rng, A.COLOURS[colour], A.STRENGTH[strength], truth)
    mix, busy = A.relative(lamp.on_face(x))[1].mean(1), A.passer_by(wall, rng, lamp.bpm)
    return [[colour_c8(mix, A.view(lamp.on_wall(b, s)), hz) for s in A.SHARES] for b in (wall, busy)]


def _cell(job):
    group, cell, i, hz = job
    x, wall, _, _ = A.red_team(group, cell, i, A._held)
    return colour_c8(A.relative(x)[1].mean(1), A.view(wall), hz)


def cmd_colour(a):
    held, stored, decided = A.usable(a.held), A.models(a.held), decisions(a)
    old, same = A.replayed(a.v12, a.repo)
    if not all(same.values()):
        raise SystemExit('Not the published checkpoints')
    combo, out = A.Combination(stored, old), {}
    views, mixes = [A.view(w['wall']) for w in held], [A.relative(w['x'])[1].mean(1) for w in held]
    groups = {'right picks': [], 'right readings': [], 'picks that are off': []}
    for i, w in enumerate(held):
        r = decided[key(w)]
        if r['admitted']:
            near = abs(r['rate']-r['label']) <= 5
            groups['right picks' if near and r['v04'] is None else 'right readings' if near else 'picks that are off'].append((i, r))
    for name, rows in groups.items():
        mine = np.array([colour_c8(mixes[i], views[i], r['hz']) for i, r in rows])
        others = np.array([colour_c8(mixes[i], views[q], r['hz']) for i, r in rows for q in A.strangers(i, held, 20, A.stream('strangers', i))])
        m = combo.face([r['z'] for _, r in rows], [r['fold'] for _, r in rows])
        free = np.array([r['v04'] is None for _, r in rows]) & (m >= 0)
        out[name] = dict(windows=len(rows), own_wall=int((mine >= A.LIMIT8).sum()), own_wall_percent=share(mine >= A.LIMIT8), walls_of_others_percent=share(others >= A.LIMIT8), released_by_v012=int(free.sum()),
                         of_these_kept=int((free & (mine < A.LIMIT8)).sum()), kept_with_the_spatial_limit=int((free & (mine < A.LIMIT8) & (np.array([r['common'] for _, r in rows]) <= .90)).sum()))

    lean = A.lean(held)
    with multiprocessing.get_context('spawn').Pool(a.workers, A._share, ({}, lean)) as pool:
        out['curve'] = {}
        for faces in ('still', 'real'):
            c = A.rows_of(a.mine/f'curve-{faces}.npz')
            n = 518 if faces == 'real' else 300
            m = combo.face(c['face'], c['model'])
            reads = (c['admitted'] == 1) & (m >= 0)
            hit, bad = reads & (abs(c['rate']-c['bpm']) <= 5), reads & (c['v04'] < 0) & ((c['truth'] < 0) | (abs(c['rate']-c['truth']) > 10))
            # The fine frequency was not stored. The lamp's own rate stands in for it where the lamp is read, the proposed rate elsewhere.
            hz = np.where(hit, c['bpm'], c['rate'])/60
            use = np.flatnonzero(hit | bad)
            jobs = [(faces, *str(c['cell'][k]).rsplit(' ', 1), int(k) % n, int(c['rate'][k]), float(hz[k])) for k in use]
            stop = np.zeros((len(m), 2, len(A.SHARES)), bool)
            stop[use] = np.array(pool.map(_colour, jobs, 16)) >= A.LIMIT8
            made = {}
            for cell in dict.fromkeys(c['cell'].tolist()):
                k = c['cell'] == cell
                made[cell] = dict(read_by_v012=int((k & hit).sum()), **{name: dict(stopped_percent=[share(stop[k & hit, b, s]) if (k & hit).sum() >= 30 else None for s in range(len(A.SHARES))], added_bad=[int((k & bad & ~stop[:, b, s]).sum()) for s in range(len(A.SHARES))],
                                                                                   added_bad_with_the_spatial_limit=[int((k & bad & ~stop[:, b, s] & (c['common'] <= .90)).sum()) for s in range(len(A.SHARES))]) for b, name in ((0, 'calm'), (1, 'busy'))})
            out['curve'][faces] = dict(wall_shares=list(map(str, A.SHARES)), cells=made)
        out['cells'] = {}
        for group in (g for g in A.GROUPS if g[:2] in ('LS', 'LP')):
            cells, total = A.by_cell(a.mine/f'cells-{group}.npz'), {}
            for cell, r in cells.items():
                m = combo.face(r['z'], r['model'])
                bad = np.flatnonzero((r['v04'] < 0) & (r['admitted'] == 1) & (m >= 0) & ((r['truth'] < 0) | (abs(r['rate']-r['truth']) > 10)))
                left = np.array(pool.map(_cell, [(group, cell, int(i), float(r['hz'][i])) for i in bad], 16) or [0.]) < A.LIMIT8
                left = left[:len(bad)]
                total[cell] = [int(left.sum()), int((left & (r['common'][bad] <= .90)).sum())]
            size = 518 if group[1] == 'P' else 300
            out['cells'][group] = dict(added_bad=sum(v[0] for v in total.values()), worst_cell_percent=round(100*max(v[0] for v in total.values())/size, 1), with_the_spatial_limit=sum(v[1] for v in total.values()),
                                       worst_cell_with_it_percent=round(100*max(v[1] for v in total.values())/size, 1), windows=size*len(total))
    return out


def both_c8(mix, seen, bpm):
    """C8 as locked and on colour, at a whole BPM."""
    rate = int(round(bpm))
    return A.wall_values(mix, A.bands(mix)[rate-2:rate+3], seen, rate, bpm/60)[1], colour_c8(mix, seen, bpm/60)


def _anchor(job):
    """A lamp of the locked curve on which v0.4 gives a bad reading: C8 at that reading for every wall share, calm and busy."""
    faces, colour, strength, i, reading = job
    rng = A.stream('curve', faces, colour, strength, i)
    if faces == 'real':
        w = A._held[i]
        x, wall, truth = w['x'], w['wall'], w['label']
    else:
        x, wall, truth = A.still(rng, i % 4 == 3), A.quiet(rng), None
    lamp = A.Lamp(rng, A.COLOURS[colour], A.STRENGTH[strength], truth)
    mix, busy = A.relative(lamp.on_face(x))[1].mean(1), A.passer_by(wall, rng, lamp.bpm)
    return [[both_c8(mix, A.view(lamp.on_wall(b, s)), reading) for s in A.SHARES] for b in (wall, busy)]


def cmd_anchor(a):
    held, decided = A.usable(a.held), decisions(a)
    old, same = A.replayed(a.v12, a.repo)
    if not all(same.values()):
        raise SystemExit('Not the published checkpoints')
    combo = A.Combination(A.models(a.held), old)
    out, cost, fit = {}, dict(right=[], off=[], large=[]), []
    for i, w in enumerate(held):
        r = decided[key(w)]
        if r['v04'] is not None:
            error, mix = abs(r['v04']-r['label']), A.relative(w['x'])[1].mean(1)
            other = np.mean([[c >= A.LIMIT8 for c in both_c8(mix, A.view(held[q]['wall']), r['v04'])] for q in A.strangers(i, held, 20, A.stream('strangers', i))], 0)
            cost['right' if error <= 5 else 'large' if error > 10 else 'off'].append((w['codec'], *(c >= A.LIMIT8 for c in both_c8(mix, A.view(w['wall']), r['v04'])), *other))
    for name, v in cost.items():
        out[f'v0.4 readings, {dict(right="within 5 BPM", off="6 to 10 BPM off", large="over 10 BPM off")[name]}'] = dict(readings=len(v), withheld=int(sum(r[1] for r in v)), withheld_by_colour=int(sum(r[2] for r in v)),
            by_encode={c: [int(sum(r[1] for r in v if r[0] == c)), int(sum(r[2] for r in v if r[0] == c)), sum(r[0] == c for r in v)] for c in A.CODECS}, expected_with_walls_of_others=[round(sum(r[3] for r in v), 1), round(sum(r[4] for r in v), 1)])
    # One rule: a reading of v0.4 or a release of v0.12's head is withheld when C8 at its own rate reaches the limit
    for w in held:
        r, mix, seen = decided[key(w)], A.relative(w['x'])[1].mean(1), A.view(w['wall'])
        margin = float(combo.face([r['z']], [r['fold']])[0]) if r['admitted'] else -1.
        new = r['rate'] if r['v04'] is None and margin >= 0 else None
        anchor = r['v04'] is not None and both_c8(mix, seen, r['v04'])[0] >= A.LIMIT8
        fit.append(dict(codec=w['codec'], label=r['label'], person=w['rank'], v04=r['v04'], one_rule=None if anchor else r['v04'] if r['v04'] is not None else new if r['c8'] < A.LIMIT8 else None,
                        with_the_spatial_limit=None if anchor else r['v04'] if r['v04'] is not None else new if r['c8'] < A.LIMIT8 and r['common'] <= .90 else None))
    count = lambda rows, k: dict(accepted=sum(r[k] is not None for r in rows), within5=sum(r[k] is not None and abs(r[k]-r['label']) <= 5 for r in rows), over10=sum(r[k] is not None and abs(r[k]-r['label']) > 10 for r in rows),
                                 people=len({r['person'] for r in rows if r[k] is not None}))
    out['on FIT'] = {k: {**{c: count([r for r in fit if r['codec'] == c], k) for c in A.CODECS}, 'all': count(fit, k)} for k in ('v04', 'one_rule', 'with_the_spatial_limit')}
    out['lamps'] = {}
    with multiprocessing.get_context('spawn').Pool(a.workers, A._share, ({}, A.lean(held))) as pool:
        for faces in ('real', 'still'):
            c = A.rows_of(a.mine/f'curve-{faces}.npz')
            n = 518 if faces == 'real' else 300
            bad = np.flatnonzero((c['v04'] >= 0) & ((c['truth'] < 0) | (abs(c['v04']-c['truth']) > 10)))
            got = np.array(pool.map(_anchor, [(faces, *str(c['cell'][k]).rsplit(' ', 1), int(k) % n, int(c['v04'][k])) for k in bad], 16)) < A.LIMIT8        # rows, background, share, kind
            made = {}
            for cell in dict.fromkeys(c['cell'].tolist()):
                k = c['cell'][bad] == cell
                e = c['cell'] == cell
                m12 = combo.face(c['face'][e], c['model'][e])
                fresh = (c['v04'][e] < 0) & (c['admitted'][e] == 1) & (m12 >= 0) & ((c['truth'][e] < 0) | (abs(c['rate'][e]-c['truth'][e]) > 10))
                pass_, flat = c['c8'][e] < A.LIMIT8, c['common'][e] <= .90
                made[cell] = dict(windows=n, bad_readings_of_v04=int(k.sum()), left={b: [int(v) for v in got[k][:, m, :, 0].sum(0)] for m, b in ((0, 'calm'), (1, 'busy'))}, left_by_colour=[int(v) for v in got[k][:, 0, :, 1].sum(0)],
                                  added_by_releases={b: [int((fresh & pass_[:, m, q]).sum()) for q in range(len(A.SHARES))] for m, b in ((0, 'calm'), (1, 'busy'))},
                                  added_with_the_spatial_limit={b: [int((fresh & flat & pass_[:, m, q]).sum()) for q in range(len(A.SHARES))] for m, b in ((0, 'calm'), (1, 'busy'))})
            out['lamps'][faces] = dict(wall_shares=list(map(str, A.SHARES)), cells=made)
    return out


def cmd_ceiling(a):
    """C8 between the face and a copy of its own swing at the proposed rate, on a wall without any noise."""
    held, decided = A.usable(a.held), decisions(a)
    out = {}
    for name, pick in (('right picks', True), ('right readings', False)):
        top = []
        for w in held:
            r = decided[key(w)]
            if not (r['admitted'] and abs(r['rate']-r['label']) <= 5 and (r['v04'] is None) == pick):
                continue
            mix = A.relative(w['x'])[1].mean(1)
            full, bpm = np.fft.fft(mix, axis=0), np.fft.fftfreq(600, 1/30)*60
            copy = 2*np.fft.ifft(full*(abs(bpm-r['rate']) <= 6)[:, None], axis=0).real
            top.append(A.wall_values(mix, A.bands(mix)[r['rate']-2:r['rate']+3], A.view(120*(1+copy)), r['rate'], r['hz'])[1])
        out[name] = dict(windows=len(top), highest_possible_c8=A.five(top, 2), below_the_limit=int((np.array(top) < A.LIMIT8).sum()))
    return out


def cmd_tiles(a):
    import av
    import video_v14 as V
    index = json.loads(a.index.read_text())
    (a.mine/'tiles').mkdir(exist_ok=True)
    for rank in a.rank:
        if rank not in A.FIT:
            raise SystemExit('Not a FIT rank')
        with tempfile.TemporaryDirectory(dir=a.mine) as folder:           # the video is gone when this block ends
            path = Path(folder)/'v.avi'
            V.fetch(index[str(rank)], path)
            with av.open(str(path)) as f:
                keyframes = [k for k, q in zip(range(8*598), f.demux(video=0)) if q.is_keyframe]
            rows = [(w['sums'], w['counts'], [np.full(4, np.nan) if b is None else b for b in w['boxes']]) for _, w in V.read_video(path, V.MAIN, False)]
        np.savez(a.mine/'tiles'/f'{rank}.npz', sums=np.array([r[0] for r in rows], np.float32), counts=np.array([r[1] for r in rows], np.float32), boxes=np.array([r[2] for r in rows]), keyframes=np.array(keyframes))
    return dict(people=len(a.rank), videos_left=len(list(a.mine.rglob('*.avi'))))


def cmd_origin(a):
    held, decided, files, more = A.usable(a.held), decisions(a), videos(a), {r: A.rows_of(a.mine/'tiles'/f'{r}.npz') for r in A.FIT}
    out, spread, noise = {}, {'over the limit': [], 'the others': []}, []
    column, line = np.tile(np.arange(12), 6), np.repeat(np.arange(6), 12)
    for w in held:
        if w['codec'] != 'avi':
            continue
        t, f, r, j = more[w['rank']], files[w['rank']], decided[key(w)], w['window']
        tiles, solid = f['avi:tiles'][j], (t['counts'][j] >= 64).all(0)
        colour = t['sums'][j]/np.maximum(t['counts'][j], 1)[..., None]
        on = lambda k: A.relative(A.lerp(A.T, np.arange(598)/29.9, colour[:, k].astype(float)))[1]
        rel = {k: on(k) for k in np.flatnonzero(solid)}
        patch = [k for k in rel if tiles[k]]
        if len(patch) < 4:
            continue
        # noise: one tile, the whole patch, and what independent tiles would leave after averaging
        weight = t['counts'][j].mean(0)
        single = np.array([rel[k][:, 1].std() for k in patch])
        whole = A.view(w['wall'])['rel'][:, 1].std()
        alone = math.sqrt(float(((weight[patch]*single)**2).sum()))/weight[patch].sum()
        beat = np.zeros(598)
        beat[[k % 598 for k in t['keyframes'] if k//598 == j]] = 1
        jumps = abs(np.diff(w['raw_wall'].mean(1)))/w['raw_wall'].mean()
        at_key = np.array([k-1 for k in np.flatnonzero(beat) if k > 0], int)
        noise.append(dict(tile=100*np.median(single), patch=100*whole, independent=100*alone, keyframes=int(beat.sum()), at_key=100*float(np.median(jumps[at_key])) if len(at_key) else np.nan, elsewhere=100*float(np.median(np.delete(jumps, at_key))),
                          largest_step_at_key=bool(len(at_key) and jumps.argmax() in set(np.concatenate([at_key-1, at_key, at_key+1]).tolist()))))
        if not (r['admitted'] and abs(r['rate']-r['label']) <= 5):
            continue
        mix = A.relative(w['x'])[1].mean(1)
        face = A.segments(mix, 8, r['hz'])[:, 1:2]
        swing = {k: complex((A.segments(v[:, 1:2], 8, r['hz'])*face.conj()).sum()/A.power(face)) for k, v in rel.items()}
        box = np.nanmean(t['boxes'][j], 0)
        in_step = lambda v: float(np.mean([abs(math.degrees(np.angle(q))) < 45 for q in v])) if v else np.nan
        middle = box[0]+box[2]/2
        away = {k: abs((column[k]+.5)*640/12-middle)/box[2] for k in patch}                               # distance from the face in face widths
        half = np.median(list(away.values()))
        body = [k for k in rel if not tiles[k] and f['avi:by_tile'][j][k] > .5 and (line[k]+.5)*80 > box[1]+box[3]]
        spread['over the limit' if r['c8'] >= A.LIMIT8 else 'the others'].append(dict(person=w['rank'], tiles=len(patch), in_step=in_step([swing[k] for k in patch]), near=np.median([swing[k].real for k in patch if away[k] <= half]),
                                                                                     far=np.median([swing[k].real for k in patch if away[k] > half]) if any(v > half for v in away.values()) else np.nan,
                                                                                     body=np.median([swing[k].real for k in body]) if body else np.nan, same=np.median([swing[k].real for k in patch])))
    for name, v in spread.items():
        count = lambda test: sum(bool(test(r)) for r in v)
        out[name] = dict(windows=len(v), people=len({r['person'] for r in v}), at_least_80_percent_of_the_tiles_in_step=count(lambda r: r['in_step'] >= .8), at_most_half_in_step=count(lambda r: r['in_step'] <= .5),
                         stronger_near_the_person_by_half=count(lambda r: r['near'] > 1.5*abs(r['far'])), about_equal_near_and_far=count(lambda r: r['far'] > 0 and 1/1.5 <= r['near']/r['far'] <= 1.5),
                         clothes_in_view=count(lambda r: not np.isnan(r['body'])), clothes_swing_like_the_wall=count(lambda r: r['body'] > 0 and 1/1.5 <= r['same']/r['body'] <= 1.5))
    q = lambda k: A.five([n[k] for n in noise if not np.isnan(n[k])], 3)
    out['noise_of_the_wall_in_percent'] = dict(windows=len(noise), one_tile=q('tile'), whole_patch=q('patch'), if_tiles_were_independent=q('independent'), keyframes_per_window=two(np.median([n['keyframes'] for n in noise])),
                                               jump_at_a_keyframe=q('at_key'), jump_elsewhere=q('elsewhere'), windows_whose_largest_step_is_at_a_keyframe=sum(n['largest_step_at_key'] for n in noise))
    return out


def cmd_whatif(a):
    """The held paired file with other readings in the candidate's place, through the audit and the gates at 657ffef. J is a clean clone of it."""
    decided, walls, trial = decisions(a), {key(w): w for w in A.usable(a.held)}, A.work(a.held)
    old, same = A.replayed(a.v12, a.repo)
    if not all(same.values()):
        raise SystemExit('Not the published checkpoints')
    combo, out = A.Combination(A.models(a.held), old), {}
    controls = {(r['kind'], r['seed']): r for r in A.load(a.mine/'score.json')['suites']['controls']}

    def released(r, model, one):
        """v0.12's release for a window or a control. Controls have no wall, so no veto applies to them."""
        if not r['admitted'] or one and r['common'] > .90:
            return None
        margin = combo.margins([r['z']], [model], [r['c8']], 'coherence' if one else 'frozen')[0]
        return r['rate'] if margin >= 0 else None
    for name, one in (('v0.15 as proposed', False), ('one rule for every reading, spatial limit for releases', True)):
        pairs = A.load(trial/'pairs.json')
        for p in pairs['windows']:
            k = p['participant'], p['codec'], p['window']
            r = decided[k]
            if r['usable']:
                p['v07'] = released(r, r['fold'], one) if r['v04'] is None else r['v04']
                if one and r['v04'] is not None:
                    w = walls[k]
                    p['v07'] = None if both_c8(A.relative(w['x'])[1].mean(1), A.view(w['wall']), r['v04'])[0] >= A.LIMIT8 else r['v04']
        for q in pairs['controls']:
            r = controls[q['kind'], q['seed']]
            q['v07'] = released(r, 'full', one) if r['v04'] is None else r['v04']
        with tempfile.TemporaryDirectory(dir=a.mine) as folder:
            root = Path(folder)/'.private/root'
            (root/'ratchet/evidence').mkdir(parents=True)
            (root/'pairs.json').write_text(json.dumps(pairs))
            files = [v for n in A.MODELS for v in ('--checkpoint', f'{n}={trial}/checkpoints/{n}.npz')]
            subprocess.run([sys.executable, str(a.judge/'temporal_audit/v07.py'), 'pairs', str(root/'pairs.json'), '--out', str(root/'audit'), *files], capture_output=True)
            (root/'ratchet/evidence/whatif.json').write_bytes(next((root/'audit').glob('public-*.json')).read_bytes())
            manifest = dict(A.load(a.held/'run/ratchet/trials/v0.14.json'), id='whatif', version='whatif', evidence=[dict(path='ratchet/evidence/whatif.json')])
            (root/'whatif.json').write_text(json.dumps(manifest))
            told = json.loads(subprocess.run([sys.executable, str(a.judge/'ratchet/ratchet.py'), '--root', str(root), 'score', str(root/'whatif.json')], capture_output=True, text=True).stdout)
        card = {c: {k: v['candidate'][k] for k in ('accepted', 'within5', 'over10')} for c, v in told['scorecard']['encodes'].items()}
        out[name] = dict(gates_passed=sum(g['status'] == 'pass' for g in told['gates']), gates=len(told['gates']), failed=told['failed'], encodes=card)
    return out


def cmd_flicker(a):
    """Light on a 50 Hz mains swings at 100 Hz. At 30 frames per second that shows up as 10 Hz."""
    held, decided, rows = A.usable(a.held), decisions(a), []
    label = {}
    for r in decided.values():
        if r['codec'] == 'avi':
            label.setdefault(r['participant'], {})[r['window']] = r['label']
    for w in held:
        g, r = w['raw_wall'].mean(1), decided[key(w)]
        step = np.diff(g)/g.mean()
        p, f = abs(np.fft.rfft((step-step.mean())*np.hanning(len(step))))**2, np.fft.rfftfreq(len(step), 1/29.9)
        fast = f > 3
        three = A.average(g, 3)
        drift = A.average(g, 45)
        others = [v for j, v in label[w['rank']].items() if j != w['window']]
        rows.append(dict(person=w['rank'], jumps=100*float(np.median(abs(step))) > .5, mains=9.8 <= f[fast][p[fast].argmax()] <= 10.2, unsteady=100*abs(three[6:]-three[:-6]).max()/g.mean() > 1 or 100*(drift.max()-drift.min())/g.mean() > 5,
                         hot=bool(r['admitted'] and abs(r['rate']-r['label']) <= 5 and r['c8'] >= A.LIMIT8), own_rate=abs(w['label']-float(np.median(others))) <= 10))
    lit, rest = [r for r in rows if r['jumps'] and r['mains']], [r for r in rows if not (r['jumps'] and r['mains'])]
    describe = lambda v: dict(windows=len(v), people=len({r['person'] for r in v}), unsteady=sum(r['unsteady'] for r in v), face_and_wall_locked_at_the_right_rate=sum(r['hot'] for r in v))
    hot = [r for r in rows if r['hot']]
    return dict(wall_jumps_by_half_a_percent_per_frame_or_more=sum(r['jumps'] for r in rows), with_mains_flicker=describe(lit), without=describe(rest), locked_windows=len(hot), whose_contact_rate_fits_the_persons_other_windows=sum(r['own_rate'] for r in hot))


_shared = {}


def _hold(stored, old):
    _shared.update(stored=stored, old=old)


def _lit(job):
    """One lit window through v0.4, v0.12's head and the frozen veto. Returns reading, margin and penalty, or None without a face signal."""
    name, colours, wall = job
    x = A.regular(np.arange(598)/29.9, colours, set())
    if x is None:
        return None
    combo, model = A.Combination(_shared['stored'], _shared['old']), _shared['stored'][name]
    made = A.analyse(x)
    v04, _ = A.read_v04(made['whole'], model['ranker'])
    rate, hz, face, admitted = A.evidence(made, model['ranker'])
    seen = A.view(on_grid(wall))
    v, c8 = A.beside_wall(made, seen, rate, hz)
    z = [np.concatenate([face, v])]
    own = 0. if v04 is None else both_c8(made['mix'], seen, v04)[0]
    return -1 if v04 is None else v04, rate, admitted, float(combo.face(z, [name])[0]), float(combo.penalty(z, [name])[0]), c8, made['whole']['common'], own


def cmd_pixels(a):
    held, stored, files = {key(w) for w in A.usable(a.held)}, A.models(a.held), videos(a)
    old, same = A.replayed(a.v12, a.repo)
    if not all(same.values()):
        raise SystemExit('Not the published checkpoints')
    lights, jobs, notes = ('green', 'magenta', 'cyan', 'white'), [], []
    for rank, f in files.items():
        ppg = np.load(a.held/'fit'/f'{rank}.npy', allow_pickle=False)
        for n in lights:
            for j, lamp in enumerate(f[f'lamp:{n}']):
                (bpm, size, part), wave, colour = lamp[:3], lamp[3:], np.array(A.COLOURS[n])
                for how, codec in (('pixels', 'avi'), ('28', '28'), ('43', '43')):
                    if (rank, codec, j) not in held:
                        continue
                    laid = f[f'{codec}:face'][j]*(1+size*wave[:, None, None]*colour), f[f'{codec}:wall'][j]*(1+size*part*wave[:, None]*colour)
                    through = f[f'lit:{n}:{how}:face'][j].astype(float), f[f'lit:{n}:{how}:wall'][j].astype(float)
                    for way, (x, w) in (('traces', laid), ('pixels', through)):
                        jobs.append((f'fold{rank % 4}', x, w))
                        notes.append((how, way, n, size, part, bpm, A.contact(ppg, j)[1]))
    with multiprocessing.get_context('spawn').Pool(a.workers, _hold, (stored, old)) as pool:
        rows = [(n, d) for n, d in zip(notes, pool.imap(_lit, jobs, 8))]
    out = {}
    for how, name in (('pixels', 'no new encoding'), ('28', 'CRF 28'), ('43', 'CRF 43')):
        out[name] = {}
        for way in ('traces', 'pixels'):
            here = [(n, d) for n, d in rows if n[0] == how and n[1] == way]
            seen = [(n, d) for n, d in here if d]
            reads = [(n, d) for n, d in seen if d[2] and d[3] >= 0 and abs(d[1]-n[5]) <= 5]                     # v0.12's head reads the lamp
            bad = [(n, d) for n, d in seen if d[0] < 0 and d[2] and d[3] >= 0 and abs(d[1]-n[6]) > 10]
            left = [(n, d) for n, d in bad if d[4] <= d[3]]
            wrong = [(n, d) for n, d in seen if d[0] >= 0 and abs(d[0]-n[6]) > 10]                               # v0.4's own bad readings
            rule = [n for n, d in wrong if d[7] < A.LIMIT8]+[n for n, d in bad if d[5] < A.LIMIT8 and d[6] <= .90]
            out[name][way] = dict(windows=len(here), usable=len(seen), head_reads_the_lamp=len(reads), of_these_stopped_percent=share([d[4] > d[3] for _, d in reads]),
                                  by_wall_share={str(p): dict(read=len(v := [d for n, d in reads if n[4] == p]), stopped_percent=share([d[4] > d[3] for d in v])) for p in (.06, .12, .25, .5)},
                                  added_bad_without_a_veto=len(bad), added_bad=len(left), added_bad_with_the_spatial_limit=sum(d[6] <= .90 for _, d in left),
                                  bad_readings_of_v04=len(wrong), bad_readings_with_one_rule_for_all=len(rule), one_rule_by_cell={f'face {100*s:g}%, share {p}': [sum(n[3:5] == (s, p) for n, _ in wrong), sum(n[3:5] == (s, p) for n in rule), sum(n[3:5] == (s, p) for n, _ in here)] for s in (.005, .02) for p in (.06, .12, .25, .5)})
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('tiles')
    p.add_argument('rank', type=int, nargs='+')
    p.add_argument('--mine', type=Path, required=True)
    p.add_argument('--index', type=Path, required=True)
    for name in ('cause', 'couple', 'better', 'ceiling', 'origin', 'flicker', 'colour', 'anchor', 'whatif', 'pixels'):
        p = sub.add_parser(name)
        p.add_argument('held', type=Path)
        p.add_argument('--mine', type=Path, required=True)
        if name == 'whatif':
            p.add_argument('--judge', type=Path, required=True)
        if name in ('better', 'colour', 'anchor', 'whatif', 'pixels'):
            p.add_argument('--v12', type=Path, required=True)
            p.add_argument('--repo', type=Path, required=True)
        if name in ('colour', 'anchor', 'pixels'):
            p.add_argument('--workers', type=int, default=2)
    a = parser.parse_args()
    print(json.dumps(globals()['cmd_'+a.command](a), indent=1, default=lambda v: v.item()))


if __name__ == '__main__':
    main()
