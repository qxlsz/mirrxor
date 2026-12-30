"""Self-contained Stage-3 Multi-ROI v2.1 estimator ported from 5f53f5c.

Incorporates exact multi-ROI v2.1 (`5f53f5c:experiments/multi_roi_weight/estimators_v2.py`
and its 1024-pt Pease FFT DSP primitives) in pure Python 3 stdlib, plus two locked
opt-in Composite Preflight v3 interface flags (V3_PLAN.md §2.4):
  - `lower_face_active`: attenuates speech-deformed cheeks during fusion weighting
    while retaining all 7 tiles for unscaled-size voting, spillover, and LOO checks.
  - `blue_starved`: under dim warm light, requires narrowband `orth_ac` SNR >= 0.0 dB
    before `non_bvp_chrominance` vetoes, preventing broadband blue sensor noise from
    falsely vetoing clean dark faces while blocking coherent screen glare.

With both flags at their default (`False`), output is bit-identical to `5f53f5c`.
"""
from __future__ import annotations

import cmath
import math
from dataclasses import dataclass
from itertools import accumulate
from operator import add, mul, sub
from typing import Dict, List, Optional, Sequence, Tuple

# Shared multi-ROI v1/v2 constants from 5f53f5c:experiments/multi_roi_weight/estimators.py
SNR_DB_GATE: float = -2.5
HALF_AGREE_GATE: float = 0.12
BPM_EDGE_LO: float = 45.0
BPM_EDGE_HI: float = 175.0
MAX_TILE_WEIGHT: float = 0.35
LOO_SNR_DB_GATE: float = -4.5
LOO_TILE_MASS_MIN: float = 0.14
LOO_MIN_SUPPORT_TILES: int = 2

TileRGB = Tuple[Sequence[float], Sequence[float], Sequence[float]]

# --- Exact DSP primitives from 5f53f5c:experiments/multi_roi_weight/dsp.py ---
FS: float = 30.0
N_FRAMES: int = 600
POS_WIN: int = 48
CHROM_WIN: int = 45
N_FFT_FULL: int = 1024
N_FFT_HALF: int = 512
BPM_MIN: float = 42.0
BPM_MAX: float = 180.0

_FULL_BIN_BPM: float = (FS / N_FFT_FULL) * 60.0
_FULL_K_LO: int = max(1, int(math.ceil(BPM_MIN / _FULL_BIN_BPM)))
_FULL_K_HI: int = min((N_FFT_FULL >> 1) - 2, int(math.floor(BPM_MAX / _FULL_BIN_BPM)))

_HALF_BIN_BPM: float = (FS / N_FFT_HALF) * 60.0
_HALF_K_LO: int = max(1, int(math.ceil(BPM_MIN / _HALF_BIN_BPM)))
_HALF_K_HI: int = min((N_FFT_HALF >> 1) - 1, int(math.floor(BPM_MAX / _HALF_BIN_BPM)))


def _build_pease_cfft_tables(n: int) -> Tuple[List[int], List[List[complex]]]:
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
    return bitrev, stages


def _build_pease_rfft_tables(n: int) -> Tuple[List[int], List[List[complex]], List[complex]]:
    half = n >> 1
    bitrev, stages = _build_pease_cfft_tables(half)
    ang_post = -2j * math.pi / n
    post = [cmath.exp(ang_post * k) for k in range(half)]
    return bitrev, stages, post


_CFFT_CACHE: Dict[int, Tuple[List[int], List[List[complex]]]] = {
    N_FFT_HALF >> 1: _build_pease_cfft_tables(N_FFT_HALF >> 1),
    N_FFT_HALF: _build_pease_cfft_tables(N_FFT_HALF),
}

_RFFT_CACHE: Dict[int, Tuple[List[int], List[List[complex]], List[complex]]] = {
    N_FFT_HALF: _build_pease_rfft_tables(N_FFT_HALF),
    N_FFT_FULL: _build_pease_rfft_tables(N_FFT_FULL),
}

_HANN_CACHE: Dict[int, List[float]] = {
    N_FRAMES: [0.5 * (1.0 - math.cos(2.0 * math.pi * i / (N_FRAMES - 1))) for i in range(N_FRAMES)],
    N_FRAMES // 2: [
        0.5 * (1.0 - math.cos(2.0 * math.pi * i / (N_FRAMES // 2 - 1)))
        for i in range(N_FRAMES // 2)
    ],
    N_FRAMES // 4: [
        0.5 * (1.0 - math.cos(2.0 * math.pi * i / (N_FRAMES // 4 - 1)))
        for i in range(N_FRAMES // 4)
    ],
}

_HALF_BOXCAR_INV2: List[float] = [
    1.0 / max(0.25, math.cos(math.pi * k / N_FFT_HALF) ** 2) for k in range(_HALF_K_HI + 1)
]


def _cfft_256(z: Sequence[complex]) -> List[complex]:
    bitrev, stages = _CFFT_CACHE[N_FFT_HALF >> 1]
    a = [z[i] for i in bitrev]
    for tw in stages:
        u = a[0::2]
        v = list(map(mul, a[1::2], tw))
        a = list(map(add, u, v)) + list(map(sub, u, v))
    return a


def _cfft_512(z: Sequence[complex]) -> List[complex]:
    bitrev, stages = _CFFT_CACHE[N_FFT_HALF]
    a = [z[i] for i in bitrev]
    for tw in stages:
        u = a[0::2]
        v = list(map(mul, a[1::2], tw))
        a = list(map(add, u, v)) + list(map(sub, u, v))
    return a


def _rfft_core(x: Sequence[float], n_fft: int) -> Tuple[List[complex], List[complex]]:
    half = n_fft >> 1
    tables = _RFFT_CACHE.get(n_fft)
    if tables is None:
        tables = _build_pease_rfft_tables(n_fft)
        _RFFT_CACHE[n_fft] = tables
    bitrev, stages, post = tables

    nx = len(x)
    limit = nx if nx < n_fft else n_fft
    even_limit = limit - (limit & 1)
    n_pairs = even_limit >> 1
    z = list(map(complex, x[0:even_limit:2], x[1:even_limit:2]))
    if (limit & 1) == 1:
        z.append(complex(x[limit - 1], 0.0))
    if len(z) < half:
        z.extend([0j] * (half - len(z)))

    a = [z[i] for i in bitrev]
    for tw in stages:
        u = a[0::2]
        v = list(map(mul, a[1::2], tw))
        a = list(map(add, u, v)) + list(map(sub, u, v))
    return a, post


def rfft_complex(x: Sequence[float], n_fft: int) -> Tuple[List[float], List[float]]:
    """Compute full one-sided real FFT of length n_fft (returns re, im of length n_fft//2 + 1)."""
    half = n_fft >> 1
    a, post = _rfft_core(x, n_fft)

    out_re = [0.0] * (half + 1)
    out_im = [0.0] * (half + 1)
    a0 = a[0]
    out_re[0] = a0.real + a0.imag
    out_re[half] = a0.real - a0.imag

    quarter = half >> 1
    for k in range(1, quarter + 1):
        nk = half - k
        c1 = a[k]
        c2 = a[nk]
        r1 = c1.real
        i1 = c1.imag
        r2 = c2.real
        i2 = c2.imag

        er = 0.5 * (r1 + r2)
        ei = 0.5 * (i1 - i2)
        orr = 0.5 * (i1 + i2)
        oi = 0.5 * (r2 - r1)

        wk = post[k]
        tr = wk.real * orr - wk.imag * oi
        ti = wk.real * oi + wk.imag * orr

        out_re[k] = er + tr
        out_im[k] = ei + ti
        if nk != k:
            out_re[nk] = er - tr
            out_im[nk] = -ei + ti
    return out_re, out_im


def rfft_power_cardiac(x: Sequence[float], n_fft: int = N_FFT_FULL) -> List[float]:
    """Compute Hann-windowed one-sided power spectrum unpacking only cardiac-band bins."""
    half = n_fft >> 1
    n = len(x)
    pwr = [0.0] * (half + 1)
    if n == 0:
        return pwr
    mean_x = sum(x) / n
    win = _HANN_CACHE.get(n)
    if win is None:
        win = [0.5 * (1.0 - math.cos(2.0 * math.pi * i / max(1, n - 1))) for i in range(n)]
        _HANN_CACHE[n] = win
    xw = [(v - mean_x) * w for v, w in zip(x, win)]
    a, post = _rfft_core(xw, n_fft)

    bin_bpm = (FS / n_fft) * 60.0
    k_start = max(1, int(math.ceil(BPM_MIN / bin_bpm)) - 1)
    k_end = min(half - 1, int(math.floor(BPM_MAX / bin_bpm)) + 1)
    for k in range(k_start, k_end + 1):
        c1 = a[k]
        c2 = a[half - k]
        er = 0.5 * (c1.real + c2.real)
        ei = 0.5 * (c1.imag - c2.imag)
        orr = 0.5 * (c1.imag + c2.imag)
        oi = 0.5 * (c2.real - c1.real)
        wk = post[k]
        xr = er + wk.real * orr - wk.imag * oi
        xi = ei + wk.real * oi + wk.imag * orr
        pwr[k] = xr * xr + xi * xi
    return pwr


def rfft_power(x: Sequence[float], n_fft: int = N_FFT_FULL) -> List[float]:
    """Compute Hann-windowed zero-mean one-sided power spectrum (cardiac band populated)."""
    return rfft_power_cardiac(x, n_fft=n_fft)


def _dual_half_power_cardiac(x1: Sequence[float], x2: Sequence[float]) -> Tuple[List[float], List[float]]:
    """Compute cardiac-band Hann power spectra of BOTH 10 s halves in ONE 256-pt complex FFT.

    Uses 2x pair-averaging (30 Hz -> 15 Hz, Nyquist 7.5 Hz >> 3.2 Hz cardiac ceiling) with
    exact inverse-boxcar gain compensation so bin spacing (15/256 = 30/512 Hz) is identical.
    """
    n = len(x1)
    n2 = n >> 1
    d1 = list(map(add, x1[0 : 2 * n2 : 2], x1[1 : 2 * n2 : 2]))
    d2 = list(map(add, x2[0 : 2 * n2 : 2], x2[1 : 2 * n2 : 2]))
    win = _HANN_CACHE.get(n2)
    if win is None:
        win = [0.5 * (1.0 - math.cos(2.0 * math.pi * i / max(1, n2 - 1))) for i in range(n2)]
        _HANN_CACHE[n2] = win
    m1 = sum(d1) / n2
    m2 = sum(d2) / n2
    n_fft = N_FFT_HALF >> 1
    z = [complex((a - m1) * wi, (b - m2) * wi) for a, b, wi in zip(d1, d2, win)]
    if n2 < n_fft:
        z.extend([0j] * (n_fft - n2))
    Z = _cfft_256(z)

    p1 = [0.0] * (_HALF_K_HI + 1)
    p2 = [0.0] * (_HALF_K_HI + 1)
    inv2 = _HALF_BOXCAR_INV2
    for k in range(_HALF_K_LO, _HALF_K_HI + 1):
        c1 = Z[k]
        c2 = Z[n_fft - k]
        xr = 0.5 * (c1.real + c2.real)
        xi = 0.5 * (c1.imag - c2.imag)
        yr = 0.5 * (c1.imag + c2.imag)
        yi = -0.5 * (c1.real - c2.real)
        g = inv2[k]
        p1[k] = (xr * xr + xi * xi) * g
        p2[k] = (yr * yr + yi * yi) * g
    return p1, p2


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


def bandpass_cardiac(x: Sequence[float]) -> List[float]:
    """Zero-phase cardiac bandpass filter [0.65, 3.20] Hz (single forward-backward cascade)."""
    n = len(x)
    if n < 12:
        return list(x)
    mean_x = sum(x) / n
    centered = [v - mean_x for v in x]
    pad = min(24, n - 1)
    x0 = centered[0]
    xn = centered[-1]
    padded = [2.0 * x0 - centered[pad - i] for i in range(pad)] + centered + [
        2.0 * xn - centered[n - 2 - i] for i in range(pad)
    ]
    fwd = _apply_bandpass_cascade(padded)
    fwd.reverse()
    rev = _apply_bandpass_cascade(fwd)
    rev.reverse()
    return rev[pad : pad + n]


def pos_rgb(
    r: Sequence[float],
    g: Sequence[float],
    b: Sequence[float],
    win: int = POS_WIN,
) -> List[float]:
    """Exact O(N) sliding-window POS extraction (mathematically identical to pulse/pulse.py)."""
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

    # Pre-compute sliding sums via C-level map(sub, ...) slices.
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
        # Exact mathematical simplification when every window mean >= 1.0 (ms == md == c0 == 0).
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
            mr_raw = dr * inv_w
            mg_raw = dg * inv_w
            mb_raw = db * inv_w

            mr = mr_raw if mr_raw > 1.0 else 1.0
            mg = mg_raw if mg_raw > 1.0 else 1.0
            mb = mb_raw if mb_raw > 1.0 else 1.0

            ir = 1.0 / mr
            ig = 1.0 / mg
            ib = 1.0 / mb

            er = mr_raw * ir
            eg = mg_raw * ig
            eb = mb_raw * ib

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

    term_r = map(mul, r, map(sub, hi_r, lo_r))
    term_g = map(mul, g, map(sub, hi_g, lo_g))
    term_b = map(mul, b, map(sub, hi_b, lo_b))
    if all_ge_one:
        return [(vr + vg + vb) * inv_w for vr, vg, vb in zip(term_r, term_g, term_b)]
    cc0 = [0.0] + list(accumulate(c0_l))
    hi_0 = cc0[1:] + [cc0[n_win]] * (win - 1)
    lo_0 = pad_lo + cc0[:n_win]
    term_0 = map(sub, hi_0, lo_0)
    return [(vr + vg + vb + v0) * inv_w for vr, vg, vb, v0 in zip(term_r, term_g, term_b, term_0)]


def chrom_and_s12_coherence(
    r: Sequence[float],
    g: Sequence[float],
    b: Sequence[float],
    pos_unit: Sequence[float],
) -> Tuple[float, float]:
    """Compute cardiac-band |corr(POS, CHROM)| and POS corr(S1, S2) via Parseval 512-pt dual FFT.

    Uses 2x pair-averaging (30 Hz -> 15 Hz, Nyquist 7.5 Hz >> 3.2 Hz cardiac ceiling) so a
    512-pt complex FFT gives identical 0.0293 Hz/bin resolution at 2.5x higher speed.
    """
    n = len(r)
    half_n = n >> 1
    if half_n < 16:
        return 0.0, 0.0

    # 2x anti-aliased decimation (30 Hz -> 15 Hz) in C via map(add, ...).
    r2 = list(map(add, r[0 : 2 * half_n : 2], r[1 : 2 * half_n : 2]))
    g2 = list(map(add, g[0 : 2 * half_n : 2], g[1 : 2 * half_n : 2]))
    b2 = list(map(add, b[0 : 2 * half_n : 2], b[1 : 2 * half_n : 2]))
    p2 = list(map(add, pos_unit[0 : 2 * half_n : 2], pos_unit[1 : 2 * half_n : 2]))

    imr = 1.0 / max(2.0, sum(r2) / half_n)
    img = 1.0 / max(2.0, sum(g2) / half_n)
    imb = 1.0 / max(2.0, sum(b2) / half_n)
    win = _HANN_CACHE[half_n]

    pad = [0j] * (N_FFT_HALF - half_n)
    z1 = [complex((ri * imr - 1.0) * wi, (gi * img - 1.0) * wi) for ri, gi, wi in zip(r2, g2, win)] + pad
    z2 = [complex((bi * imb - 1.0) * wi, pi * wi) for bi, pi, wi in zip(b2, p2, win)] + pad

    Z1 = _cfft_512(z1)
    Z2 = _cfft_512(z2)

    # Cardiac band [0.65, 3.20] Hz at 15/512 Hz/bin -> k in [22, 109].
    s1_e = s2_e = s12_dot = xa_e = xd_e = 0.0
    xa_r: List[float] = []
    xa_i: List[float] = []
    xd_r: List[float] = []
    xd_i: List[float] = []
    p_r: List[float] = []
    p_i: List[float] = []

    for k in range(22, 110):
        nk = N_FFT_HALF - k
        c1a = Z1[k]
        c1b = Z1[nk]
        rr = 0.5 * (c1a.real + c1b.real)
        ri = 0.5 * (c1a.imag - c1b.imag)
        gr = 0.5 * (c1a.imag + c1b.imag)
        gi = -0.5 * (c1a.real - c1b.real)

        c2a = Z2[k]
        c2b = Z2[nk]
        br = 0.5 * (c2a.real + c2b.real)
        bi = 0.5 * (c2a.imag - c2b.imag)
        pr = 0.5 * (c2a.imag + c2b.imag)
        pi = -0.5 * (c2a.real - c2b.real)

        s1r = gr - br
        s1i = gi - bi
        s2r = gr + br - 2.0 * rr
        s2i = gi + bi - 2.0 * ri
        s1_e += s1r * s1r + s1i * s1i
        s2_e += s2r * s2r + s2i * s2i
        s12_dot += s1r * s2r + s1i * s2i

        xar = 3.0 * rr - 2.0 * gr
        xai = 3.0 * ri - 2.0 * gi
        xdr = 1.5 * rr + gr - 1.5 * br
        xdi = 1.5 * ri + gi - 1.5 * bi
        xa_e += xar * xar + xai * xai
        xd_e += xdr * xdr + xdi * xdi
        xa_r.append(xar)
        xa_i.append(xai)
        xd_r.append(xdr)
        xd_i.append(xdi)
        p_r.append(pr)
        p_i.append(pi)

    s12_denom = math.sqrt(s1_e * s2_e)
    s12_corr = (s12_dot / s12_denom) if s12_denom > 1e-18 else 0.0
    if s12_corr < -1.0:
        s12_corr = -1.0
    elif s12_corr > 1.0:
        s12_corr = 1.0

    alpha = math.sqrt(xa_e) / max(math.sqrt(xd_e), 1e-12)
    pc_dot = ch_e = po_e = 0.0
    for xar, xai, xdr, xdi, pr, pi in zip(xa_r, xa_i, xd_r, xd_i, p_r, p_i):
        cr = xar - alpha * xdr
        ci = xai - alpha * xdi
        pc_dot += cr * pr + ci * pi
        ch_e += cr * cr + ci * ci
        po_e += pr * pr + pi * pi

    pc_denom = math.sqrt(ch_e * po_e)
    pc_corr = (abs(pc_dot) / pc_denom) if pc_denom > 1e-18 else 0.0
    if pc_corr > 1.0:
        pc_corr = 1.0
    return pc_corr, s12_corr


def standardize(x: Sequence[float]) -> Tuple[List[float], float]:
    """Return zero-mean unit-RMS sequence and original RMS."""
    n = len(x)
    if n == 0:
        return [], 0.0
    m = sum(x) / n
    c = [v - m for v in x]
    rms = math.sqrt(sum(map(mul, c, c)) / n)
    if rms < 1e-12:
        return [0.0] * n, 0.0
    inv = 1.0 / rms
    return [v * inv for v in c], rms


def pearson_corr(x: Sequence[float], y: Sequence[float]) -> float:
    n = len(x)
    if n == 0 or n != len(y):
        return 0.0
    mx = sum(x) / n
    my = sum(y) / n
    dx = [v - mx for v in x]
    dy = [v - my for v in y]
    num = sum(map(mul, dx, dy))
    dx2 = sum(map(mul, dx, dx))
    dy2 = sum(map(mul, dy, dy))
    denom = math.sqrt(dx2 * dy2)
    if denom < 1e-15:
        return 0.0
    val = num / denom
    return -1.0 if val < -1.0 else (1.0 if val > 1.0 else val)


def spectral_metrics_with_power(
    trace: Sequence[float],
    fs: float = FS,
    n_fft: int = N_FFT_FULL,
) -> Tuple[Dict[str, float], List[float]]:
    """Compute cardiac-band peak BPM, De Haan SNR (dB), split-half agreement, and power spectrum."""
    pwr = rfft_power_cardiac(trace, n_fft)
    bin_bpm = (fs / n_fft) * 60.0
    k_lo = _FULL_K_LO if (fs == FS and n_fft == N_FFT_FULL) else max(1, int(math.ceil(BPM_MIN / bin_bpm)))
    k_hi = _FULL_K_HI if (fs == FS and n_fft == N_FFT_FULL) else min(len(pwr) - 2, int(math.floor(BPM_MAX / bin_bpm)))

    best_k = k_lo
    best_p = -1.0
    for k in range(k_lo, k_hi + 1):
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
        delta = 0.5 * (p_l - p_r) / denom
        if delta < -0.5:
            delta = -0.5
        elif delta > 0.5:
            delta = 0.5
    bpm_hat = (best_k + delta) * bin_bpm

    snr_lin, snr_db, sig_frac = snr_at_bpm(pwr, bpm_hat, fs, n_fft)

    half_n = len(trace) >> 1
    p1, p2 = _dual_half_power_cardiac(trace[:half_n], trace[half_n:])

    inv_s1 = 1.0 / (sum(p1[_HALF_K_LO : _HALF_K_HI + 1]) + 1e-18)
    inv_s2 = 1.0 / (sum(p2[_HALF_K_LO : _HALF_K_HI + 1]) + 1e-18)
    scale = math.sqrt(inv_s1 * inv_s2)
    sqrt = math.sqrt
    half_agree = 0.0
    half_bhatt = 0.0
    for k in range(_HALF_K_LO, _HALF_K_HI + 1):
        geom = sqrt(p1[k] * p2[k]) * scale
        half_bhatt += geom
        if abs(k * _HALF_BIN_BPM - bpm_hat) <= 4.5:
            half_agree += geom

    metrics = {
        "bpm_hat": bpm_hat,
        "snr_lin": snr_lin,
        "snr_db": snr_db,
        "sig_frac": sig_frac,
        "half_agree": half_agree,
        "half_bhatt": half_bhatt,
    }
    return metrics, pwr


def spectral_metrics(
    trace: Sequence[float],
    fs: float = FS,
    n_fft: int = N_FFT_FULL,
) -> Dict[str, float]:
    metrics, _ = spectral_metrics_with_power(trace, fs=fs, n_fft=n_fft)
    return metrics


def snr_at_bpm(
    pwr: Sequence[float],
    target_bpm: float,
    fs: float = FS,
    n_fft: int = N_FFT_FULL,
) -> Tuple[float, float, float]:
    """Evaluate De Haan cardiac-band SNR (linear, dB) and signal mass fraction at target_bpm."""
    bin_bpm = (fs / n_fft) * 60.0
    k_lo = _FULL_K_LO if (fs == FS and n_fft == N_FFT_FULL) else max(1, int(math.ceil(BPM_MIN / bin_bpm)))
    k_hi = _FULL_K_HI if (fs == FS and n_fft == N_FFT_FULL) else min(len(pwr) - 1, int(math.floor(BPM_MAX / bin_bpm)))

    sig_p = 0.0
    noise_p = 0.0
    total_p = 0.0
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


# --- Shared weight helpers from 5f53f5c:experiments/multi_roi_weight/estimators.py ---

def _percentile(sorted_vals: Sequence[float], q: float) -> float:
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = min(n - 1, lo + 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac

def _cap_and_normalize_weights(raw_weights: Sequence[float], w_max: float = MAX_TILE_WEIGHT) -> List[float]:
    """Normalize nonnegative weights while strictly capping every weight at w_max."""
    k_count = len(raw_weights)
    if k_count == 0:
        return []
    total = sum(raw_weights)
    if total <= 1e-18:
        return [1.0 / k_count] * k_count

    w = [max(0.0, v) / total for v in raw_weights]
    capped = [False] * k_count
    for _ in range(k_count):
        overflow = False
        fixed_sum = 0.0
        free_sum = 0.0
        for i in range(k_count):
            if capped[i]:
                fixed_sum += w[i]
            elif w[i] > w_max:
                w[i] = w_max
                capped[i] = True
                fixed_sum += w_max
                overflow = True
            else:
                free_sum += w[i]
        if not overflow:
            break
        rem = max(0.0, 1.0 - fixed_sum)
        if free_sum > 1e-18:
            scale = rem / free_sum
            for i in range(k_count):
                if not capped[i]:
                    w[i] *= scale
        else:
            n_free = sum(1 for c in capped if not c)
            if n_free > 0:
                fill = rem / n_free
                for i in range(k_count):
                    if not capped[i]:
                        w[i] = fill
            break
    s = sum(w)
    if s > 1e-18:
        w = [v / s for v in w]
    return w


# --- Exact Multi-ROI v2.1 estimator from 5f53f5c:experiments/multi_roi_weight/estimators_v2.py ---
# Locked v2 constants (V2_PLAN.md §2).
RMS_MAX: float = 0.010

# Unscaled-size cross-tile consensus voting with symmetric abstention (v2.1).
VOTE_FRAC: float = 0.30
VOTE_YES_NOISE_MULT: float = 1.30
VOTE_MAX_NOISE_FRAC: float = 0.55

# Size-excluded spillover veto.
SPILLOVER_RATIO: float = 2.5
SPILLOVER_SIG_FRAC: float = 0.30
SPILLOVER_SNR_DB: float = 0.0

# Hardened spectral persistence & half-window gates (v2.1).
HALF_AMP_RATIO_MIN: float = 0.25
RIVAL_RATIO_MIN: float = 1.80
LOCAL_ANNULUS_RATIO_MIN: float = 12.5
STEADY_AUTOCORR_LONG_MIN: float = 0.32
STEADY_HALF_BPM_TOL: float = 6.0
STEADY_HALF_RIVAL_MIN: float = 1.25
STEADY_HALF_RIVAL_GEOM_MIN: float = 1.50
RAMP_HALF_DIFF_MAX: float = 24.0
RAMP_MEAN_TOL: float = 5.5
RAMP_MID_TOL: float = 6.0
RAMP_HALF_RIVAL_MIN: float = 2.20
RAMP_HALF_SNR_DB_MIN: float = 1.50

# Orthonormal chromatic BVP basis (orthogonal to (1, 1, 1), unit norm).
_C_BVP_R: float = -0.6841068112202634
_C_BVP_G: float = 0.7282427345247965
_C_BVP_B: float = -0.0441359233045331
_C_ORTH_R: float = 0.44042159930482515
_C_ORTH_G: float = 0.3652272393026249
_C_ORTH_B: float = -0.8056488386074501

BVP_CHR_PURITY_MIN: float = 0.65
BVP_ANTI_POL_THRESH: float = -0.25
BVP_ANTI_LUM_NOISE_MULT: float = 3.0
BVP_ANTI_LUM_CHR_RATIO: float = 1.5

# Per-tile anti-BVP jaw attenuation.
TILE_ANTI_POL_THRESH: float = -0.30
TILE_ANTI_LUM_AMP_MIN: float = 0.003
TILE_ANTI_LUM_CHR_RATIO: float = 2.0
TILE_ANTI_SNR_DB_MIN: float = -1.0
TILE_ANTI_WEIGHT_FACTOR: float = 0.05

# Optional external hook thresholds.
BG_POS_SNR_DB_MIN: float = -1.0
BG_POS_MASS_MIN: float = 0.22
BG_POS_AMP_FRAC: float = 0.35
BG_LUM_SNR_DB_MIN: float = 2.0
BG_LUM_MASS_MIN: float = 0.28
BG_LUM_AMP_FRAC: float = 0.35

JAW_RMS_MIN: float = 0.004
JAW_SNR_DB_MIN: float = -1.0
JAW_MASS_MIN: float = 0.22

_HANN_V2: Dict[int, List[float]] = {
    N_FRAMES: [0.5 * (1.0 - math.cos(2.0 * math.pi * i / (N_FRAMES - 1))) for i in range(N_FRAMES)],
    N_FRAMES // 2: [
        0.5 * (1.0 - math.cos(2.0 * math.pi * i / (N_FRAMES // 2 - 1)))
        for i in range(N_FRAMES // 2)
    ],
    N_FRAMES // 4: [
        0.5 * (1.0 - math.cos(2.0 * math.pi * i / (N_FRAMES // 4 - 1)))
        for i in range(N_FRAMES // 4)
    ],
}


@dataclass(frozen=True)
class EstimateResultV2:
    bpm: Optional[float]
    candidate_bpm: float
    snr_db: float
    half_agree: float
    reason: Optional[str]
    weights: Tuple[float, ...]
    loo_snr_db: Optional[float] = None
    support_tiles: Optional[int] = None
    votes_for: int = 0
    votes_against: int = 0
    votes_abstain: int = 0
    peak_rival_ratio: float = 0.0
    local_annulus_ratio: float = 0.0
    autocorr_long: float = 0.0
    bvp_chr_purity: float = 0.0
    bvp_lum_polarity: float = 0.0
    half_amp_ratio: float = 0.0
    bg_veto_triggered: bool = False
    jaw_veto_triggered: bool = False


def _get_hann(n: int) -> List[float]:
    win = _HANN_V2.get(n)
    if win is None:
        denom = max(1, n - 1)
        win = [0.5 * (1.0 - math.cos(2.0 * math.pi * i / denom)) for i in range(n)]
        _HANN_V2[n] = win
    return win


def _refusal(reason: str, k_count: int) -> EstimateResultV2:
    return EstimateResultV2(
        bpm=None,
        candidate_bpm=0.0,
        snr_db=-120.0,
        half_agree=0.0,
        reason=reason,
        weights=tuple(0.0 for _ in range(max(0, k_count))),
    )


def _apply_bandpass_fs(x: Sequence[float], fs: float) -> List[float]:
    if abs(fs - FS) < 1e-9:
        return bandpass_cardiac(x)
    n = len(x)
    if n < 12:
        return list(x)
    hb0, hb1, hb2, ha1, ha2 = _biquad_highpass_coeffs(0.65, fs)
    lb0, lb1, lb2, la1, la2 = _biquad_lowpass_coeffs(3.20, fs)

    def _cascade(seq: Sequence[float]) -> List[float]:
        out = [0.0] * len(seq)
        hx1 = hx2 = hy1 = hy2 = 0.0
        lx1 = lx2 = ly1 = ly2 = 0.0
        for i, x0 in enumerate(seq):
            hy0 = hb0 * x0 + hb1 * hx1 + hb2 * hx2 - ha1 * hy1 - ha2 * hy2
            hx2, hx1 = hx1, x0
            hy2, hy1 = hy1, hy0
            ly0 = lb0 * hy0 + lb1 * lx1 + lb2 * lx2 - la1 * ly1 - la2 * ly2
            lx2, lx1 = lx1, hy0
            ly2, ly1 = ly1, ly0
            out[i] = ly0
        return out

    mean_x = sum(x) / n
    centered = [v - mean_x for v in x]
    pad = min(24, n - 1)
    x0 = centered[0]
    xn = centered[-1]
    padded = (
        [2.0 * x0 - centered[pad - i] for i in range(pad)]
        + centered
        + [2.0 * xn - centered[n - 2 - i] for i in range(pad)]
    )
    fwd = _cascade(padded)
    fwd.reverse()
    rev = _cascade(fwd)
    rev.reverse()
    return rev[pad : pad + n]


def _rfft_power_cardiac_fs(x: Sequence[float], fs: float, n_fft: int = N_FFT_FULL) -> List[float]:
    half = n_fft >> 1
    n = len(x)
    pwr = [0.0] * (half + 1)
    if n == 0:
        return pwr
    mean_x = sum(x) / n
    win = _get_hann(n)
    xw = [(v - mean_x) * w for v, w in zip(x, win)]
    a, post = _rfft_core(xw, n_fft)

    bin_bpm = (fs / n_fft) * 60.0
    k_start = max(1, int(math.ceil(BPM_MIN / bin_bpm)) - 2)
    k_end = min(half - 1, int(math.floor(BPM_MAX / bin_bpm)) + 2)
    for k in range(k_start, k_end + 1):
        c1 = a[k]
        c2 = a[half - k]
        er = 0.5 * (c1.real + c2.real)
        ei = 0.5 * (c1.imag - c2.imag)
        orr = 0.5 * (c1.imag + c2.imag)
        oi = 0.5 * (c2.real - c1.real)
        wk = post[k]
        xr = er + wk.real * orr - wk.imag * oi
        xi = ei + wk.real * oi + wk.imag * orr
        pwr[k] = xr * xr + xi * xi
    return pwr


def _dual_half_power_fs(
    x1: Sequence[float],
    x2: Sequence[float],
    fs: float,
) -> Tuple[List[float], List[float]]:
    if len(x1) == N_FRAMES // 2 and len(x2) == N_FRAMES // 2 and abs(fs - FS) < 1e-9:
        p1, p2 = _dual_half_power_cardiac(x1, x2)
        # Ensure k_hi + 1 exists for parabolic peak interpolation if needed.
        return p1, p2
    return (
        _rfft_power_cardiac_fs(x1, fs, N_FFT_HALF),
        _rfft_power_cardiac_fs(x2, fs, N_FFT_HALF),
    )


def _chrom_and_s12_fs(
    r: Sequence[float],
    g: Sequence[float],
    b: Sequence[float],
    pos_unit: Sequence[float],
    fs: float,
) -> Tuple[float, float]:
    if len(r) == N_FRAMES and abs(fs - FS) < 1e-9:
        return chrom_and_s12_coherence(r, g, b, pos_unit)
    n = len(r)
    half_n = n >> 1
    if half_n < 16 or half_n > N_FFT_HALF:
        return 0.0, 0.0

    r2 = list(map(add, r[0 : 2 * half_n : 2], r[1 : 2 * half_n : 2]))
    g2 = list(map(add, g[0 : 2 * half_n : 2], g[1 : 2 * half_n : 2]))
    b2 = list(map(add, b[0 : 2 * half_n : 2], b[1 : 2 * half_n : 2]))
    p2 = list(map(add, pos_unit[0 : 2 * half_n : 2], pos_unit[1 : 2 * half_n : 2]))

    imr = 1.0 / max(2.0, sum(r2) / half_n)
    img = 1.0 / max(2.0, sum(g2) / half_n)
    imb = 1.0 / max(2.0, sum(b2) / half_n)
    win = _get_hann(half_n)

    pad = [0j] * (N_FFT_HALF - half_n)
    z1 = [complex((ri * imr - 1.0) * wi, (gi * img - 1.0) * wi) for ri, gi, wi in zip(r2, g2, win)] + pad
    z2 = [complex((bi * imb - 1.0) * wi, pi * wi) for bi, pi, wi in zip(b2, p2, win)] + pad

    Z1 = _cfft_512(z1)
    Z2 = _cfft_512(z2)

    df = (0.5 * fs) / N_FFT_HALF
    k_lo = max(1, int(round(0.65 / df)))
    k_hi = min((N_FFT_HALF >> 1) - 1, int(round(3.20 / df)))

    s1_e = s2_e = s12_dot = xa_e = xd_e = 0.0
    xa_r: List[float] = []
    xa_i: List[float] = []
    xd_r: List[float] = []
    xd_i: List[float] = []
    p_r: List[float] = []
    p_i: List[float] = []

    for k in range(k_lo, k_hi + 1):
        nk = N_FFT_HALF - k
        c1a = Z1[k]
        c1b = Z1[nk]
        rr = 0.5 * (c1a.real + c1b.real)
        ri = 0.5 * (c1a.imag - c1b.imag)
        gr = 0.5 * (c1a.imag + c1b.imag)
        gi = -0.5 * (c1a.real - c1b.real)

        c2a = Z2[k]
        c2b = Z2[nk]
        br = 0.5 * (c2a.real + c2b.real)
        bi = 0.5 * (c2a.imag - c2b.imag)
        pr = 0.5 * (c2a.imag + c2b.imag)
        pi = -0.5 * (c2a.real - c2b.real)

        s1r = gr - br
        s1i = gi - bi
        s2r = gr + br - 2.0 * rr
        s2i = gi + bi - 2.0 * ri
        s1_e += s1r * s1r + s1i * s1i
        s2_e += s2r * s2r + s2i * s2i
        s12_dot += s1r * s2r + s1i * s2i

        xar = 3.0 * rr - 2.0 * gr
        xai = 3.0 * ri - 2.0 * gi
        xdr = 1.5 * rr + gr - 1.5 * br
        xdi = 1.5 * ri + gi - 1.5 * bi
        xa_e += xar * xar + xai * xai
        xd_e += xdr * xdr + xdi * xdi
        xa_r.append(xar)
        xa_i.append(xai)
        xd_r.append(xdr)
        xd_i.append(xdi)
        p_r.append(pr)
        p_i.append(pi)

    s12_denom = math.sqrt(s1_e * s2_e)
    s12_corr = (s12_dot / s12_denom) if s12_denom > 1e-18 else 0.0
    s12_corr = max(-1.0, min(1.0, s12_corr))

    alpha = math.sqrt(xa_e) / max(math.sqrt(xd_e), 1e-12)
    pc_dot = ch_e = po_e = 0.0
    for xar, xai, xdr, xdi, pr, pi in zip(xa_r, xa_i, xd_r, xd_i, p_r, p_i):
        cr = xar - alpha * xdr
        ci = xai - alpha * xdi
        pc_dot += cr * pr + ci * pi
        ch_e += cr * cr + ci * ci
        po_e += pr * pr + pi * pi

    pc_denom = math.sqrt(ch_e * po_e)
    pc_corr = (abs(pc_dot) / pc_denom) if pc_denom > 1e-18 else 0.0
    return min(1.0, pc_corr), s12_corr


def _spectral_metrics_fs(
    trace: Sequence[float],
    fs: float,
    n_fft: int = N_FFT_FULL,
) -> Tuple[Dict[str, float], List[float], List[float], List[float]]:
    """Compute cardiac-band peak BPM, De Haan SNR, split-half agreement, and power spectra."""
    pwr = _rfft_power_cardiac_fs(trace, fs, n_fft)
    bin_bpm = (fs / n_fft) * 60.0
    k_lo = max(1, int(math.ceil(BPM_MIN / bin_bpm)))
    k_hi = min(len(pwr) - 2, int(math.floor(BPM_MAX / bin_bpm)))

    best_k = k_lo
    best_p = -1.0
    for k in range(k_lo, k_hi + 1):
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
        delta = 0.5 * (p_l - p_r) / denom
        delta = -0.5 if delta < -0.5 else (0.5 if delta > 0.5 else delta)
    bpm_hat = (best_k + delta) * bin_bpm

    snr_lin, snr_db, sig_frac = snr_at_bpm(pwr, bpm_hat, fs, n_fft)

    half_n = len(trace) >> 1
    p1, p2 = _dual_half_power_fs(trace[:half_n], trace[half_n : 2 * half_n], fs)

    h_bin_bpm = (fs / N_FFT_HALF) * 60.0
    hk_lo = max(1, int(math.ceil(BPM_MIN / h_bin_bpm)))
    hk_hi = min(len(p1) - 1, int(math.floor(BPM_MAX / h_bin_bpm)))

    inv_s1 = 1.0 / (sum(p1[hk_lo : hk_hi + 1]) + 1e-18)
    inv_s2 = 1.0 / (sum(p2[hk_lo : hk_hi + 1]) + 1e-18)
    scale = math.sqrt(inv_s1 * inv_s2)
    sqrt = math.sqrt
    half_agree = 0.0
    half_bhatt = 0.0
    for k in range(hk_lo, hk_hi + 1):
        geom = sqrt(p1[k] * p2[k]) * scale
        half_bhatt += geom
        if abs(k * h_bin_bpm - bpm_hat) <= 4.5:
            half_agree += geom

    metrics = {
        "bpm_hat": bpm_hat,
        "best_k": float(best_k),
        "snr_lin": snr_lin,
        "snr_db": snr_db,
        "sig_frac": sig_frac,
        "half_agree": half_agree,
        "half_bhatt": half_bhatt,
    }
    return metrics, pwr, p1, p2


def _half_window_peak_stats(
    p_h: Sequence[float],
    fs: float,
    rival_apart_bpm: float = 14.0,
) -> Tuple[float, float, float]:
    """Return (bpm_peak, rival_ratio, snr_db_wide) for a 10 s half-window spectrum."""
    bin_bpm = (fs / N_FFT_HALF) * 60.0
    k_lo = max(1, int(math.ceil(BPM_MIN / bin_bpm)))
    k_hi = min(len(p_h) - 1, int(math.floor(BPM_MAX / bin_bpm)))

    best_k = k_lo
    best_p = -1.0
    for k in range(k_lo, k_hi + 1):
        pk = p_h[k]
        if pk > best_p:
            best_p = pk
            best_k = k

    delta = 0.0
    if k_lo < best_k < len(p_h) - 1 and best_k - 1 >= 0:
        p_l = math.log(p_h[best_k - 1] + 1e-18)
        p_c = math.log(p_h[best_k] + 1e-18)
        p_r = math.log(p_h[best_k + 1] + 1e-18)
        denom = p_l - 2.0 * p_c + p_r
        if abs(denom) > 1e-12:
            delta = 0.5 * (p_l - p_r) / denom
            delta = -0.5 if delta < -0.5 else (0.5 if delta > 0.5 else delta)
    bpm_h = (best_k + delta) * bin_bpm

    rival_p = 0.0
    sig_p = 0.0
    noise_p = 0.0
    harm_bpm = 2.0 * bpm_h
    for k in range(k_lo, k_hi + 1):
        pk = p_h[k]
        fb = k * bin_bpm
        d1 = abs(fb - bpm_h)
        if d1 > rival_apart_bpm and pk > rival_p:
            rival_p = pk
        if d1 <= 5.0:
            sig_p += pk
        elif d1 > 8.0 and abs(fb - harm_bpm) > 6.0:
            noise_p += pk

    rival_ratio = best_p / max(rival_p, 1e-18)
    snr_lin = sig_p / max(noise_p, 1e-18)
    snr_db = 10.0 * math.log10(max(snr_lin, 1e-12))
    return bpm_h, rival_ratio, snr_db


def _hann_dft_basis(n: int, bpm: float, fs: float) -> Tuple[List[float], List[float]]:
    """Precompute Hann-weighted cos/sin basis at frequency `bpm` via fast trig recurrence."""
    win = _get_hann(n)
    step = 2.0 * math.pi * (bpm / 60.0) / fs
    cw = math.cos(step)
    sw = math.sin(step)
    c = 1.0
    s = 0.0
    cos_h = [0.0] * n
    sin_h = [0.0] * n
    for i in range(n):
        hi = win[i]
        cos_h[i] = hi * c
        sin_h[i] = hi * s
        c, s = c * cw - s * sw, s * cw + c * sw
    return cos_h, sin_h


def _dft_dot(x: Sequence[float], cos_h: Sequence[float], sin_h: Sequence[float]) -> complex:
    return complex(sum(map(mul, x, cos_h)), -sum(map(mul, x, sin_h)))


def _autocorr_long(trace: Sequence[float], bpm_hat: float, fs: float) -> float:
    """Mean normalized autocorrelation at integer multiples of cardiac period in [2.2 s, 4.5 s]."""
    n = len(trace)
    if n < 30 or bpm_hat <= 1.0:
        return 0.0
    m = sum(trace) / n
    c = [v - m for v in trace]
    var = sum(map(mul, c, c)) / n
    if var < 1e-18:
        return 0.0
    inv_var = 1.0 / var
    period = fs * 60.0 / bpm_hat
    k_min = max(2, int(math.ceil(2.2 * fs / period)))
    k_max = max(k_min, int(math.floor(4.5 * fs / period)))
    vals: List[float] = []
    for mult in range(k_min, k_max + 1):
        lag_f = mult * period
        lo = int(lag_f)
        hi = lo + 1
        if hi >= n - 10:
            continue
        frac = lag_f - lo
        cnt = n - hi
        s_lo = sum(map(mul, c[:cnt], c[lo : lo + cnt])) / cnt
        s_hi = sum(map(mul, c[:cnt], c[hi : hi + cnt])) / cnt
        vals.append(((1.0 - frac) * s_lo + frac * s_hi) * inv_var)
    return (sum(vals) / len(vals)) if vals else 0.0


def _weighted_sum_generic(traces: Sequence[Sequence[float]], weights: Sequence[float]) -> List[float]:
    active = [(w, t) for w, t in zip(weights, traces) if w > 0.0]
    if not active:
        return [0.0] * (len(traces[0]) if traces else 0)
    n = len(active[0][1])
    out = [0.0] * n
    for w, t in active:
        for i in range(n):
            out[i] += w * t[i]
    return out


def _tile_is_valid(tile: TileRGB, n: int) -> bool:
    if len(tile) != 3:
        return False
    r, g, b = tile
    if len(r) != n or len(g) != n or len(b) != n:
        return False
    isfinite = math.isfinite
    sr = sg = sb = 0.0
    for ri, gi, bi in zip(r, g, b):
        if not (isfinite(ri) and isfinite(gi) and isfinite(bi)):
            return False
        sr += ri
        sg += gi
        sb += bi
    inv_n = 1.0 / n
    return (sr * inv_n >= 1.0) and (sg * inv_n >= 1.0) and (sb * inv_n >= 1.0)


def _tile_sat_stab_v2(
    r: Sequence[float],
    g: Sequence[float],
    b: Sequence[float],
    half_bhatt: float,
    clip_frac: float = 0.0,
) -> Tuple[float, float]:
    """Jump- and saturation-hardened quality factors q_sat and q_stab."""
    n = len(r)
    if max(r) < 246.0 and max(g) < 246.0 and max(b) < 246.0:
        hi_count = 0
    else:
        hi_count = sum(1 for ri, gi, bi in zip(r, g, b) if ri >= 246.0 or gi >= 246.0 or bi >= 246.0)

    lum = [0.299 * ri + 0.587 * gi + 0.114 * bi for ri, gi, bi in zip(r, g, b)]
    lo_count = 0 if min(lum) > 12.0 else sum(1 for y in lum if y <= 12.0)

    mean_y = max(1.0, sum(lum) / n)
    inv_y = 1.0 / mean_y
    steps = [abs(b_ - a_) * inv_y for a_, b_ in zip(lum, lum[1:])]
    jump_count = sum(1 for st in steps if st > 0.05)
    steps.sort()
    p50_step = _percentile(steps, 0.50)
    p90_step = _percentile(steps, 0.90)
    p99_step = _percentile(steps, 0.99)

    f_hi = hi_count / n
    f_lo = lo_count / n
    f_jump = jump_count / max(1, n - 1)
    f_clip = max(0.0, min(1.0, clip_frac))

    q_sat = math.exp(-12.0 * f_hi - 8.0 * f_lo - 25.0 * f_jump - 8.0 * f_clip) / (
        1.0 + (p99_step / 0.045) ** 2
    )
    motion_vol = p50_step + 0.5 * p90_step
    q_motion = 1.0 / (1.0 + (motion_vol / 0.025) ** 2)
    q_half = max(0.15, min(1.0, half_bhatt))
    return q_sat, q_motion * q_half


def _tile_anti_bvp_factor(
    r: Sequence[float],
    g: Sequence[float],
    b: Sequence[float],
    peak_bpm: float,
    peak_snr_db: float,
    fs: float,
) -> float:
    """Return TILE_ANTI_WEIGHT_FACTOR if tile's peak is an unmistakable anti-BVP luminance artifact."""
    if peak_snr_db <= TILE_ANTI_SNR_DB_MIN or not (BPM_EDGE_LO <= peak_bpm <= BPM_EDGE_HI):
        return 1.0
    n = len(r)
    imr = 1.0 / max(1.0, sum(r) / n)
    img = 1.0 / max(1.0, sum(g) / n)
    imb = 1.0 / max(1.0, sum(b) / n)

    cos_h, sin_h = _hann_dft_basis(n, peak_bpm, fs)
    zr = _dft_dot([v * imr - 1.0 for v in r], cos_h, sin_h)
    zg = _dft_dot([v * img - 1.0 for v in g], cos_h, sin_h)
    zb = _dft_dot([v * imb - 1.0 for v in b], cos_h, sin_h)

    z_lum = (zr + zg + zb) / 3.0
    z_bvp = _C_BVP_R * zr + _C_BVP_G * zg + _C_BVP_B * zb
    mag_lum = abs(z_lum)
    mag_bvp = abs(z_bvp)
    if mag_lum < 1e-12 or mag_bvp < 1e-12:
        return 1.0

    half_win_sum = 0.5 * sum(_get_hann(n))
    amp_lum = mag_lum / max(half_win_sum, 1.0)
    pol = (z_bvp * z_lum.conjugate()).real / (mag_bvp * mag_lum)
    if (
        pol < TILE_ANTI_POL_THRESH
        and amp_lum > TILE_ANTI_LUM_AMP_MIN
        and mag_lum > TILE_ANTI_LUM_CHR_RATIO * mag_bvp
    ):
        return TILE_ANTI_WEIGHT_FACTOR
    return 1.0


def _evaluate_jaw_hook(
    jaw_trace: Sequence[float],
    n: int,
    fs: float,
) -> Optional[Tuple[float, List[float], float]]:
    """Preprocess optional jaw kinematics trace -> (jaw_rms, jaw_pwr, jaw_peak_snr_db)."""
    if len(jaw_trace) != n:
        return None
    if not all(math.isfinite(v) for v in jaw_trace):
        return None
    jaw_bp = _apply_bandpass_fs(jaw_trace, fs)
    jaw_unit, jaw_rms = standardize(jaw_bp)
    if jaw_rms < 1e-9:
        return 0.0, [0.0] * ((N_FFT_FULL >> 1) + 1), -120.0
    jaw_m, jaw_pwr, _, _ = _spectral_metrics_fs(jaw_unit, fs, N_FFT_FULL)
    return jaw_rms, jaw_pwr, jaw_m["snr_db"]


def _check_bg_hook(
    bg_rgb: TileRGB,
    n: int,
    fs: float,
    bpm_hat: float,
    pos_win: int,
    cos_h: Sequence[float],
    sin_h: Sequence[float],
    face_total_mag: float,
    face_lum_mag: float,
) -> bool:
    """Return True iff non-skin background carries matched narrowband flicker at bpm_hat."""
    if not _tile_is_valid(bg_rgb, n):
        return False
    br, bg, bb = bg_rgb
    bg_pos_raw = _apply_bandpass_fs(pos_rgb(br, bg, bb, pos_win), fs)
    bg_pos_unit, bg_pos_rms = standardize(bg_pos_raw)
    if bg_pos_rms >= 1e-6:
        bg_pos_pwr = _rfft_power_cardiac_fs(bg_pos_unit, fs, N_FFT_FULL)
        _, bg_pos_snr_db, bg_pos_mass = snr_at_bpm(bg_pos_pwr, bpm_hat, fs, N_FFT_FULL)
        z_bg_pos = abs(_dft_dot(bg_pos_raw, cos_h, sin_h))
        if (
            bg_pos_snr_db >= BG_POS_SNR_DB_MIN
            and bg_pos_mass >= BG_POS_MASS_MIN
            and z_bg_pos >= BG_POS_AMP_FRAC * face_total_mag
        ):
            return True

    imr = 1.0 / max(1.0, sum(br) / n)
    img = 1.0 / max(1.0, sum(bg) / n)
    imb = 1.0 / max(1.0, sum(bb) / n)
    bg_lum_raw = _apply_bandpass_fs(
        [(ri * imr + gi * img + bi * imb) / 3.0 - 1.0 for ri, gi, bi in zip(br, bg, bb)],
        fs,
    )
    bg_lum_unit, bg_lum_rms = standardize(bg_lum_raw)
    if bg_lum_rms >= 1e-6:
        bg_lum_pwr = _rfft_power_cardiac_fs(bg_lum_unit, fs, N_FFT_FULL)
        _, bg_lum_snr_db, bg_lum_mass = snr_at_bpm(bg_lum_pwr, bpm_hat, fs, N_FFT_FULL)
        z_bg_lum = abs(_dft_dot(bg_lum_raw, cos_h, sin_h))
        if (
            bg_lum_snr_db >= BG_LUM_SNR_DB_MIN
            and bg_lum_mass >= BG_LUM_MASS_MIN
            and z_bg_lum >= BG_LUM_AMP_FRAC * max(face_lum_mag, 1e-12)
        ):
            return True
    return False


def estimate_soft_quality_7tile_v2(
    tiles_rgb: Sequence[TileRGB],
    *,
    fs: float = FS,
    bg_rgb: Optional[TileRGB] = None,
    jaw_trace: Optional[Sequence[float]] = None,
    tile_clip_fracs: Optional[Sequence[float]] = None,
    lower_face_active: bool = False,
    blue_starved: bool = False,
    _ablation: Optional[Dict[str, bool]] = None,
) -> EstimateResultV2:
    """Preregistered multi-ROI quality weighting v2 estimator (V2_PLAN.md §2).

    Backward-compatible 1-argument callable when only `tiles_rgb` is supplied.
    """
    ab = _ablation or {}
    use_unscaled_voting = ab.get("unscaled_voting", True)
    use_size_ceiling = ab.get("size_ceiling", True)
    use_spillover_veto = ab.get("spillover_veto", True)
    use_fair_3rd_xroi = ab.get("fair_3rd_xroi", True)
    use_spectral_persistence = ab.get("spectral_persistence", True)
    use_bvp_chrom_polarity = ab.get("bvp_chrom_polarity", True)

    k_count = len(tiles_rgb)
    if not (math.isfinite(fs) and 15.0 <= fs <= 120.0):
        return _refusal("invalid_fs", k_count)
    if k_count < 4:
        return _refusal("insufficient_tiles", k_count)

    # Determine window length from first tile with 3 channels.
    n = 0
    for tile in tiles_rgb:
        if len(tile) == 3 and len(tile[0]) > 0:
            n = len(tile[0])
            break
    if n < 12:
        return _refusal("bad_window_length", k_count)
    dur_s = n / fs
    if not (18.0 <= dur_s <= 22.0):
        return _refusal("bad_window_length", k_count)

    pos_win = POS_WIN if abs(fs - FS) < 1e-9 else max(16, int(round(1.6 * fs)))

    # Step 0 & 1: Validate tiles independently and extract unscaled + standardized POS traces.
    valid = [False] * k_count
    unit_traces: List[List[float]] = [[0.0] * n for _ in range(k_count)]
    tile_rms: List[float] = [0.0] * k_count
    tile_metrics: List[Dict[str, float]] = [{} for _ in range(k_count)]
    tile_pwrs: List[List[float]] = [[] for _ in range(k_count)]

    for k, tile in enumerate(tiles_rgb):
        if not _tile_is_valid(tile, n):
            continue
        r, g, b = tile
        pos_raw = _apply_bandpass_fs(pos_rgb(r, g, b, pos_win), fs)
        u_tr, rms_k = standardize(pos_raw)
        if rms_k < 1e-6 or not math.isfinite(rms_k):
            continue
        m_k, pwr_k, _, _ = _spectral_metrics_fs(u_tr, fs, N_FFT_FULL)
        valid[k] = True
        unit_traces[k] = u_tr
        tile_rms[k] = rms_k
        tile_metrics[k] = m_k
        tile_pwrs[k] = pwr_k

    if sum(valid) < 2:
        return _refusal("invalid_input", k_count)

    # Step 2: Plausible physiological amplitude ceiling.
    size_ok = [valid[k] and ((not use_size_ceiling) or (tile_rms[k] <= RMS_MAX)) for k in range(k_count)]
    usable = size_ok
    n_usable = sum(usable)
    if n_usable < 2:
        return _refusal("excessive_amplitude", k_count)

    # Optional jaw kinematics preprocessing (before weighting so active jaw can attenuate cheeks).
    jaw_info = _evaluate_jaw_hook(jaw_trace, n, fs) if jaw_trace is not None else None
    jaw_active = (
        jaw_info is not None
        and jaw_info[0] >= JAW_RMS_MIN
        and jaw_info[2] >= JAW_SNR_DB_MIN
    )

    # Step 3: Dark-skin-fair quality weighting across usable tiles.
    usable_indices = [k for k in range(k_count) if usable[k]]
    corr_mat = [[0.0] * k_count for _ in range(k_count)]
    inv_n = 1.0 / n
    for idx_i in range(len(usable_indices)):
        i = usable_indices[idx_i]
        ui = unit_traces[i]
        for idx_j in range(idx_i + 1, len(usable_indices)):
            j = usable_indices[idx_j]
            c = sum(map(mul, ui, unit_traces[j])) * inv_n
            c = -1.0 if c < -1.0 else (1.0 if c > 1.0 else c)
            corr_mat[i][j] = c
            corr_mat[j][i] = c

    raw_usable: List[float] = []
    for k in usable_indices:
        r, g, b = tiles_rgb[k]
        m = tile_metrics[k]
        clip_k = (
            tile_clip_fracs[k]
            if (tile_clip_fracs is not None and k < len(tile_clip_fracs))
            else 0.0
        )
        q_sat, q_stab = _tile_sat_stab_v2(r, g, b, m["half_bhatt"], clip_k)
        pc_corr, s12_corr = _chrom_and_s12_fs(r, g, b, unit_traces[k], fs)
        q_pc = 0.08 if pc_corr < 0.08 else pc_corr
        q_s12 = 0.60 + 0.80 * s12_corr
        q_s12 = 0.10 if q_s12 < 0.10 else (1.0 if q_s12 > 1.0 else q_s12)
        q_pol = (
            _tile_anti_bvp_factor(r, g, b, m["bpm_hat"], m["snr_db"], fs)
            if use_bvp_chrom_polarity
            else 1.0
        )
        q_chr = q_pc * q_s12 * q_pol

        neighbors = sorted((corr_mat[k][j] for j in usable_indices if j != k), reverse=True)
        if use_fair_3rd_xroi:
            if len(neighbors) >= 3:
                c_k = neighbors[2]
            elif neighbors:
                c_k = neighbors[-1]
            else:
                c_k = 0.0
            q_xroi = 0.15 + 0.85 * (c_k if c_k > 0.0 else 0.0)
        else:
            # v1 ablation: squared 2nd-best neighbor correlation.
            top3 = neighbors[:3]
            c_k = top3[1] if len(top3) >= 3 else (sum(top3) / max(1, len(top3)))
            q_xroi = ((c_k if c_k > 0.0 else 0.0) + 0.04) ** 2

        snr_clamped = m["snr_lin"]
        snr_clamped = 0.05 if snr_clamped < 0.05 else (6.0 if snr_clamped > 6.0 else snr_clamped)
        q_snr = math.log(1.0 + snr_clamped)

        w_raw = q_sat * q_stab * q_chr * q_xroi * q_snr
        if (jaw_active or lower_face_active) and k_count == 7:
            if k in (4, 6):
                w_raw *= 0.05
            elif k in (3, 5):
                w_raw *= 0.25
        raw_usable.append(w_raw)

    # Strict usable-subset capped normalization (unusable tiles stay strictly 0.0).
    w_max_eff = max(MAX_TILE_WEIGHT, 1.0 / n_usable)
    w_sub = _cap_and_normalize_weights(raw_usable, w_max=w_max_eff)
    w = [0.0] * k_count
    for k, wk in zip(usable_indices, w_sub):
        w[k] = wk

    # Step 4: Fusion & candidate extraction.
    fused = _weighted_sum_generic(unit_traces, w)
    metrics, fused_pwr, p_h1, p_h2 = _spectral_metrics_fs(fused, fs, N_FFT_FULL)
    bpm_hat = metrics["bpm_hat"]
    best_k = int(metrics["best_k"])

    reason: Optional[str] = None
    if not (BPM_EDGE_LO <= bpm_hat <= BPM_EDGE_HI):
        reason = "edge_bpm"
    elif metrics["snr_db"] < SNR_DB_GATE:
        reason = "low_snr"
    elif metrics["half_agree"] < HALF_AGREE_GATE:
        reason = "unstable_half"

    # Step 5: Unscaled-size cross-tile consensus voting with symmetric abstention.
    cos_h, sin_h = _hann_dft_basis(n, bpm_hat, fs)
    bin_bpm = (fs / N_FFT_FULL) * 60.0
    k_lo = max(1, int(math.ceil(BPM_MIN / bin_bpm)))
    k_hi = min(len(fused_pwr) - 2, int(math.floor(BPM_MAX / bin_bpm)))
    harm_bpm = 2.0 * bpm_hat
    far_bins = [
        i
        for i in range(k_lo, k_hi + 1)
        if abs(i * bin_bpm - bpm_hat) > 6.0 and abs(i * bin_bpm - harm_bpm) > 5.0
    ]
    n_far = max(1, len(far_bins))

    swings: List[complex] = [0j] * k_count
    for k in range(k_count):
        if valid[k]:
            swings[k] = tile_rms[k] * _dft_dot(unit_traces[k], cos_h, sin_h)

    total_vec = sum((w[k] * swings[k] for k in usable_indices), 0j)
    total_mag = abs(total_vec)

    inline = [0.0] * k_count
    noise_floor = [0.0] * k_count
    votes_for = 0
    votes_against = 0
    votes_abstain = 0

    if total_mag < 1e-12:
        if reason is None:
            reason = "zero_unscaled_signal"
    else:
        total_conj_unit = total_vec.conjugate() / total_mag
        least = VOTE_FRAC * total_mag
        noise_cap = VOTE_MAX_NOISE_FRAC * total_mag
        for k in range(k_count):
            if not valid[k]:
                continue
            inl = (swings[k] * total_conj_unit).real
            inline[k] = inl
            pwr_k = tile_pwrs[k]
            mean_far = sum(pwr_k[i] for i in far_bins) / n_far
            nk = tile_rms[k] * math.sqrt(0.5 * mean_far)
            noise_floor[k] = nk

            if nk <= noise_cap:
                if inl >= least and inl >= VOTE_YES_NOISE_MULT * nk:
                    votes_for += 1
                elif inl < least:
                    votes_against += 1
                else:
                    votes_abstain += 1
            else:
                votes_abstain += 1

        if reason is None and use_unscaled_voting:
            if votes_for < 2 or votes_for <= 2 * votes_against:
                reason = "unscaled_vote_veto"

    # Step 6 & 7: Per-tile spectral mass at bpm_hat, spillover veto, and LOO veto.
    tile_local_fracs = [0.0] * k_count
    tile_local_snr_db = [-120.0] * k_count
    tile_weighted_contrib = [0.0] * k_count
    for k in range(k_count):
        if not valid[k]:
            continue
        _, snr_k_db, s_frac = snr_at_bpm(tile_pwrs[k], bpm_hat, fs, N_FFT_FULL)
        tile_local_fracs[k] = s_frac
        tile_local_snr_db[k] = snr_k_db
        tile_weighted_contrib[k] = w[k] * s_frac

    if reason is None and use_spillover_veto and total_mag >= 1e-12:
        for k in range(k_count):
            if valid[k] and not usable[k]:
                if (
                    inline[k] > SPILLOVER_RATIO * total_mag
                    and tile_local_fracs[k] >= SPILLOVER_SIG_FRAC
                    and tile_local_snr_db[k] >= SPILLOVER_SNR_DB
                ):
                    reason = "spillover_veto"
                    break

    # Step 7: LOO Spatial Consensus Veto over usable tiles.
    drop_k = max(usable_indices, key=lambda i: tile_weighted_contrib[i])
    rem_w_sum = sum(w[i] for i in usable_indices if i != drop_k)
    if rem_w_sum > 1e-12:
        inv_rem = 1.0 / rem_w_sum
        loo_w = [0.0 if (k == drop_k or not usable[k]) else w[k] * inv_rem for k in range(k_count)]
        loo_trace = _weighted_sum_generic(unit_traces, loo_w)
    else:
        loo_trace = [0.0] * n
    loo_pwr = _rfft_power_cardiac_fs(loo_trace, fs, N_FFT_FULL)
    _, loo_snr_db, _ = snr_at_bpm(loo_pwr, bpm_hat, fs, N_FFT_FULL)
    support_tiles = sum(1 for k in range(k_count) if valid[k] and tile_local_fracs[k] >= LOO_TILE_MASS_MIN)

    if reason is None:
        if loo_snr_db < LOO_SNR_DB_GATE:
            reason = "loo_decoy_veto"
        elif support_tiles < LOO_MIN_SUPPORT_TILES:
            reason = "single_tile_only"

    # Step 8: Hardened smoothed-noise, narrow-AR(2), half-window & ramp-aware spectral persistence.
    h_bin_bpm = (fs / N_FFT_HALF) * 60.0
    hk_lo = max(1, int(math.ceil(BPM_MIN / h_bin_bpm)))
    hk_hi = min(len(p_h1) - 1, int(math.floor(BPM_MAX / h_bin_bpm)))
    e1_max = 0.0
    e2_max = 0.0
    for k in range(hk_lo, hk_hi + 1):
        if abs(k * h_bin_bpm - bpm_hat) <= 14.0:
            if p_h1[k] > e1_max:
                e1_max = p_h1[k]
            if p_h2[k] > e2_max:
                e2_max = p_h2[k]
    e1 = math.sqrt(e1_max)
    e2 = math.sqrt(e2_max)
    half_amp_ratio = min(e1, e2) / max(e1, e2, 1e-18)

    p_peak = fused_pwr[best_k]
    p_rival = 0.0
    annulus_sum = 0.0
    annulus_cnt = 0
    for k in range(k_lo, k_hi + 1):
        fb = k * bin_bpm
        d1 = abs(fb - bpm_hat)
        pk = fused_pwr[k]
        if d1 > 10.0 and pk > p_rival:
            p_rival = pk
        if 6.0 < d1 <= 24.0 and abs(fb - harm_bpm) > 5.0:
            annulus_sum += pk
            annulus_cnt += 1

    rival_ratio = p_peak / max(p_rival, 1e-18)
    mean_annulus = annulus_sum / max(1, annulus_cnt)
    local_annulus_ratio = p_peak / max(mean_annulus, 1e-18)
    a_long = 0.0

    if reason is None and use_spectral_persistence:
        if half_amp_ratio < HALF_AMP_RATIO_MIN:
            reason = "half_amp_imbalance"
        elif rival_ratio < RIVAL_RATIO_MIN:
            reason = "weak_peak_rival"
        else:
            bpm_h1, r_h1, snr_h1 = _half_window_peak_stats(p_h1, fs)
            bpm_h2, r_h2, snr_h2 = _half_window_peak_stats(p_h2, fs)
            steady_spec_ok = (
                abs(bpm_h1 - bpm_hat) <= STEADY_HALF_BPM_TOL
                and abs(bpm_h2 - bpm_hat) <= STEADY_HALF_BPM_TOL
                and min(r_h1, r_h2) >= STEADY_HALF_RIVAL_MIN
                and math.sqrt(r_h1 * r_h2) >= STEADY_HALF_RIVAL_GEOM_MIN
                and local_annulus_ratio >= LOCAL_ANNULUS_RATIO_MIN
            )
            steady_ok = False
            if steady_spec_ok:
                a_long = _autocorr_long(fused, bpm_hat, fs)
                steady_ok = a_long >= STEADY_AUTOCORR_LONG_MIN
            if not steady_ok:
                # Check ramp mode only if both halves have high-SNR peaks.
                ramp_ok = False
                if (
                    abs(bpm_h1 - bpm_h2) <= RAMP_HALF_DIFF_MAX
                    and abs(0.5 * (bpm_h1 + bpm_h2) - bpm_hat) <= RAMP_MEAN_TOL
                    and min(r_h1, r_h2) >= RAMP_HALF_RIVAL_MIN
                    and min(snr_h1, snr_h2) >= RAMP_HALF_SNR_DB_MIN
                ):
                    half_n = n >> 1
                    q_start = n >> 2
                    hm = fused[q_start : q_start + half_n]
                    p_hm = _rfft_power_cardiac_fs(hm, fs, N_FFT_HALF)
                    bpm_hm, _, _ = _half_window_peak_stats(p_hm, fs)
                    if abs(bpm_hm - bpm_hat) <= RAMP_MID_TOL:
                        ramp_ok = True
                if not ramp_ok:
                    reason = "spectral_persistence_veto"

    # Step 9: Post-fusion BVP chrominance vector & luminance polarity gate.
    bvp_chr_purity = 0.0
    bvp_lum_polarity = 0.0
    face_lum_mag = 0.0
    if reason is None or bg_rgb is not None:
        # Weighted normalized RGB traces (computed once, only 3 bandpass calls).
        r_mix = [0.0] * n
        g_mix = [0.0] * n
        b_mix = [0.0] * n
        for k in usable_indices:
            wk = w[k]
            if wk <= 0.0:
                continue
            rk, gk, bk = tiles_rgb[k]
            imr = wk / max(1.0, sum(rk) * inv_n)
            img = wk / max(1.0, sum(gk) * inv_n)
            imb = wk / max(1.0, sum(bk) * inv_n)
            for i in range(n):
                r_mix[i] += rk[i] * imr - wk
                g_mix[i] += gk[i] * img - wk
                b_mix[i] += bk[i] * imb - wk

        r_ac = _apply_bandpass_fs(r_mix, fs)
        g_ac = _apply_bandpass_fs(g_mix, fs)
        b_ac = _apply_bandpass_fs(b_mix, fs)

        zr = _dft_dot(r_ac, cos_h, sin_h)
        zg = _dft_dot(g_ac, cos_h, sin_h)
        zb = _dft_dot(b_ac, cos_h, sin_h)

        z_lum = (zr + zg + zb) / 3.0
        z_bvp = _C_BVP_R * zr + _C_BVP_G * zg + _C_BVP_B * zb
        z_orth = _C_ORTH_R * zr + _C_ORTH_G * zg + _C_ORTH_B * zb

        mag_bvp = abs(z_bvp)
        mag_orth = abs(z_orth)
        face_lum_mag = abs(z_lum)

        bvp_chr_purity = mag_bvp / math.sqrt(mag_bvp * mag_bvp + mag_orth * mag_orth + 1e-24)
        bvp_lum_polarity = (z_bvp * z_lum.conjugate()).real / (mag_bvp * face_lum_mag + 1e-24)

        if reason is None and use_bvp_chrom_polarity:
            if bvp_chr_purity < BVP_CHR_PURITY_MIN:
                if blue_starved:
                    orth_ac = [
                        _C_ORTH_R * ra + _C_ORTH_G * ga + _C_ORTH_B * ba
                        for ra, ga, ba in zip(r_ac, g_ac, b_ac)
                    ]
                    orth_pwr = _rfft_power_cardiac_fs(orth_ac, fs, N_FFT_FULL)
                    _, orth_snr_db, _ = snr_at_bpm(orth_pwr, bpm_hat, fs, N_FFT_FULL)
                    if orth_snr_db >= 0.0:
                        reason = "non_bvp_chrominance"
                else:
                    reason = "non_bvp_chrominance"
            elif bvp_lum_polarity < BVP_ANTI_POL_THRESH and face_lum_mag > BVP_ANTI_LUM_CHR_RATIO * mag_bvp:
                lum_ac = [(ra + ga + ba) / 3.0 for ra, ga, ba in zip(r_ac, g_ac, b_ac)]
                lum_pwr = _rfft_power_cardiac_fs(lum_ac, fs, N_FFT_FULL)
                mean_lum_far = sum(lum_pwr[i] for i in far_bins) / n_far
                sigma_lum = math.sqrt(0.5 * mean_lum_far)
                if face_lum_mag > BVP_ANTI_LUM_NOISE_MULT * sigma_lum:
                    reason = "anti_bvp_polarity"

    # Step 10: Optional external hooks (non-skin background light & jaw kinematics).
    bg_veto_triggered = False
    if bg_rgb is not None:
        bg_veto_triggered = _check_bg_hook(
            bg_rgb, n, fs, bpm_hat, pos_win, cos_h, sin_h, total_mag, face_lum_mag
        )
        if reason is None and bg_veto_triggered:
            reason = "bg_light_veto"

    jaw_veto_triggered = False
    if jaw_info is not None:
        jaw_rms, jaw_pwr, _ = jaw_info
        if jaw_rms >= JAW_RMS_MIN:
            _, jaw_snr_db, jaw_mass = snr_at_bpm(jaw_pwr, bpm_hat, fs, N_FFT_FULL)
            if jaw_snr_db >= JAW_SNR_DB_MIN and jaw_mass >= JAW_MASS_MIN:
                jaw_veto_triggered = True
                if reason is None:
                    reason = "jaw_kinematics_veto"

    return EstimateResultV2(
        bpm=None if reason else bpm_hat,
        candidate_bpm=bpm_hat,
        snr_db=metrics["snr_db"],
        half_agree=metrics["half_agree"],
        reason=reason,
        weights=tuple(w),
        loo_snr_db=loo_snr_db,
        support_tiles=support_tiles,
        votes_for=votes_for,
        votes_against=votes_against,
        votes_abstain=votes_abstain,
        peak_rival_ratio=rival_ratio,
        local_annulus_ratio=local_annulus_ratio,
        autocorr_long=a_long,
        bvp_chr_purity=bvp_chr_purity,
        bvp_lum_polarity=bvp_lum_polarity,
        half_amp_ratio=half_amp_ratio,
        bg_veto_triggered=bg_veto_triggered,
        jaw_veto_triggered=jaw_veto_triggered,
    )
