"""Pure-stdlib DSP primitives for multi-ROI rPPG quality weighting.

All functions use only the Python 3 standard library and run strictly
single-threaded in O(N) or O(N log N) time, leveraging C-level stdlib
primitives (itertools.accumulate, operator.add/sub/mul, map) for edge speed.
"""
from __future__ import annotations

import cmath
import math
from itertools import accumulate
from operator import add, mul, sub
from typing import Dict, List, Sequence, Tuple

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
