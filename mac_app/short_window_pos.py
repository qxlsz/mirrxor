"""Pure-stdlib 10 s early POS reading, brief-disturbance masking & seat-swap guard.

Implements the preregistered A10C policy verified in
``origin/qxlsz/sprint-short-window-pos`` (``25bc13c``) strictly for the local
experimental POS path (never the trained 20 s ``PulseDecoder`` ranker).

Safety invariants:
- Pure Python standard library only (no OpenCV, NumPy, PySide6, OS, network, or
  file I/O).
- Additive policy: a clean 20 s window always defers to the shipped 20 s gate;
  every early (10–19 s) or disturbance-masked estimate must pass the strict gate
  (signal share >= 0.50 for < 20 s and >= 0.35 for masked 20 s, half-rate harmonic
  power <= 0.5 * local, equal-clean-support halves agreement within 100/T BPM, and
  >= 2/3 regions agreeing within 100/T BPM) with no retry on shorter windows.
- Masking never runs without the 5 s post-disturbance seat-swap confirmation rule.
- Lost faces are NEVER bridged. Any ``PrimaryFaceLock`` ``identity_epoch`` bump
  immediately resets buffer, mask, and confirmation state so seat swaps never
  carry over the previous person's BPM.
- Early (10–19 s) and masked estimates are explicitly tagged ``early`` / ``masked``
  / ``provisional`` so UI, session quality, Watch pairing, and calibration buffers
  label them clearly and exclude them from calibration / Personalize.
"""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from itertools import accumulate
import math
from operator import mul
from statistics import median
from typing import Any, Mapping, Sequence

try:
    from math import sumprod as _dot  # Python 3.12+
except ImportError:  # pragma: no cover - Python <3.12 fallback
    def _dot(a: Sequence[float], b: Sequence[float]) -> float:
        return sum(map(mul, a, b))


# Locked A10C constants from 25bc13c (experiments/short_window/{estimator,policies,thresholds.json}).
FULL_WINDOW_SECONDS: int = 20
MIN_EARLY_SECONDS: int = 10
LADDER: tuple[int, ...] = (20, 16, 12, 10)
RATE: int = 10  # 10 Hz POS evaluation rate.
FINE_RATE: int = 30  # 30 Hz resampling grid.
BLOCK: int = 16  # 1.6 s POS block at 10 Hz.
LOW: int = 42
HIGH: int = 180
BPM_AXIS: tuple[int, ...] = tuple(range(LOW, HIGH + 1))
CONFIRM_SECONDS: int = 5
OUTLIER_FACTOR: float = 2.5
STRICT_SHARE: Mapping[int, float] = {20: 0.35, 16: 0.50, 12: 0.50, 10: 0.50}
MAX_LOST_FRACTION: float = 0.40
MAX_HOLE_SECONDS: float = 4.0
MAX_FRAME_GAP_SECONDS: float = 0.55
EXTRA: int = 12  # Frequency bins below 30 BPM for half-rate harmonic check.

# Dual-scale AWB / exposure step thresholds aligned with macpulse/features.py:detect_awb_step.
STEPS: tuple[tuple[int, tuple[float, float, float, float]], ...] = (
    (6, (0.022, 0.022, 0.035, 0.035)),
    (10, (0.020, 0.020, 0.032, 0.030)),
)
W_EDGE: int = 3
EDGE_LIMITS: tuple[float, float, float] = (0.040, 0.040, 0.065)
Z_3ROI: float = 3.8
Z_2ROI: float = 4.6
MAD_TO_STD_DIFF: float = 0.6744897501960817 * math.sqrt(2.0)

# Raw color guards aligned with macpulse/features.py (BASE_GATES & resample).
CHROMA_FLOOR_MIN: float = 0.005
COLOR_JUMP_P95_MAX: float = 3.0

# UI labels.
EARLY_PROVISIONAL_LABEL: str = "Early · provisional"
BRIDGED_PROVISIONAL_LABEL: str = "Bridged · provisional"

# Decoder statuses that invalidate or suspend any active early/masked reading.
_INVALIDATION_STATUSES: frozenset[str] = frozenset(
    {
        "gap",
        "face",
        "multiple_faces",
        "cut",
        "motion",
        "frozen",
        "stale",
        "compression_or_low_resolution",
    }
)


def _is_finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class _Bins:
    """Frequency grid for windows of ``seconds``: 3 points per 60/seconds BPM from 30 to 210."""

    _cache: dict[int, "_Bins"] = {}

    def __new__(cls, seconds: int) -> "_Bins":
        inst = cls._cache.get(seconds)
        if inst is None:
            inst = cls._cache[seconds] = super().__new__(cls)
            inst.seconds = seconds
            inst.size = seconds * RATE
            inst.step = 20.0 / seconds
            inst.count = 9 * seconds + 1
            half = inst.size // 2
            inst.cos = []
            inst.sin = []
            for j in range(-EXTRA, inst.count):
                w = 2.0 * math.pi * (30.0 + j * inst.step) / 60.0 / RATE
                inst.cos.append([math.cos(w * (m + 0.5)) for m in range(half)])
                inst.sin.append([math.sin(w * (m + 0.5)) for m in range(half)])
            inst.first = math.ceil((LOW - 30.0) / inst.step - 1e-9)
            inst.last = math.floor((HIGH - 30.0) / inst.step + 1e-9)
            inst.rows = {}
        return inst

    def coarse(self, n: int, wide: bool = False) -> tuple[range, list[list[float]], list[list[float]]]:
        step = max(1, 2 * self.size // max(1, n))
        key = (step, wide)
        cached = self.rows.get(key)
        if cached is None:
            j = (
                range(0, self.count, step)
                if wide
                else range(self.first + self.first % 2, self.last + 1, step)
            )
            cached = self.rows[key] = (
                j,
                [self.cos[i + EXTRA] for i in j],
                [self.sin[i + EXTRA] for i in j],
            )
        return cached

    def bpm(self, j: float) -> float:
        return 30.0 + j * self.step

    def at(self, folded: tuple[list[float], list[float]], j: int) -> tuple[float, float]:
        return _dot(folded[0], self.cos[j + EXTRA]), _dot(folded[1], self.sin[j + EXTRA])

    def power(self, folded: tuple[list[float], list[float]], j: int) -> float:
        a, b = self.at(folded, j)
        return a * a + b * b


_HANN_CACHE: dict[int, list[float]] = {}


def _hann(n: int) -> list[float]:
    cached = _HANN_CACHE.get(n)
    if cached is None:
        if n <= 1:
            cached = [1.0] * max(0, n)
        else:
            cached = [0.5 - 0.5 * math.cos(2.0 * math.pi * i / (n - 1)) for i in range(n)]
        _HANN_CACHE[n] = cached
    return cached


def _fold(wave: Sequence[float], size: int, start: int = 0) -> tuple[list[float], list[float]]:
    """Hann-taper ``wave``, place at ``start`` in a window of ``size``, and fold around centre."""
    n = len(wave)
    if n <= 0:
        half = size // 2
        return [0.0] * half, [0.0] * half
    mean = sum(wave) / n
    x = [(v - mean) * h for v, h in zip(wave, _hann(n))]
    if n < size:
        x = [0.0] * start + x + [0.0] * (size - start - n)
    half = size // 2
    right, left = x[half:], x[half - 1 :: -1]
    return [a + b for a, b in zip(right, left)], [a - b for a, b in zip(right, left)]


def _refine(low: float, mid: float, high: float) -> float:
    """Sub-bin peak offset via log-power parabola."""
    if min(low, mid, high) <= 0.0:
        return 0.0
    a, b, c = math.log(low), math.log(mid), math.log(high)
    bend = a - 2.0 * b + c
    return max(-0.5, min(0.5, 0.5 * (a - c) / bend)) if bend < 0.0 else 0.0


def _powers(
    folded: tuple[list[float], list[float]],
    rows: tuple[range, list[list[float]], list[list[float]]],
) -> list[float]:
    a, b = folded
    return [_dot(a, c) ** 2 + _dot(b, s) ** 2 for c, s in zip(rows[1], rows[2])]


def _band_peak(bins: _Bins, folded: tuple[list[float], list[float]], n: int) -> tuple[float, float]:
    """Peak BPM in [42, 180] and band power sum for a stretch of ``n`` 10 Hz samples."""
    rows = bins.coarse(n)
    p, points = _powers(folded, rows), rows[0]
    i = max(range(len(p)), key=p.__getitem__)
    shift = _refine(p[i - 1], p[i], p[i + 1]) if 0 < i < len(p) - 1 else 0.0
    return bins.bpm(points[i] + points.step * shift), points.step * sum(p)


def _block_weights(
    r: Sequence[float], g: Sequence[float], b: Sequence[float]
) -> tuple[list[float], list[float], list[float], list[float], list[float]]:
    """Per-1.6 s POS block weights, POS output spread, and green brightness spread."""
    n_samples = len(r)
    base = [sum(x) / n_samples for x in (r, g, b)]
    r0 = [v - base[0] for v in r]
    g0 = [v - base[1] for v in g]
    b0 = [v - base[2] for v in b]
    sums = [
        list(accumulate(x, initial=0.0))
        for x in (
            r0,
            g0,
            b0,
            map(mul, r0, r0),
            map(mul, g0, g0),
            map(mul, b0, b0),
            map(mul, r0, g0),
            map(mul, r0, b0),
            map(mul, g0, b0),
        )
    ]
    n = BLOCK
    means = [[(hi - lo) / n for lo, hi in zip(s, s[n:])] for s in sums]
    wr: list[float] = []
    wg: list[float] = []
    wb: list[float] = []
    spread: list[float] = []
    light: list[float] = []
    for mr, mg, mb, rr, gg, bb, rg, rb, gb in zip(*means):
        kr = 1.0 / max(1.0, base[0] + mr)
        kg = 1.0 / max(1.0, base[1] + mg)
        kb = 1.0 / max(1.0, base[2] + mb)
        rr = (rr - mr * mr) * kr * kr
        gg = (gg - mg * mg) * kg * kg
        bb = (bb - mb * mb) * kb * kb
        rg = (rg - mr * mg) * kr * kg
        rb = (rb - mr * mb) * kr * kb
        gb = (gb - mg * mb) * kg * kb
        light.append(math.sqrt(max(0.0, gg)))
        s2 = max(0.0, gg + bb - 2.0 * gb)
        d2 = max(0.0, gg + bb + 4.0 * rr + 2.0 * gb - 4.0 * rg - 4.0 * rb)
        a = math.sqrt(s2) / max(math.sqrt(d2), 1e-9)
        wr.append(-2.0 * a * kr)
        wg.append((1.0 + a) * kg)
        wb.append((a - 1.0) * kb)
        spread.append(math.sqrt(max(0.0, s2 + 2.0 * a * (gg - bb - 2.0 * rg + 2.0 * rb) + a * a * d2)))
    return wr, wg, wb, spread, light


def _overlap(
    colors: Sequence[Sequence[float]],
    weights: Sequence[Sequence[float]],
    blocks: Sequence[int],
) -> list[float]:
    """Overlap-add POS over ``len(blocks) + BLOCK - 1`` samples keeping time axis fixed."""
    n = len(blocks) + BLOCK - 1
    out = [0.0] * n
    for x, w in zip(colors, weights):
        total = list(accumulate(map(mul, w, blocks), initial=0.0))
        total = [0.0] * (BLOCK - 1) + total + [total[-1]] * (BLOCK - 1)
        out = [o + v * (b - a) for o, v, a, b in zip(out, x, total, total[BLOCK:])]
    return [v / BLOCK for v in out]


def cover_counts(keep: Sequence[int]) -> list[int]:
    """How many kept 1.6 s blocks cover each 10 Hz sample."""
    total = [0] * (BLOCK - 1) + list(accumulate(keep, initial=0))
    total += [total[-1]] * (BLOCK - 1)
    return [b - a for a, b in zip(total, total[BLOCK:])]


def is_admissible(keep: Sequence[int], least: int = MIN_EARLY_SECONDS) -> float | None:
    """Return lost seconds if a masked window is admissible under A10C, else ``None``."""
    if not keep:
        return None
    n = len(keep) + BLOCK - 1
    cover = cover_counts(keep)
    lost = (len(keep) - sum(keep)) / len(keep) * (n / RATE)
    if (
        (n / RATE) - lost < least - 1e-9
        or lost > MAX_LOST_FRACTION * (n / RATE)
        or not any(cover[-BLOCK:])
    ):
        return None
    run = worst = 0
    for c in cover:
        run = 0 if c else run + 1
        if run > worst:
            worst = run
    return None if worst > int(MAX_HOLE_SECONDS * RATE) else lost


def _percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile (matching numpy.percentile default)."""
    if not values:
        return 0.0
    s = sorted(values)
    n = len(s)
    if n == 1:
        return s[0]
    pos = (q / 100.0) * (n - 1)
    lo = int(math.floor(pos))
    hi = min(n - 1, lo + 1)
    frac = pos - lo
    return s[lo] + frac * (s[hi] - s[lo])


def _mad_sigma(series: Sequence[float]) -> float:
    n = len(series)
    if n < 2:
        return 1e-4
    widest = 1e-4
    for lag in (1, 2):
        if n <= lag:
            continue
        diffs = [series[i + lag] - series[i] for i in range(n - lag)]
        med = median(diffs)
        mad = median([abs(v - med) for v in diffs])
        widest = max(widest, mad / MAD_TO_STD_DIFF)
    return widest


def _ramp_cancelled_series(center: Sequence[float], w: int) -> list[float]:
    m_len = len(center)
    if m_len <= w:
        return list(center)
    out = [0.0] * m_len
    for i, c in enumerate(center):
        if i < w:
            flank = center[i + w]
        elif i >= m_len - w:
            flank = center[i - w]
        else:
            flank = 0.5 * (center[i - w] + center[i + w])
        if c > 0.0:
            ramp = max(0.0, flank)
            out[i] = max(0.0, c - ramp)
        elif c < 0.0:
            ramp = max(0.0, -flank)
            out[i] = -max(0.0, -c - ramp)
        else:
            out[i] = 0.0
    return out


def find_awb_steps_30hz(fine_9ch: Sequence[Sequence[float]]) -> list[int]:
    """Locate 30 Hz AWB/exposure step indices using dual-scale coherent log-ratio gating.

    Matches ``macpulse/features.py:detect_awb_step`` (``W = 6, 10`` with symmetric
    flanking ramp cancellation plus outer edge-margin ``W_EDGE = 3``, VFR-safe
    lag-1/lag-2 MAD noise gating, and 3-of-3 / 2-of-3 sign-coherent quorum) while
    returning the exact fine sample indices where steps occur so masking can drop
    only straddling 1.6 s blocks.
    """
    if len(fine_9ch) != 9:
        return []
    n_fine = len(fine_9ch[0])
    if n_fine < 2 * W_EDGE:
        return []

    logs = [[math.log(max(1.0, v)) for v in ch] for ch in fine_9ch]
    axes: list[list[list[float]]] = [[[], [], []] for _ in range(4)]
    for r in range(3):
        red, green, blue = logs[3 * r], logs[3 * r + 1], logs[3 * r + 2]
        axes[0][r] = [a - b for a, b in zip(red, green)]  # ln(R/G)
        axes[1][r] = [a - b for a, b in zip(blue, green)]  # ln(B/G)
        axes[2][r] = [a - b for a, b in zip(red, blue)]  # ln(R/B)
        axes[3][r] = green  # ln(G)

    sigmas = [[_mad_sigma(axes[k][r]) for r in range(3)] for k in range(4)]
    totals = [[list(accumulate(axes[k][r], initial=0.0)) for r in range(3)] for k in range(4)]
    step_indices: set[int] = set()

    # Dual-scale interior + ramp-cancelled checks (W = 6, W = 10).
    for w, limits in STEPS:
        if n_fine < 2 * w:
            continue
        inv_w = 1.0 / float(w)
        scale = math.sqrt(2.0 / float(w))
        for k in range(4):
            adj_rois = []
            for r in range(3):
                cs = totals[k][r]
                m = [(cs[i + w] - cs[i]) * inv_w for i in range(n_fine - w + 1)]
                center = [m[i + w] - m[i] for i in range(len(m) - w)]
                adj_rois.append(_ramp_cancelled_series(center, w))
            thr3 = [max(limits[k], Z_3ROI * sigmas[k][r] * scale) for r in range(3)]
            thr2 = [max(limits[k], Z_2ROI * sigmas[k][r] * scale) for r in range(3)]
            for i, (a, b, c) in enumerate(zip(adj_rois[0], adj_rois[1], adj_rois[2])):
                if (
                    (a > thr3[0] and b > thr3[1] and c > thr3[2])
                    or (a < -thr3[0] and b < -thr3[1] and c < -thr3[2])
                    or ((a > thr2[0]) + (b > thr2[1]) + (c > thr2[2]) >= 2)
                    or ((a < -thr2[0]) + (b < -thr2[1]) + (c < -thr2[2]) >= 2)
                ):
                    step_indices.add(i + w)

    # Outer edge-margin check (W_EDGE = 3 on chromaticity ratios ln(R/G), ln(B/G), ln(R/B)).
    w_min = STEPS[0][0]
    left_edge = range(W_EDGE, min(w_min + 1, n_fine - W_EDGE + 1))
    right_edge = range(max(W_EDGE, n_fine - w_min), n_fine - W_EDGE + 1)
    edge_positions = sorted(set(left_edge) | set(right_edge))
    if edge_positions:
        inv_e = 1.0 / float(W_EDGE)
        scale_e = math.sqrt(2.0 / float(W_EDGE))
        for k in range(3):
            thr3 = [max(EDGE_LIMITS[k], Z_3ROI * sigmas[k][r] * scale_e) for r in range(3)]
            thr2 = [max(EDGE_LIMITS[k], Z_2ROI * sigmas[k][r] * scale_e) for r in range(3)]
            m_e = [
                [(totals[k][r][i + W_EDGE] - totals[k][r][i]) * inv_e for i in range(n_fine - W_EDGE + 1)]
                for r in range(3)
            ]
            for e in edge_positions:
                a = m_e[0][e] - m_e[0][e - W_EDGE]
                b = m_e[1][e] - m_e[1][e - W_EDGE]
                c = m_e[2][e] - m_e[2][e - W_EDGE]
                if (
                    (a > thr3[0] and b > thr3[1] and c > thr3[2])
                    or (a < -thr3[0] and b < -thr3[1] and c < -thr3[2])
                    or ((a > thr2[0]) + (b > thr2[1]) + (c > thr2[2]) >= 2)
                    or ((a < -thr2[0]) + (b < -thr2[1]) + (c < -thr2[2]) >= 2)
                ):
                    step_indices.add(e)

    return sorted(step_indices)


def _resample_window_30hz(
    times: Sequence[float],
    colors_9ch: Sequence[Sequence[float]],
    seconds: int,
) -> list[list[float]] | None:
    """Linearly resample relative times in ``[0, seconds]`` onto 30 Hz (``30 * seconds``)."""
    n_in = len(times)
    if n_in < 15 * seconds:
        return None
    if len(colors_9ch) != 9:
        return None
    prev_t = 0.0
    for idx, t in enumerate(times):
        if not _is_finite(t):
            return None
        if idx > 0 and t < prev_t:
            return None
        if t - prev_t > MAX_FRAME_GAP_SECONDS + 1e-9:
            return None
        prev_t = t
    if float(seconds) - prev_t > MAX_FRAME_GAP_SECONDS + 1e-9:
        return None
    for ch in colors_9ch:
        if len(ch) != n_in:
            return None
        for v in ch:
            if not _is_finite(v):
                return None

    n_fine = seconds * FINE_RATE
    spots: list[tuple[int, int, float]] = []
    j = 0
    for i in range(n_fine):
        tg = i / float(FINE_RATE)
        if tg <= times[0]:
            spots.append((0, 0, 0.0))
            continue
        if tg >= times[-1]:
            spots.append((n_in - 1, n_in - 1, 0.0))
            continue
        while j + 1 < n_in and times[j + 1] < tg:
            j += 1
        t0, t1 = times[j], times[j + 1]
        if t1 <= t0:
            spots.append((j, j, 0.0))
        else:
            spots.append((j, j + 1, (tg - t0) / (t1 - t0)))

    return [
        [ch[i0] + w * (ch[i1] - ch[i0]) for i0, i1, w in spots]
        for ch in colors_9ch
    ]


def _raw_stretch_checks(
    fine_9ch: Sequence[Sequence[float]],
    keep: Sequence[int],
) -> tuple[float, float, float, float]:
    """Compute (slow, common, chroma_floor, color_jump_p95) strictly over clean stretches."""
    parts: list[tuple[int, int]] = []
    start: int | None = None
    for i, k in enumerate(list(keep) + [0]):
        if k and start is None:
            start = i
        elif not k and start is not None:
            parts.append((3 * start, 3 * (i + BLOCK - 1)))
            start = None
    if not parts:
        return 0.0, 0.0, 0.0, float("inf")

    slow = 0.0
    common = 0.0
    for c in range(3):
        reg0, reg1, reg2 = fine_9ch[c], fine_9ch[c + 3], fine_9ch[c + 6]
        energy = 0.0
        shifted = [0.0, 0.0, 0.0]
        spread = 0.0
        for lo, hi in parts:
            n = hi - lo
            if n < 4:
                continue
            y_seg = [(reg0[i] + reg1[i] + reg2[i]) / 3.0 for i in range(lo, hi)]
            m = sum(y_seg) / n
            yc = [v - m for v in y_seg]
            e = _dot(yc, yc)
            energy += e
            for k_lag in (1, 2, 3):
                shifted[k_lag - 1] += _dot(yc[:-k_lag], yc[k_lag:])
            r_means = [
                sum(reg0[lo:hi]) / n,
                sum(reg1[lo:hi]) / n,
                sum(reg2[lo:hi]) / n,
            ]
            for idx_r, (reg, rm) in enumerate(((reg0, r_means[0]), (reg1, r_means[1]), (reg2, r_means[2]))):
                spread += sum((reg[i] - rm) ** 2 for i in range(lo, hi))
        slow = max(slow, max(abs(v) for v in shifted) / max(energy, 1e-10))
        common = max(common, 3.0 * energy / max(spread, 1e-12))

    # Chroma floor (p10 of mean(|dG - dR|) across ROIs) & smoothed pooled color_jump (p95).
    chroma_diffs: list[float] = []
    jump_diffs: list[float] = []
    for lo, hi in parts:
        if hi - lo < 2:
            continue
        for t in range(lo + 1, hi):
            acc = 0.0
            for r in range(3):
                dr = fine_9ch[3 * r][t] - fine_9ch[3 * r][t - 1]
                dg = fine_9ch[3 * r + 1][t] - fine_9ch[3 * r + 1][t - 1]
                acc += abs(dg - dr)
            chroma_diffs.append(acc / 3.0)
        # 7-sample reflect-padded box filter on pooled R, G, B (matching features.py:resample).
        seg_len = hi - lo
        if seg_len >= 4:
            for c in range(3):
                pooled_c = [(fine_9ch[c][t] + fine_9ch[c + 3][t] + fine_9ch[c + 6][t]) / 3.0 for t in range(lo, hi)]
                pad_l = [pooled_c[min(seg_len - 1, 3 - k)] for k in range(3)]
                pad_r = [pooled_c[max(0, seg_len - 2 - k)] for k in range(3)]
                padded = pad_l + pooled_c + pad_r
                cs = list(accumulate(padded, initial=0.0))
                smooth = [(cs[i + 7] - cs[i]) / 7.0 for i in range(seg_len)]
                for i in range(1, seg_len):
                    jump_diffs.append(abs(smooth[i] - smooth[i - 1]))

    chroma_floor = _percentile(chroma_diffs, 10.0) if chroma_diffs else 0.0
    color_jump_p95 = _percentile(jump_diffs, 95.0) if jump_diffs else 0.0
    return slow, common, chroma_floor, color_jump_p95


def _confirm_post_disturbance(
    bins: _Bins,
    waves: Sequence[Sequence[float]],
    keep: Sequence[int],
    rate: float,
) -> bool:
    """Seat-swap confirmation rule (A10C / G11).

    After a masked disturbance, require at least ``CONFIRM_SECONDS`` (5 s) of
    uninterrupted clean tail after the last dropped block, and require that tail
    ALONE to show the same pulse rate:
    - Pooled peak within ``max(5, 50 / seconds)`` BPM of ``rate``
    - Pooled signal share within ``± ceil(60 / seconds / bins.step)`` >= 0.35
    - At least 2 of 3 regions peaking within ``max(5, 50 / seconds)`` BPM
    """
    if not keep or not keep[-1]:
        return False
    since = len(keep) - list(keep)[::-1].index(0) if 0 in keep else 0
    seconds = (bins.size - since) / float(RATE)
    if seconds < CONFIRM_SECONDS - 1e-9:
        return False
    slack = max(5.0, 50.0 / seconds)
    votes = 0
    for i, wave in enumerate(waves):
        tail = wave[since:]
        if len(tail) < 2:
            return False
        folded = _fold(tail, bins.size, since)
        peak, band = _band_peak(bins, folded, len(tail))
        near = abs(peak - rate) <= slack
        if i == 0:
            k = round((peak - 30.0) / bins.step)
            reach = math.ceil(60.0 / seconds / bins.step)
            lo = max(k - reach, -EXTRA)
            hi = min(k + reach, bins.count - 1)
            share = sum(bins.power(folded, j) for j in range(lo, hi + 1))
            if not near or share < STRICT_SHARE[bins.seconds] * band:
                return False
        else:
            votes += int(near)
    return votes >= 2


def _scores_139(bins: _Bins, whole: tuple[list[float], list[float]]) -> list[float]:
    """Normalized 139-bin spectrum over integer BPM 42..180 for UI chart display."""
    grid_p = [bins.power(whole, j) for j in range(bins.first, bins.last + 1)]
    out: list[float] = []
    for bpm_int in BPM_AXIS:
        pos = (bpm_int - 30.0) / bins.step - bins.first
        lo = max(0, min(len(grid_p) - 1, int(math.floor(pos))))
        hi = max(0, min(len(grid_p) - 1, lo + 1))
        frac = max(0.0, min(1.0, pos - lo))
        out.append(grid_p[lo] + frac * (grid_p[hi] - grid_p[lo]))
    total = sum(out)
    if total <= 1e-15 or not math.isfinite(total):
        return [0.0] * len(BPM_AXIS)
    return [v / total for v in out]


@dataclass(frozen=True)
class ShortWindowEvaluation:
    """Result of judging one candidate window under the preregistered A10C rules."""

    accepted: bool
    seconds: int
    bpm: int | None = None
    rate: float | None = None
    share: float = 0.0
    quality: float | None = None
    masked: bool = False
    confirmed: bool = False
    strict_passed: bool = False
    reason: str | None = None
    scores: tuple[float, ...] = ()
    dropped_blocks: int = 0
    total_blocks: int = 0
    step_count: int = 0


def judge_short_window(
    fine_9ch: Sequence[Sequence[float]],
    seconds: int,
    *,
    allow_mask: bool = True,
    require_confirm: bool = True,
    step_indices_30hz: Sequence[int] | None = None,
) -> tuple[ShortWindowEvaluation, bool]:
    """Judge a single 30 Hz window of length ``seconds`` under the A10C strict gate.

    Returns ``(evaluation, is_admissible_window)``.
    If ``is_admissible_window`` is ``False``, the A10C ladder may try the next
    shorter length; if ``True``, A10C MUST stop here (no retry with a shorter window).
    """
    n_fine = seconds * FINE_RATE
    if len(fine_9ch) != 9 or any(len(ch) != n_fine for ch in fine_9ch):
        return ShortWindowEvaluation(False, seconds, reason="non_finite_input"), False

    # Downsample 30 Hz -> 10 Hz by averaging every 3 fine samples.
    thirds = [
        [(ch[3 * i] + ch[3 * i + 1] + ch[3 * i + 2]) / 3.0 for i in range(seconds * RATE)]
        for ch in fine_9ch
    ]
    pooled = [
        [(thirds[c][i] + thirds[c + 3][i] + thirds[c + 6][i]) / 3.0 for i in range(seconds * RATE)]
        for c in range(3)
    ]
    colors_4 = [pooled] + [thirds[3 * r : 3 * r + 3] for r in range(3)]

    weights_4: list[tuple[list[float], list[float], list[float]]] = []
    spreads_4: list[list[float]] = []
    for idx_c, rgb_c in enumerate(colors_4):
        wr, wg, wb, sp, lt = _block_weights(rgb_c[0], rgb_c[1], rgb_c[2])
        weights_4.append((wr, wg, wb))
        spreads_4.append(sp if idx_c == 0 else lt)

    n_10 = seconds * RATE
    n_blocks = n_10 - BLOCK + 1
    steps_fine = list(step_indices_30hz) if step_indices_30hz is not None else find_awb_steps_30hz(fine_9ch)
    steps_10 = sorted(
        {
            max(0, min(n_10 - 1, j))
            for i_f in steps_fine
            for j in (i_f // 3, (i_f + 2) // 3)
        }
    )

    keep = [1] * n_blocks
    if allow_mask:
        for s_idx in steps_10:
            for c in range(max(0, s_idx - BLOCK + 1), min(n_blocks - 1, s_idx - 1) + 1):
                keep[c] = 0
        if any(keep):
            limits: list[tuple[list[float], float]] = []
            for sp in spreads_4:
                kept_sp = [v for v, k in zip(sp, keep) if k]
                limits.append((sp, OUTLIER_FACTOR * median(kept_sp)))
            for sp, lim in limits:
                if max(sp) > lim:
                    keep = [k if v <= lim else 0 for v, k in zip(sp, keep)]
    elif steps_10:
        return (
            ShortWindowEvaluation(
                False, seconds, masked=False, reason="awb_step",
                total_blocks=n_blocks, step_count=len(steps_10),
            ),
            True,
        )

    dropped = n_blocks - sum(keep)
    is_masked = dropped > 0

    if is_masked:
        if is_admissible(keep, least=MIN_EARLY_SECONDS) is None:
            return (
                ShortWindowEvaluation(
                    False,
                    seconds,
                    masked=True,
                    reason="awb_step" if steps_10 else "unstable",
                    dropped_blocks=dropped,
                    total_blocks=n_blocks,
                    step_count=len(steps_10),
                ),
                False,
            )
    elif seconds == FULL_WINDOW_SECONDS:
        # Clean unmasked 20 s window defers strictly to the shipped 20 s gate (additive rule).
        return (
            ShortWindowEvaluation(
                False,
                seconds,
                masked=False,
                reason="defer_shipped_full",
                dropped_blocks=0,
                total_blocks=n_blocks,
                step_count=0,
            ),
            True,
        )

    bins = _Bins(seconds)
    size = bins.size
    waves = [_overlap(rgb_c, w_c, keep) for rgb_c, w_c in zip(colors_4, weights_4)]
    whole = _fold(waves[0], size)
    rows = bins.coarse(size, wide=True)
    p = dict(zip(rows[0], _powers(whole, rows)))
    band = [j for j in p if bins.first <= j <= bins.last]
    total = max(2.0 * sum(p[j] for j in band), 1e-15)

    def fill(points: Sequence[int] | range) -> None:
        for j in points:
            if j not in p:
                p[j] = bins.power(whole, j)

    k = max(band, key=p.__getitem__)
    fill((k - 1, k + 1))
    k = max((j for j in (k - 1, k, k + 1) if bins.first <= j <= bins.last), key=p.__getitem__)
    fill(range(k - 4, k + 5))
    rate = bins.bpm(k + _refine(p[k - 1], p[k], p[k + 1]))
    bpm = round(rate)
    local = sum(p[j] for j in range(k - 3, k + 4))
    share = local / total

    top = max(rows[0], key=p.__getitem__)
    if not bins.first <= top <= bins.last:
        fill([j for j in (top - 1, top + 1) if 0 <= j < bins.count])
        top = max((j for j in (top - 1, top, top + 1) if j in p), key=p.__getitem__)
    outside = not bins.first <= top <= bins.last
    height = p[top] / total

    slow, common, chroma_floor, color_jump_p95 = _raw_stretch_checks(fine_9ch, keep)
    flat = math.sqrt(sum(v * v for v in waves[0]) / size) < 1e-4

    reason: str | None = None
    if flat:
        reason = "flat"
    elif color_jump_p95 > COLOR_JUMP_P95_MAX:
        reason = "color_jump"
    elif outside and height >= 0.12:
        reason = "outside_band"
    elif chroma_floor < CHROMA_FLOOR_MIN:
        reason = "stale_chroma"
    elif not 55 <= bpm <= 165 or (bpm < 63 and share < 0.35):
        reason = "edge"
    elif slow < 0.3:
        reason = "temporal_noise"
    elif not 0.45 <= common <= 0.90:
        reason = "spatial_correlation"

    if reason is not None:
        return (
            ShortWindowEvaluation(
                False,
                seconds,
                bpm=bpm,
                rate=rate,
                share=share,
                masked=is_masked,
                reason=reason,
                dropped_blocks=dropped,
                total_blocks=n_blocks,
                step_count=len(steps_10),
            ),
            True,
        )

    # Regional phase agreement & per-region shares/peaks.
    regions = [_fold(w, size) for w in waves[1:]]
    near = range(k - 3, k + 4)
    parts = [[bins.at(f, j) for j in near] for f in regions]
    phase = 0.0
    for i in range(1, 6):
        re = sum(q[i][0] for q in parts)
        im = sum(q[i][1] for q in parts)
        denom = max(3.0 * sum(q[i][0] ** 2 + q[i][1] ** 2 for q in parts), 1e-15)
        phase = max(phase, (re * re + im * im) / denom)

    shares: list[float] = []
    votes = 0
    slack = 100.0 / float(seconds)
    for f, q in zip(regions, parts):
        reg_peak, reg_band = _band_peak(bins, f, size)
        shares.append(sum(x * x + y * y for x, y in q) / max(reg_band, 1e-15))
        votes += int(abs(reg_peak - rate) <= slack)
    quality = median(shares)

    # Equal-clean-support halves split.
    if not is_masked:
        cut = size // 2
    else:
        covered = list(accumulate(cover_counts(keep)))
        cut = min(max(bisect_left(covered, covered[-1] / 2.0), 2 * BLOCK), size - 2 * BLOCK)
    halves = (_fold(waves[0][:cut], size, 0), _fold(waves[0][cut:], size, cut))
    agree = True
    least_vec: list[float] | None = None
    for f, n_h in zip(halves, (cut, size - cut)):
        h_peak, h_band = _band_peak(bins, f, n_h)
        agree = agree and abs(h_peak - rate) <= slack
        q_vec = [bins.power(f, j) / max(h_band, 1e-15) for j in range(k - 2, k + 3)]
        least_vec = q_vec if least_vec is None else [min(a, b) for a, b in zip(least_vec, q_vec)]
    support = sum(least_vec) if least_vec is not None else 0.0

    if phase < 0.4 or support < 0.012:
        reason = "unstable"
    elif share < 0.12:
        reason = "pos_disagreement"
    elif quality < 0.04 or max(share, max(shares)) < 0.13:
        reason = "weak_consensus"

    if reason is not None:
        return (
            ShortWindowEvaluation(
                False,
                seconds,
                bpm=bpm,
                rate=rate,
                share=share,
                quality=round(quality, 6),
                masked=is_masked,
                reason=reason,
                dropped_blocks=dropped,
                total_blocks=n_blocks,
                step_count=len(steps_10),
            ),
            True,
        )

    # Strict gate extras: signal share >= 0.35, half-rate harmonic <= 0.5*local,
    # equal-support halves agreement, and >= 2/3 region peaks agreeing.
    half_idx = round((rate / 2.0 - 30.0) / bins.step)
    half_power = sum(
        bins.power(whole, j)
        for j in range(half_idx - 3, half_idx + 4)
        if -EXTRA <= j < bins.count
    )
    strict_ok = (
        agree
        and votes >= 2
        and half_power <= 0.5 * local
        and share >= STRICT_SHARE[seconds]
    )

    if not strict_ok:
        return (
            ShortWindowEvaluation(
                False,
                seconds,
                bpm=bpm,
                rate=rate,
                share=share,
                quality=round(quality, 6),
                masked=is_masked,
                strict_passed=False,
                reason="weak_consensus",
                dropped_blocks=dropped,
                total_blocks=n_blocks,
                step_count=len(steps_10),
            ),
            True,
        )

    # Seat-swap confirmation rule (mandatory whenever any block was masked).
    confirmed = True
    if is_masked and require_confirm:
        confirmed = _confirm_post_disturbance(bins, waves, keep, rate)

    if not confirmed:
        return (
            ShortWindowEvaluation(
                False,
                seconds,
                bpm=bpm,
                rate=rate,
                share=share,
                quality=round(quality, 6),
                masked=True,
                confirmed=False,
                strict_passed=True,
                reason="awb_step" if steps_10 else "unstable",
                dropped_blocks=dropped,
                total_blocks=n_blocks,
                step_count=len(steps_10),
            ),
            True,
        )

    scores = tuple(_scores_139(bins, whole))
    return (
        ShortWindowEvaluation(
            True,
            seconds,
            bpm=bpm,
            rate=rate,
            share=share,
            quality=round(quality, 6),
            masked=is_masked,
            confirmed=confirmed,
            strict_passed=True,
            reason=None,
            scores=scores,
            dropped_blocks=dropped,
            total_blocks=n_blocks,
            step_count=len(steps_10),
        ),
        True,
    )


def evaluate_a10c_batch(
    batch: Sequence[tuple[float, Any, Any]],
    end_time: float,
    *,
    allow_mask: bool = True,
    require_confirm: bool = True,
) -> ShortWindowEvaluation | None:
    """Run the preregistered A10C ladder ``(20, 16, 12, 10)`` s on a streaming batch.

    Strictly causal: uses only samples in ``batch`` up to ``end_time``. Stops at
    the first admissible window in the ladder (no retry on shorter windows).
    """
    if not batch or not _is_finite(end_time):
        return None
    first_t = float(batch[0][0])
    if not _is_finite(first_t):
        return None
    available = end_time - first_t
    if available < MIN_EARLY_SECONDS - 0.1:
        return None

    for seconds in LADDER:
        if available < seconds - 0.1:
            continue
        start_time = end_time - float(seconds)
        rel_times: list[float] = []
        channels: list[list[float]] = [[] for _ in range(9)]
        valid_slice = True
        for raw_t, raw_c, _flags in batch:
            t_val = float(raw_t)
            if t_val < start_time - 1e-8:
                continue
            if raw_c is None:
                valid_slice = False
                break
            rel_t = t_val - start_time
            if not _is_finite(rel_t):
                valid_slice = False
                break
            rel_times.append(rel_t)
            for r in range(3):
                row_rgb = raw_c[r]
                for c in range(3):
                    val = float(row_rgb[c])
                    if not _is_finite(val):
                        valid_slice = False
                        break
                    channels[3 * r + c].append(val)
                if not valid_slice:
                    break
            if not valid_slice:
                break
        if not valid_slice:
            return ShortWindowEvaluation(False, seconds, reason="non_finite_input")

        fine_9ch = _resample_window_30hz(rel_times, channels, seconds)
        if fine_9ch is None:
            continue

        evaluation, admissible = judge_short_window(
            fine_9ch,
            seconds,
            allow_mask=allow_mask,
            require_confirm=require_confirm,
        )
        if admissible:
            # Ladder stops at the longest admissible window — no retry with shorter ones.
            return evaluation
    return None


class ShortWindowPOSGuard:
    """Streaming A10C wrapper around ``POSDecoder``, wired to ``PrimaryFaceLock.identity_epoch``.

    - Strictly for the local POS path (never ``PulseDecoder``).
    - Syncs ``identity_epoch`` directly from ``FaceLockGuard``: any epoch bump
      immediately wipes optical buffer, mask history, and confirmation state.
    - Preserves strictly monotonic ``reading_id`` across early -> 20 s transitions.
    - Tags early (10–19 s) and masked/confirmed readings with ``early``,
      ``masked``, ``provisional``, ``confirmed``, and ``window_seconds``.
    """

    def __init__(
        self,
        decoder: Any,
        *,
        allow_mask: bool = True,
        require_confirm: bool = True,
    ) -> None:
        self.decoder = decoder
        self.allow_mask = bool(allow_mask)
        self.require_confirm = bool(require_confirm)
        self._identity_epoch: int | None = None
        self._sequence: int = 0
        self._last_decoder_seq: int = 0
        self._last_eval_end: float | None = None
        self._active_reading: dict[str, Any] | None = None
        self.last_evaluation: ShortWindowEvaluation | None = None

    # Forward attributes inspected by FaceLockGuard and tests.
    @property
    def detector(self) -> Any:
        return self.decoder.detector

    @detector.setter
    def detector(self, value: Any) -> None:
        self.decoder.detector = value

    @property
    def batch(self) -> Any:
        return self.decoder.batch

    @property
    def box(self) -> Any:
        return self.decoder.box

    @property
    def reading(self) -> Any:
        return self.decoder.reading

    def _clear_eval_state(self) -> None:
        self._last_eval_end = None
        self._active_reading = None
        self.last_evaluation = None

    def reset(self) -> None:
        """Reset both short-window A10C state and the wrapped POSDecoder."""
        self._identity_epoch = None
        self._sequence = 0
        self._last_decoder_seq = 0
        self._clear_eval_state()
        self.decoder.reset()

    def sync_identity_epoch(self, identity_epoch: int | None, *, epoch_reset: bool = False) -> bool:
        """Bind short-window mask & confirmation history to PrimaryFaceLock's identity_epoch.

        Any epoch change immediately resets the wrapped POSDecoder optical buffer
        and clears all short-window mask/confirmation state so seat swaps NEVER
        carry over the previous person's BPM.
        """
        if identity_epoch is None or isinstance(identity_epoch, bool):
            return False
        epoch = int(identity_epoch)
        changed = bool(epoch_reset) or (
            self._identity_epoch is not None and epoch != self._identity_epoch
        )
        self._identity_epoch = epoch
        if changed:
            self._clear_eval_state()
            self._last_decoder_seq = 0
            self.decoder.reset()
        return changed

    def push(
        self,
        frame_bgr: Any,
        timestamp_seconds: float,
        *,
        identity_epoch: int | None = None,
        epoch_reset: bool = False,
    ) -> dict[str, Any]:
        if identity_epoch is not None or epoch_reset:
            self.sync_identity_epoch(identity_epoch, epoch_reset=epoch_reset)

        result = self.decoder.push(frame_bgr, timestamp_seconds)
        status = str(result.get("status", ""))
        tokens = set(status.split("+")) if status else set()

        # Never override duplicate/quiet-tail suppression.
        if status == "repeated_frame":
            return dict(result, reading_id=self._sequence)

        # Any lost face, cut, motion, freeze, gap, or multi-face clears short-window state.
        if tokens & _INVALIDATION_STATUSES:
            self._clear_eval_state()
            self._last_decoder_seq = int(result.get("reading_id", 0) or 0)
            return dict(result, reading_id=self._sequence)

        dec_seq = int(result.get("reading_id", 0) or 0)
        dec_advanced = dec_seq > self._last_decoder_seq
        if dec_advanced:
            self._last_decoder_seq = dec_seq

        t = float(timestamp_seconds)
        end = t + 1.0 / float(FINE_RATE)
        origin = getattr(self.decoder, "origin", None)
        elapsed = (end - float(origin)) if origin is not None and _is_finite(origin) else 0.0

        # 1. Shipped clean 20 s accepted reading always takes priority (additive guarantee).
        if elapsed >= FULL_WINDOW_SECONDS - 1e-9 and status == "accepted" and result.get("bpm") is not None:
            if dec_advanced:
                self._sequence += 1
            self._active_reading = None
            self._last_eval_end = result.get("window_end", end)
            self.last_evaluation = None
            return dict(
                result,
                reading_id=self._sequence,
                early=False,
                masked=False,
                provisional=False,
                confirmed=True,
                window_seconds=FULL_WINDOW_SECONDS,
            )

        # 2. Before 10 s: strict warm-up (collecting).
        if elapsed < MIN_EARLY_SECONDS - 1e-9:
            self._clear_eval_state()
            return dict(result, reading_id=self._sequence)

        # 3. Between 10 s and 19.9 s, OR >= 20 s when shipped gate withheld:
        #    evaluate A10C at 1 Hz cadence (or immediately when shipped 20 s withheld).
        should_eval = (
            dec_advanced
            or self._last_eval_end is None
            or (end - self._last_eval_end >= 1.0 - 1e-8)
        )
        if should_eval:
            self._last_eval_end = end
            ev = evaluate_a10c_batch(
                self.decoder.batch,
                end,
                allow_mask=self.allow_mask,
                require_confirm=self.require_confirm,
            )
            self.last_evaluation = ev
            if ev is not None and ev.accepted and ev.bpm is not None:
                self._sequence += 1
                is_early = ev.seconds < FULL_WINDOW_SECONDS
                self._active_reading = dict(
                    reading_id=self._sequence,
                    window_start=end - float(ev.seconds),
                    window_end=end,
                    bpm=float(ev.bpm),
                    status="accepted",
                    bpm_axis=list(BPM_AXIS),
                    scores=list(ev.scores),
                    quality=ev.quality,
                    early=is_early,
                    masked=ev.masked,
                    provisional=True,
                    confirmed=ev.confirmed,
                    window_seconds=ev.seconds,
                )
            else:
                self._active_reading = None
                if dec_advanced:
                    self._sequence += 1

        if self._active_reading is not None:
            return dict(
                self._active_reading,
                progress=result.get("progress", 0.0),
                rois=result.get("rois", []),
                trace=result.get("trace", []),
            )

        return dict(
            result,
            reading_id=self._sequence,
            early=False,
            masked=False,
            provisional=False,
            confirmed=False,
            window_seconds=FULL_WINDOW_SECONDS if result.get("window_end") is not None else None,
        )
