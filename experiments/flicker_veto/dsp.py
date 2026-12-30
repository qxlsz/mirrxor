"""Pure-stdlib DSP primitives matching MirrXor pulse/pulse.py and Rules V1-V4."""

from __future__ import annotations

import math
from itertools import accumulate
from operator import mul, sub
from typing import Dict, List, Optional, Sequence, Tuple

TWO_PI = 2.0 * math.pi
GRID_N = 600
GRID_FPS = 30.0
GRID: Tuple[float, ...] = tuple(i / GRID_FPS for i in range(GRID_N))
FFT_N = 1800  # 1 BPM bin spacing at 30 Hz (30 Hz / 1800 = 1/60 Hz = 1 BPM)
BPM_MIN = 42
BPM_MAX = 180
BPM_BINS: Tuple[int, ...] = tuple(range(BPM_MIN, BPM_MAX + 1))


def sinc(x: float) -> float:
    """Normalized sinc: sin(pi*x)/(pi*x), with sinc(0) = 1.0."""
    if abs(x) < 1e-12:
        return 1.0
    px = math.pi * x
    return math.sin(px) / px


def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def median(xs: Sequence[float]) -> float:
    if not xs:
        return 0.0
    s = sorted(xs)
    n = len(s)
    mid = n // 2
    if n % 2 == 1:
        return s[mid]
    return 0.5 * (s[mid - 1] + s[mid])


def percentile(xs: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile matching numpy.percentile (q in [0, 100])."""
    if not xs:
        return 0.0
    s = sorted(xs)
    n = len(s)
    if n == 1:
        return s[0]
    pos = (q / 100.0) * (n - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def std_pop(xs: Sequence[float]) -> float:
    n = len(xs)
    if n == 0:
        return 0.0
    m = sum(xs) / n
    var = sum((v - m) * (v - m) for v in xs) / n
    return math.sqrt(var)


def hanning(n: int) -> Tuple[float, ...]:
    """Exact match to numpy.hanning(n)."""
    if n <= 1:
        return (1.0,) * n
    scale = TWO_PI / (n - 1)
    return tuple(0.5 - 0.5 * math.cos(scale * i) for i in range(n))


def build_interp_table(
    grid: Sequence[float], times: Sequence[float]
) -> Optional[List[Tuple[int, int, float]]]:
    """Precompute (lo_idx, hi_idx, alpha), or None when times already match GRID exactly."""
    n = len(times)
    if n >= len(grid):
        # Fast exact-30 Hz check: if start, mid, and end match GRID to < 1e-9, check all.
        if (
            abs(times[0] - grid[0]) < 1e-9
            and abs(times[len(grid) - 1] - grid[-1]) < 1e-9
            and abs(times[len(grid) // 2] - grid[len(grid) // 2]) < 1e-9
            and all(abs(times[i] - grid[i]) < 1e-9 for i in range(0, len(grid), 10))
        ):
            return None
    if n == 0:
        return [(0, 0, 0.0)] * len(grid)
    if n == 1:
        return [(0, 0, 0.0)] * len(grid)
    out: List[Tuple[int, int, float]] = [None] * len(grid)  # type: ignore[list-item]
    j = 0
    t0 = times[0]
    t_last = times[n - 1]
    last_idx = n - 1
    for i, g in enumerate(grid):
        if g <= t0:
            out[i] = (0, 0, 0.0)
        elif g >= t_last:
            out[i] = (last_idx, last_idx, 0.0)
        else:
            while j + 1 < n and times[j + 1] < g:
                j += 1
            dt = times[j + 1] - times[j]
            if dt <= 0.0:
                out[i] = (j, j, 0.0)
            else:
                out[i] = (j, j + 1, (g - times[j]) / dt)
    return out


def apply_interp_table(
    table: Optional[Sequence[Tuple[int, int, float]]], values: Sequence[float]
) -> List[float]:
    if table is None:
        return list(values[:GRID_N])
    return [values[lo] + a * (values[hi] - values[lo]) for lo, hi, a in table]


def linear_interp(
    grid: Sequence[float], times: Sequence[float], values: Sequence[float]
) -> List[float]:
    """Monotonic two-pointer linear interpolation matching numpy.interp."""
    return apply_interp_table(build_interp_table(grid, times), values)


def reflect_pad(xs: Sequence[float], pad: int) -> List[float]:
    """Exact match to numpy.pad(xs, pad, mode='reflect')."""
    n = len(xs)
    if pad == 0 or n <= 1:
        return list(xs)
    left = [xs[i] for i in range(pad, 0, -1)]
    right = [xs[n - 2 - i] for i in range(pad)]
    return left + list(xs) + right


def reflect_boxcar(xs: Sequence[float], width: int) -> List[float]:
    """Odd-width boxcar smoother with reflect padding (matches pulse/pulse.py)."""
    pad = width // 2
    padded = reflect_pad(xs, pad)
    inv_w = 1.0 / width
    ps = [0.0] + list(accumulate(padded))
    return [d * inv_w for d in map(sub, ps[width:], ps[:-width])]


def running_mean_44(xs: Sequence[float]) -> List[float]:
    """Exact match to pulse/pulse.py 44-tap reflect-padded running mean."""
    padded = reflect_pad(xs, 22)
    inv_w = 1.0 / 44.0
    ps = [0.0] + list(accumulate(padded))
    return [d * inv_w for d in map(sub, ps[44:], ps[:-44])]


def pos_trace(r_seq: Sequence[float], g_seq: Sequence[float], b_seq: Sequence[float]) -> List[float]:
    """Exact O(N) prefix-sum implementation of pulse/pulse.py:pos() 48-sample overlap-add POS."""
    n = len(r_seq)
    win = 48
    if n < win:
        return [0.0] * n

    sqrt = math.sqrt
    pr = [0.0] + list(accumulate(r_seq))
    pg = [0.0] + list(accumulate(g_seq))
    pb = [0.0] + list(accumulate(b_seq))
    pr2 = [0.0] + list(accumulate(map(mul, r_seq, r_seq)))
    pg2 = [0.0] + list(accumulate(map(mul, g_seq, g_seq)))
    pb2 = [0.0] + list(accumulate(map(mul, b_seq, b_seq)))
    prg = [0.0] + list(accumulate(map(mul, r_seq, g_seq)))
    prb = [0.0] + list(accumulate(map(mul, r_seq, b_seq)))
    pgb = [0.0] + list(accumulate(map(mul, g_seq, b_seq)))

    inv_w = 1.0 / win
    n_chunks = n - win + 1
    cr = [0.0] * n_chunks
    cg = [0.0] * n_chunks
    cb = [0.0] * n_chunks
    c0 = [0.0] * n_chunks

    w_idx = 0
    for sr, sg, sb, sr2_s, sg2_s, sb2_s, srg_s, srb_s, sgb_s in zip(
        map(sub, pr[win:], pr),
        map(sub, pg[win:], pg),
        map(sub, pb[win:], pb),
        map(sub, pr2[win:], pr2),
        map(sub, pg2[win:], pg2),
        map(sub, pb2[win:], pb2),
        map(sub, prg[win:], prg),
        map(sub, prb[win:], prb),
        map(sub, pgb[win:], pgb),
    ):
        mr = sr * inv_w
        mg = sg * inv_w
        mb = sb * inv_w
        imr = 1.0 / mr if mr > 1.0 else 1.0
        img = 1.0 / mg if mg > 1.0 else 1.0
        imb = 1.0 / mb if mb > 1.0 else 1.0

        mrn = mr * imr
        mgn = mg * img
        mbn = mb * imb
        ms = mgn - mbn
        md = mgn + mbn - 2.0 * mrn

        sr2 = sr2_s * inv_w * imr * imr
        sg2 = sg2_s * inv_w * img * img
        sb2 = sb2_s * inv_w * imb * imb
        srg = srg_s * inv_w * imr * img
        srb = srb_s * inv_w * imr * imb
        sgb = sgb_s * inv_w * img * imb

        vs = (sg2 + sb2 - 2.0 * sgb) - ms * ms
        vd = (sg2 + sb2 + 4.0 * sr2 + 2.0 * sgb - 4.0 * srg - 4.0 * srb) - md * md
        std_s = sqrt(vs) if vs > 0.0 else 0.0
        std_d = sqrt(vd) if vd > 0.0 else 0.0
        alpha = std_s / std_d if std_d > 1e-9 else std_s * 1e9

        cr[w_idx] = -2.0 * alpha * imr
        cg[w_idx] = (1.0 + alpha) * img
        cb[w_idx] = (alpha - 1.0) * imb
        c0[w_idx] = -(ms + alpha * md)
        w_idx += 1

    pcr = [0.0] + list(accumulate(cr))
    pcg = [0.0] + list(accumulate(cg))
    pcb = [0.0] + list(accumulate(cb))
    pc0 = [0.0] + list(accumulate(c0))

    # Build exact prefix-sum diffs via C-level map(sub) across the 3 boundary regions.
    out_head = [
        (dr * rv + dg * gv + db * bv + d0) * inv_w
        for dr, dg, db, d0, rv, gv, bv in zip(
            pcr[1:win], pcg[1:win], pcb[1:win], pc0[1:win],
            r_seq[: win - 1], g_seq[: win - 1], b_seq[: win - 1],
        )
    ]
    out_mid = [
        (dr * rv + dg * gv + db * bv + d0) * inv_w
        for dr, dg, db, d0, rv, gv, bv in zip(
            map(sub, pcr[win : n_chunks + 1], pcr[: n_chunks - win + 1]),
            map(sub, pcg[win : n_chunks + 1], pcg[: n_chunks - win + 1]),
            map(sub, pcb[win : n_chunks + 1], pcb[: n_chunks - win + 1]),
            map(sub, pc0[win : n_chunks + 1], pc0[: n_chunks - win + 1]),
            r_seq[win - 1 : n_chunks], g_seq[win - 1 : n_chunks], b_seq[win - 1 : n_chunks],
        )
    ]
    end_cr, end_cg, end_cb, end_c0 = pcr[n_chunks], pcg[n_chunks], pcb[n_chunks], pc0[n_chunks]
    out_tail = [
        ((end_cr - lr) * rv + (end_cg - lg) * gv + (end_cb - lb) * bv + (end_c0 - l0)) * inv_w
        for lr, lg, lb, l0, rv, gv, bv in zip(
            pcr[n_chunks - 47 : n - 47], pcg[n_chunks - 47 : n - 47],
            pcb[n_chunks - 47 : n - 47], pc0[n_chunks - 47 : n - 47],
            r_seq[n_chunks:], g_seq[n_chunks:], b_seq[n_chunks:],
        )
    ]
    return out_head + out_mid + out_tail


def chrom_trace(r_seq: Sequence[float], g_seq: Sequence[float], b_seq: Sequence[float]) -> List[float]:
    """Exact match to pulse/pulse.py CHROM extraction (44-tap normalization)."""
    n = len(r_seq)
    mr = running_mean_44(r_seq)
    mg = running_mean_44(g_seq)
    mb = running_mean_44(b_seq)
    a_vals = [0.0] * n
    d_vals = [0.0] * n
    for i in range(n):
        rn = r_seq[i] / (mr[i] if mr[i] > 1.0 else 1.0) - 1.0
        gn = g_seq[i] / (mg[i] if mg[i] > 1.0 else 1.0) - 1.0
        bn = b_seq[i] / (mb[i] if mb[i] > 1.0 else 1.0) - 1.0
        a_vals[i] = 3.0 * rn - 2.0 * gn
        d_vals[i] = 1.5 * rn + gn - 1.5 * bn
    sa = std_pop(a_vals)
    sd = std_pop(d_vals)
    alpha = sa / (sd if sd > 1e-9 else 1e-9)
    return [a_vals[i] - alpha * d_vals[i] for i in range(n)]


def boxcar3x2_decimate3(xs: Sequence[float]) -> List[float]:
    """Two cascaded 3-tap boxcars [1,2,3,2,1]/9 + 3x decimation (30 Hz -> 10 Hz).

    Has an exact double-zero at 10.000 Hz (completely nulling 50/100 Hz aliases at 30 fps)
    and >40 dB attenuation at 10.9 Hz while passing [0.7, 3.0] Hz cleanly.
    """
    p = reflect_pad(xs, 2)
    inv9 = 1.0 / 9.0
    n3 = (len(xs) // 3) * 3
    return [
        (a + 2.0 * b + 3.0 * c + 2.0 * d + e) * inv9
        for a, b, c, d, e in zip(
            p[0:n3:3], p[1 : n3 + 1 : 3], p[2 : n3 + 2 : 3], p[3 : n3 + 3 : 3], p[4 : n3 + 4 : 3]
        )
    ]


class SpectralBasis:
    """Precomputed trigonometric tables for fast pure-stdlib 1D/Welch/2D DFTs."""

    def __init__(self, n_rows: int = 32) -> None:
        self.n_rows = n_rows
        self.hann600 = hanning(600)
        self.hann600_pow = sum(w * w for w in self.hann600)
        self.hann300 = hanning(300)
        self.hann200 = hanning(200)
        self.hann200_pow = sum(w * w for w in self.hann200)
        self.hann120 = hanning(120)
        self.hann_rows = hanning(n_rows)

        # 600-sample @ 30 Hz zero-padded to 1800 (1 BPM/bin): bins 6..21 and 30..210.
        self._c600: Dict[int, Tuple[float, ...]] = {}
        self._s600: Dict[int, Tuple[float, ...]] = {}
        needed_600 = list(range(6, 22)) + list(range(30, 211))
        for k in needed_600:
            w = TWO_PI * k / FFT_N
            self._c600[k] = tuple(math.cos(w * n) for n in range(600))
            self._s600[k] = tuple(math.sin(w * n) for n in range(600))

        # 300-sample half-window @ 30 Hz zero-padded to 1800: bins 42..180.
        self._c300_half: Dict[int, Tuple[float, ...]] = {}
        self._s300_half: Dict[int, Tuple[float, ...]] = {}
        for k in BPM_BINS:
            self._c300_half[k] = self._c600[k][:300]
            self._s300_half[k] = self._s600[k][:300]

        # 60-sample Welch segments @ 15 Hz (2x decimated, Nyquist 7.5 Hz > 6.0 Hz = 360 BPM)
        # zero-padded to 900 (exact 1 BPM/bin: 15 Hz / 900 = 1/60 Hz = 1 BPM).
        self.hann60 = hanning(60)
        self._c60: Dict[int, Tuple[float, ...]] = {}
        self._s60: Dict[int, Tuple[float, ...]] = {}
        for k in range(36, 366):
            w = TWO_PI * k / 900.0
            self._c60[k] = tuple(math.cos(w * n) for n in range(60))
            self._s60[k] = tuple(math.sin(w * n) for n in range(60))

        # 200-sample @ 10 Hz (decimated 3x) zero-padded to 600 (exact 1 BPM/bin!).
        # Covers NTSC beat bins 6..21 and outside-band/cardiac bins 30..210.
        self.rayleigh_bpms: Tuple[int, ...] = tuple(range(42, 181, 3))  # 47 bins, 0.05 Hz step
        self.outside_rayleigh_bpms: Tuple[int, ...] = tuple(range(30, 211, 3))  # 61 bins
        self.half_rayleigh_bpms: Tuple[int, ...] = tuple(range(42, 181, 6))  # 24 bins (0.10 Hz step)
        self.v3_bg_bpms: Tuple[int, ...] = tuple(range(42, 181, 9))  # 16 bins x 24 +/-f_y = 384 indep. 2D samples
        self._c200_dec: Dict[int, Tuple[float, ...]] = {}
        self._s200_dec: Dict[int, Tuple[float, ...]] = {}
        for k in list(range(6, 22)) + list(range(30, 211)):
            w = TWO_PI * k / 600.0
            self._c200_dec[k] = tuple(math.cos(w * n) for n in range(200))
            self._s200_dec[k] = tuple(math.sin(w * n) for n in range(200))
        self.hann100 = hanning(100)
        self._c100_half: Dict[int, Tuple[float, ...]] = {
            k: self._c200_dec[k][:100] for k in range(39, 184)
        }
        self._s100_half: Dict[int, Tuple[float, ...]] = {
            k: self._s200_dec[k][:100] for k in range(39, 184)
        }

        # Spatial DFT basis along n_rows for f_y in [0.5, 12.0] cycles/frame (step 0.5).
        self.fy_bins: Tuple[float, ...] = tuple(0.5 * m for m in range(1, 25))
        self._cy: List[Tuple[float, ...]] = []
        self._sy: List[Tuple[float, ...]] = []
        for fy in self.fy_bins:
            wy = TWO_PI * fy / n_rows
            self._cy.append(tuple(self.hann_rows[r] * math.cos(wy * r) for r in range(n_rows)))
            self._sy.append(tuple(self.hann_rows[r] * math.sin(wy * r) for r in range(n_rows)))

    def _windowed_centered(self, xs: Sequence[float], win: Sequence[float]) -> List[float]:
        m = sum(xs) / len(xs)
        return [(xs[i] - m) * win[i] for i in range(len(xs))]

    def dft600_complex(self, xs: Sequence[float], bins: Sequence[int]) -> Dict[int, complex]:
        w = self._windowed_centered(xs, self.hann600)
        c_tab = self._c600
        s_tab = self._s600
        out: Dict[int, complex] = {}
        for k in bins:
            re = sum(map(mul, w, c_tab[k]))
            im = -sum(map(mul, w, s_tab[k]))
            out[k] = complex(re, im)
        return out

    def power600(self, xs: Sequence[float], bins: Sequence[int]) -> Dict[int, float]:
        """Exact low-frequency power spectrum using anti-aliased 3x decimation to 10 Hz (200 samples)."""
        dec = boxcar3x2_decimate3(xs)
        w = self._windowed_centered(dec, self.hann200)
        c_tab = self._c200_dec
        s_tab = self._s200_dec
        out: Dict[int, float] = {}
        for k in bins:
            re = sum(map(mul, w, c_tab[k]))
            im = sum(map(mul, w, s_tab[k]))
            out[k] = re * re + im * im
        return out

    def peak_and_local_spectrum(
        self, xs: Sequence[float], check_outside: bool = False
    ) -> Tuple[int, int, float, float]:
        """Fast Rayleigh coarse-to-fine spectrum: returns (bpm, outside_peak, local_e, snr)."""
        dec = boxcar3x2_decimate3(xs)
        w = self._windowed_centered(dec, self.hann200)
        c_tab = self._c200_dec
        s_tab = self._s200_dec
        coarse_bins = self.outside_rayleigh_bpms if check_outside else self.rayleigh_bpms
        p_coarse: Dict[int, float] = {}
        for k in coarse_bins:
            re = sum(map(mul, w, c_tab[k]))
            im = sum(map(mul, w, s_tab[k]))
            p_coarse[k] = re * re + im * im

        # Coarse peak in [42..180] and [30..210].
        bpm_c = max(self.rayleigh_bpms, key=lambda k: p_coarse[k])
        out_c = max(coarse_bins, key=lambda k: p_coarse[k]) if check_outside else bpm_c

        # Refine +/- 4 BPM around bpm_c (and out_c if outside) at exact 1 BPM resolution.
        fine_set = set(range(max(42, bpm_c - 4), min(180, bpm_c + 4) + 1))
        if check_outside and out_c != bpm_c:
            fine_set.update(range(max(30, out_c - 3), min(210, out_c + 3) + 1))
        p_fine: Dict[int, float] = dict(p_coarse)
        for k in fine_set:
            if k not in p_fine:
                re = sum(map(mul, w, c_tab[k]))
                im = sum(map(mul, w, s_tab[k]))
                p_fine[k] = re * re + im * im

        bpm = max(range(max(42, bpm_c - 3), min(180, bpm_c + 3) + 1), key=lambda k: p_fine[k])
        outside_peak = (
            max(p_fine.keys(), key=lambda k: p_fine[k]) if check_outside else bpm
        )
        # Ensure +/- 3 BPM around refined bpm are all evaluated.
        lo = max(42, bpm - 3)
        hi = min(180, bpm + 3)
        for k in range(lo, hi + 1):
            if k not in p_fine:
                re = sum(map(mul, w, c_tab[k]))
                im = sum(map(mul, w, s_tab[k]))
                p_fine[k] = re * re + im * im

        # Parseval total power over [42..180] = 3.0 * sum over 3-BPM Rayleigh grid.
        total_1bpm = 3.0 * sum(p_coarse[k] for k in self.rayleigh_bpms)
        if total_1bpm < 1e-15:
            total_1bpm = 1e-15
        local_e = sum(p_fine[k] for k in range(lo, hi + 1)) / total_1bpm
        med_ray = median([p_coarse[k] for k in self.rayleigh_bpms])
        local_max = max(p_fine[k] for k in range(lo, hi + 1))
        snr = local_max / (med_ray if med_ray > 1e-18 else 1e-18)
        return bpm, outside_peak, local_e, snr

    def half_window_normalized_from_dec(
        self, dec_half: Sequence[float], bins: Sequence[int]
    ) -> Dict[int, float]:
        """Normalized 10 s half-window spectrum from pre-decimated 100-sample 10 Hz slice."""
        w = self._windowed_centered(dec_half, self.hann100)
        c_tab = self._c100_half
        s_tab = self._s100_half
        total_ray = 0.0
        p_ray: Dict[int, float] = {}
        for k in self.half_rayleigh_bpms:
            re = sum(map(mul, w, c_tab[k]))
            im = sum(map(mul, w, s_tab[k]))
            val = re * re + im * im
            p_ray[k] = val
            total_ray += val
        denom = 6.0 * total_ray
        if denom < 1e-15:
            denom = 1e-15
        inv = 1.0 / denom
        out: Dict[int, float] = {}
        for k in bins:
            if k in p_ray:
                out[k] = p_ray[k] * inv
            else:
                re = sum(map(mul, w, c_tab[k]))
                im = sum(map(mul, w, s_tab[k]))
                out[k] = (re * re + im * im) * inv
        return out

    def local_energy_and_snr_from_dec(
        self, dec: Sequence[float], target_bpm: int
    ) -> Tuple[float, float]:
        """Normalized local energy and peak-to-median SNR from pre-decimated 200-sample 10 Hz trace."""
        w = self._windowed_centered(dec, self.hann200)
        c_tab = self._c200_dec
        s_tab = self._s200_dec
        p_ray: Dict[int, float] = {}
        for k in self.rayleigh_bpms:
            re = sum(map(mul, w, c_tab[k]))
            im = sum(map(mul, w, s_tab[k]))
            p_ray[k] = re * re + im * im
        lo = max(42, target_bpm - 3)
        hi = min(180, target_bpm + 3)
        p_loc: Dict[int, float] = {}
        for k in range(lo, hi + 1):
            if k in p_ray:
                p_loc[k] = p_ray[k]
            else:
                re = sum(map(mul, w, c_tab[k]))
                im = sum(map(mul, w, s_tab[k]))
                p_loc[k] = re * re + im * im
        total_1bpm = 3.0 * sum(p_ray.values())
        if total_1bpm < 1e-15:
            total_1bpm = 1e-15
        local_e = sum(p_loc.values()) / total_1bpm
        med_ray = median(list(p_ray.values()))
        snr = max(p_loc.values()) / (med_ray if med_ray > 1e-18 else 1e-18)
        return local_e, snr

    def local_energy_and_snr_at(self, xs: Sequence[float], target_bpm: int) -> Tuple[float, float]:
        """Fast normalized local energy and peak-to-median SNR at target_bpm +/- 3 BPM."""
        return self.local_energy_and_snr_from_dec(boxcar3x2_decimate3(xs), target_bpm)

    def half_window_normalized_at(self, xs_half: Sequence[float], bins: Sequence[int]) -> Dict[int, float]:
        """Fast normalized 10 s half-window spectrum at target bins using 3x decimation."""
        return self.half_window_normalized_from_dec(boxcar3x2_decimate3(xs_half), bins)

    def spectrum600(
        self, xs: Sequence[float], bins: Sequence[int] = BPM_BINS
    ) -> Dict[int, float]:
        p = self.power600(xs, bins)
        denom = sum(p[k] for k in BPM_BINS if k in p)
        if denom < 1e-15:
            denom = 1e-15
        inv = 1.0 / denom
        return {k: v * inv for k, v in p.items()}

    def spectrum300_half(self, xs: Sequence[float]) -> Dict[int, float]:
        w = self._windowed_centered(xs, self.hann300)
        c_tab = self._c300_half
        s_tab = self._s300_half
        p: Dict[int, float] = {}
        total = 0.0
        for k in BPM_BINS:
            re = sum(map(mul, w, c_tab[k]))
            im = sum(map(mul, w, s_tab[k]))
            val = re * re + im * im
            p[k] = val
            total += val
        inv = 1.0 / (total if total > 1e-15 else 1e-15)
        return {k: v * inv for k, v in p.items()}

    def _decimate2_fast(self, xs: Sequence[float]) -> List[float]:
        """3-tap [1,2,1]/4 anti-alias filter + 2x decimation (30 Hz -> 15 Hz, 300 samples)."""
        n = len(xs)
        out_n = n // 2
        out = [0.0] * out_n
        out[0] = 0.5 * xs[0] + 0.5 * xs[1]
        for j in range(1, out_n):
            i = 2 * j
            out[j] = 0.25 * xs[i - 1] + 0.5 * xs[i] + 0.25 * xs[i + 1]
        return out

    def welch_segment_dfts(
        self, u: Sequence[float], bins: Sequence[int]
    ) -> Tuple[Dict[int, List[float]], Dict[int, List[float]], Dict[int, float]]:
        """Precompute 9-segment 4.0 s Welch DFTs (50% overlap, K_eff=8.2) for reuse."""
        ud = self._decimate2_fast(u)  # 300 samples @ 15 Hz -> 60 samples per 4 s segment
        hann = self.hann60
        c_tab = self._c60
        s_tab = self._s60
        re_segs: Dict[int, List[float]] = {k: [] for k in bins}
        im_segs: Dict[int, List[float]] = {k: [] for k in bins}
        puu: Dict[int, float] = {k: 0.0 for k in bins}
        for start in range(0, 300 - 60 + 1, 30):  # 9 segments: 0, 30, ..., 240
            us = ud[start : start + 60]
            mu = sum(us) / 60.0
            wu = [(us[i] - mu) * hann[i] for i in range(60)]
            for k in bins:
                ure = sum(map(mul, wu, c_tab[k]))
                uim = -sum(map(mul, wu, s_tab[k]))
                re_segs[k].append(ure)
                im_segs[k].append(uim)
                puu[k] += ure * ure + uim * uim
        return re_segs, im_segs, puu

    def welch_msc_from_dfts(
        self,
        u_dft: Tuple[Dict[int, List[float]], Dict[int, List[float]], Dict[int, float]],
        v_dft: Tuple[Dict[int, List[float]], Dict[int, List[float]], Dict[int, float]],
        bins: Sequence[int],
    ) -> Dict[int, float]:
        ur, ui, puu = u_dft
        vr, vi, pvv = v_dft
        out: Dict[int, float] = {}
        for k in bins:
            denom = puu[k] * pvv[k]
            if denom <= 1e-24:
                out[k] = 0.0
            else:
                uk_r, uk_i = ur[k], ui[k]
                vk_r, vk_i = vr[k], vi[k]
                p_re = sum(map(mul, uk_r, vk_r)) + sum(map(mul, uk_i, vk_i))
                p_im = sum(map(mul, uk_i, vk_r)) - sum(map(mul, uk_r, vk_i))
                val = (p_re * p_re + p_im * p_im) / denom
                out[k] = 1.0 if val > 1.0 else val
        return out

    def welch_msc(
        self, u: Sequence[float], v: Sequence[float], bins: Sequence[int]
    ) -> Dict[int, float]:
        """Welch Magnitude-Squared Coherence: 4.0 s Hanning segments, 50% overlap (M=9, K_eff=8.2)."""
        return self.welch_msc_from_dfts(
            self.welch_segment_dfts(u, bins),
            self.welch_segment_dfts(v, bins),
            bins,
        )

    def inband_rms_ratio(self, xs: Sequence[float]) -> float:
        """Fractional AC/DC RMS of xs strictly within [0.70, 3.00] Hz (42..180 BPM)."""
        dc = abs(sum(xs) / len(xs))
        if dc < 1e-9:
            return 0.0
        dec = boxcar3x2_decimate3(xs)
        w = self._windowed_centered(dec, self.hann200)
        c_tab = self._c200_dec
        s_tab = self._s200_dec
        band_energy = 0.0
        for k in self.rayleigh_bpms:
            re = sum(map(mul, w, c_tab[k]))
            im = sum(map(mul, w, s_tab[k]))
            band_energy += re * re + im * im
        var_inband = (2.0 * band_energy) / (200.0 * self.hann200_pow)
        return math.sqrt(var_inband) / dc

    def rs_banding_2d_metrics(
        self, row_series: Sequence[Sequence[float]], target_bpm: int
    ) -> Tuple[float, float]:
        """Rule V3 2D spatiotemporal traveling-wave detector over |f_y| in [0.5, 12.0].

        Returns (peak_to_median_ratio, inband_row_rms_ratio).
        """
        n_rows = len(row_series)
        assert n_rows == self.n_rows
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
        # 16 temporal bins (9 BPM step) x 24 orthogonal +/-f_y spatial bins = 384 independent 2D background samples.
        bg_temp_bins = self.v3_bg_bpms
        all_bins = sorted(set(bg_temp_bins) | set(target_bins))
        bg_set = set(bg_temp_bins)
        target_set = set(target_bins)

        sum_ = sum
        map_ = map
        mul_ = mul
        a_mat: Dict[int, List[float]] = {k: [0.0] * n_rows for k in all_bins}
        b_mat: Dict[int, List[float]] = {k: [0.0] * n_rows for k in all_bins}
        inband_row_energy = 0.0
        for r in range(n_rows):
            wr = dec_rows[r]
            for k in all_bins:
                re = sum_(map_(mul_, wr, c_dec[k]))
                im = -sum_(map_(mul_, wr, s_dec[k]))
                a_mat[k][r] = re
                b_mat[k][r] = im
                if k in bg_set:
                    inband_row_energy += re * re + im * im

        if dc_mean > 1e-9:
            # 9-BPM grid covers every 3rd Rayleigh bin -> multiply energy by 3.0 by Parseval.
            var_inband = (6.0 * inband_row_energy) / (n_rows * 200.0 * self.hann200_pow)
            inband_rms_ratio = math.sqrt(var_inband) / dc_mean
        else:
            inband_rms_ratio = 0.0

        cy_list = self._cy
        sy_list = self._sy
        bg_powers: List[float] = []
        peak_power = 0.0
        for k in all_bins:
            ar = a_mat[k]
            br = b_mat[k]
            is_bg = k in bg_set
            is_tgt = k in target_set
            # For background median use the 12 orthogonal integer spatial freqs (indices 1,3,...,23 -> 24 +/-f_y bins x 24 temporal = 576 independent samples).
            # For target peak use all 24 half-integer spatial freqs (0.5..12.0 cycles/frame).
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

        med_power = median(bg_powers)
        if med_power <= 1e-24:
            return 0.0, inband_rms_ratio
        return peak_power / med_power, inband_rms_ratio
