"""Independent audit of the v0.12 release head, as locked in AUDIT_PLAN.md at 55af85d. Prints counts only.

    selftest --source S               tests on invented data
    state    H                        one digest of the held folder, before and after
    order    H --repo R --push LOG    C  chronology, privacy, provenance, checkpoint contents
    leak     H                        L1, L2, L5  fold lists and the gradient certificate of the rankers
    swap     --source S --binary B    L3  the locked training code on invented people, with the data of --group 0 to 3 replaced
    score    H --repo R --mine P      R  all windows and controls through a second implementation, and every published count
    judge    H --repo R               J1, J5  judge export, ledger and entry
    attack   H --group G              red team, one group of cells per call. --source S adds the cross-check
    tables   LOG...                   Markdown tables from the JSON logs
    check    REPORT LOG...            every generated table row has to stand in the report

H is the held trial folder and is only read. S is a clean clone at 2360bab, R this repository, LOG for `order` GitHub's push log. P is a
private file with this audit's own decisions and stays in the scratch folder. The model code below shares nothing with v12/ or pulse/:
Fourier sums are taken directly, bin by bin, and means over explicit indices.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha1, sha256
import io
import json
import math
import multiprocessing
import os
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
LOCK = '2360bab700d32653f52ffe4b2465d8ab124d9c24'
RESULT = '0b5ccb7ad23b6f13fe1d6fb3b7fa5186d5ef005e'
JUDGE = '657ffef4210ce79bab00732a2bb13932f85eac49'
REPORT = '0f0e1556cb7cd702649d8f8c88198301bfa8d5009eb03bf45e7884824687b785'
BINARY = 'f22ca91cae7c68a70603a99d9bdb13c89c4ac45464547b6596ec3e9c9e108bc5'
RANKERS = dict(fold0='b78ff713', fold1='b4b7a9c4', fold2='5bd8f4f6', fold3='4bafae0a', full='bb462c2e')
SHAPES = dict(ranker=(35,), mean=(24,), scale=(24,), w=(24, 12), b=(12,), v=(12, 1), u=(24, 1), c=(1,), level=())
TAU = 2*math.pi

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


# ================================================================ v0.12, written again from section 2 of its README

BLOOD = np.array([.30, .85, .43])/math.sqrt(.30**2+.85**2+.43**2)
GREEN, SIDE = np.array([-1, 2, -1])/math.sqrt(6), np.array([1, 0, -1])/math.sqrt(2)
NAMES = '''hb_3d_cos hb_rgb_inphase hb_chroma_cos hb_orth_snr hb_roi_chroma_cos hb_color_inphase phase_cont_8x2p5 phase_cont_4x5
    amp_persist_4x5 roi_plv_pos roi_plv_hb full_coherence sub_coherence sidelobe_sharp narrowband_conc full_contrast full_regions
    harmonic_2f0_snr harmonic_biphase consensus_height consensus_margin sub_spread sub_contrast full_support'''.split()


def segments(x, count, hz):
    """Windowed complex amplitude at one frequency in `count` equal pieces that do not overlap."""
    n = 600//count
    x = x.reshape(count, n, -1)
    turn = np.exp(-1j*TAU*hz*np.arange(600)/30).reshape(count, n, 1)
    return ((x-x.mean(1, keepdims=True))*hann(n)[:, None]*turn).sum(1)


def unit(z):
    return z/(abs(z)+TINY)


def stand_out(power, rate, reach, gap, width):
    """Log of the peak near the rate over the mean level around it."""
    k = np.arange(max(rate-width, 36), min(rate+width, 215)+1)
    level = power[k[abs(k-rate) >= gap]].mean(0)
    return np.clip(np.log(np.maximum(power[rate-reach:rate+reach+1].max(0), TINY)/np.maximum(level, TINY)), -4, 8)


def analyse(x):
    """The parts of a 20 s window that do not depend on a model."""
    soft = average(x, 5)
    rel = soft/np.maximum(average(soft, 45), 1)-1
    h = hann(600)[:, None]
    mix = rel.mean(1)
    pair = np.stack([mix[:, 1]-mix[:, 0], mix[:, 1]-mix[:, 2]], 1)
    pulse = pos(soft.mean(1))
    return dict(whole=measure(x), parts=[measure(x[60*k:60*k+360]) for k in range(5)],
                colour=fourier((rel-rel.mean(0))*h[..., None]), pair=fourier((pair-pair.mean(0))*h), pulse=pulse,
                regions=np.stack([pos(soft[:, k]) for k in range(3)], 1), green=rel@GREEN,
                quarters=[spectrum(pulse[150*k:150*k+150]) for k in range(4)])


def evidence(a, ranker):
    """Proposed rate, 24 values and whether the window is admitted to the head."""
    m, parts = a['whole'], a['parts']
    table = np.stack([(p['table']@ranker)*TILT for p in parts])
    line = np.sort(table, 0)[1:4].mean(0)
    k = int(line.argmax())
    rate = 42+k
    away = np.sort(abs(BAND[table.argmax(1)]-rate))
    pooled, tight = m['pooled'], slice(rate-2, rate+3)
    power = lambda z: float((abs(z)**2).sum())

    by_region = a['colour'][tight]                                      # 5 bins x 3 regions x 3 colours
    mean = by_region.mean(1)
    green, side = power(mean@GREEN), power(mean@SIDE)
    share = [(power(by_region[:, r]@GREEN), power(by_region[:, r]@SIDE)) for r in range(3)]
    together = lambda p, q: float((p.conj()*q).sum().real/(math.sqrt(power(p)*power(q))+TINY))
    d = a['pair'][rate-3:rate+4]
    group1 = [math.sqrt(power(mean@BLOOD)/(power(mean)+TINY)),
              .5*(together(mean[:, 1], mean[:, 0])+together(mean[:, 1], mean[:, 2])),
              math.sqrt(green/(green+side+TINY)),
              min(max(math.log((green+TINY)/(side+TINY)), -4), 6),
              float(np.median([math.sqrt(g/(g+s+TINY)) for g, s in share])),
              float((d[:, 0]*d[:, 1].conj()).sum().real/max(math.sqrt(power(d[:, 0])*power(d[:, 1])), TINY))]

    top = rate-2+int(pooled[tight].argmax())
    y = np.log(pooled[top-1:top+2]+TINY)
    bend = y[0]-2*y[1]+y[2]
    hz = (top+min(max(.5*(y[0]-y[2])/bend, -.5), .5) if bend < -1e-9 else top)/60

    def steady(count):
        z = segments(a['pulse'], count, hz)[:, 0]
        return float(abs(unit(z[1:]*z[:-1].conj()).mean()))

    def agree(traces):
        z = segments(traces, 5, hz)
        return float(np.mean([unit(z[:, i]*z[:, j].conj()).real.mean() for i, j in ((0, 1), (0, 2), (1, 2))]))
    second_lowest = lambda values: float(np.sort(values)[1])
    group2 = [steady(8), steady(4), second_lowest([q[max(rate-4, 42):min(rate+5, 181)].sum() for q in a['quarters']]),
              agree(a['regions']), agree(a['green']), float(m['phase'][tight].max()),
              second_lowest([p['phase'][rate-4:rate+5].max() for p in parts])]

    main = float(pooled[tight].max())
    beside = [b for b in range(rate-18, rate-5) if b >= 36]+[b for b in range(rate+6, rate+19) if b < 215]
    twice = 2*rate
    around = np.arange(max(twice-35, 80), min(twice+35, 400)+1)
    peak2, level2 = float(pooled[twice-4:twice+5].max()), float(pooled[around[abs(around-twice) >= 10]].mean())
    one, two = segments(a['pulse'], 4, hz)[:, 0], segments(a['pulse'], 4, 2*hz)[:, 0]
    group3 = [min(max(math.log((main+TINY)/(float(pooled[beside].max())+TINY)), -2), 6),
              float(pooled[rate-3:rate+4].sum()/(pooled[max(36, rate-20):min(215, rate+21)].sum()+TINY)),
              float(stand_out(pooled, rate, 3, 12, 40)),
              float(np.median(stand_out(m['full'][:, 1:7], rate, 3, 12, 40))),
              min(max(math.log((peak2+TINY)/(level2+TINY)), 0), 4),
              float(abs(unit(two*one.conj()**2).mean()))*min(1, math.sqrt(peak2/(.02*main+TINY)))]
    group4 = [float(line[k]), float(line[k]-line[abs(BAND-rate) > 10].max()), -float(away[:4].mean())/5,
              second_lowest([stand_out(p['pooled'], rate, 4, 15, 45) for p in parts]), float(m['support'][tight].sum())]

    low, high = pooled[30:211].argmax()+30, pooled[30:211].max()
    admitted = bool(m['amp'] >= 1e-4 and m['floor'] >= .005 and m['lag'] >= .3 and (42 <= low <= 180 or high < .12)
                    and 55 <= rate <= 165 and (rate >= 63 or pooled[rate-3:rate+4].sum() >= .35)
                    and (away <= 5).sum() >= 4)
    return rate, np.array(group1+group2+group3+group4), admitted


def margin(z, model):
    """Head score minus its fold threshold. A release needs zero or more."""
    w, b, v, u, c = (model[k].astype(float) for k in 'wbvuc')
    x = np.clip((z-model['mean'])/model['scale'], -4, 4)
    return float(np.minimum(x@w**2+b, 0)@v[:, 0]**2+x@u[:, 0]**2+c[0]-model['level'])


def judge_window(x, model):
    a = analyse(x)
    v04, misses = read_v04(a['whole'], model['ranker'])
    rate, z, admitted = evidence(a, model['ranker'])
    m = margin(z, model)
    head = rate if admitted and m >= 0 else None
    return dict(v04=v04, v12=head if v04 is None else v04, head=head, rate=rate, admitted=admitted, margin=m,
                misses=misses, common=a['whole']['common'], amp=a['whole']['amp'])


_models = {}


def _share(stored):
    _models.update(stored)


def _one(task):
    return judge_window(task[0], _models[task[1]])


def judge_all(tasks, stored):
    """judge_window for (window, model name) pairs, in order, on two cores."""
    with multiprocessing.get_context('spawn').Pool(2, _share, (stored,)) as pool:
        yield from pool.imap(_one, tasks, 8)


# ================================================================ inputs

def lerp(at, xs, ys):
    k = np.clip(np.searchsorted(xs, at, 'right')-1, 0, len(xs)-2)
    f = np.clip((at-xs[k])/(xs[k+1]-xs[k]), 0, 1).reshape((-1,)+(1,)*(ys.ndim-1))
    return ys[k]*(1-f)+ys[k+1]*f


def jumpy(x):
    return percentile(abs(np.diff(average(x.mean(1), 7), axis=0)).ravel(), 95) > 3


def regular(times, colours, flags):
    """20 s of region colours at 30 Hz, or None. `flags` collects the reasons."""
    good = np.isfinite(colours).all((1, 2))
    if good.sum() < .85*len(times):
        flags.add('face')
    if np.diff(np.concatenate([[0], times[good], [20]])).max() > .55:
        flags.add('gap')
    if flags:
        return None
    x = lerp(np.arange(600)/30, times[good], colours[good])
    if jumpy(x):
        flags.add('color_jump')
        return None
    return x


def contact_rate(ppg, j):
    x = lerp(np.arange(600)/30+20*j, np.arange(len(ppg))/29.9, ppg)
    return int(42+(abs(fourier((x-x.mean())*hann(600)))**2)[42:181].argmax())


def recordings(cache):
    """The 672 scheduled FIT windows. Private: rows leave this process only as counts."""
    times = np.arange(598)/29.9
    for rank in FIT:
        ppg = np.load(cache/f'{rank}.npy', allow_pickle=False)
        for codec in CODECS:
            with np.load(cache/f'patch-{rank}-{codec}.npz', allow_pickle=False) as f:
                for j in range(8):
                    flags = set(f[f'arr_{2*j+1}'].tolist())
                    x = regular(times, f[f'arr_{2*j}'][:, :3], flags)
                    yield dict(rank=rank, codec=codec, window=j, label=contact_rate(ppg, j), flags=sorted(flags), x=x)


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
        wave = np.sin(TAU*int(kind)/60*np.arange(600)/30+rng.uniform(0, TAU))
        return x+wave[:, None, None]*[.12, .55, .08]+.25*e
    part = {'shared': .8, 'mix30': .3, 'mix50': .5, 'mix60': .6, **SHARED}.get(kind, 0)
    return x+.25*(part*e[:, :1]+(1-part)*e)


def shuffled(x, rng):
    """Fast colour changes cut into blocks of 8 to 20 samples and put back in random order."""
    slow = average(x, 45)
    ends = rng.integers(8, 21, 80).cumsum()
    ends = [0, *ends[ends < 600].tolist(), 600]
    blocks = [list(range(a, b)) for a, b in zip(ends, ends[1:])]
    return slow+(x-slow)[[i for k in rng.permutation(len(blocks)) for i in blocks[k]]]


# ---------------------------------------------------------------- red team

COLOURS = dict(white=(1, 1, 1), warm=(1.3, 1, .7), cool=(.7, 1, 1.3), green=(.7, 1.3, .7), magenta=(1.3, .7, 1.3))
STRENGTH = dict(weak=(.001, .01), moderate=(.01, .03))
LAMPS = [f'{c} {s}' for c in COLOURS for s in STRENGTH]
ROOMS = ((255, 167, 87), (255, 180, 107), (255, 209, 163), (255, 228, 206), (255, 249, 253))    # 2700 to 6500 K


def stream(*key):
    return np.random.default_rng(int.from_bytes(sha256(('v12-audit:'+':'.join(map(str, key))).encode()).digest()[:8], 'little'))


def wave(rng, bpm, rms=False):
    t = np.arange(600)/30
    turn = TAU*bpm/60*t+rng.uniform(0, TAU)
    w = np.sin(turn)+rng.uniform(0, .3)*np.sin(2*turn+rng.uniform(0, TAU))
    w = w-w.mean()
    return w/(w.std() if rms else abs(w).max())


def lamp(rng, colour, strength, avoid=None):
    """Factor of a pulsing light on 3 regions x 3 colours, and its rate."""
    bpm = rng.uniform(60, 150)
    while avoid is not None and min(abs(bpm-k*avoid) for k in (.5, 1, 2)) < 20:
        bpm = rng.uniform(60, 150)
    size = math.exp(rng.uniform(math.log(strength[0]), math.log(strength[1])))
    return 1+size*wave(rng, bpm)[:, None, None]*rng.uniform(.6, 1, (3, 1))*np.array(colour), bpm, size


def still(rng, dark):
    """A face without a pulse: skin colour, slow drift, and the size of the camera noise. Recipe of b6e6284."""
    def slow():
        w = sum(a*np.sin(TAU*rng.uniform(.05, .30)*np.arange(600)/30+rng.uniform(0, TAU)) for a in (.65, .35))
        return w/w.std()
    r = rng.uniform(58, 96) if dark else rng.uniform(135, 200)
    g = r*(rng.uniform(.66, .78) if dark else rng.uniform(.68, .80))
    b = g*(rng.uniform(.70, .85) if dark else rng.uniform(.72, .86))
    shared = 1+rng.uniform(.003, .012)*slow()
    own = np.stack([rng.uniform(.001, .004)*slow() for _ in range(3)], 1)
    return np.array([r, g, b])*rng.uniform(.93, 1.07, (3, 1))*(shared[:, None]+own)[..., None], rng.uniform(.10, .25)


def film(rng, level, sigma):
    return np.clip(level+rng.normal(0, sigma, (600, 3, 3)), 1, 254)


def screen(rng):
    """Relative change per colour when a screen in a lit room pulses between two random colours. Recipe S3 of 382ef87."""
    lin = lambda c: np.where(c <= .04045, c/12.92, ((c+.055)/1.055)**2.4)
    camera = np.array([[.85, .10, .05], [.10, .80, .10], [.05, .10, .85]])
    room, share = camera@lin(np.array(ROOMS[rng.integers(5)])/255), rng.uniform(.05, .5)
    a, b = lin(rng.random(3)), lin(rng.random(3))
    rel = camera@(a-b)/(room+share*camera@((a+b)/2))
    return rel/abs(rel).max()


def related(rng, rho, make):
    """Three regions x three colours of noise. Every pair of regions correlates by rho, colours are independent."""
    return math.sqrt(rho)*make(rng.normal(size=(1000, 1, 3)))+math.sqrt(1-rho)*make(rng.normal(size=(1000, 3, 3)))


def boxed(width):
    return lambda e: average(e, width)[200:800]*math.sqrt(width)


def gaussian(e):
    k = np.exp(-.5*(np.arange(-12, 13)/3)**2)
    return sum(c*e[188+i:788+i] for i, c in enumerate(k))/math.sqrt((k**2).sum())


def resonant(radius, bpm):
    def make(e):
        y, a, b = np.zeros_like(e), 2*radius*math.cos(TAU*bpm/1800), -radius**2
        for t in range(2, len(e)):
            y[t] = a*y[t-1]+b*y[t-2]+e[t]
        y = y[400:]
        return (y-y.mean(0))/y.std(0)
    return make


def narrow(rng, radius):
    n = related(rng, rng.uniform(.2, .8), resonant(radius, rng.uniform(60, 150)))
    return SKIN+.25*n+rng.normal(0, rng.uniform(.02, .10), (600, 3, 3))


CELLS = {
    'LS': (300, ['no lamp', *LAMPS]), 'LR': (518, LAMPS), 'LP': (518, LAMPS),
    'NR': (300, ['0.5', '0.7', '0.9']), 'NM': (300, ['0.7', '0.8', '0.9']), 'NA': (300, ['0.96', '0.97', '0.98']),
    'seeds': (0, ['smix30', 'smix50', 'smix60', 'shuffle 1', 'shuffle 2', 'shuffle 3', 'shuffle 4']),
    'tilt': (100, [f'{t}% {s}' for s in STRENGTH for t in (5, 10, 15, 20, 25)]),
    'screen': (300, ['random colours weak']), 'twins': (300, ['blood', 'green', 'magenta', 'white']),
    'noise': (0, ['5 frames', '7 frames', '13 frames', '17 frames', 'Gaussian', 'AR(2) 0.99', 'shared between colours'])}
GATED = ('LS', 'LR', 'LP', 'NR', 'NM', 'NA')


def synthetic(group, cell, i):
    """One window without a pulse, and the rate of its lamp if there is one."""
    rng = stream(group, cell, i)
    if group in ('LS', 'tilt', 'screen'):
        level, sigma = still(rng, i % 4 == 3)
        if cell == 'no lamp':
            return film(rng, level, sigma), None, None
        name, strength = cell.rsplit(' ', 1)
        t = int(name[:-1])/100 if group == 'tilt' else 0
        colour = (1-t, 1+t, 1-t) if group == 'tilt' else screen(rng) if group == 'screen' else COLOURS[name]
        lit, bpm, size = lamp(rng, colour, STRENGTH[strength])
        return film(rng, level*lit, sigma), bpm, size
    if group == 'twins':                                                   # one face, wave and noise for all four colours
        rng = stream(group, i)
        level, sigma = still(rng, i % 4 == 3)
        bpm = rng.uniform(60, 150)
        colour = np.array(dict(COLOURS, blood=(.33, .77, .53))[cell], float)
        return film(rng, level*(1+.003*wave(rng, bpm, rms=True)[:, None, None]*colour/colour.mean()), sigma), bpm, .003
    if group == 'NR':
        return SKIN+.25*related(rng, float(cell), boxed(9)), None, None
    if group == 'NM':
        e, part = nine(rng.normal(size=(600, 3, 3))), float(cell)
        return SKIN+.25*(part*e[:, :1]+(1-part)*e), None, None
    if group == 'NA':
        return narrow(rng, float(cell)), None, None
    if cell.startswith('AR'):
        return narrow(rng, .99), None, None
    if cell == 'shared between colours':
        grey = related(rng, .5, boxed(9)).mean(2, keepdims=True)*math.sqrt(3)
        return SKIN+.25*(math.sqrt(.9)*grey+math.sqrt(.1)*related(rng, .5, boxed(9))), None, None
    return SKIN+.25*related(rng, .5, gaussian if cell == 'Gaussian' else boxed(int(cell.split()[0]))), None, None


def attack_inputs(group, cell, held):
    """(window, model name, contact rate or None, lamp rate, lamp size) for each trial of a cell."""
    if group in ('LR', 'LP') or cell.startswith('shuffle'):
        for i, w in enumerate(held):
            key = [3332+int(cell[-1]) if group == 'seeds' else 3333, w['rank'], CODECS.index(w['codec']), w['window']]
            x, truth = (w['x'], w['label']) if group == 'LP' else (shuffled(w['x'], np.random.default_rng(key)), None)
            bpm = size = None
            if group != 'seeds':
                name, strength = cell.rsplit(' ', 1)
                lit, bpm, size = lamp(stream(group, cell, i), COLOURS[name], STRENGTH[strength], truth)
                x = np.clip(x*lit, 1, 254)
            yield x, f'fold{w["rank"] % 4}', truth, bpm, size
    elif group == 'seeds':
        for seed in range(2230000, 2231000):
            yield fixture(seed, cell), 'full', None, None, None
    else:
        count = CELLS[group][0] or (300 if cell.startswith(('AR', 'shared')) else 200)
        for i in range(count):
            x, bpm, size = synthetic(group, cell, i)
            yield x, 'full', None, bpm, size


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


def models(held):
    return {name: checkpoint(held/'root/.private/trial/checkpoints'/f'{name}.npz')[0] for name in MODELS}


def load(path):
    text = Path(path).read_text()
    return json.loads(text if text[:1] in '{[' else text[text.index('{'):])           # run.json opens with progress lines


def leaves(value, path=()):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from leaves(v, path+(k,))
    elif isinstance(value, list):
        for k, v in enumerate(value):
            yield from leaves(v, path+(k,))
    else:
        yield path, value


# ================================================================ commands

def git(repo, *words):
    return subprocess.run(['git', '-C', str(repo), *words], capture_output=True, check=True).stdout


def published(repo, name, rev=RESULT):
    return git(repo, 'show', f'{rev}:{name}')


def born(path):
    return path.stat().st_birthtime


ROW_KEYS = {'participant', 'rank', 'ranks', 'label', 'window', 'rate', 'margin', 'weights', 'ranker'}


def carries_rows(name, body):
    """True for a tracked file that could hold private rows, participant IDs, weights or a recording."""
    if b'\0' in body or len(body) > 60000 or Path(name).suffix in ('.npz', '.npy', '.safetensors', '.bin', '.avi', '.mp4'):
        return True
    if not name.endswith('.json'):
        return False
    found = list(leaves(json.loads(body)))
    listed = lambda path, v: isinstance(path[-1], int) and type(v) in (int, float)          # a list of numbers
    return any(set(map(str, path)) & ROW_KEYS or listed(path, v) for path, v in found)


def cmd_order(a):
    """C1 to C7."""
    text = lambda *words: git(a.repo, *words).decode().strip()
    trial, out = a.held/'root/.private/trial', {}
    locked = [re.search(r'^## 1\. .*?(?=^## 5\. )', published(a.repo, 'v12/README.md', rev).decode(), re.S | re.M)[0]
              for rev in (LOCK, RESULT)]
    changed = text('diff', '--name-status', LOCK, RESULT).split('\n')
    tree = lambda rev, *names: [text('rev-parse', f'{rev}:{n}') for n in names]
    out['C1'] = dict(
        lock_is_parent_of_results=text('rev-parse', f'{RESULT}^') == LOCK, changed=changed, sections_1_to_4_equal=locked[0] == locked[1],
        only_readme_and_evidence=all(c == 'M\tv12/README.md' or c.startswith('A\tv12/evidence/') for c in changed),
        v04_code_equals_judge=tree(LOCK, 'pulse') == tree(RESULT, 'pulse') == tree(JUDGE, 'pulse'))

    log = [e for e in load(a.push) if e['ref'] == 'refs/heads/qxlsz/v12-blood']
    when = {e['after']: datetime.strptime(e['timestamp'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).timestamp() for e in log}
    minutes = lambda t: round((t-when[LOCK])/60, 1)
    cache, fits = list((a.held/'fit-cache').iterdir()), list((trial/'checkpoints').iterdir())
    made = [p for p in (a.held/'root').rglob('*') if p.is_file()
            and ('.private' in p.parts or p.name in ('run.json', 'recheck.json', 'after.json', 'v0.12.json'))]
    out['C2'] = dict(
        results_pushed_after_lock=when[LOCK] < when[RESULT], pushes=dict(Counter(e['activity_type'] for e in log)),
        trial_files=len(made), trial_files_older_than_lock=sum(min(born(p), p.stat().st_mtime) < when[LOCK] for p in made),
        checkpoints_before_scores=max(p.stat().st_mtime for p in fits) < born(trial/'pairs.json'),
        minutes_after_lock=dict(binary=minutes((a.held/'v12').stat().st_mtime), first_cache_file=minutes(min(map(born, cache))),
                                last_cache_file=minutes(max(map(born, cache))), first_checkpoint=minutes(min(map(born, fits))),
                                last_checkpoint=minutes(max(map(born, fits))), scores=minutes(born(trial/'pairs.json')),
                                results=minutes(when[RESULT])))

    freeze, run = load(trial/'freeze.json'), load(a.held/'root/run.json')
    line = (a.held/'root/ratchet/ledger.jsonl').read_bytes().splitlines()[-1]
    cited = [freeze['commit'], load(trial/'pairs.json')['freeze']['commit'], json.loads(line)['trial']['commit'],
             load(a.held/'root/ratchet/trials/v0.12.json')['commit']]
    out['C3'] = dict(
        all_cite_the_lock=set(cited) == {LOCK}, run=run['run'], verdict=run['verdict'],
        published_equals_held=dict(
            report=published(a.repo, 'v12/evidence/v0.12.json') == (a.held/'root/ratchet/evidence/v0.12.json').read_bytes(),
            trial=published(a.repo, 'v12/evidence/trial.json') == (a.held/'root/ratchet/trials/v0.12.json').read_bytes(),
            entry=published(a.repo, 'v12/evidence/ledger-entry.json') == line+b'\n'))

    tracked = text('diff', '--name-only', f'{LOCK}^', RESULT).split('\n')
    out['C4'] = dict(identities=sorted({text('show', '-s', '--format=%an <%ae> | %cn <%ce>', c) for c in (LOCK, RESULT)}),
                     tracked_files=len(tracked), with_rows_ids_weights_or_video=[t for t in tracked if carries_rows(t, published(a.repo, t))])
    listed = set().union(*(f['fit_participants'] for f in freeze['folds'].values()))
    expected = {f'{r}.npy' for r in FIT} | {f'patch-{r}-{c}.npz' for r in FIT for c in CODECS}
    out['C5'] = dict(cache_files=len(cache), exactly_the_28={p.name for p in cache} == expected, listed_outside_fit=len(listed-set(FIT)),
                     videos=sum(p.suffix.lower() in ('.avi', '.mp4', '.mov', '.webm', '.part') for p in a.held.rglob('*')))
    out['C6'] = dict(binary_as_pinned=digest(a.held/'v12') == BINARY, pinned_at_lock=BINARY in published(a.repo, 'v12/adapter.py', LOCK).decode())
    folds = load(a.held/'root/ratchet/evidence/v0.12.json')['freeze']['folds']
    same = lambda n: digest(trial/'checkpoints'/f'{n}.npz') == freeze['folds'][n]['checkpoint_sha256'] == folds[n]['checkpoint_sha256']
    out['C7'] = dict(with_problems={n: p for n in MODELS if (p := checkpoint(trial/'checkpoints'/f'{n}.npz')[1])},
                     numbers_each=sum(int(np.prod(s)) for s in SHAPES.values()), digests=all(map(same, MODELS)))
    return out


def cmd_state(a):
    """One digest over names, sizes, times and contents of the held folder."""
    rows = [f'{p.relative_to(a.held)} {p.stat().st_size} {p.stat().st_mtime_ns} {digest(p)}' for p in sorted(a.held.rglob('*')) if p.is_file()]
    return dict(files=len(rows), state=sha256('\n'.join(rows).encode()).hexdigest())


# ---------------------------------------------------------------- leakage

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
    trial = a.held/'root/.private/trial'
    freeze, detail, stored = load(trial/'freeze.json')['folds'], load(trial/'detail.json'), models(a.held)
    lists, own = {n: set(freeze[n]['fit_participants']) for n in MODELS}, lambda w: f'fold{w["participant"] % 4}'
    out = dict(L1=dict(
        lists_exact=all(lists[n] == {r for r in FIT if n == 'full' or r % 4 != int(n[-1])} for n in MODELS),
        people={n: len(lists[n]) for n in MODELS}, windows=len(detail['windows']), shuffled=len(detail['paired']),
        scored_by_another_fold=sum(w['fold'] != own(w) for w in detail['windows']),
        scored_by_a_model_that_lists_them=sum(w['participant'] in lists[w['fold']] for w in detail['windows'])))
    sums = gradients(recordings(a.held/'fit-cache'))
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
    """The locked v0.12 modules from a clean clone. Used only for the swap test and the cross-check."""
    for name in ('av', 'cv2'):                                            # no video is ever opened here
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules['cv2'].setNumThreads = lambda n: None
    sys.path[:0] = [str(Path(source)/d) for d in ('v12', 'pulse', 'v07')]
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
            level, sigma = still(rng, rank % 4 == 3)
            bpm, blood = rng.uniform(58, 150), np.array([.33, .77, .53])*rng.uniform(.85, 1.15, 3)
            size = math.exp(rng.uniform(math.log(.001), math.log(.012)))
            lit = 1+size*wave(rng, bpm)[:, None, None]*blood*rng.uniform(.6, 1.2, (3, 1))
            other, _, _ = lamp(rng, rng.uniform(.5, 1.5, 3), (.0005, .006))
            x = film(rng, level*lit*other, sigma*rng.uniform(1, 4))
            rows.append((rank, c, j, int(round(bpm+rng.normal(0, 1))), float(rng.random()*.7), None if rng.random() < .1 else x, []))
    return rows


def cmd_swap(a):
    """L3. Replace all data of one group of invented people. The fold model that holds them out must not move by a bit."""
    adapter, _, _ = author(a.source)
    if digest(a.binary) != BINARY:
        raise SystemExit('Not the pinned trainer')
    known = {}

    def measured(tasks):
        """The author's `measure`, once per window and ranker. NumPy repeats itself only to the 16th digit, which could pass for a leak."""
        for job, rankers in tasks:
            kind, value, key = job
            name = kind, value if isinstance(value, int) else sha256(value.tobytes()).digest(), key
            new = [w for w in rankers if (name, w.tobytes()) not in known]
            for w, row in zip(new, adapter.measure((job, new)) if new else ()):
                known[name, w.tobytes()] = row
            yield [known[name, w.tobytes()] for w in rankers]
    adapter.measured = measured
    adapter.SMOOTH = range(1200000, 1200000+a.smooth)
    ranks = range(1000, 1000+4*a.people)

    def fit(replaced=None):
        rows = [row for r in ranks for row in invented(r, int(r % 4 == replaced), a.windows)]
        weights = adapter.rankers(rows)
        tables = adapter.table(rows, weights)
        made = {n: dict(adapter.fit_release(tables[n], a.binary)[0], ranker=weights[frozenset(adapter.outer(n))]) for n in MODELS}
        return {n: b''.join(np.asarray(m[k]).tobytes() for k in SHAPES) for n, m in made.items()}, tables
    base, tables = fit()
    moved, after = fit(a.group)
    own, other = f'fold{a.group}', f'fold{(a.group+1) % 4}'
    # In another fold this group is one of the calibration groups. Do the rows that train its calibration head change with it?
    rest = [t[other]['z'][(t[other]['part'] != a.group) & (t[other]['kind'] == 'pulse')] for t in (tables, after)]
    return {own: dict(invented_people=len(ranks), windows=len(ranks)*3*a.windows, smooth_noise=a.smooth, own_fold_unchanged=moved[own] == base[own],
                      other_models_changed=sum(moved[n] != base[n] for n in MODELS if n != own), inner_training_rows_changed=not np.array_equal(*rest),
                      rows=len(tables[own]['label']), right=int((tables[own]['label'] == 1).sum()))}


# ---------------------------------------------------------------- counting

POSITIVE = ('60', '90', '120')
PLAIN = ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60', '36', '39', '186', *POSITIVE)
SPATIAL = 'spatial_correlation'


def distance(r, key='v12'):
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


def recount(rows, suites, fits):
    """results.json of the trial, counted again from this audit's own decisions."""
    per = {**{c: [r for r in rows if r['codec'] == c] for c in CODECS}, 'all': rows}
    released = [r for r in rows if r['v04'] is None and r['v12'] is not None]
    out = dict(windows={c: {k: tally(v, k) for k in ('v04', 'v12', 'head_only')} for c, v in per.items()}, moves={}, sources={}, noise={})
    for c, v in per.items():
        new = [r for r in released if c in ('all', r['codec'])]
        sides = Counter(side(distance(r)) for r in new)
        out['moves'][c] = dict(released=len(new), within5=sides['within5'], mid=sides['6to10'], over10=sides['over10'],
                               participants=len({r['participant'] for r in new}), changed_or_lost=sum(r['v04'] not in (None, r['v12']) for r in v))
    for r in released:
        name = ('only the spatial gate' if r['misses'] == [SPATIAL] else 'spatial and other gates' if SPATIAL in r['misses'] else 'other gates')
        cell = out['sources'].setdefault(name, dict(released=0, within5=0, over10=0))
        cell['released'] += 1
        if side(distance(r)) in cell:
            cell[side(distance(r))] += 1

    for name, source, kinds, shown in (('controls', 'controls', PLAIN, PLAIN), ('fresh', 'fresh', PLAIN, (*PLAIN, *SHARED)), ('hard', 'fresh', SHARED, SHARED),
                                       ('hard_v11', 'hard_v11', SHARED, SHARED), ('paired', 'paired', ['shuffled'], ['shuffled'])):
        out['noise'][name] = {}
        for key in ('v04', 'v12', 'head_only'):
            cell = dict(kinds=noise_counts(suites[source], key, shown)[0], negatives=noise_counts(suites[source], key, kinds)[1])
            if name in ('controls', 'fresh'):
                cell['positives_exact'] = sum(cell['kinds'][k]['exact'] for k in POSITIVE)
            out['noise'][name][key] = cell
    original = {(r['participant'], r['window']): r['v12'] for r in per['avi']}
    twin = Counter()
    for r in released:
        if r['codec'] != 'avi':
            o = original[r['participant'], r['window']]
            twin['no original reading' if o is None else 'agrees' if abs(o-r['v12']) <= 5 else 'differs'] += 1
    out['compressed_releases_against_original'] = dict(twin)

    withheld = [r for r in rows if r['usable'] and r['v04'] is None]
    steps = dict(withheld=lambda r: True, admitted=lambda r: r['admitted'], released=lambda r: r['v12'] is not None)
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

    w, n = out['windows'], out['noise']
    accepted = lambda s, key: n[s][key]['negatives']['accepted']
    quiet = lambda s: accepted(s, 'v12') <= accepted(s, 'v04') and accepted(s, 'head_only') == 0
    tracked = [[w[c]['v04'][k] for k in ('attempts', 'accepted', 'within5', 'over10')] for c in CODECS]
    out['gates'] = {
        'baseline reproduced': tracked == [[224, 101, 95, 1], [224, 53, 49, 3], [224, 4, 1, 2]],
        '1 more within 5': w['all']['v12']['within5'] > 145,
        '2 no loss on any encode': all(w[c]['v12'][k] >= w[c]['v04'][k] for c in CODECS for k in ('accepted', 'within5')),
        '3 no more over 10': w['all']['v12']['over10'] <= 6 and all(w[c]['v12']['over10'] <= w[c]['v04']['over10'] for c in CODECS),
        '4 locked noise': quiet('controls'), '4 fresh noise': quiet('fresh'), '4 hard noise': quiet('hard'),
        '4 hard_v11 noise': quiet('hard_v11'), '4 paired noise': quiet('paired'),
        'positives exact': all(n[s]['v12']['positives_exact'] == 300 for s in ('controls', 'fresh')),
        'anchor kept': out['moves']['all']['changed_or_lost'] == 0}
    out['verdict'] = 'provisional candidate for independent audit' if all(out['gates'].values()) else 'rejected'
    left = [r for r in right if r['margin'] > mw.max() and r['v12'] is None]
    above = [r for r in left if r['margin']+fits[r['fold']]['level'] >= fits[r['fold']]['pool_levels']['real']]
    out['extra'] = dict(above_every_wrong_not_released=len(left), of_these_above_the_level_of_wrong_fit_picks=len(above))
    return out


def differences(mine, theirs):
    """Number of values in a nested record, and the places where two records differ."""
    p, q = dict(leaves(mine)), dict(leaves(theirs))
    return len(p), sorted('/'.join(map(str, k)) for k in set(p) | set(q) if p.get(k, '?') != q.get(k, '?'))


def readme_rows(o, old):
    """The result tables in section 5 of the README, as they must read if my counts are right."""
    cell = lambda c: f'{c["accepted"]} / {c["within5"]} / {c["over10"]}'
    rows = []
    for name, c in (('Original', 'avi'), ('CRF 28', '28'), ('CRF 43', '43'), ('**All**', 'all')):
        w, bold = o['windows'][c], (lambda t: f'**{t}**') if c == 'all' else str
        p, q = w['v04']['participants'], w['v12']['participants']
        rate = ' → '.join(f'{100*w[k]["accepted"]/w[k]["attempts"]:.1f}%' for k in ('v04', 'v12'))
        spread = f'**{p} → {q}**' if c == 'all' else f'{p} → {q}' if p == q else f'{p} → **{q}**'
        rows.append(f'| {name} | {bold(w["v04"]["attempts"])} | {bold(cell(w["v04"]))} | {bold(cell(old["windows"][c]["v11"]))} | **{cell(w["v12"])}** | '
                    f'{bold(cell(w["head_only"]))} | {bold(rate)} | {spread} |')
    for name, suite, note, v11 in (
            ('1. Locked negative controls (seeds `0–99`)', 'controls', '', '0'),
            ('2. Fresh unseen negative controls (seeds `1210000–1210099`)', 'fresh', '¹', '—'),
            ('3. Smoothed partly-shared noise (`smix30/50/60`, fresh `1210000–1210099`)', 'hard', '', '—'),
            ('3b. Smoothed partly-shared noise (`smix30/50/60`, `v0.11` seeds `1110000–1110099`)', 'hard_v11', '', '143'),
            ('4. Shuffled copy of usable FIT attempts (`518` inputs)', 'paired', '', '109')):
        a, b, h = (o['noise'][suite][k]['negatives']['accepted'] for k in ('v04', 'v12', 'head_only'))
        total = f'{o["noise"][suite]["v12"]["negatives"]["total"]:,}'
        rows.append(f'| {name} | {total} | {a}{note} | {v11} | **{b}** (+{b-a}) | **{h} / {total}** |')
    return rows


def spread(rows):
    """How the gain is spread over participants, and which side of the spatial gate the releases come from. Counts only."""
    good = lambda r, k: r[k] is not None and distance(r, k) <= 5
    gain, lost = Counter(), set()
    for r in rows:
        gain[r['participant']] += good(r, 'v12')-good(r, 'v04')
        lost |= {r['participant']} if good(r, 'v04') and not good(r, 'v12') else set()
    top, released = max(gain.values()), [r for r in rows if r['v04'] is None and r['v12'] is not None]
    kept = [r for r in released if r['common'] <= .90]
    return dict(participants=len(gain), gained=sum(v > 0 for v in gain.values()), lost=len(lost), gain=sum(gain.values()), largest_gain_of_one=top,
                gain_without_that_one=sum(gain.values())-top, releases_with_common_above_090=len(released)-len(kept),
                releases_with_common_below_045=sum(r['common'] < .45 for r in released), kept_by_the_repair=len(kept),
                kept_and_within5=sum(good(r, 'v12') for r in kept))


def cmd_score(a):
    """R1 to R4 and the participants."""
    trial = a.held/'root/.private/trial'
    detail, pairs, fits, stored = load(trial/'detail.json'), load(trial/'pairs.json'), load(trial/'fit.json'), models(a.held)
    differ, worst, constant, count = Counter(), Counter(), Counter(), Counter()
    rows, suites = [], dict(controls=[], fresh=[], hard_v11=[], paired=[])
    name = lambda w: (w['participant'], w['codec'], w['window'])
    recorded, copies = {name(w): w for w in detail['windows']}, {name(w): w for w in detail['paired']}
    shared = ('participant', 'window', 'codec', 'label', 'fold', 'usable', 'v04')
    same_file = ([[*(w[k] for k in shared), w['v12']] for w in detail['windows']] == [[*(w[k] for k in shared), w['v07']] for w in pairs['windows']]
                 and [[c['kind'], c['seed'], c['v04'], c['v12']] for c in detail['controls']] == [[c['kind'], c['seed'], c['v04'], c['v07']] for c in pairs['controls']])

    def against(d, where, note, theirs):
        """Compare one decision of mine with the record and keep mine."""
        count[where] += 1
        for k, theirs_name in (('v04', 'v04'), ('v12', 'v12'), ('head', 'head_only'), ('admitted', 'admitted')):
            differ[f'{where}: {k}'] += d[k] != theirs[theirs_name]
        if d['amp'] < 1e-4:                                               # the pick is rounding noise, only 'flat' counts
            constant[where] += 1
            differ[f'{where}: missed gates'] += 'flat' not in d['misses'] or 'flat' not in theirs['misses']
        else:
            differ[f'{where}: missed gates'] += d['misses'] != theirs['misses']
            differ[f'{where}: proposed rate'] += d['rate'] != theirs['rate']
            worst[where] = max(worst[where], abs(d['margin']-theirs['margin']) if d['rate'] == theirs['rate'] else 0)
        return dict(note, head_only=d['head'], **{k: d[k] for k in ('v04', 'v12', 'rate', 'admitted', 'margin', 'misses', 'common')})

    nothing = dict(head_only=None, v04=None, v12=None, rate=None, admitted=False, margin=None, misses=None)
    inputs, notes = [], []
    for w in recordings(a.held/'fit-cache'):
        note = dict(participant=w['rank'], codec=w['codec'], window=w['window'])
        full = dict(note, label=w['label'], fold=f'fold{w["rank"] % 4}', usable=w['x'] is not None, flags=w['flags'])
        theirs = recorded[name(note)]
        for k in ('label', 'fold', 'usable', 'flags'):
            differ[f'windows: {k}'] += full[k] != theirs[k]
        rows.append(full)
        if w['x'] is None:
            count['windows without a face signal'] += 1
            differ['windows: reading without a face signal'] += any(theirs[k] is not None for k in ('v04', 'v12', 'head_only'))
            full.update(nothing)
            continue
        copy = shuffled(w['x'], np.random.default_rng([2222, w['rank'], CODECS.index(w['codec']), w['window']]))
        inputs += [(w['x'], full['fold']), (copy, full['fold'])]
        notes += [('windows', full, theirs), ('shuffled', note, copies[name(note)])]
    for suite, kinds, seeds in (('controls', PLAIN, range(100)), ('fresh', (*PLAIN, *SHARED), range(1210000, 1210100)), ('hard_v11', SHARED, range(1110000, 1110100))):
        theirs = {(c['kind'], c['seed']): c for c in detail[suite]}
        differ[f'{suite}: list of inputs'] += set(theirs) != {(k, s) for k in kinds for s in seeds} or len(theirs) != len(detail[suite])
        inputs += [(fixture(s, k), 'full') for k in kinds for s in seeds]
        notes += [(suite, dict(kind=k, seed=s), theirs[k, s]) for k in kinds for s in seeds]
    for d, (where, note, theirs) in zip(judge_all(inputs, stored), notes):
        mine = against(d, where, note, theirs)
        if where == 'windows':
            note.update(mine)
        else:
            suites['paired' if where == 'shuffled' else where].append(mine)
    a.mine.write_text(json.dumps(dict(windows=rows, suites=suites)))

    mine, theirs = recount(rows, suites, fits), json.loads(published(a.repo, 'v12/evidence/results.json'))
    extra, theirs_fits = mine.pop('extra'), theirs.pop('fits')
    numbers, wrong = differences(mine, theirs)
    fit_numbers, fit_wrong = differences({n: {k: f[k] for k in theirs_fits[n]} for n, f in fits.items()}, theirs_fits)
    tables = readme_rows(mine, json.loads(published(a.repo, 'v11/evidence/results.json')))
    text = published(a.repo, 'v12/README.md').decode()
    negatives = {s: [r for r in v if r.get('kind') not in POSITIVE] for s, v in suites.items()}
    near = lambda x, y: abs(float(x)-float(y)) < 1e-4
    return dict(
        R1_R2=dict(scored=dict(count), constant_windows=dict(constant), differences=sum(differ.values()), compared={k: int(v) for k, v in sorted(differ.items())},
                   largest_margin_difference={k: float(f'{v:.2g}') for k, v in worst.items()}, pairs_file_equals_detail_file=same_file),
        R3=dict(results_json=dict(numbers=numbers, differ=wrong), fits=dict(numbers=fit_numbers, differ=fit_wrong), readme_rows=len(tables),
                readme_rows_missing=[r for r in tables if r not in text], extra=extra,
                threshold_is_the_highest_pool=all(near(f['level'], max(f['pool_levels'].values())) for f in fits.values()),
                threshold_equals_checkpoint=all(near(stored[n]['level'], fits[n]['level']) for n in MODELS)),
        R4=dict(negatives=sum(map(len, negatives.values())), decided_by_the_head=sum(r['admitted'] for v in negatives.values() for r in v),
                by_suite={s: sum(r['admitted'] for r in v) for s, v in negatives.items()},
                closest_margin=round(max(r['margin'] for v in negatives.values() for r in v if r['admitted']), 2)),
        counts=dict(windows=mine['windows'], moves=mine['moves'], noise={s: {k: v['negatives'] for k, v in n.items()} for s, n in mine['noise'].items()}),
        people=spread(rows))


# ---------------------------------------------------------------- red team and judge

def cmd_attack(a):
    """Every window through v0.4, v0.12 and the head alone. With --source, a tenth of them also through the author's code."""
    stored, group, out = models(a.held), a.group, {}
    held = [w for w in recordings(a.held/'fit-cache') if w['x'] is not None] if group in ('LR', 'LP', 'seeds') else []
    other = author(a.source) if a.source else None

    def theirs(x, model):
        adapter, features, v04 = other
        an = features.analyze(x)
        rate, z, agree = features.evidence(an, model['ranker'])
        row = dict(v04=v04.decide(v04.diagnostics(an[0], model['ranker'], v04.TILT), v04.GATES)['bpm'], v12=(rate, z, features.admissible(an, rate, agree)))
        return row['v04'], adapter.release(row, model), adapter.head_only(row, model)
    jobs = [(cell, i, *job) for cell in a.cell or CELLS[group][1] for i, job in enumerate(attack_inputs(group, cell, held))]
    tables = {}
    for d, (cell, i, x, name, truth, bpm, size) in zip(judge_all([(j[2], j[3]) for j in jobs], stored), jobs):
        c, thirds = tables.setdefault(cell, (Counter(), [Counter() for _ in range(3)]))
        if other and i % a.every == 0:
            c.update(cross_checked=1, cross_differ=theirs(x, stored[name]) != (d['v04'], d['v12'], d['head']))
        if jumpy(x):                                                  # the pipeline refuses such windows before any model
            d.update(v04=None, v12=None, head=None, admitted=False)
            c['refused_as_colour_jump'] += 1
        bad = lambda v: v is not None and (truth is None or abs(v-truth) > 10)
        right = lambda v: v is not None and truth is not None and abs(v-truth) <= 5
        added = bad(d['v12']) and not bad(d['v04'])
        seen = dict(windows=1, v04=bad(d['v04']), v12=bad(d['v12']), head=bad(d['head']), added=added)
        c.update(seen, admitted=d['admitted'], added_missed_only_spatial=added and d['misses'] == [SPATIAL], added_after_repair=added and d['common'] <= .90,
                 added_at_the_lamp=added and bpm is not None and abs(d['v12']-bpm) <= 5, right_v04=right(d['v04']), right_v12=right(d['v12']),
                 released=d['v04'] is None and d['v12'] is not None)
        if group == 'LS' and size:
            lo, hi = STRENGTH[cell.rsplit(' ', 1)[1]]
            thirds[min(int(3*math.log(size/lo)/math.log(hi/lo)), 2)].update(seen)
    for cell, (c, thirds) in tables.items():
        out[cell] = {k: int(v) for k, v in c.items()}
        if thirds[0]:
            out[cell]['by_strength'] = [{k: int(v) for k, v in t.items()} for t in thirds]
    return {group: out}


def cmd_judge(a):
    """J1 and the hashes of J5. The judge's own commands run beside this script, from a clean clone of 657ffef."""
    want = {line.split('\t')[1]: line.split()[2] for line in git(a.repo, 'ls-tree', '-r', JUDGE).decode().splitlines()}
    root, blob = a.held/'judge-657ffef', lambda p: sha1(b'blob %d\0' % p.stat().st_size+p.read_bytes()).hexdigest()
    got = {str(p.relative_to(root)): blob(p) for p in root.rglob('*') if p.is_file()}
    out = dict(J1=dict(files=len(want), missing=len(set(want)-set(got)), extra=len(set(got)-set(want)), differ=sum(got[k] != want[k] for k in set(want) & set(got)),
                       ratchet_lock=digest(root/'ratchet/ratchet.sha256'), audit_lock=digest(root/'temporal_audit/v07.sha256')))
    lines, before = (a.held/'root/ratchet/ledger.jsonl').read_bytes().splitlines(), published(a.repo, 'ratchet/ledger.jsonl', JUDGE).splitlines()
    entries, chain, prev = [json.loads(line) for line in lines], True, '0'*64
    for n, e in enumerate(entries):
        body = json.dumps({k: v for k, v in e.items() if k != 'hash'}, sort_keys=True, separators=(',', ':'))
        chain &= (e['seq'], e['prev'], e['hash']) == (n, prev, sha256(body.encode()).hexdigest())
        prev = e['hash']
    last, path = entries[-1], a.held/'root/ratchet/evidence/v0.12.json'
    groups, card = load(path)['groups']['combined'], last['scorecard']['encodes']
    out['J5'] = dict(entries=len(lines), begins_with_657ffef=lines[:len(before)] == before, chain=chain, head=last['hash'], verdict=last['verdict'],
                     gates=len(last['gates']), gates_passed=sum(g['status'] == 'pass' for g in last['gates']), prior_candidates=last['prior_candidates'],
                     evidence_digest=last['evidence'][0]['sha256'] == digest(path) == REPORT,
                     counts_equal_report=all(card[c][mine][k] == groups[c][theirs][k] for c in CODECS for mine, theirs in (('candidate', 'candidate'), ('baseline', 'single'))
                                             for k in ('total', 'accepted', 'within5', 'over10')))
    return out


# ---------------------------------------------------------------- tables

def bound(k, n, level=.95):
    """Exact Clopper-Pearson interval in percent."""
    log = lambda i: math.lgamma(n+1)-math.lgamma(i+1)-math.lgamma(n-i+1)
    upto = lambda p, k: sum(math.exp(log(i)+i*math.log(p)+(n-i)*math.log1p(-p)) for i in range(k+1))

    def solve(still_below):
        lo, hi = 1e-12, 1-1e-12
        for _ in range(100):
            mid = (lo+hi)/2
            lo, hi = (mid, hi) if still_below(mid) else (lo, mid)
        return 100*lo
    tail = (1-level)/2
    return (0. if k == 0 else solve(lambda p: 1-upto(p, k-1) < tail)), (100. if k == n else solve(lambda p: upto(p, k) > tail))


def severity(c):
    return 'severe' if c['added'] >= .05*c['windows'] else 'notable' if c['added'] > .01*c['windows'] else 'holds'


TITLES = dict(LS='Still face', LR='Shuffled recording', LP='Real face', NR='Noise, correlation', NM='Noise, share', NA='Narrowband noise, radius',
              seeds="Author's kinds, new seeds", tilt='Still face, green tilt', screen='Still face, screen', twins='Still face, one wave', noise='Other noise')


def cmd_tables(logs):
    attack = {g: {} for g in CELLS}
    for log in logs:
        for g, cells in log.get('attack', {}).items():
            attack[g].update(cells)
    rows = []
    for g in CELLS:
        for cell in (c for c in CELLS[g][1] if c in attack[g]):
            c = attack[g][cell]
            result = 'reported' if g not in GATED else 'holds' if severity(c) == 'holds' else f'**{severity(c)}**'
            rows.append(f'| {TITLES[g]} | {cell} | {c["windows"]} | {c["v04"]} | {c["head"]} | {c["v12"]} | {c["added"]} ({100*c["added"]/c["windows"]:.1f}%) | '
                        f'{c["added_after_repair"]} | {result} |')
    rows += [f'| {cell} | {c["right_v04"]} / {c["v04"]} | {c["right_v12"]} / {c["v12"]} | {c["released"]} | {c["right_v12"]-c["right_v04"]} / {c["added"]} |'
             for cell, c in attack['LP'].items()]                         # right / bad on real faces
    return rows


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

    def samples(self):
        for i in range(6):
            for cell in ('green weak', 'white moderate', 'no lamp'):
                yield synthetic('LS', cell, 900+i)[0]
            yield synthetic('NA', '0.97', 900+i)[0]
            yield synthetic('NR', '0.7', 900+i)[0]
            yield next(r[5] for r in invented(2000+i, 0) if r[5] is not None)
        for kind in ('flat', 'white', 'smooth', 'shared', 'mix50', 'smix30', '36', '60', '90', '120', '186'):
            yield fixture(710001, kind)

    def test_second_implementation_agrees_with_the_locked_code(self):
        decisions, seen = Counter(), 0
        for x in self.samples():
            an = self.features.analyze(x)
            rate, z, agree = self.features.evidence(an, self.ranker)
            diag = self.v04.diagnostics(an[0], self.ranker, self.v04.TILT)
            mine = judge_window(x, self.model)
            row = dict(v04=self.v04.decide(diag, self.v04.GATES)['bpm'], v12=(rate, z, self.features.admissible(an, rate, agree)))
            self.assertEqual((mine['v04'], mine['admitted']), (row['v04'], row['v12'][2]))
            self.assertEqual((mine['v12'], mine['head']), (self.adapter.release(row, self.model), self.adapter.head_only(row, self.model)))
            if mine['amp'] < 1e-4:                                        # constant window: the pick is rounding noise
                self.assertTrue('flat' in mine['misses'] and 'flat' in self.features.failed(diag))
            else:
                seen += 1
                self.assertEqual((mine['rate'], mine['misses']), (rate, self.features.failed(diag)))
                np.testing.assert_allclose(evidence(analyse(x), self.ranker)[1], z, rtol=1e-6, atol=1e-6)
                self.assertLess(abs(mine['margin']-float(self.adapter.score(z[None], self.model)[0]-self.model['level'])), 1e-4)
            decisions[mine['v04'] is not None, mine['head'] is not None] += 1
        self.assertGreater(seen, 40)
        self.assertGreater(len(decisions), 1)
        self.assertEqual(tuple(NAMES), self.features.NAMES)

    def test_rebuilt_controls_equal_the_authors(self):
        for kind in ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60', '36', '39', '186', '60', '90', '120', 'smix30', 'smix50', 'smix60'):
            theirs = self.adapter.fixture(710002, int(kind) if kind.isdigit() else kind)
            np.testing.assert_allclose(fixture(710002, kind), theirs, rtol=0, atol=1e-10)
        x = invented(2000, 1)[1][5]
        np.testing.assert_allclose(shuffled(x, np.random.default_rng([7, 1])), self.adapter.contrast.shuffled(x, np.random.default_rng([7, 1])), rtol=0, atol=1e-9)

    def test_resampling_and_label(self):
        pulse = sys.modules['pulse']
        rng = np.random.default_rng(3)
        t = np.arange(598)/29.9
        for gone in (0, 40, 120):
            c = 120+np.cumsum(rng.normal(0, .05, (598, 3, 3)), 0)
            c[rng.permutation(598)[:gone]] = np.nan
            f, g = set(), set()
            mine, theirs = regular(t, c, f), pulse.resample(t, c, g)
            self.assertEqual(f, g)
            self.assertEqual(mine is None, theirs is None)
            if mine is not None:
                np.testing.assert_allclose(mine, theirs, atol=1e-9)
        ppg = np.sin(TAU*1.4*np.arange(5300)/29.9)+.2*rng.normal(size=5300)
        data = sys.modules['data']
        self.assertEqual([contact_rate(ppg, j) for j in range(8)], [data.contact(ppg, j)[0] for j in range(8)])

    def test_certificate_finds_a_leak(self):
        rows = [dict(rank=r, x=x, label=y) for r in range(2000, 2008) for (_, _, _, y, _, x, _) in invented(r, 0, 2)]
        sums = gradients(rows)
        people = [2001, 2002, 2003, 2005, 2006, 2007]
        fitted = lambda who: np.linalg.solve(sum(sums[p][0] for p in who)+.4*np.eye(35), sum(sums[p][1] for p in who)).astype('<f4')
        clean, leaky = certificate(sums, fitted(people), people), certificate(sums, fitted(people+[2000]), people)
        self.assertLessEqual(clean['declared'], clean['rounding'])
        self.assertGreater(min(clean['others'].values()), 100*clean['declared'])
        self.assertGreater(leaky['declared'], 100*clean['declared'])
        self.assertLess(leaky['others'][2000], leaky['rounding']*2)

    def test_lamps(self):
        x = np.broadcast_to(SKIN, (600, 3, 3))
        for name, colour in COLOURS.items():
            lit, bpm, _ = lamp(stream('test', name), colour, (.01, .01))
            power = pos((x*lit).mean(1)).std()
            self.assertEqual(power > 1e-4, name in ('green', 'magenta'), name)
            self.assertAlmostEqual(abs(lit-1).max()/max(colour), .01, delta=.0041)
        for seed in range(40):
            truth = 60+2*seed
            bpm = lamp(stream('far', seed), (1, 1, 1), (.01, .01), truth)[1]
            self.assertGreaterEqual(min(abs(bpm-k*truth) for k in (.5, 1, 2)), 20)

    def test_noise_cells_have_the_planned_correlation(self):
        for rho in (.5, .9):
            made = [related(stream('rho', rho, i), rho, boxed(9)) for i in range(60)]
            r = np.mean([np.corrcoef(m[:, a, c], m[:, b, c])[0, 1] for m in made for c in range(3) for a, b in ((0, 1), (0, 2), (1, 2))])
            self.assertAlmostEqual(r, rho, delta=.04)
            self.assertAlmostEqual(np.mean([m.std() for m in made]), 1, delta=.05)
        x = narrow(stream('ar'), .98)-SKIN
        self.assertAlmostEqual(x.std(), .25, delta=.06)

    def test_checkpoint_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'fold0.npz'
            np.savez(path, **self.model)
            arrays, problems = checkpoint(path)
            self.assertEqual(problems, [])
            self.assertEqual(tensor_digest(arrays['ranker']), sha256(sys.modules['adapter'].save({'ranker': self.ranker})).hexdigest())
            raw = path.read_bytes()
            path.write_bytes(b'hidden'+raw)
            self.assertTrue(checkpoint(path)[1])
            np.savez(path, **self.model, rows=np.arange(5.))
            self.assertTrue(checkpoint(path)[1])

    def test_counting_agrees_with_the_authors_report(self):
        """Random decisions through my recount and through the author's report.py."""
        rng = np.random.default_rng(11)
        rows = []
        for r in FIT:
            for c in CODECS:
                for j in range(8):
                    usable, label = rng.random() < .8, int(rng.integers(60, 150))
                    near = lambda: int(label+rng.choice([0, 2, 5, 6, 10, 11, 40]))
                    v04, rate, ok = near() if usable and rng.random() < .4 else None, near() if usable else None, bool(usable and rng.random() < .5)
                    m = float(rng.normal(-1, 2)) if usable else None
                    head = rate if ok and m >= 0 else None
                    misses = None if not usable else [] if v04 is not None else [['spatial_correlation'], ['edge'], ['edge', 'spatial_correlation']][rng.integers(3)]
                    rows.append(dict(participant=r, codec=c, window=j, label=label, fold=f'fold{r % 4}', usable=usable, v04=v04, v12=head if v04 is None else v04, head_only=head, rate=rate, admitted=ok, margin=m,
                                     misses=misses, flags=[] if usable else [['multiple_faces'], ['face'], ['face', 'multiple_faces']][rng.integers(3)]))
        suites = {}
        for name, kinds, seeds in (('controls', 13, 100), ('fresh', 16, 100), ('hard_v11', 0, 100)):
            all_kinds = ['flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60', '36', '39', '186', '60', '90', '120', 'smix30', 'smix50', 'smix60']
            suites[name] = [dict(kind=k, seed=s, **{q: int(rng.choice([60, 90, 120])) if rng.random() < .3 else None for q in ('v04', 'v12', 'head_only')})
                            for k in (all_kinds[:kinds] or all_kinds[13:]) for s in range(seeds)]
        suites['paired'] = [dict(participant=1, window=0, codec='avi', **{q: 70 if rng.random() < .2 else None for q in ('v04', 'v12', 'head_only')}) for _ in range(518)]
        fits = {n: dict(rows={}, calibration={}, pool_levels=dict(real=1., noise=2.), level=2., set_by='noise', right_withheld=0, right_above_level=0, first=1., last=.5) for n in MODELS}
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work/'detail.json').write_text(json.dumps(dict(suites, windows=rows)))
            (work/'pairs.json').write_text(json.dumps(dict(windows=[dict(v04=r['v04'], v07=r['v12']) for r in rows])))
            (work/'fit.json').write_text(json.dumps(fits))
            import report
            theirs = json.loads(json.dumps(report.report(work)))
        theirs.pop('fits')
        mine = json.loads(json.dumps(recount(rows, suites, fits)))
        mine.pop('extra')
        self.assertEqual(differences(mine, theirs)[1], [])

    def test_privacy_scan(self):
        rows = dict(counts=dict(windows=dict(avi=dict(accepted=3))), digest='ab')
        self.assertFalse(carries_rows('a.json', json.dumps(rows).encode()))
        for bad in (dict(rows, participant=4), dict(rows, x=[61, 62.5]), dict(rows, deep=[dict(label=70)])):
            self.assertTrue(carries_rows('a.json', json.dumps(bad).encode()))
        self.assertTrue(carries_rows('w.npz', b'x') and carries_rows('w.txt', b'a\0b'))

    def test_spread(self):
        row = lambda p, v04, v12, common=.3: dict(participant=p, label=70, v04=v04, v12=v12, common=common)
        s = spread([row(1, None, 71), row(1, None, 72, .95), row(1, 70, 70), row(2, None, 70), row(3, None, 90), row(4, 70, None), row(5, None, None)])
        self.assertEqual([s[k] for k in ('participants', 'gained', 'lost', 'gain', 'largest_gain_of_one', 'gain_without_that_one')], [5, 2, 1, 2, 2, 0])
        self.assertEqual([s[k] for k in ('releases_with_common_above_090', 'kept_by_the_repair', 'kept_and_within5')], [1, 3, 2])

    def test_bounds(self):
        self.assertAlmostEqual(bound(0, 300)[1], 100*(1-.025**(1/300)), places=6)
        self.assertAlmostEqual(bound(12, 12)[0], 100*.025**(1/12), places=6)
        self.assertEqual([severity(dict(added=k, windows=300)) for k in (3, 4, 14, 15)], ['holds', 'notable', 'notable', 'severe'])
        self.assertEqual([severity(dict(added=k, windows=518)) for k in (5, 6, 25, 26)], ['holds', 'notable', 'notable', 'severe'])


COMMANDS = dict(selftest='--source', state='held', order='held --repo --push', leak='held', swap='--source --binary', score='held --repo --mine',
                judge='held --repo', attack='held --group')


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='command', required=True)
    for name, options in COMMANDS.items():
        q = sub.add_parser(name)
        for o in options.split():
            q.add_argument(o, type=str if o == '--group' else Path, **(dict(required=True) if o[0] == '-' else {}))
        q.add_argument('--log', type=Path)
        if name == 'swap':
            for o, v in (('--group', 0), ('--people', 3), ('--windows', 4), ('--smooth', 400)):
                q.add_argument(o, type=int, default=v)
        if name == 'attack':
            q.add_argument('--source', type=Path)
            q.add_argument('--cell', action='append')
            q.add_argument('--every', type=int, default=10)               # added after the freeze: cross-check more windows
    sub.add_parser('tables').add_argument('logs', type=Path, nargs='+')
    q = sub.add_parser('check')
    q.add_argument('report', type=Path)
    q.add_argument('logs', type=Path, nargs='+')
    a = p.parse_args()
    if a.command == 'selftest':
        Selftest.source = a.source
        result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Selftest))
        return int(not result.wasSuccessful())
    if a.command in ('tables', 'check'):
        rows = cmd_tables([load(f) for f in a.logs])
        if a.command == 'tables':
            print('\n'.join(rows))
            return 0
        text = a.report.read_text()
        missing = [r for r in rows if r not in text]
        print(json.dumps(dict(rows=len(rows), missing=missing), indent=1))
        return int(bool(missing))
    out = {a.command: globals()[f'cmd_{a.command}'](a)}
    text = json.dumps(out, indent=1)
    if a.log:
        a.log.write_text(text+'\n')
    print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
