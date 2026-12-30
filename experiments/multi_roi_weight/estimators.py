"""Locked 4-comparator rPPG estimators across 7 anatomical facial sub-tiles.

Comparators:
  1. uniform_3roi       -- Current MirrXor baseline (coarse forehead + L/R cheeks average -> POS)
  2. hard_best_roi      -- Hard single-best-ROI selector across 7 sub-tiles
  3. soft_snr_only      -- Ablation: naive SNR-only soft weighting across 7 sub-tiles
  4. soft_quality_7tile -- Proposed label-free SNR + chrominance-coherence + saturation-clipped
                           soft quality weighting with cross-tile consensus cap & LOO veto
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from operator import mul
from typing import Dict, List, Optional, Sequence, Tuple

from .dsp import (
    FS,
    N_FFT_FULL,
    bandpass_cardiac,
    chrom_and_s12_coherence,
    pos_rgb,
    rfft_power,
    snr_at_bpm,
    spectral_metrics,
    spectral_metrics_with_power,
    standardize,
)

TILE_NAMES: Tuple[str, ...] = (
    "fh_left",
    "fh_center",
    "fh_right",
    "lc_upper",
    "lc_lower",
    "rc_upper",
    "rc_lower",
)

# Shared acceptance thresholds (locked in README.md §3).
SNR_DB_GATE: float = -2.5
HALF_AGREE_GATE: float = 0.12
BPM_EDGE_LO: float = 45.0
BPM_EDGE_HI: float = 175.0

# Soft quality weighting constants (locked in README.md §3).
MAX_TILE_WEIGHT: float = 0.35
LOO_SNR_DB_GATE: float = -4.5
LOO_TILE_MASS_MIN: float = 0.14
LOO_MIN_SUPPORT_TILES: int = 2

TileRGB = Tuple[List[float], List[float], List[float]]
PrecomputedTiles = Tuple[List[List[float]], List[Dict[str, float]], List[List[float]]]


@dataclass(frozen=True)
class EstimateResult:
    bpm: Optional[float]
    candidate_bpm: float
    snr_db: float
    half_agree: float
    reason: Optional[str]
    weights: Tuple[float, ...]
    loo_snr_db: Optional[float] = None
    support_tiles: Optional[int] = None


def _check_shared_gate(metrics: Dict[str, float]) -> Optional[str]:
    bpm_hat = metrics["bpm_hat"]
    if not (BPM_EDGE_LO <= bpm_hat <= BPM_EDGE_HI):
        return "edge_bpm"
    if metrics["snr_db"] < SNR_DB_GATE:
        return "low_snr"
    if metrics["half_agree"] < HALF_AGREE_GATE:
        return "unstable_half"
    return None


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


def _weighted_sum_traces(unit_traces: Sequence[Sequence[float]], weights: Sequence[float]) -> List[float]:
    """Fast weighted linear combination of 7 equal-length traces."""
    w0, w1, w2, w3, w4, w5, w6 = weights
    u0, u1, u2, u3, u4, u5, u6 = unit_traces
    return [
        w0 * a + w1 * b + w2 * c + w3 * d + w4 * e + w5 * f + w6 * g
        for a, b, c, d, e, f, g in zip(u0, u1, u2, u3, u4, u5, u6)
    ]


def estimate_uniform_3roi(tiles_rgb: Sequence[TileRGB]) -> EstimateResult:
    """Comparator 1: Current MirrXor uniform 3-ROI baseline (coarse forehead + L/R cheeks)."""
    r0, g0, b0 = tiles_rgb[0]
    r1, g1, b1 = tiles_rgb[1]
    r2, g2, b2 = tiles_rgb[2]
    r3, g3, b3 = tiles_rgb[3]
    r4, g4, b4 = tiles_rgb[4]
    r5, g5, b5 = tiles_rgb[5]
    r6, g6, b6 = tiles_rgb[6]

    inv6 = 1.0 / 6.0
    inv9 = 1.0 / 9.0
    r_pool = [
        (a + b + c) * inv9 + (d + e + f + g) * inv6
        for a, b, c, d, e, f, g in zip(r0, r1, r2, r3, r4, r5, r6)
    ]
    g_pool = [
        (a + b + c) * inv9 + (d + e + f + g) * inv6
        for a, b, c, d, e, f, g in zip(g0, g1, g2, g3, g4, g5, g6)
    ]
    b_pool = [
        (a + b + c) * inv9 + (d + e + f + g) * inv6
        for a, b, c, d, e, f, g in zip(b0, b1, b2, b3, b4, b5, b6)
    ]

    trace = bandpass_cardiac(pos_rgb(r_pool, g_pool, b_pool))
    metrics = spectral_metrics(trace)
    reason = _check_shared_gate(metrics)
    weights = (inv9, inv9, inv9, inv6, inv6, inv6, inv6)
    return EstimateResult(
        bpm=None if reason else metrics["bpm_hat"],
        candidate_bpm=metrics["bpm_hat"],
        snr_db=metrics["snr_db"],
        half_agree=metrics["half_agree"],
        reason=reason,
        weights=weights,
    )


def _extract_tile_traces(tiles_rgb: Sequence[TileRGB]) -> PrecomputedTiles:
    """Compute per-tile unit-RMS POS trace, spectral metrics, and power spectrum (zero redundant FFTs)."""
    unit_traces: List[List[float]] = []
    tile_metrics: List[Dict[str, float]] = []
    tile_pwrs: List[List[float]] = []
    for r, g, b in tiles_rgb:
        tr = bandpass_cardiac(pos_rgb(r, g, b))
        u_tr, _ = standardize(tr)
        m, pwr = spectral_metrics_with_power(u_tr)
        unit_traces.append(u_tr)
        tile_metrics.append(m)
        tile_pwrs.append(pwr)
    return unit_traces, tile_metrics, tile_pwrs


def estimate_hard_best_roi(
    tiles_rgb: Sequence[TileRGB],
    _precomputed: Optional[PrecomputedTiles] = None,
) -> EstimateResult:
    """Comparator 2: Hard single-best-ROI selector across the 7 anatomical sub-tiles."""
    _, tile_metrics, _ = _precomputed if _precomputed is not None else _extract_tile_traces(tiles_rgb)
    best_idx = max(range(len(tile_metrics)), key=lambda i: tile_metrics[i]["snr_db"])
    m = tile_metrics[best_idx]
    reason = _check_shared_gate(m)
    weights = tuple(1.0 if i == best_idx else 0.0 for i in range(len(tile_metrics)))
    return EstimateResult(
        bpm=None if reason else m["bpm_hat"],
        candidate_bpm=m["bpm_hat"],
        snr_db=m["snr_db"],
        half_agree=m["half_agree"],
        reason=reason,
        weights=weights,
    )


def estimate_soft_snr_only(
    tiles_rgb: Sequence[TileRGB],
    _precomputed: Optional[PrecomputedTiles] = None,
) -> EstimateResult:
    """Comparator 3 (Ablation): Naive SNR-only soft weighting without coherence/clipping/LOO veto."""
    unit_traces, tile_metrics, _ = _precomputed if _precomputed is not None else _extract_tile_traces(tiles_rgb)
    raw_w = [max(0.05, m["snr_lin"]) ** 2 for m in tile_metrics]
    tot = sum(raw_w)
    w = [v / tot for v in raw_w]

    fused = _weighted_sum_traces(unit_traces, w)
    metrics = spectral_metrics(fused)
    reason = _check_shared_gate(metrics)
    return EstimateResult(
        bpm=None if reason else metrics["bpm_hat"],
        candidate_bpm=metrics["bpm_hat"],
        snr_db=metrics["snr_db"],
        half_agree=metrics["half_agree"],
        reason=reason,
        weights=tuple(w),
    )


def _tile_saturation_and_stability(
    r: Sequence[float],
    g: Sequence[float],
    b: Sequence[float],
    half_bhatt: float,
) -> Tuple[float, float]:
    """Compute label-free saturation/clipping factor q_sat and motion/stability factor q_stab."""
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
    steps.sort()
    p50_step = _percentile(steps, 0.50)
    p90_step = _percentile(steps, 0.90)
    p95_step = _percentile(steps, 0.95)

    f_hi = hi_count / n
    f_lo = lo_count / n

    q_sat = math.exp(-12.0 * f_hi - 8.0 * f_lo) / (1.0 + (p95_step / 0.04) ** 2)
    motion_vol = p50_step + 0.5 * p90_step
    q_motion = 1.0 / (1.0 + (motion_vol / 0.025) ** 2)
    q_half = max(0.08, min(1.0, half_bhatt))
    return q_sat, q_motion * q_half


def _tile_chrominance_coherence(
    r: Sequence[float],
    g: Sequence[float],
    b: Sequence[float],
    pos_unit: Sequence[float],
) -> float:
    """Compute label-free POS-CHROM coherence & physiological S1/S2 hemoglobin factor q_chr."""
    pc_corr, s12_corr = chrom_and_s12_coherence(r, g, b, pos_unit)
    q_pc = 0.08 if pc_corr < 0.08 else pc_corr
    q_s12 = 0.60 + 0.80 * s12_corr
    if q_s12 < 0.10:
        q_s12 = 0.10
    elif q_s12 > 1.0:
        q_s12 = 1.0
    return q_pc * q_s12


def estimate_soft_quality_7tile(
    tiles_rgb: Sequence[TileRGB],
    _precomputed: Optional[PrecomputedTiles] = None,
) -> EstimateResult:
    """Comparator 4 (Proposed): Label-free SNR + chrominance-coherence + saturation-clipped
    soft quality weighting across 7 anatomical sub-tiles with cross-tile consensus cap & LOO veto.
    """
    unit_traces, tile_metrics, tile_pwrs = _precomputed if _precomputed is not None else _extract_tile_traces(tiles_rgb)
    k_count = len(tiles_rgb)
    n = len(unit_traces[0])

    # Pairwise cross-tile cardiac-band correlations in C (21 dot products).
    corr_mat = [[0.0] * k_count for _ in range(k_count)]
    inv_n = 1.0 / n
    for i in range(k_count):
        ui = unit_traces[i]
        for j in range(i + 1, k_count):
            c = sum(map(mul, ui, unit_traces[j])) * inv_n
            if c < -1.0:
                c = -1.0
            elif c > 1.0:
                c = 1.0
            corr_mat[i][j] = c
            corr_mat[j][i] = c

    raw_w = [0.0] * k_count
    for k in range(k_count):
        r, g, b = tiles_rgb[k]
        m = tile_metrics[k]
        q_sat, q_stab = _tile_saturation_and_stability(r, g, b, m["half_bhatt"])
        q_chr = _tile_chrominance_coherence(r, g, b, unit_traces[k])

        neighbors = sorted((corr_mat[k][j] for j in range(k_count) if j != k), reverse=True)
        top3 = neighbors[:3]
        c_k = top3[1] if len(top3) >= 3 else (sum(top3) / max(1, len(top3)))
        q_xroi = ((c_k if c_k > 0.0 else 0.0) + 0.04) ** 2

        snr_clamped = m["snr_lin"]
        if snr_clamped < 0.05:
            snr_clamped = 0.05
        elif snr_clamped > 8.0:
            snr_clamped = 8.0
        q_snr = math.log(1.0 + snr_clamped)

        raw_w[k] = q_sat * q_stab * q_chr * q_xroi * q_snr

    w = _cap_and_normalize_weights(raw_w, w_max=MAX_TILE_WEIGHT)
    fused = _weighted_sum_traces(unit_traces, w)

    metrics = spectral_metrics(fused)
    reason = _check_shared_gate(metrics)
    bpm_hat = metrics["bpm_hat"]

    # Leave-One-Out (LOO) Spatial Consensus Veto.
    tile_local_fracs = [0.0] * k_count
    tile_weighted_contrib = [0.0] * k_count
    for k in range(k_count):
        _, _, s_frac = snr_at_bpm(tile_pwrs[k], bpm_hat, FS, N_FFT_FULL)
        tile_local_fracs[k] = s_frac
        tile_weighted_contrib[k] = w[k] * s_frac

    drop_k = max(range(k_count), key=lambda i: tile_weighted_contrib[i])
    rem_w_sum = sum(w[i] for i in range(k_count) if i != drop_k)
    if rem_w_sum > 1e-12:
        inv_rem = 1.0 / rem_w_sum
        loo_w = [0.0 if k == drop_k else w[k] * inv_rem for k in range(k_count)]
        loo_trace = _weighted_sum_traces(unit_traces, loo_w)
    else:
        loo_trace = [0.0] * n

    loo_pwr = rfft_power(loo_trace, N_FFT_FULL)
    _, loo_snr_db, _ = snr_at_bpm(loo_pwr, bpm_hat, FS, N_FFT_FULL)
    support_tiles = sum(1 for frac in tile_local_fracs if frac >= LOO_TILE_MASS_MIN)

    if reason is None:
        if loo_snr_db < LOO_SNR_DB_GATE:
            reason = "loo_decoy_veto"
        elif support_tiles < LOO_MIN_SUPPORT_TILES:
            reason = "single_tile_only"

    return EstimateResult(
        bpm=None if reason else bpm_hat,
        candidate_bpm=bpm_hat,
        snr_db=metrics["snr_db"],
        half_agree=metrics["half_agree"],
        reason=reason,
        weights=tuple(w),
        loo_snr_db=loo_snr_db,
        support_tiles=support_tiles,
    )


def evaluate_all_methods(tiles_rgb: Sequence[TileRGB]) -> Dict[str, EstimateResult]:
    """Run all 4 locked comparators on one 7-tile trial (sharing per-tile POS extraction)."""
    pre = _extract_tile_traces(tiles_rgb)
    return {
        "uniform_3roi": estimate_uniform_3roi(tiles_rgb),
        "hard_best_roi": estimate_hard_best_roi(tiles_rgb, _precomputed=pre),
        "soft_snr_only": estimate_soft_snr_only(tiles_rgb, _precomputed=pre),
        "soft_quality_7tile": estimate_soft_quality_7tile(tiles_rgb, _precomputed=pre),
    }
