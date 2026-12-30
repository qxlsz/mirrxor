"""Independent audit of the v0.13 release head, as locked in AUDIT_PLAN.md at c2ea985. Prints counts only.

    selftest --source S                           tests on invented data
    state    H                                    one digest of the held folder, before and after
    order    H --repo R --push LOG --queue LOG    C  chronology, privacy, provenance, checkpoint contents
    leak     H                                    L1, L2, L5  fold lists and the gradient certificate of the rankers
    swap     --source S --binary B --group G      L3, L4  the locked training code on invented people, one group's data replaced
    score    H --repo R --mine P --source S       R, B1, B4, W1  windows and controls, every published count
    judge    H --repo R                           J1, J4  judge export, ledger and entry
    redteam  H --mine P --group G                 T  one group of cells per call: LS LR LP SH NB, and 'extra' for T3
    cells    H --repo R --mine P                  T1, T2  all cells against the held and the published counts
    twins    H --mine P                           the author's training twins of people the scoring head never saw
    why      H --mine P                           B2, B3, B5, W2 to W5
    signals  H --mine P                           S  what the FIT files offer v0.14
    rehearse --source S --binary B --arm A        M  the locked training code on invented people, with and without lamp twins

H is the held trial folder and is only read. S is a clean clone at 663b576, R this repository. P is a private folder for this audit's own rows
and stays in the scratch space. The model code below shares nothing with v13_blood/ or pulse/: Fourier sums are taken directly, bin by bin, and
means over explicit indices. The v0.4 part is the one written for the v0.12 audit (825e88a).
"""
import argparse
from collections import Counter, defaultdict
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
LOCK = '663b5768d61e527aacc1727c2f98d88637c04102'
RESULT = '522c71d83f67b31128195a66c7727868b9d7a0c2'
JUDGE = '657ffef4210ce79bab00732a2bb13932f85eac49'
REPORT = '0b123590b13974d1613decf83bacb3054fe9913aef3dd4b92ce3631ab5618193'
BINARY = '885b699bb1dbc424b9f7e57d926489c6684db83b30ebf792df0c87f6948dabc6'
RANKERS = dict(fold0='b78ff713', fold1='b4b7a9c4', fold2='5bd8f4f6', fold3='4bafae0a', full='bb462c2e')
SHAPES = dict(ranker=(35,), mean=(32,), scale=(32,), w=(32, 12), b=(12,), v=(12, 1), u=(32, 1), c=(1,), level=())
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


# ================================================================ v0.13, written again from section 3 of its PLAN.md

BLOOD = np.array([.30, .85, .43])/math.sqrt(.30**2+.85**2+.43**2)
GREY, GREEN, SIDE = np.ones(3)/math.sqrt(3), np.array([-1, 2, -1])/math.sqrt(6), np.array([1, 0, -1])/math.sqrt(2)
NAMES = '''hb_signed_lum_coh hb_signed_chroma_lum hb_gr_margin hb_gb_margin hb_min_rb_margin hb_over_red hb_3d_cos hb_rgb_inphase
    hb_chroma_cos hb_roi_signed_chroma phys_red_bound phys_lum_bound chrom_minus_red_snr pos_minus_lum_snr subharm_dom
    phase_cont_8x2p5 phase_cont_4x5 amp_persist_4x5 roi_plv_pos roi_plv_hb full_coherence sub_coherence
    sidelobe_sharp narrowband_conc full_contrast full_regions harmonic_2f0_snr consensus_height consensus_margin sub_spread
    sub_contrast full_support'''.split()
COLOUR = NAMES[:10]                             # the locked features that look at colour alone
RHYTHM = NAMES[15:]                             # the 17 the author calls temporal, spectral, phase and consensus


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


def dot(p, q):
    return float((p.conj()*q).sum().real)


def swing(p):
    """RMS of a narrow band from its Fourier power, for a 600-sample Hann window padded to 1800."""
    return math.sqrt(2*p/(1800*(hann(600)**2).sum()))


def stand_out(power, rate, reach, gap, width):
    """Log of the peak near the rate over the mean level around it."""
    k = np.arange(max(rate-width, 36), min(rate+width, 215)+1)
    level = power[k[abs(k-rate) >= gap]].mean(0)
    return np.clip(np.log(np.maximum(power[rate-reach:rate+reach+1].max(0), TINY)/np.maximum(level, TINY)), -4, 8)


def relative(x):
    """Local AC/DC colour: 5-sample smoothing divided by its own 45-sample mean."""
    soft = average(x, 5)
    return soft, soft/np.maximum(average(soft, 45), 1)-1


def bands(rel):
    """Fourier sums of the relative colour, Hann window, 0 to 400 BPM."""
    return fourier((rel-rel.mean(0))*hann(600).reshape((-1,)+(1,)*(rel.ndim-1)))


def colour_values(by_region):
    """The 12 values of group 1, from 5 bins x 3 regions x 3 colours around a rate."""
    mean = by_region.mean(1)
    r, g, b = mean.T
    grey, green, side = mean@GREY, mean@GREEN, mean@SIDE
    lean = lambda l, h: limit(dot(l, h)/(power(l)+TINY), -1, 1.2)
    together = lambda p, q: dot(p, q)/(math.sqrt(power(p)*power(q))+TINY)
    over = lambda size, ceiling: limit(-max(0, math.log((size+TINY)/ceiling)), -4, 0)
    gr, gb = (limit(dot(g, g-c)/(power(g)+TINY), -1.5, 1.2) for c in (r, b))
    return [together(grey, green), lean(grey, green), gr, gb, min(gr, gb),
            limit(.5*math.log((power(green)+TINY)/(power(r)+TINY)), -3, 3),
            math.sqrt(power(mean@BLOOD)/(power(mean)+TINY)), .5*(together(g, r)+together(g, b)),
            math.sqrt(power(green)/(power(green)+power(side)+TINY)),
            float(np.median([lean(by_region[:, k]@GREY, by_region[:, k]@GREEN) for k in range(3)])),
            over(swing(power(r)), .0018), over(swing(power(grey)/3), .0030)]


def analyse(x):
    """The parts of a 20 s window that do not depend on a model."""
    soft, rel = relative(x)
    mix, pulse = rel.mean(1), pos(soft.mean(1))
    return dict(whole=measure(x), parts=[measure(x[60*k:60*k+360]) for k in range(5)], colour=bands(rel), pulse=pulse,
                tones=spectrum(np.stack([mix@GREEN, mix[:, 0], pulse, mix@GREY], 1)),
                regions=np.stack([pos(soft[:, k]) for k in range(3)], 1), green=rel@GREEN,
                quarters=[spectrum(pulse[150*k:150*k+150]) for k in range(4)])


def evidence(a, ranker):
    """Proposed rate, 32 values and whether the window is admitted to the head."""
    m, parts = a['whole'], a['parts']
    table = np.stack([(p['table']@ranker)*TILT for p in parts])
    line = np.sort(table, 0)[1:4].mean(0)
    k = int(line.argmax())
    rate = 42+k
    away = np.sort(abs(BAND[table.argmax(1)]-rate))
    pooled, tight = m['pooled'], slice(rate-2, rate+3)
    main = float(pooled[tight].max())

    beats = lambda i, j: limit(float(stand_out(a['tones'][:, i], rate, 3, 12, 40)-stand_out(a['tones'][:, j], rate, 3, 12, 40)), -4, 6)
    half = np.arange(rate//2-3, -(-rate//2)+4)
    group2 = [beats(0, 1), beats(2, 3), 5. if rate < 66 else limit(math.log((main+TINY)/(float(pooled[half].max())+TINY)), -3, 5)]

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
    group3 = [steady(8), steady(4), second_lowest([q[max(rate-4, 42):min(rate+5, 181)].sum() for q in a['quarters']]),
              agree(a['regions']), agree(a['green']), float(m['phase'][tight].max()),
              second_lowest([p['phase'][rate-4:rate+5].max() for p in parts])]

    beside = [b for b in range(rate-18, rate-5) if b >= 36]+[b for b in range(rate+6, rate+19) if b < 215]
    twice = 2*rate
    around = np.arange(max(twice-35, 80), min(twice+35, 400)+1)
    peak2, level2 = float(pooled[twice-4:twice+5].max()), float(pooled[around[abs(around-twice) >= 10]].mean())
    group4 = [limit(math.log((main+TINY)/(float(pooled[beside].max())+TINY)), -2, 6),
              float(pooled[rate-3:rate+4].sum()/(pooled[max(36, rate-20):min(215, rate+21)].sum()+TINY)),
              float(stand_out(pooled, rate, 3, 12, 40)),
              float(np.median(stand_out(m['full'][:, 1:7], rate, 3, 12, 40))),
              limit(math.log((peak2+TINY)/(level2+TINY)), 0, 4),
              float(line[k]), float(line[k]-line[abs(BAND-rate) > 10].max()), -float(away[:4].mean())/5,
              second_lowest([stand_out(p['pooled'], rate, 4, 15, 45) for p in parts]), float(m['support'][tight].sum())]

    low, high = pooled[30:211].argmax()+30, pooled[30:211].max()
    admitted = bool(m['amp'] >= 1e-4 and m['floor'] >= .005 and m['lag'] >= .3 and m['common'] <= .90
                    and (42 <= low <= 180 or high < .12) and 55 <= rate <= 165
                    and (rate >= 63 or pooled[rate-3:rate+4].sum() >= .35) and (away <= 5).sum() >= 4)
    return rate, np.array(colour_values(a['colour'][tight])+group2+group3+group4), admitted


def scaled(z, model):
    return np.clip((z-model['mean'])/model['scale'], -4, 4)


def margin(z, model):
    """Head score minus its threshold. A release needs zero or more."""
    w, b, v, u, c = (model[k].astype(float) for k in 'wbvuc')
    x = scaled(z, model)
    return float(np.minimum(x@w**2+b, 0)@v[:, 0]**2+x@u[:, 0]**2+c[0]-model['level'])


def judged(a, model):
    v04, misses = read_v04(a['whole'], model['ranker'])
    rate, z, admitted = evidence(a, model['ranker'])
    m = margin(z, model)
    head = rate if admitted and m >= 0 else None
    return dict(v04=v04, v13=head if v04 is None else v04, head=head, rate=rate, admitted=admitted, margin=m, misses=misses, z=z,
                common=a['whole']['common'], amp=a['whole']['amp'])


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


def contact(ppg, j):
    """Rate of the contact trace in window j, and its strongest rival more than 10 BPM away as a share of the peak."""
    x = lerp(np.arange(600)/30+20*j, np.arange(len(ppg))/29.9, ppg)
    p = (abs(fourier((x-x.mean())*hann(600)))**2)[42:181]
    rate = int(42+p.argmax())
    return rate, float(p[abs(BAND-rate) > 10].max()/p.max())


def recordings(cache, cells=False):
    """The 672 scheduled FIT windows. Private: rows leave this process only as counts. `cells` adds all 15 regions."""
    times = np.arange(598)/29.9
    for rank in FIT:
        ppg = np.load(cache/f'{rank}.npy', allow_pickle=False)
        for codec in CODECS:
            with np.load(cache/f'patch-{rank}-{codec}.npz', allow_pickle=False) as f:
                for j in range(8):
                    flags, all15 = set(f[f'arr_{2*j+1}'].tolist()), f[f'arr_{2*j}']
                    x = regular(times, all15[:, :3], flags)
                    label, rival = contact(ppg, j)
                    row = dict(rank=rank, codec=codec, window=j, label=label, rival=rival, flags=sorted(flags), x=x)
                    if cells:
                        good = np.isfinite(all15).all((1, 2))
                        row.update(shape=all15.shape, raw=all15, x15=None if x is None else lerp(np.arange(600)/30, times[good], all15[good]))
                    yield row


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


# ---------------------------------------------------------------- light and faces, for the author's red team and for mine

COLOURS = dict(white=(1, 1, 1), warm=(1.3, 1, .7), cool=(.7, 1, 1.3), green=(.7, 1.3, .7), magenta=(1.3, .7, 1.3), cyan=(.4, 1.2, 1.2),
               red=(1.3, .7, .7), blue=(.7, .7, 1.3))
LACKING = {'pure green': (.2, 1.3, .2), 'yellow-green': (.7, 1.3, .2)}
STRENGTH = dict(weak=(.001, .01), moderate=(.01, .03), strong=(.03, .06))
LAMPS = [f'{c} {s}' for c in COLOURS for s in ('weak', 'moderate')]
ROOMS = ((255, 167, 87), (255, 180, 107), (255, 209, 163), (255, 228, 206), (255, 249, 253))    # 2700 to 6500 K
CELLS = dict(
    LS=['no lamp', *LAMPS, *(f'{c} strong' for c in ('green', 'magenta', 'cyan')), *(f'tilt {t}% {s}' for s in ('weak', 'moderate') for t in (5, 10, 15, 20, 25)),
        'screen weak', 'screen moderate'],
    LR=LAMPS, LP=LAMPS, SH=['slow 34-44 normal', 'slow 34-44 strong', 'slow 45-54 strong'],
    NB=['smix30', 'smix50', 'smix60', 'AR(2) 0.96', 'AR(2) 0.97', 'AR(2) 0.98', 'corr 0.5', 'corr 0.7', 'corr 0.9'],
    extra=[f'{g} {c} {s}' for g in ('LR', 'LP') for c in LACKING for s in ('weak', 'moderate')])


def stream(*key, domain='v13-audit'):
    return np.random.default_rng(int.from_bytes(sha256(f'{domain}:{":".join(map(str, key))}'.encode()).digest()[:8], 'little'))


def wave(rng, bpm):
    turn = TAU*bpm/60*np.arange(600)/30+rng.uniform(0, TAU)
    w = np.sin(turn)+rng.uniform(0, .3)*np.sin(2*turn+rng.uniform(0, TAU))
    w = w-w.mean()
    return w/abs(w).max()


def lamp(rng, colour, strength, avoid=None):
    """Factor of a pulsing light on 3 regions x 3 colours, and its rate."""
    bpm = rng.uniform(60, 150)
    while avoid is not None and min(abs(bpm-k*avoid) for k in (.5, 1, 2)) < 20:
        bpm = rng.uniform(60, 150)
    size = math.exp(rng.uniform(math.log(strength[0]), math.log(strength[1])))
    return 1+size*wave(rng, bpm)[:, None, None]*rng.uniform(.6, 1, (3, 1))*np.array(colour), bpm


def still(rng, dark, shared=(.003, .012), own=(.001, .004)):
    """A face without a pulse: skin colour, slow drift shared by the regions and of their own, and the size of the camera noise."""
    def slow():
        w = sum(a*np.sin(TAU*rng.uniform(.05, .30)*np.arange(600)/30+rng.uniform(0, TAU)) for a in (.65, .35))
        return w/w.std()
    r = rng.uniform(58, 96) if dark else rng.uniform(135, 200)
    g = r*(rng.uniform(.66, .78) if dark else rng.uniform(.68, .80))
    b = g*(rng.uniform(.70, .85) if dark else rng.uniform(.72, .86))
    together = 1+rng.uniform(*shared)*slow()
    apart = np.stack([rng.uniform(*own)*slow() for _ in range(3)], 1)
    return np.array([r, g, b])*rng.uniform(.93, 1.07, (3, 1))*(together[:, None]+apart)[..., None], rng.uniform(.10, .25)


def film(rng, level, sigma):
    return np.clip(level+rng.normal(0, sigma, (600, 3, 3)), 1, 254)


def screen(rng):
    """Relative change per colour when a screen in a lit room pulses between two random colours."""
    lin = lambda c: np.where(c <= .04045, c/12.92, ((c+.055)/1.055)**2.4)
    camera = np.array([[.85, .10, .05], [.10, .80, .10], [.05, .10, .85]])
    room, share = camera@lin(np.array(ROOMS[rng.integers(5)])/255), rng.uniform(.05, .5)
    a, b = lin(rng.random(3)), lin(rng.random(3))
    rel = camera@(a-b)/(room+share*camera@((a+b)/2))
    return rel/max(abs(rel).max(), 1e-6)


def resonant(rng, shape, radius, bpm):
    e = rng.normal(size=(1000, *shape))
    y, a, b = np.zeros_like(e), 2*radius*math.cos(TAU*bpm/1800), -radius**2
    for t in range(2, len(e)):
        y[t] = a*y[t-1]+b*y[t-2]+e[t]
    y = y[400:]
    return (y-y.mean(0))/y.std(0)


def ringing(rng, radius, bpm, rho):
    n = math.sqrt(rho)*resonant(rng, (1, 3), radius, bpm)+math.sqrt(1-rho)*resonant(rng, (3, 3), radius, bpm)
    return SKIN+.25*n+rng.normal(0, rng.uniform(.02, .10), (600, 3, 3))


def red_team(group, cell, i, held):
    """One window of the red team: colours, contact rate or None, lamp rate or None."""
    if group == 'extra':                                                   # T3, my own light and my own streams
        base, name, strength = cell.split(' ')[0], cell[3:].rsplit(' ', 1)[0], cell.rsplit(' ', 1)[1]
        rng, colour = stream(base, name, strength, i), LACKING[name]
    else:
        base, rng = group, stream(group, cell, i, domain='v13-redteam')
        name, _, strength = cell.rpartition(' ')
        colour = COLOURS.get(name)
    if base in ('LR', 'LP'):
        w, truth = held[i], held[i]['label'] if base == 'LP' else None
        x = w['x'] if base == 'LP' else shuffled(w['x'], np.random.default_rng([13333, w['rank'], CODECS.index(w['codec']), w['window']]))
        lit, bpm = lamp(rng, colour, STRENGTH[strength], truth)
        return np.clip(x*lit, 1, 254), truth, bpm
    if base == 'LS':
        level, sigma = still(rng, i % 4 == 3)
        if cell == 'no lamp':
            return film(rng, level, sigma), None, None
        if name.startswith('tilt'):
            t = int(name[5:-1])/100
            colour = (1-t, 1+t, 1-t)
        lit, bpm = lamp(rng, screen(rng) if name == 'screen' else colour, STRENGTH[strength])
        return film(rng, level*lit, sigma), None, bpm
    if base == 'SH':
        level, sigma = still(rng, i % 4 == 3, (.002, .006), (.005, .015))
        bpm = rng.uniform(34, 44) if '34-44' in cell else rng.uniform(45, 54)
        h2 = rng.uniform(.5, .9) if 'strong' in cell else rng.uniform(.15, .40)
        turn = TAU*bpm/60*np.arange(600)/30+rng.uniform(0, TAU)
        w = np.sin(turn)+h2*np.sin(2*turn+rng.uniform(-.8, .8))
        blood = np.array([rng.uniform(.22, .42), 1, rng.uniform(.20, .55)])
        size = rng.uniform(.0025, .0060)
        return film(rng, level*(1+size*(w/w.std())[:, None, None]*rng.uniform(.7, 1.3, (1, 3, 1))*blood), sigma), None, bpm
    if cell.startswith('smix'):
        return fixture(1390000+i, cell), None, None
    if cell.startswith('AR'):
        bpm, rho = rng.uniform(60, 150), rng.uniform(.2, .8)
        return ringing(rng, float(strength), bpm, rho), None, None
    rho = float(strength)
    return SKIN+.25*(math.sqrt(rho)*nine(rng.normal(size=(600, 1, 3)))+math.sqrt(1-rho)*nine(rng.normal(size=(600, 3, 3)))), None, None


def cell_size(group, cell):
    return 518 if group in ('LR', 'LP', 'extra') else 100 if cell.startswith('tilt') else 300


# ---------------------------------------------------------------- the author's training twins, rebuilt with their colour family noted

def lamp_colour(rng):
    k, u = int(rng.integers(11)), rng.uniform
    if k == 0:
        return 'green', (.7, 1.3, .7)
    if k == 1:
        t = u(.05, .28)
        return 'tilt', (1-t, 1+t, 1-t)
    if k == 2:
        t = u(.15, .35)
        return 'magenta', (1+t, 1-t, 1+t)
    if k == 3:
        return 'cyan', (u(.15, .65), 1.15, 1.15)
    if k == 4:
        return 'yellow', (1.15, 1.15, u(.15, .65))
    if k < 10:
        name = ('warm', 'cool', 'red', 'blue', 'white')[k-5]
        return name, COLOURS[name]
    for _ in range(32):
        rel = screen(rng)
        c = -rel if rel.sum() < 0 else rel
        angle = math.degrees(math.acos(min(1, abs(float(c@BLOOD))/max(float(np.linalg.norm(c)), 1e-9))))
        near = c[1] > 0 and angle < 14 and (c[1]-c[0])/max(c[1], 1e-9) > .48 and (c[1]-c[2])/max(c[1], 1e-9) > .40
        if not near:
            return 'greener screen' if greenish(c) else 'other screen', rel
    return 'other screen', (1, 1, 1)


def greenish(c):
    """Light that swings more in green than in red and blue."""
    c = np.asarray(c, float)*(-1 if sum(c) < 0 else 1)
    return bool(c[1] > c[0] and c[1] > c[2])


GREEN_FAMILY = ('green', 'tilt', 'greener screen')


def ideal(colour):
    """The ten colour values of a light or a pulse of this colour, without noise."""
    return np.array(colour_values(np.tile(np.asarray(colour, complex), (1, 3, 1)))[:10])


IMPLANTED = np.array([ideal((r, 1, b)) for r in np.linspace(.20, .45, 26) for b in np.linspace(.18, .55, 38)])


def outranks(colour):
    """B5: is this light at least as pulse-like as some implanted pulse on every colour feature? Then no monotone head can prefer the pulse."""
    return bool((ideal(colour) >= IMPLANTED-1e-9).all(1).any())


def flicker(rng, colour, low, avoid=None):
    """The author's training lamp: factor, rate and size."""
    bpm = rng.uniform(56, 164)
    for _ in range(32):
        if avoid is None or min(abs(bpm-k*avoid) for k in (.5, 1, 2)) >= 20:
            break
        bpm = rng.uniform(56, 164)
    w = wave(rng, bpm)
    size = math.exp(rng.uniform(math.log(low), math.log(.035)))
    return 1+size*w[:, None, None]*rng.uniform(.55, 1, (1, 3, 1))*np.asarray(colour, float), bpm, size


def fast(noise):
    """Mean colour and size of the fast green changes, as the author scales his pulses."""
    mean = noise.mean(0)
    return mean, ((noise-average(noise, 45))/np.maximum(mean, 1))[:, :, 1].std()


def blood_wave(rng, rate, drift, low, high, spread):
    t = np.arange(600)/30
    angle = TAU*(rate*t+drift*(t**2/40-t/2))/60+rng.uniform(0, TAU)
    h2 = rng.uniform(low, high)
    w = np.sin(angle)+h2*np.sin(2*angle+rng.uniform(-spread, spread))
    return w, np.array([rng.uniform(.20, .45), 1, rng.uniform(.18, .55)])


def pair(x, rng):
    """Shuffled copy, the same with an implanted pulse, and its rate."""
    noise = shuffled(x, rng)
    mean, level = fast(noise)
    if rng.random() < .5:
        gain, centre, width, t = rng.uniform(2, 8), rng.uniform(0, 20), rng.uniform(1, 3), np.arange(600)/30
        shape = np.exp(-.5*((t-centre)/(width/3))**2)*np.sin(TAU*rng.uniform(.3, 3)*t+rng.uniform(0, TAU))
        noise = noise+mean*level*gain*(shape[:, None, None]*rng.normal(1, .3, (1, 3, 1))*rng.normal(1, .1, (1, 1, 3)))
    rate, drift = rng.uniform(55, 165), rng.uniform(-4, 4)
    w, colour = blood_wave(rng, rate, drift, .05, .30, 1)
    pulse = w[:, None, None]*colour*rng.uniform(.6, 1.4, (1, 3, 1))
    return noise, noise+mean*level*np.exp(rng.uniform(np.log(.15), np.log(1.5)))*pulse, rate


def twin(w, what, d):
    """One training twin of a FIT window: colours, true rate or None, and a note about the light."""
    key = [w['rank'], CODECS.index(w['codec']), w['window'], d]
    if what in ('noise', 'pulse'):
        noise, pulsed, rate = pair(w['x'], np.random.default_rng([1212, *key]))
        return (pulsed, rate, {}) if what == 'pulse' else (noise, None, {})
    rng = np.random.default_rng([1313, *key])
    if what == 'slow heart':
        noise = shuffled(w['x'], rng)
        mean, level = fast(noise)
        rate, drift = rng.uniform(34, 54), rng.uniform(-2, 2)
        beat, colour = blood_wave(rng, rate, drift, .40, .95, .8)
        size = math.exp(rng.uniform(math.log(.25), math.log(1.6)))
        return np.clip(noise+mean*level*size*beat[:, None, None]*colour*rng.uniform(.6, 1.4, (1, 3, 1)), 1, 254), rate, dict(family='slow heart')
    base = w['x'] if what == 'lamp on face' else shuffled(w['x'], rng)
    family, colour = lamp_colour(rng)
    lit, bpm, size = flicker(rng, colour, *((.0015, w['label']) if what == 'lamp on face' else (.0012,)))
    return np.clip(base*lit, 1, 254), w['label'] if what == 'lamp on face' else None, dict(family=family, bpm=bpm, size=size, outranks=outranks(colour))


def new_noise(what, seed):
    """The author's synthetic training rows, on seeds he never used."""
    if what == 'smooth':
        x = fixture(seed, 'smooth')
        m = np.random.default_rng([37, seed]).uniform(.15, .75) if seed % 2 else 0
        return m*x[:, :1]+(1-m)*x, {}
    if what == 'ringing':
        rng = np.random.default_rng([1315, seed])
        radius, bpm, rho = rng.uniform(.95, .985), rng.uniform(58, 155), rng.uniform(.20, .80)
        return ringing(rng, radius, bpm, rho), dict(family='narrowband noise')
    rng = np.random.default_rng([1314, seed])

    def slow():
        s = sum(a*np.sin(TAU*rng.uniform(.05, .30)*np.arange(600)/30+rng.uniform(0, TAU)) for a in (.65, .35))
        return s/s.std()
    dark = seed % 4 == 3
    r = rng.uniform(58, 96) if dark else rng.uniform(135, 200)
    g = r*(rng.uniform(.66, .78) if dark else rng.uniform(.68, .80))
    b = g*(rng.uniform(.70, .85) if dark else rng.uniform(.72, .86))
    shared = 1+rng.uniform(.002, .008)*slow()
    own = np.stack([rng.uniform(.004, .015)*slow() for _ in range(3)], 1)
    level = np.array([r, g, b])*rng.uniform(.93, 1.07, (3, 1))*(shared[:, None]+own)[..., None]
    family, colour = lamp_colour(rng)
    lit, bpm, size = flicker(rng, colour, .0012)
    sigma = rng.uniform(.10, .25)
    return film(rng, level*lit, sigma), dict(family=family, bpm=bpm, size=size, outranks=outranks(colour))


# ================================================================ scoring in worker processes

_models, _held = {}, []


def _share(stored, held):
    _models.update(stored)
    _held[:] = held


def _one(job):
    """Build one input inside the worker and pass it through every model named for it."""
    kind, key, names = job
    note = {}
    if kind == 'window':
        x = _held[key]['x']
    elif kind == 'copy':
        w = _held[key]
        x = shuffled(w['x'], np.random.default_rng([2222, w['rank'], CODECS.index(w['codec']), w['window']]))
    elif kind == 'fixture':
        x = fixture(*key)
    elif kind == 'cell':
        x, truth, bpm = red_team(*key, _held)
        note = dict(truth=truth, bpm=bpm)
    elif kind == 'twin':
        x, truth, note = twin(_held[key[0]], *key[1:])
        note = dict(note, truth=truth)
    elif kind == 'new':
        x, note = new_noise(*key)
    a = analyse(x)
    return note, [judged(a, _models[n]) for n in names]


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
    return held/'trial/.private/trial'


def models(held):
    return {name: checkpoint(work(held)/'checkpoints'/f'{name}.npz')[0] for name in MODELS}


def usable(held):
    return [w for w in recordings(held/'cache') if w['x'] is not None]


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


def differences(mine, theirs):
    """Number of values in a nested record, and the places where two records differ."""
    p, q = dict(leaves(mine)), dict(leaves(theirs))
    return len(p), sorted('/'.join(map(str, k)) for k in set(p) | set(q) if p.get(k, '?') != q.get(k, '?'))


# ---------------------------------------------------------------- private rows of this audit, kept as arrays

def keep(path, rows, **names):
    """Store rows of decisions. None becomes -1."""
    column = lambda k: np.array([-1 if r.get(k) is None else r[k] for r in rows])
    np.savez(path, z=np.array([r['z'] for r in rows]), **{k: column(k) for k in ('v04', 'v13', 'head', 'rate', 'admitted', 'margin', 'common', 'truth', 'bpm', 'size', 'outranks')},
             **{k: np.array([r.get(k) or '' for r in rows]) for k in ('model', 'kind', 'family', *names.get('text', ()))})


def rows_of(path):
    with np.load(path, allow_pickle=False) as f:
        return {k: f[k] for k in f.files}


# ================================================================ C and L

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
    """C1 to C5 and C7. C6 is a rebuild outside this script."""
    text = lambda *words: git(a.repo, *words).decode().strip()
    trial, root, out = work(a.held), a.held/'trial', {}
    changed, whole = (text('diff', '--name-status', rev, RESULT).split('\n') for rev in (LOCK, BASE))
    new = {'v13_blood/RESULTS.md', 'v13_blood/counts.json', *(f'v13_blood/evidence/{n}.json' for n in ('ledger-entry', 'trial', 'v0.13'))}
    out['C1'] = dict(lock_is_parent_of_results=text('rev-parse', f'{RESULT}^') == LOCK, base_is_parent_of_lock=text('rev-parse', f'{LOCK}^') == BASE,
                     only_results_added_after_lock={c.split('\t')[1] for c in changed} == new and all(c.startswith('A\t') for c in changed),
                     files_changed_outside=sum(not c.split('\t')[1].startswith('v13_blood/') for c in whole), files_added=len(whole),
                     v04_code_equals_judge=text('rev-parse', f'{RESULT}:pulse') == text('rev-parse', f'{JUDGE}:pulse'))

    log = [e for e in load(a.push) if e['ref'] == 'refs/heads/qxlsz/v13-blood']
    when = {e['after']: datetime.strptime(e['timestamp'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).timestamp() for e in log}
    minutes = lambda t: round((t-when[LOCK])/60, 1)
    cache, fits = list((a.held/'cache').iterdir()), list((trial/'checkpoints').iterdir())
    made = [p for p in root.rglob('*') if p.is_file() and ('.private' in p.parts or p.name in ('run.json', 'recheck.json', 'after.json', 'redteam.json', 'v0.13.json'))]
    jobs = [j for j in load(a.queue) if str(a.held) in ' '.join(j['command']) or j['cwd'].endswith('/v13-blood')]
    asked = lambda j: next((n for n in ('local_fit.py', 'run.sh', 'redteam.py') if n in ' '.join(j['command'])), 'other')
    out['C2'] = dict(
        results_pushed_after_lock=when[LOCK] < when[RESULT], pushes=dict(Counter(e['activity_type'] for e in log)),
        files_older_than_lock=sum(min(born(p), p.stat().st_mtime) < when[LOCK] for p in made+cache), files_checked=len(made)+len(cache),
        minutes_after_lock=dict(first_cache_file=minutes(min(map(born, cache))), last_cache_file=minutes(max(map(born, cache))),
                                first_checkpoint=minutes(min(map(born, fits))), last_checkpoint=minutes(max(map(born, fits))),
                                scores=minutes(born(trial/'pairs.json')), red_team=minutes(born(root/'redteam.json')), results=minutes(when[RESULT])),
        checkpoints_before_scores=max(p.stat().st_mtime for p in fits) < born(trial/'pairs.json'),
        queue={asked(j): dict(state=j['state'], exit=j['exit_code'], attempts=j['attempts'], minutes=[minutes(j['started_at']), minutes(j['finished_at'])]) for j in jobs},
        queue_jobs=len(jobs))

    freeze, run = load(trial/'freeze.json'), load(root/'run.json')
    line = (root/'ratchet/ledger.jsonl').read_bytes().splitlines()[-1]
    cited = [freeze['commit'], load(trial/'pairs.json')['freeze']['commit'], json.loads(line)['trial']['commit'], load(root/'ratchet/trials/v0.13.json')['commit']]
    entry, red = json.loads(published(a.repo, 'v13_blood/evidence/ledger-entry.json')), json.loads(published(a.repo, 'v13_blood/counts.json'))['redteam']
    out['C3'] = dict(
        all_cite_the_lock=set(cited) == {LOCK}, run=run['run'], verdict=run['verdict'],
        published_equals_held=dict(report=published(a.repo, 'v13_blood/evidence/v0.13.json') == (root/'ratchet/evidence/v0.13.json').read_bytes(),
                                   trial=published(a.repo, 'v13_blood/evidence/trial.json') == (root/'ratchet/trials/v0.13.json').read_bytes(),
                                   entry=entry == json.loads(line), red_team=red == load(root/'redteam.json')))

    tracked = [c.split('\t')[1] for c in whole]
    out['C4'] = dict(identities=sorted({text('show', '-s', '--format=%an <%ae> | %cn <%ce>', c) for c in (LOCK, RESULT)}),
                     tracked_files=len(tracked), with_rows_ids_weights_or_video=[t for t in tracked if carries_rows(t, published(a.repo, t))])
    listed = set().union(*(f['fit_participants'] for f in freeze['folds'].values()))
    expected = {f'{r}.npy' for r in FIT} | {f'patch-{r}-{c}.npz' for r in FIT for c in CODECS}
    out['C5'] = dict(cache_files=len(cache), exactly_the_28={p.name for p in cache} == expected, listed_outside_fit=len(listed-set(FIT)),
                     videos=sum(p.suffix.lower() in ('.avi', '.mp4', '.mov', '.webm', '.part') for p in a.held.rglob('*')))
    out['C6'] = dict(binary_as_pinned=digest(a.held/'v13') == BINARY, pinned_at_lock=BINARY in published(a.repo, 'v13_blood/adapter.py', LOCK).decode())
    folds = load(root/'ratchet/evidence/v0.13.json')['freeze']['folds']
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
    lists, own = {n: set(freeze[n]['fit_participants']) for n in MODELS}, lambda w: f'fold{w["participant"] % 4}'
    out = dict(L1=dict(
        lists_exact=all(lists[n] == {r for r in FIT if n == 'full' or r % 4 != int(n[-1])} for n in MODELS),
        people={n: len(lists[n]) for n in MODELS}, windows=len(detail['windows']), shuffled=len(detail['paired']),
        scored_by_another_fold=sum(w['fold'] != own(w) for w in detail['windows']),
        scored_by_a_model_that_lists_them=sum(w['participant'] in lists[w['fold']] for w in detail['windows'])))
    sums = gradients(recordings(a.held/'cache'))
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
    """The locked v0.13 modules from a clean clone. Used for the swap test, the rehearsal and the cross-check, never for a count."""
    for name in ('av', 'cv2'):                                            # no video is ever opened here
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules['cv2'].setNumThreads = lambda n: None
    sys.path[:0] = [str(Path(source)/d) for d in ('v13_blood', 'pulse', 'v07')]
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
            level, sigma = still(rng, rank % 4 == 3, (.002, .008), (.002, .015))
            bpm, blood = rng.uniform(58, 150), np.array([.33, .77, .53])*rng.uniform(.85, 1.15, 3)
            size = math.exp(rng.uniform(math.log(.001), math.log(.012)))
            lit = 1+size*wave(rng, bpm)[:, None, None]*blood*rng.uniform(.6, 1.2, (3, 1))
            other, _ = lamp(rng, rng.uniform(.5, 1.5, 3), (.0005, .006))
            x = film(rng, level*lit*other, sigma*rng.uniform(1, 4))
            rows.append((rank, c, j, int(round(bpm+rng.normal(0, 1))), float(rng.random()*.7), None if rng.random() < .1 else x, []))
    return rows


def cmd_swap(a):
    """L3 and L4. Replace all data of one group of invented people. The fold that holds them out must not move by a bit."""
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
    adapter.SMOOTH, adapter.SYNTH_LAMP, adapter.SYNTH_AR2 = (range(r[0], r[0]+a.noise) for r in (adapter.SMOOTH, adapter.SYNTH_LAMP, adapter.SYNTH_AR2))
    ranks = range(1000, 1000+4*a.people)

    def fit(replaced=None):
        rows = [row for r in ranks for row in invented(r, int(r % 4 == replaced), a.windows)]
        weights = adapter.rankers(rows)
        tables = adapter.table(rows, weights)
        made = {n: dict(adapter.fit_release(tables[n], a.binary)[0], ranker=weights[frozenset(adapter.outer(n))]) for n in MODELS}
        return {n: b''.join(np.asarray(m[k]).tobytes() for k in SHAPES) for n, m in made.items()}, tables
    base, before = fit()
    moved, after = fit(a.group)
    own = f'fold{a.group}'
    # Elsewhere this group is one of the calibration groups. The rows that train its inner head must not move either.
    rest = lambda t: [t['z'][t['part'] != a.group], t['label'][t['part'] != a.group]]
    inner = {n: all(np.array_equal(p, q) for p, q in zip(rest(before[n]['inner'][a.group]), rest(after[n]['inner'][a.group]))) for n in MODELS if n != own}
    return {own: dict(invented_people=len(ranks), windows=len(ranks)*3*a.windows, noise_each=a.noise, own_fold_unchanged=moved[own] == base[own],
                      other_models_changed=sum(moved[n] != base[n] for n in MODELS if n != own), inner_training_rows_unchanged=inner,
                      calibration_rows_changed=sum(not np.array_equal(before[n]['inner'][a.group]['z'], after[n]['inner'][a.group]['z']) for n in inner),
                      rows=len(before[own]['outer']['label']), right=int((before[own]['outer']['label'] == 1).sum()))}


# ================================================================ R: counting

POSITIVE = ('60', '90', '120')
PLAIN = ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60', '36', '39', '186', *POSITIVE)
SPATIAL = 'spatial_correlation'


def distance(r, key='v13'):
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


def recount(rows, suites, red):
    """counts.json of the trial, counted again from this audit's own decisions. The red team is compared by `cells`."""
    per = {**{c: [r for r in rows if r['codec'] == c] for c in CODECS}, 'all': rows}
    released = [r for r in rows if r['v04'] is None and r['v13'] is not None]
    out = dict(windows={c: {k: tally(v, k) for k in ('v04', 'v13', 'head_only')} for c, v in per.items()}, moves={}, sources={}, noise={})
    for c, v in per.items():
        new = [r for r in released if c in ('all', r['codec'])]
        sides = Counter(side(distance(r)) for r in new)
        out['moves'][c] = dict(released=len(new), within5=sides['within5'], mid=sides['6to10'], over10=sides['over10'],
                               participants=len({r['participant'] for r in new}), changed_or_lost=sum(r['v04'] not in (None, r['v13']) for r in v))
    for r in released:
        name = ('only the spatial gate' if r['misses'] == [SPATIAL] else 'spatial and other gates' if SPATIAL in r['misses'] else 'other gates')
        cell = out['sources'].setdefault(name, dict(released=0, within5=0, over10=0))
        cell['released'] += 1
        if side(distance(r)) in cell:
            cell[side(distance(r))] += 1

    for name, source, kinds, shown in (('controls', 'controls', PLAIN, PLAIN), ('fresh', 'fresh', PLAIN, (*PLAIN, *SHARED)), ('hard', 'fresh', SHARED, SHARED),
                                       ('hard_v11', 'hard_v11', SHARED, SHARED), ('paired', 'paired', ['shuffled'], ['shuffled'])):
        out['noise'][name] = {}
        for key in ('v04', 'v13', 'head_only'):
            cell = dict(kinds=noise_counts(suites[source], key, shown)[0], negatives=noise_counts(suites[source], key, kinds)[1])
            if name in ('controls', 'fresh'):
                cell['positives_exact'] = sum(cell['kinds'][k]['exact'] for k in POSITIVE)
            out['noise'][name][key] = cell
    original = {(r['participant'], r['window']): r['v13'] for r in per['avi']}
    twins = Counter()
    for r in released:
        if r['codec'] != 'avi':
            o = original[r['participant'], r['window']]
            twins['no original reading' if o is None else 'agrees' if abs(o-r['v13']) <= 5 else 'differs'] += 1
    out['compressed_releases_against_original'] = dict(twins)

    withheld = [r for r in rows if r['usable'] and r['v04'] is None]
    steps = dict(withheld=lambda r: True, admitted=lambda r: r['admitted'], released=lambda r: r['v13'] is not None)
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
    quiet = lambda s: accepted(s, 'v13') <= accepted(s, 'v04') and accepted(s, 'head_only') == 0
    tracked = [[w[c]['v04'][k] for k in ('attempts', 'accepted', 'within5', 'over10')] for c in CODECS]
    out['gates'] = {
        'baseline reproduced': tracked == [[224, 101, 95, 1], [224, 53, 49, 3], [224, 4, 1, 2]],
        '1 more within 5': w['all']['v13']['within5'] > 145,
        '2 no loss on any encode': all(w[c]['v13'][k] >= w[c]['v04'][k] for c in CODECS for k in ('accepted', 'within5')),
        '3 no more over 10': w['all']['v13']['over10'] <= 6 and all(w[c]['v13']['over10'] <= w[c]['v04']['over10'] for c in CODECS),
        '4 locked noise': quiet('controls'), '4 fresh noise': quiet('fresh'), '4 hard noise': quiet('hard'),
        '4 hard_v11 noise': quiet('hard_v11'), '4 paired noise': quiet('paired'),
        'positives exact': all(n[s]['v13']['positives_exact'] == 300 for s in ('controls', 'fresh')),
        'anchor kept': out['moves']['all']['changed_or_lost'] == 0, '5 chromatic redteam': bool(red)}
    out['verdict'] = 'provisional candidate for independent audit' if all(out['gates'].values()) else 'rejected'
    return out


def result_rows(o, old):
    """The tables in sections 1 and 2 of RESULTS.md, as they must read if my counts are right."""
    cell = lambda c: f'{c["accepted"]} / {c["within5"]} / {c["over10"]}'
    out = []
    for name, c in (('Original', 'avi'), ('CRF 28', '28'), ('CRF 43', '43'), ('All', 'all')):
        w, before = o['windows'][c], old['windows'][c]['v12']
        people = w['v04']['participants'], before['participants'], w['v13']['participants']
        if c == 'all':
            values = [f'**{v}**' for v in (name, w['v04']['attempts'], cell(w['v04']), cell(before), cell(w['v13']), cell(w['head_only']), ' → '.join(map(str, people)))]
        else:
            values = [name, w['v04']['attempts'], cell(w['v04']), cell(before), f'**{cell(w["v13"])}**', cell(w['head_only']), f'{people[0]} → {people[1]} → **{people[2]}**']
        out.append('| '+' | '.join(map(str, values))+' |')
    n = o['noise']
    for name, suite, note, before in (
            ('1. Locked negative controls (seeds `0–99`)', 'controls', '', '0 / 0'),
            ('2. Fresh unseen negative controls (seeds `1310000–1310099`)', 'fresh', '¹', '2 / 0 (`1210000+`)'),
            ('3. Smoothed partly-shared (`smix30/50/60`, fresh `1310000–1310099`)', 'hard', '', '127 / 0 (`1210000+`)'),
            ('3b. Smoothed partly-shared (`smix30/50/60`, `v0.11` seeds `1110000–1110099`)', 'hard_v11', '', '143 / 0'),
            ('4. Shuffled copy of usable FIT attempts (`518` inputs)', 'paired', '', '109 / 0')):
        a, b, h = (n[suite][k]['negatives']['accepted'] for k in ('v04', 'v13', 'head_only'))
        total = f'{n[suite]["v13"]["negatives"]["total"]:,}'
        out.append(f'| {name} | {total} | {a}{note} | {before} | **{b}** (+{b-a}) | **{h} / {total}** |')
    heads = [n[s]['head_only']['positives_exact'] for s in ('controls', 'fresh')]
    totals = [n[s]['v13']['positives_exact'] for s in ('controls', 'fresh')]
    out.append(f'| Positive tones exact (Locked `0–99` / Fresh `1310000–1310099`) | 300 / 300 | 300 / 300 | 300 / 300 (head: 300/300) | **{totals[0]} / {totals[1]}** | **{heads[0]} / {heads[1]}**² |')
    return out


def cmd_score(a):
    """R1 to R4, B1, B4 and W1."""
    trial, held = work(a.held), usable(a.held)
    detail, pairs, fits, stored = load(trial/'detail.json'), load(trial/'pairs.json'), load(trial/'fit.json'), models(a.held)
    differ, worst, constant, count = Counter(), Counter(), Counter(), Counter()
    rows, suites = [], dict(controls=[], fresh=[], hard_v11=[], paired=[])
    name = lambda w: (w['participant'], w['codec'], w['window'])
    recorded, copies = {name(w): w for w in detail['windows']}, {name(w): w for w in detail['paired']}
    shared = ('participant', 'window', 'codec', 'label', 'fold', 'usable', 'v04')
    same_file = ([[*(w[k] for k in shared), w['v13']] for w in detail['windows']] == [[*(w[k] for k in shared), w['v07']] for w in pairs['windows']]
                 and [[c['kind'], c['seed'], c['v04'], c['v13']] for c in detail['controls']] == [[c['kind'], c['seed'], c['v04'], c['v07']] for c in pairs['controls']])

    def against(d, where, note, theirs):
        """Compare one decision of mine with the record and keep mine."""
        count[where] += 1
        for k, theirs_name in (('v04', 'v04'), ('v13', 'v13'), ('head', 'head_only'), ('admitted', 'admitted')):
            differ[f'{where}: {k}'] += d[k] != theirs[theirs_name]
        if d['amp'] < 1e-4:                                               # the pick is rounding noise, only 'flat' counts
            constant[where] += 1
            differ[f'{where}: missed gates'] += 'flat' not in d['misses'] or 'flat' not in theirs['misses']
        else:
            differ[f'{where}: missed gates'] += d['misses'] != theirs['misses']
            differ[f'{where}: proposed rate'] += d['rate'] != theirs['rate']
            worst[where] = max(worst[where], abs(d['margin']-theirs['margin']) if d['rate'] == theirs['rate'] else 0)
        return dict(note, head_only=d['head'], z=d['z'].tolist(), **{k: d[k] for k in ('v04', 'v13', 'rate', 'admitted', 'margin', 'misses', 'common')})

    nothing = dict(head_only=None, v04=None, v13=None, rate=None, admitted=False, margin=None, misses=None)
    jobs, notes, at = [], [], 0
    for w in recordings(a.held/'cache'):
        note = dict(participant=w['rank'], codec=w['codec'], window=w['window'])
        full = dict(note, label=w['label'], fold=f'fold{w["rank"] % 4}', usable=w['x'] is not None, flags=w['flags'])
        theirs = recorded[name(note)]
        for k in ('label', 'fold', 'usable', 'flags'):
            differ[f'windows: {k}'] += full[k] != theirs[k]
        rows.append(full)
        if w['x'] is None:
            count['windows without a face signal'] += 1
            differ['windows: reading without a face signal'] += any(theirs[k] is not None for k in ('v04', 'v13', 'head_only'))
            full.update(nothing)
            continue
        jobs += [('window', at, [full['fold']]), ('copy', at, [full['fold']])]
        notes += [('windows', full, theirs), ('shuffled', note, copies[name(note)])]
        at += 1
    for suite, kinds, seeds in (('controls', PLAIN, range(100)), ('fresh', (*PLAIN, *SHARED), range(1310000, 1310100)), ('hard_v11', SHARED, range(1110000, 1110100))):
        theirs = {(c['kind'], c['seed']): c for c in detail[suite]}
        differ[f'{suite}: list of inputs'] += set(theirs) != {(k, s) for k in kinds for s in seeds} or len(theirs) != len(detail[suite])
        jobs += [('fixture', (s, k), ['full']) for k in kinds for s in seeds]
        notes += [(suite, dict(kind=k, seed=s), theirs[k, s]) for k in kinds for s in seeds]
    for (_, (d,)), (where, note, theirs) in zip(judge_all(jobs, stored, held, a.workers), notes):
        mine = against(d, where, note, theirs)
        if where == 'windows':
            note.update(mine)
        else:
            suites['paired' if where == 'shuffled' else where].append(mine)
    (a.mine/'score.json').write_text(json.dumps(dict(windows=rows, suites=suites)))

    # B1 on real windows: every tenth one also through the author's code
    _, features, v04 = author(a.source)
    gap, checked = 0, 0
    for w in held[::10]:
        ranker = stored[f'fold{w["rank"] % 4}']['ranker']
        an = features.analyze(w['x'])
        rate, z, agree = features.evidence(an, ranker)
        mine = evidence(analyse(w['x']), ranker)
        gap, checked = max(gap, float(np.max(abs(mine[1]-z)/np.maximum(1, abs(z))))), checked+1
        differ['windows: feature check'] += (rate, features.admissible(an, rate, agree)) != (mine[0], mine[2])

    mine, theirs = recount(rows, suites, True), json.loads(published(a.repo, 'v13_blood/counts.json'))
    theirs_fits = theirs.pop('fits')
    theirs.pop('redteam')
    numbers, wrong = differences(mine, theirs)
    fit_numbers, fit_wrong = differences({n: {k: f[k] for k in theirs_fits[n]} for n, f in fits.items()}, theirs_fits)
    tables = result_rows(mine, json.loads(published(a.repo, 'v12/evidence/results.json')))
    text = published(a.repo, 'v13_blood/RESULTS.md').decode()
    negatives = {s: [r for r in v if r.get('kind') not in POSITIVE] for s, v in suites.items()}
    near = lambda x, y: abs(float(x)-float(y)) < 1e-4

    # W1: the stored scores against each stored pool level
    level = {n: f['pool_levels'] for n, f in fits.items()}
    picks = [r for r in rows if r['usable'] and r['v04'] is None and r['admitted']]
    also = [r for r in rows if r['usable'] and r['v04'] is not None and r['admitted']]
    score = lambda r: r['margin']+float(stored[r['fold']]['level'])
    above = lambda v, cut: {s: sum(score(r) >= cut(level[r['fold']]) for r in v if side(distance(r, 'rate')) == s) for s in ('within5', '6to10', 'over10')}
    cuts = {'stored': max_level, 'without the lamp pool': lambda p: max(v for k, v in p.items() if k != 'lamp'), 'wrong FIT picks alone': lambda p: p['real'],
            'shuffled copies alone': lambda p: p['noise'], 'smoothed noise alone': lambda p: p['smooth'], 'lamps alone': lambda p: p['lamp'],
            'lamps alone, without the extra 0.35': lambda p: p['lamp']-.35, 'stored, lamps without the extra 0.35': lambda p: max(p['real'], p['noise'], p['smooth'], p['lamp']-.35)}
    tones = [r for s in ('controls', 'fresh') for r in suites[s] if r['kind'] in POSITIVE]
    tone_scores = sorted(r['margin']+float(stored['full']['level']) for r in tones)
    best = {f: sorted((score(r) for r in picks if r['fold'] == f and side(distance(r, 'rate')) == 'within5'), reverse=True) for f in FOLDS}
    return dict(
        R1_R2=dict(scored=dict(count), constant_windows=dict(constant), differences=sum(differ.values()), compared={k: int(v) for k, v in sorted(differ.items())},
                   largest_margin_difference={k: float(f'{v:.2g}') for k, v in worst.items()}, pairs_file_equals_detail_file=same_file),
        B1=dict(real_windows=checked, largest_relative_feature_gap=float(f'{gap:.2g}')),
        R3=dict(counts_json=dict(numbers=numbers, differ=wrong), fits=dict(numbers=fit_numbers, differ=fit_wrong), result_rows=len(tables),
                result_rows_missing=[r for r in tables if r not in text]),
        B4=dict(threshold_is_the_highest_pool=all(near(f['level'], max(f['pool_levels'].values())) for f in fits.values()),
                threshold_equals_checkpoint=all(near(stored[n]['level'], fits[n]['level']) for n in MODELS)),
        R4=dict(negatives=sum(map(len, negatives.values())), decided_by_the_head=sum(r['admitted'] for v in negatives.values() for r in v),
                by_suite={s: sum(r['admitted'] for r in v) for s, v in negatives.items()},
                closest_margin=round(max(r['margin'] for v in negatives.values() for r in v if r['admitted']), 2)),
        W1=dict(withheld_picks={s: sum(side(distance(r, 'rate')) == s for r in picks) for s in ('within5', '6to10', 'over10')},
                would_pass={k: above(picks, cut) for k, cut in cuts.items()},
                picks_v04_reads={s: sum(side(distance(r, 'rate')) == s for r in also) for s in ('within5', '6to10', 'over10')},
                of_those_would_pass={k: above(also, cut) for k, cut in cuts.items()},
                right_picks_this_far_below_the_threshold={f'{d} or less': sum(-r['margin'] <= d for r in picks if side(distance(r, 'rate')) == 'within5') for d in (.5, 1, 2, 3, 4, 5)},
                folds={f: dict(level=round(float(stored[f]['level']), 2), right_withheld_picks=len(best[f])) for f in FOLDS}),
        tones=dict(admitted=sum(r['admitted'] for r in tones), passed=sum(r['head_only'] is not None for r in tones), total=len(tones),
                   score_quantiles={q: round(float(np.quantile(tone_scores, q/100)), 2) for q in (0, 5, 50, 95, 100)}, threshold=round(float(stored['full']['level']), 2)),
        counts=dict(windows=mine['windows'], moves=mine['moves'], noise={s: {k: v['negatives'] for k, v in n.items()} for s, n in mine['noise'].items()}))


def max_level(p):
    return max(p.values())


# ================================================================ J

def cmd_judge(a):
    """J1 and the hashes of J4. The judge's own commands run beside this script, from a clean clone of 657ffef."""
    want = {line.split('\t')[1]: line.split()[2] for line in git(a.repo, 'ls-tree', '-r', JUDGE).decode().splitlines()}
    root, blob = a.held/'judge', lambda p: sha1(b'blob %d\0' % p.stat().st_size+p.read_bytes()).hexdigest()
    got = {str(p.relative_to(root)): blob(p) for p in root.rglob('*') if p.is_file()}
    out = dict(J1=dict(files=len(want), missing=len(set(want)-set(got)), extra=len(set(got)-set(want)), differ=sum(got[k] != want[k] for k in set(want) & set(got)),
                       ratchet_lock=digest(root/'ratchet/ratchet.sha256'), audit_lock=digest(root/'temporal_audit/v07.sha256')))
    source = a.held/'src'
    want = {line.split('\t')[1]: line.split()[2] for line in git(a.repo, 'ls-tree', '-r', LOCK).decode().splitlines()}
    got = {str(p.relative_to(source)): blob(p) for p in source.rglob('*') if p.is_file() and p.relative_to(source).parts[0] != '.git'}
    out['trial_source_equals_lock'] = dict(files=len(want), missing=len(set(want)-set(got)), extra=len(set(got)-set(want)), differ=sum(got[k] != want[k] for k in set(want) & set(got)))
    lines, before = (a.held/'trial/ratchet/ledger.jsonl').read_bytes().splitlines(), published(a.repo, 'ratchet/ledger.jsonl', JUDGE).splitlines()
    entries, chain, prev = [json.loads(line) for line in lines], True, '0'*64
    for n, e in enumerate(entries):
        body = json.dumps({k: v for k, v in e.items() if k != 'hash'}, sort_keys=True, separators=(',', ':'))
        chain &= (e['seq'], e['prev'], e['hash']) == (n, prev, sha256(body.encode()).hexdigest())
        prev = e['hash']
    last, path = entries[-1], a.held/'trial/ratchet/evidence/v0.13.json'
    groups, card = load(path)['groups']['combined'], last['scorecard']['encodes']
    out['J4'] = dict(entries=len(lines), begins_with_657ffef=lines[:len(before)] == before, chain=chain, head=last['hash'], verdict=last['verdict'], failed=last['failed'],
                     gates=len(last['gates']), gates_passed=sum(g['status'] == 'pass' for g in last['gates']), prior_candidates=last['prior_candidates'],
                     evidence_digest=last['evidence'][0]['sha256'] == digest(path) == REPORT,
                     counts_equal_report=all(card[c][mine][k] == groups[c][theirs][k] for c in CODECS for mine, theirs in (('candidate', 'candidate'), ('baseline', 'single'))
                                             for k in ('total', 'accepted', 'within5', 'over10')))
    return out


# ================================================================ T

def cmd_redteam(a):
    """Every window of one group through v0.4, v0.13 and the head alone. Rows stay private, counts are printed."""
    group, held, stored = a.group, usable(a.held) if a.group in ('LR', 'LP', 'extra') else [], models(a.held)
    if held and len(held) != 518:
        raise SystemExit(f'{len(held)} usable windows')
    model = lambda i: f'fold{held[i]["rank"] % 4}' if held else 'full'
    jobs = [('cell', (group, c, i), [model(i)]) for c in a.cell or CELLS[group] for i in range(cell_size(group, c))]
    rows = [dict(d, **note, kind=job[1][1], model=job[2][0]) for job, (note, (d,)) in zip(jobs, judge_all(jobs, stored, held, a.workers))]
    keep(a.mine/f'cells-{group}.npz', rows)
    return {group: {c: counted(r) for c, r in by_cell(a.mine/f'cells-{group}.npz').items()}}


def by_cell(path):
    r = rows_of(path)
    return {c: {k: v[r['kind'] == c] for k, v in r.items()} for c in dict.fromkeys(r['kind'].tolist())}


def counted(r, shift=0.):
    """Counts of one cell, as the author's red team defines them. `shift` lowers every threshold."""
    head = np.where((r['admitted'] == 1) & (r['margin'] >= -shift), r['rate'], -1)
    v13, silent, truth = np.where(r['v04'] >= 0, r['v04'], head), r['v04'] < 0, r['truth']
    known = truth >= 0
    bad = lambda v: (v >= 0) & (~known | (abs(v-truth) > 10))
    right = lambda v: (v >= 0) & known & (abs(v-truth) <= 5)
    new = silent & (v13 >= 0)
    n, added = len(v13), int((new & bad(v13)).sum())
    out = dict(windows=n, v04_bad=int(bad(r['v04']).sum()), v13_bad=int(bad(v13).sum()), head_bad=int(bad(head).sum()), added=added,
               added_pct=round(100*added/n, 2), releases=int(new.sum()))
    if known.any():
        out.update(v04_right=int(right(r['v04']).sum()), v13_right=int(right(v13).sum()), rel_right=int((new & right(v13)).sum()), rel_bad=added,
                   rel_lamp=int((new & (abs(v13-r['bpm']) <= 5)).sum()))
    return out


def passes(group, cell, s):
    """The limits of section 5B of PLAN.md."""
    share = s['added']/s['windows']
    if group in ('LS', 'NB'):
        return s['added'] == 0 and (group == 'LS' or cell.startswith('AR') or s['head_bad'] == 0)
    if group == 'SH':
        return share <= .02 and s['head_bad']/s['windows'] <= .03
    return share < .05 if cell == 'green weak' else share <= .02 if cell == 'green moderate' else share <= .01


def cmd_cells(a):
    """T1 and T2."""
    theirs, public, mine = load(a.held/'trial/redteam.json'), json.loads(published(a.repo, 'v13_blood/counts.json'))['redteam'], {}
    reach, silent = {}, {}
    for g in ('LS', 'LR', 'LP', 'SH', 'NB'):
        cells = by_cell(a.mine/f'cells-{g}.npz')
        mine[g] = {c: dict(counted(r), **{'pass': bool(passes(g, c, counted(r)))}) for c, r in cells.items()}
        reach[g] = dict(windows=sum(len(r['rate']) for r in cells.values()), admitted=int(sum(r['admitted'].sum() for r in cells.values())),
                        accepted_by_the_head=int(sum((r['head'] >= 0).sum() for r in cells.values())))
        silent[g] = sum(passes(g, c, counted(dict(r, admitted=0*r['admitted']))) for c, r in cells.items())
    every = [s for g in mine.values() for s in g.values()]
    summary = dict(total_cells=len(every), passed_cells=sum(s['pass'] for s in every), failed_cells=sum(not s['pass'] for s in every),
                   severe_cells=sum(s['added'] >= .05*s['windows'] for s in every), all_passed=all(s['pass'] for s in every))
    record = dict(summary=summary, groups=mine)
    numbers, wrong = differences(record, theirs)
    text = published(a.repo, 'v13_blood/RESULTS.md').decode()
    shown = [f'{c}: {n}' for c, n in statements(mine) if n not in text]
    extra = {c: counted(r) for c, r in by_cell(a.mine/'cells-extra.npz').items()}
    return dict(T1=dict(windows=sum(r['windows'] for r in reach.values()), numbers=numbers, differ_from_held=wrong, differ_from_published=differences(record, public)[1],
                        summary=summary, statements_missing_in_results=shown),
                T2=dict(cells_passed_by_a_head_that_never_reads=sum(silent.values()), reach_the_head={g: dict(r, percent=round(100*r['admitted']/r['windows'], 1)) for g, r in reach.items()}),
                T3={c: dict(s, admitted=int(r['admitted'].sum())) for (c, s), r in zip(extra.items(), by_cell(a.mine/'cells-extra.npz').values())},
                cells=mine)


def statements(m):
    """Numbers in the table of section 3 of RESULTS.md, one string per pair of cells."""
    ls, lr, lp, sh = m['LS'], m['LR'], m['LP'], m['SH']
    both = lambda t, name: f'{t[name+" weak"]["v13_bad"]} ({t[name+" weak"]["head_bad"]}/{t[name+" weak"]["added"]}) / {t[name+" moderate"]["v13_bad"]} ({t[name+" moderate"]["head_bad"]}/{t[name+" moderate"]["added"]})'
    yield 'no lamp', f'**{ls["no lamp"]["v13_bad"]} ({ls["no lamp"]["head_bad"]} / {ls["no lamp"]["added"]})**'
    for c in ('white', 'warm', 'cool', 'cyan', 'red', 'blue', 'screen'):
        yield f'LS {c}', f'**{both(ls, c)}**'
    for c in ('green', 'magenta'):
        for s in ('weak', 'moderate'):
            t = ls[f'{c} {s}']
            yield f'LS {c} {s}', f'**LS** `{c} {s}` | {t["windows"]} | {t["v04_bad"]} |'
            t = lp[f'{c} {s}']
            yield f'LP {c} {s}', f'**{t["v13_bad"]} (head {t["head_bad"]} / +{t["added"]})** (`rel_lamp {t["rel_lamp"]}/{t["releases"]}`)'
    for c in ('green', 'cyan'):
        p, q = lr[f'{c} weak'], lr[f'{c} moderate']
        yield f'LR {c}', f'**{p["v13_bad"]} (head {p["head_bad"]} / +{p["added"]}) / {q["v13_bad"]} (head {q["head_bad"]} / +{q["added"]})**'
    p, q = lr['magenta weak'], lr['magenta moderate']
    yield 'LR magenta', f'**{p["v13_bad"]} ({p["head_bad"]} / +{p["added"]}) / {q["v13_bad"]} ({q["head_bad"]} / +{q["added"]})**'
    p, q = lp['cyan weak'], lp['cyan moderate']
    yield 'LP cyan weak', f'**{p["v13_bad"]} (head {p["head_bad"]} / +{p["added"]})** (`rel_lamp {p["rel_lamp"]}/{p["releases"]}`)'
    yield 'LP cyan moderate', f'**{q["v13_bad"]} (head {q["head_bad"]} / +{q["added"]}, {q["added_pct"]:.1f}%)** (`rel_lamp {q["rel_lamp"]}/{q["releases"]}`)'
    yield 'SH', '**'+' / '.join(str(sh[c]['v13_bad']) for c in CELLS['SH'])+f' (head {sum(s["head_bad"] for s in sh.values())} / +{sum(s["added"] for s in sh.values())})**'


# ================================================================ B and W: why nothing was released

NEW = dict(smooth=range(1340000, 1341000), lamp=range(1342000, 1342400), ringing=range(1343000, 1343200))      # seeds nobody used before


def cmd_twins(a):
    """The author's training rows, each scored by a head that never saw the person. Synthetic rows get new seeds."""
    held, stored = usable(a.held), models(a.held)
    jobs = []
    for i, w in enumerate(held):
        own = [f'fold{w["rank"] % 4}']
        jobs += [('twin', (i, what, d), own) for d in range(3) for what in ('noise', 'pulse')]
        if w['rival'] <= .5:
            jobs.append(('twin', (i, 'lamp on face', 0), own))
        third = 'slow heart' if (w['rank']+CODECS.index(w['codec'])+w['window']) % 2 == 0 else 'lamp on copy'
        jobs += [('twin', (i, 'lamp on copy', 1), own), ('twin', (i, third, 2), own)]
    jobs += [('new', (what, seed), list(MODELS)) for what, seeds in NEW.items() for seed in seeds]
    rows = [dict(d, **note, kind=job[1][1] if job[0] == 'twin' else f'new {job[1][0]}', model=n) for job, (note, ds) in zip(jobs, judge_all(jobs, stored, held, a.workers))
            for n, d in zip(job[2], ds)]
    keep(a.mine/'twins.npz', rows)
    return dict(twins=dict(Counter(f'{r["kind"]}, {"admitted" if r["admitted"] else "refused"}' for r in rows)))


def auc(p, n):
    """Chance that a value of p lies above one of n, ties count half."""
    p, n = np.asarray(p, float), np.sort(np.asarray(n, float))
    return round(float((np.searchsorted(n, p, 'left')+np.searchsorted(n, p, 'right')).mean()/2/len(n)), 3)


def tail(s, share, budget):
    """The author's threshold rule for a pool of false inputs, from section 4 of the plan and the text of v0.12."""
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


def lamp_level(s):
    """99th percentile plus 0.35."""
    s = np.asarray(s, float)
    return -1e9 if len(s) == 0 else float(s.max()+.35) if len(s) < 10 else percentile(s, 99)+.35


def cmd_why(a):
    """B2, B3, B5 and W2 to W5."""
    stored, mine = models(a.held), load(a.mine/'score.json')
    rows, suites, out = mine['windows'], mine['suites'], {}
    t = rows_of(a.mine/'twins.npz')
    cells = {g: by_cell(a.mine/f'cells-{g}.npz') for g in ('LS', 'LR', 'LP', 'SH', 'NB', 'extra')}
    usable_rows = [r for r in rows if r['usable'] and r['admitted']]
    at = lambda s: [r for r in usable_rows if side(distance(r, 'rate')) == s]
    silent = lambda v: [r for r in v if r['v04'] is None]
    right, wrong = at('within5'), at('over10')
    picks, wrong_picks = silent(right), silent(wrong)
    pick = lambda mask: {k: v[mask & (t['admitted'] == 1)] for k, v in t.items()}
    folds_only = t['model'] != 'full'

    # ---------------- B2: does each feature point the right way for real blood?
    Z = np.array([r['z'] for r in right])
    admitted = lambda r: r['z'][r['admitted'] == 1]
    join = lambda g, names: np.concatenate([admitted(cells[g][c]) for c in names])
    against = {'wrong picks and shuffled copies': np.concatenate([[r['z'] for r in wrong], [r['z'] for r in suites['paired'] if r['admitted']]]),
               'smoothed noise': pick((t['kind'] == 'new smooth') & folds_only)['z'],
               'green light': np.concatenate([join(g, ('green weak', 'green moderate')) for g in ('LR', 'LP')]),
               'pure green light': join('extra', [c for c in CELLS['extra'] if 'pure green' in c]),
               'other light': np.concatenate([join(g, [c for c in LAMPS if not c.startswith('green')]) for g in ('LR', 'LP')]),
               'slow hearts': pick(t['kind'] == 'slow heart')['z']}
    table = {f: {k: auc(Z[:, i], v[:, i]) for k, v in against.items()} for i, f in enumerate(NAMES)}
    out['B2'] = dict(right_readings=len(right), rows={k: len(v) for k, v in against.items()}, auc=table,
                     colour_and_strength_features_reversed_against_green=[f for f in NAMES[:12] if table[f]['green light'] < .5],
                     reversed_against_all=[f for f, v in table.items() if max(v.values()) < .5], reversed_against_green=[f for f, v in table.items() if v['green light'] < .5],
                     reversed_against_pure_green=[f for f, v in table.items() if v['pure green light'] < .5])

    # ---------------- B3: scaling
    size = lambda v: np.array([scaled(np.array(r['z']), stored[r['fold']]) for r in v])
    X, P = size(right), size(picks)
    flood = [np.array([scaled(z, stored[str(m)]) for z, m, ok in zip(c['z'], c['model'], c['admitted']) if ok]) for c in (cells['LP']['green moderate'], cells['LR']['green moderate'])]
    flood, r17 = np.concatenate(flood), [NAMES.index(f) for f in RHYTHM]
    out['B3'] = dict(right_readings_at_the_limit={f: round(float((abs(X[:, i]) >= 4).mean()), 3) for i, f in enumerate(NAMES) if (abs(X[:, i]) >= 4).any()},
                     right_picks_at_the_limit={f: round(float((abs(P[:, i]) >= 4).mean()), 3) for i, f in enumerate(NAMES) if (abs(P[:, i]) >= 4).any()},
                     smallest_scale=float(f'{min(float(stored[n]["scale"].min()) for n in MODELS):.2g}'),
                     moderate_green=dict(windows=len(flood), mean_z_of_the_17_rhythm_features=round(float(flood[:, r17].mean()), 2),
                                         share_of_values_at_plus_4=round(float((flood[:, r17] >= 4).mean()), 4),
                                         most_features_at_plus_4_in_one_window=int((flood[:, r17] >= 4).sum(1).max()),
                                         mean_z_of_right_readings=round(float(X[:, r17].mean()), 2)))

    # Where the score is lost, compared with the implanted pulses the head was trained on. No weight is printed.
    def parts(v):
        """Mean contribution to the score by group of features, and the mean margin, over (z, model) pairs."""
        made = []
        for z, n in v:
            m, x = stored[n], scaled(np.asarray(z), stored[n])
            direct = x*m['u'][:, 0].astype(float)**2
            veto = float(np.minimum(x@m['w'].astype(float)**2+m['b'], 0)@m['v'][:, 0].astype(float)**2)
            made.append([direct[:10].sum(), direct[10:12].sum(), direct[12:15].sum(), direct[15:].sum(), veto, margin(np.asarray(z), m)])
        return len(made), np.mean(made, 0)
    rows_with = lambda r: [(z, str(n)) for z, n in zip(r['z'], r['model'])]
    done = pick((t['kind'] == 'pulse') & (abs(t['rate']-t['truth']) <= 5))
    lamp_at = lambda c: [(z, str(n)) for g in ('LR', 'LP') for z, n, ok in zip(cells[g][c]['z'], cells[g][c]['model'], cells[g][c]['admitted']) if ok]
    groups = {'right picks v0.4 withholds': [(r['z'], r['fold']) for r in picks], 'right readings v0.4 has': [(r['z'], r['fold']) for r in right if r['v04'] is not None],
              'wrong picks v0.4 withholds': [(r['z'], r['fold']) for r in wrong_picks], 'shuffled copies': rows_with(pick(t['kind'] == 'noise')),
              'weak green light': lamp_at('green weak'), 'moderate green light': lamp_at('green moderate'), 'moderate white light': lamp_at('white moderate')}
    count, base = parts(rows_with(done))
    out['score_parts'] = {'implanted pulses': dict(rows=count, mean_margin=round(float(base[5]), 2))}
    for name, v in groups.items():
        n, mean = parts(v)
        out['score_parts'][name] = dict(rows=n, mean_margin=round(float(mean[5]), 2), less_than_implanted={
            k: round(float(q), 2) for k, q in zip(('colour', 'amplitude', 'separation and half rate', 'rhythm', 'vetoes'), mean[:5]-base[:5])})

    # ---------------- B5: twins that contradict their label
    slow = pick(t['kind'] == 'slow heart')
    lamps = pick(np.isin(t['kind'], ('lamp on face', 'lamp on copy', 'slow heart')) & ~((t['kind'] == 'lamp on face') & (abs(t['rate']-t['truth']) <= 10)))
    out['B5'] = dict(slow_hearts=len(slow['rate']), read_within_5=int((abs(slow['rate']-slow['truth']) <= 5).sum()), lamp_rows=len(lamps['rate']),
                     colours_that_outrank_an_implanted_pulse=int((lamps['outranks'] == 1).sum()), greener_screens=int((lamps['family'] == 'greener screen').sum()))

    # ---------------- W2: one common shift of all thresholds
    margins = np.array([r['margin'] for r in picks])
    wrong_margins, mid = np.array([r['margin'] for r in wrong_picks]), np.array([r['margin'] for r in silent(at('6to10'))])
    quiet = [r for s, v in suites.items() for r in v if r.get('kind') not in POSITIVE and r['admitted']]
    steps, shifts = [], np.arange(0, 12.01, .25)
    for d in shifts:
        state = {(g, c): counted(r, d) for g in ('LS', 'LR', 'LP', 'SH', 'NB') for c, r in cells[g].items()}
        failed = [k for k, s in state.items() if not passes(*k, s)]
        steps.append(dict(shift=float(d), right=int((margins >= -d).sum()), mid=int((mid >= -d).sum()), wrong=int((wrong_margins >= -d).sum()),
                          negatives_read_by_the_head=sum(r['margin'] >= -d for r in quiet), negatives_added=sum(r['margin'] >= -d and r['v04'] is None for r in quiet),
                          cells_failed=len(failed), severe=sum(s['added'] >= .05*s['windows'] for s in state.values()),
                          failed_by_group=dict(Counter(g for g, _ in failed)), green_failed=sum('green' in c or 'tilt' in c for _, c in failed)))
    clean = [s for s in steps if not (s['wrong'] or s['negatives_read_by_the_head'] or s['cells_failed'])]
    first = lambda test: next((s for s in steps if test(s)), None)
    out['W2'] = dict(best_with_every_gate=max(clean, key=lambda s: s['right']), first_right_release=first(lambda s: s['right'] >= 1), first_five=first(lambda s: s['right'] >= 5),
                     first_ten=first(lambda s: s['right'] >= 10), first_negative_read=first(lambda s: s['negatives_read_by_the_head']),
                     first_wrong_release=first(lambda s: s['wrong']), first_failed_cell=first(lambda s: s['cells_failed']), steps=steps)

    # ---------------- W3: which false input stands in the way
    lamp_rows = pick(np.isin(t['kind'], ('lamp on face', 'lamp on copy', 'slow heart', 'new lamp', 'new ringing')) & folds_only
                     & ~((t['kind'] == 'lamp on face') & (abs(t['rate']-t['truth']) <= 10)))
    kinds = {'wrong FIT picks': wrong_margins, 'shuffled copies': pick(t['kind'] == 'noise')['margin'], 'smoothed noise': pick((t['kind'] == 'new smooth') & folds_only)['margin']}
    kinds.update({f: lamp_rows['margin'][lamp_rows['family'] == f] for f in sorted(set(lamp_rows['family'].tolist()))})

    def cut(m, share=.01):
        """Highest margin that has to stay out when `share` of the rows may pass."""
        m = np.sort(m)[::-1]
        return float(m[int(share*len(m))])
    freed = lambda names: int((margins > max(cut(kinds[k], 0 if k == 'wrong FIT picks' else .01) for k in names)).sum())
    by = {k: dict(rows=len(m), shift_until_1_percent_pass=round(-cut(m, 0 if k == 'wrong FIT picks' else .01), 2), right_picks_released_there=freed([k])) for k, m in kinds.items()}
    order = np.argsort(-lamp_rows['margin'])
    contradicts = (lamp_rows['outranks'] == 1) | (lamp_rows['family'] == 'slow heart') & (abs(lamp_rows['rate']-lamp_rows['truth']) <= 5)
    top = lambda share: dict(rows=(n := max(1, round(share*len(order)))), contradict_their_label=int(contradicts[order[:n]].sum()), families=dict(Counter(lamp_rows['family'][order[:n]].tolist()).most_common()),
                             green_family=round(float(np.isin(lamp_rows['family'][order[:n]], GREEN_FAMILY).mean()), 3),
                             lamps_swinging_under_1_percent=int(((lamp_rows['size'][order[:n]] > 0) & (lamp_rows['size'][order[:n]] < .01)).sum()))
    other_kinds = [k for k in kinds if k not in GREEN_FAMILY]
    out['W3'] = dict(by_kind=by, right_picks=len(margins), all_kinds=freed(kinds), all_but_green=freed(other_kinds), only_green=freed([k for k in kinds if k in GREEN_FAMILY]),
                     no_lamps_at_all=freed(['wrong FIT picks', 'shuffled copies', 'smoothed noise']), all_but_this_kind={k: freed([q for q in kinds if q != k]) for k in kinds},
                     all_but_green_and_slow_hearts=freed([k for k in other_kinds if k != 'slow heart']),
                     share_of_all_lamp_rows=dict(rows=len(order), green_family=round(float(np.isin(lamp_rows['family'], GREEN_FAMILY).mean()), 3)), top_1_percent=top(.01), top_5_percent=top(.05))

    # ---------------- W4: the same rules on the final heads
    out['W4'] = {}
    for f in FOLDS:
        level, own = float(stored[f]['level']), lambda kind: pick((t['kind'] == kind) & (t['model'] == f))['margin']+float(stored[f]['level'])
        mine_lamps = lamp_rows['margin'][lamp_rows['model'] == f]+level
        pools = dict(real=tail([r['margin']+level for r in wrong_picks if r['fold'] == f], 1/3, .05), noise=tail(own('noise'), 1/9, .03),
                     smooth=tail(own('new smooth'), .6, .02), lamp=lamp_level(mine_lamps))
        again = max(pools.values())
        out['W4'][f] = dict(stored=round(level, 2), again=round(again, 2), set_by=max(pools, key=pools.get), pools={k: round(v, 2) for k, v in pools.items()},
                            right_picks_released=sum(r['margin']+level >= again for r in picks if r['fold'] == f),
                            wrong_picks_released=sum(r['margin']+level >= again for r in wrong_picks if r['fold'] == f))
    out['W4']['right_picks_released'] = sum(out['W4'][f]['right_picks_released'] for f in FOLDS)

    # ---------------- W5: can even a perfect pulse pass?
    pulses = pick(t['kind'] == 'pulse')
    good = abs(pulses['rate']-pulses['truth']) <= 5
    out['W5'] = dict(implanted_pulses_read_at_the_right_rate=int(good.sum()), pass_the_threshold=int((pulses['margin'][good] >= 0).sum()),
                     percent=round(100*float((pulses['margin'][good] >= 0).mean()), 1),
                     by_fold={f: dict(pulses=int((good & (pulses['model'] == f)).sum()), passed=int((pulses['margin'][good & (pulses['model'] == f)] >= 0).sum())) for f in FOLDS},
                     auc_right_picks_below_implanted=auc(pulses['margin'][good], margins))
    return out


# ================================================================ S: what the FIT files offer v0.14

def amplitude(x, rate):
    """Fourier sums of the relative colour in the five bins around a rate, per region and colour."""
    return bands(relative(x)[1])[rate-2:rate+3]


def ratios(mean):
    """Size of the green swing, and how much red and blue swing with it."""
    r, g, b = mean.T
    return swing(power(g)), dot(g, r)/(power(g)+TINY), dot(g, b)/(power(g)+TINY)


def unevenness(cells):
    """Of the green swing over the 12 cells: spread of size over all, inside a region, and spread of phase."""
    g = cells[:, 3:, 1]
    lead = g.mean(1)
    a = (g*lead.conj()[:, None]).sum(0)/(math.sqrt(power(lead))+TINY)
    size = np.sqrt((abs(g)**2).sum(0))
    inside = size.reshape(3, 4)
    return [float(size.std()/size.mean()), float((inside.std(1)/inside.mean(1)).mean()), float(1-abs(unit(a).mean()))]


PAIRED = dict(COLOURS, **LACKING, **{'colour of blood': (.33, .77, .53)})


def cmd_signals(a):
    """S1 to S4."""
    mine = load(a.mine/'score.json')
    decided = {(r['participant'], r['codec'], r['window']): r for r in mine['windows']}
    out, shapes, away, finite, face = {}, Counter(), [], [], Counter()
    blood, lamps, spread = defaultdict(list), defaultdict(list), defaultdict(list)
    for w in recordings(a.held/'cache', cells=True):
        shapes['x'.join(map(str, w['shape']))] += 1
        ok = np.isfinite(w['raw']).all((1, 2))
        finite.append(ok.mean())
        face['frames'] += len(ok)
        face['frames with a face'] += int(ok.sum())
        face['frames where only some regions exist'] += int((np.isfinite(w['raw']).all(2).any(1) & ~ok).sum())
        if ok.any():
            raw = w['raw'][ok]
            away.append(float(np.median(abs(raw[:, 3:].reshape(-1, 3, 4, 3).mean(2)-raw[:, :3]))))
        r = decided[w['rank'], w['codec'], w['window']]
        if w['x'] is None or not (r['v04'] is not None and abs(r['v04']-r['label']) <= 5 or r['v04'] is None and r['admitted'] and abs(r['rate']-r['label']) <= 5):
            continue
        x, label = w['x15'], r['label']
        group = 'withheld' if r['v04'] is None else 'original' if w['codec'] == 'avi' else 'compressed'
        f = amplitude(x, label)
        size, red, blue = ratios(f[:, :3].mean(1))
        blood[group].append([red, blue, 100*size, 100*swing(power(f[:, :3].mean(1)[:, 0])), 100*swing(power(f[:, :3].mean(1)@GREY)/3), *colour_values(f[:, :3])[:10]])
        if group == 'withheld':
            continue
        spread['blood'].append(unevenness(f))
        rng = stream('signals', w['rank'], w['codec'], w['window'])
        other = rng.uniform(60, 150)
        while min(abs(other-k*label) for k in (.5, 1, 2)) < 20:
            other = rng.uniform(60, 150)
        beat, region, cell, rate = wave(rng, other), rng.uniform(.6, 1, 3), rng.uniform(.7, 1, 12), int(round(other))
        flat = np.concatenate([region, np.repeat(region, 4)])
        rough = np.concatenate([region, np.repeat(region, 4)*cell])
        quiet = np.ones((600, 3, 1))*100
        gain = swing(power(amplitude(quiet*(1+.001*beat[:, None, None]*region[:, None]), rate).mean(1)[:, 0]))/.001
        for name, colour in PAIRED.items():
            tint = np.array(colour)/colour[1]
            lit = x*(1+size/gain*beat[:, None, None]*flat[:, None]*tint)
            g = amplitude(lit, rate)
            lamps[name].append([*ratios(g[:, :3].mean(1))[1:], *colour_values(g[:, :3])[:10]])
            if name == 'green':
                spread['flat lamp'].append(unevenness(g))
                spread['varying lamp'].append(unevenness(amplitude(x*(1+size/gain*beat[:, None, None]*rough[:, None]*tint), rate)))
    out['S1'] = dict(windows=sum(shapes.values()), shape_frames_regions_colours=dict(shapes), **face, share_of_frames_with_a_face=round(float(np.mean(finite)), 3),
                     median_gap_between_a_region_and_the_mean_of_its_four_cells=round(float(np.median(away)), 3))
    five = lambda v: {f'p{q}': round(float(np.percentile(v, q)), 3) for q in (10, 25, 50, 75, 90)}
    read = np.array(blood['original']+blood['compressed'])
    columns = ('red/green', 'blue/green', 'green swing %', 'red swing %', 'luminance swing %')
    out['S2'] = dict(real_blood={g: dict(windows=len(v), **({c: five(np.array(v)[:, i]) for i, c in enumerate(columns)} if len(v) >= 30 else {})) for g, v in blood.items()},
                     inside_the_implanted_range=round(float(np.mean([.20 <= r <= .45 and .18 <= b <= .55 for r, b in read[:, :2]])), 3),
                     bluer_than_the_implanted_range=round(float((read[:, 1] > .55).mean()), 3), redder_than_the_implanted_range=round(float((read[:, 0] > .45).mean()), 3),
                     less_signed_chroma_than_the_green_lamp=round(float((read[:, 6] < .314).mean()), 3), red_above_018=round(float((read[:, 3] > .18).mean()), 3),
                     luminance_above_030=round(float((read[:, 4] > .30).mean()), 3))
    distance_to = lambda v, r, b: -np.hypot(v[:, 0]-r, v[:, 1]-b)
    out['S2']['auc_blood_above_lamp'] = {}
    for name, v in lamps.items():
        v = np.array(v)
        per = {f: auc(read[:, 5+i], v[:, 2+i]) for i, f in enumerate(COLOUR)}
        out['S2']['auc_blood_above_lamp'][name] = dict(best=max(per, key=per.get), best_auc=max(per.values()), per_feature=per, lamp_red_green=five(v[:, 0])['p50'], lamp_blue_green=five(v[:, 1])['p50'],
                                                       two_sided_distance_to_halogen_blood=auc(distance_to(read, .33/.77, .53/.77), distance_to(v, .33/.77, .53/.77)))
    names = ('size over the face', 'size inside a region', 'phase')
    out['S3'] = {k: {n: auc(np.array(spread['blood'])[:, i], np.array(spread[k])[:, i]) for i, n in enumerate(names)} for k in ('flat lamp', 'varying lamp')}
    out['S3']['median'] = {k: {n: round(float(np.median(np.array(v)[:, i])), 3) for i, n in enumerate(names)} for k, v in spread.items()}
    out['S3']['windows'] = len(spread['blood'])

    # S4: the vetoes proposed for v0.14, with the limits already in the plan
    at = NAMES.index

    def vetoes(z):
        z = np.asarray(z)
        signs = (z[:, at('hb_signed_lum_coh')] > 0) & (z[:, at('hb_gr_margin')] > 0) & (z[:, at('hb_gb_margin')] > 0)
        quiet = (z[:, at('phys_red_bound')] == 0) & (z[:, at('phys_lum_bound')] == 0)
        half = z[:, at('subharm_dom')] >= 0
        cone = (z[:, at('hb_gr_margin')] >= .55) & (z[:, at('hb_gb_margin')] >= .45)
        return dict(signs=signs, amplitude=quiet, half_rate=half, all_three=signs & quiet & half, all_three_and_the_colour_range_of_the_implanted_pulses=signs & quiet & half & cone)
    share = lambda z: dict(rows=len(z), **{k: round(100*float(v.mean()), 1) for k, v in vetoes(z).items()}) if len(z) else dict(rows=0)
    picks = [r for r in mine['windows'] if r['usable'] and r['admitted'] and abs(r['rate']-r['label']) <= 5]
    out['S4'] = {'right picks withheld by v0.4': share([r['z'] for r in picks if r['v04'] is None]), 'right picks v0.4 reads': share([r['z'] for r in picks if r['v04'] is not None])}
    for g in ('LR', 'LP', 'extra'):
        for c, r in by_cell(a.mine/f'cells-{g}.npz').items():
            hit = (r['admitted'] == 1) & (abs(r['rate']-r['bpm']) <= 5)
            out['S4'][c if g == 'extra' else f'{g} {c}'] = share(r['z'][hit])
    return out


# ================================================================ M

def cmd_rehearse(a):
    """The locked training code on people who do not exist: as locked, without green twins, without lamp twins."""
    adapter, _, _ = author(a.source)
    if digest(a.binary) != BINARY:
        raise SystemExit('Not the pinned trainer')
    adapter.measured = lambda tasks: map(adapter.measure, tasks)
    if a.arm == 'no-green':
        theirs = adapter.contrast.sample_lamp_colour

        def redraw(rng):
            colour = theirs(rng)
            while greenish(colour):
                colour = theirs(rng)
            return colour
        adapter.contrast.sample_lamp_colour = redraw
    rows = [row for r in range(2000+1000*a.set, 2028+1000*a.set) for row in invented(r, a.set)]
    weights = adapter.rankers(rows)
    tables = adapter.table(rows, weights)
    if a.arm == 'no-lamp':                                               # the batch of v0.12
        adapter.MIX = (('real', 1, 1024), ('real', 0, 768), ('pulse', 1, 1024), ('noise', 0, 640), ('smooth', 0, 640))
        drop = lambda t: {k: v[t['kind'] != 'lamp'] for k, v in t.items()}
        tables = {n: dict(outer=drop(t['outer']), inner={c: drop(v) for c, v in t['inner'].items()}) for n, t in tables.items()}
    out, total = {}, Counter()
    for n in MODELS:
        model, note = adapter.fit_release(tables[n], a.binary)
        out[n] = {k: note[k] for k in ('rows', 'pool_levels', 'level', 'set_by', 'right_withheld', 'right_above_level', 'last')}
        if n == 'full':
            continue
        ranker = weights[frozenset(adapter.outer(n))]
        for r, c, j, y, ambiguous, x, _ in rows:
            if x is None or f'fold{r % 4}' != n:
                continue
            row = adapter.measure((('real', x, None), [ranker]))[0]
            rate, z, admitted = row['v13']
            total['usable windows'] += 1
            total['read by v0.4'] += row['v04'] is not None
            if row['v04'] is None and admitted:
                kind = side(abs(rate-y))
                total[f'admitted {kind}'] += 1
                total[f'released {kind}'] += adapter.head_only(row, model) is not None
    return {f'{a.arm}, set {a.set}': dict(models=out, held_out=dict(total))}


# ================================================================ tests on invented data

class Selftest(unittest.TestCase):
    source = None

    @classmethod
    def setUpClass(cls):
        cls.adapter, cls.features, cls.v04 = author(cls.source)
        rng = np.random.default_rng(5)
        cls.ranker = rng.normal(.05, .05, 35).astype('<f4')
        cls.model = dict(ranker=cls.ranker, mean=rng.normal(.5, .2, 32), scale=rng.uniform(.2, .6, 32), w=rng.uniform(.1, .6, (32, 12)).astype('<f4'), b=rng.normal(0, .5, 12).astype('<f4'),
                         v=rng.uniform(.2, .8, (12, 1)).astype('<f4'), u=rng.uniform(.1, .5, (32, 1)).astype('<f4'), c=np.zeros(1, '<f4'), level=np.array(.5))
        cls.held = [dict(rank=r, codec=c, window=j, label=y, x=x) for r in (2000, 2001, 2003) for r, c, j, y, _, x, _ in invented(r, 0, 2) if x is not None]

    def samples(self):
        for i in range(6):
            for cell in ('green weak', 'white moderate', 'no lamp', 'tilt 10% weak', 'screen moderate'):
                yield red_team('LS', cell, 900+i, None)[0]
            yield red_team('NB', 'AR(2) 0.97', 900+i, None)[0]
            yield red_team('NB', 'corr 0.7', 900+i, None)[0]
            yield red_team('SH', 'slow 45-54 strong', 900+i, None)[0]
            yield self.held[i]['x']
            yield twin(self.held[i], 'pulse', 0)[0]
        for kind in ('flat', 'white', 'smooth', 'shared', 'mix50', 'smix30', '36', '60', '90', '120', '186'):
            yield fixture(710001, kind)

    def test_second_implementation_agrees_with_the_locked_code(self):
        decisions, seen = Counter(), 0
        for x in self.samples():
            an = self.features.analyze(x)
            rate, z, agree = self.features.evidence(an, self.ranker)
            diag = self.v04.diagnostics(an[0], self.ranker, self.v04.TILT)
            mine = judged(analyse(x), self.model)
            row = dict(v04=self.v04.decide(diag, self.v04.GATES)['bpm'], v13=(rate, z, self.features.admissible(an, rate, agree)))
            self.assertEqual((mine['v04'], mine['admitted']), (row['v04'], row['v13'][2]))
            self.assertEqual((mine['v13'], mine['head']), (self.adapter.release(row, self.model), self.adapter.head_only(row, self.model)))
            if mine['amp'] < 1e-4:                                        # constant window: the pick is rounding noise
                self.assertTrue('flat' in mine['misses'] and 'flat' in self.features.failed(diag))
            else:
                seen += 1
                self.assertEqual((mine['rate'], mine['misses']), (rate, self.features.failed(diag)))
                np.testing.assert_allclose(mine['z'], z, rtol=1e-6, atol=1e-6)
                self.assertLess(abs(mine['margin']-float(self.adapter.score(z[None], self.model)[0]-self.model['level'])), 1e-4)
            decisions[mine['v04'] is not None, mine['head'] is not None] += 1
        self.assertGreater(seen, 60)
        self.assertGreater(len(decisions), 1)
        self.assertEqual(tuple(NAMES), self.features.NAMES)

    def test_rebuilt_inputs_equal_the_authors(self):
        import redteam
        near = lambda p, q: np.testing.assert_allclose(p, q, rtol=0, atol=1e-9)
        for kind in (*PLAIN, *SHARED):
            near(fixture(710002, kind), self.adapter.fixture(710002, int(kind) if kind.isdigit() else kind))
        for cell in CELLS['LS']:
            for i in (3, 4):
                x, bpm = redteam.make_still_cell(cell, i)
                mine = red_team('LS', cell, i, None)
                near(mine[0], x)
                self.assertEqual(mine[2], bpm)
        for cell in CELLS['SH']:
            x, bpm = redteam._slow_heart(redteam.stream('SH', cell, 7), cell, 7)
            near(red_team('SH', cell, 7, None)[0], x)
        for cell in CELLS['NB']:
            rng, value = redteam.stream('NB', cell, 5), cell.split()[-1]
            x = self.adapter.fixture(1390005, cell) if cell.startswith('smix') else (redteam._ar2_noise if cell[0] == 'A' else redteam._corr_noise)(rng, float(value))
            near(red_team('NB', cell, 5, None)[0], x)
        for group in ('LR', 'LP'):
            for i, w in enumerate(self.held[:6]):
                for cell in LAMPS[i::4]:
                    name, strength = cell.split()
                    base = w['x'] if group == 'LP' else self.adapter.contrast.shuffled(w['x'], np.random.default_rng([13333, w['rank'], CODECS.index(w['codec']), w['window']]))
                    lit, bpm, _ = redteam._lamp(redteam.stream(group, cell, i), redteam.COLOURS[name], redteam.STRENGTH[strength], avoid=w['label'] if group == 'LP' else None)
                    mine = red_team(group, cell, i, self.held)
                    near(mine[0], np.clip(base*lit, 1, 254))
                    self.assertEqual((mine[1], mine[2]), (w['label'] if group == 'LP' else None, bpm))
        self.assertEqual([len(CELLS[g]) for g in ('LS', 'LR', 'LP', 'SH', 'NB')], [32, 16, 16, 3, 9])

    def test_rebuilt_twins_equal_the_authors(self):
        near = lambda p, q: np.testing.assert_allclose(p, q, rtol=0, atol=1e-9)
        families = Counter()
        for w in self.held:
            key = w['rank'], CODECS.index(w['codec']), w['window']
            for d in range(12):
                for what, theirs, job in (('noise', 'noise', (*key, d)), ('pulse', 'pulse', (*key, d)), ('lamp on face', 'lamp_real', (*key, d, w['label'])),
                                          ('lamp on copy', 'lamp_shuf', (*key, d)), ('slow heart', 'slow_heart', (*key, d))):
                    x, rate, note = twin(w, what, d)
                    near(x, self.adapter.build((theirs, w['x'], job)))
                    families[note.get('family')] += 1
        self.assertGreaterEqual(len(families), 13)
        for seed in range(9000000, 9000040):
            for what, theirs in (('smooth', 'smooth'), ('lamp', 'synth_lamp'), ('ringing', 'synth_ar2')):
                near(new_noise(what, seed)[0], self.adapter.build((theirs, seed, None)))

    def test_limits_and_counting_equal_the_authors(self):
        import redteam
        rng, seen = np.random.default_rng(8), Counter()
        for _ in range(4000):
            group = ('LS', 'LR', 'LP', 'SH', 'NB')[rng.integers(5)]
            cell = CELLS[group][rng.integers(len(CELLS[group]))]
            n = cell_size(group, cell)
            s = dict(windows=n, added=int(rng.integers(0, 40))*int(rng.random() < .7), head_bad=int(rng.integers(0, 14))*int(rng.random() < .6))
            self.assertEqual(bool(passes(group, cell, s)), bool(redteam.check_cell_gate(group, cell, s)))
            seen[passes(group, cell, s)] += 1
        self.assertGreater(min(seen.values()), 200)

        class Pool:
            """Stands in for the author's process pool and hands back invented decisions."""
            def map(self, _, items, chunksize):
                return rows
        for known in (False, True):
            some = lambda p: None if rng.random() < p else int(rng.integers(55, 165))
            rows, items, mine = [], [], []
            for _ in range(500):
                v04, head, truth, bpm = some(.5), some(.4), int(rng.integers(55, 165)) if known else None, float(rng.uniform(60, 150))
                if head is not None and rng.random() < .5:
                    head = int(np.clip((truth if known and rng.random() < .5 else bpm)+rng.integers(-7, 8), 55, 165))
                rows.append((v04, head if v04 is None else v04, head))
                items.append((None, None, truth, bpm))
                mine.append(dict(z=[0], v04=v04, v13=None, head=head, rate=head or 60, admitted=head is not None, margin=1., common=.5, truth=truth, bpm=bpm))
            with tempfile.TemporaryDirectory() as tmp:
                keep(Path(tmp)/'r.npz', mine)
                self.assertEqual(counted(rows_of(Path(tmp)/'r.npz')), redteam._run_batch(Pool(), items))

    def test_threshold_rules_equal_the_authors(self):
        rng = np.random.default_rng(4)
        for n in (1, 4, 6, 9, 12, 60, 250, 1100):
            for spread in (.5, 3, 12):
                s = rng.normal(-3, spread, n)
                for share, budget in ((1/3, .05), (1/9, .03), (.6, .02)):
                    self.assertAlmostEqual(tail(s, share, budget), self.adapter.tail_level(s, share, budget), places=8)
                self.assertAlmostEqual(lamp_level(s), self.adapter.lamp_level(s, .99, .35), places=8)
        self.assertEqual(auc([2, 3], [1, 2]), .875)

    def test_resampling_and_label(self):
        pulse, data = sys.modules['pulse'], sys.modules.get('data') or __import__('data')
        rng, t = np.random.default_rng(3), np.arange(598)/29.9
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
        for j in range(8):
            np.testing.assert_allclose(contact(ppg, j), data.contact(ppg, j), rtol=1e-9)

    def test_certificate_finds_a_leak(self):
        rows = [dict(rank=r, x=x, label=y) for r in range(2000, 2008) for (_, _, _, y, _, x, _) in invented(r, 0, 2)]
        sums = gradients(rows)
        fit = lambda who: np.linalg.solve(sum(sums[p][0] for p in who)+.4*np.eye(35), sum(sums[p][1] for p in who)).astype('<f4')
        c = certificate(sums, fit(range(2000, 2006)), range(2000, 2006))
        self.assertLess(100*c['declared'], min(c['others'].values()))
        c = certificate(sums, fit(range(2000, 2007)), range(2000, 2006))              # one person more than declared
        self.assertGreater(c['declared'], 100*c['others'][2006])

    def test_a_lamp_of_equal_strength_is_equal(self):
        """The pairs of S2: same green swing, colour as asked."""
        x, rng = np.repeat(np.ones((600, 3, 3))*[[[165., 122., 95.]]], 5, 1), np.random.default_rng(2)
        beat, rate = wave(rng, 91.), 91
        for colour in ((.7, 1.3, .7), (.33, .77, .53)):
            tint = np.array(colour)/colour[1]
            g = amplitude(x*(1+.002*beat[:, None, None]*tint), rate)
            size, red, blue = ratios(g[:, :3].mean(1))
            np.testing.assert_allclose([red, blue], [tint[0], tint[2]], rtol=.01)
            self.assertLess(max(unevenness(g)), 1e-6)
            self.assertTrue(.0009 < size < .0016)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('state', 'order', 'leak', 'score', 'judge', 'redteam', 'cells', 'twins', 'why', 'signals'):
        p = sub.add_parser(name)
        p.add_argument('held', type=Path)
        if name in ('order', 'score', 'judge', 'cells'):
            p.add_argument('--repo', type=Path, required=True)
        if name in ('score', 'redteam', 'cells', 'twins', 'why', 'signals'):
            p.add_argument('--mine', type=Path, required=True)
        if name == 'order':
            p.add_argument('--push', type=Path, required=True)
            p.add_argument('--queue', type=Path, required=True)
        if name == 'score':
            p.add_argument('--source', type=Path, required=True)
        if name in ('score', 'redteam', 'twins'):
            p.add_argument('--workers', type=int, default=2)
        if name == 'redteam':
            p.add_argument('--group', required=True, choices=tuple(CELLS))
            p.add_argument('--cell', action='append')
    p = sub.add_parser('swap')
    p.add_argument('--group', type=int, required=True, choices=range(4))
    p.add_argument('--people', type=int, default=4, help='per group')
    p.add_argument('--windows', type=int, default=8, help='per person and encode')
    p.add_argument('--noise', type=int, default=200, help='synthetic rows of each kind')
    q = sub.add_parser('rehearse')
    q.add_argument('--arm', required=True, choices=('locked', 'no-green', 'no-lamp'))
    q.add_argument('--set', type=int, required=True, choices=(0, 1))
    for r in (p, q):
        r.add_argument('--source', type=Path, required=True)
        r.add_argument('--binary', type=Path, required=True)
    sub.add_parser('selftest').add_argument('--source', type=Path, required=True)
    a = parser.parse_args()
    if a.command == 'selftest':
        Selftest.source = a.source
        done = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Selftest))
        raise SystemExit(not done.wasSuccessful())
    print(json.dumps(globals()['cmd_'+a.command](a), indent=1, default=lambda v: v.item()))          # NumPy numbers become plain ones


if __name__ == '__main__':
    main()
