"""Pure-stdlib signal processing primitives unified across the 4 source prototypes.

Zero third-party dependencies. All FFTs, DFTs, POS/CHROM/G-R projections,
Welch MSC, 2D rolling-shutter banding, detect_awb_step, and 1-BPM kinematic
spectra strictly match the locked source branches:
  - 9683594 (experiments/multi_roi_weight/dsp.py)
  - 923f375 (experiments/flicker_veto/dsp.py)
  - 2746812 (experiments/screen_glow_gate/dsp.py)
  - 1b43878 (experiments/jaw_veto/veto.py)
"""

from __future__ import annotations

import cmath
from itertools import accumulate
import math
from operator import add, mul, sub
import statistics
from typing import Dict, List, Sequence, Tuple

FS: float = 30.0
N_FRAMES: int = 600
HALF_FRAMES: int = 300
N_FFT_FULL: int = 2048
N_FFT_HALF: int = 1024
POS_WIN: int = 48

BPM_MIN: float = 42.0
BPM_MAX: float = 180.0
BPM_MIN_INT: int = 42
BPM_MAX_INT: int = 180
BPM_BINS: Tuple[int, ...] = tuple(range(BPM_MIN_INT, BPM_MAX_INT + 1))
OUTSIDE_BAND_BINS: Tuple[int, ...] = tuple(range(30, 211))
NTSC_BEAT_BINS: Tuple[int, ...] = tuple(range(6, 22))
KIN_BPM_LO: int = 38
KIN_BPM_HI: int = 184
CHEW_BPM_LO: int = 51
CHEW_BPM_HI: int = 138

TWO_PI: float = 2.0 * math.pi
GRID: Tuple[float, ...] = tuple(i / FS for i in range(N_FRAMES))


# ---------------------------------------------------------------------------
# Basic statistics & helpers
# ---------------------------------------------------------------------------

def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def median_fast(xs: Sequence[float]) -> float:
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return 0.0
    mid = n >> 1
    if n & 1:
        return s[mid]
    return 0.5 * (s[mid - 1] + s[mid])


def percentile(xs: Sequence[float], q_pct: float) -> float:
    """Linear-interpolated percentile with q_pct in [0.0, 100.0]."""
    if not xs:
        return 0.0
    s = sorted(xs)
    n = len(s)
    if n == 1:
        return s[0]
    pos = (q_pct / 100.0) * (n - 1)
    lo = int(math.floor(pos))
    hi = min(n - 1, lo + 1)
    frac = pos - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def std_pop(xs: Sequence[float]) -> float:
    n = len(xs)
    if n == 0:
        return 0.0
    m = sum(xs) / n
    return math.sqrt(sum((v - m) * (v - m) for v in xs) / n)


def rms(xs: Sequence[float]) -> float:
    n = len(xs)
    if n == 0:
        return 0.0
    return math.sqrt(sum(map(mul, xs, xs)) / n)


def sinc(x: float) -> float:
    if abs(x) < 1e-12:
        return 1.0
    px = math.pi * x
    return math.sin(px) / px


def standardize(x: Sequence[float]) -> Tuple[List[float], float]:
    n = len(x)
    if n == 0:
        return [], 0.0
    m = sum(x) / n
    c = [v - m for v in x]
    r = math.sqrt(sum(map(mul, c, c)) / n)
    if r < 1e-12:
        return [0.0] * n, 0.0
    inv = 1.0 / r
    return [v * inv for v in c], r


def linear_detrend(seq: Sequence[float]) -> List[float]:
    n = len(seq)
    if n <= 1:
        return list(seq)
    xm = 0.5 * (n - 1)
    ym = sum(seq) / n
    num = 0.0
    den = 0.0
    for i, y in enumerate(seq):
        dx = i - xm
        num += dx * (y - ym)
        den += dx * dx
    slope = num / den if den > 1e-15 else 0.0
    intercept = ym - slope * xm
    return [seq[i] - (intercept + slope * i) for i in range(n)]


def reflect_boxcar(xs: Sequence[float], width: int) -> List[float]:
    """Symmetric reflect-padded moving average of odd width (exact match to 923f375)."""
    n = len(xs)
    if width <= 1 or n == 0:
        return list(xs)
    half = width // 2
    padded = [0.0] * (n + 2 * half)
    for i in range(half):
        idx = half - i
        if idx >= n:
            idx = n - 1
        padded[i] = xs[idx]
    padded[half : half + n] = xs
    for i in range(half):
        idx = n - 2 - i
        if idx < 0:
            idx = 0
        padded[half + n + i] = xs[idx]
    out = [0.0] * n
    acc = sum(padded[:width])
    inv_w = 1.0 / width
    out[0] = acc * inv_w
    for i in range(1, n):
        acc += padded[i + width - 1] - padded[i - 1]
        out[i] = acc * inv_w
    return out


def boxcar3x2_decimate3(xs: Sequence[float]) -> List[float]:
    """2-pass 3-tap boxcar anti-aliasing filter + 3x decimation (600 -> 200 @ 10 Hz)."""
    n = len(xs)
    if n < 3:
        return list(xs)
    inv3 = 1.0 / 3.0
    p1 = [0.0] * n
    p1[0] = (xs[1] + xs[0] + xs[1]) * inv3
    for i in range(1, n - 1):
        p1[i] = (xs[i - 1] + xs[i] + xs[i + 1]) * inv3
    p1[n - 1] = (xs[n - 2] + xs[n - 1] + xs[n - 2]) * inv3
    out: List[float] = []
    for i in range(0, n, 3):
        a = p1[i - 1] if i > 0 else p1[1]
        b = p1[i]
        c = p1[i + 1] if i + 1 < n else p1[n - 2]
        out.append((a + b + c) * inv3)
    return out


def winsorize_mad(xs: Sequence[float]) -> List[float]:
    med_abs = median_fast([abs(v) for v in xs])
    lim = 5.0 * med_abs + 1e-8
    return [lim if v > lim else (-lim if v < -lim else v) for v in xs]


# ---------------------------------------------------------------------------
# Uniform-grid timestamp resampling (923f375)
# ---------------------------------------------------------------------------

def build_interp_table(
    target_times: Sequence[float], source_times: Sequence[float]
) -> List[Tuple[int, int, float]]:
    m = len(source_times)
    if m == 0:
        return []
    table: List[Tuple[int, int, float]] = []
    j = 0
    for t in target_times:
        if t <= source_times[0]:
            table.append((0, 0, 0.0))
            continue
        if t >= source_times[m - 1]:
            table.append((m - 1, m - 1, 0.0))
            continue
        while j + 1 < m and source_times[j + 1] < t:
            j += 1
        t0 = source_times[j]
        t1 = source_times[j + 1]
        dt = t1 - t0
        alpha = (t - t0) / dt if dt > 1e-12 else 0.0
        table.append((j, j + 1, alpha))
    return table


def apply_interp_table(
    table: Sequence[Tuple[int, int, float]], values: Sequence[float]
) -> List[float]:
    return [
        values[i0] + alpha * (values[i1] - values[i0]) if i0 != i1 else values[i0]
        for i0, i1, alpha in table
    ]


# ---------------------------------------------------------------------------
# Fast pure-stdlib Radix-2 FFT (1024 / 2048) & Hann windows (9683594 / 2746812)
# ---------------------------------------------------------------------------

def _make_hann(n: int) -> Tuple[float, ...]:
    if n <= 1:
        return (1.0,) * n
    denom = float(n - 1)
    return tuple(0.5 - 0.5 * math.cos(TWO_PI * i / denom) for i in range(n))


_HANN_600 = _make_hann(N_FRAMES)
_HANN_300 = _make_hann(HALF_FRAMES)
_HANN_200 = _make_hann(200)
_HANN_100 = _make_hann(100)
_HANN_600_E = sum(w * w for w in _HANN_600)
_HANN_300_E = sum(w * w for w in _HANN_300)
_HANN_200_E = sum(w * w for w in _HANN_200)
_PARSEVAL_300 = 0.5 * 900.0 * _HANN_300_E
_PARSEVAL_200 = 0.5 * 600.0 * _HANN_200_E


def _build_pease_cfft_tables(n: int) -> Tuple[Tuple[int, ...], Tuple[List[complex], ...]]:
    bits = n.bit_length() - 1
    assert (1 << bits) == n
    half = n >> 1
    bitrev = [0] * n
    for i in range(n):
        rev = 0
        x = i
        for _ in range(bits):
            rev = (rev << 1) | (x & 1)
            x >>= 1
        bitrev[i] = rev
    stages: List[List[complex]] = []
    for s in range(bits):
        m = 1 << s
        stride = half // m
        ang = -2j * math.pi / (2 * m)
        stages.append([cmath.exp(ang * (j // stride)) for j in range(half)])
    return tuple(bitrev), tuple(stages)


_PEASE_2048 = _build_pease_cfft_tables(2048)
_PEASE_1024 = _build_pease_cfft_tables(1024)
_RFFT2048_POST: Tuple[complex, ...] = tuple(cmath.exp(-2j * math.pi * k / 2048.0) for k in range(1024))


def _cfft_pease(z: List[complex], tables: Tuple[Tuple[int, ...], Tuple[List[complex], ...]]) -> List[complex]:
    bitrev, stages = tables
    a = [z[i] for i in bitrev]
    for tw in stages:
        u = a[0::2]
        v = list(map(mul, a[1::2], tw))
        a = list(map(add, u, v)) + list(map(sub, u, v))
    return a


_FULL_BIN_BPM = (FS / N_FFT_FULL) * 60.0
_FULL_K_LO = max(1, int(math.ceil(BPM_MIN / _FULL_BIN_BPM)))
_FULL_K_HI = int(math.floor(BPM_MAX / _FULL_BIN_BPM))

_HALF_BIN_BPM = (FS / N_FFT_HALF) * 60.0
_HALF_K_LO = max(1, int(math.ceil(BPM_MIN / _HALF_BIN_BPM)))
_HALF_K_HI = int(math.floor(BPM_MAX / _HALF_BIN_BPM))


def rfft_pair_2048(
    x: Sequence[float],
    y: Sequence[float],
    apply_hann: bool = True,
) -> Tuple[List[complex], List[complex]]:
    """Compute 2048-pt rFFT of two real 600-sample series in ONE C-speed Pease FFT."""
    n = len(x)
    mx = sum(x) / n
    my = sum(y) / n
    if apply_hann and n == N_FRAMES:
        z = [complex((xi - mx) * w, (yi - my) * w) for xi, yi, w in zip(x, y, _HANN_600)]
    else:
        z = [complex(xi - mx, yi - my) for xi, yi in zip(x, y)]
    z.extend([0j] * (2048 - n))
    Z = _cfft_pease(z, _PEASE_2048)
    sx = [0j] * 1025
    sy = [0j] * 1025
    sx[0] = complex(Z[0].real, 0.0)
    sy[0] = complex(Z[0].imag, 0.0)
    for k in range(1, 1024):
        zk = Z[k]
        zm = Z[2048 - k]
        sx[k] = complex(0.5 * (zk.real + zm.real), 0.5 * (zk.imag - zm.imag))
        sy[k] = complex(0.5 * (zk.imag + zm.imag), 0.5 * (zm.real - zk.real))
    sx[1024] = complex(Z[1024].real, 0.0)
    sy[1024] = complex(Z[1024].imag, 0.0)
    return sx, sy


def rfft_power_pair_2048(
    x: Sequence[float],
    y: Sequence[float],
    apply_hann: bool = True,
) -> Tuple[List[float], List[float]]:
    sx, sy = rfft_pair_2048(x, y, apply_hann=apply_hann)
    px = [z.real * z.real + z.imag * z.imag for z in sx]
    py = [z.real * z.real + z.imag * z.imag for z in sy]
    return px, py


def rfft_power(trace: Sequence[float], n_fft: int = N_FFT_FULL) -> List[float]:
    """Exact 2048-pt real FFT power spectrum via half-size 1024-pt Pease complex FFT (2x faster)."""
    n = len(trace)
    m = sum(trace) / n
    hw = _HANN_600 if n == N_FRAMES else (_HANN_300 if n == HALF_FRAMES else _make_hann(n))
    if n_fft == 2048:
        # Pack even/odd real samples into 1024 complex numbers
        xw = [(v - m) * w for v, w in zip(trace, hw)]
        if n & 1:
            xw.append(0.0)
        z = [complex(xw[i], xw[i + 1]) for i in range(0, len(xw), 2)]
        z.extend([0j] * (1024 - len(z)))
        A = _cfft_pease(z, _PEASE_1024)
        pwr = [0.0] * 1025
        post = _RFFT2048_POST
        a0 = A[0]
        pwr[0] = (a0.real + a0.imag) ** 2
        pwr[1024] = (a0.real - a0.imag) ** 2
        # Populate cardiac band +/- 2 bins (sufficient for peak/SNR/LOO; exact match to full rFFT)
        for k in range(max(1, _FULL_K_LO - 2), min(1024, _FULL_K_HI + 3)):
            c1 = A[k]
            c2 = A[1024 - k]
            er = 0.5 * (c1.real + c2.real)
            ei = 0.5 * (c1.imag - c2.imag)
            orr = 0.5 * (c1.imag + c2.imag)
            oi = 0.5 * (c2.real - c1.real)
            wk = post[k]
            xr = er + wk.real * orr - wk.imag * oi
            xi = ei + wk.real * oi + wk.imag * orr
            pwr[k] = xr * xr + xi * xi
        return pwr
    z = [complex((v - m) * w, 0.0) for v, w in zip(trace, hw)]
    z.extend([0j] * (n_fft - n))
    Z = _cfft_pease(z, _PEASE_1024)
    half = (n_fft >> 1) + 1
    return [Z[k].real * Z[k].real + Z[k].imag * Z[k].imag for k in range(half)]


def dual_half_power_cardiac(
    h1: Sequence[float], h2: Sequence[float]
) -> Tuple[List[float], List[float]]:
    n = len(h1)
    m1 = sum(h1) / n
    m2 = sum(h2) / n
    hw = _HANN_300 if n == HALF_FRAMES else _make_hann(n)
    z = [complex((a - m1) * w, (b - m2) * w) for a, b, w in zip(h1, h2, hw)]
    z.extend([0j] * (N_FFT_HALF - n))
    Z = _cfft_pease(z, _PEASE_1024)
    p1 = [0.0] * (_HALF_K_HI + 2)
    p2 = [0.0] * (_HALF_K_HI + 2)
    for k in range(_HALF_K_LO, _HALF_K_HI + 1):
        zk = Z[k]
        zm = Z[N_FFT_HALF - k]
        xr = 0.5 * (zk.real + zm.real)
        xi = 0.5 * (zk.imag - zm.imag)
        yr = 0.5 * (zk.imag + zm.imag)
        yi = 0.5 * (zm.real - zk.real)
        p1[k] = xr * xr + xi * xi
        p2[k] = yr * yr + yi * yi
    return p1, p2


# ---------------------------------------------------------------------------
# POS, CHROM, G-R, Cardiac Bandpass & Chrominance Coherence (9683594 / 2746812)
# ---------------------------------------------------------------------------

def pos_rgb(
    r: Sequence[float],
    g: Sequence[float],
    b: Sequence[float],
    win: int = POS_WIN,
) -> List[float]:
    """Exact O(N) sliding-window POS extraction matching multi_roi_weight/dsp.py (9683594)."""
    n = len(r)
    if n < win:
        return [0.0] * n

    sr = [0.0] + list(accumulate(r))
    sg = [0.0] + list(accumulate(g))
    sb = [0.0] + list(accumulate(b))
    srr = [0.0] + list(accumulate(map(mul, r, r)))
    sgg = [0.0] + list(accumulate(map(mul, g, g)))
    sbb = [0.0] + list(accumulate(map(mul, b, b)))
    srg = [0.0] + list(accumulate(map(mul, r, g)))
    srb = [0.0] + list(accumulate(map(mul, r, b)))
    sgb = [0.0] + list(accumulate(map(mul, g, b)))

    inv_w = 1.0 / win
    n_win = n - win + 1
    cr_l = [0.0] * n_win
    cg_l = [0.0] * n_win
    cb_l = [0.0] * n_win
    c0_l = [0.0] * n_win
    sqrt = math.sqrt

    dr_it = map(sub, sr[win:], sr)
    dg_it = map(sub, sg[win:], sg)
    db_it = map(sub, sb[win:], sb)
    drr_it = map(sub, srr[win:], srr)
    dgg_it = map(sub, sgg[win:], sgg)
    dbb_it = map(sub, sbb[win:], sbb)
    drg_it = map(sub, srg[win:], srg)
    drb_it = map(sub, srb[win:], srb)
    dgb_it = map(sub, sgb[win:], sgb)

    all_ge_one = (min(r) >= 1.0) and (min(g) >= 1.0) and (min(b) >= 1.0)
    if all_ge_one:
        for t, (dr, dg, db, drr, dgg, dbb, drg, drb, dgb) in enumerate(
            zip(dr_it, dg_it, db_it, drr_it, dgg_it, dbb_it, drg_it, drb_it, dgb_it)
        ):
            ir = win / dr
            ig = win / dg
            ib = win / db
            egg = dgg * inv_w * ig * ig
            ebb = dbb * inv_w * ib * ib
            err = drr * inv_w * ir * ir
            egb = dgb * inv_w * ig * ib
            erg = drg * inv_w * ir * ig
            erb = drb * inv_w * ir * ib
            vs = egg + ebb - 2.0 * egb
            vd = egg + ebb + 4.0 * err + 2.0 * egb - 4.0 * erg - 4.0 * erb
            alpha = (sqrt(vs) if vs > 0.0 else 0.0) / (sqrt(vd) if vd > 1e-18 else 1e-9)
            cr_l[t] = -2.0 * alpha * ir
            cg_l[t] = (1.0 + alpha) * ig
            cb_l[t] = (-1.0 + alpha) * ib
    else:
        for t, (dr, dg, db, drr, dgg, dbb, drg, drb, dgb) in enumerate(
            zip(dr_it, dg_it, db_it, drr_it, dgg_it, dbb_it, drg_it, drb_it, dgb_it)
        ):
            mr_raw, mg_raw, mb_raw = dr * inv_w, dg * inv_w, db * inv_w
            ir = 1.0 / (mr_raw if mr_raw > 1.0 else 1.0)
            ig = 1.0 / (mg_raw if mg_raw > 1.0 else 1.0)
            ib = 1.0 / (mb_raw if mb_raw > 1.0 else 1.0)
            er, eg, eb = mr_raw * ir, mg_raw * ig, mb_raw * ib
            egg = dgg * inv_w * ig * ig
            ebb = dbb * inv_w * ib * ib
            err = drr * inv_w * ir * ir
            egb = dgb * inv_w * ig * ib
            erg = drg * inv_w * ir * ig
            erb = drb * inv_w * ir * ib
            ms = eg - eb
            md = eg + eb - 2.0 * er
            vs = egg + ebb - 2.0 * egb - ms * ms
            vd = egg + ebb + 4.0 * err + 2.0 * egb - 4.0 * erg - 4.0 * erb - md * md
            alpha = (sqrt(vs) if vs > 0.0 else 0.0) / (sqrt(vd) if vd > 1e-18 else 1e-9)
            cr_l[t] = -2.0 * alpha * ir
            cg_l[t] = (1.0 + alpha) * ig
            cb_l[t] = (-1.0 + alpha) * ib
            c0_l[t] = -(ms + alpha * md)

    ccr = [0.0] + list(accumulate(cr_l))
    ccg = [0.0] + list(accumulate(cg_l))
    ccb = [0.0] + list(accumulate(cb_l))
    pad_lo = [0.0] * (win - 1)
    hi_r = ccr[1:] + [ccr[n_win]] * (win - 1)
    lo_r = pad_lo + ccr[:n_win]
    hi_g = ccg[1:] + [ccg[n_win]] * (win - 1)
    lo_g = pad_lo + ccg[:n_win]
    hi_b = ccb[1:] + [ccb[n_win]] * (win - 1)
    lo_b = pad_lo + ccb[:n_win]
    tr_r = map(mul, r, map(sub, hi_r, lo_r))
    tr_g = map(mul, g, map(sub, hi_g, lo_g))
    tr_b = map(mul, b, map(sub, hi_b, lo_b))
    if all_ge_one:
        out = [(vr + vg + vb) * inv_w for vr, vg, vb in zip(tr_r, tr_g, tr_b)]
    else:
        cc0 = [0.0] + list(accumulate(c0_l))
        hi_0 = cc0[1:] + [cc0[n_win]] * (win - 1)
        lo_0 = pad_lo + cc0[:n_win]
        out = [(vr + vg + vb + v0) * inv_w for vr, vg, vb, v0 in zip(tr_r, tr_g, tr_b, map(sub, hi_0, lo_0))]
    mh = sum(out) / n
    return [v - mh for v in out]


def chrom_rgb(
    r: Sequence[float],
    g: Sequence[float],
    b: Sequence[float],
    win: int = POS_WIN,
) -> List[float]:
    """O(N) De Haan & Jeanne (2013) CHROM projection."""
    n = len(r)
    h = [0.0] * n
    if n < win:
        return h
    pr = [0.0] * (n + 1)
    pg = [0.0] * (n + 1)
    pb = [0.0] * (n + 1)
    sr = sg = sb = 0.0
    for i in range(n):
        sr += r[i]
        sg += g[i]
        sb += b[i]
        pr[i + 1] = sr
        pg[i + 1] = sg
        pb[i + 1] = sb
    inv_w = 1.0 / win
    for start in range(0, n - win + 1):
        end = start + win
        mr = max((pr[end] - pr[start]) * inv_w, 1e-6)
        mg = max((pg[end] - pg[start]) * inv_w, 1e-6)
        mb = max((pb[end] - pb[start]) * inv_w, 1e-6)
        inv_r, inv_g, inv_b = 1.0 / mr, 1.0 / mg, 1.0 / mb
        xs = [0.0] * win
        ys = [0.0] * win
        mx = my = 0.0
        for j in range(win):
            idx = start + j
            rn = r[idx] * inv_r
            gn = g[idx] * inv_g
            bn = b[idx] * inv_b
            xv = 3.0 * rn - 2.0 * gn
            yv = 1.5 * rn + gn - 1.5 * bn
            xs[j] = xv
            ys[j] = yv
            mx += xv
            my += yv
        mx *= inv_w
        my *= inv_w
        vx = vy = 0.0
        for j in range(win):
            dx = xs[j] - mx
            dy = ys[j] - my
            xs[j] = dx
            ys[j] = dy
            vx += dx * dx
            vy += dy * dy
        sx = math.sqrt(vx * inv_w)
        sy = math.sqrt(vy * inv_w)
        alpha = sx / sy if sy > 1e-12 else 0.0
        for j in range(win):
            h[start + j] += xs[j] - alpha * ys[j]
    mh = sum(h) / n
    return [v - mh for v in h]


def g_minus_r_rgb(
    r: Sequence[float],
    g: Sequence[float],
    win: int = POS_WIN,
) -> List[float]:
    """O(N) blue-free G-R adaptive trace for CG3 Tier-1 warm 2700K tungsten reinforcement."""
    n = len(r)
    if n < win:
        return [0.0] * n
    sr = [0.0] + list(accumulate(r))
    sg = [0.0] + list(accumulate(g))
    inv_w = 1.0 / win
    n_win = n - win + 1
    cr_l = [0.0] * n_win
    cg_l = [0.0] * n_win
    for t, (dr, dg) in enumerate(zip(map(sub, sr[win:], sr), map(sub, sg[win:], sg))):
        mr = dr * inv_w
        mg = dg * inv_w
        cr_l[t] = -1.0 / (mr if mr > 1.0 else 1.0)
        cg_l[t] = 1.0 / (mg if mg > 1.0 else 1.0)
    ccr = [0.0] + list(accumulate(cr_l))
    ccg = [0.0] + list(accumulate(cg_l))
    pad_lo = [0.0] * (win - 1)
    hi_r = ccr[1:] + [ccr[n_win]] * (win - 1)
    lo_r = pad_lo + ccr[:n_win]
    hi_g = ccg[1:] + [ccg[n_win]] * (win - 1)
    lo_g = pad_lo + ccg[:n_win]
    out = [
        (vr + vg) * inv_w
        for vr, vg in zip(map(mul, r, map(sub, hi_r, lo_r)), map(mul, g, map(sub, hi_g, lo_g)))
    ]
    mh = sum(out) / n
    return [v - mh for v in out]


def _biquad_lowpass_coeffs(fc: float, fs: float) -> Tuple[float, float, float, float, float]:
    k = math.tan(math.pi * fc / fs)
    k2 = k * k
    sq2 = math.sqrt(2.0)
    norm = 1.0 / (1.0 + sq2 * k + k2)
    b0 = k2 * norm
    return b0, 2.0 * b0, b0, 2.0 * (k2 - 1.0) * norm, (1.0 - sq2 * k + k2) * norm


def _biquad_highpass_coeffs(fc: float, fs: float) -> Tuple[float, float, float, float, float]:
    k = math.tan(math.pi * fc / fs)
    k2 = k * k
    sq2 = math.sqrt(2.0)
    norm = 1.0 / (1.0 + sq2 * k + k2)
    return norm, -2.0 * norm, norm, 2.0 * (k2 - 1.0) * norm, (1.0 - sq2 * k + k2) * norm


_LPF_COEFFS = _biquad_lowpass_coeffs(3.20, FS)
_HPF_COEFFS = _biquad_highpass_coeffs(0.65, FS)


def _apply_bandpass_cascade(x: Sequence[float]) -> List[float]:
    hb0, hb1, hb2, ha1, ha2 = _HPF_COEFFS
    lb0, lb1, lb2, la1, la2 = _LPF_COEFFS
    out = [0.0] * len(x)
    hx1 = hx2 = hy1 = hy2 = 0.0
    lx1 = lx2 = ly1 = ly2 = 0.0
    for i, x0 in enumerate(x):
        hy0 = hb0 * x0 + hb1 * hx1 + hb2 * hx2 - ha1 * hy1 - ha2 * hy2
        hx2, hx1 = hx1, x0
        hy2, hy1 = hy1, hy0
        ly0 = lb0 * hy0 + lb1 * lx1 + lb2 * lx2 - la1 * ly1 - la2 * ly2
        lx2, lx1 = lx1, hy0
        ly2, ly1 = ly1, ly0
        out[i] = ly0
    return out


def bandpass_cardiac(trace: Sequence[float]) -> List[float]:
    """Zero-phase biquad cardiac bandpass filter [0.65, 3.20] Hz matching 9683594."""
    n = len(trace)
    if n < 12:
        return list(trace)
    m = sum(trace) / n
    centered = [v - m for v in trace]
    pad = min(24, n - 1)
    x0, xn = centered[0], centered[-1]
    padded = [2.0 * x0 - centered[pad - i] for i in range(pad)] + centered + [
        2.0 * xn - centered[n - 2 - i] for i in range(pad)
    ]
    fwd = _apply_bandpass_cascade(padded)
    fwd.reverse()
    rev = _apply_bandpass_cascade(fwd)
    rev.reverse()
    return rev[pad : pad + n]


def _rfft_pair_1024(x: Sequence[float], y: Sequence[float]) -> Tuple[List[complex], List[complex]]:
    """Fast 1024-pt zero-mean rFFT of two 600-sample traces in ONE C-speed Pease FFT."""
    n = len(x)
    mx = sum(x) / n
    my = sum(y) / n
    z = [complex(xi - mx, yi - my) for xi, yi in zip(x, y)]
    z.extend([0j] * (1024 - n))
    Z = _cfft_pease(z, _PEASE_1024)
    sx = [0j] * (_HALF_K_HI + 2)
    sy = [0j] * (_HALF_K_HI + 2)
    for k in range(_HALF_K_LO, _HALF_K_HI + 1):
        zk = Z[k]
        zm = Z[1024 - k]
        sx[k] = complex(0.5 * (zk.real + zm.real), 0.5 * (zk.imag - zm.imag))
        sy[k] = complex(0.5 * (zk.imag + zm.imag), 0.5 * (zm.real - zk.real))
    return sx, sy


def chrom_and_s12_coherence(
    r: Sequence[float],
    g: Sequence[float],
    b: Sequence[float],
    pos_unit: Sequence[float],
) -> Tuple[float, float]:
    """Label-free POS-CHROM coherence & physiological S1/S2 hemoglobin correlation (9683594, 1024-pt FFT)."""
    n = len(r)
    mr = max(sum(r) / n, 1e-6)
    mg = max(sum(g) / n, 1e-6)
    mb = max(sum(b) / n, 1e-6)
    inv_r, inv_g, inv_b = 1.0 / mr, 1.0 / mg, 1.0 / mb

    s1 = [0.0] * n
    s2 = [0.0] * n
    xa = [0.0] * n
    xd = [0.0] * n
    for i in range(n):
        rn = r[i] * inv_r - 1.0
        gn = g[i] * inv_g - 1.0
        bn = b[i] * inv_b - 1.0
        s1[i] = gn - bn
        s2[i] = gn + bn - 2.0 * rn
        xa[i] = 3.0 * rn - 2.0 * gn
        xd[i] = 1.5 * rn + gn - 1.5 * bn

    s1_spec, s2_spec = _rfft_pair_1024(s1, s2)
    xa_spec, xd_spec = _rfft_pair_1024(xa, xd)
    p_spec, _ = _rfft_pair_1024(pos_unit, pos_unit)

    s12_dot = s1_e = s2_e = 0.0
    xa_e = xd_e = 0.0
    for k in range(_HALF_K_LO, _HALF_K_HI + 1):
        z1, z2 = s1_spec[k], s2_spec[k]
        s12_dot += z1.real * z2.real + z1.imag * z2.imag
        s1_e += z1.real * z1.real + z1.imag * z1.imag
        s2_e += z2.real * z2.real + z2.imag * z2.imag
        za, zd = xa_spec[k], xd_spec[k]
        xa_e += za.real * za.real + za.imag * za.imag
        xd_e += zd.real * zd.real + zd.imag * zd.imag

    s12_denom = math.sqrt(s1_e * s2_e)
    s12_corr = max(-1.0, min(1.0, s12_dot / s12_denom)) if s12_denom > 1e-18 else 0.0

    alpha = math.sqrt(xa_e) / max(math.sqrt(xd_e), 1e-12)
    pc_dot = ch_e = po_e = 0.0
    for k in range(_HALF_K_LO, _HALF_K_HI + 1):
        za, zd, zp = xa_spec[k], xd_spec[k], p_spec[k]
        cr = za.real - alpha * zd.real
        ci = za.imag - alpha * zd.imag
        pc_dot += cr * zp.real + ci * zp.imag
        ch_e += cr * cr + ci * ci
        po_e += zp.real * zp.real + zp.imag * zp.imag
    pc_denom = math.sqrt(ch_e * po_e)
    pc_corr = min(1.0, abs(pc_dot) / pc_denom) if pc_denom > 1e-18 else 0.0
    return pc_corr, s12_corr


def snr_at_bpm(
    pwr: Sequence[float],
    target_bpm: float,
    fs: float = FS,
    n_fft: int = N_FFT_FULL,
) -> Tuple[float, float, float]:
    """De Haan cardiac-band SNR (linear, dB) and signal mass fraction at target_bpm (9683594)."""
    bin_bpm = (fs / n_fft) * 60.0
    k_lo = _FULL_K_LO if (fs == FS and n_fft == N_FFT_FULL) else max(1, int(math.ceil(BPM_MIN / bin_bpm)))
    k_hi = _FULL_K_HI if (fs == FS and n_fft == N_FFT_FULL) else min(len(pwr) - 1, int(math.floor(BPM_MAX / bin_bpm)))
    sig_p = noise_p = total_p = 0.0
    harm_bpm = 2.0 * target_bpm
    for k in range(k_lo, k_hi + 1):
        pk = pwr[k]
        total_p += pk
        fb = k * bin_bpm
        d1 = abs(fb - target_bpm)
        if d1 <= 3.5:
            sig_p += pk
        elif d1 > 6.0 and abs(fb - harm_bpm) > 5.0:
            noise_p += pk
    snr_lin = sig_p / max(noise_p, 1e-18)
    snr_db = 10.0 * math.log10(max(snr_lin, 1e-12))
    sig_frac = sig_p / max(total_p, 1e-18)
    return snr_lin, snr_db, sig_frac


def spectral_metrics_with_power(
    trace: Sequence[float],
    extra_trace: Sequence[float] | None = None,
) -> Tuple[Dict[str, float], List[float]]:
    """Cardiac-band peak BPM, De Haan SNR (dB), split-half agreement, and power spectrum.

    When ``extra_trace`` is provided (CG3 Tier-1 warm-light G-R reinforcement), normalizes
    both cardiac power spectra and adds them before peak/SNR evaluation (exact match to 2746812).
    """
    if extra_trace is None:
        pwr = rfft_power(trace, N_FFT_FULL)
    else:
        p1, p2 = rfft_power_pair_2048(trace, extra_trace, apply_hann=True)
        s1 = sum(p1[_FULL_K_LO : _FULL_K_HI + 1]) + 1e-18
        s2 = sum(p2[_FULL_K_LO : _FULL_K_HI + 1]) + 1e-18
        inv1, inv2 = 1.0 / s1, 1.0 / s2
        pwr = [p1[k] * inv1 + p2[k] * inv2 for k in range(len(p1))]

    best_k = _FULL_K_LO
    best_p = -1.0
    for k in range(_FULL_K_LO, _FULL_K_HI + 1):
        pk = pwr[k]
        if pk > best_p:
            best_p = pk
            best_k = k

    p_l = math.log(pwr[best_k - 1] + 1e-18)
    p_c = math.log(pwr[best_k] + 1e-18)
    p_r = math.log(pwr[best_k + 1] + 1e-18)
    denom = p_l - 2.0 * p_c + p_r
    delta = 0.0
    if abs(denom) > 1e-12:
        delta = max(-0.5, min(0.5, 0.5 * (p_l - p_r) / denom))
    bpm_hat = (best_k + delta) * _FULL_BIN_BPM

    snr_lin, snr_db, sig_frac = snr_at_bpm(pwr, bpm_hat, FS, N_FFT_FULL)

    half_n = len(trace) >> 1
    p1_h, p2_h = dual_half_power_cardiac(trace[:half_n], trace[half_n:])
    if extra_trace is not None:
        e1_h, e2_h = dual_half_power_cardiac(extra_trace[:half_n], extra_trace[half_n:])
        sp1 = sum(p1_h[_HALF_K_LO : _HALF_K_HI + 1]) + 1e-18
        se1 = sum(e1_h[_HALF_K_LO : _HALF_K_HI + 1]) + 1e-18
        sp2 = sum(p2_h[_HALF_K_LO : _HALF_K_HI + 1]) + 1e-18
        se2 = sum(e2_h[_HALF_K_LO : _HALF_K_HI + 1]) + 1e-18
        p1_h = [p1_h[k] / sp1 + e1_h[k] / se1 for k in range(len(p1_h))]
        p2_h = [p2_h[k] / sp2 + e2_h[k] / se2 for k in range(len(p2_h))]

    inv_s1 = 1.0 / (sum(p1_h[_HALF_K_LO : _HALF_K_HI + 1]) + 1e-18)
    inv_s2 = 1.0 / (sum(p2_h[_HALF_K_LO : _HALF_K_HI + 1]) + 1e-18)
    scale = math.sqrt(inv_s1 * inv_s2)
    half_agree = 0.0
    half_bhatt = 0.0
    for k in range(_HALF_K_LO, _HALF_K_HI + 1):
        geom = math.sqrt(p1_h[k] * p2_h[k]) * scale
        half_bhatt += geom
        if abs(k * _HALF_BIN_BPM - bpm_hat) <= 4.5:
            half_agree += geom

    return {
        "bpm_hat": bpm_hat,
        "snr_lin": snr_lin,
        "snr_db": snr_db,
        "sig_frac": sig_frac,
        "half_agree": half_agree,
        "half_bhatt": half_bhatt,
    }, pwr


# ---------------------------------------------------------------------------
# Screen-Glow Gate DSP: HF Noise, Cardiac Band Corr, detect_awb_step (2746812)
# ---------------------------------------------------------------------------

_MAD_TO_STD_DIFF = 0.67448975 * math.sqrt(2.0)
_AWB_SCALES: Tuple[Tuple[int, Tuple[float, float, float, float]], ...] = (
    (12, (0.045, 0.055, 0.075, 0.095)),
    (25, (0.032, 0.042, 0.060, 0.080)),
    (50, (0.025, 0.035, 0.050, 0.070)),
)
_AWB_W_EDGE = 6
_AWB_EDGE_LIMITS = (0.045, 0.055, 0.075)
_AWB_Z_3ROI = 4.5
_AWB_Z_2ROI = 5.5

# Exact Hann-windowed Parseval factor for 600-sample 2048-pt FFT (2746812:dsp.py:213)
_HANN_2048_VAR_SCALE = 2.0 / (N_FFT_FULL * _HANN_600_E)


def hf_noise_std_pair(lg: Sequence[float], lb: Sequence[float]) -> Tuple[float, float]:
    """High-frequency (>6 Hz) temporal noise floor via 2nd-difference MAD (2746812)."""
    n = len(lg)
    if n < 4:
        return 0.0, 0.0
    # 2nd difference has std = sqrt(6) * sigma_white; MAD / (0.67448975 * sqrt(6))
    denom = 0.67448975 * math.sqrt(6.0)
    dg = [lg[i + 2] - 2.0 * lg[i + 1] + lg[i] for i in range(n - 2)]
    db = [lb[i + 2] - 2.0 * lb[i + 1] + lb[i] for i in range(n - 2)]
    mg = median_fast(dg)
    mb = median_fast(db)
    sg = median_fast([abs(v - mg) for v in dg]) / denom
    sb = median_fast([abs(v - mb) for v in db]) / denom
    return sg, sb


def cardiac_band_var_from_power(pwr: Sequence[float]) -> float:
    return sum(pwr[_FULL_K_LO : _FULL_K_HI + 1]) * _HANN_2048_VAR_SCALE


def cardiac_band_corr_and_peak(
    skin_spec: Sequence[complex], bg_spec: Sequence[complex]
) -> Tuple[float, float, float, float, float]:
    """Return (skin_rms, bg_rms, abs_corr, bg_peak_bpm, bg_kappa) over cardiac band (2746812)."""
    se = be = dot_re = 0.0
    best_k = _FULL_K_LO
    best_bp = -1.0
    for k in range(_FULL_K_LO, _FULL_K_HI + 1):
        zs = skin_spec[k]
        zb = bg_spec[k]
        ps = zs.real * zs.real + zs.imag * zs.imag
        pb = zb.real * zb.real + zb.imag * zb.imag
        se += ps
        be += pb
        dot_re += zs.real * zb.real + zs.imag * zb.imag
        if pb > best_bp:
            best_bp = pb
            best_k = k
    skin_rms = math.sqrt(max(se * _HANN_2048_VAR_SCALE, 0.0))
    bg_rms = math.sqrt(max(be * _HANN_2048_VAR_SCALE, 0.0))
    denom = math.sqrt(se * be)
    corr = abs(dot_re) / denom if denom > 1e-18 else 0.0
    bg_peak_bpm = best_k * _FULL_BIN_BPM
    lobe = sum(
        bg_spec[k].real * bg_spec[k].real + bg_spec[k].imag * bg_spec[k].imag
        for k in range(max(_FULL_K_LO, best_k - 3), min(_FULL_K_HI, best_k + 3) + 1)
    )
    kappa = lobe / be if be > 1e-18 else 0.0
    return skin_rms, bg_rms, corr, bg_peak_bpm, kappa


def _ramp_cancelled_step_1d(m: Sequence[float], w: int) -> List[float]:
    lm = len(m)
    if lm <= w:
        return []
    n_steps = lm - w
    out = [0.0] * n_steps
    for i in range(n_steps):
        d_raw = m[i + w] - m[i]
        # Ramp-cancelled step: subtract local outer slope if available
        if i >= w and i + 2 * w < lm:
            d_left = m[i] - m[i - w]
            d_right = m[i + 2 * w] - m[i + w]
            slope = 0.5 * (d_left + d_right)
            v = d_raw - slope
            # Keep sign consistent with d_raw and never amplify beyond d_raw
            if d_raw * v <= 0.0:
                v = 0.0
            elif abs(v) > abs(d_raw):
                v = d_raw
            out[i] = v
        else:
            out[i] = d_raw
    return out


def _quorum_triggered(
    steps_3roi: Tuple[List[float], List[float], List[float]],
    sigmas_3roi: Tuple[float, float, float],
    abs_lim: float,
    z3: float,
    z2: float,
) -> bool:
    s0, s1, s2 = steps_3roi
    m = len(s0)
    if m == 0:
        return False
    t3_0 = max(abs_lim, z3 * sigmas_3roi[0])
    t3_1 = max(abs_lim, z3 * sigmas_3roi[1])
    t3_2 = max(abs_lim, z3 * sigmas_3roi[2])
    t2_0 = max(abs_lim, z2 * sigmas_3roi[0])
    t2_1 = max(abs_lim, z2 * sigmas_3roi[1])
    t2_2 = max(abs_lim, z2 * sigmas_3roi[2])
    for i in range(m):
        v0, v1, v2 = s0[i], s1[i], s2[i]
        if (v0 > t3_0 and v1 > t3_1 and v2 > t3_2) or (v0 < -t3_0 and v1 < -t3_1 and v2 < -t3_2):
            return True
        p0, p1, p2 = v0 > t2_0, v1 > t2_1, v2 > t2_2
        if (p0 and p1) or (p0 and p2) or (p1 and p2):
            return True
        n0, n1, n2 = v0 < -t2_0, v1 < -t2_1, v2 < -t2_2
        if (n0 and n1) or (n0 and n2) or (n1 and n2):
            return True
    return False


def detect_awb_step(
    rois_rgb: Sequence[Tuple[Sequence[float], Sequence[float], Sequence[float]]]
) -> bool:
    """Exact pure-stdlib port of MirrXor detect_awb_step (2746812 / macpulse/features.py)."""
    if len(rois_rgb) != 3:
        return True
    t_len = len(rois_rgb[0][0])
    if t_len < 2 * _AWB_W_EDGE:
        return False
    ch: List[List[List[float]]] = [[[], [], []] for _ in range(4)]
    for r in range(3):
        rr, gg, bb = rois_rgb[r]
        c0 = [0.0] * t_len
        c1 = [0.0] * t_len
        c2 = [0.0] * t_len
        c3 = [0.0] * t_len
        for t in range(t_len):
            rv, gv, bv = rr[t], gg[t], bb[t]
            if not (math.isfinite(rv) and math.isfinite(gv) and math.isfinite(bv)):
                return True
            lr = math.log(rv if rv > 1.0 else 1.0)
            lg = math.log(gv if gv > 1.0 else 1.0)
            lb = math.log(bv if bv > 1.0 else 1.0)
            c0[t] = lr - lg
            c1[t] = lb - lg
            c2[t] = lr - lb
            c3[t] = lg
        ch[0][r], ch[1][r], ch[2][r], ch[3][r] = c0, c1, c2, c3

    sigma = [[1e-4, 1e-4, 1e-4] for _ in range(4)]
    cs: List[List[List[float]]] = [[[], [], []] for _ in range(4)]
    for ci in range(4):
        for r in range(3):
            arr = ch[ci][r]
            d1 = list(map(sub, arr[1:], arr))
            m1 = median_fast(d1)
            s1 = median_fast([abs(v - m1) for v in d1]) / _MAD_TO_STD_DIFF
            d2 = list(map(sub, arr[2:], arr))
            m2 = median_fast(d2)
            s2 = median_fast([abs(v - m2) for v in d2]) / _MAD_TO_STD_DIFF
            sigma[ci][r] = max(s1, s2, 1e-4)
            cs[ci][r] = [0.0] + list(accumulate(arr))

    for w, lims in _AWB_SCALES:
        inv_w = 1.0 / float(w)
        scale_sig = math.sqrt(2.0 / float(w))
        for ci in range(4):
            steps_3 = []
            sigs_3 = []
            for r in range(3):
                p = cs[ci][r]
                m = [(p[i + w] - p[i]) * inv_w for i in range(t_len - w + 1)]
                steps_3.append(_ramp_cancelled_step_1d(m, w))
                sigs_3.append(sigma[ci][r] * scale_sig)
            if _quorum_triggered(
                (steps_3[0], steps_3[1], steps_3[2]),
                (sigs_3[0], sigs_3[1], sigs_3[2]),
                lims[ci],
                _AWB_Z_3ROI,
                _AWB_Z_2ROI,
            ):
                return True

    w_edge = _AWB_W_EDGE
    w_min = _AWB_SCALES[0][0]
    e_set = set(range(w_edge, min(w_min + 1, t_len - w_edge + 1)))
    e_set.update(range(max(w_edge, t_len - w_min), t_len - w_edge + 1))
    e_idx = sorted(e_set)
    inv_we = 1.0 / float(w_edge)
    scale_e = math.sqrt(2.0 / float(w_edge))
    for ci in range(3):
        steps_3 = []
        sigs_3 = []
        for r in range(3):
            p = cs[ci][r]
            m_e = [(p[i + w_edge] - p[i]) * inv_we for i in range(t_len - w_edge + 1)]
            steps_3.append([m_e[idx] - m_e[idx - w_edge] for idx in e_idx])
            sigs_3.append(sigma[ci][r] * scale_e)
        if _quorum_triggered(
            (steps_3[0], steps_3[1], steps_3[2]),
            (sigs_3[0], sigs_3[1], sigs_3[2]),
            _AWB_EDGE_LIMITS[ci],
            _AWB_Z_3ROI,
            _AWB_Z_2ROI,
        ):
            return True
    return False


# ---------------------------------------------------------------------------
# Flicker Veto SpectralBasis (Rules V1-V4, exact match to 923f375)
# ---------------------------------------------------------------------------

class FlickerSpectralBasis:
    """Precomputed pure-stdlib trigonometric basis for Rules V1-V4 (923f375)."""

    def __init__(self, n_rows: int = 32) -> None:
        self.n_rows = n_rows
        self.hann600 = _HANN_600
        self.hann200 = _HANN_200
        self.hann200_pow = _HANN_200_E
        self.hann100 = _HANN_100
        self.rayleigh_bpms = tuple(range(42, 181, 3))
        self.v3_bg_bpms = tuple(range(42, 181, 9))

        # 200-sample @ 10 Hz -> N_dft = 600 -> exact 1 BPM/bin
        self._c200_dec: Dict[int, Tuple[float, ...]] = {}
        self._s200_dec: Dict[int, Tuple[float, ...]] = {}
        for k in range(6, 211):
            w = TWO_PI * k / 600.0
            self._c200_dec[k] = tuple(math.cos(w * i) for i in range(200))
            self._s200_dec[k] = tuple(math.sin(w * i) for i in range(200))

        # 100-sample half-window @ 10 Hz -> N_dft = 600 -> exact 1 BPM/bin
        self._c100_dec: Dict[int, Tuple[float, ...]] = {}
        self._s100_dec: Dict[int, Tuple[float, ...]] = {}
        for k in range(42, 181):
            w = TWO_PI * k / 600.0
            self._c100_dec[k] = tuple(math.cos(w * i) for i in range(100))
            self._s100_dec[k] = tuple(math.sin(w * i) for i in range(100))

        # Welch MSC: 5 segments x 200 frames (6.67 s @ 30 Hz), 50% overlap (step 100)
        # 200 frames @ 30 Hz -> f = k/60 Hz -> 2*pi*(k/60)/30 = 2*pi*k/1800
        self._welch_starts = (0, 100, 200, 300, 400)
        self._welch_hann = _HANN_200
        self._c_welch: Dict[int, Tuple[float, ...]] = {}
        self._s_welch: Dict[int, Tuple[float, ...]] = {}
        for k in range(42, 361):
            w = TWO_PI * k / 1800.0
            self._c_welch[k] = tuple(math.cos(w * i) for i in range(200))
            self._s_welch[k] = tuple(math.sin(w * i) for i in range(200))

        # 600-sample @ 30 Hz for exact complex DFT at cardiac bins
        self._c600: Dict[int, Tuple[float, ...]] = {}
        self._s600: Dict[int, Tuple[float, ...]] = {}
        for k in range(6, 181):
            w = TWO_PI * k / 1800.0
            self._c600[k] = tuple(math.cos(w * i) for i in range(600))
            self._s600[k] = tuple(math.sin(w * i) for i in range(600))

        # Spatial sinusoids for Rule V3 (f_y in 0.5, 1.0, ..., 12.0 cycles/frame)
        self._cy: List[Tuple[float, ...]] = []
        self._sy: List[Tuple[float, ...]] = []
        for idx in range(1, 25):
            fy = 0.5 * idx
            w = TWO_PI * fy / float(n_rows)
            self._cy.append(tuple(math.cos(w * r) for r in range(n_rows)))
            self._sy.append(tuple(math.sin(w * r) for r in range(n_rows)))

    def _windowed_centered(self, xs: Sequence[float], hw: Tuple[float, ...]) -> List[float]:
        m = sum(xs) / len(xs)
        return [(xs[i] - m) * hw[i] for i in range(len(xs))]

    def power600(self, xs: Sequence[float], bins: Sequence[int]) -> Dict[int, float]:
        w = self._windowed_centered(xs, self.hann600)
        out: Dict[int, float] = {}
        for k in bins:
            re = sum(map(mul, w, self._c600[k]))
            im = sum(map(mul, w, self._s600[k]))
            out[k] = re * re + im * im
        return out

    def dft600_complex(self, xs: Sequence[float], bins: Sequence[int]) -> Dict[int, complex]:
        w = self._windowed_centered(xs, self.hann600)
        out: Dict[int, complex] = {}
        for k in bins:
            re = sum(map(mul, w, self._c600[k]))
            im = -sum(map(mul, w, self._s600[k]))
            out[k] = complex(re, im)
        return out

    def half_window_normalized_from_dec(self, dec_half: Sequence[float], bins: Sequence[int]) -> Dict[int, float]:
        w = self._windowed_centered(dec_half, self.hann100)
        full_p = {}
        tot = 0.0
        for k in BPM_BINS:
            re = sum(map(mul, w, self._c100_dec[k]))
            im = sum(map(mul, w, self._s100_dec[k]))
            p = re * re + im * im
            full_p[k] = p
            tot += p
        inv = 1.0 / (tot if tot > 1e-18 else 1e-18)
        return {k: full_p[k] * inv for k in bins}

    def peak_and_local_spectrum(
        self, xs: Sequence[float], check_outside: bool = True
    ) -> Tuple[int, int, float, Dict[int, float]]:
        dec = boxcar3x2_decimate3(xs)
        w = self._windowed_centered(dec, self.hann200)
        c_tab = self._c200_dec
        s_tab = self._s200_dec
        bins = OUTSIDE_BAND_BINS if check_outside else BPM_BINS
        pwr: Dict[int, float] = {}
        for k in bins:
            re = sum(map(mul, w, c_tab[k]))
            im = sum(map(mul, w, s_tab[k]))
            pwr[k] = re * re + im * im
        best_in = max(BPM_BINS, key=lambda k: pwr[k])
        best_all = max(bins, key=lambda k: pwr[k])
        tot = sum(pwr[k] for k in BPM_BINS)
        lo = max(42, best_in - 3)
        hi = min(180, best_in + 3)
        local_e = sum(pwr[k] for k in range(lo, hi + 1)) / (tot if tot > 1e-18 else 1e-18)
        return best_in, best_all, local_e, pwr

    def local_energy_and_snr_from_dec(self, dec: Sequence[float], bpm: int) -> Tuple[float, float]:
        w = self._windowed_centered(dec, self.hann200)
        c_tab = self._c200_dec
        s_tab = self._s200_dec
        lo = max(42, bpm - 3)
        hi = min(180, bpm + 3)
        eval_bins = sorted(set(self.rayleigh_bpms) | set(range(lo, hi + 1)))
        pwr: Dict[int, float] = {}
        for k in eval_bins:
            re = sum(map(mul, w, c_tab[k]))
            im = sum(map(mul, w, s_tab[k]))
            pwr[k] = re * re + im * im
        # Approximate total cardiac energy from Rayleigh grid (3-BPM spacing -> *3)
        tot = 3.0 * sum(pwr[k] for k in self.rayleigh_bpms)
        local_e = sum(pwr[k] for k in range(lo, hi + 1)) / (tot if tot > 1e-18 else 1e-18)
        local_max = max(pwr[k] for k in range(lo, hi + 1))
        med = median_fast([pwr[k] for k in self.rayleigh_bpms])
        snr = local_max / (med if med > 1e-18 else 1e-18)
        return local_e, snr

    def local_energy_and_snr_at(self, xs: Sequence[float], bpm: int) -> Tuple[float, float]:
        return self.local_energy_and_snr_from_dec(boxcar3x2_decimate3(xs), bpm)

    def welch_segment_dfts(self, xs: Sequence[float], bins: Sequence[int]) -> Dict[int, List[complex]]:
        out: Dict[int, List[complex]] = {k: [] for k in bins}
        hw = self._welch_hann
        cw = self._c_welch
        sw = self._s_welch
        for st in self._welch_starts:
            seg = xs[st : st + 200]
            m = sum(seg) / 200.0
            w = [(seg[i] - m) * hw[i] for i in range(200)]
            for k in bins:
                re = sum(map(mul, w, cw[k]))
                im = -sum(map(mul, w, sw[k]))
                out[k].append(complex(re, im))
        return out

    def welch_msc_from_dfts(
        self,
        dx: Dict[int, List[complex]],
        dy: Dict[int, List[complex]],
        bins: Sequence[int],
    ) -> Dict[int, float]:
        out: Dict[int, float] = {}
        for k in bins:
            xs = dx[k]
            ys = dy[k]
            sxy = 0j
            sxx = 0.0
            syy = 0.0
            for a, b in zip(xs, ys):
                sxy += a * b.conjugate()
                sxx += a.real * a.real + a.imag * a.imag
                syy += b.real * b.real + b.imag * b.imag
            denom = sxx * syy
            out[k] = (sxy.real * sxy.real + sxy.imag * sxy.imag) / denom if denom > 1e-24 else 0.0
        return out

    def inband_rms_ratio(self, xs: Sequence[float]) -> float:
        dc = abs(sum(xs) / len(xs))
        if dc < 1e-9:
            return 0.0
        dec = boxcar3x2_decimate3(xs)
        w = self._windowed_centered(dec, self.hann200)
        c_tab = self._c200_dec
        s_tab = self._s200_dec
        band_e = 0.0
        for k in self.rayleigh_bpms:
            re = sum(map(mul, w, c_tab[k]))
            im = sum(map(mul, w, s_tab[k]))
            band_e += re * re + im * im
        var_inband = (2.0 * band_e) / (200.0 * self.hann200_pow)
        return math.sqrt(var_inband) / dc

    def rs_banding_2d_metrics(
        self, row_series: Sequence[Sequence[float]], target_bpm: int, rms_floor: float = 0.0
    ) -> Tuple[float, float]:
        """Rule V3 2D spatiotemporal traveling-wave detector over |f_y| in [0.5, 12.0] (923f375)."""
        n_rows = len(row_series)
        hann = self.hann200
        c_dec = self._c200_dec
        s_dec = self._s200_dec

        dec_rows: List[List[float]] = []
        dc_sum = 0.0
        for r in range(n_rows):
            raw = row_series[r]
            m = sum(raw) / len(raw)
            dc_sum += m
            centered = [v - m for v in raw]
            dec = boxcar3x2_decimate3(centered)
            dm = sum(dec) / len(dec)
            dec_rows.append([(dec[i] - dm) * hann[i] for i in range(200)])
        dc_mean = abs(dc_sum / n_rows)

        target_bins = tuple(range(max(39, target_bpm - 3), min(183, target_bpm + 3) + 1))
        bg_temp_bins = self.v3_bg_bpms
        all_bins = sorted(set(bg_temp_bins) | set(target_bins))
        bg_set = set(bg_temp_bins)
        target_set = set(target_bins)

        a_mat: Dict[int, List[float]] = {k: [0.0] * n_rows for k in all_bins}
        b_mat: Dict[int, List[float]] = {k: [0.0] * n_rows for k in all_bins}
        inband_row_e = 0.0
        for r in range(n_rows):
            wr = dec_rows[r]
            for k in bg_temp_bins:
                re = sum(map(mul, wr, c_dec[k]))
                im = -sum(map(mul, wr, s_dec[k]))
                a_mat[k][r] = re
                b_mat[k][r] = im
                inband_row_e += re * re + im * im

        if dc_mean > 1e-9:
            var_inband = (6.0 * inband_row_e) / (n_rows * 200.0 * self.hann200_pow)
            inband_rms_ratio = math.sqrt(var_inband) / dc_mean
        else:
            inband_rms_ratio = 0.0

        # Exact mathematical short-circuit: Rule V3 requires inband_rms_ratio >= rms_floor
        if rms_floor > 0.0 and inband_rms_ratio < rms_floor:
            return 0.0, inband_rms_ratio

        for r in range(n_rows):
            wr = dec_rows[r]
            for k in target_bins:
                if k in bg_set:
                    continue
                a_mat[k][r] = sum(map(mul, wr, c_dec[k]))
                b_mat[k][r] = -sum(map(mul, wr, s_dec[k]))

        cy_list = self._cy
        sy_list = self._sy
        bg_powers: List[float] = []
        peak_power = 0.0
        for k in all_bins:
            ar = a_mat[k]
            br = b_mat[k]
            is_bg = k in bg_set
            is_tgt = k in target_set
            if is_tgt:
                for idx in range(len(cy_list)):
                    cy = cy_list[idx]
                    sy = sy_list[idx]
                    ca = sum(map(mul, ar, cy))
                    sa = sum(map(mul, ar, sy))
                    cb = sum(map(mul, br, cy))
                    sb = sum(map(mul, br, sy))
                    p_pos = (ca + sb) * (ca + sb) + (cb - sa) * (cb - sa)
                    p_neg = (ca - sb) * (ca - sb) + (cb + sa) * (cb + sa)
                    if is_bg and (idx & 1):
                        bg_powers.append(p_pos)
                        bg_powers.append(p_neg)
                    if p_pos > peak_power:
                        peak_power = p_pos
                    if p_neg > peak_power:
                        peak_power = p_neg
            elif is_bg:
                for idx in range(1, len(cy_list), 2):
                    cy = cy_list[idx]
                    sy = sy_list[idx]
                    ca = sum(map(mul, ar, cy))
                    sa = sum(map(mul, ar, sy))
                    cb = sum(map(mul, br, cy))
                    sb = sum(map(mul, br, sy))
                    bg_powers.append((ca + sb) * (ca + sb) + (cb - sa) * (cb - sa))
                    bg_powers.append((ca - sb) * (ca - sb) + (cb + sa) * (cb + sa))

        med_power = median_fast(bg_powers)
        if med_power <= 1e-24:
            return 0.0, inband_rms_ratio
        return peak_power / med_power, inband_rms_ratio


# ---------------------------------------------------------------------------
# Jaw-Veto Kinematic 1-BPM Spectral Helpers (1b43878)
# ---------------------------------------------------------------------------

def _make_kin_basis(n: int, n_dft: int, k_lo: int, k_hi: int) -> Tuple[Dict[int, Tuple[float, ...]], Dict[int, Tuple[float, ...]]]:
    c_tbl: Dict[int, Tuple[float, ...]] = {}
    s_tbl: Dict[int, Tuple[float, ...]] = {}
    base = TWO_PI / float(n_dft)
    for k in range(k_lo, k_hi + 1):
        w = base * k
        c_tbl[k] = tuple(math.cos(w * i) for i in range(n))
        s_tbl[k] = tuple(-math.sin(w * i) for i in range(n))
    return c_tbl, s_tbl


_KIN_COS_300, _KIN_SIN_300 = _make_kin_basis(300, 900, KIN_BPM_LO, KIN_BPM_HI)
_KIN_COS_200, _KIN_SIN_200 = _make_kin_basis(200, 600, KIN_BPM_LO, KIN_BPM_HI)


def _inv_box_gain(m: int, n_dft: int, k_lo: int, k_hi: int) -> Dict[int, float]:
    out: Dict[int, float] = {}
    for k in range(k_lo, k_hi + 1):
        f_norm = k / float(m * n_dft)  # exact normalized frequency cycles/sample at 30 Hz
        g = sinc(m * f_norm) if abs(f_norm) > 1e-12 else 1.0
        out[k] = 1.0 / max(abs(g), 0.1)
    return out


_INV_GAIN_2 = _inv_box_gain(2, 900, KIN_BPM_LO, KIN_BPM_HI)
_INV_GAIN_3 = _inv_box_gain(3, 600, KIN_BPM_LO, KIN_BPM_HI)


def analyze_kinematic_spectrum(
    seq: Sequence[float],
    fast_10hz: bool = False,
    rms_skip_thr: float = 0.0,
) -> Tuple[float, float, float, float, int, int, float, float, Dict[int, float], float, float]:
    """Exact 1-BPM kinematic PSD analysis matching jaw_veto/veto.py (1b43878)."""
    det = linear_detrend(seq)
    full_rms = rms(det)
    # By Parseval, cardiac_rms <= full_rms; skip expensive 147-bin DFT when strictly below gate floor
    if rms_skip_thr > 0.0 and full_rms < rms_skip_thr:
        return full_rms, 0.0, 0.0, 0.0, CHEW_BPM_LO, BPM_MIN_INT, 0.0, 0.0, {}, 1.0, 1.0
    w600 = list(map(mul, det, _HANN_600))
    rms_full_sq = sum(map(mul, w600, w600)) / _HANN_600_E

    pwr: Dict[int, float] = {}
    if fast_10hz:
        total_e = _PARSEVAL_200 * rms_full_sq
        inv3 = 1.0 / 3.0
        dec = [(det[i] + det[i + 1] + det[i + 2]) * inv3 for i in range(0, N_FRAMES, 3)]
        win = list(map(mul, dec, _HANN_200))
        for k in range(KIN_BPM_LO, KIN_BPM_HI + 1):
            g = _INV_GAIN_3[k]
            re = sum(map(mul, win, _KIN_COS_200[k])) * g
            im = sum(map(mul, win, _KIN_SIN_200[k])) * g
            pwr[k] = re * re + im * im
        cardiac_e = sum(pwr[b] for b in range(BPM_MIN_INT, BPM_MAX_INT + 1))
        cardiac_rms = math.sqrt(cardiac_e / _PARSEVAL_200) if cardiac_e > 0.0 else 0.0
    else:
        total_e = _PARSEVAL_300 * rms_full_sq
        dec = [(det[i] + det[i + 1]) * 0.5 for i in range(0, N_FRAMES, 2)]
        win = list(map(mul, dec, _HANN_300))
        for k in range(KIN_BPM_LO, KIN_BPM_HI + 1):
            g = _INV_GAIN_2[k]
            re = sum(map(mul, win, _KIN_COS_300[k])) * g
            im = sum(map(mul, win, _KIN_SIN_300[k])) * g
            pwr[k] = re * re + im * im
        cardiac_e = sum(pwr[b] for b in range(BPM_MIN_INT, BPM_MAX_INT + 1))
        cardiac_rms = math.sqrt(cardiac_e / _PARSEVAL_300) if cardiac_e > 0.0 else 0.0

    med_cardiac = max(1e-15, statistics.median([pwr[b] for b in range(BPM_MIN_INT, BPM_MAX_INT + 1)]))
    denom_e = max(1e-15, total_e)

    def _best_in_range(lo: int, hi: int, require_local_max: bool = False) -> Tuple[int, float, float]:
        best_b = -1
        best_v = -1.0
        for b in range(lo, hi + 1):
            v = pwr[b]
            if require_local_max and (v < pwr.get(b - 1, 0.0) or v < pwr.get(b + 1, 0.0)):
                continue
            if v > best_v:
                best_v = v
                best_b = b
        if best_b < 0:
            return lo, 0.0, 0.0
        lobe_e = sum(pwr[k] for k in range(max(KIN_BPM_LO, best_b - 4), min(KIN_BPM_HI, best_b + 4) + 1))
        conc = lobe_e / denom_e
        peak_mean = sum(pwr[k] for k in range(max(BPM_MIN_INT, best_b - 2), min(BPM_MAX_INT, best_b + 2) + 1)) / 5.0
        prom = peak_mean / med_cardiac
        return best_b, conc, prom

    chew_bpm, chew_conc, chew_prom = _best_in_range(CHEW_BPM_LO, CHEW_BPM_HI, require_local_max=True)
    peak_bpm, peak_conc, peak_prom = _best_in_range(BPM_MIN_INT, BPM_MAX_INT, require_local_max=False)
    return (
        full_rms,
        cardiac_rms,
        chew_conc,
        chew_prom,
        chew_bpm,
        peak_bpm,
        peak_conc,
        peak_prom,
        pwr,
        denom_e,
        med_cardiac,
    )


def local_alias_collision(
    pwr: Dict[int, float],
    total_e: float,
    med_cardiac: float,
    bpm_cand: int,
    conc_thr: float,
    prom_thr: float,
    tol_bpm: int = 9,
) -> Tuple[bool, int, float, float]:
    """Check if kinematic PSD collides with bpm_cand, 0.5x, or 2x within +-tol_bpm (1b43878)."""
    targets: List[int] = [bpm_cand]
    half_b = int(round(0.5 * bpm_cand))
    if BPM_MIN_INT <= half_b <= BPM_MAX_INT:
        targets.append(half_b)
    dbl_b = 2 * bpm_cand
    if BPM_MIN_INT <= dbl_b <= BPM_MAX_INT:
        targets.append(dbl_b)

    best_hit = (False, bpm_cand, 0.0, 0.0)
    for tgt in targets:
        lo = max(BPM_MIN_INT, tgt - tol_bpm)
        hi = min(BPM_MAX_INT, tgt + tol_bpm)
        b_loc = lo
        v_loc = -1.0
        for b in range(lo, hi + 1):
            if pwr[b] > v_loc:
                v_loc = pwr[b]
                b_loc = b
        lobe_e = sum(pwr[k] for k in range(max(KIN_BPM_LO, b_loc - 4), min(KIN_BPM_HI, b_loc + 4) + 1))
        conc = lobe_e / total_e
        peak_mean = sum(pwr[k] for k in range(max(BPM_MIN_INT, b_loc - 2), min(BPM_MAX_INT, b_loc + 2) + 1)) / 5.0
        prom = peak_mean / med_cardiac
        if conc >= conc_thr and prom >= prom_thr:
            if not best_hit[0] or conc > best_hit[2]:
                best_hit = (True, b_loc, conc, prom)
    return best_hit


def common_mode_ratio(
    rois_rgb: Sequence[Tuple[Sequence[float], Sequence[float], Sequence[float]]]
) -> float:
    """Common-mode RGB variance fraction across ROIs matching macpulse/features.py."""
    m = len(rois_rgb)
    n = len(rois_rgb[0][0])
    inv_n = 1.0 / float(n)
    inv_m = 1.0 / float(m)
    inv_nm = 1.0 / float(n * m)
    max_common = 0.0
    for c in range(3):
        cols = []
        total_sq = 0.0
        for roi in rois_rgb:
            vals = roi[c]
            mc = sum(vals) * inv_n
            centered = [v - mc for v in vals]
            total_sq += sum(map(mul, centered, centered))
            cols.append(centered)
        mean_sq = 0.0
        for i in range(n):
            s = sum(col[i] for col in cols) * inv_m
            mean_sq += s * s
        ratio = (mean_sq * inv_n) / max(1e-12, total_sq * inv_nm)
        if ratio > max_common:
            max_common = ratio
    return max_common
