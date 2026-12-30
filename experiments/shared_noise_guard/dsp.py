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
from operator import mul, sub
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

# Orthonormal POS chrominance plane basis orthogonal to U_ILLUM = [1, 1, 1]/sqrt(3)
E1_CHROM: Tuple[float, float, float] = (0.0, math.sqrt(0.5), -math.sqrt(0.5))
E2_CHROM: Tuple[float, float, float] = (-2.0 / math.sqrt(6.0), 1.0 / math.sqrt(6.0), 1.0 / math.sqrt(6.0))


class _FFTPlan:
    """Precomputed Radix-4 (with optional initial Radix-2 stage for odd powers of 2) FFT tables."""

    __slots__ = ("size", "use_r4", "init_r2", "bitrev", "r4_stages")

    def __init__(self, size: int) -> None:
        if size <= 0 or (size & (size - 1)) != 0:
            raise ValueError(f"FFT size must be power of two, got {size}")
        self.size = size
        bits = size.bit_length() - 1
        self.use_r4 = size >= 16
        self.init_r2 = (bits % 2 == 1)
        self.r4_stages: List[Tuple[int, int, List[complex], List[complex], List[complex]]] = []

        if self.use_r4:
            # Mixed-radix digit reversal: one base-2 digit (if odd bits) followed by base-4 digits
            n_r4 = bits // 2
            bitrev = [0] * size
            for i in range(size):
                r = 0
                x = i
                for _ in range(n_r4):
                    r = (r << 2) | (x & 3)
                    x >>= 2
                if self.init_r2:
                    r = (r << 1) | (x & 1)
                bitrev[i] = r
            self.bitrev = bitrev
            q = 2 if self.init_r2 else 1
            while q < size:
                step = q << 2
                angle_step = -2.0 * math.pi / step
                w1 = [complex(math.cos(angle_step * k), math.sin(angle_step * k)) for k in range(q)]
                w2 = [complex(math.cos(2.0 * angle_step * k), math.sin(2.0 * angle_step * k)) for k in range(q)]
                w3 = [complex(math.cos(3.0 * angle_step * k), math.sin(3.0 * angle_step * k)) for k in range(q)]
                self.r4_stages.append((step, q, w1, w2, w3))
                q = step
        else:
            bitrev = [0] * size
            for i in range(size):
                r = 0
                x = i
                for _ in range(bits):
                    r = (r << 1) | (x & 1)
                    x >>= 1
                bitrev[i] = r
            self.bitrev = bitrev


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


def _fft_inplace(a: List[complex], plan: _FFTPlan) -> List[complex]:
    """Execute FFT in-place on an already digit-reversed buffer `a`."""
    size = plan.size
    if plan.use_r4:
        start_stage = 0
        if plan.init_r2:
            for idx in range(0, size, 2):
                u = a[idx]
                v = a[idx + 1]
                a[idx] = u + v
                a[idx + 1] = u - v
        else:
            for idx in range(0, size, 4):
                x0 = a[idx]
                x1 = a[idx + 1]
                x2 = a[idx + 2]
                x3 = a[idx + 3]
                t0 = x0 + x2
                t1 = x0 - x2
                t2 = x1 + x3
                t3 = x1 - x3
                jt3 = complex(t3.imag, -t3.real)
                a[idx] = t0 + t2
                a[idx + 1] = t1 + jt3
                a[idx + 2] = t0 - t2
                a[idx + 3] = t1 - jt3
            start_stage = 1
        n_stages = len(plan.r4_stages)
        for s_idx in range(start_stage, n_stages):
            step, q, w1_arr, w2_arr, w3_arr = plan.r4_stages[s_idx]
            q2 = q << 1
            q3 = q2 + q
            if step == size:
                for k in range(q):
                    x0 = a[k]
                    x1 = a[k + q] * w1_arr[k]
                    x2 = a[k + q2] * w2_arr[k]
                    x3 = a[k + q3] * w3_arr[k]
                    t0 = x0 + x2
                    t1 = x0 - x2
                    t2 = x1 + x3
                    t3 = x1 - x3
                    jt3 = complex(t3.imag, -t3.real)
                    a[k] = t0 + t2
                    a[k + q] = t1 + jt3
                    a[k + q2] = t0 - t2
                    a[k + q3] = t1 - jt3
            else:
                for k in range(q):
                    tw1 = w1_arr[k]
                    tw2 = w2_arr[k]
                    tw3 = w3_arr[k]
                    for idx in range(k, size, step):
                        x0 = a[idx]
                        x1 = a[idx + q] * tw1
                        x2 = a[idx + q2] * tw2
                        x3 = a[idx + q3] * tw3
                        t0 = x0 + x2
                        t1 = x0 - x2
                        t2 = x1 + x3
                        t3 = x1 - x3
                        jt3 = complex(t3.imag, -t3.real)
                        a[idx] = t0 + t2
                        a[idx + q] = t1 + jt3
                        a[idx + q2] = t0 - t2
                        a[idx + q3] = t1 - jt3
        return a

    half = 1
    while half < size:
        step = half << 1
        angle_step = -2.0 * math.pi / step
        for k in range(half):
            tw = complex(math.cos(angle_step * k), math.sin(angle_step * k))
            for idx in range(k, size, step):
                u = a[idx]
                v = a[idx + half] * tw
                a[idx] = u + v
                a[idx + half] = u - v
        half = step
    return a


def fft_complex(buf: Sequence[complex], size: int) -> List[complex]:
    """Iterative Mixed-Radix-4/2 FFT of length `size` (zero-padded if len(buf) < size)."""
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
    return _fft_inplace(a, plan)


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
    plan = _PLANS.get(size)
    if plan is None:
        plan = _FFTPlan(size)
        _PLANS[size] = plan
    bitrev = plan.bitrev
    a = [0j] * size
    lim = n if n < size else size
    for i in range(lim):
        a[bitrev[i]] = complex(x[i], y[i])
    z = _fft_inplace(a, plan)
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
    plan = _PLANS.get(size)
    if plan is None:
        plan = _FFTPlan(size)
        _PLANS[size] = plan
    bitrev = plan.bitrev
    n = len(x)
    a = [0j] * size
    lim = n if n < size else size
    for i in range(lim):
        a[bitrev[i]] = complex(x[i], 0.0)
    z = _fft_inplace(a, plan)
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
    return [d * inv_w for d in map(sub, csum[width:], csum)]


def boxcar_same(x: Sequence[float], width: int, scale: float) -> List[float]:
    """O(N) centered boxcar convolution with zero padding (matches np.convolve(..., 'same'))."""
    pad_left = width // 2
    pad_right = width - 1 - pad_left
    padded = [0.0] * pad_left + list(x) + [0.0] * pad_right
    csum = [0.0] + list(accumulate(padded))
    return [d * scale for d in map(sub, csum[width:], csum)]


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


def pos_trace(
    r: Sequence[float],
    g: Sequence[float],
    b: Sequence[float],
    win: int = 48,
    hop: int = 1,
) -> List[float]:
    """Exact O(N) Wang et al. POS with 1.6 s (48-frame) temporal normalization and overlap-add.

    Uses mean-shifted running second moments for numerical stability and exact
    O(N) sliding-weight overlap-add. `hop=1` matches the naive O(N*win) formula
    to <1e-11; `hop=4` (92% overlap, 12 windows/frame) correlates >0.9998 with
    `hop=1` at ~4x speed.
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
    # C-speed prefix sums for all 9 shifted moments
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
    if hop == 1:
        wr: List[float] = []
        wg: List[float] = []
        wb: List[float] = []
        wc: List[float] = []
        wr_a, wg_a, wb_a, wc_a = wr.append, wg.append, wb.append, wc.append
        for sr, sg, sb, srr, sgg, sbb, srg, srb, sgb in zip(
            map(sub, cr[win:], cr),
            map(sub, cg[win:], cg),
            map(sub, cb[win:], cb),
            map(sub, crr[win:], crr),
            map(sub, cgg[win:], cgg),
            map(sub, cbb[win:], cbb),
            map(sub, crg[win:], crg),
            map(sub, crb[win:], crb),
            map(sub, cgb[win:], cgb),
        ):
            mrc = sr * inv_win
            mgc = sg * inv_win
            mbc = sb * inv_win
            mr = r0 + mrc
            mg = g0 + mgc
            mb = b0 + mbc
            ir = 1.0 / (mr if mr > 1.0 else 1.0)
            ig = 1.0 / (mg if mg > 1.0 else 1.0)
            ib = 1.0 / (mb if mb > 1.0 else 1.0)

            vrr = (srr * inv_win - mrc * mrc) * ir * ir
            vgg = (sgg * inv_win - mgc * mgc) * ig * ig
            vbb = (sbb * inv_win - mbc * mbc) * ib * ib
            vrg = (srg * inv_win - mrc * mgc) * ir * ig
            vrb = (srb * inv_win - mrc * mbc) * ir * ib
            vgb = (sgb * inv_win - mgc * mbc) * ig * ib

            var_s = vgg + vbb - 2.0 * vgb
            var_d = vgg + vbb + 4.0 * vrr + 2.0 * vgb - 4.0 * vrg - 4.0 * vrb
            std_s = sqrt(var_s) if var_s > 0.0 else 0.0
            std_d = sqrt(var_d) if var_d > 0.0 else 0.0
            alpha = std_s / (std_d if std_d > 1e-9 else 1e-9)

            ar = -2.0 * alpha * ir
            ag = (1.0 + alpha) * ig
            ab = (alpha - 1.0) * ib
            wr_a(ar)
            wg_a(ag)
            wb_a(ab)
            wc_a(ar * mr + ag * mg + ab * mb)

        pad = [0.0] * (win - 1)
        cwr = [0.0] + list(accumulate(pad + wr + pad))
        cwg = [0.0] + list(accumulate(pad + wg + pad))
        cwb = [0.0] + list(accumulate(pad + wb + pad))
        cwc = [0.0] + list(accumulate(pad + wc + pad))
        return [
            (ar_s * rt + ag_s * gt + ab_s * bt - ac_s) * inv_win
            for ar_s, ag_s, ab_s, ac_s, rt, gt, bt in zip(
                map(sub, cwr[win:], cwr),
                map(sub, cwg[win:], cwg),
                map(sub, cwb[win:], cwb),
                map(sub, cwc[win:], cwc),
                r,
                g,
                b,
            )
        ]

    # Strided overlap-add (e.g., hop=4 -> 92% overlap, O(N/hop) window stats + exact O(N) difference array)
    dr = [0.0] * (n + 1)
    dg = [0.0] * (n + 1)
    db = [0.0] * (n + 1)
    dc = [0.0] * (n + 1)
    scale = hop * inv_win
    for s in range(0, n_steps, hop):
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

        ar = -2.0 * alpha * ir * scale
        ag = (1.0 + alpha) * ig * scale
        ab = (alpha - 1.0) * ib * scale
        ac = ar * mr + ag * mg + ab * mb
        dr[s] += ar
        dr[e] -= ar
        dg[s] += ag
        dg[e] -= ag
        db[s] += ab
        db[e] -= ab
        dc[s] += ac
        dc[e] -= ac

    return [
        ar_s * rt + ag_s * gt + ab_s * bt - ac_s
        for ar_s, ag_s, ab_s, ac_s, rt, gt, bt in zip(
            accumulate(dr[:n]),
            accumulate(dg[:n]),
            accumulate(db[:n]),
            accumulate(dc[:n]),
            r,
            g,
            b,
        )
    ]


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
    floor_vals: List[float] = []
    if k_ex_lo > k_band_lo:
        floor_vals.extend(power[k_band_lo : min(k_ex_lo, k_band_hi + 1)])
    if k_ex_hi < k_band_hi:
        floor_vals.extend(power[max(k_ex_hi + 1, k_band_lo) : k_band_hi + 1])
    if not floor_vals:
        return 0.0
    floor = median(floor_vals)
    return peak / max(floor, 1e-18)


def local_annulus_snr(
    power: Sequence[float],
    target_bpm: float,
    size: int,
    peak_radius_bpm: float = 4.0,
    inner_bpm: float = 8.0,
    outer_bpm: float = 28.0,
    band_lo_bpm: float = 42.0,
    band_hi_bpm: float = 180.0,
    fs: float = FS,
) -> float:
    """Peak power within ±peak_radius_bpm over median sidelobe floor in [±inner_bpm, ±outer_bpm]."""
    lo_b = max(band_lo_bpm, target_bpm - outer_bpm)
    hi_b = min(band_hi_bpm, target_bpm + outer_bpm)
    return spectral_snr(
        power,
        target_bpm,
        size,
        band_lo_bpm=lo_b,
        band_hi_bpm=hi_b,
        peak_radius_bpm=peak_radius_bpm,
        excl_radius_bpm=inner_bpm,
        fs=fs,
    )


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

    # Prefix sums for O(1) slice mean and variance (C-speed accumulate)
    ps = [0.0] + list(accumulate(bp))
    ps2 = [0.0] + list(accumulate(map(mul, bp, bp)))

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
            tol = max(1, min(2, int(round(0.04 * peak_center))))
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


def resample_to_canonical(x: Sequence[float], src_fs: float, target_n: int = N_FRAMES) -> List[float]:
    """Anti-aliased resampling of a 20 s trace from `src_fs` to `target_n` frames (30 Hz)."""
    n_src = len(x)
    if n_src == target_n and abs(src_fs - FS) <= 1e-6:
        return list(x)
    # Exact integer boxcar decimation when src_fs is an integer multiple of FS (e.g., 60 Hz -> 30 Hz)
    ratio = src_fs / FS
    k_int = int(round(ratio))
    if k_int >= 2 and abs(ratio - k_int) <= 1e-6 and n_src == target_n * k_int:
        inv_k = 1.0 / k_int
        return [sum(x[i * k_int : (i + 1) * k_int]) * inv_k for i in range(target_n)]
    # General anti-aliased linear resampling onto [0, (target_n-1)/FS]
    src = list(x)
    if ratio > 1.05:
        width = max(3, int(round(ratio)) | 1)
        src = moving_mean_reflect(src, width)
    out = [0.0] * target_n
    scale = (n_src - 1) / max(target_n - 1, 1)
    for i in range(target_n):
        pos = i * scale
        lo = int(math.floor(pos))
        hi = lo + 1 if lo + 1 < n_src else n_src - 1
        frac = pos - lo
        out[i] = src[lo] * (1.0 - frac) + src[hi] * frac
    return out


def chirp_dft_basis(
    n: int,
    freq_hz: float,
    slope_bpm_s: float = 0.0,
    fs: float = FS,
) -> Tuple[List[float], List[float], float, float]:
    """Precompute Hann-windowed linear-chirp demodulation basis centered at T/2."""
    w = get_hann(n)
    if abs(slope_bpm_s) <= 1e-12:
        return dft_basis(n, freq_hz, fs)
    inv_fs = 1.0 / fs
    half_t = 0.5 * n * inv_fs
    two_pi_f = 2.0 * math.pi * freq_hz
    alpha = math.pi * (slope_bpm_s / 60.0)
    wc = [0.0] * n
    ws = [0.0] * n
    sum_wc = 0.0
    sum_ws = 0.0
    cos = math.cos
    sin = math.sin
    for i in range(n):
        tc = i * inv_fs - half_t
        ang = -(two_pi_f * tc + alpha * tc * tc)
        wi = w[i]
        v_c = wi * cos(ang)
        v_s = wi * sin(ang)
        wc[i] = v_c
        ws[i] = v_s
        sum_wc += v_c
        sum_ws += v_s
    return wc, ws, sum_wc, sum_ws


def dechirp_spectrum_1d(
    x: Sequence[float],
    slope_bpm_s: float,
    size: int = 1024,
    max_bin: int = 215,
    fs: float = FS,
) -> Tuple[List[complex], List[float]]:
    """Compute Hann-windowed (dechirped) half-spectrum and power up to `max_bin`."""
    if abs(slope_bpm_s) <= 1e-12:
        sp = rfft_single(windowed_centered(x), size, max_bin)
        return sp, [v.real * v.real + v.imag * v.imag for v in sp]
    n = len(x)
    w = get_hann(n)
    mean = sum(x) / n
    inv_fs = 1.0 / fs
    half_t = 0.5 * n * inv_fs
    alpha = math.pi * (slope_bpm_s / 60.0)
    cos = math.cos
    sin = math.sin
    buf = [0j] * size
    for i in range(n):
        tc = i * inv_fs - half_t
        ang = -alpha * tc * tc
        val = (x[i] - mean) * w[i]
        buf[i] = complex(val * cos(ang), val * sin(ang))
    sp = fft_complex(buf, size)[: max_bin + 1]
    return sp, [v.real * v.real + v.imag * v.imag for v in sp]


def narrowband_dechirped_autocorr(
    x: Sequence[float],
    bpm: float,
    slope_bpm_s: float = 0.0,
    bw_bpm: float = 65.0,
    min_s: float = 2.5,
    max_s: float = 7.0,
    fs: float = FS,
) -> float:
    """Dechirped Hann-tapered [bpm±bw_bpm] analytic-bandpass multi-cycle autocorrelation."""
    n = len(x)
    mean = sum(x) / n
    size = 1024
    sp = rfft_single([v - mean for v in x], size, size // 2)
    lo_b = max(42.0, bpm - bw_bpm)
    hi_b = min(210.0, bpm + bw_bpm)
    k_lo = max(1, int(math.floor(bpm_to_bin(lo_b, size, fs))))
    k_hi = min(size // 2 - 1, int(math.ceil(bpm_to_bin(hi_b, size, fs))))
    k_center = bpm_to_bin(bpm, size, fs)
    k_half = max(1.0, bpm_to_bin(bw_bpm, size, fs))
    buf = [0j] * size
    for k in range(k_lo, k_hi + 1):
        # Smooth Hann frequency taper eliminates brick-wall sinc ringing at lags >= 2 s
        dist = abs(k - k_center) / k_half
        if dist < 1.0:
            taper = 0.5 * (1.0 + math.cos(math.pi * dist))
            buf[k] = sp[k].conjugate() * taper
    inv = fft_complex(buf, size)
    scale = 2.0 / size
    if abs(slope_bpm_s) <= 1e-12:
        sig = [inv[i].real * scale for i in range(n)]
    else:
        inv_fs = 1.0 / fs
        half_t = 0.5 * n * inv_fs
        alpha = math.pi * (slope_bpm_s / 60.0)
        cos = math.cos
        sin = math.sin
        sig = [0.0] * n
        for i in range(n):
            tc = i * inv_fs - half_t
            ang = -alpha * tc * tc
            ar = inv[i].real * scale
            ai = -inv[i].imag * scale
            sig[i] = ar * cos(ang) - ai * sin(ang)

    ps = [0.0] + list(accumulate(sig))
    ps2 = [0.0] + list(accumulate(map(mul, sig, sig)))

    def _corr(lag: int) -> float:
        m = n - lag
        if m <= 10:
            return 0.0
        inv_m = 1.0 / m
        s1 = ps[m]
        s2 = ps[n] - ps[lag]
        v1 = ps2[m] - s1 * s1 * inv_m
        v2 = (ps2[n] - ps2[lag]) - s2 * s2 * inv_m
        if v1 <= 1e-18 or v2 <= 1e-18:
            return 0.0
        dot = sum(map(mul, sig[:m], sig[lag:]))
        return (dot - s1 * s2 * inv_m) / math.sqrt(v1 * v2)

    period = fs * 60.0 / max(bpm, 30.0)
    min_lag = int(round(min_s * fs))
    max_lag = int(round(max_s * fs))
    swings: List[float] = []
    k = 1
    while True:
        peak_c = k * period
        trough_c = (k + 0.5) * period
        if trough_c > max_lag:
            break
        if peak_c >= min_lag:
            tol = max(1, min(2, int(round(0.04 * peak_c))))
            p_lo = max(1, int(round(peak_c)) - tol)
            p_hi = min(n - 10, int(round(peak_c)) + tol)
            t_lo = max(1, int(round(trough_c)) - tol)
            t_hi = min(n - 10, int(round(trough_c)) + tol)
            swings.append(
                0.5 * (max(_corr(l) for l in range(p_lo, p_hi + 1)) - min(_corr(l) for l in range(t_lo, t_hi + 1)))
            )
        k += 1
    return median(swings) if swings else 0.0


def quarter_median_diff_crest(x: Sequence[float], q_pct: float = 0.97) -> float:
    """Median across 4 equal quarters of (q_pct-quantile(|Δx|) / RMS(Δx)).

    Detects persistent periodic sawtooth/keyframe jumps (S8) while ignoring
    isolated 2 s movement bursts (P7) that affect at most 1–2 quarters.
    """
    n = len(x)
    q_len = n // 4
    if q_len < 10:
        return 0.0
    crests: List[float] = []
    for q in range(4):
        s0 = q * q_len
        seg = x[s0 : s0 + q_len]
        diffs = list(map(abs, map(sub, seg[1:], seg)))
        rms = math.sqrt(sum(map(mul, diffs, diffs)) / len(diffs))
        if rms <= 1e-12:
            crests.append(0.0)
            continue
        diffs.sort()
        idx = min(len(diffs) - 1, int(q_pct * len(diffs)))
        crests.append(diffs[idx] / rms)
    return median(crests)


def time_shift_linear(x: Sequence[float], lag_s: float, fs: float = FS) -> List[float]:
    """Resample uniform trace `x` at `t_i + lag_s` with clamped piecewise-linear interpolation."""
    n = len(x)
    if n == 0 or abs(lag_s) <= 1e-12:
        return list(x)
    shift = lag_s * fs
    last = n - 1
    out = [0.0] * n
    for i in range(n):
        pos = i + shift
        if pos <= 0.0:
            out[i] = x[0]
        elif pos >= last:
            out[i] = x[last]
        else:
            lo = int(math.floor(pos))
            frac = pos - lo
            out[i] = x[lo] * (1.0 - frac) + x[lo + 1] * frac
    return out
