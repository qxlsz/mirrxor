"""Pure-stdlib DSP and rPPG signal primitives for shared_noise_guard.

Strict zero-dependency implementation (Python 3.9+ stdlib only) supporting
N=600 (20 s @ 30 Hz), 3-ROI RGB traces, fast Radix-2 FFT with real-pair
packing, exact single-frequency DFT evaluation, Wang et al. POS extraction,
and multi-lag cardiac autocorrelation.
"""
from __future__ import annotations

import cmath
from itertools import accumulate
import math
from operator import mul
from typing import Dict, List, Sequence, Tuple

FS: float = 30.0
N_FRAMES: int = 600
N_ROIS: int = 3
N_CHANNELS: int = 3

# Canonical relative-RGB unit vectors
_INV_SQRT3 = 1.0 / math.sqrt(3.0)
U_ILLUM: Tuple[float, float, float] = (_INV_SQRT3, _INV_SQRT3, _INV_SQRT3)

_BVP_RAW = (0.35, 1.0, 0.22)
_BVP_NORM = math.sqrt(sum(v * v for v in _BVP_RAW))
U_BVP: Tuple[float, float, float] = tuple(v / _BVP_NORM for v in _BVP_RAW)  # type: ignore[assignment]

# Chrominance-plane BVP unit vector orthogonal to [1, 1, 1]
_BVP_DOT_I = sum(a * b for a, b in zip(U_BVP, U_ILLUM))
_BVP_PERP_RAW = tuple(a - _BVP_DOT_I * b for a, b in zip(U_BVP, U_ILLUM))
_BVP_PERP_NORM = math.sqrt(sum(v * v for v in _BVP_PERP_RAW))
U_BVP_PERP: Tuple[float, float, float] = tuple(v / _BVP_PERP_NORM for v in _BVP_PERP_RAW)  # type: ignore[assignment]


class _FFTPlan:
    """Precomputed Radix-2 Cooley-Tukey FFT tables."""

    __slots__ = ("size", "bitrev", "stages")

    def __init__(self, size: int) -> None:
        if size <= 0 or (size & (size - 1)) != 0:
            raise ValueError(f"FFT size must be power of two, got {size}")
        self.size = size
        bits = size.bit_length() - 1
        bitrev = [0] * size
        for i in range(size):
            r = 0
            x = i
            for _ in range(bits):
                r = (r << 1) | (x & 1)
                x >>= 1
            bitrev[i] = r
        self.bitrev = bitrev
        stages: List[Tuple[int, int, List[complex]]] = []
        half = 1
        while half < size:
            step = half << 1
            angle_step = -2.0 * math.pi / step
            twiddles = [complex(math.cos(angle_step * k), math.sin(angle_step * k)) for k in range(half)]
            stages.append((step, half, twiddles))
            half = step
        self.stages = stages


_PLANS: Dict[int, _FFTPlan] = {512: _FFTPlan(512), 1024: _FFTPlan(1024)}
_HANN_CACHE: Dict[int, List[float]] = {}


def get_hann(n: int) -> List[float]:
    """Cached Hann window matching numpy.hanning(n)."""
    w = _HANN_CACHE.get(n)
    if w is None:
        if n <= 1:
            w = [1.0] * n
        else:
            denom = n - 1
            two_pi = 2.0 * math.pi
            w = [0.5 - 0.5 * math.cos(two_pi * i / denom) for i in range(n)]
        _HANN_CACHE[n] = w
    return w


def fft_complex(buf: Sequence[complex], size: int) -> List[complex]:
    """Iterative Radix-2 FFT of length `size` (zero-padded if len(buf) < size)."""
    plan = _PLANS.get(size)
    if plan is None:
        plan = _FFTPlan(size)
        _PLANS[size] = plan
    bitrev = plan.bitrev
    n = len(buf)
    a = [0j] * size
    lim = n if n < size else size
    for i in range(lim):
        a[bitrev[i]] = buf[i]
    # Stage 0 (half=1, twiddle=1)
    for base in range(0, size, 2):
        u = a[base]
        v = a[base + 1]
        a[base] = u + v
        a[base + 1] = u - v
    # Stage 1 (half=2, twiddles 1 and -1j)
    if size >= 4:
        for base in range(0, size, 4):
            u0 = a[base]
            v0 = a[base + 2]
            a[base] = u0 + v0
            a[base + 2] = u0 - v0
            u1 = a[base + 1]
            t1 = a[base + 3]
            v1 = complex(t1.imag, -t1.real)
            a[base + 1] = u1 + v1
            a[base + 3] = u1 - v1
    # Remaining stages (k outer loop hoists twiddle lookup)
    for step, half, twiddles in plan.stages[2:]:
        for k in range(half):
            tw = twiddles[k]
            for idx in range(k, size, step):
                u = a[idx]
                v = a[idx + half] * tw
                a[idx] = u + v
                a[idx + half] = u - v
    return a


def rfft_pair(
    x: Sequence[float],
    y: Sequence[float],
    size: int,
    max_bin: int | None = None,
) -> Tuple[List[complex], List[complex]]:
    """Compute half-spectrum rFFT of two real signals in one complex FFT call."""
    n = len(x)
    if len(y) != n:
        raise ValueError("Paired real inputs must have identical length")
    packed = [complex(x[i], y[i]) for i in range(n)]
    z = fft_complex(packed, size)
    limit = (size // 2) if max_bin is None else min(max_bin, size // 2)
    out_x: List[complex] = [0j] * (limit + 1)
    out_y: List[complex] = [0j] * (limit + 1)
    out_x[0] = complex(z[0].real, 0.0)
    out_y[0] = complex(z[0].imag, 0.0)
    for k in range(1, limit + 1):
        zk = z[k]
        zm = z[size - k].conjugate()
        out_x[k] = 0.5 * (zk + zm)
        diff = zk - zm
        out_y[k] = complex(0.5 * diff.imag, -0.5 * diff.real)
    return out_x, out_y


def rfft_single(x: Sequence[float], size: int, max_bin: int | None = None) -> List[complex]:
    """Compute half-spectrum rFFT of one real signal."""
    z = fft_complex([complex(v, 0.0) for v in x], size)
    limit = (size // 2) if max_bin is None else min(max_bin, size // 2)
    return z[: limit + 1]


def windowed_centered(x: Sequence[float]) -> List[float]:
    """Remove mean and apply Hann window."""
    n = len(x)
    mean = sum(x) / n
    w = get_hann(n)
    return [(x[i] - mean) * w[i] for i in range(n)]


def moving_mean_reflect(x: Sequence[float], width: int) -> List[float]:
    """O(N) odd-width centered moving average with numpy-style reflect padding."""
    n = len(x)
    if width <= 1:
        return list(x)
    pad = width // 2
    left = [x[pad - i] if (pad - i) < n else x[n - 1] for i in range(pad)]
    right = [x[n - 2 - i] if (n - 2 - i) >= 0 else x[0] for i in range(pad)]
    padded = left + list(x) + right
    csum = [0.0] + list(accumulate(padded))
    inv_w = 1.0 / width
    return [(csum[i + width] - csum[i]) * inv_w for i in range(n)]


def boxcar_same(x: Sequence[float], width: int, scale: float) -> List[float]:
    """O(N) centered boxcar convolution with zero padding (matches np.convolve(..., 'same'))."""
    n = len(x)
    pad_left = width // 2
    pad_right = width - 1 - pad_left
    padded = [0.0] * pad_left + list(x) + [0.0] * pad_right
    csum = [0.0] + list(accumulate(padded))
    return [(csum[i + width] - csum[i]) * scale for i in range(n)]


def median(values: Sequence[float]) -> float:
    """Exact median of a non-empty float sequence."""
    s = sorted(values)
    m = len(s)
    mid = m // 2
    if m % 2 == 1:
        return s[mid]
    return 0.5 * (s[mid - 1] + s[mid])


def percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile q in [0, 100]."""
    s = sorted(values)
    n = len(s)
    if n == 1:
        return s[0]
    pos = (q / 100.0) * (n - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def std_pop(values: Sequence[float]) -> float:
    """Population standard deviation using C-speed dot product."""
    n = len(values)
    if n == 0:
        return 0.0
    m = sum(values) / n
    c = [v - m for v in values]
    var = sum(map(mul, c, c)) / n
    return math.sqrt(var) if var > 0.0 else 0.0


def pos_trace(r: Sequence[float], g: Sequence[float], b: Sequence[float], win: int = 48) -> List[float]:
    """Exact O(N) Wang et al. POS with 1.6 s (48-frame) temporal normalization and overlap-add.

    Uses mean-shifted running second moments for numerical stability and exact
    O(N) sliding-weight overlap-add, matching the naive O(N*win) formula to <1e-11.
    """
    n = len(r)
    if n < win:
        return [0.0] * n
    inv_win = 1.0 / win
    inv_n = 1.0 / n
    r0 = sum(r) * inv_n
    g0 = sum(g) * inv_n
    b0 = sum(b) * inv_n
    rc = [v - r0 for v in r]
    gc = [v - g0 for v in g]
    bc = [v - b0 for v in b]

    n_steps = n - win + 1
    wr = [0.0] * n_steps
    wg = [0.0] * n_steps
    wb = [0.0] * n_steps
    wc = [0.0] * n_steps

    # C-speed prefix sums of 9 shifted moments
    cr = [0.0] + list(accumulate(rc))
    cg = [0.0] + list(accumulate(gc))
    cb = [0.0] + list(accumulate(bc))
    crr = [0.0] + list(accumulate(map(mul, rc, rc)))
    cgg = [0.0] + list(accumulate(map(mul, gc, gc)))
    cbb = [0.0] + list(accumulate(map(mul, bc, bc)))
    crg = [0.0] + list(accumulate(map(mul, rc, gc)))
    crb = [0.0] + list(accumulate(map(mul, rc, bc)))
    cgb = [0.0] + list(accumulate(map(mul, gc, bc)))

    sqrt = math.sqrt
    for s in range(n_steps):
        e = s + win
        mrc = (cr[e] - cr[s]) * inv_win
        mgc = (cg[e] - cg[s]) * inv_win
        mbc = (cb[e] - cb[s]) * inv_win
        mr = r0 + mrc
        mg = g0 + mgc
        mb = b0 + mbc
        ir = 1.0 / (mr if mr > 1.0 else 1.0)
        ig = 1.0 / (mg if mg > 1.0 else 1.0)
        ib = 1.0 / (mb if mb > 1.0 else 1.0)

        vrr = ((crr[e] - crr[s]) * inv_win - mrc * mrc) * ir * ir
        vgg = ((cgg[e] - cgg[s]) * inv_win - mgc * mgc) * ig * ig
        vbb = ((cbb[e] - cbb[s]) * inv_win - mbc * mbc) * ib * ib
        vrg = ((crg[e] - crg[s]) * inv_win - mrc * mgc) * ir * ig
        vrb = ((crb[e] - crb[s]) * inv_win - mrc * mbc) * ir * ib
        vgb = ((cgb[e] - cgb[s]) * inv_win - mgc * mbc) * ig * ib

        var_s = vgg + vbb - 2.0 * vgb
        var_d = vgg + vbb + 4.0 * vrr + 2.0 * vgb - 4.0 * vrg - 4.0 * vrb
        std_s = sqrt(var_s) if var_s > 0.0 else 0.0
        std_d = sqrt(var_d) if var_d > 0.0 else 0.0
        alpha = std_s / (std_d if std_d > 1e-9 else 1e-9)

        ar = -2.0 * alpha * ir
        ag = (1.0 + alpha) * ig
        ab = (alpha - 1.0) * ib
        wr[s] = ar
        wg[s] = ag
        wb[s] = ab
        wc[s] = ar * mr + ag * mg + ab * mb

    # O(N) sliding overlap-add across active windows s in [t - win + 1, t]
    cwr = [0.0] + list(accumulate(wr))
    cwg = [0.0] + list(accumulate(wg))
    cwb = [0.0] + list(accumulate(wb))
    cwc = [0.0] + list(accumulate(wc))
    out = [0.0] * n
    for t in range(n):
        hi = t + 1 if t < n_steps else n_steps
        lo = t - win + 1 if t >= win else 0
        out[t] = (
            (cwr[hi] - cwr[lo]) * r[t]
            + (cwg[hi] - cwg[lo]) * g[t]
            + (cwb[hi] - cwb[lo]) * b[t]
            - (cwc[hi] - cwc[lo])
        ) * inv_win
    return out


def chrom_trace(rn: Sequence[float], gn: Sequence[float], bn: Sequence[float]) -> List[float]:
    """de Haan & Jeanne CHROM on baseline-normalized relative RGB traces."""
    n = len(rn)
    a = [3.0 * rn[i] - 2.0 * gn[i] for i in range(n)]
    d = [1.5 * rn[i] + gn[i] - 1.5 * bn[i] for i in range(n)]
    alpha = std_pop(a) / max(std_pop(d), 1e-9)
    return [a[i] - alpha * d[i] for i in range(n)]


def dft_basis(n: int, freq_hz: float, fs: float = FS) -> Tuple[List[float], List[float], float, float]:
    """Precompute Hann-windowed (w*cos, w*sin) basis and their sums for mean-invariant DFT."""
    w = get_hann(n)
    omega = -2.0 * math.pi * freq_hz / fs
    c_step = math.cos(omega)
    s_step = math.sin(omega)
    cr = 1.0
    ci = 0.0
    wc = [0.0] * n
    ws = [0.0] * n
    sum_wc = 0.0
    sum_ws = 0.0
    for i in range(n):
        wi = w[i]
        v_c = wi * cr
        v_s = wi * ci
        wc[i] = v_c
        ws[i] = v_s
        sum_wc += v_c
        sum_ws += v_s
        nr = cr * c_step - ci * s_step
        ni = cr * s_step + ci * c_step
        cr = nr
        ci = ni
    return wc, ws, sum_wc, sum_ws


def dft_with_basis(x: Sequence[float], basis: Tuple[List[float], List[float], float, float]) -> complex:
    """Mean-centered Hann-windowed DFT using precomputed basis and C-speed map(mul)."""
    wc, ws, sum_wc, sum_ws = basis
    mean = sum(x) / len(x)
    re = sum(map(mul, x, wc)) - mean * sum_wc
    im = sum(map(mul, x, ws)) - mean * sum_ws
    return complex(re, im)


def dft_at_freq(x: Sequence[float], freq_hz: float, fs: float = FS) -> complex:
    """Exact Hann-windowed Fourier inner product at arbitrary continuous frequency `freq_hz`."""
    return dft_with_basis(x, dft_basis(len(x), freq_hz, fs))


def bpm_to_bin(bpm: float, size: int, fs: float = FS) -> float:
    return (bpm / 60.0) * size / fs


def bin_to_bpm(k: float, size: int, fs: float = FS) -> float:
    return k * fs * 60.0 / size


def parabolic_peak_bpm(power: Sequence[float], k_lo: int, k_hi: int, size: int, fs: float = FS) -> Tuple[float, int, float]:
    """Find peak bin in [k_lo, k_hi] with parabolic log-power interpolation."""
    best_k = k_lo
    best_p = power[k_lo]
    for k in range(k_lo + 1, k_hi + 1):
        if power[k] > best_p:
            best_p = power[k]
            best_k = k
    delta = 0.0
    if k_lo < best_k < k_hi:
        p_l = math.log(max(power[best_k - 1], 1e-30))
        p_c = math.log(max(power[best_k], 1e-30))
        p_r = math.log(max(power[best_k + 1], 1e-30))
        denom = p_l - 2.0 * p_c + p_r
        if denom < -1e-12:
            delta = 0.5 * (p_l - p_r) / denom
            if delta > 0.5:
                delta = 0.5
            elif delta < -0.5:
                delta = -0.5
    return bin_to_bpm(best_k + delta, size, fs), best_k, best_p


def spectral_snr(
    power: Sequence[float],
    target_bpm: float,
    size: int,
    band_lo_bpm: float = 42.0,
    band_hi_bpm: float = 180.0,
    peak_radius_bpm: float = 4.0,
    excl_radius_bpm: float = 10.0,
    fs: float = FS,
) -> float:
    """Peak power within ±peak_radius_bpm divided by median floor outside ±excl_radius_bpm."""
    k_band_lo = max(1, int(math.floor(bpm_to_bin(band_lo_bpm, size, fs))))
    k_band_hi = min(len(power) - 1, int(math.ceil(bpm_to_bin(band_hi_bpm, size, fs))))
    k_pk_lo = max(k_band_lo, int(math.floor(bpm_to_bin(target_bpm - peak_radius_bpm, size, fs))))
    k_pk_hi = min(k_band_hi, int(math.ceil(bpm_to_bin(target_bpm + peak_radius_bpm, size, fs))))
    k_ex_lo = int(math.floor(bpm_to_bin(target_bpm - excl_radius_bpm, size, fs)))
    k_ex_hi = int(math.ceil(bpm_to_bin(target_bpm + excl_radius_bpm, size, fs)))
    peak = max(power[k_pk_lo : k_pk_hi + 1])
    floor_vals = [power[k] for k in range(k_band_lo, k_band_hi + 1) if k < k_ex_lo or k > k_ex_hi]
    if not floor_vals:
        return 0.0
    floor = median(floor_vals)
    return peak / max(floor, 1e-18)


def lag_pearson(x: Sequence[float], lag: int) -> float:
    """Exact unbiased Pearson correlation between x[:-lag] and x[lag:] using C-speed dot product."""
    n = len(x)
    m = n - lag
    if m <= 2:
        return 0.0
    a = x[:m]
    b = x[lag:]
    s1 = sum(a)
    s2 = sum(b)
    sq1 = sum(map(mul, a, a))
    sq2 = sum(map(mul, b, b))
    dot = sum(map(mul, a, b))
    inv_m = 1.0 / m
    num = dot - s1 * s2 * inv_m
    v1 = sq1 - s1 * s1 * inv_m
    v2 = sq2 - s2 * s2 * inv_m
    if v1 <= 1e-18 or v2 <= 1e-18:
        return 0.0
    return num / math.sqrt(v1 * v2)


def multi_cycle_autocorr(pos: Sequence[float], bpm: float, fs: float = FS) -> float:
    """Median half peak-to-trough autocorrelation across integer cardiac periods in [1.5 s, 5.0 s].

    Uses a mild 5-tap binomial lowpass (suppressing >5 Hz out-of-band sensor hiss
    without distorting 0.7-3.0 Hz cardiac rhythm) before evaluating unbiased
    Pearson autocorrelation at lags k*T0 and (k+0.5)*T0.
    """
    n = len(pos)
    bp = [0.0] * n
    for i in range(n):
        im2 = pos[i - 2] if i >= 2 else pos[0]
        im1 = pos[i - 1] if i >= 1 else pos[0]
        ip1 = pos[i + 1] if i + 1 < n else pos[n - 1]
        ip2 = pos[i + 2] if i + 2 < n else pos[n - 1]
        bp[i] = (im2 + 4.0 * im1 + 6.0 * pos[i] + 4.0 * ip1 + ip2) * 0.0625

    # Prefix sums for O(1) slice mean and variance
    ps = [0.0] * (n + 1)
    ps2 = [0.0] * (n + 1)
    acc = 0.0
    acc2 = 0.0
    for i, v in enumerate(bp):
        acc += v
        acc2 += v * v
        ps[i + 1] = acc
        ps2[i + 1] = acc2

    def _fast_corr(lag: int) -> float:
        m = n - lag
        inv_m = 1.0 / m
        s1 = ps[m]
        s2 = ps[n] - ps[lag]
        v1 = ps2[m] - s1 * s1 * inv_m
        v2 = (ps2[n] - ps2[lag]) - s2 * s2 * inv_m
        if v1 <= 1e-18 or v2 <= 1e-18:
            return 0.0
        dot = sum(map(mul, bp[:m], bp[lag:]))
        return (dot - s1 * s2 * inv_m) / math.sqrt(v1 * v2)

    period = fs * 60.0 / max(bpm, 30.0)
    min_lag = int(round(1.5 * fs))  # 45 samples = 1.5 s
    max_lag = int(round(5.0 * fs))  # 150 samples = 5.0 s
    swings: List[float] = []
    k = 2
    while True:
        peak_center = k * period
        trough_center = (k + 0.5) * period
        if trough_center > max_lag:
            break
        if peak_center >= min_lag:
            tol = max(1, min(3, int(round(0.06 * peak_center))))
            p_lo = max(1, int(round(peak_center)) - tol)
            p_hi = min(n - 10, int(round(peak_center)) + tol)
            t_lo = max(1, int(round(trough_center)) - tol)
            t_hi = min(n - 10, int(round(trough_center)) + tol)
            best_peak = max(_fast_corr(lag) for lag in range(p_lo, p_hi + 1))
            best_trough = min(_fast_corr(lag) for lag in range(t_lo, t_hi + 1))
            swings.append(0.5 * (best_peak - best_trough))
        k += 1
    if not swings:
        return 0.0
    return median(swings)


def self_bicoherence(pos: Sequence[float], freq_hz: float, fs: float = FS) -> float:
    """4-segment quadratic phase-coupling bicoherence between f* and 2*f*."""
    # Four overlapping 8 s (240-sample) segments covering 20 s: starts 0, 120, 240, 360
    starts = (0, 120, 240, 360)
    seg_len = 240
    b1 = dft_basis(seg_len, freq_hz, fs)
    b2 = dft_basis(seg_len, 2.0 * freq_hz, fs)
    num = 0j
    den1 = 0.0
    den2 = 0.0
    for s in starts:
        seg = pos[s : s + seg_len]
        x1 = dft_with_basis(seg, b1)
        x2 = dft_with_basis(seg, b2)
        sq = x1 * x1
        num += sq * x2.conjugate()
        den1 += abs(sq) ** 2
        den2 += abs(x2) ** 2
    denom = den1 * den2
    if denom <= 1e-30:
        return 0.0
    val = (abs(num) ** 2) / denom
    return min(1.0, max(0.0, val))
