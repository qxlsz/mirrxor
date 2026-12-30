"""Independent audit of the v0.15 release head and its wall veto, as locked in AUDIT_PLAN.md. Prints counts only.

    selftest --source S                           tests on invented data
    state    H                                    one digest of the held folder, before and after
    order    H --repo R --push LOG --queue LOG    C  chronology, privacy, provenance, checkpoint contents
    leak     H                                    L1, L2, L5  fold lists and the gradient certificate of the rankers
    swap     --source S --binary B --group G      L3, L4  the locked training code on invented people, one group's data replaced
    score    H --repo R --mine P --source S       R, B  windows and controls, every published count
    judge    H --repo R                           J1, J4  judge export, ledger and entry
    redteam  H --mine P --group G --part k/n      T  one group of the author's red team
    walls    H --mine P                           T, F  own walls against walls of others, and light that the wall shares with the face
    cells    H --repo R --mine P                  T  all cells against the held and the published record
    chance                                        N  how often independent walls reach the two limits
    lamps    H --mine P --faces F --kind K --part k/n    A  my harder lamps, every wall share behind one face
    drawn    --part k/n                           E  a lamp in drawn video, through H.264
    active   H --repo R --mine P --v12 F          A  every reader on the author's cells and on mine
    whatif   H --mine P --v12 F --judge J         A  what the locked judge would say to the active pipeline. Private, nothing is recorded

H is the held folder and is only read. S is a clean clone at 495c67c, R this repository, F the replayed v0.12 checkpoints. P is a private folder for this
audit's own rows and stays in the scratch space. The model code below shares nothing with v15_blood/ or pulse/: Fourier sums are taken directly, bin by bin,
and means over explicit indices. The v0.4 part, the 24 face values and the rebuilt inputs are the ones written for the audits of v0.12 (825e88a) and v0.14 (a716b6e).
The diagnosis of the thresholds is kept apart from all this, in pot_v15.py.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha1, sha256
import io
import json
import math
import multiprocessing
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import types
import unittest
import zipfile

import numpy as np

FIT = [1, 2, 4, *range(6, 23), *range(33, 41)]
CODECS = ('avi', '28', '43')
MODELS = ('fold0', 'fold1', 'fold2', 'fold3', 'full')
FOLDS = MODELS[:4]
BASE = 'b276673a461032810853c6eeec66e8ddebae6aab'
LOCK = '495c67cc39aceca354bed727d912681d21dc4722'
RESULT = '4926ed51ec7ff7acede883ac93945d02de89710e'
JUDGE = '657ffef4210ce79bab00732a2bb13932f85eac49'
REPORT = 'dc837aa7bd73cbd7d848f319268c46c88fcf33e4c5ad2b90ca97784e044a6951'
ENTRY = 'ae6d7c3740ca5b457f0add0ff91d1547cd9bdf4be075578afb0fde5ac71f3b34'
BINARY = '1b64ddb35ad54defdb6ccc7739445e9ad26fcdbf72013919af706721c029416a'
RANKERS = dict(fold0='b78ff713', fold1='b4b7a9c4', fold2='5bd8f4f6', fold3='4bafae0a', full='bb462c2e')
SHAPES = dict(ranker=(35,), mean=(24,), scale=(24,), w=(24, 12), b=(12,), v=(12, 1), u=(24, 1), c=(1,), level=())
TAU = 2*math.pi
T = np.arange(600)/30

# ================================================================ v0.4, written again

BAND = np.arange(42, 181)                       # candidate rates. One Fourier bin of 1/60 Hz is one BPM
TILT = np.clip(BAND/90, .4, 1.5)
_turn = TAU*np.outer(np.arange(401), np.arange(600))/1800
COS, SIN = np.cos(_turn), np.sin(_turn)
TINY = 1e-15


def hann(n):
    return .5 - .5*np.cos(TAU*np.arange(n)/(n-1))


def mirrored(n, pad):
    """Sample numbers of a trace continued by its mirror image, without repeating the end."""
    i = np.abs(np.arange(-pad, n+pad))
    return n-1-np.abs(n-1-i)


def average(x, width, first=0):
    """Mean of `width` neighbouring samples along time. `first` shifts the start inside the mirrored trace."""
    n, pad = len(x), (width+first)//2
    return x[mirrored(n, pad)[np.arange(n)[:, None] + np.arange(first, first+width)]].mean(1)


def fourier(x):
    n = len(x)
    flat = x.reshape(n, -1)
    return (COS[:, :n]@flat - 1j*(SIN[:, :n]@flat)).reshape((401,)+x.shape[1:])


def spectrum(x):
    """Hann-windowed power at 0 to 400 BPM, as a share of the power from 42 to 180."""
    p = np.abs(fourier((x-x.mean(0))*hann(len(x)).reshape((-1,)+(1,)*(x.ndim-1))))**2
    return p/np.maximum(p[42:181].sum(0), TINY)


def pos(rgb):
    """Plane-orthogonal-to-skin trace: 48-sample pieces, each divided by its mean, added back together."""
    n = len(rgb)
    at = np.arange(n-47)[:, None] + np.arange(48)
    piece = rgb[at]
    piece = piece/np.maximum(piece.mean(1, keepdims=True), 1)
    r, g, b = piece[..., 0], piece[..., 1], piece[..., 2]
    s, d = g-b, g+b-2*r
    h = s + d*(s.std(1)/np.maximum(d.std(1), 1e-9))[:, None]
    return np.bincount(at.ravel(), weights=(h-h.mean(1, keepdims=True)).ravel(), minlength=n)/48


def percentile(x, q):
    x = np.sort(x)
    k = q/100*(len(x)-1)
    i = min(int(k), len(x)-2)
    return float(x[i] + (k-i)*(x[i+1]-x[i]))


def measure(x):
    """Everything frozen v0.4 looks at, for samples x regions x colours."""
    n = len(x)
    mean = x.mean(1)
    move = mean-mean.mean(0)
    energy = np.maximum((move**2).sum(0), 1e-10)
    step = np.diff(x, axis=0)
    light = x-x.mean(0)
    soft = average(x, 5)
    rel = soft/np.maximum(average(soft, 44, first=1), 1)-1       # v0.4 averages samples t-21 to t+22
    r, g, b = rel[..., 0], rel[..., 1], rel[..., 2]
    p, q = 3*r-2*g, 1.5*r+g-1.5*b
    trace = pos(soft.mean(1))
    waves = np.concatenate([trace[:, None], np.stack([pos(soft[:, k]) for k in range(3)], 1),
                            p-q*(p.std(0)/np.maximum(q.std(0), 1e-9)), g, g-r, g-b, g-(r+b)/2], 1)
    cap = 5*np.median(abs(waves), 0)+1e-8
    waves = np.minimum(np.maximum(waves, -cap), cap)
    full, first, last = spectrum(waves), spectrum(waves[:n//2]), spectrum(waves[n//2:])
    pooled = spectrum(pos(mean))
    beat = fourier(waves[:, 1:4]*hann(n)[:, None])
    phase = abs(beat.mean(1))**2/np.maximum((abs(beat)**2).mean(1), TINY)
    support = np.minimum(first, last)[:, 1:4].mean(1)
    f, a, z = full[42:181], first[42:181], last[42:181]
    region, chroma, tint = f[:, 1:4].mean(1), f[:, 4:7].mean(1), f[:, 10:].mean(1)
    extra = (pooled[42:181], np.sqrt(region*chroma), np.sqrt(region*tint), region*phase[42:181], support[42:181],
             region*BAND/90, tint*BAND/90)
    table = []
    for k, (i, j) in enumerate(((0, 1), (1, 4), (4, 7), (7, 10), (10, 13), (13, 16), (16, 19))):
        table += [np.sqrt(f[:, i:j].mean(1)), np.sqrt(f[:, i:j].min(1)), f[:, i:j].max(1),
                  np.sqrt(np.sqrt(a[:, i:j]*z[:, i:j]).mean(1)), extra[k]]
    return dict(table=np.stack(table, 1), full=full, pooled=pooled, phase=phase, support=support, amp=float(trace.std()),
                floor=percentile(abs(step[..., 1]-step[..., 0]).mean(1), 10),
                common=float((light.mean(1).var(0)/np.maximum(light.reshape(-1, 3).var(0), 1e-12)).max()),
                lag=max(float((abs((move[k:]*move[:-k]).sum(0))/energy).max()) for k in (1, 2, 3)))


def read_v04(m, ranker):
    """The frozen v0.4 reading, or None and every gate that the window misses."""
    score = (m['table']@ranker)*TILT
    k = int(score.argmax())
    bpm = 42+k
    near, tight = slice(bpm-3, bpm+4), slice(bpm-2, bpm+3)
    local, mass = m['full'][near].sum(0), m['pooled'][near].sum()
    low, high = m['pooled'][30:211].argmax()+30, m['pooled'][30:211].max()
    misses = [name for name, missed in (
        ('flat', m['amp'] < 1e-4),
        ('outside_band', not 42 <= low <= 180 and high >= .12),
        ('stale_chroma', m['floor'] < .005),
        ('edge', not 55 <= bpm <= 165 or (bpm < 63 and mass < .35)),
        ('temporal_noise', m['lag'] < .3),
        ('spatial_correlation', m['common'] < .45 or m['common'] > .90),
        ('unstable', m['phase'][tight].max() < .4 or m['support'][tight].sum() < .012),
        ('pos_disagreement', mass < .12),
        ('weak_consensus', np.median(local[1:7]) < .025 or local[:7].max() < .13),
        ('weak_peak', score[k] < .15),
        ('competing_peak', score[k]-score[abs(BAND-bpm) > 10].max() < .03)) if missed]
    return (None if misses else bpm), misses


# ================================================================ the 24 face values and the wall, from section 3 of PLAN.md

BLOOD = np.array([.30, .85, .43])/math.sqrt(.30**2+.85**2+.43**2)
GREEN, SIDE = np.array([-1, 2, -1])/math.sqrt(6), np.array([1, 0, -1])/math.sqrt(2)
FACE = '''hb_3d_cos hb_rgb_inphase hb_chroma_cos hb_orth_snr hb_roi_chroma_cos hb_color_inphase phase_cont_8x2p5 phase_cont_4x5
    amp_persist_4x5 roi_plv_pos roi_plv_hb full_coherence sub_coherence sidelobe_sharp narrowband_conc full_contrast full_regions
    harmonic_2f0_snr harmonic_biphase consensus_height consensus_margin sub_spread sub_contrast full_support'''.split()
LIMIT8, LIMIT5 = math.sqrt(1-.01**(1/7)), math.sqrt(1-.10**(1/4))       # reached by 1 and by 10 in 100 independent walls: 0.694 and 0.662


def segments(x, count, hz):
    """Windowed complex amplitude at one frequency in `count` equal pieces that do not overlap."""
    n = 600//count
    x = x.reshape(count, n, -1)
    turn = np.exp(-1j*TAU*hz*np.arange(600)/30).reshape(count, n, 1)
    return ((x-x.mean(1, keepdims=True))*hann(n)[:, None]*turn).sum(1)


def unit(z):
    return z/(abs(z)+TINY)


def limit(v, low, high):
    return min(max(v, low), high)


def power(z):
    return float((abs(z)**2).sum())


def stand_out(p, rate, reach, gap, width):
    """Log of the peak near the rate over the mean level around it."""
    k = np.arange(max(rate-width, 36), min(rate+width, 215)+1)
    level = p[k[abs(k-rate) >= gap]].mean(0)
    return np.clip(np.log(np.maximum(p[rate-reach:rate+reach+1].max(0), TINY)/np.maximum(level, TINY)), -4, 8)


def relative(x):
    """Local AC/DC colour: 5-sample smoothing divided by its own 45-sample mean."""
    soft = average(x, 5)
    return soft, soft/np.maximum(average(soft, 45), 1)-1


def bands(rel):
    """Fourier sums of the relative colour, Hann window, 0 to 400 BPM."""
    return fourier((rel-rel.mean(0))*hann(600).reshape((-1,)+(1,)*(rel.ndim-1)))

SOFT5, SOFT45 = average(np.eye(600), 5), average(np.eye(600), 45)        # the two moving means as matrices, for many walls at once


def seen_walls(walls):
    """Relative colour of K walls, K x 600 x 3. A wall that shows nothing becomes zeros."""
    soft = SOFT5@np.asarray(walls, float)
    rel = soft/np.maximum(SOFT45@soft, 1)-1
    rel[rel.std((1, 2)) < 1e-6] = 0
    return rel


def fine(pooled, rate):
    """Rate in Hz from a parabola through the log of the highest of five bins and its neighbours."""
    top = rate-2+int(pooled[rate-2:rate+3].argmax())
    y = np.log(pooled[top-1:top+2]+TINY)
    bend = y[0]-2*y[1]+y[2]
    return (top+limit(.5*(y[0]-y[2])/bend, -.5, .5) if bend < -1e-9 else top)/60


def pieces(count, hz):
    """Weights that turn a trace into its windowed complex amplitude in `count` equal pieces. Each piece loses its mean, here by way of the weights."""
    n = 600//count
    w = hann(n)*np.exp(-1j*TAU*hz*np.arange(600)/30).reshape(count, n)
    out = np.zeros((count, 600), complex)
    for m in range(count):
        out[m, m*n:(m+1)*n] = w[m]-w[m].mean()
    return out


STATS = ('c8', 'c5', 'phase8', 'phase5', 'calm8', 'calm5')


def coherence(cross, ef, ew, weight):
    """The locked value: all colours together, or each colour alone and then weighted by the face. The larger one."""
    whole = abs(cross.sum((1, 2)))/(np.sqrt(ef.sum(-1)*ew.sum(-1))+TINY)
    return np.maximum(whole, (abs(cross.sum(1))/(np.sqrt(ef*ew)+TINY))@weight)


def alike(a, rels, rate):
    """Face against each of K walls at the fine rate near `rate`: C8 and C5 as locked, and two tried repairs.

    `phase`: every piece counts the same, only the angle between face and wall matters. `calm`: the locked value without the loudest pieces of the wall,
    two of eight and one of five.
    """
    hz, beat = fine(a['whole']['pooled'], rate), a['colour'][rate-2:rate+3].mean(1)
    p = (abs(beat)**2).sum(0)
    weight = p/p.sum() if p.sum() > TINY else np.ones(3)/3
    out = {}
    for count, drop in ((8, 2), (5, 1)):
        take = pieces(count, hz)
        f, w = take@a['mix'], take@rels
        cross, loud = f*w.conj(), (abs(w)**2).sum(2)
        out[f'c{count}'] = coherence(cross, (abs(f)**2).sum(0), (abs(w)**2).sum(1), weight)
        turn = cross.sum(2)
        out[f'phase{count}'] = abs((turn/(abs(turn)+TINY)).mean(1))
        keep = (loud.argsort(1).argsort(1) < count-drop)[..., None]
        out[f'calm{count}'] = coherence(cross*keep, (abs(f)**2*keep).sum(1), (abs(w)**2*keep).sum(1), weight)
    return np.stack([out[k] for k in STATS], 1)


# What each rule calls a lamp. The limits of `phases` come from ten million random angles, those of `calm` from the formula for six and four pieces
RULES = dict(both=lambda s: (s[..., 0] >= LIMIT8) & (s[..., 1] >= LIMIT5), c8=lambda s: s[..., 0] >= LIMIT8, none=lambda s: np.zeros(s.shape[:-1], bool),
             phases=lambda s: (s[..., 2] >= .7247) & (s[..., 3] >= .6728), calm=lambda s: (s[..., 4] >= math.sqrt(1-.01**(1/5))) & (s[..., 5] >= math.sqrt(1-.10**(1/3))))


def analyse(x):
    """The parts of a 20 s face that do not depend on a model."""
    soft, rel = relative(x)
    mix, pulse = rel.mean(1), pos(soft.mean(1))
    pair = np.stack([mix[:, 1]-mix[:, 0], mix[:, 1]-mix[:, 2]], 1)
    return dict(whole=measure(x), parts=[measure(x[60*k:60*k+360]) for k in range(5)], colour=bands(rel), pair=bands(pair), pulse=pulse, mix=mix,
                regions=np.stack([pos(soft[:, k]) for k in range(3)], 1), green=rel@GREEN, quarters=[spectrum(pulse[150*k:150*k+150]) for k in range(4)])


def evidence(a, ranker):
    """Proposed rate, the 24 face values, and whether the head may decide before the cap on `common`."""
    m, parts = a['whole'], a['parts']
    table = np.stack([(p['table']@ranker)*TILT for p in parts])
    line = np.sort(table, 0)[1:4].mean(0)
    k = int(line.argmax())
    rate = 42+k
    away = np.sort(abs(BAND[table.argmax(1)]-rate))
    pooled, tight = m['pooled'], slice(rate-2, rate+3)

    by_region = a['colour'][tight]                                      # 5 bins x 3 regions x 3 colours
    mean = by_region.mean(1)
    green, side = power(mean@GREEN), power(mean@SIDE)
    share = [(power(by_region[:, r]@GREEN), power(by_region[:, r]@SIDE)) for r in range(3)]
    in_step = lambda p, q: float((p.conj()*q).sum().real/(math.sqrt(power(p)*power(q))+TINY))
    d = a['pair'][rate-3:rate+4]
    group1 = [math.sqrt(power(mean@BLOOD)/(power(mean)+TINY)), .5*(in_step(mean[:, 1], mean[:, 0])+in_step(mean[:, 1], mean[:, 2])),
              math.sqrt(green/(green+side+TINY)), limit(math.log((green+TINY)/(side+TINY)), -4, 6),
              float(np.median([math.sqrt(g/(g+s+TINY)) for g, s in share])),
              float((d[:, 0]*d[:, 1].conj()).sum().real/max(math.sqrt(power(d[:, 0])*power(d[:, 1])), TINY))]

    hz = fine(pooled, rate)

    def steady(count):
        z = segments(a['pulse'], count, hz)[:, 0]
        return float(abs(unit(z[1:]*z[:-1].conj()).mean()))

    def agree(traces):
        z = segments(traces, 5, hz)
        return float(np.mean([unit(z[:, i]*z[:, j].conj()).real.mean() for i, j in ((0, 1), (0, 2), (1, 2))]))
    second_lowest = lambda values: float(np.sort(values)[1])
    group2 = [steady(8), steady(4), second_lowest([q[max(rate-4, 42):min(rate+5, 181)].sum() for q in a['quarters']]),
              agree(a['regions']), agree(a['green']), float(m['phase'][tight].max()), second_lowest([p['phase'][rate-4:rate+5].max() for p in parts])]

    main = float(pooled[tight].max())
    beside = [b for b in range(rate-18, rate-5) if b >= 36]+[b for b in range(rate+6, rate+19) if b < 215]
    twice = 2*rate
    around = np.arange(max(twice-35, 80), min(twice+35, 400)+1)
    peak2, level2 = float(pooled[twice-4:twice+5].max()), float(pooled[around[abs(around-twice) >= 10]].mean())
    one, two = segments(a['pulse'], 4, hz)[:, 0], segments(a['pulse'], 4, 2*hz)[:, 0]
    group3 = [limit(math.log((main+TINY)/(float(pooled[beside].max())+TINY)), -2, 6),
              float(pooled[rate-3:rate+4].sum()/(pooled[max(36, rate-20):min(215, rate+21)].sum()+TINY)),
              float(stand_out(pooled, rate, 3, 12, 40)), float(np.median(stand_out(m['full'][:, 1:7], rate, 3, 12, 40))),
              limit(math.log((peak2+TINY)/(level2+TINY)), 0, 4), float(abs(unit(two*one.conj()**2).mean()))*min(1, math.sqrt(peak2/(.02*main+TINY)))]
    group4 = [float(line[k]), float(line[k]-line[abs(BAND-rate) > 10].max()), -float(away[:4].mean())/5,
              second_lowest([stand_out(p['pooled'], rate, 4, 15, 45) for p in parts]), float(m['support'][tight].sum())]

    low, high = pooled[30:211].argmax()+30, pooled[30:211].max()
    free = bool(m['amp'] >= 1e-4 and m['floor'] >= .005 and m['lag'] >= .3 and (42 <= low <= 180 or high < .12)
                and 55 <= rate <= 165 and (rate >= 63 or pooled[rate-3:rate+4].sum() >= .35) and (away <= 5).sum() >= 4)
    return rate, np.array(group1+group2+group3+group4), free


CAP = .90                                       # v0.4's upper limit on `common`, which v0.15 also asks of releases


def margin(z, model):
    """Head score minus its threshold, for one row or many. A release needs zero or more."""
    w, b, v, u, c = (model[k].astype(float) for k in 'wbvuc')
    x = np.clip((np.asarray(z)-model['mean'])/model['scale'], -4, 4)
    return np.minimum(x@w**2+b, 0)@v[:, 0]**2+x@u[:, 0]**2+c[0]-model['level']


def judged(a, rel, model):
    """One window: v0.4, the head, and what the wall says at either rate. `rel` is the relative colour of the wall, or None."""
    v04, misses = read_v04(a['whole'], model['ranker'])
    rate, z, free = evidence(a, model['ranker'])
    s = np.zeros((2, len(STATS)))                                       # at v0.4's reading, at the head's rate
    if rel is not None:
        s[1] = alike(a, rel[None], rate)[0]
        s[0] = alike(a, rel[None], v04)[0] if v04 is not None else 0
    return dict(v04=v04, rate=rate, z=z, free=free, common=a['whole']['common'], amp=a['whole']['amp'], margin=float(margin(z, model)), misses=misses, s=s)


def told(d, cap=CAP, rule='both'):
    """v0.15's decision for one judged window, with every step on the way."""
    stop04, stop = (bool(v) for v in RULES[rule](d['s']))
    admitted = d['free'] and d['common'] <= cap
    face = d['rate'] if admitted and d['margin'] >= 0 else None
    head = None if stop else face
    whole = head if d['v04'] is None else None if stop04 else d['v04']
    return dict(v04=d['v04'], v04_vetoed=d['v04'] is not None and stop04, head_face_only=face, head_vetoed=face is not None and stop, head_only=head, v15=whole, admitted=admitted)


# ================================================================ inputs

def lerp(at, xs, ys):
    k = np.clip(np.searchsorted(xs, at, 'right')-1, 0, len(xs)-2)
    f = np.clip((at-xs[k])/(xs[k+1]-xs[k]), 0, 1).reshape((-1,)+(1,)*(ys.ndim-1))
    return ys[k]*(1-f)+ys[k+1]*f


def gappy(times, good):
    return np.diff(np.concatenate([[0], times[good], [20]])).max() > .55


def regular(times, colours, flags):
    """20 s of region colours at 30 Hz, or None. `flags` collects the reasons."""
    good = np.isfinite(colours).all((1, 2))
    if good.sum() < .85*len(times):
        flags.add('face')
    if gappy(times, good):
        flags.add('gap')
    if flags:
        return None
    x = lerp(T, times[good], colours[good])
    if percentile(abs(np.diff(average(x.mean(1), 7), axis=0)).ravel(), 95) > 3:
        flags.add('color_jump')
        return None
    return x


def patch(times, colours, share):
    """20 s of wall colour at 30 Hz and the share of its pixels that count, or None if too little of it does."""
    good = np.isfinite(colours).all(1)
    valid = float(share.mean()*good.mean())
    if good.mean() < .85 or valid < .10 or gappy(times, good):
        return None, valid
    return lerp(T, times[good], colours[good]), valid


def contact(ppg, j):
    """Contact trace of window j, its rate, and its strongest rival more than 10 BPM away as a share of the peak."""
    x = lerp(T+20*j, np.arange(len(ppg))/29.9, ppg)
    p = (abs(fourier((x-x.mean())*hann(600)))**2)[42:181]
    rate = int(42+p.argmax())
    return x, rate, float(p[abs(BAND-rate) > 10].max()/p.max())


def recordings(cache):
    """The 672 scheduled FIT windows with their walls. Private: rows leave this process only as counts."""
    times = np.arange(598)/29.9
    for rank in FIT:
        ppg = np.load(cache/f'{rank}.npy', allow_pickle=False)
        for codec in CODECS:
            with np.load(cache/f'patch-{rank}-{codec}.npz', allow_pickle=False) as f, np.load(cache/f'bg-{rank}-{codec}.npz', allow_pickle=False) as g:
                for j in range(8):
                    flags, raw = set(f[f'arr_{2*j+1}'].tolist()), f[f'arr_{2*j}'][:, :3]
                    colours, share, tiles = (g[f'bg_{n}_{j}'] for n in ('rgb', 'valid_frac', 'meta'))
                    x = regular(times, raw, flags)
                    wall, valid = patch(times, colours, share) if x is not None else (None, float(share.mean()))
                    trace, label, rival = contact(ppg, j)
                    yield dict(rank=rank, codec=codec, window=j, label=label, rival=rival, flags=sorted(flags), x=x, wall=wall, valid=valid, tiles=tiles.tolist(),
                               contact=trace, raw=raw, raw_wall=colours, share=share)


SKIN = np.array([165., 122., 95.])
SHARED = {'smix30': .30, 'smix50': .50, 'smix60': .60}


def nine(e):
    """Sum of nine neighbours over three, nothing beyond the ends. The author's smoothing."""
    c = np.concatenate([np.zeros((5,)+e.shape[1:]), e, np.zeros((4,)+e.shape[1:])]).cumsum(0)
    return (c[9:]-c[:-9])/3


def fixture(seed, kind):
    """The author's control inputs, rebuilt from their definition."""
    x = np.broadcast_to(SKIN, (600, 3, 3))
    if kind == 'flat':
        return x+0.
    rng = np.random.default_rng(seed)
    e = rng.normal(size=(600, 3, 3))
    if kind == 'smooth' or kind in SHARED:
        e = nine(e)
    if kind.isdigit():
        beat = np.sin(TAU*int(kind)/60*T+rng.uniform(0, TAU))
        return x+beat[:, None, None]*[.12, .55, .08]+.25*e
    part = {'shared': .8, 'mix30': .3, 'mix50': .5, 'mix60': .6, **SHARED}.get(kind, 0)
    return x+.25*(part*e[:, :1]+(1-part)*e)


def shuffled(x, rng):
    """Fast colour changes cut into blocks of 8 to 20 samples and put back in random order."""
    slow = average(x, 45)
    ends = rng.integers(8, 21, 80).cumsum()
    ends = [0, *ends[ends < 600].tolist(), 600]
    blocks = [list(range(a, b)) for a, b in zip(ends, ends[1:])]
    return slow+(x-slow)[[i for k in rng.permutation(len(blocks)) for i in blocks[k]]]


def shuffled_wall(wall, rng):
    return np.clip(shuffled(wall, rng), 1, 254)


# ---------------------------------------------------------------- the author's lamps, faces, walls and disturbances, rebuilt

COLOURS = dict(white=(1, 1, 1), green=(.7, 1.3, .7), magenta=(1.3, .7, 1.3), cyan=(.4, 1.2, 1.2), red=(1.3, .7, .7), blue=(.7, .7, 1.3), pure_green=(.2, 1.3, .2))
STRENGTH = dict(weak=(.001, .01), moderate=(.01, .03))


def stream(*key, domain='v15-audit'):
    return np.random.default_rng(int.from_bytes(sha256(f'{domain}:{":".join(map(str, key))}'.encode()).digest()[:8], 'little'))


def slow(rng):
    w = sum(a*np.sin(TAU*rng.uniform(.05, .30)*T+rng.uniform(0, TAU)) for a in (.65, .35))
    return w/w.std()


def film(rng, level):
    sigma = rng.uniform(.10, .25)
    return np.clip(level+rng.normal(0, sigma, (600, 3, 3)), 1, 254)


def still(rng, dark, green=((.66, .78), (.68, .80)), blue=((.70, .85), (.72, .86)), shared=(.003, .012), own=(.001, .004)):
    """A face without a pulse: skin colour, slow drift and camera noise."""
    r = rng.uniform(58, 96) if dark else rng.uniform(135, 200)
    g = r*rng.uniform(*green[not dark])
    b = g*rng.uniform(*blue[not dark])
    common = 1+rng.uniform(*shared)*slow(rng)
    apart = np.stack([rng.uniform(*own)*slow(rng) for _ in range(3)], 1)
    return film(rng, np.array([r, g, b])*rng.uniform(.93, 1.07, (3, 1))*(common[:, None]+apart)[..., None])


def quiet(rng):
    """The author's calm wall."""
    base = rng.uniform(55, 205, 3)
    drift = sum(rng.uniform(.002, .010)*np.sin(TAU*rng.uniform(.04, .28)*T+rng.uniform(0, TAU)) for _ in range(2))
    sigma = rng.uniform(.08, .30)
    return np.clip(base*(1+drift[:, None])+rng.normal(0, sigma, (600, 3)), 15, 245)

def pulsing(rng, dark):
    """The author's clean pulse: each region drifts on its own, the rate moves by up to 3.5 BPM, the colour is blood's. Face, wall and rate."""
    r = rng.uniform(62, 102) if dark else rng.uniform(135, 200)
    g = r*(rng.uniform(.66, .78) if dark else rng.uniform(.68, .80))
    b = g*(rng.uniform(.70, .85) if dark else rng.uniform(.72, .86))
    level = np.array([r, g, b])*rng.uniform(.85, 1.15, (3, 1))
    drift = np.zeros((600, 3, 3))
    for k in range(3):
        sway = sum(rng.normal(0, 1.4)*np.sin(TAU*rng.uniform(.05, .22)*T+rng.uniform(0, TAU)) for _ in range(3))
        drift[:, k] = sway[:, None]*rng.uniform(.8, 1.2, 3)
    e = np.concatenate([np.zeros((3, 3, 3)), rng.normal(0, 1, (600, 3, 3)), np.zeros((2, 3, 3))]).cumsum(0)
    noise = (e[5:]-e[:-5])/math.sqrt(5)
    bpm, bend = rng.uniform(58, 155), rng.uniform(-3.5, 3.5)
    turn = TAU*(bpm*T+bend*(T**2/40-T/2))/60+rng.uniform(0, TAU)
    beat = np.sin(turn)+rng.uniform(.05, .28)*np.sin(2*turn+rng.uniform(-.8, .8))
    blood = np.array([rng.uniform(.20, .42), 1, rng.uniform(.22, .80)])
    size = rng.uniform(.45, 1.20)
    spread = rng.uniform(.65, 1.35, (1, 3, 1))
    face = level+drift+.35*noise+size*beat[:, None, None]*spread*(blood/math.sqrt((blood**2).sum()))*level/120
    return np.clip(face, 5, 250), quiet(rng), bpm


def far(bpm, avoid):
    return avoid is None or min(abs(bpm-k*avoid) for k in (.5, 1, 2)) >= 20


def flicker(rng, bpm):
    """The same periodic light on the face and, with a random lag, on the wall."""
    start, second, phase, lag = rng.uniform(0, TAU), rng.uniform(0, .30), rng.uniform(0, TAU), rng.uniform(0, TAU)
    out = []
    for turn in (TAU*bpm/60*T+start, TAU*bpm/60*T+start+lag):
        w = np.sin(turn)+second*np.sin(2*turn+phase)
        w = w-w.mean()
        out.append(w/abs(w).max())
    return out


class Lamp:
    """One light: rate, size, colour, its wave on the face and on the wall, and how evenly it hits the three regions."""

    def __init__(self, rng, colour, strength, avoid=None, tries=None):
        self.bpm = rng.uniform(60, 150)
        while not far(self.bpm, avoid) and tries != 0:
            self.bpm = rng.uniform(60, 150)
            tries = None if tries is None else tries-1
        self.colour = np.array(colour(rng) if callable(colour) else colour, float)
        self.size = math.exp(rng.uniform(math.log(strength[0]), math.log(strength[1])))
        self.face, self.wall = flicker(rng, self.bpm)
        self.spread = rng.uniform(.6, 1, (1, 3, 1))

    def on_face(self, x):
        return np.clip(x*(1+self.size*self.face[:, None, None]*self.spread*self.colour), 1, 254)

    def on_wall(self, w, share):
        return w if share == 0 else np.clip(w*(1+self.size*share*self.wall[:, None]*self.colour), 1, 254)


def passer_by(wall, rng, avoid=None):
    """The author's movement behind the person: shadows, one to three people passing, rough motion, sometimes another rhythm."""
    mean, out = np.maximum(wall.mean(0), 20), wall.copy()
    shadow = sum(rng.uniform(.015, .08)*np.sin(TAU*rng.uniform(.08, .42)*T+rng.uniform(0, TAU)) for _ in range(2))
    out = out*(1+shadow[:, None]*rng.uniform(.7, 1.3, (1, 3)))
    for _ in range(int(rng.integers(1, 4))):
        centre, width = rng.uniform(1, 19), rng.uniform(.6, 2.2)
        out = out+mean*np.exp(-.5*((T-centre)/width)**2)[:, None]*rng.uniform(-.22, .22, 3)
    rough = average(rng.normal(0, 1, (600, 3)), 9)
    out = out+mean*rng.uniform(.005, .03)*rough
    if rng.random() < .5:
        bpm = rng.uniform(55, 165)
        for _ in range(20 if avoid is not None else 0):
            if far(bpm, avoid):
                break
            bpm = rng.uniform(55, 165)
        size, colour = rng.uniform(.005, .04), rng.uniform(.6, 1.4, 3)
        out = out*(1+size*np.sin(TAU*bpm/60*T+rng.uniform(0, TAU))[:, None]*colour)
    return np.clip(out, 15, 245)

def mains(wall, rng):
    """The author's restless wall: 10 Hz ripple of mains light, over 5% of slow drift and one step of 1.5 to 5%."""
    ripple = 1+rng.uniform(.008, .035)*np.sin(TAU*rng.uniform(9.85, 10.15)*T+rng.uniform(0, TAU))
    drift = 1+rng.uniform(.055, .12)*np.sin(TAU*rng.uniform(.03, .12)*T+rng.uniform(0, TAU))
    at = rng.uniform(2.5, 17.5)
    step = np.where(T >= at, 1+rng.choice([-1., 1.])*rng.uniform(.015, .05), 1)
    return np.clip(wall*(ripple*drift*step)[:, None], 15, 245)


def restless(wall):
    """The author's two labels for a recorded wall: unsteady (over 5% drift, or over 1% within 0.2 s), and mains light."""
    g = wall.mean(1)
    mean = max(float(g.mean()), 1)
    step = np.diff(g)/mean
    p, f = abs(np.fft.rfft((step-step.mean())*np.hanning(599)))**2, np.fft.rfftfreq(599, 1/30)
    fast = f > 3
    three, long = average(g, 3), average(g, 45)
    return (100*abs(three[6:]-three[:-6]).max()/mean > 1 or 100*(long.max()-long.min())/mean > 5,
            100*float(np.median(abs(step))) > .5 and 9.8 <= f[fast][p[fast].argmax()] <= 10.2)


def ringing(rng, radius):
    bpm, rho = rng.uniform(60, 150), rng.uniform(.2, .8)
    a, b = 2*radius*math.cos(TAU*bpm/1800), -radius*radius

    def make(shape):
        e = rng.normal(size=(1000, *shape))
        y = np.zeros_like(e)
        for t in range(2, 1000):
            y[t] = a*y[t-1]+b*y[t-2]+e[t]
        return y[400:]
    out = math.sqrt(rho)*make((1, 3))+math.sqrt(1-rho)*make((3, 3))
    return SKIN+.25*out/out.std()
# ---------------------------------------------------------------- the author's red team, one window at a time

SEVEN, FOUR = ('white', 'green', 'magenta', 'cyan', 'red', 'blue', 'pure_green'), ('white', 'green', 'magenta', 'cyan')
TINTED = ('green', 'magenta', 'cyan')
SHARE = dict(share_06=.06, share_12=.12, share_25=.25, share_50=.50)
NOISES = ('smix30', 'smix50', 'smix60', 'ar2_0.96', 'ar2_0.97', 'ar2_0.98', 'corr_0.5', 'corr_0.7', 'corr_0.9')
grid = lambda colours: [f'{s} {c}' for s in SHARE for c in colours]
GROUPS = {f'{faces} {strength}': grid(SEVEN) for faces in ('LS', 'LP') for strength in STRENGTH}
GROUPS.update({'LP busy': grid(TINTED), 'NS': ['clean', 'passer-by', 'mains'], 'MB': ['0', '1', '2'], 'BL': [f'LS_{c}_moderate' for c in SEVEN]+[f'LP_{c}_moderate' for c in FOUR],
               'NB': [*NOISES, 'shuffled_fit_unseen']})


def on_recordings(group, cell):
    return group[:2] == 'LP' or group == 'MB' or cell[:3] == 'LP_' or cell == 'shuffled_fit_unseen'


def red_team(group, cell, i, held):
    """One window: face, wall, contact rate or None, lamp rate or None."""
    draw = lambda *key: stream(*key, domain='v15-redteam')
    w = held[i] if on_recordings(group, cell) else None
    key = (w['rank'], w['codec'], w['window']) if w else (i,)
    if group[:2] in ('LS', 'LP'):
        (share, colour), busy = cell.split(), group == 'LP busy'
        strength = 'moderate' if busy else group[3:]
        rng = draw('LP_busy' if busy else group[:2], strength, share, colour, *key)
        face, wall = (w['x'], w['wall']) if w else (still(rng, i % 4 == 3), quiet(rng))
        if busy:
            wall = passer_by(wall, draw('LP_pb', share, colour, *key), w['label'])
        lamp = Lamp(rng, COLOURS[colour], STRENGTH[strength], w and w['label'])
        return lamp.on_face(face), wall if wall is None else lamp.on_wall(wall, SHARE[share]), w and w['label'], lamp.bpm
    if group == 'NS':
        face, wall, bpm = pulsing(draw('NS_blood_pulse', i), i % 4 == 3)
        if cell != 'clean':
            wall = passer_by(wall, draw('MB_synth_pb', i), bpm) if cell == 'passer-by' else mains(wall, draw('MB_synth_um', i))
        return face, wall, bpm, None
    if group == 'MB':
        return w['x'], passer_by(w['wall'], draw('MB_real', cell, *key), w['label']), w['label'], None
    if group == 'BL':
        colour, rng = cell[3:-9], draw('BL_real' if w else 'BL_still', cell[3:-9], *key)
        face, wall = (w['x'], w['wall']) if w else (still(rng, i % 4 == 3), quiet(rng))
        lamp = Lamp(rng, COLOURS[colour], STRENGTH['moderate'], w and w['label'])
        return lamp.on_face(face), wall, w and w['label'], lamp.bpm
    if w:
        return shuffled(w['x'], draw('NB_shuf_face', *key)), shuffled_wall(w['wall'], draw('NB_shuf_bg', *key)), None, None
    rng, wall = draw('NB', cell, i), quiet(draw('NB_wall', cell, i))
    if cell in SHARED:
        return fixture(1550000+1000*list(SHARED).index(cell)+i, cell), wall, None, None
    value = float(cell[4:] if cell[0] == 'a' else cell[5:])
    if cell[0] == 'a':
        return ringing(rng, value), wall, None, None
    return SKIN+.25*(math.sqrt(value)*nine(rng.normal(size=(600, 1, 3)))+math.sqrt(1-value)*nine(rng.normal(size=(600, 3, 3)))), wall, None, None


# ---------------------------------------------------------------- my harder lamps

SHARES = (0, .03, .045, .06, .09, .12, .25, .5)                          # what the wall gets of the light's swing on the face. 0: the light misses the wall
KINDS = ('steady', 'drift 5', 'drift 15', 'wander', 'bursts', 'square', 'near', 'shadow')
WALLS = {'steady': ('calm', 'other tint', 'turning lag', 'second light', 'passer-by', 'mains'), 'shadow': ('shadow',)}     # the other kinds: calm only
walls_of = lambda kind: WALLS.get(kind, ('calm',))


def course(rng, kind, bpm):
    """Phase of a light in turns, sample by sample, and how strongly it burns."""
    pace, burn = np.full(600, bpm), np.ones(600)
    if kind.startswith('drift'):                                          # changes by 5 or 15 BPM from the first to the last second
        pace = bpm+float(kind[6:])*rng.choice([-1., 1.])*(T/20-.5)
    elif kind == 'wander':                                                # drunkard's walk, 3 BPM standard deviation
        walk = average(rng.normal(size=600).cumsum(), 61)
        pace = bpm+3*(walk-walk.mean())/walk.std()
    elif kind == 'bursts':                                                # on for 3 to 6 s, off for 1.5 to 4 s
        at, lit = 0, rng.random() < .5
        while at < 600:
            n = int(30*(rng.uniform(3, 6) if lit else rng.uniform(1.5, 4)))
            burn[at:at+n], at, lit = float(lit), at+n, not lit
        burn = average(burn, 9)
    return rng.uniform(0, 1)+pace.cumsum()/1800, burn


def shade(rng):
    """Shadow of somebody who walks past: one or two soft dips. The wall takes up to 22%, the face a tenth to a half of that at the same moment."""
    face, wall = np.ones(600), np.ones((600, 3))
    for _ in range(int(rng.integers(1, 3))):
        dip = np.exp(-.5*((T-rng.uniform(1, 19))/rng.uniform(.6, 2.2))**2)
        depth = rng.uniform(.05, .22)*rng.choice([-1., 1.])
        wall, face = wall*(1+depth*dip[:, None]*rng.uniform(.8, 1.2, 3)), face*(1+depth*rng.uniform(.1, .5)*dip)
    return face, wall


def beyond(rng, bpm, low, high):
    """A rate between `low` and `high` BPM away, inside the range that can be read."""
    gap = rng.uniform(low, high)*rng.choice([-1., 1.])
    return bpm+gap if 57 <= bpm+gap <= 163 else bpm-gap


def hard(faces, kind, colour, strength, i, held):
    """One face under one harder light. Returns the face, its walls as variants x shares x 600 x 3, the contact rate, the light's rate and its swing."""
    rng = stream('hard', faces, kind, colour, strength, i)
    if faces == 'real':
        x, wall, truth = held[i]['x'], held[i]['wall'], held[i]['label']
    else:
        x, wall, truth = still(rng, i % 4 == 3), quiet(rng), None
    bpm = rng.uniform(60, 150)
    if kind == 'near':
        bpm = beyond(rng, truth, 11, 19)
    else:
        while not far(bpm, truth):
            bpm = rng.uniform(60, 150)
    size, tint = math.exp(rng.uniform(*np.log(STRENGTH[strength]))), np.array(COLOURS[colour], float)
    turn, burn = course(rng, kind, bpm)
    second, phase, lag, duty = rng.uniform(0, .30), rng.uniform(0, 1), rng.uniform(0, 1), rng.uniform(.3, .7)

    def wave(turn):
        w = ((turn % 1) < duty).astype(float) if kind == 'square' else np.sin(TAU*turn)+second*np.sin(TAU*(2*turn+phase))
        w = burn*(w-w.mean())
        return w/abs(w).max()
    dim, dark = shade(rng) if kind == 'shadow' else (np.ones(600), 1)
    spread = rng.uniform(.6, 1, (1, 3, 1))
    face = np.clip(x*(1+size*wave(turn)[:, None, None]*spread*tint)*dim[:, None, None], 1, 254)
    out = []
    for name in walls_of(kind):
        own, back, light, more = tint, wall*dark, wave(turn+lag), 0
        if name == 'other tint':                                          # a coloured wall mirrors red, green and blue by other shares
            own = tint*np.exp(rng.uniform(-math.log(3), math.log(3), 3))
            own = own*tint.mean()/own.mean()
        elif name == 'turning lag':                                       # the wall falls behind by half a turn during the window
            light = wave(turn+lag+T/40)
        elif name == 'second light':                                      # something else blinks on the wall only, one to three times as strong
            more = rng.uniform(1, 3)*np.sin(TAU*beyond(rng, bpm, 8, 40)/60*T+rng.uniform(0, TAU))[:, None]*rng.uniform(.6, 1.4, 3)
        elif name == 'passer-by':
            back = passer_by(wall, rng, bpm)
        elif name == 'mains':
            back = mains(wall, rng)
        swing = size*(light[:, None]*own+more)
        out.append(np.clip(back*(1+np.array(SHARES)[:, None, None]*swing), 1, 254))
    return face, np.array(out), truth, bpm, size


# ================================================================ scoring in worker processes

_models, _held = {}, []


def _share(stored, held):
    _models.update(stored)
    _held[:] = held


def _one(job):
    """Build one input inside the worker and judge it with the model named for it."""
    kind, key, name = job
    model, note, wall = _models[name], {}, None
    if kind == 'hard':
        x, walls, truth, bpm, size = hard(*key, _held)
        a, (v, s) = analyse(x), walls.shape[:2]
        v04, _ = read_v04(a['whole'], model['ranker'])
        rate, z, free = evidence(a, model['ranker'])
        rels = seen_walls(walls.reshape(-1, 600, 3))
        said = np.stack([alike(a, rels, r) if r is not None else np.zeros((v*s, len(STATS))) for r in (v04, rate)], 1).reshape(v, s, 2, -1)
        return dict(v04=v04, rate=rate, z=z, free=free, common=a['whole']['common'], s=said, truth=truth, bpm=bpm, size=size)
    if kind == 'window':
        x, wall = _held[key]['x'], _held[key]['wall']
    elif kind == 'copy':
        w = _held[key]
        at = [w['rank'], CODECS.index(w['codec']), w['window']]
        x, wall = shuffled(w['x'], np.random.default_rng([2222, *at])), None if w['wall'] is None else shuffled_wall(w['wall'], np.random.default_rng([2223, *at]))
    elif kind == 'fixture':
        x = fixture(*key)
    else:
        x, wall, truth, bpm = red_team(*key, _held)
        note = dict(truth=truth, bpm=bpm)
    return dict(judged(analyse(x), None if wall is None else seen_walls(wall[None])[0], model), **note)


def judge_all(jobs, stored, held, workers):
    """Every job in order, on this many processes."""
    if workers < 2:
        _share(stored, held)
        yield from map(_one, jobs)
        return
    with multiprocessing.get_context('spawn').Pool(workers, _share, (stored, held)) as pool:
        yield from pool.imap(_one, jobs, 8)


def portion(jobs, part):
    """The k-th of n equal shares of a list, taken like cards."""
    k, n = map(int, part.split('/'))
    return jobs[k-1::n]


# ================================================================ held folder

def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def tensor_digest(ranker):
    """SHA-256 of a safetensors file that holds only this float32 array, written byte by byte."""
    head = json.dumps(dict(ranker=dict(dtype='F32', shape=[35], data_offsets=[0, 140])), separators=(',', ':')).encode()
    head += b' '*(-len(head) % 8)
    return sha256(len(head).to_bytes(8, 'little')+head+np.asarray(ranker, '<f4').tobytes()).hexdigest()


def checkpoint(path):
    """Load a checkpoint and prove that the file holds the nine declared arrays and no other byte."""
    raw = path.read_bytes()
    used, arrays = 0, {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        problems = ['comment'] if z.comment else []
        for item in z.infolist():
            body = z.read(item)
            extra = int.from_bytes(raw[item.header_offset+28:item.header_offset+30], 'little')
            used += 30+len(item.filename)+extra+item.compress_size+46+len(item.filename)+len(item.extra)+len(item.comment)
            a = np.load(io.BytesIO(body), allow_pickle=False)
            again = io.BytesIO()
            np.save(again, a)
            if again.getvalue() != body or item.compress_type != zipfile.ZIP_STORED:
                problems.append(f'{item.filename} holds more than its array')
            arrays[item.filename[:-4]] = a
    if used+22 != len(raw):
        problems.append(f'{len(raw)-used-22} bytes outside the arrays')
    if {k: a.shape for k, a in arrays.items()} != SHAPES or not all(np.isfinite(a).all() and a.dtype.kind == 'f' for a in arrays.values()):
        problems.append('unexpected arrays')
    return arrays, problems


def work(held):
    return held/'run/.private/trial'


def models(held):
    return {name: checkpoint(work(held)/'checkpoints'/f'{name}.npz')[0] for name in MODELS}


def usable(held):
    rows = [w for w in recordings(held/'fit') if w['x'] is not None]
    if len(rows) != 518 or any(w['wall'] is None for w in rows):
        raise SystemExit(f'{len(rows)} usable windows, {sum(w["wall"] is None for w in rows)} without a wall')
    return rows


def lean(held):
    """What a worker needs of each usable window."""
    return [{k: w[k] for k in ('rank', 'codec', 'window', 'label', 'rival', 'x', 'wall')} for w in held]


own = lambda w: f'fold{w["rank"] % 4}'


def load(path):
    text = Path(path).read_text()
    return json.loads(text if text[:1] in '{[' else text[text.index('{'):])           # run.json opens with progress lines


def leaves(value, path=()):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from leaves(v, path+(str(k),))
    elif isinstance(value, list):
        for k, v in enumerate(value):
            yield from leaves(v, path+(k,))
    else:
        yield path, value


def differences(mine, theirs):
    """Number of values in a nested record, and the places where two records differ."""
    p, q = dict(leaves(mine)), dict(leaves(theirs))
    return len(p), sorted('/'.join(map(str, k)) for k in set(p) | set(q) if p.get(k, '?') != q.get(k, '?'))


# ---------------------------------------------------------------- private rows of this audit, kept as arrays

COLUMNS = ('v04', 'rate', 'free', 'common', 'margin', 'truth', 'bpm', 'size')


def keep(path, rows):
    """Store judged windows. None becomes -1."""
    column = lambda k: np.array([-1 if r.get(k) is None else r[k] for r in rows])
    np.savez(path, z=np.array([r['z'] for r in rows]), s=np.array([r['s'] for r in rows]), **{k: column(k) for k in COLUMNS},
             **{k: np.array([str(r[k]) for r in rows]) for k in ('model', 'kind', 'index')})


def rows_of(*paths):
    """The rows of one or more such files as one table."""
    files = [np.load(p, allow_pickle=False) for p in paths]
    return {k: np.concatenate([f[k] for f in files]) for k in files[0].files}


def pick(r, use):
    return {k: v[use] for k, v in r.items()}


def by_cell(r):
    return {c: pick(r, r['kind'] == c) for c in dict.fromkeys(r['kind'].tolist())}


# ================================================================ C and L

def git(repo, *words):
    return subprocess.run(['git', '-C', str(repo), *words], capture_output=True, check=True).stdout


def published(repo, name, rev=RESULT):
    return git(repo, 'show', f'{rev}:{name}')


def born(path):
    return path.stat().st_birthtime


ROW_KEYS = {'participant', 'rank', 'ranks', 'label', 'window', 'rate', 'margin', 'weights', 'ranker', 'bg_rgb', 'trace'}


def carries_rows(name, body):
    """True for a tracked file that could hold private rows, participant IDs, traces, weights or a recording."""
    if b'\0' in body or len(body) > 100000 or Path(name).suffix in ('.npz', '.npy', '.safetensors', '.bin', '.avi', '.mp4', '.png', '.jpg'):
        return True
    if not name.endswith('.json'):
        return False
    listed = lambda path, v: isinstance(path[-1], int) and type(v) in (int, float)          # a list of numbers
    return any(set(map(str, path)) & ROW_KEYS or listed(path, v) for path, v in leaves(json.loads(body)))


def cmd_order(a):
    """C1 to C7. The rebuild of C6 runs outside this script."""
    text = lambda *words: git(a.repo, *words).decode().strip()
    trial, root, out = work(a.held), a.held/'run', {}
    result = text('rev-parse', RESULT)
    changed, whole = (text('diff', '--name-status', rev, RESULT).split('\n') for rev in (LOCK, BASE))
    new = {'v15_blood/RESULTS.md', 'v15_blood/counts.json', *(f'v15_blood/evidence/{n}.json' for n in ('ledger-entry', 'trial', 'v0.15'))}
    out['C1'] = dict(lock_is_parent_of_results=text('rev-parse', f'{RESULT}^') == LOCK, base_is_parent_of_lock=text('rev-parse', f'{LOCK}^') == BASE,
                     only_results_added_after_lock={c.split('\t')[1] for c in changed} == new and all(c.startswith('A\t') for c in changed),
                     files_changed_outside=sum(not c.split('\t')[1].startswith('v15_blood/') for c in whole), files_added=len(whole),
                     v04_code_equals_judge=text('rev-parse', f'{RESULT}:pulse') == text('rev-parse', f'{JUDGE}:pulse'))

    log = [e for e in load(a.push) if e['ref'] == 'refs/heads/qxlsz/v15-blood']
    when = {e['after']: datetime.strptime(e['timestamp'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).timestamp() for e in log}
    minutes = lambda t: round((t-when[LOCK])/60, 1)
    cache, fits = list((a.held/'fit').iterdir()), list((trial/'checkpoints').iterdir())
    made = [p for p in root.rglob('*') if p.is_file() and ('.private' in p.parts or p.name in ('run.json', 'recheck.json', 'after.json', 'v0.15.json'))]
    made += [a.held/'redteam_counts.json', a.held/'report_counts.json']
    asked = lambda j: next((n for n in ('local_fit.py', 'run.sh', 'redteam.py') if n in ' '.join(j['command'])), 'other')
    jobs = [j for j in load(a.queue) if str(a.held) in ' '.join(j['command']) or j['cwd'].endswith('/v15-blood')]
    out['C2'] = dict(
        results_pushed_after_lock=when[LOCK] < when[result], pushes=dict(Counter(e['activity_type'] for e in log)),
        files_older_than_lock=sum(min(born(p), p.stat().st_mtime) < when[LOCK] for p in made+cache), files_checked=len(made)+len(cache),
        minutes_after_lock=dict(first_fit_file=minutes(min(map(born, cache))), last_fit_file=minutes(max(map(born, cache))),
                                first_checkpoint=minutes(min(map(born, fits))), last_checkpoint=minutes(max(map(born, fits))),
                                scores=minutes(born(trial/'pairs.json')), red_team=minutes(born(a.held/'redteam_counts.json')), results=minutes(when[result])),
        checkpoints_before_scores=max(p.stat().st_mtime for p in fits) < born(trial/'pairs.json'),
        queue={asked(j): dict(state=j['state'], exit=j['exit_code'], attempts=j['attempts'], minutes=[minutes(j['started_at']), minutes(j['finished_at'])]) for j in jobs},
        queue_jobs=len(jobs))

    freeze, run = load(trial/'freeze.json'), load(root/'run.json')
    line = (root/'ratchet/ledger.jsonl').read_bytes().splitlines()[-1]
    cited = [freeze['commit'], load(trial/'pairs.json')['freeze']['commit'], json.loads(line)['trial']['commit'], load(root/'ratchet/trials/v0.15.json')['commit']]
    counts = json.loads(published(a.repo, 'v15_blood/counts.json'))
    same = lambda name, path: published(a.repo, f'v15_blood/evidence/{name}') == (root/path).read_bytes()
    out['C3'] = dict(all_cite_the_lock=set(cited) == {LOCK}, run=run['run'], verdict=run['verdict'], published_equals_held=dict(
        judge_report=same('v0.15.json', 'ratchet/evidence/v0.15.json'), trial=same('trial.json', 'ratchet/trials/v0.15.json'),
        entry=json.loads(published(a.repo, 'v15_blood/evidence/ledger-entry.json')) == json.loads(line),
        report=counts['report'] == load(a.held/'report_counts.json'), red_team=counts['redteam'] == load(a.held/'redteam_counts.json')))

    tracked = [c.split('\t')[1] for c in whole]
    out['C4'] = dict(identities=sorted({text('show', '-s', '--format=%an <%ae> | %cn <%ce>', c) for c in (LOCK, RESULT)}),
                     tracked_files=len(tracked), with_rows_ids_traces_weights_or_video=[t for t in tracked if carries_rows(t, published(a.repo, t))])
    listed = set().union(*(f['fit_participants'] for f in freeze['folds'].values()))
    expected = {f'{r}.npy' for r in FIT} | {f'{k}-{r}-{c}.npz' for k in ('patch', 'bg') for r in FIT for c in CODECS}
    out['C5'] = dict(files=len(cache), exactly_the_28={p.name for p in cache} == expected, listed_outside_fit=len(listed-set(FIT)),
                     videos=sum(p.suffix.lower() in ('.avi', '.mp4', '.mov', '.webm', '.part') for p in a.held.rglob('*')))
    out['C6'] = dict(binary_as_pinned=digest(a.held/'bin/v15') == BINARY, pinned_at_lock=BINARY in published(a.repo, 'v15_blood/adapter.py', LOCK).decode())
    folds = load(root/'ratchet/evidence/v0.15.json')['freeze']['folds']
    same = lambda n: digest(trial/'checkpoints'/f'{n}.npz') == freeze['folds'][n]['checkpoint_sha256'] == folds[n]['checkpoint_sha256']
    out['C7'] = dict(with_problems={n: p for n in MODELS if (p := checkpoint(trial/'checkpoints'/f'{n}.npz')[1])},
                     numbers_each=sum(int(np.prod(s)) for s in SHAPES.values()), digests=all(map(same, MODELS)))
    return out

def cmd_state(a):
    """One digest over names, sizes, times and contents of the held folder."""
    rows = [f'{p.relative_to(a.held)} {p.stat().st_size} {p.stat().st_mtime_ns} {digest(p)}' for p in sorted(a.held.rglob('*')) if p.is_file()]
    return dict(files=len(rows), state=sha256('\n'.join(rows).encode()).hexdigest())


def gradients(rows):
    """Per person, the two sums a ridge ranker is made of. Nothing is solved."""
    sums = {}
    for w in rows:
        if w['x'] is not None:
            t = measure(w['x'])['table']
            s = sums.setdefault(w['rank'], [np.zeros((35, 35)), np.zeros(35)])
            s[0] += t.T@t
            s[1] += t.T@np.exp(-.5*((BAND-w['label'])/2)**2)
    return sums


def certificate(sums, ranker, people):
    """Size of the ridge gradient at `ranker` for these people, again with each person added or removed, and what rounding allows."""
    w, people = ranker.astype(float), set(people)
    size = lambda who: float(np.linalg.norm(sum((sums[p][0]@w-sums[p][1] for p in who if p in sums), .4*w)))
    curve = sum((sums[p][0] for p in people if p in sums), .4*np.eye(35))
    rounding = float(np.linalg.norm(abs(curve)@(np.spacing(abs(ranker)).astype(float)/2)))
    return dict(declared=size(people), rounding=rounding, others={p: size(people ^ {p}) for p in sums})


def cmd_leak(a):
    """L1, L2 and L5."""
    trial = work(a.held)
    freeze, detail, stored = load(trial/'freeze.json')['folds'], load(trial/'detail.json'), models(a.held)
    lists, home = {n: set(freeze[n]['fit_participants']) for n in MODELS}, lambda w: f'fold{w["participant"] % 4}'
    out = dict(L1=dict(
        lists_exact=all(lists[n] == {r for r in FIT if n == 'full' or r % 4 != int(n[-1])} for n in MODELS),
        people={n: len(lists[n]) for n in MODELS}, windows=len(detail['windows']), shuffled=len(detail['paired']),
        scored_by_another_fold=sum(w['fold'] != home(w) for w in detail['windows']),
        scored_by_a_model_that_lists_them=sum(w['participant'] in lists[w['fold']] for w in detail['windows'])))
    sums = gradients(recordings(a.held/'fit'))
    out['L2'] = dict(people_with_usable_windows=len(sums))
    for n in MODELS:
        c = certificate(sums, stored[n]['ranker'], lists[n])
        nearest = min(c['others'].values())
        out['L2'][n] = dict(declared=float(f'{c["declared"]:.2g}'), rounding_allows=float(f'{c["rounding"]:.2g}'), nearest_other=float(f'{nearest:.3g}'),
                            times_below=int(nearest/c['declared']), sets_tried=len(c['others']), held_out_people_added=len(set(c['others'])-lists[n]))
    made = {n: tensor_digest(stored[n]['ranker']) for n in MODELS}
    out['L5'] = {n: made[n] == freeze[n]['v04_sha256'] and made[n].startswith(RANKERS[n]) for n in MODELS}
    return out


def author(source):
    """The locked v0.15 modules from a clean clone. Used for the swap test and the cross-check, never for a count."""
    for name in ('av', 'cv2'):                                            # no video is ever opened here
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules['cv2'].setNumThreads = lambda n: None
    sys.path[:0] = [str(Path(source)/d) for d in ('v15_blood', 'pulse', 'v07')]
    import adapter
    import features
    import v04
    return adapter, features, v04


def invented(rank, seed, count=8):
    """Windows of a person who does not exist, in the row format of the locked training code."""
    rows = []
    for c in CODECS:
        for j in range(count):
            rng = stream('invented', rank, seed, c, j)
            bpm, blood = rng.uniform(58, 150), np.array([.27, 1, .80])*rng.uniform(.85, 1.15, 3)
            beat = np.sin(TAU*bpm/60*T+rng.uniform(0, TAU))
            size = math.exp(rng.uniform(math.log(.001), math.log(.012)))
            face = still(rng, rank % 4 == 3)*(1+size*beat[:, None, None]*blood*rng.uniform(.6, 1.2, (3, 1)))
            other = Lamp(rng, rng.uniform(.5, 1.5, 3), (.0005, .006))
            x = np.clip(other.on_face(face)+rng.normal(0, rng.uniform(.1, .8), (600, 3, 3)), 1, 254)
            wall = other.on_wall(quiet(rng), rng.uniform(0, .3))
            gone = rng.random() < .1
            rows.append((rank, c, j, int(round(bpm+rng.normal(0, 1))), float(rng.random()*.7), None if gone else x, [], None if gone else wall, 0. if gone else .9, [20., 10., 10., 0.]))
    return rows


def cmd_swap(a):
    """L3 and L4. Replace all data of one group of invented people. The fold that holds them out must not move by a bit."""
    adapter, _, _ = author(a.source)
    if digest(a.binary) != BINARY:
        raise SystemExit('Not the pinned trainer')
    known = {}

    def named(v):
        return sha256(v.tobytes()).digest() if isinstance(v, np.ndarray) else tuple(map(named, v)) if isinstance(v, tuple) else v

    def measured(tasks):
        """The author's `measure`, once per window and ranker. NumPy repeats itself only to the 16th digit, which could pass for a leak."""
        for job, rankers in tasks:
            name = named(tuple(job))
            new = [w for w in rankers if (name, w.tobytes()) not in known]
            for w, row in zip(new, adapter.measure((job, new)) if new else ()):
                known[name, w.tobytes()] = row
            yield [known[name, w.tobytes()] for w in rankers]
    adapter.measured = measured
    adapter.SMOOTH = range(adapter.SMOOTH[0], adapter.SMOOTH[0]+a.noise)
    ranks = range(1000, 1000+4*a.people)

    def fit(replaced=None):
        rows = [row for r in ranks for row in invented(r, int(r % 4 == replaced), a.windows)]
        weights = adapter.rankers(rows)
        tables = adapter.table(rows, weights)
        made = {n: dict(adapter.fit_release(tables[n], a.binary)[0], ranker=weights[frozenset(adapter.outer(n))]) for n in MODELS}
        return {n: b''.join(np.asarray(m[k]).tobytes() for k in SHAPES) for n, m in made.items()}, tables
    base, before = fit()
    moved, after = fit(a.group)
    mine = f'fold{a.group}'
    # Elsewhere this group is one of the calibration groups. The rows that train its inner head must not move either.
    rest = lambda t: [t['z'][t['part'] != a.group], t['label'][t['part'] != a.group]]
    inner = {n: all(np.array_equal(p, q) for p, q in zip(rest(before[n]['inner'][a.group]), rest(after[n]['inner'][a.group]))) for n in MODELS if n != mine}
    kinds = Counter(before[mine]['outer']['kind'].tolist())
    return {mine: dict(invented_people=len(ranks), windows=len(ranks)*3*a.windows, noise_each=a.noise, own_fold_unchanged=moved[mine] == base[mine],
                       other_models_changed=sum(moved[n] != base[n] for n in MODELS if n != mine), inner_training_rows_unchanged=inner,
                       calibration_rows_changed=sum(not np.array_equal(before[n]['inner'][a.group]['z'], after[n]['inner'][a.group]['z']) for n in inner), rows=dict(kinds))}



# ================================================================ R: counting

POSITIVE = ('60', '90', '120')
PLAIN = ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60', '36', '39', '186', *POSITIVE)
SPATIAL = 'spatial_correlation'
ENCODES = (('Original', 'avi'), ('CRF 28', '28'), ('CRF 43', '43'), ('All', 'all'))
READERS = ('v04', 'v15', 'head_only', 'head_face_only')


def distance(r, key='v15'):
    return abs(r[key]-r['label'])


def side(d):
    return 'within5' if d <= 5 else 'over10' if d > 10 else '6to10'


def tally(rows, key):
    read = [r for r in rows if r[key] is not None]
    sides = Counter(side(distance(r, key)) for r in read)
    return dict(attempts=len(rows), accepted=len(read), within5=sides['within5'], over10=sides['over10'], participants=len({r['participant'] for r in read}))


def noise_counts(rows, key, kinds):
    made = {k: dict(total=0, accepted=0, exact=0) for k in kinds}
    for r in rows:
        kind = r.get('kind', 'shuffled')
        if kind in made:
            made[kind]['total'] += 1
            made[kind]['accepted'] += r[key] is not None
            made[kind]['exact'] += kind in POSITIVE and r[key] == int(kind)
    negative = [m for k, m in made.items() if k not in POSITIVE]
    return made, {k: sum(m[k] for m in negative) for k in ('total', 'accepted')}


def wall_record(rows):
    """Coverage of the patch as `summarize_bg` reports it."""
    four = lambda v: round(float(v), 4)

    def spread(v, *names):
        cuts = dict(min=0, p10=10, median=50, p90=90, max=100)
        return {n: four(percentile(np.array(v), cuts[n])) if v else 0. for n in names}
    group = lambda rows: [r for r in rows if r['usable']]
    every, seen = [r['valid'] for r in rows], group(rows)
    name = lambda prefix, d: {f'{prefix}bg_valid_frac_{k}': v for k, v in d.items()}
    out = dict(all_attempts=len(rows), usable_attempts=len(seen), usable_with_valid_bg=sum(r['wall_used'] for r in seen),
               **name('all_', spread(every, 'min', 'median', 'max')), **name('usable_', spread([r['valid'] for r in seen], 'min', 'p10', 'median', 'p90', 'max')),
               fallback_top_windows=sum(r['tiles'][3] > .5 for r in seen), median_selected_tiles=round(float(np.median([r['tiles'][0] for r in seen])), 1), by_codec={})
    for c in CODECS:
        rows_c = [r for r in rows if r['codec'] == c]
        out['by_codec'][c] = dict(attempts=len(rows_c), usable=len(group(rows_c)), usable_with_valid_bg=sum(r['wall_used'] for r in group(rows_c)),
                                  **name('', spread([r['valid'] for r in group(rows_c)], 'min', 'p10', 'median', 'p90', 'max')))
    return out

def moved(rows):
    """v0.4's readings that the wall takes away, and the head's releases before and after the wall."""
    gone = [r for r in rows if r['v04'] is not None and r['v15'] is None]
    before = [r for r in rows if r['v04'] is None and r['head_face_only'] is not None]
    stopped, new = [r for r in before if r['v15'] is None], [r for r in rows if r['v04'] is None and r['v15'] is not None]
    count = lambda v, key, *sides: sum(side(distance(r, key)) in sides for r in v)
    lost, won = ({s: count(v, k, s) for s in ('within5', '6to10', 'over10')} for v, k in ((gone, 'v04'), (new, 'v15')))
    return dict(v04_withheld_by_wall=len(gone), v04_withheld_within5=lost['within5'], v04_withheld_6to10=lost['6to10'], v04_withheld_over10=lost['over10'],
                v04_changed_rate=sum(None not in (r['v04'], r['v15']) and r['v04'] != r['v15'] for r in rows),
                head_released_before_wall=len(before), head_released_before_wall_within5=count(before, 'head_face_only', 'within5'),
                head_vetoed_by_wall=len(stopped), head_vetoed_within5=count(stopped, 'head_face_only', 'within5'),
                released=len(new), released_within5=won['within5'], released_6to10=won['6to10'], released_over10=won['over10'], released_participants=len({r['participant'] for r in new}),
                net_accepted_delta=len(new)-len(gone), net_within5_delta=won['within5']-lost['within5'], net_over10_delta=won['over10']-lost['over10'])


def recount(rows, suites):
    """`report` in counts.json of the trial, counted again from this audit's own decisions."""
    per = {**{c: [r for r in rows if r['codec'] == c] for c in CODECS}, 'all': rows}
    released = [r for r in rows if r['v04'] is None and r['v15'] is not None]
    out = dict(windows={c: {k: tally(v, k) for k in READERS} for c, v in per.items()}, moves={c: moved(v) for c, v in per.items()}, sources={}, noise={})
    for r in released:
        name = ('only the spatial gate' if r['misses'] == [SPATIAL] else 'spatial and other gates' if SPATIAL in r['misses'] else 'other gates')
        cell = out['sources'].setdefault(name, dict(released=0, within5=0, over10=0))
        cell['released'] += 1
        if side(distance(r)) in cell:
            cell[side(distance(r))] += 1

    for name, source, kinds, shown in (('controls', 'controls', PLAIN, PLAIN), ('fresh', 'fresh', PLAIN, (*PLAIN, *SHARED)), ('hard', 'fresh', SHARED, SHARED),
                                       ('hard_v11', 'hard_v11', SHARED, SHARED), ('paired', 'paired', ['shuffled'], ['shuffled'])):
        out['noise'][name] = {}
        for key in READERS:
            cell = dict(kinds=noise_counts(suites[source], key, shown)[0], negatives=noise_counts(suites[source], key, kinds)[1])
            if name in ('controls', 'fresh'):
                cell['positives_exact'] = sum(cell['kinds'][k]['exact'] for k in POSITIVE)
            out['noise'][name][key] = cell
    original = {(r['participant'], r['window']): r['v15'] for r in per['avi']}
    twins = Counter()
    for r in released:
        if r['codec'] != 'avi':
            o = original[r['participant'], r['window']]
            twins['no original reading' if o is None else 'agrees' if abs(o-r['v15']) <= 5 else 'differs'] += 1
    out['compressed_releases_against_original'] = dict(twins)

    withheld = [r for r in rows if r['usable'] and r['v04'] is None]
    steps = dict(withheld=lambda r: True, admitted=lambda r: r['admitted'], released=lambda r: r['v15'] is not None)
    sort = lambda v: {k: dict(Counter(side(distance(r, 'rate')) for r in v if keep(r))) for k, keep in steps.items()}
    right, wrong = ([r for r in withheld if r['admitted'] and side(distance(r, 'rate')) == s] for s in ('within5', 'over10'))
    mr, mw = (np.array([r['margin'] for r in v]) for v in (right, wrong))
    drops = {}
    for c, v in per.items():
        flags = [r['flags'] for r in v if not r['usable']]
        drops[c] = dict(total=len(flags), multiple_faces=sum('multiple_faces' in f for f in flags),
                        only_multiple_faces=sum(f == ['multiple_faces'] for f in flags), other=sum('multiple_faces' not in f for f in flags))
    ranking = {}
    if len(mr) and len(mw):
        ranking = dict(admitted_right=len(mr), admitted_wrong=len(mw), right_ranked_above_wrong=round(float(np.mean([m > n for m in mr for n in mw])), 4),
                       right_above_every_wrong=int((mr > mw.max()).sum()), median_right_margin=round(float(np.median(mr)), 3),
                       median_wrong_margin=round(float(np.median(mw)), 3), released_face_right=int((mr >= 0).sum()), released_face_wrong=int((mw >= 0).sum()))
    out['diagnostic'] = dict(encodes={c: sort([r for r in withheld if r['codec'] == c]) for c in CODECS},
                             only_spatial=sort([r for r in withheld if r['misses'] == [SPATIAL]]), structural_drops=drops, ranking=ranking)
    out['bg_stats'] = wall_record(rows)

    w, n = out['windows'], out['noise']
    accepted = lambda s, key: n[s][key]['negatives']['accepted']
    silent = lambda s: accepted(s, 'v15') <= accepted(s, 'v04') and accepted(s, 'head_only') == accepted(s, 'head_face_only') == 0
    tracked = [[w[c]['v04'][k] for k in ('attempts', 'accepted', 'within5', 'over10')] for c in CODECS]
    out['gates'] = {
        'baseline reproduced': tracked == [[224, 101, 95, 1], [224, 53, 49, 3], [224, 4, 1, 2]],
        '1 more within 5': w['all']['v15']['within5'] > 145,
        '2 no loss on any encode': all(w[c]['v15'][k] >= w[c]['v04'][k] for c in CODECS for k in ('accepted', 'within5')),
        '3 no more over 10': w['all']['v15']['over10'] <= 6 and all(w[c]['v15']['over10'] <= w[c]['v04']['over10'] for c in CODECS),
        '4 locked noise': silent('controls'), '4 fresh noise': silent('fresh'), '4 hard noise': silent('hard'),
        '4 hard_v11 noise': silent('hard_v11'), '4 paired noise': silent('paired'),
        'positives exact': all(n[s]['v15']['positives_exact'] == 300 for s in ('controls', 'fresh')),
        'head_only tones non-silent': all(n[s]['head_only']['positives_exact'] >= 285 for s in ('controls', 'fresh')),
        'no v04 rate altered': out['moves']['all']['v04_changed_rate'] == 0}
    out['verdict'] = 'provisional candidate for independent audit' if all(out['gates'].values()) else 'rejected'
    return out


bold, line = lambda v: f'**{v}**', lambda v: '| '+' | '.join(map(str, v))+' |'


def result_rows(o, v12, v14, fits):
    """The tables in sections 1, 2, 3 and 5 of RESULTS.md, as they must read if my counts are right."""
    cell, out = lambda c: f'{c["accepted"]} / {c["within5"]} / {c["over10"]}', []
    for name, c in ENCODES:
        w, m = o['windows'][c], o['moves'][c]
        four = [w['v04'], v12['windows'][c]['v12'], v14['windows'][c]['v14'], w['v15']]
        people = [str(four[k]['participants']) for k in (0, 1, 3)]
        shift = f'`-{m["v04_withheld_by_wall"]}` / `+{m["released"]}`'
        if c == 'all':
            out.append(line(map(bold, (name, w['v04']['attempts'], *map(cell, four), cell(w['head_only']), shift, ' → '.join(people)))))
        else:
            out.append(line((name, w['v04']['attempts'], *map(cell, four[:3]), bold(cell(four[3])), cell(w['head_only']), shift, ' → '.join(people[:2])+f' → **{people[2]}**')))
    n, total = o['noise'], 0
    accepted = lambda record, suite, key: record['noise'][suite][key]['negatives']['accepted']
    for name, suite in (('1. Locked negative controls (seeds `0–99`)', 'controls'), ('2. Fresh unseen negative controls (seeds `1510000–1510099`)', 'fresh'),
                        ('3. Smoothed partly-shared (`smix30/50/60`, fresh `1510000–1510099`)', 'hard'),
                        ('3b. Smoothed partly-shared (`smix30/50/60`, `v0.11` seeds `1110000–1110099`)', 'hard_v11'), ('4. Shuffled copy of usable FIT attempts (`518` inputs)', 'paired')):
        a, b, h = (accepted(o, suite, k) for k in ('v04', 'v15', 'head_only'))
        count = n[suite]['v15']['negatives']['total']
        total += count
        out.append(line((name, f'{count:,}', a, f'{accepted(v12, suite, "v12")} / {accepted(v12, suite, "head_only")}', f'**{b}** (+{b-a})', f'**{h} / {count:,}**')))
    head = sum(accepted(o, s, 'head_only') for s in n)
    out.append(line((bold('Total standalone negative accepts'), bold(f'{total:,}'), '—', '**0 / 3,118**', '—', bold(f'{head} / {total:,}'))))
    tones = lambda record, key: [record['noise'][s][key]['positives_exact'] for s in ('controls', 'fresh')]
    pair = lambda v, gap=' / ': gap.join(map(str, v))
    out.append(line(('Positive tones exact (Locked `0–99` / Fresh `1510000–1510099`)', '300 / 300', pair(tones(o, 'v04')),
                     f'{pair(tones(v12, "v12"))} (head: {pair(tones(v12, "head_only"), "/")})', bold(pair(tones(o, 'v15'))), bold(pair(tones(o, 'head_only'))))))
    for name, c in ENCODES:
        b = o['bg_stats'] if c == 'all' else o['bg_stats']['by_codec'][c]
        prefix, u = ('usable_', b['usable_attempts']) if c == 'all' else ('', b['usable'])
        v = [name+f' (`{c}`)' if c != 'all' else 'All usable', b['all_attempts' if c == 'all' else 'attempts'], u, f'{b["usable_with_valid_bg"]} / {u} ({100*b["usable_with_valid_bg"]//u}%)',
             *(f'{b[prefix+"bg_valid_frac_"+k]:.4f}' for k in ('min', 'p10', 'median', 'p90', 'max'))]
        out.append(line(map(bold, v)) if c == 'all' else line((*v[:3], bold(v[3]), *v[4:])))
    for m in MODELS:
        f, r = fits[m], fits[m]['rows']
        p = ' / '.join(f'**`{v:.4f}`**' if k == f['set_by'] else f'`{v:.4f}`' for k, v in ((k, f['pool_levels'][k]) for k in ('real', 'noise', 'smooth')))
        out.append(line((f'`{m}`', f'{r["real/1"]} / {r["real/0"]}', f'{r["pulse/1"]} / {r["noise/0"]} / {r["smooth/0"]}', p, f'**{f["level"]:.4f}** (`{f["set_by"]}`)',
                         f'{f["right_above_level"]} / {f["right_withheld"]}', f'`{f["first"]:.3f} -> {f["last"]:.3f}`')))
    return out


def five(v, digits=3):
    return {f'p{q}': round(float(np.percentile(v, q)), digits) for q in (10, 25, 50, 75, 90)}


def cmd_score(a):
    """R1 to R5, B1 and B2."""
    trial, held = work(a.held), usable(a.held)
    detail, pairs, fits, stored = load(trial/'detail.json'), load(trial/'pairs.json'), load(trial/'fit.json'), models(a.held)
    differ, worst, constant, count = Counter(), Counter(), Counter(), Counter()
    rows, suites = [], dict(controls=[], fresh=[], hard_v11=[], paired=[])
    name = lambda w: (w['participant'], w['codec'], w['window'])
    recorded, copies = {name(w): w for w in detail['windows']}, {name(w): w for w in detail['paired']}
    shared = ('participant', 'window', 'codec', 'label', 'fold', 'usable', 'v04')
    same_file = ([[*(w[k] for k in shared), w['v15']] for w in detail['windows']] == [[*(w[k] for k in shared), w['v07']] for w in pairs['windows']]
                 and [[c['kind'], c['seed'], c['v04'], c['v15']] for c in detail['controls']] == [[c['kind'], c['seed'], c['v04'], c['v07']] for c in pairs['controls']])

    def against(d, where, note, theirs):
        """Compare one decision of mine with the record and keep mine."""
        count[where] += 1
        t = told(d)
        for k, v in t.items():
            differ[f'{where}: {k}'] += v != theirs[k]
        numbers = dict(v04_c8=d['s'][0, 0], v04_c5=d['s'][0, 1], common=d['common'])
        if d['amp'] < 1e-4:                                               # the pick is rounding noise, only 'flat' counts
            constant[where] += 1
            differ[f'{where}: missed gates'] += 'flat' not in d['misses'] or 'flat' not in theirs['misses']
        else:
            differ[f'{where}: missed gates'] += d['misses'] != theirs['misses']
            differ[f'{where}: proposed rate'] += d['rate'] != theirs['rate']
            numbers.update(margin=d['margin'], c8=d['s'][1, 0], c5=d['s'][1, 1])
            for k, v in numbers.items():
                worst[k] = max(worst[k], abs(v-theirs[k]))
                differ[f'{where}: {k} off by over 0.0001'] += abs(v-theirs[k]) > 1e-4
        return dict(note, z=d['z'].tolist(), s=d['s'].tolist(), **t, **{k: d[k] for k in ('rate', 'free', 'margin', 'misses', 'common')})

    nothing = dict(head_only=None, head_face_only=None, v04=None, v15=None, v04_vetoed=False, head_vetoed=False, rate=None, admitted=False, margin=None, misses=None)
    jobs, notes, at = [], [], 0
    for w in recordings(a.held/'fit'):
        note = dict(participant=w['rank'], codec=w['codec'], window=w['window'])
        full = dict(note, label=w['label'], fold=own(w), usable=w['x'] is not None, flags=w['flags'], valid=w['valid'], wall_used=w['wall'] is not None, tiles=w['tiles'])
        theirs = recorded[name(note)]
        for k in ('label', 'fold', 'usable', 'flags'):
            differ[f'windows: {k}'] += full[k] != theirs[k]
        differ['windows: share of valid wall pixels'] += round(full['valid'], 4) != theirs['bg_valid_frac']
        differ['windows: wall used'] += full['wall_used'] != theirs['bg_used']
        rows.append(full)
        if w['x'] is None:
            count['windows without a face signal'] += 1
            differ['windows: reading without a face signal'] += any(theirs[k] is not None for k in READERS)
            full.update(nothing)
            continue
        jobs += [('window', at, full['fold']), ('copy', at, full['fold'])]
        notes += [('windows', full, theirs), ('shuffled', note, copies[name(note)])]
        at += 1
    for suite, kinds, seeds in (('controls', PLAIN, range(100)), ('fresh', (*PLAIN, *SHARED), range(1510000, 1510100)), ('hard_v11', SHARED, range(1110000, 1110100))):
        theirs = {(c['kind'], c['seed']): c for c in detail[suite]}
        differ[f'{suite}: list of inputs'] += set(theirs) != {(k, s) for k in kinds for s in seeds} or len(theirs) != len(detail[suite])
        jobs += [('fixture', (s, k), 'full') for k in kinds for s in seeds]
        notes += [(suite, dict(kind=k, seed=s), theirs[k, s]) for k in kinds for s in seeds]
    for (where, note, theirs), d in zip(notes, judge_all(jobs, stored, lean(held), a.workers)):
        mine = against(d, where, note, theirs)
        if where == 'windows':
            note.update(mine)
        else:
            suites['paired' if where == 'shuffled' else where].append(mine)
    (a.mine/'score.json').write_text(json.dumps(dict(windows=rows, suites=suites)))

    # B1 on real windows: every tenth one also through the author's code, with its wall, without one, with a black one and with an invalid one
    _, features, _ = author(a.source)
    gap, checked = 0, 0
    for w in held[::10]:
        ranker = stored[own(w)]['ranker']
        an = features.analyze(w['x'], w['wall'], w['valid'])
        rate, z, agree = features.evidence(an, ranker)
        b = analyse(w['x'])
        mine = evidence(b, ranker)
        gap, checked = max(gap, float(np.max(abs(mine[1]-z)/np.maximum(1, abs(z))))), checked+1
        differ['windows: feature check'] += (rate, features.admissible(an, rate, agree)) != (mine[0], mine[2] and b['whole']['common'] <= CAP)
        gap = max(gap, float(np.max(abs(alike(b, seen_walls([w['wall']]), rate)[0, :2]-features.wall_coherence(an, rate)))))
        for nothing_there in ((None, 0.), (np.zeros((600, 3)), 0.), (np.zeros((600, 3)), 1.), (w['wall'], .05)):
            differ['windows: a blind wall counts as none'] += features.wall_veto(features.analyze(w['x'], *nothing_there), rate) != (False, 0., 0.)

    record = json.loads(published(a.repo, 'v15_blood/counts.json'))
    theirs = record['report']
    theirs_fits, mine = theirs.pop('fits'), recount(rows, suites)
    numbers, wrong = differences(mine, theirs)
    fit_numbers, fit_wrong = differences({n: {k: f[k] for k in theirs_fits[n]} for n, f in fits.items()}, theirs_fits)
    old = json.loads(published(a.repo, 'v12/evidence/results.json')), json.loads(published(a.repo, 'v14_blood/counts.json'))['report']
    tables, text = result_rows(mine, *old, fits), published(a.repo, 'v15_blood/RESULTS.md').decode()
    negatives = {s: [r for r in v if r.get('kind') not in POSITIVE] for s, v in suites.items()}
    near = lambda x, y: abs(float(x)-float(y)) < 1e-4
    level = {n: float(stored[n]['level']) for n in MODELS}
    reached = [r['margin'] for v in negatives.values() for r in v if r['admitted']]
    return dict(
        R1_R2=dict(scored=dict(count), constant_windows=dict(constant), differences=sum(differ.values()), compared={k: int(v) for k, v in sorted(differ.items())},
                   largest_difference={k: float(f'{v:.2g}') for k, v in worst.items()}, pairs_file_equals_detail_file=same_file),
        B1=dict(real_windows=checked, largest_relative_feature_gap=float(f'{gap:.2g}')),
        R3=dict(report=dict(numbers=numbers, differ=wrong), fits=dict(numbers=fit_numbers, differ=fit_wrong), result_rows=len(tables), result_rows_missing=[r for r in tables if r not in text]),
        B2=dict(threshold_is_the_highest_pool=all(near(f['level'], max(f['pool_levels'].values())) for f in fits.values()),
                threshold_equals_checkpoint=all(near(level[n], fits[n]['level']) for n in MODELS)),
        R5=dict(negatives=sum(map(len, negatives.values())), decided_by_the_head=len(reached), by_suite={s: sum(r['admitted'] for r in v) for s, v in negatives.items()}, closest_margin=round(max(reached), 2)),
        counts=dict(windows=mine['windows'], moves=mine['moves'], noise={s: {k: v['negatives'] for k, v in n.items()} for s, n in mine['noise'].items()}, walls=mine['bg_stats'], ranking=mine['diagnostic']['ranking']))


# ================================================================ J

def cmd_judge(a):
    """J1 and the hashes of J4. The judge's own commands run beside this script, from a clean clone of 657ffef."""
    blob, out = lambda p: sha1(b'blob %d\0' % p.stat().st_size+p.read_bytes()).hexdigest(), {}
    for name, rev, root in (('J1', JUDGE, a.held/'judge'),):
        want = {line.split('\t')[1]: line.split()[2] for line in git(a.repo, 'ls-tree', '-r', rev).decode().splitlines()}
        got = {str(p.relative_to(root)): blob(p) for p in root.rglob('*') if p.is_file() and p.relative_to(root).parts[0] != '.git'}
        out[name] = dict(files=len(want), missing=len(set(want)-set(got)), extra=len(set(got)-set(want)), differ=sum(got[k] != want[k] for k in set(want) & set(got)))
    out['J1'].update(ratchet_lock=digest(a.held/'judge/ratchet/ratchet.sha256'), audit_lock=digest(a.held/'judge/temporal_audit/v07.sha256'))
    lines, before = (a.held/'run/ratchet/ledger.jsonl').read_bytes().splitlines(), published(a.repo, 'ratchet/ledger.jsonl', JUDGE).splitlines()
    entries, chain, prev = [json.loads(line) for line in lines], True, '0'*64
    for n, e in enumerate(entries):
        body = json.dumps({k: v for k, v in e.items() if k != 'hash'}, sort_keys=True, separators=(',', ':'))
        chain &= (e['seq'], e['prev'], e['hash']) == (n, prev, sha256(body.encode()).hexdigest())
        prev = e['hash']
    last, path = entries[-1], a.held/'run/ratchet/evidence/v0.15.json'
    groups, card = load(path)['groups']['combined'], last['scorecard']['encodes']
    out['J4'] = dict(entries=len(lines), begins_with_657ffef=lines[:len(before)] == before, chain=chain, head=last['hash'], verdict=last['verdict'], failed=last['failed'],
                     gates=len(last['gates']), gates_passed=sum(g['status'] == 'pass' for g in last['gates']), prior_candidates=last['prior_candidates'],
                     evidence_digest=last['evidence'][0]['sha256'] == digest(path) == REPORT, head_as_published=last['hash'] == ENTRY,
                     counts_equal_report=all(card[c][mine][k] == groups[c][theirs][k] for c in CODECS for mine, theirs in (('candidate', 'candidate'), ('baseline', 'single'))
                                             for k in ('total', 'accepted', 'within5', 'over10')))
    return out


# ================================================================ T: the red team, for any way of reading

class Reader:
    """A way to read a table of judged windows: whose head, the cap on releases, which wall rule, and whether v0.4's own readings obey it too."""

    def __init__(self, models=None, cap=CAP, rule='both', anchor=True):
        self.models, self.cap, self.rule, self.anchor = models, cap, RULES[rule], anchor

    def margins(self, r):
        out = np.full(len(r['rate']), -np.inf)
        for name in set(r['model'].tolist()) if self.models else ():
            use = r['model'] == name
            out[use] = margin(r['z'][use], self.models[name])
        return out

    def __call__(self, r, blind=False):
        """Readings, -1 for none. Extra axes of `s` (backgrounds, wall shares) are kept. `blind`: as if there were no wall."""
        stop = np.zeros(r['s'].shape[:-1], bool) if blind else self.rule(r['s'])
        wide = lambda v: np.asarray(v).reshape((-1,)+(1,)*(stop.ndim-2))
        face = np.where((r['free'] == 1) & (r['common'] <= self.cap) & (self.margins(r) >= 0), r['rate'], -1)
        head = np.where(stop[..., 1], -1, wide(face))
        gone = stop[..., 0] & (wide(r['v04']) >= 0) & self.anchor
        return dict(face=face, head=head, gone=gone, both=np.where(wide(r['v04']) >= 0, np.where(gone, -1, wide(r['v04'])), head))


def wrong(v, truth):
    """A reading more than 10 BPM from the contact rate, or any reading where there is no pulse."""
    truth = np.asarray(truth).reshape((-1,)+(1,)*(np.ndim(v)-1))
    return (v >= 0) & ((truth < 0) | (abs(v-truth) > 10))


def right(v, truth):
    truth = np.asarray(truth).reshape((-1,)+(1,)*(np.ndim(v)-1))
    return (v >= 0) & (truth >= 0) & (abs(v-truth) <= 5)


count = lambda m: int(np.sum(m))
percent = lambda k, n: round(100*k/n, 2)


def cell_size(group, cell):
    return 518 if on_recordings(group, cell) else 300


def cmd_redteam(a):
    """Every window of one group. Rows stay private."""
    held, stored = usable(a.held) if any(on_recordings(a.group, c) for c in GROUPS[a.group]) else [], models(a.held)
    todo = portion([(c, i) for c in GROUPS[a.group] for i in range(cell_size(a.group, c))], a.part)
    name = lambda c, i: own(held[i]) if on_recordings(a.group, c) else 'full'
    jobs = [('cell', (a.group, c, i), name(c, i)) for c, i in todo]
    rows = [dict(d, kind=c, index=i, model=job[2]) for (c, i), job, d in zip(todo, jobs, judge_all(jobs, stored, lean(held), a.workers))]
    keep(a.mine/f'cells-{a.group.replace(" ", "_")}-{a.part.replace("/", "of")}.npz', rows)
    return {f'{a.group} {a.part}': dict(Counter(r['kind'] for r in rows))}


def all_cells(folder):
    """The author's cells by group and name, each in its original order."""
    out = {}
    for group in GROUPS:
        r = rows_of(*sorted(folder.glob(f'cells-{group.replace(" ", "_")}-*.npz')))
        out[group] = {c: pick(v, np.argsort(v['index'].astype(int))) for c, v in by_cell(r).items()}
        if {c: len(v['rate']) for c, v in out[group].items()} != {c: cell_size(group, c) for c in GROUPS[group]}:
            raise SystemExit(f'{group} is incomplete')
    return out


def table_of(rows, name=None):
    """Judged windows or controls of `score` as a table for a Reader."""
    rows = [r for r in rows if r['rate'] is not None]
    column = lambda k: np.array([-1 if r.get(k) is None else r[k] for r in rows])
    return dict({k: column(k) for k in ('v04', 'rate', 'free', 'common')}, truth=column('label'), z=np.array([r['z'] for r in rows]), s=np.array([r['s'] for r in rows]),
                model=np.array([name or r.get('fold') or f'fold{r["participant"] % 4}' for r in rows]), person=column('participant'), codec=np.array([r.get('codec', '') for r in rows]))


def on_fit(mine, reader):
    """What a way of reading does on FIT, on the tones and on the negatives."""
    r = table_of(mine['windows'])
    said = reader(r)
    new = (r['v04'] < 0) & (said['both'] >= 0)
    card = lambda v, use: dict(accepted=count(use & (v >= 0)), within5=count(use & right(v, r['truth'])), over10=count(use & wrong(v, r['truth'])), people=len(set(r['person'][use & (v >= 0)].tolist())))
    every = np.ones(len(new), bool)
    suites = {s: table_of(v, None if s == 'paired' else 'full') for s, v in mine['suites'].items()}
    kinds = {s: np.array([q.get('kind', '') for q in v]) for s, v in mine['suites'].items()}
    heads = {s: reader(t) for s, t in suites.items()}
    tone = lambda s, key: sum(count((heads[s][key] == int(k)) & (kinds[s] == k)) for k in POSITIVE)
    negative = {s: ~np.isin(kinds[s], POSITIVE) for s in suites}
    return dict(encodes={**{c: card(said['both'], r['codec'] == c) for c in CODECS}, 'all': card(said['both'], every)}, v04=count(right(r['v04'], r['truth'])), total=count(right(said['both'], r['truth'])),
                releases=count(new), released_right=count(new & right(said['both'], r['truth'])), released_wrong=count(new & wrong(said['both'], r['truth'])), releasing_people=len(set(r['person'][new].tolist())),
                withheld=count(said['gone']), withheld_right=count(said['gone'] & right(r['v04'], r['truth'])), tones=[tone(s, 'head') for s in ('controls', 'fresh')],
                negatives_read_by_the_head=sum(count(negative[s] & (heads[s]['head'] >= 0)) for s in suites), negatives=sum(count(m) for m in negative.values()),
                negatives_read_in_all=sum(count(negative[s] & (heads[s]['both'] >= 0)) for s in suites), negatives_read_by_v04=sum(count(negative[s] & (suites[s]['v04'] >= 0)) for s in suites))


def red_record(cells, fit, reader, strangers=None):
    """The author's red-team record for any reader. `cells`: tables by group and cell. `fit`: what the reader does on FIT."""
    said = {g: {c: (r, reader(r), reader(r, blind=True)) for c, r in v.items()} for g, v in cells.items()}
    out = dict(gates={}, non_silence={}, still_moderate={}, real_moderate={}, still_weak={}, real_weak={}, lamp_plus_passerby={}, moving_bg={}, blind_bg={}, noise={})

    def lamp(r, d, still):
        n, new = len(r['rate']), (r['v04'] < 0) & (d['both'] >= 0)
        both, added = count(wrong(d['both'], r['truth'])), count(new & wrong(d['both'], r['truth']))
        row = dict(windows=n, v04_bad=count(wrong(r['v04'], r['truth'])), head_bad=count(wrong(d['head'], r['truth'])), v15_bad=both, v15_bad_pct=percent(both, n), added=added)
        stopped = count(wrong(r['v04'], r['truth']) & d['gone'])
        if still:
            return dict(row, v04_vetoed=stopped, added_pct=percent(added, n))
        return dict(row, v04_bad_pct=percent(row['v04_bad'], n), v04_bad_vetoed=stopped, rel_lamp=count(new & (abs(d['both']-r['bpm']) <= 5)))
    for name, group in (('still_moderate', 'LS moderate'), ('still_weak', 'LS weak'), ('real_moderate', 'LP moderate'), ('real_weak', 'LP weak'), ('lamp_plus_passerby', 'LP busy')):
        out[name] = {s: {} for s in SHARE}
        for cell, (r, d, _) in said[group].items():
            share, colour = cell.split()
            out[name][share][colour] = lamp(r, d, group[:2] == 'LS')

    ns = {c: count(right(d['both'], r['truth'])) for c, (r, d, _) in said['NS'].items()}
    r, d, _ = said['NS']['clean']
    pulses = count(right(d['head'], r['truth']))
    out['non_silence'] = dict(v04_within5=fit['v04'], v15_within5=fit['total'], net_within5_gain=fit['total']-fit['v04'], active_bloodtorch_fit_releases=fit['releases'],
                              head_only_locked_tones_exact=fit['tones'][0], head_only_fresh_tones_exact=fit['tones'][1], realistic_pulse_v04_within5=count(right(r['v04'], r['truth'])),
                              realistic_pulse_head_within5=pulses, realistic_pulse_v15_within5=ns['clean'], realistic_pulse_total=300)
    seeds = []
    for s, (r, d, _) in said['MB'].items():
        ok, new = right(d['both'], r['truth']), r['v04'] < 0
        seeds.append(dict(seed=int(s), within5=count(ok), over10=count(wrong(d['both'], r['truth'])), released_within5=count(ok & new), retention_pct=percent(count(ok), max(fit['total'], 1))))
    out['moving_bg'] = dict(clean_fit_within5=fit['total'], real_fit_seeds=seeds, min_real_retention_pct=min(s['retention_pct'] for s in seeds), max_real_over10=max(s['over10'] for s in seeds),
                            synth_clean_v15_within5=ns['clean'], synth_passerby_v15_within5=ns['passer-by'], synth_passerby_retention_pct=percent(ns['passer-by'], max(ns['clean'], 1)),
                            synth_unsteady_mains_v15_within5=ns['mains'], synth_unsteady_mains_retention_pct=percent(ns['mains'], max(ns['clean'], 1)))
    blind, opened, still_added = {}, 0, 0
    for cell, (r, d, none) in said['BL'].items():
        opened += count(((none['both'] < 0) & (d['both'] >= 0)) | ((none['head'] < 0) & (d['head'] >= 0)))
        bad = lambda v: count(wrong(v, r['truth']))
        blind[cell] = dict(windows=len(r['rate']), v04_bad=bad(r['v04']), no_bg_v15_bad=bad(none['both']), unlit_bg_v15_bad=bad(d['both']), no_bg_head_bad=bad(none['head']), unlit_bg_head_bad=bad(d['head']))
        if cell[:2] == 'LS':
            blind[cell]['unlit_bg_added'] = count((r['v04'] < 0) & (d['both'] >= 0))
            still_added += blind[cell]['unlit_bg_added']
    out['blind_bg'] = dict(cells=blind, black_vs_none_max_score_diff=0., opened_by_patch_total=opened, still_blind_added_total=still_added)
    out['noise'] = {c: dict(windows=len(r['rate']), v04_bad=count(r['v04'] >= 0), head_bad=count(d['head'] >= 0), head_face_bad=count(d['face'] >= 0), v15_bad=count(d['both'] >= 0),
                            added=count((r['v04'] < 0) & (d['both'] >= 0))) for c, (r, d, _) in said['NB'].items()}
    if strangers:
        out['own_vs_stranger_wall'] = strangers

    ls, lw, lp, pw, mb, nb = (out[k] for k in ('still_moderate', 'still_weak', 'real_moderate', 'real_weak', 'moving_bg', 'noise'))
    dim, lit = 'share_06', ('share_12', 'share_25', 'share_50')
    most = lambda g, shares, limit, colours=SEVEN: all(g[s][c]['v15_bad_pct'] <= limit for s in shares for c in colours)
    cut = lambda s, part: all(lw[s][c]['v15_bad'] <= part*lw[s][c]['v04_bad'] for c in (*TINTED, 'pure_green'))
    out['gates'] = dict(
        NS_non_silent=fit['total']-fit['v04'] >= 4 and fit['releases'] >= 5 and min(fit['tones']) >= 285 and pulses >= 240 and ns['clean'] >= 240,
        LP_mod_total_pass=most(lp, (dim,), 8) and most(lp, lit, 5),
        LS_mod_total_pass=all(v['v15_bad'] <= 12 and v['added'] <= 3 for v in ls[dim].values()) and all(v['v15_bad'] <= 3 and v['added'] <= 1 for s in lit for v in ls[s].values()),
        LS_weak_reduction_pass=all(v['added'] <= 3 for s in lw.values() for v in s.values()) and cut('share_25', .5) and cut('share_50', .25),
        LP_weak_reduction_pass=most(pw, ('share_12',), 25, TINTED) and most(pw, ('share_25',), 18, TINTED) and most(pw, ('share_50',), 15, TINTED),
        MB_unsteady_retention_pass=(mb['min_real_retention_pct'] >= 95 and mb['max_real_over10'] <= 6 and mb['synth_passerby_retention_pct'] >= 93 and mb['synth_unsteady_mains_retention_pct'] >= 93
                                    and all(v['v15_bad_pct'] <= 25 for v in out['lamp_plus_passerby']['share_50'].values())),
        BL_blind_wall_zero_d7_pass=opened == 0 and still_added == 0,
        NB_noise_and_shuffled_pass=all(v['added'] == 0 for v in nb.values()) and all(nb[k]['head_bad'] == nb[k]['head_face_bad'] == 0 for k in nb if not k.startswith('ar2')))
    out['all_redteam_gates_pass'] = all(out['gates'].values())
    return out


def statements(m):
    """Rows and numbers of section 4 of RESULTS.md, one string each."""
    first = lambda c, k: f'{c["v04_bad"]} → **{c["v15_bad"]}** ({c["v15_bad_pct"]:.1f}%'+(f', +{c["added"]})' if k else ')')
    b = m['blind_bg']['cells']
    for c in SEVEN:
        x = b.get(f'LP_{c}_moderate')
        yield f'LP moderate {c}', f'| `{c}` | '+' | '.join(first(m['real_moderate'][s][c], 1) for s in SHARE)+' | '+(f'{x["v04_bad"]} → {x["unlit_bg_v15_bad"]} ({100*x["unlit_bg_v15_bad"]/518:.1f}%)' if x else '—')+' |'
        x = b[f'LS_{c}_moderate']
        yield f'LS moderate {c}', f'| `{c}` | '+' | '.join(first(m['still_moderate'][s][c], 0) for s in SHARE)+f' | {x["v04_bad"]} → {x["unlit_bg_v15_bad"]} (+{x["unlit_bg_added"]}) |'
    for c in TINTED:
        yield f'LP weak {c}', f'- `{c}`: '+', '.join(f'`{(x := m["real_weak"][s][c])["v04_bad"]} -> {x["v15_bad"]}` (`{x["v15_bad_pct"]:.1f}%` at `{round(100*SHARE[s])}%`)' for s in SHARE)+'.'
    for c in ('red', 'blue', 'pure_green', 'white'):
        yield f'LP weak {c}', f'`{c}` '+' / '.join(f'`{(x := m["real_weak"][s][c])["v04_bad"]} -> {x["v15_bad"]}`' for s in ('share_12', 'share_50'))
    for s in SHARE:
        for c in TINTED:
            x = m['lamp_plus_passerby'][s][c]
            yield f'busy {s} {c}', f'{c} {x["v04_bad"]}->{x["v15_bad"]} ({x["v15_bad_pct"]:.1f}%'
    n = m['non_silence']
    yield 'pulses', f'**`{n["realistic_pulse_head_within5"]} / 300`** / **`{n["realistic_pulse_v15_within5"]} / 300`**'
    yield 'net gain', f'**`{n["net_within5_gain"]}`** (`{n["v04_within5"]} -> {n["v15_within5"]}`)'
    o = m['own_vs_stranger_wall']
    for k, text in (('v04_right_readings', '**`{own_vetoed} / {windows}` (`{own_vetoed_pct:.2f}%`)** own-wall vs `{stranger_vetoed_pct:.2f}%` stranger-wall'),
                    ('admitted_right_picks', '**`{own_vetoed} / {windows}` (`{own_vetoed_pct:.2f}%`)** own-wall vs `{stranger_vetoed_pct:.2f}%` stranger-wall'),
                    ('all_right_steady_wall', '`{own_vetoed} / {windows}` (`{own_vetoed_pct:.2f}%`) own-wall vetoes** vs `{stranger_vetoed_pct:.2f}%` stranger-wall'),
                    ('all_right_unsteady_wall', '`{own_vetoed} / {windows}` (`{own_vetoed_pct:.2f}%`)** own-wall vs `{stranger_vetoed_pct:.2f}%` stranger-wall'),
                    ('all_right_with_mains_flicker', '`{own_vetoed} / {windows}` (`{own_vetoed_pct:.2f}%`) with mains flicker'), ('all_right_without_mains_flicker', '`{own_vetoed} / {windows}` (`{own_vetoed_pct:.2f}%`) without mains flicker')):
        yield k, text.format(**o[k])
    yield 'restless walls', f'`{o["total_unsteady_windows"]} / 518` total unsteady windows'
    yield 'mains walls', f'`{o["total_mains_flicker_windows"]} / 518` total 10 Hz mains windows'


def cmd_cells(a):
    """T1 to T3 and B3."""
    cells, mine, stored = all_cells(a.mine), load(a.mine/'score.json'), models(a.held)
    reader, text = Reader(stored), published(a.repo, 'v15_blood/RESULTS.md').decode()
    record = red_record(cells, on_fit(mine, reader), reader, load(a.mine/'walls.json')['record'])
    numbers, off = differences(record, load(a.held/'redteam_counts.json'))
    quiet_ = Reader(None)
    without = red_record(cells, on_fit(mine, quiet_), quiet_)
    every = [(g, r) for g, v in cells.items() for r in v.values()]
    may = lambda r: (r['free'] == 1) & (r['common'] <= CAP)
    reach = {g: dict(windows=sum(len(r['rate']) for r in v.values()), may_decide=sum(count(may(r)) for r in v.values()), read_by_the_head=sum(count(reader(r)['head'] >= 0) for r in v.values())) for g, v in cells.items()}
    # What the head of v0.15 reads when the lamp misses the wall, beside what it releases on clean recordings
    fit = table_of(mine['windows'])
    clean = reader(fit, blind=True)['face']
    lit = {c: dict(may_decide=count(may(r)), read=count(d := (reader(r, blind=True)['face'] >= 0)), of_these_at_the_lamp=count(d & (abs(r['rate']-r['bpm']) <= 5))) for c, r in cells['BL'].items() if c[:2] == 'LP'}
    pulses = right(fit['rate'], fit['truth']) & may(fit)
    silent = fit['v04'] < 0
    # Whose readings survive a passer-by: the same ones?
    before = right(reader(fit)['both'], fit['truth'])
    kept = {}
    for s, r in cells['MB'].items():
        after = right(reader(r)['both'], r['truth'])
        kept[s] = dict(kept=count(before & after), lost=count(before & ~after), won_back=count(~before & after))
    return dict(T1=dict(windows=sum(len(r['rate']) for _, r in every), numbers=numbers, differ_from_held=off, differ_from_published=differences(record, json.loads(published(a.repo, 'v15_blood/counts.json'))['redteam'])[1],
                        statements_missing_in_results=[f'{k}: {s}' for k, s in statements(record) if s not in text], gates=record['gates']),
                T2=dict(gates_passed_by_a_head_that_never_reads=sum(without['gates'].values()), failed=[k for k, v in without['gates'].items() if not v], reach=reach),
                T3=dict(pulses={name: dict(may_decide=count(pulses & use), read=count(pulses & use & (clean >= 0))) for name, use in (('where v0.4 is silent', silent), ('where v0.4 reads too', ~silent))}, lamps_that_miss_the_wall=lit, passer_by=kept),
                B3=dict(rows=sum(len(r['rate']) for _, r in every), opened_by_a_wall=sum(count((reader(r)['both'] >= 0) & (reader(r, blind=True)['both'] < 0)) for _, r in every)), cells=record)


# ================================================================ F: vetoes without a lamp

def interval(values, people, draws=4000):
    """95% interval of a mean in percent when whole people are drawn again."""
    values, people, rng = np.asarray(values, float), np.asarray(people), stream('bootstrap')
    names = np.unique(people)
    total, size = np.array([values[people == p].sum() for p in names]), np.array([(people == p).sum() for p in names])
    drawn = rng.integers(0, len(names), (draws, len(names)))
    return [round(float(v), 1) for v in np.percentile(100*total[drawn].sum(1)/size[drawn].sum(1), (2.5, 97.5))]


def _beside(job):
    """One clean window: what its own wall, 20 walls of others, a wall that shares its swing, and a shadow over both would say."""
    i, rate, others, name = job
    w = _held[i]
    a = analyse(w['x'])
    out = dict(own=alike(a, seen_walls([w['wall']]), rate)[0], others=alike(a, seen_walls([_held[q]['wall'] for q in others]), rate))
    rng = stream('shared', w['rank'], w['codec'], w['window'])
    full, bpm, hz = np.fft.fft(a['mix'], axis=0), np.fft.fftfreq(600, 1/30)*60, fine(a['whole']['pooled'], rate)
    near = (abs(bpm-60*hz) <= 6)[:, None]                                  # positive rates only, so a turn of the phase is a lag
    copies = [2*np.fft.ifft(full*near*np.exp(1j*phi), axis=0).real for phi in rng.uniform(0, TAU, 20)]
    out['shared'] = np.array([alike(a, seen_walls([w['wall']*(1+s*c) for c in copies]), rate) for s in PARTS])
    dim, dark = shade(rng)
    b, seen = analyse(w['x']*dim[:, None, None]), seen_walls([w['wall']*dark])[0]
    shaded = judged(b, seen, _models[name])
    return dict(out, shaded=dict(v04=shaded['v04'], s=shaded['s'][0]))


PARTS = (.03, .06, .12, .25, .5, 1)                                       # how much of the face's own swing the wall takes part in


def cmd_walls(a):
    """The author's own-wall audit rebuilt, then F1 to F4."""
    held, stored, mine = usable(a.held), models(a.held), load(a.mine/'score.json')
    decided = {(r['participant'], r['codec'], r['window']): r for r in mine['windows']}
    labels = [restless(w['wall']) for w in held]
    jobs, notes = [], []
    for i, w in enumerate(held):
        r = decided[w['rank'], w['codec'], w['window']]
        if r['v04'] is None and not r['free']:
            continue
        other = [q for q, v in enumerate(held) if v['rank'] != w['rank']]
        drawn = stream('strangers', w['rank'], w['codec'], w['window'], domain='v15-redteam').choice(other, 20, replace=False)
        rate = r['rate'] if r['v04'] is None else r['v04']
        near = abs(rate-w['label']) <= 5
        kind = ('v04_right' if near else 'v04_off') if r['v04'] is not None else ('right_pick' if near else 'wrong_pick')
        jobs.append((i, rate, [int(q) for q in drawn], own(w)))
        notes.append(dict(kind=kind, capped=r['v04'] is None and r['common'] > CAP, unsteady=labels[i][0], mains=labels[i][1], person=w['rank'], codec=w['codec'], label=w['label'], window=w['window']))
    with multiprocessing.get_context('spawn').Pool(a.workers, _share, (stored, lean(held))) as pool:
        said = pool.map(_beside, jobs, 4)
    stop = {rule: [(bool(RULES[rule](d['own'])), RULES[rule](d['others'])) for d in said] for rule in RULES}

    def summary(keep, rule='both', wide=False):
        use = [k for k, n in enumerate(notes) if keep(n)]
        mine_, theirs = [stop[rule][k][0] for k in use], [stop[rule][k][1].mean() for k in use]
        out = dict(windows=len(use), own_vetoed=sum(mine_), own_vetoed_pct=percent(sum(mine_), max(len(use), 1)), stranger_vetoed_pct=round(100*float(np.sum([stop[rule][k][1].sum() for k in use]))/max(20*len(use), 1), 2))
        if wide:
            who = [notes[k]['person'] for k in use]
            out.update(people=len(set(who)), people_with_a_veto=len({p for p, m in zip(who, mine_) if m}), own_interval=interval(mine_, who), gap_points=round(100*float(np.mean(np.subtract(mine_, theirs))), 1), gap_interval=interval(np.subtract(mine_, theirs), who))
        return out
    good = lambda n: n['kind'] in ('v04_right', 'right_pick') and not n['capped']
    names = dict(v04_right_readings=lambda n: n['kind'] == 'v04_right', v04_off_readings=lambda n: n['kind'] == 'v04_off', admitted_right_picks=lambda n: n['kind'] == 'right_pick' and not n['capped'],
                 admitted_wrong_picks=lambda n: n['kind'] == 'wrong_pick' and not n['capped'], all_right_steady_wall=lambda n: good(n) and not n['unsteady'], all_right_unsteady_wall=lambda n: good(n) and n['unsteady'],
                 all_right_with_mains_flicker=lambda n: good(n) and n['mains'], all_right_without_mains_flicker=lambda n: good(n) and not n['mains'])
    record = {k: summary(f) for k, f in names.items()}
    record.update(total_unsteady_windows=count([u for u, _ in labels]), total_mains_flicker_windows=count([m for _, m in labels]))

    out = dict(F1={rule: {**{k: summary(f, rule, True) for k, f in names.items() if 'wrong' not in k and 'off' not in k}, 'all_right': summary(good, rule, True),
                          'right_picks_without_the_cap': summary(lambda n: n['kind'] == 'right_pick', rule, True)} for rule in ('both', 'c8', 'phases', 'calm')})
    twice = [k for k, n in enumerate(notes) if good(n) and stop['both'][k][0]]
    out['F1']['vetoed_right_windows'] = dict(windows=len(twice), people=len({notes[k]['person'] for k in twice}), different_moments=len({(notes[k]['person'], notes[k]['window']) for k in twice}))
    use = [k for k, n in enumerate(notes) if good(n)]
    out['F2'] = {rule: dict(windows=len(use), share_of_the_faces_swing=list(map(str, PARTS)), vetoed_percent=[round(100*float(np.mean([RULES[rule](said[k]['shared'][s]).mean() for k in use])), 1) for s in range(len(PARTS))]) for rule in ('both', 'c8')}
    readings = [k for k, n in enumerate(notes) if n['kind'] == 'v04_right']
    after = [(said[k]['shaded'], notes[k]['label']) for k in readings]
    alive = [(d, y) for d, y in after if d['v04'] is not None and abs(d['v04']-y) <= 5]
    out['F3'] = dict(right_readings=len(readings), still_right_under_a_shadow=len(alive), of_these_vetoed={rule: sum(bool(RULES[rule](d['s'])) for d, _ in alive) for rule in ('both', 'c8', 'phases', 'calm')})
    (a.mine/'walls.json').write_text(json.dumps(dict(record=record, more=out), default=lambda v: v.item()))
    return dict(record=record, **out)


# ================================================================ N: chance

def cmd_chance(a):
    """Independent walls against a steady pulse. Which share reaches C8's limit, C5's, and both?"""
    out = {}
    for kind in ('grey noise', 'coloured noise', 'passer-by', 'mains'):
        got = []
        for n in range(24):
            rng = stream('chance', kind, n)
            face, _, bpm = pulsing(rng, n % 4 == 3)
            one = analyse(face)
            if kind.endswith('noise'):
                walls = 120+rng.normal(0, .3, (2000, 600, 1 if kind[0] == 'g' else 3))*np.ones(3)
            else:
                walls = np.array([(passer_by if kind == 'passer-by' else mains)(quiet(rng), rng) for _ in range(500)])
            got.append(np.concatenate([alike(one, seen_walls(w), int(round(bpm))) for w in np.array_split(walls, max(1, len(walls)//250))]))
        s = np.concatenate(got)
        out[kind] = dict(walls=len(s), c8_percent=round(100*float((s[:, 0] >= LIMIT8).mean()), 2), c5_percent=round(100*float((s[:, 1] >= LIMIT5).mean()), 2),
                         **{f'{rule}_percent': round(100*float(RULES[rule](s).mean()), 2) for rule in ('both', 'phases', 'calm')})
    return out


# ================================================================ A: harder lamps, and heads that do read

ARMS = {'v0.4 alone': dict(rule='none'), 'v0.4 and the wall': dict(), 'v0.15 as it ran': dict(head='v15'), "v0.12's head, cap, wall": dict(head='v12'), "v0.12's head, wall": dict(head='v12', cap=9.),
        "v0.12's head, cap, C8 only": dict(head='v12', rule='c8'), "v0.12's head, cap, no wall": dict(head='v12', rule='none'), "v0.12's head, no cap, no wall": dict(head='v12', cap=9., rule='none'),
        "v0.12's head, cap, wall for releases only": dict(head='v12', anchor=False), "v0.12's head, cap, phases": dict(head='v12', rule='phases'), "v0.12's head, cap, calm pieces": dict(head='v12', rule='calm')}
ACTIVE = "v0.12's head, cap, wall"


def readers(stored, old):
    heads = dict(v15=stored, v12=old)
    return {name: Reader(heads.get(v.get('head')), v.get('cap', CAP), v.get('rule', 'both'), v.get('anchor', True)) for name, v in ARMS.items() if v.get('head') != 'v12' or old}


def cmd_lamps(a):
    """A1 to A4: one lamp per face, colour and strength, every background and wall share behind it."""
    held, stored = usable(a.held) if a.faces == 'real' else [], models(a.held)
    todo = portion([(c, s, i) for c in FOUR for s in STRENGTH for i in range(len(held) or 300)], a.part)
    jobs = [('hard', (a.faces, a.kind, *k), own(held[k[2]]) if held else 'full') for k in todo]
    rows = [dict(d, kind=f'{c} {s}', index=i, model=job[2], margin=0) for (c, s, i), job, d in zip(todo, jobs, judge_all(jobs, stored, lean(held), a.workers))]
    keep(a.mine/f'lamps-{a.faces}-{a.kind.replace(" ", "_")}-{a.part.replace("/", "of")}.npz', rows)
    return {f'{a.faces} {a.kind} {a.part}': len(rows)}


def lamp_tables(folder):
    """My lamps by face, background and cell: rows with `s` as windows x shares x 2 x values."""
    for faces in ('real', 'still'):
        for kind in KINDS:
            files = sorted(folder.glob(f'lamps-{faces}-{kind.replace(" ", "_")}-*.npz'))
            if not files:
                continue
            for cell, r in by_cell(rows_of(*files)).items():
                if len(r['rate']) != (518 if faces == 'real' else 300):
                    raise SystemExit(f'{faces} {kind} {cell} is incomplete')
                for v, wall in enumerate(walls_of(kind)):
                    yield faces, kind if wall in ('calm', 'shadow') else f'steady, {wall}', cell, dict(r, s=r['s'][:, v])


def replayed(folder, repo):
    """The five replayed v0.12 checkpoints, and whether each file has the published digest."""
    want = json.loads(published(repo, 'v12/evidence/v0.12.json'))['freeze']['folds']
    return {n: checkpoint(folder/f'{n}.npz')[0] for n in MODELS}, {n: digest(folder/f'{n}.npz') == want[n]['checkpoint_sha256'] for n in MODELS}


def cmd_active(a):
    """Every way of reading on FIT, on the author's cells and on my lamps, and the rules V1 to V4."""
    stored, mine, walls = models(a.held), load(a.mine/'score.json'), load(a.mine/'walls.json')
    old, same = replayed(a.v12, a.repo)
    if not all(same.values()):
        raise SystemExit('Not the published v0.12')
    cells, arms = all_cells(a.mine), readers(stored, old)
    fit = {n: on_fit(mine, r) for n, r in arms.items()}
    out = dict(replay=dict(digests_equal_published=same), fit=fit, author={}, lamps={}, rules={})
    for n, r in arms.items():
        record = red_record(cells, fit[n], r)
        groups = dict(real_moderate='real_moderate', real_weak='real_weak', busy='lamp_plus_passerby', still_moderate='still_moderate', still_weak='still_weak')
        out['author'][n] = dict(gates=record['gates'], passed=sum(record['gates'].values()), non_silence=record['non_silence'], moving=record['moving_bg'],
                                bad_percent={g: {s: {c: v['v15_bad_pct'] for c, v in record[k][s].items()} for s in SHARE} for g, k in groups.items()},
                                added={g: {s: sum(v['added'] for v in record[k][s].values()) for s in SHARE} for g, k in groups.items()},
                                blind={c: v['unlit_bg_v15_bad'] for c, v in record['blind_bg']['cells'].items()}, noise={c: [v['head_bad'], v['added']] for c, v in record['noise'].items()})
    for faces, kind, cell, r in lamp_tables(a.mine):
        n = len(r['rate'])
        spot = out['lamps'].setdefault(faces, {}).setdefault(kind, {})
        spot[cell] = {name: [count(v) for v in wrong(arm(r)['both'], r['truth']).T] for name, arm in arms.items()}
        spot[cell].update(windows=n, read_at_the_lamp_by_v04=count((r['v04'] >= 0) & (abs(r['v04']-r['bpm']) <= 5)))
    share = lambda faces, kind, cell, s, name=ACTIVE: percent(out['lamps'][faces][kind][cell][name][SHARES.index(s)], out['lamps'][faces][kind][cell]['windows'])
    limits = dict(real={.06: 8, .12: 5}, still={.06: 4, .12: 1})
    HARD = [k for k in ('drift 5', 'drift 15', 'wander', 'bursts', 'square', 'near', 'steady, other tint') for f in ('real',) if k in out['lamps'][f]]
    missed = [f'{f} {k} {c} moderate at {s:g}: {share(f, k, f"{c} moderate", s)}%' for f, cut in limits.items() for k in HARD if k in out['lamps'].get(f, {}) for c in FOUR for s, top in cut.items() if share(f, k, f'{c} moderate', s) > top]
    gates = out['author'][ACTIVE]['gates']
    must = ('LP_mod_total_pass', 'LS_mod_total_pass', 'LS_weak_reduction_pass', 'LP_weak_reduction_pass', 'BL_blind_wall_zero_d7_pass', 'NB_noise_and_shuffled_pass')
    busy = [f'{k} {c} moderate at 0.5: {share("real", k, f"{c} moderate", .5)}%' for k in ('steady, passer-by', 'steady, mains', 'steady, second light', 'shadow') for c in TINTED if share('real', k, f'{c} moderate', .5) > 25]
    gap = walls['more']['F1']['both']
    out['rules'] = dict(V1=dict(holds=all(gates[k] for k in must), gates={k: gates[k] for k in must}), V2=dict(holds=not missed, over_the_limit=missed), V3=dict(holds=not busy, over_the_limit=busy),
                        V4=dict(holds=max(gap[k]['gap_points'] for k in ('v04_right_readings', 'admitted_right_picks')) <= 5, gap_points={k: gap[k]['gap_points'] for k in ('v04_right_readings', 'admitted_right_picks', 'all_right')}))
    return out


def cmd_whatif(a):
    """The held paired file with the readings of other arms in the candidate's place, through the audit and the gates at 657ffef. J is a clean clone of it."""
    trial, mine, stored = work(a.held), load(a.mine/'score.json'), models(a.held)
    old, same = replayed(a.v12, a.repo)
    if not all(same.values()):
        raise SystemExit('Not the published v0.12')
    arms, out = readers(stored, old), {}
    rows = [r for r in mine['windows'] if r['usable']]
    for name in ('v0.15 as it ran', ACTIVE, "v0.12's head, cap, C8 only", "v0.12's head, cap, no wall", 'v0.4 and the wall'):
        said, tones = arms[name](table_of(rows))['both'], arms[name](table_of(mine['suites']['controls'], 'full'))['both']
        plain = lambda v: None if v < 0 else int(v)
        fresh = {(r['participant'], r['codec'], r['window']): plain(v) for r, v in zip(rows, said)}
        control = {(r['kind'], r['seed']): plain(v) for r, v in zip(mine['suites']['controls'], tones)}
        pairs = load(trial/'pairs.json')
        for p in pairs['windows']:
            p['v07'] = fresh.get((p['participant'], p['codec'], p['window']))
        for q in pairs['controls']:
            q['v07'] = control[q['kind'], q['seed']]
        with tempfile.TemporaryDirectory(dir=a.mine) as folder:
            root = Path(folder)/'.private/root'
            (root/'ratchet/evidence').mkdir(parents=True)
            (root/'pairs.json').write_text(json.dumps(pairs))
            files = [v for n in MODELS for v in ('--checkpoint', f'{n}={trial}/checkpoints/{n}.npz')]
            subprocess.run([sys.executable, str(a.judge/'temporal_audit/v07.py'), 'pairs', str(root/'pairs.json'), '--out', str(root/'audit'), *files], capture_output=True)
            (root/'ratchet/evidence/whatif.json').write_bytes(next((root/'audit').glob('public-*.json')).read_bytes())
            manifest = dict(load(a.held/'run/ratchet/trials/v0.15.json'), id='whatif', version='whatif', evidence=[dict(path='ratchet/evidence/whatif.json')])
            (root/'whatif.json').write_text(json.dumps(manifest))
            told_ = json.loads(subprocess.run([sys.executable, str(a.judge/'ratchet/ratchet.py'), '--root', str(root), 'score', str(root/'whatif.json')], capture_output=True, text=True).stdout)
        card = {c: {k: v['candidate'][k] for k in ('accepted', 'within5', 'over10')} for c, v in told_['scorecard']['encodes'].items()}
        out[name] = dict(gates_passed=sum(g['status'] == 'pass' for g in told_['gates']), gates=len(told_['gates']), failed=told_['failed'], encodes=card)
    return out


# ================================================================ E: a lamp in drawn video

SWINGS = (.0039, .0012, .0006, .0003, 0)                                  # of the wall. The author's own test has the first one, on frames without any noise. 0 is the control
CODED = dict(lossless=None, crf28='28', crf43='43')


def drawn(rng, swing, grain):
    """600 frames of a face and a wall under one green lamp, 320 x 180. The face swings by 2%. `grain`: camera noise in grey levels."""
    x, y = np.meshgrid(np.arange(320), np.arange(180))
    shape = 1+.10*np.sin(x/37+rng.uniform(0, TAU))+.08*np.sin(y/23+rng.uniform(0, TAU))+.05*(x-160)/160
    wall = shape[..., None]*np.array([125., 135., 145.])*rng.uniform(.8, 1.2)
    face = ((abs(x-160) < 40) & (abs(y-85) < 45))
    wall[face] = np.array([175., 128., 102.])*rng.uniform(.8, 1.1)*(1+.05*np.cos((y[face]-85)/20))[:, None]
    bpm, start, lag, tint = rng.uniform(60, 150), rng.uniform(0, TAU), rng.uniform(0, TAU), np.array([.7, 1.3, .7])
    part = np.where(face, 1, 0)[..., None]
    for t in T:
        w = lambda d: np.sin(TAU*bpm/60*t+start+d)
        light = 1+tint*(part*.02*w(0)+(1-part)*swing*w(lag))
        yield np.clip(np.rint(wall*light+(rng.normal(0, grain, wall.shape) if grain else 0)), 0, 255).astype(np.uint8)
    yield bpm


def cmd_drawn(a):
    """E1: how often the veto notices the lamp after a trip through pixels and encoder. The regions are fixed, so only the coding is on trial."""
    import av
    found = {}
    todo = portion([(s, g, n) for s in SWINGS for g in (0, 1.5) for n in range(a.videos)], a.part)
    face, back = (slice(45, 125), slice(125, 195)), [(slice(4, 176), slice(4, 80)), (slice(4, 176), slice(240, 316))]
    for swing, grain, n in todo:
        *frames, bpm = drawn(stream('drawn', swing, grain, n), swing, grain)
        with tempfile.TemporaryDirectory() as folder:
            first = Path(folder)/'v.avi'
            with av.open(str(first), 'w') as box:
                s = box.add_stream('ffv1', rate=30)
                s.width, s.height, s.pix_fmt = 320, 180, 'bgr0'
                for f in frames:
                    box.mux(s.encode(av.VideoFrame.from_ndarray(f, format='rgb24')))
                box.mux(s.encode())
            for name, crf in CODED.items():
                path = first
                if crf:
                    path = Path(folder)/f'{crf}.mp4'
                    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(first), '-an', '-c:v', 'libx264', '-preset', 'fast', '-threads', '1', '-pix_fmt', 'yuv420p', '-crf', crf, str(path)], check=True)
                x, w = [], []
                with av.open(str(path)) as box:
                    for frame in box.decode(video=0):
                        rgb = frame.to_ndarray(format='rgb24').astype(float)
                        spot = rgb[face]
                        x.append([spot[:26].mean((0, 1)), spot[26:, :35].mean((0, 1)), spot[26:, 35:].mean((0, 1))])
                        w.append(np.concatenate([rgb[b].reshape(-1, 3) for b in back]).mean(0))
                one = analyse(np.array(x))
                s_ = alike(one, seen_walls([np.array(w)]), int(round(bpm)))[0]
                seen = seen_walls([np.array(w)])[0][:, 1]
                turn = np.exp(-1j*TAU*bpm/60*T)
                kept = 2*abs((seen*turn).mean())/(1.3*swing) if swing else 0
                found.setdefault(f'{100*swing:g}% wall swing, {"camera noise" if grain else "no noise"}, {name}', []).append([bool(RULES['both'](s_)), bool(RULES['c8'](s_)), kept])
    (a.mine/f'drawn-{a.part.replace("/", "of")}.json').write_text(json.dumps(found))
    return {k: dict(videos=len(v), noticed=sum(q[0] for q in v), noticed_by_c8=sum(q[1] for q in v), swing_that_survives=round(float(np.median([q[2] for q in v])), 2) if k[:2] != '0%' else None) for k, v in found.items()}


# ================================================================ tests on invented data

class Selftest(unittest.TestCase):
    source = None

    @classmethod
    def setUpClass(cls):
        cls.adapter, cls.features, cls.v04 = author(cls.source)
        rng = np.random.default_rng(5)
        cls.ranker = rng.normal(.05, .05, 35).astype('<f4')
        cls.model = dict(ranker=cls.ranker, mean=rng.normal(.5, .2, 24), scale=rng.uniform(.2, .6, 24), w=rng.uniform(.1, .6, (24, 12)).astype('<f4'), b=rng.normal(0, .5, 12).astype('<f4'),
                         v=rng.uniform(.2, .8, (12, 1)).astype('<f4'), u=rng.uniform(.1, .5, (24, 1)).astype('<f4'), c=np.zeros(1, '<f4'), level=np.array(.5))
        cls.held = [dict(rank=r, codec=c, window=j, label=y, rival=q, x=x, wall=wall) for r in (2000, 2001, 2003) for r, c, j, y, q, x, _, wall, _, _ in invented(r, 0, 2) if x is not None]

    def near(self, p, q, tolerance=1e-9):
        np.testing.assert_allclose(p, q, rtol=0, atol=tolerance)

    def samples(self):
        for i in range(9):
            for group, cell in (('LS weak', 'share_50 green'), ('LS moderate', 'share_25 white'), ('LS moderate', 'share_06 cyan'), ('NS', 'clean'), ('NS', 'passer-by'), ('NS', 'mains'), ('NB', 'ar2_0.97'), ('NB', 'corr_0.7')):
                x, wall, _, _ = red_team(group, cell, 900+i, None)
                yield x, wall, 1.
            w = self.held[i]
            yield w['x'], w['wall'], .9
            yield w['x'], None, 0.
            for group, cell in (('LP moderate', 'share_12 magenta'), ('LP busy', 'share_50 green'), ('MB', '1')):
                x, wall, _, _ = red_team(group, cell, i, self.held)
                yield x, wall, 1.
        for kind in ('flat', 'white', 'smooth', 'shared', 'mix50', 'smix30', '36', '60', '90', '120', '186'):
            yield fixture(710001, kind), None, 0.

    def test_second_implementation_agrees_with_the_locked_code(self):
        steps, seen, stopped = Counter(), 0, 0
        for x, wall, valid in self.samples():
            row = self.adapter.measure((('real', (x, wall, valid), None), [self.ranker]))[0]
            theirs = self.adapter.decide_v15(row, self.model)
            mine = judged(analyse(x), None if wall is None else seen_walls([wall])[0], self.model)
            said = told(mine)
            self.assertEqual(said, {k: theirs[k] for k in said})
            if mine['amp'] < 1e-4:                                        # constant window: the pick is rounding noise
                self.assertTrue('flat' in mine['misses'] and 'flat' in theirs['misses'])
                continue
            seen, stopped = seen+1, stopped+said['v04_vetoed']+theirs['head_vetoed']
            self.assertEqual((mine['rate'], mine['misses']), (theirs['rate'], theirs['misses']))
            np.testing.assert_allclose(mine['z'], row['v15'][1], rtol=1e-6, atol=1e-6)
            self.near(mine['s'][1, :2], row['v15'][4:], 1e-8)
            self.near(mine['s'][0, :2], [row['v04_c8'], row['v04_c5']], 1e-8)
            self.assertLess(abs(mine['margin']-theirs['margin']), 1e-3)
            steps[said['v04'] is not None, said['head_only'] is not None, said['v15'] is not None] += 1
        self.assertGreater(seen, 70)
        self.assertGreater(stopped, 8)
        self.assertGreater(len(steps), 3)
        self.assertEqual(tuple(FACE), self.features.NAMES)
        self.near([LIMIT8, LIMIT5], [self.features.LIMIT8, self.features.LIMIT5], 1e-15)

    def test_reader_tells_the_same_as_single_decisions(self):
        rows = [dict(judged(analyse(x), None if wall is None else seen_walls([wall])[0], self.model), model='full', kind='k', index=i) for i, (x, wall, _) in enumerate(self.samples())]
        with tempfile.TemporaryDirectory() as folder:
            keep(Path(folder)/'a.npz', rows[:20]), keep(Path(folder)/'b.npz', rows[20:])
            r = rows_of(Path(folder)/'a.npz', Path(folder)/'b.npz')
        for rule in RULES:
            for cap in (CAP, 9.):
                said, single = Reader(dict(full=self.model), cap, rule)(r), [told(d, cap, rule) for d in rows]
                plain = lambda key: [-1 if s[key] is None else s[key] for s in single]
                self.assertEqual(said['both'].tolist(), plain('v15'))
                self.assertEqual(said['head'].tolist(), plain('head_only'))
                self.assertEqual(said['face'].tolist(), plain('head_face_only'))
                self.assertEqual(said['gone'].tolist(), [s['v04_vetoed'] for s in single])
        self.assertTrue((Reader(None)(r)['head'] < 0).all())
        kept = Reader(dict(full=self.model), anchor=False)(r)
        self.assertEqual(kept['both'][r['v04'] >= 0].tolist(), r['v04'][r['v04'] >= 0].tolist())

    def test_rebuilt_inputs_equal_the_authors(self):
        import contrast
        import redteam
        for kind in (*PLAIN, *SHARED):
            self.near(fixture(710002, kind), self.adapter.fixture(710002, int(kind) if kind.isdigit() else kind))
        for strength in STRENGTH:
            for i, cell in enumerate(GROUPS['LS '+strength]):
                share, colour = cell.split()
                rng = redteam.stream('LS', strength, share, colour, i)
                x, wall, bpm = redteam._apply_lamp(*redteam._still_face_and_wall(rng, i % 4 == 3), rng, colour, strength, SHARE[share])
                mine = red_team('LS '+strength, cell, i, None)
                self.near(mine[0], x), self.near(mine[1], wall)
                self.assertEqual(mine[2:], (None, bpm))
        for i in range(8):
            f, w, bpm = redteam._realistic_blood_pulse(redteam.stream('NS_blood_pulse', i), i % 4 == 3)
            for cell, wall in (('clean', w), ('passer-by', contrast.passerby_bg(w, redteam.stream('MB_synth_pb', i), avoid_bpm=bpm)), ('mains', contrast.unsteady_mains_bg(w, redteam.stream('MB_synth_um', i)))):
                mine = red_team('NS', cell, i, None)
                self.near(mine[0], f), self.near(mine[1], wall)
                self.assertAlmostEqual(mine[2], bpm, places=12)
                self.assertEqual(tuple(map(bool, restless(wall))), redteam._wall_unsteady_and_mains(wall))
        for c in SEVEN:
            rng = redteam.stream('BL_still', c, 7)
            f, w = redteam._still_face_and_wall(rng, True)
            x, wall, _ = redteam._apply_lamp(f, w, rng, c, 'moderate', 0.)
            mine = red_team('BL', f'LS_{c}_moderate', 7, None)
            self.near(mine[0], x), self.near(mine[1], wall)
        for name, make in (('smix50', lambda r: self.adapter.fixture(1551005, 'smix50')), ('ar2_0.96', lambda r: redteam._ar2_noise(r, .96)), ('corr_0.9', lambda r: redteam._corr_noise(r, .9))):
            mine = red_team('NB', name, 5, None)
            self.near(mine[0], make(redteam.stream('NB', name, 5))), self.near(mine[1], contrast.quiet_wall(redteam.stream('NB_wall', name, 5)))
        self.assertEqual({k: len(v) for k, v in GROUPS.items()}, {'LS weak': 28, 'LS moderate': 28, 'LP weak': 28, 'LP moderate': 28, 'LP busy': 12, 'NS': 3, 'MB': 3, 'BL': 11, 'NB': 10})

    def test_rebuilt_inputs_on_recordings_equal_the_authors(self):
        import contrast
        import redteam
        for i, w in enumerate(self.held[:8]):
            key = w['rank'], w['codec'], w['window']
            for group in ('LP moderate', 'LP weak', 'LP busy'):
                for cell in GROUPS[group][i::5]:
                    share, colour = cell.split()
                    busy, strength = group == 'LP busy', 'weak' if group == 'LP weak' else 'moderate'
                    wall = contrast.passerby_bg(w['wall'], redteam.stream('LP_pb', share, colour, *key), avoid_bpm=w['label']) if busy else w['wall']
                    x, wall, bpm = redteam._apply_lamp(w['x'], wall, redteam.stream('LP_busy' if busy else 'LP', strength, share, colour, *key), colour, strength, SHARE[share], avoid=w['label'])
                    mine = red_team(group, cell, i, self.held)
                    self.near(mine[0], x), self.near(mine[1], wall)
                    self.assertEqual(mine[2:], (w['label'], bpm))
            self.near(red_team('MB', '2', i, self.held)[1], contrast.passerby_bg(w['wall'], redteam.stream('MB_real', 2, *key), avoid_bpm=w['label']))
            x, wall, _ = redteam._apply_lamp(w['x'], w['wall'], redteam.stream('BL_real', 'cyan', *key), 'cyan', 'moderate', 0., avoid=w['label'])
            mine = red_team('BL', 'LP_cyan_moderate', i, self.held)
            self.near(mine[0], x), self.near(mine[1], wall)
            mine = red_team('NB', 'shuffled_fit_unseen', i, self.held)
            self.near(mine[0], contrast.shuffled(w['x'], redteam.stream('NB_shuf_face', *key))), self.near(mine[1], contrast.shuffled_bg(w['wall'], redteam.stream('NB_shuf_bg', *key)))

    def test_red_record_gates(self):
        """The gate rules against the author's text: a perfect reader passes, one bad cell at a time fails."""
        def table(n, truth, v04, **more):
            zero = np.zeros((n, 24))
            return dict(dict(v04=np.full(n, v04), rate=np.full(n, 80), free=np.ones(n, int), common=np.full(n, .5), truth=np.full(n, truth), bpm=np.full(n, 120.), z=zero, s=np.zeros((n, 2, 6)), model=np.full(n, 'full')), **more)

        class Always:
            def __call__(self, r, blind=False):
                head = np.where(r['truth'] > 0, r['truth'], -1)
                return dict(face=head, head=head, gone=np.zeros(len(head), bool), both=np.where(r['v04'] >= 0, r['v04'], head))
        cells = {g: {c: table(518 if on_recordings(g, c) else 300, -1 if g[:2] == 'LS' or c[:2] == 'LS' or g == 'NB' else 80, -1) for c in v} for g, v in GROUPS.items()}
        fit = dict(v04=145, total=150, releases=6, tones=[300, 300])
        cells['LS weak'] = {c: dict(r, v04=np.where(np.arange(300) < 100, 90, -1), s=np.ones((300, 2, 6))) for c, r in cells['LS weak'].items()}

        class Vetoed(Always):
            def __call__(self, r, blind=False):
                d = super().__call__(r)
                gone = (r['s'][:, 0, 0] == 1) & (r['v04'] >= 0)
                return dict(d, gone=gone, both=np.where(gone, -1, d['both']))
        cells['MB'] = {c: dict(r, truth=np.where(np.arange(518) < 150, 80, 200)) for c, r in cells['MB'].items()}

        class Fit(Vetoed):
            def __call__(self, r, blind=False):
                d = super().__call__(r)
                return dict(d, both=np.where(r['truth'] == 200, -1, d['both']))
        good = red_record(cells, fit, Fit())
        self.assertTrue(good['all_redteam_gates_pass'], good['gates'])
        for group, cell, gate, k in (('LP moderate', 'share_12 red', 'LP_mod_total_pass', 26), ('LP moderate', 'share_06 blue', 'LP_mod_total_pass', 42), ('LS moderate', 'share_50 white', 'LS_mod_total_pass', 4), ('LP weak', 'share_25 cyan', 'LP_weak_reduction_pass', 94),
                                     ('LP busy', 'share_50 green', 'MB_unsteady_retention_pass', 130), ('LS weak', 'share_25 pure_green', 'LS_weak_reduction_pass', 51), ('NB', 'corr_0.5', 'NB_noise_and_shuffled_pass', None)):
            r = cells[group][cell]
            n = len(r['rate'])
            bad = dict(r, v04=np.where(np.arange(n) < k, 130, -1), s=np.zeros((n, 2, 6))) if k else dict(r, truth=np.full(n, 80))
            if group == 'LS weak':
                bad = dict(r, s=np.where((np.arange(n) < 100-k)[:, None, None], 1., 0.)*np.ones((n, 2, 6)))
            result = red_record({**cells, group: {**cells[group], cell: bad}}, fit, Fit())['gates']
            self.assertEqual([g for g, ok in result.items() if not ok], [gate], (group, cell))
        self.assertEqual([g for g, ok in red_record(cells, dict(fit, releases=4), Fit())['gates'].items() if not ok], ['NS_non_silent'])

    def test_harder_lamps_are_what_they_say(self):
        got = {}
        for kind in KINDS:
            for i in range(12):
                for faces in ('still', 'real'):
                    if kind == 'near' and faces == 'still':
                        continue
                    x, walls, truth, bpm, size = hard(faces, kind, 'green', 'moderate', i, self.held)
                    base = self.held[i] if faces == 'real' else None
                    self.assertEqual(walls.shape, (len(walls_of(kind)), len(SHARES), 600, 3))
                    self.assertTrue(.01 <= size <= .03)
                    if base:
                        self.assertEqual(truth, base['label'])
                        gap = abs(bpm-truth)
                        self.assertTrue(11 <= gap <= 19 if kind == 'near' else far(bpm, truth), (kind, bpm, truth))
                        if kind != 'shadow':
                            self.near(walls[0, 0], np.clip(base['wall'], 1, 254))              # share 0: the lamp misses the wall
                            shift = x/base['x']-1
                            self.assertTrue(.5*size < abs(shift[..., 1]).max() < 1.4*size)
                    rels = seen_walls(walls[0])
                    a = analyse(x)
                    if faces == 'still' and kind not in ('drift 15', 'bursts', 'near'):
                        c = alike(a, rels, int(round(bpm)))[:, 0]
                        got.setdefault(kind, []).append(c[[0, -1]])
        for kind, c in got.items():
            c = np.array(c)
            self.assertGreater((c[:, 1] >= LIMIT8).mean(), .9, kind)                           # half of the light on the wall: noticed
            self.assertLess((c[:, 0] >= LIMIT8).mean(), .4, kind)                              # none: chance
        x, walls, *_ = hard('real', 'steady', 'cyan', 'weak', 3, self.held)
        self.assertGreater(abs(walls[4]-walls[0]).max(), 1)                                    # somebody walks past
        turn, burn = course(np.random.default_rng(1), 'drift 15', 100.)
        pace = np.diff(turn)*1800
        self.near(abs(pace[-1]-pace[0]), 15, .1)
        self.near(pace.mean(), 100, .1)
        turn, burn = course(np.random.default_rng(2), 'bursts', 100.)
        self.assertTrue(.3 < burn.mean() < .9 and burn.min() < .01 and burn.max() > .99)
        pace = np.diff(course(np.random.default_rng(3), 'wander', 100.)[0])*1800
        self.near([pace.mean(), pace.std()], [100, 3], .1)

    def test_one_percent_and_ten_percent(self):
        """Independent walls reach the two limits as often as the formula says, one colour at a time, and the repairs' limits hold for random angles."""
        rng = np.random.default_rng(4)
        for m, cut, share in ((8, LIMIT8, .01), (5, LIMIT5, .10), (6, math.sqrt(1-.01**(1/5)), .01), (4, math.sqrt(1-.10**(1/3)), .10)):
            z = rng.normal(size=(60000, m, 2, 2))@[1, 1j]
            c = abs((z[..., 0]*z[..., 1].conj()).sum(1))/np.sqrt((abs(z)**2).sum(1).prod(1))
            self.assertTrue(.85*share < (c >= cut).mean() < 1.15*share, m)
        for m, cut, share in ((8, .7247, .01), (5, .6728, .10)):
            c = abs(np.exp(1j*rng.uniform(0, TAU, (200000, m))).mean(1))
            self.assertTrue(.93*share < (c >= cut).mean() < 1.07*share, m)

    def test_repairs_ignore_a_loud_piece(self):
        """One loud moment on the wall hides a lamp from the locked value, not from the two repairs."""
        rng, hidden = np.random.default_rng(8), []
        for i in range(20):
            face, wall = still(rng, False), quiet(rng)
            lamp = Lamp(rng, COLOURS['green'], (.02, .021))
            loud = 1+.02*np.exp(-.5*((T-8.7)/.5)**2)*np.sin(TAU*lamp.bpm/60*T+rng.uniform(0, TAU))
            s = alike(analyse(lamp.on_face(face)), seen_walls([lamp.on_wall(wall, .12)*loud[:, None]]), int(round(lamp.bpm)))[0]
            hidden.append([bool(RULES[k](s)) for k in ('both', 'phases', 'calm')])
        hidden = np.array(hidden).mean(0)
        self.assertLess(hidden[0], .5)
        self.assertGreater(min(hidden[1:]), .8)

    def test_resampling_label_and_patch(self):
        import data
        import pulse
        rng, t = np.random.default_rng(3), np.arange(598)/29.9
        for gone in (0, 40, 120):
            c = 120+np.cumsum(rng.normal(0, .05, (598, 3, 3)), 0)
            c[rng.permutation(598)[:gone]] = np.nan
            f, g = set(), set()
            mine, theirs = regular(t, c, f), pulse.resample(t, c, g)
            self.assertEqual((f, mine is None), (g, theirs is None))
            if mine is not None:
                self.near(mine, theirs)
        for gone, share in ((0, .9), (30, .5), (60, .12), (0, .09), (200, .9)):
            c, v = 100+rng.normal(size=(598, 3)), np.full(598, share)
            c[rng.permutation(598)[:gone]] = np.nan
            v[~np.isfinite(c).all(1)] = 0
            (mine, a), (theirs, b) = patch(t, c, v), data.resample_bg(t, c, v)
            self.assertAlmostEqual(a, b, places=12)
            self.assertEqual(mine is None, theirs is None)
            if mine is not None:
                self.near(mine, theirs)
        ppg = np.sin(TAU*1.4*np.arange(5300)/29.9)+.2*rng.normal(size=5300)
        for j in range(8):
            np.testing.assert_allclose(contact(ppg, j)[1:], data.contact(ppg, j), rtol=1e-9)

    def test_certificate_finds_a_leak(self):
        rows = [dict(rank=r, x=x, label=y) for r in range(2000, 2008) for (_, _, _, y, _, x, *_) in invented(r, 0, 2)]
        sums = gradients(rows)
        fit = lambda who: np.linalg.solve(sum(sums[p][0] for p in who)+.4*np.eye(35), sum(sums[p][1] for p in who)).astype('<f4')
        c = certificate(sums, fit(range(2000, 2006)), range(2000, 2006))
        self.assertLess(100*c['declared'], min(c['others'].values()))
        c = certificate(sums, fit(range(2000, 2007)), range(2000, 2006))              # one person more than declared
        self.assertGreater(c['declared'], 100*c['others'][2006])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    needs = dict(state='', order='repo push queue', leak='', score='repo mine source workers', judge='repo', redteam='mine group part workers', walls='mine workers', cells='repo mine',
                 lamps='mine faces kind part workers', active='repo mine v12', whatif='repo mine v12 judge')
    for name, words in needs.items():
        p = sub.add_parser(name)
        p.add_argument('held', type=Path)
        for w in words.split():
            if w == 'workers':
                p.add_argument('--workers', type=int, default=1)
            elif w == 'part':
                p.add_argument('--part', default='1/1')
            else:
                choices = dict(group=tuple(GROUPS), faces=('real', 'still'), kind=KINDS).get(w)
                p.add_argument(f'--{w}', required=True, **(dict(choices=choices) if choices else dict(type=Path)))
    sub.add_parser('chance')
    p = sub.add_parser('drawn')
    p.add_argument('--part', default='1/1')
    p.add_argument('--videos', type=int, default=10, help='per swing and noise')
    p.add_argument('--mine', type=Path, required=True)
    p = sub.add_parser('swap')
    p.add_argument('--group', type=int, required=True, choices=range(4))
    p.add_argument('--people', type=int, default=4, help='per group')
    p.add_argument('--windows', type=int, default=6, help='per person and encode')
    p.add_argument('--noise', type=int, default=200, help='synthetic rows')
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--binary', type=Path, required=True)
    p = sub.add_parser('selftest')
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--only', default='')
    a = parser.parse_args()
    if a.command == 'selftest':
        Selftest.source = a.source
        names = [n for n in unittest.defaultTestLoader.getTestCaseNames(Selftest) if a.only in n]
        done = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(map(Selftest, names)))
        raise SystemExit(not (names and done.wasSuccessful()))
    print(json.dumps(globals()['cmd_'+a.command](a), indent=1, default=lambda v: v.item()))          # NumPy numbers become plain ones


if __name__ == '__main__':
    main()
