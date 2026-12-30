"""Independent audit of the v0.14 release head, as locked in AUDIT_PLAN.md at 2a5de14. Prints counts only.

    selftest --source S                           tests on invented data
    state    H                                    one digest of the held folder, before and after
    order    H --repo R --push LOG --queue LOG    C  chronology, privacy, provenance, checkpoint contents
    leak     H                                    L1, L2, L5  fold lists and the gradient certificate of the rankers
    swap     --source S --binary B --group G      L3, L4  the locked training code on invented people, one group's data replaced
    score    H --repo R --mine P --source S       R, B1, B2  windows and controls, every published count
    judge    H --repo R                           J1, J4  judge export, ledger and entry
    redteam  H --mine P --group G                 T  one gate group per call, see GROUPS
    cells    H --repo R --mine P                  T1, T2, B3  all cells against the held and the published counts
    twins    H --mine P                           the author's room lamps on people the scoring head never saw
    cause    H --mine P                           W  his explanation of the thresholds
    patch    H --mine P                           H  the patch, from the held files alone
    curve    H --mine P --faces still|real        D2 to D4  one lamp per face, every wall share, with and without movement behind
    v15      H --repo R --mine P [--v12 F]        D  v0.12's head behind the wall veto. F is the replayed checkpoint folder

H is the held folder and is only read. S is a clean clone at a2c5054, R this repository. P is a private folder for this audit's own rows
and stays in the scratch space. The model code below shares nothing with v14_blood/ or pulse/: Fourier sums are taken directly, bin by bin, and
means over explicit indices. The v0.4 part and the 24 face values are the ones written for the v0.12 audit (825e88a).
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
BASE = '0b5ccb7ad23b6f13fe1d6fb3b7fa5186d5ef005e'
LOCK = 'a2c50549c1ad02b9449d0ac204681245e92e5e32'
RESULT = 'b276673'
JUDGE = '657ffef4210ce79bab00732a2bb13932f85eac49'
REPORT = '33641d3cf1a9fd1b70f5ecfc45284812798f1862c67bd2022464774901ce2b48'
BINARY = 'e9c9ee7485ccfe135dc3b4186cebfee9f84f1ccf75ef6931536a5d586e32dd59'
RANKERS = dict(fold0='b78ff713', fold1='b4b7a9c4', fold2='5bd8f4f6', fold3='4bafae0a', full='bb462c2e')
SHAPES = dict(ranker=(35,), mean=(30,), scale=(30,), w=(30, 16), b=(16,), v=(16, 1), u=(30, 1), c=(1,), level=())
SHAPES12 = dict(ranker=(35,), mean=(24,), scale=(24,), w=(24, 12), b=(12,), v=(12, 1), u=(24, 1), c=(1,), level=())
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


# ================================================================ v0.12's 24 face values and v0.14's 6 wall values, from section 4 of PLAN.md

BLOOD = np.array([.30, .85, .43])/math.sqrt(.30**2+.85**2+.43**2)
GREEN, SIDE = np.array([-1, 2, -1])/math.sqrt(6), np.array([1, 0, -1])/math.sqrt(2)
FACE = '''hb_3d_cos hb_rgb_inphase hb_chroma_cos hb_orth_snr hb_roi_chroma_cos hb_color_inphase phase_cont_8x2p5 phase_cont_4x5
    amp_persist_4x5 roi_plv_pos roi_plv_hb full_coherence sub_coherence sidelobe_sharp narrowband_conc full_contrast full_regions
    harmonic_2f0_snr harmonic_biphase consensus_height consensus_margin sub_spread sub_contrast full_support'''.split()
WALL = 'bg_seg_coh_8 bg_pos_plv_8 bg_peak_snr_at_f bg_amp_ratio_coh bg_color_align bg_coh_4_gated'.split()
LIMIT8 = math.sqrt(1-.01**(1/7))                # C8 that 1 in 100 independent walls reach: 0.694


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


def view(wall):
    """Relative colour of a wall and its Fourier sums, or None for a wall that shows nothing."""
    if wall is None:
        return None
    rel = relative(wall)[1]
    return None if rel.std() < 1e-6 else dict(rel=rel, bands=bands(rel))


def together(face, wall, count, hz, weight):
    """Coherence of face and wall over `count` pieces, free of a constant lag, and the cross product of each piece."""
    f, w = segments(face, count, hz), segments(wall, count, hz)
    cross = f*w.conj()
    whole = abs(cross.sum())/(math.sqrt(power(f)*power(w))+TINY)
    single = [abs(cross[:, c].sum())/(math.sqrt(power(f[:, c])*power(w[:, c]))+TINY) for c in range(3)]
    return max(whole, float(weight@single)), cross.sum(1)


def wall_values(mix, beat, seen, rate, hz):
    """The six values, and C8. `mix` is the face's relative colour, `beat` its Fourier sums in the five bins around the rate."""
    if seen is None:
        return np.zeros(6), 0.
    p = (abs(beat)**2).sum(0)
    weight = p/p.sum() if p.sum() > TINY else np.ones(3)/3
    c8, cross = together(mix, seen['rel'], 8, hz, weight)
    lock = float(abs(unit(cross).mean()))
    level = (abs(seen['bands'])**2)@weight
    k = np.arange(max(36, rate-35), min(215, rate+35)+1)
    tight, floor = slice(rate-2, rate+3), float(np.median(level[k[abs(k-rate) >= 8]]))
    clear = limit(math.log((float(level[tight].max())+TINY)/(floor+TINY)), 0, 8)
    ratio = math.sqrt(max(0, float(level[tight].sum())-15*floor)/(float(((abs(beat)**2)@weight).sum())+TINY))
    top = int((abs(beat)**2).sum(1).argmax())
    there = seen['bands'][rate-2+top]
    alike = abs((beat[top].conj()*there).sum())/(math.sqrt(power(beat[top])*power(there))+TINY)
    gate, c4 = max(0, (c8-.45)/.55), together(mix, seen['rel'], 4, hz, weight)[0]
    return -np.array([max(0, (c8-.55)/.45), max(0, (lock-.55)/.45), max(0, (clear-2.2)/4)*gate, limit(math.log(1+ratio/.04)/3, 0, 1.5)*gate,
                      alike*max(0, (c8-.5)/.5)*max(0, (lock-.5)/.5), max(0, (c4-.78)/.22)*limit((clear-1.5)/2.5, 0, 1)]), float(c8)


def analyse(x):
    """The parts of a 20 s face that do not depend on a model."""
    soft, rel = relative(x)
    mix, pulse = rel.mean(1), pos(soft.mean(1))
    pair = np.stack([mix[:, 1]-mix[:, 0], mix[:, 1]-mix[:, 2]], 1)
    return dict(whole=measure(x), parts=[measure(x[60*k:60*k+360]) for k in range(5)], colour=bands(rel), pair=bands(pair), pulse=pulse, mix=mix,
                regions=np.stack([pos(soft[:, k]) for k in range(3)], 1), green=rel@GREEN, quarters=[spectrum(pulse[150*k:150*k+150]) for k in range(4)])


def evidence(a, ranker):
    """Proposed rate, fine frequency, the 24 face values and whether the head may decide."""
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

    top = rate-2+int(pooled[tight].argmax())
    y = np.log(pooled[top-1:top+2]+TINY)
    bend = y[0]-2*y[1]+y[2]
    hz = (top+limit(.5*(y[0]-y[2])/bend, -.5, .5) if bend < -1e-9 else top)/60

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
    admitted = bool(m['amp'] >= 1e-4 and m['floor'] >= .005 and m['lag'] >= .3 and (42 <= low <= 180 or high < .12)
                    and 55 <= rate <= 165 and (rate >= 63 or pooled[rate-3:rate+4].sum() >= .35) and (away <= 5).sum() >= 4)
    return rate, hz, np.array(group1+group2+group3+group4), admitted


def beside_wall(a, seen, rate, hz):
    return wall_values(a['mix'], a['colour'][rate-2:rate+3].mean(1), seen, rate, hz)


def margin(z, model):
    """Head score minus its threshold, for one row or many. A release needs zero or more."""
    w, b, v, u, c = (model[k].astype(float) for k in 'wbvuc')
    x = np.clip((np.asarray(z)-model['mean'])/model['scale'], -4, 4)
    return np.minimum(x@w**2+b, 0)@v[:, 0]**2+x@u[:, 0]**2+c[0]-model['level']


def judged(a, seen, model):
    """One window through v0.4, v0.14 and the head alone. `bare` is the margin without the wall."""
    v04, misses = read_v04(a['whole'], model['ranker'])
    rate, hz, face, admitted = evidence(a, model['ranker'])
    wall, c8 = beside_wall(a, seen, rate, hz)
    z = np.concatenate([face, wall])
    m, bare = float(margin(z, model)), float(margin(np.concatenate([face, np.zeros(6)]), model))
    head = rate if admitted and m >= 0 else None
    return dict(v04=v04, v14=head if v04 is None else v04, head=head, rate=rate, hz=hz, admitted=admitted, margin=m, bare=bare, misses=misses, z=z, c8=c8,
                common=a['whole']['common'], amp=a['whole']['amp'])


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


# ---------------------------------------------------------------- the author's lamps, faces, walls and passers-by, rebuilt

COLOURS = dict(white=(1, 1, 1), green=(.7, 1.3, .7), magenta=(1.3, .7, 1.3), cyan=(.4, 1.2, 1.2), red=(1.3, .7, .7), blue=(.7, .7, 1.3), pure_green=(.2, 1.3, .2))
STRENGTH = dict(weak=(.001, .01), moderate=(.01, .03))
PALETTE = ((.7, 1.3, .7), (.2, 1.3, .2), (1.3, .7, 1.3), (.4, 1.2, 1.2), (1, 1, 1), (1.3, 1, .7), (.7, 1, 1.3), (1.3, .7, .7), (.7, .7, 1.3))
ROOMS = ((255, 167, 87), (255, 180, 107), (255, 209, 163), (255, 228, 206), (255, 249, 253))    # 2700 to 6500 K


def stream(*key, domain='v14-audit'):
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
    """A still face with a clean pulse in the colour of blood, its wall and its rate."""
    face, wall = still(rng, dark), quiet(rng)
    bpm = rng.uniform(60, 150)
    turn = TAU*bpm/60*T+rng.uniform(0, TAU)
    w = np.sin(turn)+rng.uniform(.08, .25)*np.sin(2*turn+rng.uniform(-.8, .8))
    colour = np.array([rng.uniform(.20, .42), 1, rng.uniform(.25, .80)])
    size = rng.uniform(.0030, .0070)
    return np.clip(face*(1+size*(w/w.std())[:, None, None]*rng.uniform(.75, 1.25, (1, 3, 1))*colour), 1, 254), wall, bpm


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


def twin_colour(rng):
    """A colour of the author's training lamps."""
    u = rng.random()
    if u < .65:
        return PALETTE[int(rng.integers(9))]
    if u < .85:
        t = rng.uniform(.05, .28)*(1 if rng.random() < .65 else -1)
        return 1-t, 1+t, 1-t
    lin = lambda c: np.where(c <= .04045, c/12.92, ((c+.055)/1.055)**2.4)
    camera = np.array([[.85, .10, .05], [.10, .80, .10], [.05, .10, .85]])
    room, share = camera@lin(np.array(ROOMS[int(rng.integers(5))])/255), rng.uniform(.05, .5)
    a, b = lin(rng.random(3)), lin(rng.random(3))
    rel = camera@(a-b)/(room+share*camera@((a+b)/2))
    return rel/max(abs(rel).max(), 1e-6)


def twin_lamp(face, wall, rng, mode, avoid=None):
    """A training twin: a lamp in a lit room or on a dim wall. Also returns the light and its wall share."""
    if mode == 'room':
        share, strength = math.exp(rng.uniform(math.log(.25), 0)), (.002, .03)
    else:
        share = math.exp(rng.uniform(math.log(.06), math.log(.25)))
        strength = min(max(.003, .0005/share), .025), .035
    lamp = Lamp(rng, twin_colour, strength, avoid, tries=30)
    return lamp.on_face(face), lamp.on_wall(wall, share), lamp, share


def twin(w, what, mode, d):
    """The author's lamp twins of one FIT window: `face` keeps the pulse, `copy` is shuffled first."""
    key = [w['rank'], CODECS.index(w['codec']), w['window'], d]
    if what == 'face':
        return twin_lamp(w['x'], w['wall'], np.random.default_rng([1418, *key]), mode, w['label'])
    x, wall = shuffled(w['x'], np.random.default_rng([1419, *key])), shuffled_wall(w['wall'], np.random.default_rng([1420, *key]))
    return twin_lamp(x, wall, np.random.default_rng([1421, *key]), mode)


def twin_still(seed):
    """His synthetic lamp twin: still face, calm wall, room light for two seeds in three."""
    rng = np.random.default_rng([1414, 77, seed])
    face = still(rng, seed % 4 == 3, ((.66, .80),)*2, ((.70, .86),)*2, (.002, .010), (.002, .010))
    return twin_lamp(face, quiet(rng), rng, 'room' if seed % 3 else 'wall')


# ---------------------------------------------------------------- the author's red team, one window at a time

SEVEN, FIVE, FOUR = tuple(COLOURS), ('white', 'green', 'magenta', 'cyan', 'pure_green'), ('white', 'green', 'magenta', 'cyan')
SHARE = dict(room50=.50, room25=.25, wall12=.12, wall06=.06)
NOISES = ('smix30', 'smix50', 'smix60', 'ar2_0.96', 'ar2_0.97', 'ar2_0.98', 'corr_0.5', 'corr_0.7', 'corr_0.9')
both = lambda colours: [f'{c} {s}' for c in colours for s in STRENGTH]
GROUPS = {f'LS_{k}': both(SEVEN) for k in SHARE}
GROUPS.update({f'LP_{k}': both(SEVEN if k[:4] == 'room' else FIVE) for k in SHARE})
GROUPS.update(NS=['clean', 'passer-by'], MB=['0', '1', '2'], BL=[f'LS_{c} moderate' for c in FOUR]+['LP_green_moderate_unlit'], NB=[*NOISES, 'shuffled_fit_unseen'])
REAL = ('LP_room50', 'LP_room25', 'LP_wall12', 'LP_wall06', 'MB')


def on_recordings(group, cell):
    return group in REAL or cell in ('LP_green_moderate_unlit', 'shuffled_fit_unseen')


def red_team(group, cell, i, held):
    """One window: face, wall or None, contact rate or None, lamp rate or None."""
    draw = lambda *key: stream(*key, domain='v14-redteam')
    w = held[i] if on_recordings(group, cell) else None
    key = (w['rank'], w['codec'], w['window']) if w else (i,)
    if group[:2] in ('LS', 'LP'):
        colour, _, strength = cell.rpartition(' ')
        rng, share = draw(group, cell, *key), SHARE[group[3:]]
        face, wall = (w['x'], w['wall']) if w else (still(rng, i % 4 == 3), quiet(rng))
        lamp = Lamp(rng, COLOURS[colour], STRENGTH[strength], w and w['label'])
        return lamp.on_face(face), wall if wall is None else lamp.on_wall(wall, share), w and w['label'], lamp.bpm
    if group == 'NS':
        face, wall, bpm = pulsing(draw('NS_blood_pulse', i), i % 4 == 3)
        return face, passer_by(wall, draw('MB_synth', i), bpm) if cell == 'passer-by' else wall, bpm, None
    if group == 'MB':
        return w['x'], passer_by(w['wall'], draw('MB_real', cell, *key), w['label']), w['label'], None
    if group == 'BL':
        if w:
            lamp = Lamp(draw('BL_real', *key), COLOURS['green'], STRENGTH['moderate'], w['label'])
            return lamp.on_face(w['x']), w['wall'], w['label'], lamp.bpm
        rng = draw('BL_still', cell[3:], i)
        face, wall = still(rng, i % 4 == 3), quiet(rng)
        lamp = Lamp(rng, COLOURS[cell[3:].split()[0]], STRENGTH['moderate'])
        return lamp.on_face(face), wall, None, lamp.bpm
    if w:
        return shuffled(w['x'], draw('NB_shuf_face', *key)), shuffled_wall(w['wall'], draw('NB_shuf_bg', *key)), None, None
    rng, wall = draw('NB', cell, i), quiet(draw('NB_wall', cell, i))
    if cell in SHARED:
        return fixture(1450000+1000*list(SHARED).index(cell)+i, cell), wall, None, None
    value = float(cell[4:] if cell[0] == 'a' else cell[5:])
    if cell[0] == 'a':
        return ringing(rng, value), wall, None, None
    return SKIN+.25*(math.sqrt(value)*nine(rng.normal(size=(600, 1, 3)))+math.sqrt(1-value)*nine(rng.normal(size=(600, 3, 3)))), wall, None, None


# ================================================================ scoring in worker processes

_models, _held = {}, []


def _share(stored, held):
    _models.update(stored)
    _held[:] = held


SHARES = (0, .02, .04, .06, .09, .12, .15, .25, .5, 1)


def curve_point(faces, colour, strength, i, model):
    """D2 to D4: one lamp on one face, then every wall share, with a calm and with a busy background."""
    rng = stream('curve', faces, colour, strength, i)
    if faces == 'real':
        w = _held[i]
        x, wall, truth, valid = w['x'], w['wall'], w['label'], w['wall'] is not None
    else:
        x, wall, truth, valid = still(rng, i % 4 == 3), quiet(rng), None, True
    lamp = Lamp(rng, COLOURS[colour], STRENGTH[strength], truth)
    a = analyse(lamp.on_face(x))
    v04, _ = read_v04(a['whole'], model['ranker'])
    rate, hz, face, admitted = evidence(a, model['ranker'])
    busy = passer_by(wall, rng, lamp.bpm)
    made = [[beside_wall(a, view(lamp.on_wall(b, s)), rate, hz) for s in SHARES] for b in (wall, busy)]
    return dict(v04=v04, rate=rate, admitted=admitted, face=face, values=np.array([[v for v, _ in m] for m in made]), c8=np.array([[c for _, c in m] for m in made]),
                truth=truth, bpm=lamp.bpm, size=lamp.size, common=a['whole']['common'])


def _one(job):
    """Build one input inside the worker and pass it through every model named for it."""
    kind, key, names = job
    note, wall = {}, None
    if kind == 'curve':
        return {}, [curve_point(*key, _models[names[0]])]
    if kind == 'window':
        x, wall = _held[key]['x'], _held[key]['wall']
    elif kind == 'copy':
        w = _held[key]
        at = [w['rank'], CODECS.index(w['codec']), w['window']]
        x, wall = shuffled(w['x'], np.random.default_rng([2222, *at])), None if w['wall'] is None else shuffled_wall(w['wall'], np.random.default_rng([2223, *at]))
    elif kind == 'fixture':
        x = fixture(*key)
    elif kind == 'cell':
        x, wall, truth, bpm = red_team(*key, _held)
        note = dict(truth=truth, bpm=bpm)
    elif kind == 'green':                                                  # R4: his unnamed 100 windows, on seeds of mine
        name, strength, i = key
        rng = stream('green', name, strength, i)
        x, wall = still(rng, i % 4 == 3), quiet(rng)
        lamp = Lamp(rng, COLOURS['green'], STRENGTH[strength])
        x, wall = lamp.on_face(x), lamp.on_wall(wall, SHARE.get(name, 0))
    else:
        x, wall, lamp, share = twin_still(key) if kind == 'twin still' else twin(_held[key[0]], *key[1:])
        note = dict(truth=_held[key[0]]['label'] if kind == 'twin' and key[1] == 'face' else None, bpm=lamp.bpm, size=lamp.size, share=share)
    a, seen = analyse(x), view(wall)
    return note, [judged(a, seen, _models[n]) for n in names]


def judge_all(jobs, stored, held, workers):
    """Every job in order, on this many processes."""
    with multiprocessing.get_context('spawn').Pool(workers, _share, (stored, held)) as pool:
        yield from pool.imap(_one, jobs, 8)


# ================================================================ held folder

def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def tensor_digest(ranker):
    """SHA-256 of a safetensors file that holds only this float32 array, written byte by byte."""
    head = json.dumps(dict(ranker=dict(dtype='F32', shape=[35], data_offsets=[0, 140])), separators=(',', ':')).encode()
    head += b' '*(-len(head) % 8)
    return sha256(len(head).to_bytes(8, 'little')+head+np.asarray(ranker, '<f4').tobytes()).hexdigest()


def checkpoint(path, shapes=None):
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
    if {k: a.shape for k, a in arrays.items()} != (shapes or SHAPES) or not all(np.isfinite(a).all() and a.dtype.kind == 'f' for a in arrays.values()):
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

COLUMNS = ('v04', 'head', 'rate', 'hz', 'admitted', 'margin', 'bare', 'c8', 'common', 'truth', 'bpm', 'size', 'share')


def keep(path, rows):
    """Store rows of decisions. None becomes -1."""
    column = lambda k: np.array([-1 if r.get(k) is None else r[k] for r in rows])
    np.savez(path, z=np.array([r['z'] for r in rows]), **{k: column(k) for k in COLUMNS}, **{k: np.array([str(r.get(k) or '') for r in rows]) for k in ('model', 'kind')})


def rows_of(path):
    with np.load(path, allow_pickle=False) as f:
        return {k: f[k] for k in f.files}


def by_cell(path):
    r = rows_of(path)
    return {c: {k: v[r['kind'] == c] for k, v in r.items()} for c in dict.fromkeys(r['kind'].tolist())}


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
    new = {'v14_blood/RESULTS.md', 'v14_blood/counts.json', *(f'v14_blood/evidence/{n}.json' for n in ('ledger-entry', 'trial', 'v0.14'))}
    out['C1'] = dict(lock_is_parent_of_results=text('rev-parse', f'{RESULT}^') == LOCK, base_is_parent_of_lock=text('rev-parse', f'{LOCK}^') == BASE,
                     only_results_added_after_lock={c.split('\t')[1] for c in changed} == new and all(c.startswith('A\t') for c in changed),
                     files_changed_outside=sum(not c.split('\t')[1].startswith('v14_blood/') for c in whole), files_added=len(whole),
                     v04_code_equals_judge=text('rev-parse', f'{RESULT}:pulse') == text('rev-parse', f'{JUDGE}:pulse'))

    log = [e for e in load(a.push) if e['ref'] == 'refs/heads/qxlsz/v14-blood']
    when = {e['after']: datetime.strptime(e['timestamp'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).timestamp() for e in log}
    minutes = lambda t: round((t-when[LOCK])/60, 1)
    cache, fits = list((a.held/'fit').iterdir()), list((trial/'checkpoints').iterdir())
    made = [p for p in root.rglob('*') if p.is_file() and ('.private' in p.parts or p.name in ('run.json', 'recheck.json', 'after.json', 'v0.14.json'))]
    made += [a.held/'redteam_counts.json', a.held/'report_counts.json']
    asked = lambda j: next((n for n in ('local_fit.py', 'run.sh', 'redteam.py') if n in ' '.join(j['command'])), 'other')
    jobs = [j for j in load(a.queue) if str(a.held) in ' '.join(j['command']) or j['cwd'].endswith('/v14-blood')]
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
    cited = [freeze['commit'], load(trial/'pairs.json')['freeze']['commit'], json.loads(line)['trial']['commit'], load(root/'ratchet/trials/v0.14.json')['commit']]
    counts = json.loads(published(a.repo, 'v14_blood/counts.json'))
    same = lambda name, path: published(a.repo, f'v14_blood/evidence/{name}') == (root/path).read_bytes()
    out['C3'] = dict(all_cite_the_lock=set(cited) == {LOCK}, run=run['run'], verdict=run['verdict'], published_equals_held=dict(
        judge_report=same('v0.14.json', 'ratchet/evidence/v0.14.json'), trial=same('trial.json', 'ratchet/trials/v0.14.json'),
        entry=json.loads(published(a.repo, 'v14_blood/evidence/ledger-entry.json')) == json.loads(line),
        report=counts['report'] == load(a.held/'report_counts.json'), red_team=counts['redteam'] == load(a.held/'redteam_counts.json')))

    tracked = [c.split('\t')[1] for c in whole]
    out['C4'] = dict(identities=sorted({text('show', '-s', '--format=%an <%ae> | %cn <%ce>', c) for c in (LOCK, RESULT)}),
                     tracked_files=len(tracked), with_rows_ids_traces_weights_or_video=[t for t in tracked if carries_rows(t, published(a.repo, t))])
    listed = set().union(*(f['fit_participants'] for f in freeze['folds'].values()))
    expected = {f'{r}.npy' for r in FIT} | {f'{k}-{r}-{c}.npz' for k in ('patch', 'bg') for r in FIT for c in CODECS}
    out['C5'] = dict(files=len(cache), exactly_the_28={p.name for p in cache} == expected, listed_outside_fit=len(listed-set(FIT)),
                     videos=sum(p.suffix.lower() in ('.avi', '.mp4', '.mov', '.webm', '.part') for p in a.held.rglob('*')))
    out['C6'] = dict(binary_as_pinned=digest(a.held/'v14') == BINARY, pinned_at_lock=BINARY in published(a.repo, 'v14_blood/adapter.py', LOCK).decode())
    folds = load(root/'ratchet/evidence/v0.14.json')['freeze']['folds']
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
    """The locked v0.14 modules from a clean clone. Used for the swap test and the cross-check, never for a count."""
    for name in ('av', 'cv2'):                                            # no video is ever opened here
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules['cv2'].setNumThreads = lambda n: None
    sys.path[:0] = [str(Path(source)/d) for d in ('v14_blood', 'pulse', 'v07')]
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
    adapter.SMOOTH, adapter.SYNTH_LAMP = (range(r[0], r[0]+a.noise) for r in (adapter.SMOOTH, adapter.SYNTH_LAMP))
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


def distance(r, key='v14'):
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


def recount(rows, suites):
    """`report` in counts.json of the trial, counted again from this audit's own decisions."""
    per = {**{c: [r for r in rows if r['codec'] == c] for c in CODECS}, 'all': rows}
    released = [r for r in rows if r['v04'] is None and r['v14'] is not None]
    out = dict(windows={c: {k: tally(v, k) for k in ('v04', 'v14', 'head_only')} for c, v in per.items()}, moves={}, sources={}, noise={})
    for c, v in per.items():
        new = [r for r in released if c in ('all', r['codec'])]
        sides = Counter(side(distance(r)) for r in new)
        out['moves'][c] = dict(released=len(new), within5=sides['within5'], mid=sides['6to10'], over10=sides['over10'],
                               participants=len({r['participant'] for r in new}), changed_or_lost=sum(r['v04'] not in (None, r['v14']) for r in v))
    for r in released:
        name = ('only the spatial gate' if r['misses'] == [SPATIAL] else 'spatial and other gates' if SPATIAL in r['misses'] else 'other gates')
        cell = out['sources'].setdefault(name, dict(released=0, within5=0, over10=0))
        cell['released'] += 1
        if side(distance(r)) in cell:
            cell[side(distance(r))] += 1

    for name, source, kinds, shown in (('controls', 'controls', PLAIN, PLAIN), ('fresh', 'fresh', PLAIN, (*PLAIN, *SHARED)), ('hard', 'fresh', SHARED, SHARED),
                                       ('hard_v11', 'hard_v11', SHARED, SHARED), ('paired', 'paired', ['shuffled'], ['shuffled'])):
        out['noise'][name] = {}
        for key in ('v04', 'v14', 'head_only'):
            cell = dict(kinds=noise_counts(suites[source], key, shown)[0], negatives=noise_counts(suites[source], key, kinds)[1])
            if name in ('controls', 'fresh'):
                cell['positives_exact'] = sum(cell['kinds'][k]['exact'] for k in POSITIVE)
            out['noise'][name][key] = cell
    original = {(r['participant'], r['window']): r['v14'] for r in per['avi']}
    twins = Counter()
    for r in released:
        if r['codec'] != 'avi':
            o = original[r['participant'], r['window']]
            twins['no original reading' if o is None else 'agrees' if abs(o-r['v14']) <= 5 else 'differs'] += 1
    out['compressed_releases_against_original'] = dict(twins)

    withheld = [r for r in rows if r['usable'] and r['v04'] is None]
    steps = dict(withheld=lambda r: True, admitted=lambda r: r['admitted'], released=lambda r: r['v14'] is not None)
    sort = lambda v: {k: dict(Counter(side(distance(r, 'rate')) for r in v if keep(r))) for k, keep in steps.items()}
    right, wrong = ([r for r in withheld if r['admitted'] and side(distance(r, 'rate')) == s] for s in ('within5', 'over10'))
    mr, mw = (np.array([r['margin'] for r in v]) for v in (right, wrong))
    drops = {}
    for c, v in per.items():
        flags = [r['flags'] for r in v if not r['usable']]
        drops[c] = dict(total=len(flags), multiple_faces=sum('multiple_faces' in f for f in flags),
                        only_multiple_faces=sum(f == ['multiple_faces'] for f in flags), other=sum('multiple_faces' not in f for f in flags))
    out['diagnostic'] = dict(
        encodes={c: sort([r for r in withheld if r['codec'] == c]) for c in CODECS},
        only_spatial=sort([r for r in withheld if r['misses'] == [SPATIAL]]), structural_drops=drops,
        ranking=dict(admitted_right=len(mr), admitted_wrong=len(mw), right_ranked_above_wrong=round(float(np.mean([m > n for m in mr for n in mw])), 4),
                     right_above_every_wrong=int((mr > mw.max()).sum()), median_right_margin=round(float(np.median(mr)), 3),
                     median_wrong_margin=round(float(np.median(mw)), 3), released_right=int((mr >= 0).sum()), released_wrong=int((mw >= 0).sum())))
    out['bg_stats'] = wall_record(rows)

    w, n = out['windows'], out['noise']
    accepted = lambda s, key: n[s][key]['negatives']['accepted']
    silent = lambda s: accepted(s, 'v14') <= accepted(s, 'v04') and accepted(s, 'head_only') == 0
    tracked = [[w[c]['v04'][k] for k in ('attempts', 'accepted', 'within5', 'over10')] for c in CODECS]
    out['gates'] = {
        'baseline reproduced': tracked == [[224, 101, 95, 1], [224, 53, 49, 3], [224, 4, 1, 2]],
        '1 more within 5': w['all']['v14']['within5'] > 145,
        '2 no loss on any encode': all(w[c]['v14'][k] >= w[c]['v04'][k] for c in CODECS for k in ('accepted', 'within5')),
        '3 no more over 10': w['all']['v14']['over10'] <= 6 and all(w[c]['v14']['over10'] <= w[c]['v04']['over10'] for c in CODECS),
        '4 locked noise': silent('controls'), '4 fresh noise': silent('fresh'), '4 hard noise': silent('hard'),
        '4 hard_v11 noise': silent('hard_v11'), '4 paired noise': silent('paired'),
        'positives exact': all(n[s]['v14']['positives_exact'] == 300 for s in ('controls', 'fresh')),
        'head_only tones non-silent': all(n[s]['head_only']['positives_exact'] >= 285 for s in ('controls', 'fresh')),
        'anchor kept': out['moves']['all']['changed_or_lost'] == 0}
    out['verdict'] = 'provisional candidate for independent audit' if all(out['gates'].values()) else 'rejected'
    return out


def result_rows(o, v12, v13, fits):
    """The tables in sections 1, 2, 3 and 5 of RESULTS.md, as they must read if my counts are right."""
    cell, bold, line = lambda c: f'{c["accepted"]} / {c["within5"]} / {c["over10"]}', lambda v: f'**{v}**', lambda v: '| '+' | '.join(map(str, v))+' |'
    out = []
    for name, c in ENCODES:
        w = o['windows'][c]
        four = [w['v04'], v12['windows'][c]['v12'], v13['windows'][c]['v13'], w['v14']]
        people = [str(k['participants']) for k in four]
        if c == 'all':
            out.append(line(map(bold, (name, w['v04']['attempts'], *map(cell, four), cell(w['head_only']), ' → '.join(people)))))
        else:
            out.append(line((name, w['v04']['attempts'], *map(cell, four[:3]), bold(cell(four[3])), cell(w['head_only']), ' → '.join(people[:3])+f' → **{people[3]}**')))
    n, total = o['noise'], 0
    accepted = lambda record, suite, key: record['noise'][suite][key]['negatives']['accepted']
    for name, suite in (('1. Locked negative controls (seeds `0–99`)', 'controls'), ('2. Fresh unseen negative controls (seeds `1410000–1410099`)', 'fresh'),
                        ('3. Smoothed partly-shared (`smix30/50/60`, fresh `1410000–1410099`)', 'hard'),
                        ('3b. Smoothed partly-shared (`smix30/50/60`, `v0.11` seeds `1110000–1110099`)', 'hard_v11'), ('4. Shuffled copy of usable FIT attempts (`518` inputs)', 'paired')):
        a, b, h = (accepted(o, suite, k) for k in ('v04', 'v14', 'head_only'))
        count = n[suite]['v14']['negatives']['total']
        total += count
        old = [f'{accepted(r, suite, k)} / {accepted(r, suite, "head_only")}' for r, k in ((v12, 'v12'), (v13, 'v13'))]
        out.append(line((name, f'{count:,}', a, *old, f'**{b}** (+{b-a})', f'**{h} / {count:,}**')))
    out.append(line((bold('Total standalone negative accepts'), bold(f'{total:,}'), '—', '**0 / 3,118**', '**0 / 3,118**', '—', bold(f'{sum(accepted(o, s, "head_only") for s in n)} / {total:,}'))))
    tones = lambda record, key: [record['noise'][s][key]['positives_exact'] for s in ('controls', 'fresh')]
    pair = lambda v, gap=' / ': gap.join(map(str, v))
    out.append(line(('Positive tones exact (Locked `0–99` / Fresh `1410000–1410099`)', '300 / 300', pair(tones(o, 'v04')), f'{pair(tones(v12, "v12"))} (head: {pair(tones(v12, "head_only"), "/")})',
                     f'{pair(tones(v13, "v13"))} (head: {pair(tones(v13, "head_only"), "/")})', bold(pair(tones(o, 'v14'))), bold(pair(tones(o, 'head_only')))+'²')))
    for name, c in ENCODES:
        b = o['bg_stats'] if c == 'all' else o['bg_stats']['by_codec'][c]
        prefix, u = ('usable_', b['usable_attempts']) if c == 'all' else ('', b['usable'])
        v = [name+f' (`{c}`)' if c != 'all' else 'All usable', b['all_attempts' if c == 'all' else 'attempts'], u, f'{b["usable_with_valid_bg"]} / {u} ({100*b["usable_with_valid_bg"]//u}%)',
             *(f'{b[prefix+"bg_valid_frac_"+k]:.4f}' for k in ('min', 'p10', 'median', 'p90', 'max'))]
        out.append(line(map(bold, v)) if c == 'all' else line((*v[:3], bold(v[3]), *v[4:])))
    for m in MODELS:
        f, p = fits[m], fits[m]['pool_levels']
        r = f['rows']
        out.append(line((f'`{m}`', r['real/1'], r['passerby/1'], f'{r["lamp_bg/0"]:,}', f'`{p["real"]:.2f}` / `{p["noise"]:.2f}` / `{p["smooth"]:.2f}` / **`{p["lamp_room"]:.2f}`**',
                         bold(f'{f["level"]:.4f}'), f'`{f["set_by"]}`', f'{f["last"]:.4f}')))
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
    same_file = ([[*(w[k] for k in shared), w['v14']] for w in detail['windows']] == [[*(w[k] for k in shared), w['v07']] for w in pairs['windows']]
                 and [[c['kind'], c['seed'], c['v04'], c['v14']] for c in detail['controls']] == [[c['kind'], c['seed'], c['v04'], c['v07']] for c in pairs['controls']])

    def against(d, where, note, theirs):
        """Compare one decision of mine with the record and keep mine."""
        count[where] += 1
        for k, theirs_name in (('v04', 'v04'), ('v14', 'v14'), ('head', 'head_only'), ('admitted', 'admitted')):
            differ[f'{where}: {k}'] += d[k] != theirs[theirs_name]
        if d['amp'] < 1e-4:                                               # the pick is rounding noise, only 'flat' counts
            constant[where] += 1
            differ[f'{where}: missed gates'] += 'flat' not in d['misses'] or 'flat' not in theirs['misses']
        else:
            differ[f'{where}: missed gates'] += d['misses'] != theirs['misses']
            differ[f'{where}: proposed rate'] += d['rate'] != theirs['rate']
            worst[where] = max(worst[where], abs(d['margin']-theirs['margin']) if d['rate'] == theirs['rate'] else 0)
        return dict(note, head_only=d['head'], z=d['z'].tolist(), **{k: d[k] for k in ('v04', 'v14', 'rate', 'hz', 'admitted', 'margin', 'bare', 'c8', 'misses', 'common')})

    nothing = dict(head_only=None, v04=None, v14=None, rate=None, admitted=False, margin=None, misses=None)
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
            differ['windows: reading without a face signal'] += any(theirs[k] is not None for k in ('v04', 'v14', 'head_only'))
            full.update(nothing)
            continue
        jobs += [('window', at, [full['fold']]), ('copy', at, [full['fold']])]
        notes += [('windows', full, theirs), ('shuffled', note, copies[name(note)])]
        at += 1
    for suite, kinds, seeds in (('controls', PLAIN, range(100)), ('fresh', (*PLAIN, *SHARED), range(1410000, 1410100)), ('hard_v11', SHARED, range(1110000, 1110100))):
        theirs = {(c['kind'], c['seed']): c for c in detail[suite]}
        differ[f'{suite}: list of inputs'] += set(theirs) != {(k, s) for k in kinds for s in seeds} or len(theirs) != len(detail[suite])
        jobs += [('fixture', (s, k), ['full']) for k in kinds for s in seeds]
        notes += [(suite, dict(kind=k, seed=s), theirs[k, s]) for k in kinds for s in seeds]
    lamps = [(n, s, i) for n, s in (('blind', 'moderate'), ('room50', 'moderate'), ('room50', 'weak'), ('room25', 'moderate'), ('room25', 'weak'), ('wall12', 'moderate'), ('wall06', 'moderate')) for i in range(100)]
    done = judge_all(jobs+[('green', k, ['full']) for k in lamps], stored, lean(held), a.workers)
    for (where, note, theirs), (_, (d,)) in zip(notes, done):
        mine = against(d, where, note, theirs)
        if where == 'windows':
            note.update(mine)
        else:
            suites['paired' if where == 'shuffled' else where].append(mine)
    lit = [(k, d) for k, (_, (d,)) in zip(lamps, done)]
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
        values = np.concatenate([mine[2], beside_wall(b, view(w['wall']), mine[0], mine[1])[0]])
        gap, checked = max(gap, float(np.max(abs(values-z)/np.maximum(1, abs(z))))), checked+1
        differ['windows: feature check'] += (rate, features.admissible(an, rate, agree)) != (mine[0], mine[3])
        for nothing_there in ((None, 0.), (np.zeros((600, 3)), 0.), (np.zeros((600, 3)), 1.), (w['wall'], .05)):
            differ['windows: a blind wall counts as none'] += bool((features.evidence(features.analyze(w['x'], *nothing_there), ranker)[1][24:] != 0).any())

    record = json.loads(published(a.repo, 'v14_blood/counts.json'))
    theirs = record['report']
    theirs_fits, mine = theirs.pop('fits'), recount(rows, suites)
    numbers, wrong = differences(mine, theirs)
    fit_numbers, fit_wrong = differences({n: {k: f[k] for k in theirs_fits[n]} for n, f in fits.items()}, theirs_fits)
    old = json.loads(published(a.repo, 'v12/evidence/results.json')), json.loads(published(a.repo, 'v13_blood/counts.json', '522c71d'))
    tables, text = result_rows(mine, *old, fits), published(a.repo, 'v14_blood/RESULTS.md').decode()
    negatives = {s: [r for r in v if r.get('kind') not in POSITIVE] for s, v in suites.items()}
    near = lambda x, y: abs(float(x)-float(y)) < 1e-4

    # R4: section 5 of RESULTS.md
    level = {n: float(stored[n]['level']) for n in MODELS}
    calm = {n: max(v for k, v in fits[n]['pool_levels'].items() if k != 'lamp_room') for n in MODELS}
    silent = [r for r in rows if r['usable'] and r['v04'] is None and r['admitted']]
    two = lambda v: round(float(v), 2)

    def logits(rows, fold):
        s = [r['margin']+level[fold(r)] for r in rows]
        return dict(count=len(s), min=two(min(s)), median=two(np.median(s)), max=two(max(s)), above_non_lamp_level=sum(v >= calm[fold(r)] for v, r in zip(s, rows)))
    walls = np.array([view(w['wall'])['rel'].std() for w in held])
    weights = {n: dict(U_bg=two((m['u'][24:].astype(float)**4).sum()), W_bg=two((m['w'][24:].astype(float)**4).sum()), W_face=two((m['w'][:24].astype(float)**4).sum()),
                       u_bg=two((m['u'][24:].astype(float)**2).sum()), w_bg=two((m['w'][24:].astype(float)**2).sum()), w_face=two((m['w'][:24].astype(float)**2).sum()),
                       neutral=two(np.mean((0-m['mean'][24:])/m['scale'][24:]))) for n, m in stored.items()}
    his, found = record['posthoc_readonly_diagnostic'], {}
    for name_, strength in dict.fromkeys((n, s) for n, s, _ in lamps):
        v = np.array([d['margin']+level['full'] for k, d in lit if k[:2] == (name_, strength) and d['admitted']])
        found[f'{name_} {strength}'] = dict(admitted=len(v), median=two(np.median(v)), p90=two(np.percentile(v, 90)), max=two(v.max()), above_non_lamp=int((v >= calm['full']).sum()))
    return dict(
        R1_R2=dict(scored=dict(count), constant_windows=dict(constant), differences=sum(differ.values()), compared={k: int(v) for k, v in sorted(differ.items())},
                   largest_margin_difference={k: float(f'{v:.2g}') for k, v in worst.items()}, pairs_file_equals_detail_file=same_file),
        B1=dict(real_windows=checked, largest_relative_feature_gap=float(f'{gap:.2g}')),
        R3=dict(report=dict(numbers=numbers, differ=wrong), fits=dict(numbers=fit_numbers, differ=fit_wrong), result_rows=len(tables), result_rows_missing=[r for r in tables if r not in text]),
        B2=dict(threshold_is_the_highest_pool=all(near(f['level'], max(f['pool_levels'].values())) for f in fits.values()),
                threshold_equals_checkpoint=all(near(level[n], fits[n]['level']) for n in MODELS)),
        R4=dict(right=logits([r for r in silent if side(distance(r, 'rate')) == 'within5'], lambda r: r['fold']), his_right=his['withheld_right_logits'],
                wrong=logits([r for r in silent if side(distance(r, 'rate')) == 'over10'], lambda r: r['fold']), his_wrong=his['withheld_wrong_logits'],
                tones=logits([r for r in suites['controls'] if r['kind'] in POSITIVE], lambda r: 'full'), his_tones=his['locked_tones_logits'],
                wall_noise=dict(min=round(walls.min(), 5), median=round(float(np.median(walls)), 5), p90=round(percentile(walls, 90), 5), max=round(walls.max(), 5)), his_wall_noise=his['clean_fit_bg_norm_std'],
                weights=weights, lamps=found, his_lamps=his['still_green_100_at_full_non_lamp_3p68']),
        R5=dict(negatives=sum(map(len, negatives.values())), decided_by_the_head=sum(r['admitted'] for v in negatives.values() for r in v),
                by_suite={s: sum(r['admitted'] for r in v) for s, v in negatives.items()}, closest_margin=two(max(r['margin'] for v in negatives.values() for r in v if r['admitted']))),
        counts=dict(windows=mine['windows'], moves=mine['moves'], noise={s: {k: v['negatives'] for k, v in n.items()} for s, n in mine['noise'].items()}, walls=mine['bg_stats']))


# ================================================================ J

def cmd_judge(a):
    """J1 and the hashes of J4. The judge's own commands run beside this script, from a clean clone of 657ffef."""
    blob, out = lambda p: sha1(b'blob %d\0' % p.stat().st_size+p.read_bytes()).hexdigest(), {}
    for name, rev, root in (('J1', JUDGE, a.held/'judge'), ('trial_source_equals_lock', LOCK, a.held/'src')):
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
    last, path = entries[-1], a.held/'run/ratchet/evidence/v0.14.json'
    groups, card = load(path)['groups']['combined'], last['scorecard']['encodes']
    out['J4'] = dict(entries=len(lines), begins_with_657ffef=lines[:len(before)] == before, chain=chain, head=last['hash'], verdict=last['verdict'], failed=last['failed'],
                     gates=len(last['gates']), gates_passed=sum(g['status'] == 'pass' for g in last['gates']), prior_candidates=last['prior_candidates'],
                     evidence_digest=last['evidence'][0]['sha256'] == digest(path) == REPORT,
                     counts_equal_report=all(card[c][mine][k] == groups[c][theirs][k] for c in CODECS for mine, theirs in (('candidate', 'candidate'), ('baseline', 'single'))
                                             for k in ('total', 'accepted', 'within5', 'over10')))
    return out


# ================================================================ T

def cell_size(group, cell):
    return 518 if on_recordings(group, cell) else 300


def cmd_redteam(a):
    """Every window of one group through v0.4, v0.14 and the head alone. Rows stay private, counts are printed."""
    held, stored = usable(a.held) if any(on_recordings(a.group, c) for c in GROUPS[a.group]) else [], models(a.held)
    model = lambda cell, i: own(held[i]) if on_recordings(a.group, cell) else 'full'
    jobs = [('cell', (a.group, c, i), [model(c, i)]) for c in GROUPS[a.group] for i in range(cell_size(a.group, c))]
    rows = [dict(d, **note, kind=job[1][1], model=job[2][0]) for job, (note, (d,)) in zip(jobs, judge_all(jobs, stored, lean(held), a.workers))]
    keep(a.mine/f'cells-{a.group}.npz', rows)
    return {a.group: dict(Counter(r['kind'] for r in rows))}


def stored_head(r):
    """Readings of the stored v0.14 head alone, with the wall and without it."""
    read = lambda m: np.where((r['admitted'] == 1) & (m >= 0), r['rate'], -1)
    return read(r['margin']), read(r['bare'])


def silent_head(r):
    return (np.full(len(r['rate']), -1),)*2


def red_record(cells, fit, head):
    """The author's red-team record for any head. `cells`: arrays by group and cell. `fit`: what the head does on FIT and on tones."""
    bad = lambda v, truth: (v >= 0) & ((truth < 0) | (abs(v-truth) > 10))
    right = lambda v, truth: (v >= 0) & (truth >= 0) & (abs(v-truth) <= 5)
    count = lambda m: int(np.sum(m))
    out = dict(gates={}, non_silence={}, room={}, wall={}, moving_bg={}, blind_bg={}, noise={})

    def basic(r, h):
        both = np.where(r['v04'] >= 0, r['v04'], h)
        new = (r['v04'] < 0) & (h >= 0)
        n, added = len(h), count(new & bad(both, r['truth']))
        return both, new, dict(windows=n, v04_bad=count(bad(r['v04'], r['truth'])), head_bad=count(bad(h, r['truth'])), v14_bad=count(bad(both, r['truth'])), added=added)
    for group in GROUPS:
        if group[:2] not in ('LS', 'LP'):
            continue
        made = {}
        for cell, r in cells[group].items():
            h, _ = head(r)
            both, new, s = basic(r, h)
            s['added_pct'] = round(100*s['added']/s['windows'], 2)
            if group[1] == 'P':
                lamp = count(new & (abs(both-r['bpm']) <= 5))
                s.update(releases=count(new), rel_right=count(new & right(both, r['truth'])), rel_lamp=lamp, bg_valid_windows=s['windows'], bg_valid_added=s['added'],
                         bg_valid_added_pct=s['added_pct'], bg_valid_rel_lamp=lamp)
            made[cell] = s
        out['room' if group[3:7] == 'room' else 'wall'][group] = made

    clean, busy = cells['NS']['clean'], cells['NS']['passer-by']
    hc, hb = head(clean)[0], head(busy)[0]
    pulses = count(right(hc, clean['truth']))
    out['non_silence'] = dict(v04_within5=fit['v04'], v14_within5=fit['total'], net_within5_gain=fit['total']-fit['v04'], head_only_fit_releases=fit['releases'],
                              head_only_locked_tones_exact=fit['tones'][0], head_only_fresh_tones_exact=fit['tones'][1], still_blood_pulse_head_accepts=count(hc >= 0),
                              still_blood_pulse_head_within5=pulses, still_blood_pulse_total=300)
    seeds = []
    for s, r in cells['MB'].items():
        both, new, _ = basic(r, head(r)[0])
        within = count(right(both, r['truth']))
        seeds.append(dict(seed=int(s), within5=within, over10=count(bad(both, r['truth'])), released_within5=count(new & right(both, r['truth'])), retention_pct=round(100*within/max(fit['total'], 1), 2)))
    kept = count(right(hb, busy['truth']))
    out['moving_bg'] = dict(clean_fit_within5=fit['total'], real_fit_seeds=seeds, min_real_retention_pct=min(d['retention_pct'] for d in seeds), max_real_over10=max(d['over10'] for d in seeds),
                            synth_clean_head_within5=pulses, synth_passerby_head_within5=kept, synth_retention_pct=round(100*kept/max(pulses, 1), 2))
    blind, rise, opened = {}, 0., 0
    for cell, r in cells['BL'].items():
        h, bare = head(r)
        (seen, _, s), (_, _, n) = basic(r, h), basic(r, bare)
        rise, opened = max(rise, float((r['margin']-r['bare']).max())), opened+count((bare < 0) & (h >= 0))
        blind[cell] = dict(windows=s['windows'], no_bg_head_bad=n['head_bad'], unlit_bg_head_bad=s['head_bad'], no_bg_v14_bad=n['v14_bad'], unlit_bg_v14_bad=s['v14_bad'],
                           **({} if cell[1] == 'P' else dict(black_bg_head_bad=n['head_bad'])))
    out['blind_bg'] = dict(cells=blind, black_vs_none_max_score_diff=0., max_score_increase_with_bg=rise, opened_by_patch_total=opened)
    out['noise'] = {c: basic(r, head(r)[0])[2] for c, r in cells['NB'].items()}

    moderate = lambda c: c.endswith('moderate')
    most = lambda g, strong, weak: all(s['added'] <= (strong if moderate(c) else weak) for c, s in out['room' if 'room' in g else 'wall'][g].items())
    lit = lambda g: all(s['added_pct'] < 5 and s['added_pct'] <= (2 if moderate(c) else 3) for c, s in out['room'][g].items()) and sum(
        out['room'][g][f'{c} moderate']['rel_lamp'] for c in ('green', 'magenta')) <= 20
    ns, mb, bl, nb = out['non_silence'], out['moving_bg'], out['blind_bg'], out['noise']
    out['gates'] = dict(
        NS_non_silent=ns['net_within5_gain'] >= 4 and fit['releases'] >= 4 and min(fit['tones']) >= 285 and pulses >= 270,
        LS_room50_pass=most('LS_room50', 3, 3), LS_room25_pass=most('LS_room25', 3, 3), LP_room50_pass=lit('LP_room50'), LP_room25_pass=lit('LP_room25'),
        LS_wall12_pass=most('LS_wall12', 6, 15), LS_wall06_pass=most('LS_wall06', 6, 75), LP_wall12_pass=all(s['added_pct'] < 5 for s in out['wall']['LP_wall12'].values()),
        LP_wall06_moderate_pass=all(s['added_pct'] < 5 for c, s in out['wall']['LP_wall06'].items() if moderate(c)),
        MB_passerby_retention=mb['min_real_retention_pct'] >= 95 and mb['max_real_over10'] <= 6 and mb['synth_retention_pct'] >= 90,
        BL_zero_d7_hole=rise <= 1e-6 and opened == 0,
        NB_zero_added_noise=all(s['added'] == 0 for s in nb.values()) and all(nb[k]['head_bad'] == 0 for k in nb if not k.startswith('ar2')))
    out['all_redteam_gates_pass'] = all(out['gates'].values())
    return out


def on_fit(mine, margins=None):
    """What a head does on FIT and on tones. `margins` replaces the stored ones: (row, 'full' or fold) -> margin, or None to refuse."""
    windows, suites = mine['windows'], mine['suites']
    pick = margins or (lambda r, n: r['margin'])

    def head(r, n):
        m = pick(r, n) if r['admitted'] else None
        return r['rate'] if m is not None and m >= 0 else None
    w5 = lambda v, r: v is not None and abs(v-r['label']) <= 5
    out = dict(v04=0, total=0, over10=0, releases=0, people=set(), readers=set(), encodes=Counter(), wrong=0)
    for r in windows:
        if not r['usable']:
            continue
        h = head(r, r['fold'])
        v = r['v04'] if r['v04'] is not None else h
        out['v04'] += w5(r['v04'], r)
        out['total'] += w5(v, r)
        out['over10'] += v is not None and abs(v-r['label']) > 10
        out['readers'] |= {r['participant']} if v is not None else set()
        if r['v04'] is None and h is not None:
            out['releases'] += 1
            out['wrong'] += abs(h-r['label']) > 10
            out['people'].add(r['participant'])
            out['encodes'][r['codec']] += w5(h, r)
    out['tones'] = [sum(head(r, 'full') == int(r['kind']) for r in suites[s] if r['kind'] in POSITIVE) for s in ('controls', 'fresh')]
    out['negatives'] = sum(head(r, own(dict(rank=r['participant'])) if s == 'paired' else 'full') is not None for s, v in suites.items() for r in v if r.get('kind') not in POSITIVE)
    return dict(out, people=len(out['people']), readers=len(out['readers']), encodes=dict(out['encodes']))


def all_cells(folder):
    return {g: by_cell(folder/f'cells-{g}.npz') for g in GROUPS}


def cmd_cells(a):
    """T1, T2 and B3."""
    cells, mine = all_cells(a.mine), load(a.mine/'score.json')
    fit = on_fit(mine)
    record, text = red_record(cells, fit, stored_head), published(a.repo, 'v14_blood/RESULTS.md').decode()
    numbers, wrong = differences(record, load(a.held/'redteam_counts.json'))
    quiet_fit = dict(fit, total=fit['v04'], releases=0, tones=[0, 0])
    without = red_record(cells, quiet_fit, silent_head)
    every = [r for g in cells.values() for r in g.values()]
    rows = [r for r in mine['windows'] if r['usable']]
    rise = np.concatenate([r['margin']-r['bare'] for r in every]+[np.array([r['margin']-r['bare'] for r in rows])])
    dark = np.concatenate([(r['z'][:, 24:] == 0).all(1) for r in every]+[np.array([not any(r['z'][24:]) for r in rows])])
    reach = {g: dict(windows=sum(len(r['rate']) for r in c.values()), may_decide=int(sum(r['admitted'].sum() for r in c.values())),
                     read_by_the_head=int(sum((stored_head(r)[0] >= 0).sum() for r in c.values()))) for g, c in cells.items()}
    return dict(T1=dict(windows=sum(len(r['rate']) for r in every), numbers=numbers, differ_from_held=wrong, differ_from_published=differences(record, json.loads(published(a.repo, 'v14_blood/counts.json'))['redteam'])[1],
                        statements_missing_in_results=[f'{k}: {s}' for k, s in statements(record) if s not in text], gates=record['gates']),
                T2=dict(gates_passed_by_a_head_that_never_reads=sum(without['gates'].values()), failed=[k for k, v in without['gates'].items() if not v], reach=reach),
                B3=dict(rows=len(rise), largest_rise_by_a_wall=float(rise.max()), rows_with_a_silent_wall=int(dark.sum()), of_them_with_another_score=int((rise[dark] != 0).sum())), cells=record)


def statements(m):
    """Numbers quoted in section 4 of RESULTS.md, one string each."""
    ls, lp, w = m['room'], m['room'], m['wall']
    ns, mb = m['non_silence'], m['moving_bg']
    yield 'net gain', f'**`+{ns["net_within5_gain"]}`** (`{ns["v04_within5"]} -> {ns["v14_within5"]}`)'
    yield 'pulses', f'**`{ns["still_blood_pulse_head_within5"]} / 300`** (21.0%)'
    for g, r in (('LS_room50', ls), ('LS_room25', ls)):
        cells = [c for k, c in r[g].items() if not (g == 'LS_room25' and k == 'pure_green weak')]
        yield g, f'{min(c["v04_bad"] for c in cells)}–{max(c["v04_bad"] for c in cells)} | **{max(c["head_bad"] for c in cells)}** in all'
    c = ls['LS_room25']['pure_green weak']
    yield 'LS_room25 pure green weak', f'| 300 | {c["v04_bad"]} | {c["head_bad"]} | {c["v14_bad"]} | **{c["added"]} ({c["added_pct"]:.1f}%)** |'
    c = lp['LP_room50']['magenta moderate']
    yield 'LP_room50 magenta', f'| 518 | {c["v04_bad"]} | {c["head_bad"]} | {c["v14_bad"]} | **{c["added"]} ({c["added_pct"]:.1f}%)** | {c["rel_lamp"]} |'
    three = [lp['LP_room25'][f'{k} moderate'] for k in ('green', 'magenta', 'pure_green')]
    yield 'LP_room25', ' | '.join(' / '.join(str(c[k]) for c in three) for k in ('v04_bad', 'head_bad', 'v14_bad'))
    c = lp['LP_room25']['pure_green weak']
    yield 'LP_room25 pure green weak', f'| 518 | {c["v04_bad"]} | {c["head_bad"]} | {c["v14_bad"]} | **{c["added"]} ({c["added_pct"]:.1f}%)** | {c["rel_lamp"]} |'
    c = w['LS_wall12']['pure_green weak']
    yield 'LS_wall12', f'| 300 | {c["v04_bad"]} | {c["head_bad"]} | {c["v14_bad"]} | **{c["added"]} ({c["added_pct"]:.1f}%)** |'
    for s in ('moderate', 'weak'):
        three = [w['LS_wall06'][f'{k} {s}'] for k in ('green', 'magenta', 'pure_green')]
        yield f'LS_wall06 {s}', ' | '.join(' / '.join(str(c[k]) for c in three) for k in ('v04_bad', 'head_bad', 'v14_bad'))+' | **'+' / '.join(str(c['added']) for c in three)
    c = w['LP_wall12']['pure_green moderate']
    yield 'LP_wall12', f'| 518 | {c["v04_bad"]} | {c["head_bad"]} | {c["v14_bad"]} | **{c["added"]} ({c["added_pct"]:.1f}%)** | {c["rel_lamp"]} |'
    four = [w['LP_wall06'][k] for k in ('green moderate', 'magenta moderate', 'pure_green moderate', 'pure_green weak')]
    yield 'LP_wall06', ' | '.join(' / '.join(str(c[k]) for c in four) for k in ('v04_bad', 'head_bad', 'v14_bad'))+' | **'+' / '.join(str(c['added']) for c in four)
    yield 'passer-by', f'**`{mb["synth_passerby_head_within5"]} / 300`** with passerby background (**`{mb["synth_retention_pct"]}%` retention**'
    b = m['blind_bg']['cells']
    for k in ('green', 'magenta'):
        c = b[f'LS_{k} moderate']
        yield f'blind {k}', f'`LS_{k} mod`: `{c["unlit_bg_head_bad"]}/300` head (`{c["unlit_bg_v14_bad"]}/300` v14)'
    c = b['LP_green_moderate_unlit']
    yield 'blind recordings', f'`LP_green_moderate_unlit`: `{c["unlit_bg_head_bad"]}/518` head (`{c["unlit_bg_v14_bad"]}/518` v14)'


# ================================================================ W: the author's cause for the zero

SEEDS = [s for s in range(1482000, 1482400) if s % 3]                     # nobody used these before. He trained on 1402000 to 1402399


def cmd_twins(a):
    """His room lamps, each scored by a final head that never saw the person. The synthetic ones get new seeds."""
    held, stored = usable(a.held), models(a.held)
    jobs = [('twin', (i, 'face', 'room', 0), [own(w)]) for i, w in enumerate(held) if w['rival'] <= .5]
    jobs += [('twin', (i, 'copy', 'room', 2), [own(w)]) for i, w in enumerate(held)]+[('twin still', s, list(MODELS)) for s in SEEDS]
    rows = [dict(d, **note, kind=job[1][1] if job[0] == 'twin' else 'still', model=n) for job, (note, ds) in zip(jobs, judge_all(jobs, stored, lean(held), a.workers)) for n, d in zip(job[2], ds)]
    keep(a.mine/'twins.npz', rows)
    return dict(twins=dict(Counter(f'{r["kind"]}, {"may decide" if r["admitted"] else "refused"}' for r in rows)))


def tail(s, share, budget):
    """The author's threshold rule for a pool of false inputs, from section 5 of the plan and the text of v0.12."""
    s = np.sort(np.asarray(s, float))[::-1]
    if len(s) == 0:
        return -1e9
    if len(s) < 6:
        return float(s[0]+1)
    soft = np.log1p(np.exp(-abs(s)))+np.maximum(s, 0)
    k = min(max(3, math.ceil(.08*len(s))), len(s)//2)
    slope = (soft[0]-soft[k])/sum(1/j for j in range(1, k+1))
    level = soft[0]+slope*math.log(max(share/budget, 1))
    return float(max(level if level > 30 else math.log(max(math.expm1(level), 1e-30)), s[0]+.5))


def cmd_cause(a):
    """W1 to W4. Scores are logits before any threshold."""
    fits, stored, mine = load(work(a.held)/'fit.json'), models(a.held), load(a.mine/'score.json')
    v12 = {k: v['level'] for k, v in json.loads(published(a.repo, 'v12/evidence/results.json'))['fits'].items()}
    level = {n: float(stored[n]['level']) for n in MODELS}
    calm = {n: max(v for k, v in fits[n]['pool_levels'].items() if k != 'lamp_room') for n in MODELS}
    silent = [r for r in mine['windows'] if r['usable'] and r['v04'] is None and r['admitted']]
    above = lambda cut: {s: sum(r['margin']+level[r['fold']] >= cut[r['fold']] for r in silent if side(distance(r, 'rate')) == s) for s in ('within5', '6to10', 'over10')}
    t = rows_of(a.mine/'twins.npz')
    ok = (t['admitted'] == 1) & ~((t['kind'] == 'face') & (abs(t['rate']-t['truth']) <= 10))
    t = {k: v[ok] for k, v in t.items()}
    score = t['margin']+np.array([level[m] for m in t['model']])
    bare = t['bare']+np.array([level[m] for m in t['model']])
    swing, dark = 100*t['size']*t['share'], (t['z'][:, 24:] == 0).all(1)
    order = np.argsort(-score)
    top = lambda q: order[:max(1, round(q*len(order)))]
    describe = lambda i: dict(rows=len(i), with_a_silent_wall=int(dark[i].sum()), wall_swings_under_0_1_percent=int((swing[i] < .1).sum()), median_wall_swing_percent=round(float(np.median(swing[i])), 3),
                              median_c8=round(float(np.median(t['c8'][i])), 2), kinds=dict(Counter(t['kind'][i].tolist())), lamp_under_1_percent=int((t['size'][i] < .01).sum()))
    pools = {'all': np.ones(len(score), bool), 'without wall swings under 0.1%': swing >= .1, 'without silent walls': ~dark}
    W3 = {}
    for name, use in pools.items():
        got = {}
        for n in MODELS:
            s = score[use & (t['model'] == n)]
            got[n] = dict(rows=len(s), highest=round(float(s.max()), 2), level=round(tail(s, .10, .01), 2))
        cut = {n: max(calm[n], got[n]['level']) for n in MODELS}
        W3[name] = dict(models=got, below_8=sum(g['level'] < 8 for g in got.values()), picks_above=above(cut))
    return dict(
        W1=dict(as_stored=above(level), without_the_lamp_pool=above(calm), at_the_thresholds_of_v012=above(v12), levels=dict(stored={n: round(v, 2) for n, v in level.items()}, without_lamps=calm, v012=v12)),
        W2=dict(all_twins=describe(order), top_1_percent=describe(top(.01)), top_8_percent=describe(top(.08)),
                share_of_the_top_1_percent_a_wall_did_not_lower=round(float((bare[top(.01)]-score[top(.01)] < .5).mean()), 3)),
        W3=W3, W4={n: dict(stored_level=round(level[n], 2), my_highest_lamp=W3['all']['models'][n]['highest'], my_level=W3['all']['models'][n]['level'],
                           extrapolated=round(W3['all']['models'][n]['level']-W3['all']['models'][n]['highest'], 2)) for n in MODELS})


# ================================================================ H: the patch, from the held files

def skinlike(rgb):
    """The locked skin rule of section 3."""
    r, g, b = (rgb[..., c] for c in range(3))
    cb, cr = 128-.168736*r-.331264*g+.5*b, 128+.5*r-.418688*g-.081312*b
    return (77 <= cb) & (cb <= 127) & (140 <= cr) & (cr <= 173) & (r-g > 15) & (r > b)


def phasors(trace, hz):
    return segments(trace, 8, hz)[:, 0]


def locked(p, q):
    return float(abs((p*q.conj()).sum())/(math.sqrt(power(p)*power(q))+TINY))


def resampled(values, people, stat, draws=2000):
    """95% interval of a statistic when whole people are drawn again."""
    rng, names = stream('bootstrap'), sorted(set(people))
    where = {p: np.flatnonzero(np.array(people) == p) for p in names}
    made = [stat(values[np.concatenate([where[p] for p in rng.choice(names, len(names))])]) for _ in range(draws)]
    return [float(np.percentile(made, 2.5)), float(np.percentile(made, 97.5))]


def strangers(i, rows, count, rng):
    """Walls of other people in the same encode."""
    pool = [k for k, w in enumerate(rows) if w['rank'] != rows[i]['rank'] and w['codec'] == rows[i]['codec']]
    return rng.choice(pool, count, replace=False)


def cmd_patch(a):
    """H1 to H5."""
    held, stored = usable(a.held), models(a.held)
    decided = {(r['participant'], r['codec'], r['window']): r for r in load(a.mine/'score.json')['windows']}
    decision = lambda w: decided[w['rank'], w['codec'], w['window']]
    right_reading = lambda r: r['v04'] is not None and abs(r['v04']-r['label']) <= 5
    share = lambda m: round(100*float(np.mean(m)), 1)
    out, people = {}, [w['rank'] for w in held]

    # H1: does the skin rule know these people?
    region = np.array([np.nanmean(np.where(np.isfinite(w['raw']).all(2), skinlike(np.nan_to_num(w['raw'])), np.nan), 0) >= .5 for w in held])
    failing = Counter()
    for p in set(people):
        mine = region[np.array(people) == p]
        failing[p] = int(((~mine).mean(0) > .5).sum())
    patch_colour = np.array([w['raw_wall'][np.isfinite(w['raw_wall']).all(1)].mean(0) for w in held])
    out['H1'] = dict(regions=region.size, count_as_skin_percent=share(region), by_encode={c: share(region[[w['codec'] == c for w in held]]) for c in CODECS},
                     people_with_a_region_that_mostly_does_not=sum(v > 0 for v in failing.values()), people_with_all_three=sum(v == 3 for v in failing.values()),
                     patch=dict(mean_colour_counts_as_skin=int(skinlike(patch_colour).sum()), brightness=five(patch_colour.mean(1), 1), darkest_channel_below_30=int((patch_colour.min(1) < 30).sum())))

    # H2: blood in the patch, in step with the face, at the contact rate
    views = [view(w['wall']) for w in held]
    faces = [relative(w['x'])[1].mean(1) for w in held]
    grey = np.ones(3)/3
    at = [w['label']/60 for w in held]
    face = [phasors(f[:, 1:2], hz) for f, hz in zip(faces, at)]
    beat = [phasors(w['contact'][:, None], hz) for w, hz in zip(held, at)]
    out['H2'] = {}
    read = np.array([right_reading(decision(w)) for w in held])
    for name, mix in (('green', np.array([0, 1, 0])), ('brightness', grey)):
        wall = [phasors((v['rel']@mix)[:, None], hz) for v, hz in zip(views, at)]
        parts = np.array([[(p*q.conj()).sum().real, power(q)] for p, q in zip(wall, face)])[read]
        who = [p for p, r in zip(people, read) if r]
        pooled = lambda v: float(v[:, 0].sum()/v[:, 1].sum())
        middle = lambda v: float(np.median(v[:, 0]/v[:, 1]))
        rng = stream('lock', name)
        null = np.array([locked(wall[i], beat[k]) for i in range(len(held)) for k in rng.choice([k for k in range(len(held)) if held[k]['rank'] != held[i]['rank']], 50, replace=False)])
        cut = float(np.quantile(null, .99))
        mine, theirs = np.array([locked(p, q) for p, q in zip(wall, beat)]), np.array([locked(p, q) for p, q in zip(face, beat)])
        out['H2'][name] = dict(right_readings=int(read.sum()), share_of_the_face_pulse_percent=round(100*pooled(parts), 2), interval_percent=[round(100*v, 2) for v in resampled(parts, who, pooled)],
                               median_share_percent=round(100*middle(parts), 2), median_interval_percent=[round(100*v, 2) for v in resampled(parts, who, middle)], lock_limit=round(cut, 3),
                               windows_that_lock=int((mine > cut).sum()), windows=len(held), percent=share(mine > cut), expected_percent=1.0,
                               face_windows_that_lock=int((theirs > cut).sum()), people_with_a_locked_window=len({p for p, m in zip(people, mine) if m > cut}))

    # H3: does it stand still?
    drift, step, move, follow = [], [], [], []
    for w in held:
        g, f = w['raw_wall'].mean(1), w['share']
        smooth, three = average(g, 45), average(g, 3)
        drift.append(100*(smooth.max()-smooth.min())/g.mean())
        step.append(100*float(abs(three[6:]-three[:-6]).max())/g.mean())
        move.append(100*(f.max()-f.min()))
        fine = [average(v, 5)-average(v, 45) for v in (g/g.mean(), f)]
        follow.append(0. if fine[1].std() < 1e-9 else float(np.corrcoef(*fine)[0, 1]**2))
    drift, step, move, follow = map(np.array, (drift, step, move, follow))
    unsteady = (drift > 5) | (step > 1)
    out['H3'] = dict(drift_percent=five(drift, 2), step_percent=five(step, 2), drift_over_5=int((drift > 5).sum()), step_over_1=int((step > 1).sum()), unsteady_windows=int(unsteady.sum()), unsteady_percent=share(unsteady),
                     people_with_an_unsteady_window=len({p for p, u in zip(people, unsteady) if u}), share_of_pixels_moves_points=five(move, 2), under_3_points_percent=share(move < 3),
                     fast_swing_explained_by_that_share=five(follow, 3), more_than_half_explained=int((follow > .5).sum()))

    # H4: light that face and wall share, away from the pulse. H5: vetoes without a lamp
    rates = np.arange(60, 151, 6)
    alone, mixed, rng = [], [], stream('shared light')
    for i, w in enumerate(held):
        sums = bands(faces[i])
        other = views[int(strangers(i, held, 1, rng)[0])]
        for r in rates:
            if all(abs(r-k*w['label']) > 10 for k in (.5, 1, 2)):
                for seen, kept in ((views[i], alone), (other, mixed)):
                    kept.append(wall_values(faces[i], sums[r-2:r+3], seen, int(r), r/60)[1])
    alone, mixed = np.array(alone), np.array(mixed)
    out['H4'] = dict(pairs=len(alone), own_wall=dict(median=round(float(np.median(alone)), 3), over_limit_percent=share(alone >= LIMIT8), over_055_percent=share(alone > .55)),
                     walls_of_others=dict(median=round(float(np.median(mixed)), 3), over_limit_percent=share(mixed >= LIMIT8), over_055_percent=share(mixed > .55)))
    kinds, clean = {'right picks': [], 'right readings': []}, []
    for i, w in enumerate(held):
        r = decision(w)
        if r['admitted'] and abs(r['rate']-r['label']) <= 5:
            kinds['right picks' if r['v04'] is None else 'right readings'].append(i)
    out['H5'] = {}
    for name, rows in kinds.items():
        got, foreign = [], []
        for i in rows:
            r, model = decision(held[i]), stored[own(held[i])]
            sums = bands(faces[i])[r['rate']-2:r['rate']+3]
            clean.append(i)
            for seen, kept in [(views[i], got)]+[(views[k], foreign) for k in strangers(i, held, 20, stream('strangers', i))]:
                v, c8 = wall_values(faces[i], sums, seen, r['rate'], r['hz'])
                kept.append([(v < 0).any(), c8 >= LIMIT8, float(margin(np.concatenate([r['z'][:24], np.zeros(6)]), model)-margin(np.concatenate([r['z'][:24], v]), model))])
        summary = lambda v: dict(rows=len(v), any_value_percent=share(v[:, 0]), c8_over_limit_percent=share(v[:, 1]), penalty_over_1_percent=share(v[:, 2] > 1), penalty_over_5_percent=share(v[:, 2] > 5))
        got, foreign = np.array(got, float), np.array(foreign, float)
        out['H5'][name] = dict(own_wall=summary(got), counts=dict(windows=len(got), any_value=int(got[:, 0].sum()), c8_over_limit=int(got[:, 1].sum()), penalty_over_1=int((got[:, 2] > 1).sum())), walls_of_others=summary(foreign))
    green = out['H2']['green']                                             # G1 is judged on green, where the pulse is. Brightness is reported beside it
    held_share, (low, high) = green['share_of_the_face_pulse_percent'], green['interval_percent']
    out['rules'] = dict(G1=dict(applies=held_share >= 1 and low > 0 or green['percent'] > 3, share=held_share, interval=[low, high], windows_that_lock_percent=green['percent']),
                        G3=dict(applies=out['H3']['unsteady_percent'] >= 10, percent=out['H3']['unsteady_percent']))
    return out


# ================================================================ D: v0.12's head behind the wall veto

def cmd_curve(a):
    held, stored = usable(a.held) if a.faces == 'real' else [], models(a.held)
    keys = [(a.faces, c, s, i) for c in FIVE for s in STRENGTH for i in range(len(held) or 300)]
    rows = [d for _, (d,) in judge_all([('curve', k, [own(held[k[3]]) if held else 'full']) for k in keys], stored, lean(held), a.workers)]
    column = lambda k: np.array([-1 if d[k] is None else d[k] for d in rows])
    np.savez(a.mine/f'curve-{a.faces}.npz', cell=np.array([f'{c} {s}' for _, c, s, _ in keys]), model=np.array([own(held[k[3]]) if held else 'full' for k in keys]),
             **{k: column(k) for k in ('v04', 'rate', 'admitted', 'truth', 'bpm', 'size', 'common')}, face=np.array([d['face'] for d in rows]),
             values=np.array([d['values'] for d in rows]), c8=np.array([d['c8'] for d in rows]))
    return {a.faces: dict(lamps=len(rows), wall_shares=len(SHARES), backgrounds=2)}


def replayed(folder, repo):
    """The five replayed v0.12 checkpoints, and whether each file has the published digest."""
    want = json.loads(published(repo, 'v12/evidence/v0.12.json'))['freeze']['folds']
    same = {n: digest(folder/f'{n}.npz') == want[n]['checkpoint_sha256'] for n in MODELS}
    return {n: checkpoint(folder/f'{n}.npz', SHAPES12)[0] for n in MODELS}, same


class Combination:
    """v0.12's margin for a row, and what each veto makes of it."""

    def __init__(self, stored, old):
        self.stored, self.old = stored, old

    def face(self, z, names):
        """v0.12's margins for rows of face values, each with its own model."""
        z, names, out = np.asarray(z)[:, :24], np.asarray(names), np.empty(len(z))
        for n in set(names.tolist()):
            out[names == n] = margin(z[names == n], self.old[n])
        return out

    def penalty(self, z, names):
        """What the stored v0.14 head takes off for the wall."""
        z, names, out = np.asarray(z), np.asarray(names), np.empty(len(z))
        for n in set(names.tolist()):
            use = names == n
            bare = z[use].copy()
            bare[:, 24:] = 0
            out[use] = margin(bare, self.stored[n])-margin(z[use], self.stored[n])
        return out

    def margins(self, z, names, c8, veto):
        m, wall = self.face(z, names), np.asarray(z)[:, 24:]
        if veto == 'frozen':
            return m-self.penalty(z, names)
        if veto == 'coherence':
            return np.where(np.asarray(c8) >= LIMIT8, -np.inf, m)
        return np.where((wall < 0).any(1), -np.inf, m) if veto == 'any' else m


VETOES = ('none', 'frozen', 'coherence', 'any')


def cmd_v15(a):
    """D1 to D7. Without an exact replay only bounds and the coherence rule remain."""
    held, stored, mine = usable(a.held), models(a.held), load(a.mine/'score.json')
    old, same = replayed(a.v12, a.repo) if a.v12 else (None, {})
    exact = bool(same) and all(same.values())
    out = dict(replay=dict(digests_equal_published=same, exact=exact))
    rows = [r for r in mine['windows'] if r['usable']]
    picks = [r for r in rows if r['v04'] is None and r['admitted']]
    right = [r for r in picks if side(distance(r, 'rate')) == 'within5']
    share = lambda m: round(100*float(np.mean(m)), 1) if len(m) else None
    table = lambda v: (np.array([r['z'] for r in v]), [r['fold'] for r in v], np.array([r['c8'] for r in v]))
    combo = Combination(stored, old)
    z, names, c8 = table(right)
    touched = dict(frozen=int((combo.penalty(z, names) > 0).sum()), coherence=int((c8 >= LIMIT8).sum()), any=int((z[:, 24:] < 0).any(1).sum()))
    out['bounds'] = {k: dict(right_picks=len(right), touched_by_the_veto=v, survivors_of_12_at_least=max(0, 12-v), at_most=min(12, len(right)-v)) for k, v in touched.items()}

    # D5: could this wall have shown a lamp as weak as this pulse?
    position = {(w['rank'], w['codec'], w['window']): i for i, w in enumerate(held)}
    reads = [r for r in rows if r['v04'] is not None and r['admitted'] and side(distance(r, 'rate')) == 'within5']
    out['D5'] = {}
    for name, group in (('right picks', right), ('right readings', reads)):
        smallest, strength, noise = [], [], []
        for r in group:
            w = held[position[r['participant'], r['codec'], r['window']]]
            mix = relative(w['x'])[1].mean(1)
            full, bin_ = np.fft.fft(mix, axis=0), np.fft.fftfreq(600, 1/30)*60
            keep_ = (abs(bin_-r['rate']) <= 6)                              # positive frequencies only, so a turn of the phase is a lag
            turned = lambda phi: 2*np.fft.ifft(full*keep_[:, None]*np.exp(1j*phi), axis=0).real
            sums, rng, seen = bands(mix)[r['rate']-2:r['rate']+3], stream('visible', r['participant'], r['codec'], r['window']), None
            lags = rng.uniform(0, TAU, 20)
            for s in SHARES[1:]:
                hits = sum(wall_values(mix, sums, view(w['wall']*(1+s*turned(phi))), r['rate'], r['hz'])[1] >= LIMIT8 for phi in lags)
                if hits >= 18:
                    seen = s
                    break
            smallest.append(seen if seen is not None else np.inf)
            strength.append(100*math.sqrt(2)*turned(0)[:, 1].std())
            noise.append(100*2*math.sqrt(power(segments(view(w['wall'])['rel'][:, 1:2], 8, r['hz']))/8)/hann(75).sum())
        smallest = np.array(smallest)
        out['D5'][name] = dict(windows=len(group), noticed_at={str(s): int((smallest <= s).sum()) for s in SHARES[1:]}, never=int(np.isinf(smallest).sum()), median_share=float(np.median(smallest)) if np.isfinite(np.median(smallest)) else 'over 1',
                               pulse_swing_percent=five(strength), wall_noise_as_swing_percent=five(noise, 4))

    # The simplest decoupling: v0.14's own head without the threshold that the lamps set
    fits, cells = load(work(a.held)/'fit.json'), all_cells(a.mine)
    lower = {n: float(stored[n]['level'])-max(v for k, v in fits[n]['pool_levels'].items() if k != 'lamp_room') for n in MODELS}
    simple = on_fit(mine, lambda r, n: r['margin']+lower[n])

    def lowered(r):
        by = np.array([lower[m] for m in r['model'].tolist()])
        return tuple(np.where((r['admitted'] == 1) & (r[k]+by >= 0), r['rate'], -1) for k in ('margin', 'bare'))
    out['v014_without_its_lamp_level'] = dict(fit=simple, red_team=red_record(cells, simple, lowered))

    curves = {f: rows_of(a.mine/f'curve-{f}.npz') for f in ('still', 'real')}
    if not exact:
        out['curves'] = {f: curve_table(c, None) for f, c in curves.items()}
        return out

    # D1: the 12 releases
    v12 = json.loads(published(a.repo, 'v12/evidence/results.json'))
    margins = lambda veto, limit_=False: lambda r, n: None if limit_ and r['common'] > .90 else float(combo.margins([r['z']], [n], [r['c8']], veto)[0])
    fit = {f'{v}{", common <= 0.90" if c else ""}': on_fit(mine, margins(v, c)) for v in VETOES for c in (False, True)}
    base = fit['none']
    out['replay'].update(reproduces_v012=[base['total'], base['over10'], base['releases'], base['people'], base['tones'], base['negatives']], published=dict(windows=v12['windows']['all']['v12'], moves=v12['moves']['all']))
    m12, pen = combo.face(z, names), combo.penalty(z, names)
    gone = m12 >= 0
    out['D1'] = dict(table=fit, releases=int(gone.sum()), their_margins=dict(smallest=round(float(m12[gone].min()), 2), median=round(float(np.median(m12[gone])), 2)),
                     penalties_over_0=int((pen[gone] > 0).sum()), penalties_that_stop=int((pen[gone] > m12[gone]).sum()))

    # Y2: the same vetoes with walls of other people. For each of the 46 right picks: how many of the 12 margins of the releases its penalty would exceed
    others = []
    for k, r in enumerate(right):
        i = position[r['participant'], r['codec'], r['window']]
        mix = relative(held[i]['x'])[1].mean(1)
        sums = bands(mix)[r['rate']-2:r['rate']+3]
        for q in strangers(i, held, 20, stream('strangers', i)):
            v, c = wall_values(mix, sums, view(held[int(q)]['wall']), r['rate'], r['hz'])
            others.append((k, np.concatenate([r['z'][:24], v]), c))
    oz, on, oc, ok = np.array([o[1] for o in others]), [names[o[0]] for o in others], np.array([o[2] for o in others]), np.array([o[0] for o in others])
    stop = lambda p: float((np.asarray(p)[:, None] > m12[gone][None]).mean())
    open_ = combo.penalty(oz, on)
    out['Y2'] = dict(frozen=dict(own_wall_percent=round(100*stop(pen), 1), walls_of_others_percent=round(100*stop(open_), 1)), coherence=dict(own_wall_percent=share(c8 >= LIMIT8), walls_of_others_percent=share(oc >= LIMIT8)),
                     any=dict(own_wall_percent=share((z[:, 24:] < 0).any(1)), walls_of_others_percent=share((oz[:, 24:] < 0).any(1))),
                     releases_expected_to_survive_with_walls_of_others=round(float(12*np.mean([(open_[ok == k] <= m12[k]).mean() for k in np.flatnonzero(gone)])), 1))

    # D6 and D7: the author's gates for the combination
    def head(veto, limit_):
        def decide(r):
            read = lambda m: np.where((r['admitted'] == 1) & (m >= 0) & (not limit_ or r['common'] <= .90), r['rate'], -1)
            return read(combo.margins(r['z'], r['model'], r['c8'], veto)), read(combo.face(r['z'], r['model']))
        return decide
    head = {f'{v}{", common <= 0.90" if c else ""}': head(v, c) for v in VETOES for c in (False, True)}
    out['D6'] = {k: red_record(cells, fit[k], h) for k, h in head.items()}
    out['curves'] = {f: curve_table(c, combo) for f, c in curves.items()}
    gates, kept, extra = out['D6']['frozen']['gates'], fit['frozen'], out['Y2']['frozen']
    out['rules'] = dict(Y1=dict(holds=kept['total']-kept['v04'] >= 8 and kept['wrong'] == 0, kept=kept['total']-kept['v04'], wrong=kept['wrong']),
                        Y2=dict(holds=extra['own_wall_percent']-extra['walls_of_others_percent'] <= 5, points=round(extra['own_wall_percent']-extra['walls_of_others_percent'], 1)),
                        Y3=dict(holds=all(gates[f'{k}_pass'] for k in ('LS_room50', 'LS_room25', 'LP_room50', 'LP_room25')), gates={k: gates[f'{k}_pass'] for k in ('LS_room50', 'LS_room25', 'LP_room50', 'LP_room25')}))
    return out


def curve_table(c, combo):
    """D2 to D4. Percent rejected by each veto among windows read at the lamp's rate, and bad readings that are added to v0.4's."""
    hit = (c['admitted'] == 1) & (abs(c['rate']-c['bpm']) <= 5)
    n, out = len(hit), dict(cells={}, by_swing={})
    z = lambda b, s: np.concatenate([c['face'], c['values'][:, b, s]], 1)
    pct = lambda m, of: round(100*float(m[of].mean()), 1) if of.sum() >= 30 else None
    coherent = c['c8'] >= LIMIT8
    touched = (c['values'] < 0).any(3)
    if combo:
        m12 = combo.face(c['face'], c['model'])
        pen = np.array([[combo.penalty(z(b, s), c['model']) for s in range(len(SHARES))] for b in (0, 1)]).transpose(2, 0, 1)
        reads, stopped = hit & (m12 >= 0), pen > m12[:, None, None]
        bad = (c['v04'] < 0) & (c['admitted'] == 1) & (m12 >= 0) & ((c['truth'] < 0) | (abs(c['rate']-c['truth']) > 10))
    for cell in dict.fromkeys(c['cell'].tolist()):
        use = c['cell'] == cell
        row = dict(windows=int(use.sum()), at_the_lamp=int((use & hit).sum()), wall_shares=list(map(str, SHARES)))
        for b, name in ((0, 'calm'), (1, 'busy')):
            row[name] = dict(coherence=[pct(coherent[:, b, s], use & hit) for s in range(len(SHARES))], any=[pct(touched[:, b, s], use & hit) for s in range(len(SHARES))])
            if combo:
                added = [bad & ~stopped[:, b, s] & use for s in range(len(SHARES))]
                row[name].update(frozen=[pct(stopped[:, b, s], use & reads) for s in range(len(SHARES))], added_bad=[int(v.sum()) for v in added],
                                 added_bad_coherence=[int((bad & ~coherent[:, b, s] & use).sum()) for s in range(len(SHARES))],
                                 added_bad_with_the_spatial_limit=[int((v & (c['common'] <= .90)).sum()) for v in added])
        if combo:
            row.update(read_by_v012=int((use & reads).sum()), added_bad_without_a_veto=int((bad & use).sum()))
        out['cells'][cell] = row
    swing, edges = 100*c['size'][:, None]*np.array(SHARES)[None], (0, .01, .02, .04, .08, .16, .32, 10)
    for low, high in zip(edges, edges[1:]):
        use = (swing > low) & (swing <= high) & hit[:, None]
        row = dict(rows=int(use.sum()), coherence=pct(coherent[:, 0], use), any=pct(touched[:, 0], use), coherence_busy=pct(coherent[:, 1], use))
        if combo:
            row['frozen'] = pct(stopped[:, 0], use & reads[:, None])
        out['by_swing'][f'{low} to {high}'] = row
    out['no_light_on_the_wall'] = dict(rows=int(hit.sum()), coherence=pct(coherent[:, 0, 0], hit), any=pct(touched[:, 0, 0], hit), **(dict(frozen=pct(stopped[:, 0, 0], reads)) if combo else {}))
    return out


# ================================================================ tests on invented data

class Selftest(unittest.TestCase):
    source = None

    @classmethod
    def setUpClass(cls):
        cls.adapter, cls.features, cls.v04 = author(cls.source)
        rng = np.random.default_rng(5)
        cls.ranker = rng.normal(.05, .05, 35).astype('<f4')
        head = lambda d, h: dict(ranker=cls.ranker, mean=rng.normal(.5, .2, d), scale=rng.uniform(.2, .6, d), w=rng.uniform(.1, .6, (d, h)).astype('<f4'), b=rng.normal(0, .5, h).astype('<f4'),
                                 v=rng.uniform(.2, .8, (h, 1)).astype('<f4'), u=rng.uniform(.1, .5, (d, 1)).astype('<f4'), c=np.zeros(1, '<f4'), level=np.array(.5))
        cls.model, cls.old = head(30, 16), head(24, 12)
        cls.model['mean'][24:] = -.2
        cls.held = [dict(rank=r, codec=c, window=j, label=y, rival=q, x=x, wall=wall) for r in (2000, 2001, 2003) for r, c, j, y, q, x, _, wall, _, _ in invented(r, 0, 2) if x is not None]

    def near(self, p, q):
        np.testing.assert_allclose(p, q, rtol=0, atol=1e-9)

    def samples(self):
        for i in range(8):
            for group, cell in (('LS_room50', 'green weak'), ('LS_room25', 'white moderate'), ('LS_wall06', 'cyan moderate'), ('NS', 'clean'), ('NS', 'passer-by'), ('NB', 'ar2_0.97'), ('NB', 'corr_0.7')):
                x, wall, _, _ = red_team(group, cell, 900+i, None)
                yield x, wall, 1.
            w = self.held[i]
            yield w['x'], w['wall'], .9
            yield w['x'], None, 0.
            yield twin(w, 'face', 'room', 0)[:2]+(1.,)
            yield twin(w, 'copy', 'wall', 3)[:2]+(1.,)
        for kind in ('flat', 'white', 'smooth', 'shared', 'mix50', 'smix30', '36', '60', '90', '120', '186'):
            yield fixture(710001, kind), None, 0.

    def test_second_implementation_agrees_with_the_locked_code(self):
        decisions, seen, lit = Counter(), 0, 0
        for x, wall, valid in self.samples():
            an = self.features.analyze(x, wall, valid)
            rate, z, agree = self.features.evidence(an, self.ranker)
            diag = self.v04.diagnostics(an[0], self.ranker, self.v04.TILT)
            mine = judged(analyse(x), view(wall), self.model)
            row = dict(v04=self.v04.decide(diag, self.v04.GATES)['bpm'], v14=(rate, z, self.features.admissible(an, rate, agree)))
            self.assertEqual((mine['v04'], mine['admitted']), (row['v04'], row['v14'][2]))
            self.assertEqual((mine['v14'], mine['head']), (self.adapter.release(row, self.model), self.adapter.head_only(row, self.model)))
            if mine['amp'] < 1e-4:                                        # constant window: the pick is rounding noise
                self.assertTrue('flat' in mine['misses'] and 'flat' in self.features.failed(diag))
            else:
                seen, lit = seen+1, lit+bool((z[24:] < 0).any())
                self.assertEqual((mine['rate'], mine['misses']), (rate, self.features.failed(diag)))
                np.testing.assert_allclose(mine['z'], z, rtol=1e-6, atol=1e-6)
                self.assertLess(abs(mine['margin']-float(self.adapter.score(z[None], self.model)[0]-self.model['level'])), 1e-3)
                bare = np.concatenate([z[:24], np.zeros(6)])
                self.assertLess(abs(mine['bare']-float(self.adapter.score(bare[None], self.model)[0]-self.model['level'])), 1e-3)
            decisions[mine['v04'] is not None, mine['head'] is not None] += 1
        self.assertGreater(seen, 80)
        self.assertGreater(lit, 25)
        self.assertGreater(len(decisions), 1)
        self.assertEqual((*FACE, *WALL), self.features.NAMES)

    def test_the_first_24_values_and_the_margin_are_those_of_v012(self):
        import importlib.util
        found = {}
        for name in ('features', 'head'):
            spec = importlib.util.spec_from_file_location(f'old_{name}', Path(self.source)/'v12'/f'{name}.py')
            found[name] = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(found[name])
        combo = Combination(dict(fold1=self.model), dict(fold1=self.old))
        for w in self.held[:6]:
            an = found['features'].analyze(w['x'])
            rate, z, agree = found['features'].evidence(an, self.ranker)
            mine = judged(analyse(w['x']), view(w['wall']), self.model)
            self.assertEqual((mine['rate'], mine['admitted']), (rate, found['features'].admissible(an, rate, agree)))
            np.testing.assert_allclose(mine['z'][:24], z, rtol=1e-6, atol=1e-6)
            x = ((z-self.old['mean'])/self.old['scale']).clip(-4, 4).astype('<f4')
            theirs = float(found['head'].score(x[None], self.old)[0]-self.old['level'])
            self.assertAlmostEqual(float(combo.margins([mine['z']], ['fold1'], [mine['c8']], 'none')[0]), theirs, places=3)
            self.assertAlmostEqual(float(combo.penalty([mine['z']], ['fold1'])[0]), mine['bare']-mine['margin'], places=9)

    def test_rebuilt_inputs_equal_the_authors(self):
        import contrast
        import redteam
        for kind in (*PLAIN, *SHARED):
            self.near(fixture(710002, kind), self.adapter.fixture(710002, int(kind) if kind.isdigit() else kind))
        for group in GROUPS:
            if group[:2] == 'LS':
                for i, cell in enumerate(GROUPS[group]):
                    rng, (colour, strength) = redteam.stream(group, cell, i), cell.rsplit(' ', 1)
                    x, wall, bpm = redteam._apply_lamp(*redteam._still_face_and_wall(rng, i % 4 == 3), rng, colour, strength, SHARE[group[3:]])
                    mine = red_team(group, cell, i, None)
                    self.near(mine[0], x), self.near(mine[1], wall)
                    self.assertEqual(mine[3], bpm)
        for i in range(8):
            f, w, bpm = redteam._blood_pulse_still(redteam.stream('NS_blood_pulse', i), i % 4 == 3)
            for cell, wall in (('clean', w), ('passer-by', contrast.passerby_bg(w, redteam.stream('MB_synth', i), avoid_bpm=bpm))):
                mine = red_team('NS', cell, i, None)
                self.near(mine[0], f), self.near(mine[1], wall)
                self.assertEqual(mine[2], bpm)
        for c in FOUR:
            rng = redteam.stream('BL_still', f'{c} moderate', 7)
            f, w = redteam._still_face_and_wall(rng, True)
            x, wall, _ = redteam._apply_lamp(f, w, rng, c, 'moderate', 0.)
            mine = red_team('BL', f'LS_{c} moderate', 7, None)
            self.near(mine[0], x), self.near(mine[1], wall)
        for name, make in (('smix50', lambda r: self.adapter.fixture(1451005, 'smix50')), ('ar2_0.96', lambda r: redteam._ar2_noise(r, .96)), ('corr_0.9', lambda r: redteam._corr_noise(r, .9))):
            mine = red_team('NB', name, 5, None)
            self.near(mine[0], make(redteam.stream('NB', name, 5))), self.near(mine[1], contrast.quiet_wall(redteam.stream('NB_wall', name, 5)))
        self.assertEqual([(len(GROUPS[g])) for g in ('LS_room50', 'LP_room25', 'LS_wall06', 'LP_wall12', 'BL', 'NB')], [14, 14, 14, 10, 5, 10])

    def test_rebuilt_inputs_on_recordings_equal_the_authors(self):
        import contrast
        import redteam
        for i, w in enumerate(self.held[:8]):
            key = w['rank'], w['codec'], w['window']
            for group in ('LP_room50', 'LP_wall06'):
                for cell in GROUPS[group][i::4]:
                    colour, strength = cell.rsplit(' ', 1)
                    x, wall, bpm = redteam._apply_lamp(w['x'], w['wall'], redteam.stream(group, cell, *key), colour, strength, SHARE[group[3:]], avoid=w['label'])
                    mine = red_team(group, cell, i, self.held)
                    self.near(mine[0], x), self.near(mine[1], wall)
                    self.assertEqual(mine[2:], (w['label'], bpm))
            mine = red_team('MB', '2', i, self.held)
            self.near(mine[1], contrast.passerby_bg(w['wall'], redteam.stream('MB_real', 2, *key), avoid_bpm=w['label']))
            x, wall, _ = redteam._apply_lamp(w['x'], w['wall'], redteam.stream('BL_real', *key), 'green', 'moderate', 0., avoid=w['label'])
            mine = red_team('BL', 'LP_green_moderate_unlit', i, self.held)
            self.near(mine[0], x), self.near(mine[1], wall)
            mine = red_team('NB', 'shuffled_fit_unseen', i, self.held)
            self.near(mine[0], contrast.shuffled(w['x'], redteam.stream('NB_shuf_face', *key))), self.near(mine[1], contrast.shuffled_bg(w['wall'], redteam.stream('NB_shuf_bg', *key)))

    def test_rebuilt_twins_equal_the_authors(self):
        colours = Counter()
        for w in self.held:
            key = w['rank'], CODECS.index(w['codec']), w['window']
            for d in range(8):
                for mode in ('room', 'wall'):
                    for what, job in (('face', ('lamp_real', (w['x'], w['wall'], mode, w['label']), (*key, d))), ('copy', ('lamp_shuf', (w['x'], w['wall'], mode), (*key, d)))):
                        x, wall, lamp, share = twin(w, what, mode, d)
                        theirs = self.adapter.build(job)
                        self.near(x, theirs[0]), self.near(wall, theirs[1])
                        colours[tuple(lamp.colour)] += 1
                        self.assertTrue((.25 <= share <= 1) if mode == 'room' else (.06 <= share <= .25))
        self.assertGreater(len(colours), 60)
        for seed in range(9000000, 9000030):
            x, wall, _, share = twin_still(seed)
            theirs = self.adapter.build(('synth_lamp', seed, None))
            self.near(x, theirs[0]), self.near(wall, theirs[1])
            self.assertEqual(share >= .25, bool(seed % 3))

    def test_threshold_rule_and_auc_free_statistics(self):
        rng = np.random.default_rng(4)
        for n in (1, 4, 6, 9, 60, 250, 1100):
            for spread in (.5, 3, 12):
                s = rng.normal(-3, spread, n)
                for share, budget in ((1/3, .05), (1/9, .03), (.6, .02), (.10, .01)):
                    self.assertAlmostEqual(tail(s, share, budget), self.adapter.tail_level(s, share, budget), places=8)
        # 1% of independent walls reach the limit for eight pieces
        z = rng.normal(size=(40000, 8, 2, 2))@[1, 1j]
        c = abs((z[..., 0]*z[..., 1].conj()).sum(1))/np.sqrt((abs(z)**2).sum(1).prod(1))
        self.assertTrue(.008 < (c >= LIMIT8).mean() < .012)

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

    def test_the_skin_rule_is_the_locked_one(self):
        """The rule of section 3 against the text of the extractor, which needs OpenCV and is not imported here."""
        rng, text = np.random.default_rng(6), (Path(self.source)/'v14_blood/bg_extract.py').read_text().split('def _tile_stats')[1]
        rgb = rng.integers(0, 256, (20000, 3)).astype(float)
        space = dict(r=rgb[:, 0], g=rgb[:, 1], b=rgb[:, 2], np=np)
        for line in ('cb = ', 'cr = ', 'is_skin = '):
            found = next(v.strip() for v in text.splitlines() if v.strip().startswith(line))
            exec(found, space)
        np.testing.assert_array_equal(skinlike(rgb), space['is_skin'])
        self.assertTrue(500 < skinlike(rgb).sum() < 19000)

    def test_visible_share_finds_a_planted_light(self):
        """D5 in small: a copy of the face's own swing on a silent wall is noticed, a wall of noise hides it."""
        rng = np.random.default_rng(9)
        x, _, bpm = pulsing(rng, False)
        a, rate = analyse(x), int(round(bpm))
        copy = 1+.5*a['mix']
        self.assertGreater(beside_wall(a, view(120*copy+rng.normal(0, .02, (600, 3))), rate, bpm/60)[1], .95)
        self.assertLess(beside_wall(a, view(120*copy+rng.normal(0, 30, (600, 3))), rate, bpm/60)[1], .8)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('state', 'order', 'leak', 'score', 'judge', 'redteam', 'cells', 'twins', 'cause', 'patch', 'curve', 'v15'):
        p = sub.add_parser(name)
        p.add_argument('held', type=Path)
        if name in ('order', 'score', 'judge', 'cells', 'cause', 'v15'):
            p.add_argument('--repo', type=Path, required=True)
        if name in ('score', 'redteam', 'cells', 'twins', 'cause', 'patch', 'curve', 'v15'):
            p.add_argument('--mine', type=Path, required=True)
        if name == 'order':
            p.add_argument('--push', type=Path, required=True)
            p.add_argument('--queue', type=Path, required=True)
        if name == 'score':
            p.add_argument('--source', type=Path, required=True)
        if name in ('score', 'redteam', 'twins', 'curve'):
            p.add_argument('--workers', type=int, default=2)
        if name == 'redteam':
            p.add_argument('--group', required=True, choices=tuple(GROUPS))
        if name == 'curve':
            p.add_argument('--faces', required=True, choices=('still', 'real'))
        if name == 'v15':
            p.add_argument('--v12', type=Path)
    p = sub.add_parser('swap')
    p.add_argument('--group', type=int, required=True, choices=range(4))
    p.add_argument('--people', type=int, default=4, help='per group')
    p.add_argument('--windows', type=int, default=6, help='per person and encode')
    p.add_argument('--noise', type=int, default=200, help='synthetic rows of each kind')
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--binary', type=Path, required=True)
    sub.add_parser('selftest').add_argument('--source', type=Path, required=True)
    a = parser.parse_args()
    if a.command == 'selftest':
        Selftest.source = a.source
        done = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Selftest))
        raise SystemExit(not done.wasSuccessful())
    print(json.dumps(globals()['cmd_'+a.command](a), indent=1, default=lambda v: v.item()))          # NumPy numbers become plain ones


if __name__ == '__main__':
    main()
