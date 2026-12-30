"""Pure Python 3 standard-library DSP, FFT, POS, CHROM, and detect_awb_step.

All implementations strictly avoid third-party libraries (no NumPy/SciPy) and
run single-threaded while preserving mathematical parity with
``macpulse/features.py``.
"""

from __future__ import annotations

import cmath
import math
from typing import Sequence, Tuple

FPS = 30.0
N_FRAMES = 600
N_FFT = 2048
DF_HZ = FPS / N_FFT
DF_BPM = DF_HZ * 60.0

CARDIAC_LO_HZ = 0.70   # 42.0 BPM
CARDIAC_HI_HZ = 3.00   # 180.0 BPM
HF_LO_HZ = 4.50
HF_HI_HZ = 14.50

# MirrXor detect_awb_step constants (exact match to macpulse/features.py:11-20)
_MAD_TO_STD_DIFF = 0.6744897501960817 * math.sqrt(2.0)
_AWB_SCALES = (
    (6, (0.022, 0.022, 0.035, 0.035)),
    (10, (0.020, 0.020, 0.032, 0.030)),
)
_AWB_W_EDGE = 3
_AWB_EDGE_LIMITS = (0.040, 0.040, 0.065)
_AWB_Z_3ROI = 3.8
_AWB_Z_2ROI = 4.6


# ---------------------------------------------------------------------------
# Precomputed Hann window and radix-2 complex FFT tables (2048 & 1024)
# ---------------------------------------------------------------------------

def _build_hann(n: int) -> Tuple[float, ...]:
    if n <= 1:
        return (1.0,)
    scale = 2.0 * math.pi / (n - 1)
    return tuple(0.5 - 0.5 * math.cos(scale * i) for i in range(n))


HANN_600 = _build_hann(N_FRAMES)
HANN_600_ENERGY = sum(w * w for w in HANN_600)


def _build_fft_tables(n: int):
    bits = n.bit_length() - 1
    assert (1 << bits) == n
    bitrev = tuple(int(f"{i:0{bits}b}"[::-1], 2) for i in range(n))
    stages = []
    half = 1
    while half < n:
        step = half << 1
        tw = tuple(cmath.exp(-2j * math.pi * k / step) for k in range(half))
        stages.append((half, step, tw))
        half = step
    return bitrev, tuple(stages)


_BITREV_2048, _STAGES_2048 = _build_fft_tables(2048)
_BITREV_1024, _STAGES_1024 = _build_fft_tables(1024)
_UNPACK_TW_1024 = tuple(cmath.exp(-2j * math.pi * k / 2048) for k in range(1024))


def _fft_complex(x: list[complex], n: int, bitrev: Tuple[int, ...], stages) -> list[complex]:
    a = [x[i] for i in bitrev]
    # Stage 1 (half=1, tw=1) and Stage 2 (half=2, tw=1,-1j) unrolled without complex multiplies
    for base in range(0, n, 4):
        a0 = a[base]
        a1 = a[base + 1]
        a2 = a[base + 2]
        a3 = a[base + 3]
        u0 = a0 + a1
        u1 = a0 - a1
        u2 = a2 + a3
        u3 = a2 - a3
        # Multiply u3 by -1j: (r + i*j)*(-j) = i - r*j
        u3j = complex(u3.imag, -u3.real)
        a[base] = u0 + u2
        a[base + 2] = u0 - u2
        a[base + 1] = u1 + u3j
        a[base + 3] = u1 - u3j

    for half, step, tw in stages[2:]:
        for base in range(0, n, step):
            b_hi = base + half
            for k in range(half):
                i0 = base + k
                i1 = b_hi + k
                u = a[i0]
                v = a[i1] * tw[k]
                a[i0] = u + v
                a[i1] = u - v
    return a


def rfft_pair_2048(
    x: Sequence[float],
    y: Sequence[float],
    apply_hann: bool = True,
) -> Tuple[list[complex], list[complex]]:
    """Compute 2048-point real FFT of TWO length-600 signals in one 2048-pt complex FFT.

    Returns ``(X, Y)`` each of length ``1025`` (complex one-sided spectra).
    """
    n = len(x)
    mx = sum(x) / n
    my = sum(y) / n
    buf = [0j] * N_FFT
    if apply_hann:
        w = HANN_600
        for i in range(n):
            wi = w[i]
            buf[i] = complex((x[i] - mx) * wi, (y[i] - my) * wi)
    else:
        for i in range(n):
            buf[i] = complex(x[i] - mx, y[i] - my)

    z = _fft_complex(buf, N_FFT, _BITREV_2048, _STAGES_2048)
    half = N_FFT >> 1
    out_x = [0j] * (half + 1)
    out_y = [0j] * (half + 1)

    out_x[0] = complex(z[0].real, 0.0)
    out_y[0] = complex(z[0].imag, 0.0)
    out_x[half] = complex(z[half].real, 0.0)
    out_y[half] = complex(z[half].imag, 0.0)

    for k in range(1, half):
        zk = z[k]
        zm = z[N_FFT - k]
        out_x[k] = complex(0.5 * (zk.real + zm.real), 0.5 * (zk.imag - zm.imag))
        out_y[k] = complex(0.5 * (zk.imag + zm.imag), 0.5 * (zm.real - zk.real))

    return out_x, out_y


def rfft_real_2048(x: Sequence[float], apply_hann: bool = True) -> list[complex]:
    """Compute exact 2048-point real FFT of ONE signal via a single 1024-pt complex FFT."""
    n = len(x)
    mx = sum(x) / n
    buf = [0j] * 1024
    half_n = n >> 1
    if apply_hann:
        w = HANN_600
        for i in range(half_n):
            i2 = i << 1
            buf[i] = complex((x[i2] - mx) * w[i2], (x[i2 + 1] - mx) * w[i2 + 1])
    else:
        for i in range(half_n):
            i2 = i << 1
            buf[i] = complex(x[i2] - mx, x[i2 + 1] - mx)

    z = _fft_complex(buf, 1024, _BITREV_1024, _STAGES_1024)
    out = [0j] * 1025
    z0 = z[0]
    out[0] = complex(z0.real + z0.imag, 0.0)
    out[1024] = complex(z0.real - z0.imag, 0.0)
    tw = _UNPACK_TW_1024
    for k in range(1, 512):
        zk = z[k]
        zm = z[1024 - k].conjugate()
        even = 0.5 * (zk + zm)
        odd = -0.5j * (zk - zm) * tw[k]
        out[k] = even + odd
        out[1024 - k] = (even - odd).conjugate()
    z512 = z[512]
    out[512] = complex(z512.real, -z512.imag)
    return out


def rfft_power_2048(x: Sequence[float], apply_hann: bool = True) -> list[float]:
    """One-sided power spectrum ``|X[k]|^2`` of length 1025 for a 600-sample signal."""
    spec = rfft_real_2048(x, apply_hann=apply_hann)
    return [c.real * c.real + c.imag * c.imag for c in spec]


def rfft_power_pair_2048(
    x: Sequence[float],
    y: Sequence[float],
    apply_hann: bool = True,
) -> Tuple[list[float], list[float]]:
    """One-sided power spectra for two signals in a single 2048-point FFT."""
    sx, sy = rfft_pair_2048(x, y, apply_hann=apply_hann)
    return (
        [c.real * c.real + c.imag * c.imag for c in sx],
        [c.real * c.real + c.imag * c.imag for c in sy],
    )


def hf_noise_std_pair(x: Sequence[float], y: Sequence[float]) -> Tuple[float, float]:
    """Unbiased broadband noise std estimated strictly from [4.5, 14.5] Hz FFT band."""
    px, py = rfft_power_pair_2048(x, y, apply_hann=True)
    k_lo = int(math.ceil(HF_LO_HZ / DF_HZ))
    k_hi = int(math.floor(HF_HI_HZ / DF_HZ))
    count = k_hi - k_lo + 1
    denom = count * HANN_600_ENERGY
    sx = sum(px[k_lo : k_hi + 1]) / denom
    sy = sum(py[k_lo : k_hi + 1]) / denom
    return math.sqrt(max(sx, 0.0)), math.sqrt(max(sy, 0.0))


def cardiac_band_var_from_power(p: Sequence[float]) -> float:
    """Signal variance strictly inside [0.70, 3.00] Hz from Hann-windowed 2048-pt |X[k]|^2."""
    k_lo = int(math.ceil(CARDIAC_LO_HZ / DF_HZ))
    k_hi = int(math.floor(CARDIAC_HI_HZ / DF_HZ))
    scale = 2.0 / (N_FFT * HANN_600_ENERGY)
    return scale * sum(p[k_lo : k_hi + 1])


def cardiac_band_corr_and_peak(
    sx: Sequence[complex],
    sy: Sequence[complex],
) -> Tuple[float, float, float, float, float]:
    """Compute cardiac-band RMS_x, RMS_y, |Pearson r(x_bp, y_bp)|, f_peak_y (BPM), kappa_y."""
    k_lo = int(math.ceil(CARDIAC_LO_HZ / DF_HZ))
    k_hi = int(math.floor(CARDIAC_HI_HZ / DF_HZ))
    scale = 2.0 / (N_FFT * HANN_600_ENERGY)

    sum_x2 = 0.0
    sum_y2 = 0.0
    sum_xy = 0.0
    best_k = k_lo
    best_py = -1.0
    py_band = []

    for k in range(k_lo, k_hi + 1):
        xk = sx[k]
        yk = sy[k]
        pxk = xk.real * xk.real + xk.imag * xk.imag
        pyk = yk.real * yk.real + yk.imag * yk.imag
        sum_x2 += pxk
        sum_y2 += pyk
        sum_xy += xk.real * yk.real + xk.imag * yk.imag
        py_band.append(pyk)
        if pyk > best_py:
            best_py = pyk
            best_k = k

    rms_x = math.sqrt(max(scale * sum_x2, 0.0))
    rms_y = math.sqrt(max(scale * sum_y2, 0.0))
    if sum_x2 <= 1e-18 or sum_y2 <= 1e-18:
        abs_r = 0.0
    else:
        abs_r = min(1.0, abs(sum_xy) / math.sqrt(sum_x2 * sum_y2))

    idx = best_k - k_lo
    delta = 0.0
    if 0 < idx < len(py_band) - 1:
        p_l = py_band[idx - 1]
        p_c = py_band[idx]
        p_r = py_band[idx + 1]
        denom = p_l - 2.0 * p_c + p_r
        if denom < -1e-18:
            delta = max(-0.5, min(0.5, 0.5 * (p_l - p_r) / denom))
    peak_bpm = (best_k + delta) * DF_BPM

    # Hann main lobe on 600 samples zero-padded to 2048 spans +/- 5 bins (~ +/- 4.4 BPM)
    if sum_y2 <= 1e-18:
        kappa_y = 0.0
    else:
        lo_p = max(0, idx - 5)
        hi_p = min(len(py_band), idx + 6)
        kappa_y = sum(py_band[lo_p:hi_p]) / sum_y2

    return rms_x, rms_y, abs_r, peak_bpm, kappa_y


def estimate_hr_and_snr(
    trace: Sequence[float],
    extra_trace: Sequence[float] | None = None,
) -> Tuple[float, float]:
    """Estimate HR (BPM) and narrowband spectral SNR (dB) over [42, 180] BPM.

    Signal band integrates +/- 5 zero-padded bins (+/- 4.4 BPM), matching the
    full Hann main-lobe width of a 20 s (600-sample) window zero-padded to 2048.
    """
    k_lo = int(math.ceil(CARDIAC_LO_HZ / DF_HZ))
    k_hi = int(math.floor(CARDIAC_HI_HZ / DF_HZ))
    if extra_trace is None:
        p1 = rfft_power_2048(trace, apply_hann=True)
        tot1 = max(sum(p1[k_lo : k_hi + 1]), 1e-18)
        p_band = [p1[k] / tot1 for k in range(k_lo, k_hi + 1)]
    else:
        p1, p2 = rfft_power_pair_2048(trace, extra_trace, apply_hann=True)
        tot1 = max(sum(p1[k_lo : k_hi + 1]), 1e-18)
        tot2 = max(sum(p2[k_lo : k_hi + 1]), 1e-18)
        p_band = [0.5 * (p1[k] / tot1 + p2[k] / tot2) for k in range(k_lo, k_hi + 1)]

    best_i = 0
    best_v = -1.0
    for i, v in enumerate(p_band):
        if v > best_v:
            best_v = v
            best_i = i

    delta = 0.0
    if 0 < best_i < len(p_band) - 1:
        p_l = p_band[best_i - 1]
        p_c = p_band[best_i]
        p_r = p_band[best_i + 1]
        denom = p_l - 2.0 * p_c + p_r
        if denom < -1e-18:
            delta = max(-0.5, min(0.5, 0.5 * (p_l - p_r) / denom))

    bpm = (k_lo + best_i + delta) * DF_BPM

    # Hann main-lobe integration (+/- 5 zero-padded bins ~= +/- 4.4 BPM)
    lo_s = max(0, best_i - 5)
    hi_s = min(len(p_band), best_i + 6)
    sig_pow = sum(p_band[lo_s:hi_s])
    noise_pow = max(sum(p_band) - sig_pow, 1e-12)
    snr_db = 10.0 * math.log10(max(sig_pow, 1e-12) / noise_pow)
    return bpm, snr_db


# ---------------------------------------------------------------------------
# Fast exact O(T) MirrXor POS, CHROM, G-R, common_mode_ratio, detect_awb_step
# ---------------------------------------------------------------------------

def pos_trace(rgb_r: Sequence[float], rgb_g: Sequence[float], rgb_b: Sequence[float], win: int = 48) -> list[float]:
    """Exact O(T) implementation of MirrXor's 1.6 s overlap-add POS (macpulse/features.py:118-127)."""
    n = len(rgb_r)
    if n < win:
        return [0.0] * n
    inv_w = 1.0 / win

    pr = [0.0] * (n + 1)
    pg = [0.0] * (n + 1)
    pb = [0.0] * (n + 1)
    pr2 = [0.0] * (n + 1)
    pg2 = [0.0] * (n + 1)
    pb2 = [0.0] * (n + 1)
    prg = [0.0] * (n + 1)
    prb = [0.0] * (n + 1)
    pgb = [0.0] * (n + 1)

    sr = sg = sb = sr2 = sg2 = sb2 = srg = srb = sgb = 0.0
    for i in range(n):
        r = rgb_r[i]
        g = rgb_g[i]
        b = rgb_b[i]
        sr += r
        sg += g
        sb += b
        sr2 += r * r
        sg2 += g * g
        sb2 += b * b
        srg += r * g
        srb += r * b
        sgb += g * b
        idx = i + 1
        pr[idx] = sr
        pg[idx] = sg
        pb[idx] = sb
        pr2[idx] = sr2
        pg2[idx] = sg2
        pb2[idx] = sb2
        prg[idx] = srg
        prb[idx] = srb
        pgb[idx] = sgb

    m_cnt = n - win + 1
    pwr = [0.0] * (m_cnt + 1)
    pwg = [0.0] * (m_cnt + 1)
    pwb = [0.0] * (m_cnt + 1)
    pc = [0.0] * (m_cnt + 1)
    swr = swg = swb = sc = 0.0

    for k in range(m_cnt):
        e = k + win
        mr_raw = (pr[e] - pr[k]) * inv_w
        mg_raw = (pg[e] - pg[k]) * inv_w
        mb_raw = (pb[e] - pb[k]) * inv_w
        dr = mr_raw if mr_raw > 1.0 else 1.0
        dg = mg_raw if mg_raw > 1.0 else 1.0
        db = mb_raw if mb_raw > 1.0 else 1.0
        ir = 1.0 / dr
        ig = 1.0 / dg
        ib = 1.0 / db

        er = mr_raw * ir
        eg = mg_raw * ig
        eb = mb_raw * ib
        er2 = (pr2[e] - pr2[k]) * inv_w * (ir * ir)
        eg2 = (pg2[e] - pg2[k]) * inv_w * (ig * ig)
        eb2 = (pb2[e] - pb2[k]) * inv_w * (ib * ib)
        erg = (prg[e] - prg[k]) * inv_w * (ir * ig)
        erb = (prb[e] - prb[k]) * inv_w * (ir * ib)
        egb = (pgb[e] - pgb[k]) * inv_w * (ig * ib)

        ms1 = eg - eb
        vs1 = (eg2 + eb2 - 2.0 * egb) - ms1 * ms1
        std_s1 = math.sqrt(vs1) if vs1 > 0.0 else 0.0

        ms2 = eg + eb - 2.0 * er
        vs2 = (eg2 + eb2 + 4.0 * er2 + 2.0 * egb - 4.0 * erg - 4.0 * erb) - ms2 * ms2
        std_s2 = math.sqrt(vs2) if vs2 > 0.0 else 0.0

        alpha = std_s1 / (std_s2 if std_s2 > 1e-9 else 1e-9)
        wr = (-2.0 * alpha) * ir
        wg = (1.0 + alpha) * ig
        wb = (alpha - 1.0) * ib
        ck = -(wr * mr_raw + wg * mg_raw + wb * mb_raw)

        swr += wr
        swg += wg
        swb += wb
        sc += ck
        idx = k + 1
        pwr[idx] = swr
        pwg[idx] = swg
        pwb[idx] = swb
        pc[idx] = sc

    out = [0.0] * n
    for t in range(n):
        k0 = t - win + 1
        if k0 < 0:
            k0 = 0
        k1 = t + 1
        if k1 > m_cnt:
            k1 = m_cnt
        out[t] = (
            rgb_r[t] * (pwr[k1] - pwr[k0])
            + rgb_g[t] * (pwg[k1] - pwg[k0])
            + rgb_b[t] * (pwb[k1] - pwb[k0])
            + (pc[k1] - pc[k0])
        ) * inv_w
    return out


def _moving_avg_reflect_44(arr: Sequence[float]) -> list[float]:
    n = len(arr)
    pad = 22
    ext = [0.0] * (n + 2 * pad)
    for i in range(pad):
        ext[i] = arr[pad - i]
    for i in range(n):
        ext[pad + i] = arr[i]
    for i in range(pad):
        ext[pad + n + i] = arr[n - 2 - i]
    cs = [0.0] * (len(ext) + 1)
    s = 0.0
    for i, v in enumerate(ext):
        s += v
        cs[i + 1] = s
    inv = 1.0 / 44.0
    return [(cs[i + 44] - cs[i]) * inv for i in range(n)]


def chrom_trace(rgb_r: Sequence[float], rgb_g: Sequence[float], rgb_b: Sequence[float]) -> list[float]:
    """Exact match to MirrXor CHROM projection (macpulse/features.py:176-179)."""
    n = len(rgb_r)
    br = _moving_avg_reflect_44(rgb_r)
    bg = _moving_avg_reflect_44(rgb_g)
    bb = _moving_avg_reflect_44(rgb_b)

    a = [0.0] * n
    d = [0.0] * n
    sa = sd = 0.0
    for i in range(n):
        rn = rgb_r[i] / (br[i] if br[i] > 1.0 else 1.0) - 1.0
        gn = rgb_g[i] / (bg[i] if bg[i] > 1.0 else 1.0) - 1.0
        bn = rgb_b[i] / (bb[i] if bb[i] > 1.0 else 1.0) - 1.0
        ai = 3.0 * rn - 2.0 * gn
        di = 1.5 * rn + gn - 1.5 * bn
        a[i] = ai
        d[i] = di
        sa += ai
        sd += di

    ma = sa / n
    md = sd / n
    va = sum((v - ma) * (v - ma) for v in a) / n
    vd = sum((v - md) * (v - md) for v in d) / n
    beta = math.sqrt(va) / max(1e-9, math.sqrt(vd))
    return [a[i] - beta * d[i] for i in range(n)]


def g_minus_r_trace(rgb_r: Sequence[float], rgb_g: Sequence[float]) -> list[float]:
    """Temporal baseline-normalized ``g - r`` trace (B-free fallback for CG3 Tier 1)."""
    n = len(rgb_r)
    br = _moving_avg_reflect_44(rgb_r)
    bg = _moving_avg_reflect_44(rgb_g)
    return [
        (rgb_g[i] / (bg[i] if bg[i] > 1.0 else 1.0) - 1.0)
        - (rgb_r[i] / (br[i] if br[i] > 1.0 else 1.0) - 1.0)
        for i in range(n)
    ]


def common_mode_ratio(rois_rgb: Sequence[Tuple[Sequence[float], Sequence[float], Sequence[float]]]) -> float:
    """Exact match to MirrXor ``common`` gate (macpulse/features.py:168-170)."""
    n_roi = len(rois_rgb)
    n = len(rois_rgb[0][0])
    best = 0.0
    for c in range(3):
        centered = []
        for r in range(n_roi):
            ch = rois_rgb[r][c]
            mc = sum(ch) / n
            centered.append([v - mc for v in ch])
        mean_var = 0.0
        tot_var = 0.0
        inv_r = 1.0 / n_roi
        for t in range(n):
            mt = 0.0
            for r in range(n_roi):
                v = centered[r][t]
                mt += v
                tot_var += v * v
            mt *= inv_r
            mean_var += mt * mt
        mean_var /= n
        tot_var /= (n * n_roi)
        ratio = mean_var / (tot_var if tot_var > 1e-12 else 1e-12)
        if ratio > best:
            best = ratio
    return best


def _median_fast(vals: list[float]) -> float:
    s = sorted(vals)
    m = len(s)
    mid = m >> 1
    if m & 1:
        return s[mid]
    return 0.5 * (s[mid - 1] + s[mid])


def _ramp_cancelled_step_1d(m: list[float], w: int) -> list[float]:
    m_len = len(m) - w
    if m_len <= 0:
        return []
    if m_len <= w:
        return [m[i + w] - m[i] for i in range(m_len)]
    out = [0.0] * m_len
    w2 = 2 * w
    mid_end = m_len - w
    # Left boundary: i in [0, w)
    for i in range(w):
        c = m[i + w] - m[i]
        flank = m[i + w2] - m[i + w]
        if c > 0.0:
            v = c - (flank if flank > 0.0 else 0.0)
            if v > 0.0:
                out[i] = v
        elif c < 0.0:
            v = -c - (-flank if flank < 0.0 else 0.0)
            if v > 0.0:
                out[i] = -v
    # Interior: i in [w, m_len - w)
    for i in range(w, mid_end):
        mi = m[i]
        miw = m[i + w]
        c = miw - mi
        flank = 0.5 * ((mi - m[i - w]) + (m[i + w2] - miw))
        if c > 0.0:
            v = c - (flank if flank > 0.0 else 0.0)
            if v > 0.0:
                out[i] = v
        elif c < 0.0:
            v = -c - (-flank if flank < 0.0 else 0.0)
            if v > 0.0:
                out[i] = -v
    # Right boundary: i in [m_len - w, m_len)
    for i in range(mid_end, m_len):
        mi = m[i]
        c = m[i + w] - mi
        flank = mi - m[i - w]
        if c > 0.0:
            v = c - (flank if flank > 0.0 else 0.0)
            if v > 0.0:
                out[i] = v
        elif c < 0.0:
            v = -c - (-flank if flank < 0.0 else 0.0)
            if v > 0.0:
                out[i] = -v
    return out


def _quorum_triggered(
    steps_3roi: Tuple[list[float], list[float], list[float]],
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
        if v0 > t3_0 and v1 > t3_1 and v2 > t3_2:
            return True
        if v0 < -t3_0 and v1 < -t3_1 and v2 < -t3_2:
            return True
        p0, p1, p2 = v0 > t2_0, v1 > t2_1, v2 > t2_2
        if (p0 and p1) or (p0 and p2) or (p1 and p2):
            return True
        n0, n1, n2 = v0 < -t2_0, v1 < -t2_1, v2 < -t2_2
        if (n0 and n1) or (n0 and n2) or (n1 and n2):
            return True
    return False


def detect_awb_step(rois_rgb: Sequence[Tuple[Sequence[float], Sequence[float], Sequence[float]]]) -> bool:
    """Exact pure-stdlib port of MirrXor's ``detect_awb_step`` (macpulse/features.py:61-115)."""
    if len(rois_rgb) != 3:
        return True
    t_len = len(rois_rgb[0][0])
    for r in range(3):
        if len(rois_rgb[r]) != 3:
            return True
        for c in range(3):
            if len(rois_rgb[r][c]) != t_len:
                return True
    if t_len < 2 * _AWB_W_EDGE:
        return False

    ch = [[None, None, None] for _ in range(4)]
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
        ch[0][r] = c0
        ch[1][r] = c1
        ch[2][r] = c2
        ch[3][r] = c3

    sigma = [[1e-4, 1e-4, 1e-4] for _ in range(4)]
    cs = [[None, None, None] for _ in range(4)]
    for ci in range(4):
        for r in range(3):
            arr = ch[ci][r]
            d1 = [arr[i + 1] - arr[i] for i in range(t_len - 1)]
            m1 = _median_fast(d1)
            s1 = _median_fast([abs(v - m1) for v in d1]) / _MAD_TO_STD_DIFF
            if t_len >= 4:
                d2 = [arr[i + 2] - arr[i] for i in range(t_len - 2)]
                m2 = _median_fast(d2)
                s2 = _median_fast([abs(v - m2) for v in d2]) / _MAD_TO_STD_DIFF
            else:
                s2 = s1
            sigma[ci][r] = max(s1, s2, 1e-4)

            p = [0.0] * (t_len + 1)
            acc = 0.0
            for t in range(t_len):
                acc += arr[t]
                p[t + 1] = acc
            cs[ci][r] = p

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
