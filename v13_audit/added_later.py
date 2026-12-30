"""Checks added after the locked results of the v0.13 audit were known. They explain, they decide nothing. Prints counts only.

    colour  H --mine P                        where real blood lies between the colours the training called pulse and no pulse,
                                              and how well colour alone can do when it is measured instead of assumed
    contact H                                 the colour of blood once more, locked to the contact trace instead of to green, on windows
                                              chosen without v0.4
    paint   H --mine P                        the same real pulses in four colours, through the stored heads
    bars    H --repo R --mine P               the stored v0.13 scores against the published v0.12 thresholds
    vetoes  --mine P                          which part of the vetoes proposed for v0.14 costs the real pulses
    recipe  --source S --binary B --arm A     the locked training code on invented people whose blood has the colour measured in FIT,
                                              with the training colours as locked and corrected
    steps   --source S --binary B --arm A     from v0.12 to v0.13 on the invented people of check M, one change at a time

Nothing is fitted on FIT. The locked harness audit_v13.py stays as frozen at f96e28b.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import types

import numpy as np

import audit_v13 as A

IMPLANTED = (.20, .45), (.18, .55)                                       # red/green and blue/green of the author's training pulses


def right_windows(a):
    """FIT windows with a right rate: read by v0.4, or withheld by it and admitted to the head."""
    mine = {(r['participant'], r['codec'], r['window']): r for r in A.load(a.mine/'score.json')['windows']}
    for w in A.recordings(a.held/'cache'):
        r = mine[w['rank'], w['codec'], w['window']]
        if w['x'] is None:
            continue
        rate = r['v04'] if r['v04'] is not None else r['rate'] if r['admitted'] else None
        if rate is not None and abs(rate-r['label']) <= 5:
            yield w, r


def colour_at(x, rate):
    return A.ratios(A.amplitude(x, rate).mean(1))[1:]


def cmd_colour(a):
    rows, lamps = [], {k: [] for k in A.PAIRED}
    for w, r in right_windows(a):
        size, red, blue = A.ratios(A.amplitude(w['x'], w['label']).mean(1))
        rows.append((w['rank'], red, blue, r['v04'] is None))
        rng = A.stream('later', w['rank'], w['codec'], w['window'])        # a lamp of the same strength on the same face at another rate
        other = rng.uniform(60, 150)
        while min(abs(other-k*w['label']) for k in (.5, 1, 2)) < 20:
            other = rng.uniform(60, 150)
        beat, region, rate = A.wave(rng, other), rng.uniform(.6, 1, (3, 1)), int(round(other))
        gain = A.ratios(A.amplitude(np.ones((600, 3, 3))*100*(1+.001*beat[:, None, None]*region), rate).mean(1))[0]/.001
        for name, colour in A.PAIRED.items():
            lamps[name].append((w['rank'], *colour_at(w['x']*(1+size/gain*beat[:, None, None]*region*(np.array(colour)/colour[1])), rate)))
    who, red, blue, silent = (np.array(v) for v in zip(*rows))
    (r0, r1), (b0, b1) = IMPLANTED
    to_pulse = np.hypot(red-np.clip(red, r0, r1), blue-np.clip(blue, b0, b1))
    to_cyan = np.hypot(red-np.clip(red, .15/1.15, .65/1.15), blue-1)       # the training's cyan lamps, labelled "no pulse"

    def outside(v, person):
        """Distance from the middle of other people's blood, in their own spread. Two medians and two spreads, nothing else."""
        p = who != person
        mid, spread = (np.array([f(red[p]), f(blue[p])]) for f in (np.median, lambda q: 1.4826*np.median(abs(q-np.median(q)))))
        return float(np.hypot(*((np.array(v)-mid)/spread)))
    blood = [-outside((x, y), p) for p, x, y in zip(who, red, blue)]
    share = lambda m: round(100*float(np.mean(m)), 1)

    def kept(real, light):
        """Percent of real pulses above a bar that 5% and 1% of the lamps clear."""
        light, real = np.sort(light)[::-1], np.asarray(real)
        return {f'{p}% of lamps pass': share(real > light[int(p/100*len(light))]) for p in (5, 1)}
    two_sided = {k: [-outside(v[1:], v[0]) for v in vs] for k, vs in lamps.items()}
    return dict(
        right_windows=len(rows), blood_inside_the_implanted_colours_percent=share(to_pulse == 0), nearer_to_the_cyan_lamps_than_to_the_implanted_pulses_percent=share(to_cyan < to_pulse),
        of_the_withheld_ones=dict(windows=int(silent.sum()), nearer_to_cyan_percent=share((to_cyan < to_pulse)[silent])), blue_swings_more_than_green_percent=share(blue > 1),
        auc_of_measured_colour={k: A.auc(blood, v) for k, v in two_sided.items()}, auc_of_red_to_green_alone={k: A.auc(-red, [-v[1] for v in vs]) for k, vs in lamps.items()},
        real_pulses_kept_by_measured_colour={k: kept(blood, v) for k, v in two_sided.items()},
        real_pulses_kept_by_red_to_green_alone={k: kept(-red, [-v[1] for v in vs]) for k, vs in lamps.items()})


def cmd_contact(a):
    """Noise that does not follow the heart drops out of a product with the contact trace. Windows count if their green swing follows that trace."""
    got = {'original': [], 'compressed': []}
    seen = 0
    for w in A.recordings(a.held/'cache'):
        if w['x'] is None:
            continue
        seen += 1
        ppg, at = np.load(a.held/'cache'/f'{w["rank"]}.npy', allow_pickle=False), slice(w['label']-2, w['label']+3)
        trace = A.lerp(np.arange(600)/30+20*w['window'], np.arange(len(ppg))/29.9, ppg)
        heart = A.fourier((trace-trace.mean())*A.hann(600))[at]
        face = A.amplitude(w['x'], w['label']).mean(1)
        lock = (face*heart.conj()[:, None]).sum(0)
        if abs(lock[1])**2 >= .8*A.power(face[:, 1])*A.power(heart):
            got['original' if w['codec'] == 'avi' else 'compressed'].append([(lock[c]*lock[1].conj()).real/abs(lock[1])**2 for c in (0, 2)])
    five = lambda v: {f'p{q}': round(float(np.percentile(v, q)), 2) for q in (10, 25, 50, 75, 90)}
    (r0, r1), (b0, b1) = IMPLANTED
    out = dict(usable_windows=seen)
    for k, v in {**got, 'all': got['original']+got['compressed']}.items():
        v = np.array(v)
        out[k] = dict(windows=len(v), red_green=five(v[:, 0]), blue_green=five(v[:, 1]), bluer_than_the_implanted_range_percent=round(100*float((v[:, 1] > b1).mean()), 1),
                      inside_the_implanted_range_percent=round(100*float(((v[:, 0] >= r0) & (v[:, 0] <= r1) & (v[:, 1] >= b0) & (v[:, 1] <= b1)).mean()), 1))
    return out


PAINT = {"the training's pulse colour": (.325, 1, .365), 'the median blood of FIT': (.27, 1, .80), 'the green lamp': (.7, 1.3, .7), 'pure green light': (.2, 1.3, .2)}


def painted(x, rate, colour):
    """The same green pulse, with red and blue of the pulse band replaced by a fixed share of it. Everything outside the band stays."""
    base = np.maximum(A.average(x, 45), 1)
    rel = x/base-1
    f = np.fft.rfft(rel, axis=0)
    bpm = np.arange(len(f))*3
    band = (abs(bpm-rate) <= 9) | (abs(bpm-2*rate) <= 9)
    tint = np.array(colour)/colour[1]
    f[band] = f[band][:, :, 1:2]*tint
    return base*(1+np.fft.irfft(f, 600, axis=0))


def cmd_paint(a):
    stored, out = A.models(a.held), {}
    windows = list(right_windows(a))
    for name, colour in {'as recorded': None, **PAINT}.items():
        made = {'withheld by v0.4': [], 'read by v0.4': []}
        for w, r in windows:
            x = w['x'] if colour is None else painted(w['x'], w['label'], colour)
            d = A.judged(A.analyse(x), stored[f'fold{w["rank"] % 4}'])
            made['withheld by v0.4' if r['v04'] is None else 'read by v0.4'].append((d['admitted'] and abs(d['rate']-w['label']) <= 5, d['margin']))
        out[name] = {k: dict(windows=len(v), admitted_and_right=sum(ok for ok, _ in v), pass_the_threshold=sum(ok and m >= 0 for ok, m in v),
                             median_margin=round(float(np.median([m for ok, m in v if ok])), 2)) for k, v in made.items()}
    return out


def cmd_bars(a):
    """What would the v0.13 heads release at the thresholds of v0.12? Those come from the published results file."""
    new = {k: v['level'] for k, v in A.load(A.work(a.held)/'fit.json').items()}
    old = {k: v['level'] for k, v in json.loads(A.published(a.repo, 'v12/evidence/results.json'))['fits'].items()}
    lower, mine = {k: new[k]-old[k] for k in new}, A.load(a.mine/'score.json')
    out = [r for r in mine['windows'] if r['usable'] and r['v04'] is None and r['admitted'] and r['margin']+lower[r['fold']] >= 0]
    inputs = [(r, lower['full' if 'kind' in r else f'fold{r["participant"] % 4}']) for v in mine['suites'].values() for r in v if r['admitted']]
    read = lambda tones: sum(r['margin']+d >= 0 for r, d in inputs if (r.get('kind') in A.POSITIVE) == tones)
    failed, severe, cells = [], 0, 0
    for g in ('LS', 'LR', 'LP', 'SH', 'NB'):
        for c, r in A.by_cell(a.mine/f'cells-{g}.npz').items():
            s = A.counted(dict(r, margin=r['margin']+np.array([lower[str(m)] for m in r['model']])))
            cells, severe = cells+1, severe+(s['added'] >= .05*s['windows'])
            failed += [] if A.passes(g, c, s) else [f'{g} {c}']
    score = [r['margin']+new[r['fold']] for r in mine['windows'] if r['usable'] and r['v04'] is None and r['admitted'] and abs(r['rate']-r['label']) <= 5]
    return dict(right_picks=len(score), their_median_score=round(float(np.median(score)), 2), released={k: sum(A.side(abs(r['rate']-r['label'])) == k for r in out) for k in ('within5', '6to10', 'over10')}, negatives_read_by_the_head=read(False), tones_read_by_the_head=read(True),
                cells=cells, cells_failed=failed, severe=severe)


def cmd_vetoes(a):
    """Percent that pass each veto alone, for right picks and for weak lamps read at the lamp's rate."""
    at = A.NAMES.index

    def share(z):
        z = np.asarray(z)
        value = lambda name: z[:, at(name)]
        strength = (value('phys_red_bound') == 0) & (value('phys_lum_bound') == 0)
        red, blue, step, half = value('hb_gr_margin') > 0, value('hb_gb_margin') > 0, value('hb_signed_lum_coh') > 0, value('subharm_dom') >= 0
        cells = dict(red_below_green=red, blue_below_green=blue, in_step=step, strength=strength, half_rate=half, all_of_them=red & blue & step & strength & half, red_and_strength_only=red & strength)
        return dict(rows=len(z), **{k: round(100*float(v.mean()), 1) for k, v in cells.items()})
    picks = [r for r in A.load(a.mine/'score.json')['windows'] if r['usable'] and r['admitted'] and abs(r['rate']-r['label']) <= 5]
    out = {'right picks withheld by v0.4': share([r['z'] for r in picks if r['v04'] is None]), 'right picks v0.4 reads': share([r['z'] for r in picks if r['v04'] is not None])}
    cells = [A.by_cell(a.mine/f'cells-{g}.npz') for g in ('LR', 'LP')]
    for c in (c for c in A.LAMPS if c.endswith('weak')):
        out[c] = share(np.concatenate([g[c]['z'][(g[c]['admitted'] == 1) & (abs(g[c]['rate']-g[c]['bpm']) <= 5)] for g in cells]))
    return out


# Colours measured in FIT, as published quantiles: red/green 0.13 to 0.49, blue/green 0.57 to 1.22 between the quartiles
def blood_like_fit(rng):
    return np.array([np.clip(rng.normal(.27, .12), .02, .60), 1., np.clip(rng.normal(.80, .22), .40, 1.35)])


def cmd_recipe(a):
    adapter, _, _ = A.author(a.source)
    if A.digest(a.binary) != A.BINARY:
        raise SystemExit('Not the pinned trainer')
    adapter.measured = lambda tasks: map(adapter.measure, tasks)
    contrast = adapter.contrast
    if a.arm == 'corrected':
        theirs, pulse_wave = contrast.sample_lamp_colour, contrast.pulse_wave                 # slow hearts keep the author's colour

        def recoloured(rng):
            """The author's implanted pulse with blood of the measured colour."""
            rate, wave = pulse_wave(rng)
            c = blood_like_fit(rng)
            return rate, wave[:, :, 1:2]*c
        contrast.pulse_wave = recoloured

        def clear_of_blood(rng):
            """No lamp twin inside the measured colours of blood. Such light cannot be told apart on the face."""
            while True:
                c = np.asarray(theirs(rng), float)
                s = -c if c.sum() < 0 else c
                if not (s[1] > 0 and s[0]/s[1] <= .51 and .36 <= s[2]/s[1] <= 1.24):
                    return c
        contrast.sample_lamp_colour = clear_of_blood
    rows = []
    for rank in range(4000, 4028):
        for c in A.CODECS:
            for j in range(8):
                rng = A.stream('fit-like', rank, c, j)
                level, sigma = A.still(rng, rank % 4 == 3, (.002, .008), (.002, .015))
                bpm, size = rng.uniform(58, 150), np.exp(rng.uniform(np.log(.001), np.log(.012)))
                lit = 1+size*A.wave(rng, bpm)[:, None, None]*(blood_like_fit(rng)*.77)*rng.uniform(.6, 1.2, (3, 1))
                other, _ = A.lamp(rng, rng.uniform(.5, 1.5, 3), (.0005, .006))
                x = A.film(rng, level*lit*other, sigma*rng.uniform(1, 4))
                rows.append((rank, c, j, int(round(bpm+rng.normal(0, 1))), float(rng.random()*.7), None if rng.random() < .1 else x, []))
    weights = adapter.rankers(rows)
    tables, total, levels = adapter.table(rows, weights), Counter(), {}
    for n in A.FOLDS:
        model, note = adapter.fit_release(tables[n], a.binary)
        levels[n] = dict(level=note['level'], set_by=note['set_by'], last=round(note['last'], 3))
        ranker = weights[frozenset(adapter.outer(n))]
        for r, c, j, y, _, x, _ in rows:
            if x is None or f'fold{r % 4}' != n:
                continue
            row = adapter.measure((('real', x, None), [ranker]))[0]
            rate, z, admitted = row['v13']
            if row['v04'] is None and admitted:
                kind = A.side(abs(rate-y))
                total[f'admitted {kind}'] += 1
                total[f'released {kind}'] += adapter.head_only(row, model) is not None
    return {a.arm: dict(models=levels, held_out=dict(total))}


V12_BINARY = 'f22ca91cae7c68a70603a99d9bdb13c89c4ac45464547b6596ec3e9c9e108bc5'


def cmd_steps(a):
    """Right picks released on held-out invented people. `v12` is the locked v0.12 code, `nesting` is v0.13 with the calibration table of v0.12,
    `nesting-no-lamp` also leaves out every lamp twin. The arms as locked and without lamp twins are part of check M.
    Only windows that pass v0.13's admission are counted, for every arm."""
    old = a.arm == 'v12'
    if A.digest(a.binary) != (V12_BINARY if old else A.BINARY):
        raise SystemExit('Not the pinned trainer')
    if old:                                                               # same module names, other folder
        for name in ('av', 'cv2'):
            sys.modules.setdefault(name, types.ModuleType(name))
        sys.modules['cv2'].setNumThreads = lambda n: None
        sys.path[:0] = [str(a.source/d) for d in ('v12', 'pulse', 'v07')]
        import adapter
    else:
        adapter = A.author(a.source)[0]
    adapter.measured = lambda tasks: map(adapter.measure, tasks)
    rows = [row for r in range(2000+1000*a.set, 2028+1000*a.set) for row in A.invented(r, a.set)]
    weights = adapter.rankers(rows)
    tables, total, levels = adapter.table(rows, weights), Counter(), {}
    if not old:
        if a.arm == 'nesting-no-lamp':
            adapter.MIX = (('real', 1, 1024), ('real', 0, 768), ('pulse', 1, 1024), ('noise', 0, 640), ('smooth', 0, 640))
            tables = {n: dict(t, outer={k: v[t['outer']['kind'] != 'lamp'] for k, v in t['outer'].items()}) for n, t in tables.items()}
        tables = {n: dict(outer=t['outer'], inner={c: t['outer'] for c in t['inner']}) for n, t in tables.items()}
    for n in A.FOLDS:
        model, note = adapter.fit_release(tables[n], a.binary)
        levels[n] = dict(level=note['level'], set_by=note['set_by'], last=round(note['last'], 3), right_above_level=note['right_above_level'], right_withheld=note['right_withheld'])
        ranker = weights[frozenset(adapter.outer(n))]
        for r, c, j, y, _, x, _ in rows:
            if x is None or f'fold{r % 4}' != n:
                continue
            row = adapter.measure((('real', x, None), [ranker]))[0]
            rate, z, admitted = row['v12' if old else 'v13']
            if row['v04'] is None and admitted and A.measure(x)['common'] <= .90:
                kind = A.side(abs(rate-y))
                total[f'admitted {kind}'] += 1
                total[f'released {kind}'] += adapter.head_only(row, model) is not None
    return {f'{a.arm}, set {a.set}': dict(models=levels, held_out=dict(total))}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('colour', 'contact', 'paint', 'bars'):
        p = sub.add_parser(name)
        p.add_argument('held', type=Path)
        if name != 'contact':
            p.add_argument('--mine', type=Path, required=True)
        if name == 'bars':
            p.add_argument('--repo', type=Path, required=True)
    sub.add_parser('vetoes').add_argument('--mine', type=Path, required=True)
    p = sub.add_parser('recipe')
    p.add_argument('--arm', required=True, choices=('locked', 'corrected'))
    q = sub.add_parser('steps')
    q.add_argument('--arm', required=True, choices=('v12', 'nesting', 'nesting-no-lamp'))
    q.add_argument('--set', type=int, required=True, choices=(0, 1))
    for r in (p, q):
        r.add_argument('--source', type=Path, required=True)
        r.add_argument('--binary', type=Path, required=True)
    a = parser.parse_args()
    print(json.dumps(globals()['cmd_'+a.command](a), indent=1, default=lambda v: v.item()))


if __name__ == '__main__':
    main()
