"""Smoothed log-channel-ratio AWB step guards for offline evaluation.

Implements all 7 pre-registered pipelines locked in AWB_GUARD_PROTOCOL.md on
top of read-only macpulse.features.resample (mac_linear). Uses NumPy only and
never modifies production mac_app/ or macpulse/ modules.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from macpulse import features as mac_features
from .preprocessing import (
    DEFAULT_WINDOW_SECONDS,
    PreprocessResult,
    detect_awb_step,
    score_resampled_rgb,
)

AWB_GUARD_PIPELINES = (
    "mac_linear",
    "awb_proto_1sample",
    "awb_median_short",
    "awb_trimmed_ramp",
    "awb_dual_scale_box",
    "awb_multi_roi_coherent",
    "awb_hunting_tiered",
)

AWB_GUARD_V2_PIPELINES = (
    "mac_linear",
    "awb_coherent_v2_dual",
    "awb_coherent_v2_single",
)

ALL_AWB_GUARD_PIPELINES = AWB_GUARD_PIPELINES + (
    "awb_coherent_v2_dual",
    "awb_coherent_v2_single",
)

_MAD_TO_STD_DIFF = 0.6744897501960817 * np.sqrt(2.0)


def _extract_log_channels(
    rgb: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return per-ROI (T, 3) log-ratio channels: ln(R/G), ln(B/G), ln(R/B), ln(G)."""
    safe = np.maximum(np.asarray(rgb, dtype=np.float64), 1.0)
    log_rgb = np.log(safe)
    log_rg = log_rgb[:, :, 0] - log_rgb[:, :, 1]
    log_bg = log_rgb[:, :, 2] - log_rgb[:, :, 1]
    log_rb = log_rgb[:, :, 0] - log_rgb[:, :, 2]
    log_g = log_rgb[:, :, 1]
    return log_rg, log_bg, log_rb, log_g


def _agreeing_step_series(diffs: np.ndarray, min_agree: int) -> np.ndarray:
    """Per-index largest step magnitude supported with same sign by >= min_agree ROIs."""
    if diffs.size == 0:
        return np.zeros((0,), dtype=np.float64)
    pos_sorted = np.sort(diffs, axis=1)[:, ::-1]
    neg_sorted = np.sort(-diffs, axis=1)[:, ::-1]
    pos_sup = np.maximum(0.0, pos_sorted[:, min_agree - 1])
    neg_sup = np.maximum(0.0, neg_sorted[:, min_agree - 1])
    return np.maximum(pos_sup, neg_sup)


def _sliding_box_mean(arr: np.ndarray, w: int) -> np.ndarray:
    """O(T) cumsum sliding mean of width w -> shape (T - w + 1, C)."""
    cs = np.vstack([np.zeros((1, arr.shape[1]), dtype=np.float64), np.cumsum(arr, axis=0)])
    return (cs[w:] - cs[:-w]) / float(w)


def _sliding_median(arr: np.ndarray, w: int) -> np.ndarray:
    """Vectorized sliding median of width w -> shape (T - w + 1, C)."""
    views = np.lib.stride_tricks.sliding_window_view(arr, w, axis=0)  # (L, C, w)
    return np.median(views, axis=2)


def _sliding_trimmed_mean(arr: np.ndarray, w: int, trim: int) -> np.ndarray:
    """Vectorized two-sided alpha-trimmed sliding mean -> shape (T - w + 1, C)."""
    views = np.lib.stride_tricks.sliding_window_view(arr, w, axis=0)  # (L, C, w)
    ordered = np.sort(views, axis=2)
    return ordered[:, :, trim : w - trim].mean(axis=2)


def _ramp_cancelled_step(win_stat: np.ndarray, w: int) -> np.ndarray:
    """Symmetric same-sign flanking ramp cancellation for window stats of width w.

    Parameters
    ----------
    win_stat : (L, 3) where L = T - w + 1 and win_stat[i] summarizes [i, i + w).
    w : half-window width in samples.

    Returns
    -------
    step_excess : (T - 2*w + 1, 3) signed step aligned to transition index t = k + w.
    Exact zero on any linear ramp; never amplifies white noise (|excess| <= |center|).
    """
    m_len = win_stat.shape[0] - w
    if m_len <= 0:
        return np.zeros((0, win_stat.shape[1]), dtype=np.float64)
    center = win_stat[w:] - win_stat[:-w]
    if m_len <= w:
        return center

    flank = np.zeros_like(center)
    # Left margin [0, w): only post_slope exists.
    flank[:w] = win_stat[2 * w : 3 * w] - win_stat[w : 2 * w]
    # Right margin [m_len - w, m_len): only pre_slope exists.
    flank[m_len - w :] = win_stat[m_len - w : m_len] - win_stat[m_len - 2 * w : m_len - w]
    # Interior [w, m_len - w): average of pre_slope and post_slope.
    if m_len > 2 * w:
        pre_s = win_stat[w : m_len - w] - win_stat[0 : m_len - 2 * w]
        post_s = win_stat[3 * w : m_len + w] - win_stat[2 * w : m_len]
        flank[w : m_len - w] = 0.5 * (pre_s + post_s)

    sign_c = np.sign(center)
    ramp = np.maximum(0.0, sign_c * flank)
    return sign_c * np.maximum(0.0, np.abs(center) - ramp)


def robust_noise_std(arr: np.ndarray) -> np.ndarray:
    """VFR-safe per-ROI white-noise std estimate using max(lag-1, lag-2) MAD diffs."""
    d1 = arr[1:] - arr[:-1]
    mad1 = np.median(np.abs(d1 - np.median(d1, axis=0, keepdims=True)), axis=0)
    s1 = mad1 / _MAD_TO_STD_DIFF

    if arr.shape[0] >= 4:
        d2 = arr[2:] - arr[:-2]
        mad2 = np.median(np.abs(d2 - np.median(d2, axis=0, keepdims=True)), axis=0)
        s2 = mad2 / _MAD_TO_STD_DIFF
    else:
        s2 = s1
    return np.maximum(np.maximum(s1, s2), 1e-4)


def _edge_indices(t_len: int, w_edge: int, w_main: int) -> np.ndarray:
    """Transition indices t in outer margins [w_edge, w_main] and [T-w_main, T-w_edge]."""
    left = np.arange(w_edge, min(w_main + 1, t_len - w_edge + 1))
    right = np.arange(max(w_edge, t_len - w_main), t_len - w_edge + 1)
    return np.unique(np.concatenate([left, right]))


def detect_awb_median_short(
    rgb: np.ndarray,
    *,
    w: int = 7,
    w_edge: int = 3,
    ratio_limit: float = 0.026,
    edge_ratio_limit: float = 0.045,
    luma_limit: float = 0.035,
    min_agree: int = 2,
) -> tuple[bool, dict[str, float]]:
    """Candidate 1: Short pre/post sliding median log-ratio step detector."""
    log_rg, log_bg, _, log_g = _extract_log_channels(rgb)
    t_len = log_rg.shape[0]

    med_rg = _sliding_median(log_rg, w)
    med_bg = _sliding_median(log_bg, w)
    med_g = _sliding_median(log_g, w)
    diff_rg = med_rg[w:] - med_rg[:-w]
    diff_bg = med_bg[w:] - med_bg[:-w]
    diff_g = med_g[w:] - med_g[:-w]

    max_ratio = float(
        max(
            _agreeing_step_series(diff_rg, min_agree).max(initial=0.0),
            _agreeing_step_series(diff_bg, min_agree).max(initial=0.0),
        )
    )
    max_luma = float(_agreeing_step_series(diff_g, min_agree).max(initial=0.0))

    # Smoothed edge margins (no 1-sample diff).
    e_idx = _edge_indices(t_len, w_edge, w)
    med_rg_e = _sliding_median(log_rg, w_edge)
    med_bg_e = _sliding_median(log_bg, w_edge)
    edge_rg = med_rg_e[e_idx] - med_rg_e[e_idx - w_edge]
    edge_bg = med_bg_e[e_idx] - med_bg_e[e_idx - w_edge]
    max_edge = float(
        max(
            _agreeing_step_series(edge_rg, min_agree).max(initial=0.0),
            _agreeing_step_series(edge_bg, min_agree).max(initial=0.0),
        )
    )

    triggered = (
        max_ratio > ratio_limit
        or max_edge > edge_ratio_limit
        or max_luma > luma_limit
    )
    return triggered, {
        "max_ratio_step": max_ratio,
        "max_edge_ratio_step": max_edge,
        "max_luma_step": max_luma,
    }


def detect_awb_trimmed_ramp(
    rgb: np.ndarray,
    *,
    w_short: int = 7,
    trim_short: int = 1,
    ratio_short_limit: float = 0.024,
    luma_short_limit: float = 0.032,
    w_med: int = 15,
    trim_med: int = 2,
    ratio_med_limit: float = 0.020,
    luma_med_limit: float = 0.030,
    w_edge: int = 3,
    edge_ratio_limit: float = 0.045,
    min_agree: int = 2,
) -> tuple[bool, dict[str, float]]:
    """Candidate 2: Two-sided alpha-trimmed mean step-vs-ramp discriminator."""
    log_rg, log_bg, _, log_g = _extract_log_channels(rgb)
    t_len = log_rg.shape[0]

    # Short scale (catches periodic AWB hunting up to ~2.1 Hz).
    s_rg = _ramp_cancelled_step(_sliding_trimmed_mean(log_rg, w_short, trim_short), w_short)
    s_bg = _ramp_cancelled_step(_sliding_trimmed_mean(log_bg, w_short, trim_short), w_short)
    s_g = _ramp_cancelled_step(_sliding_trimmed_mean(log_g, w_short, trim_short), w_short)
    max_ratio_short = float(
        max(
            _agreeing_step_series(s_rg, min_agree).max(initial=0.0),
            _agreeing_step_series(s_bg, min_agree).max(initial=0.0),
        )
    )
    max_luma_short = float(_agreeing_step_series(s_g, min_agree).max(initial=0.0))

    # Medium scale (high SNR for subtle 3% single steps / 3-8 frame AWB ramps).
    m_rg = _ramp_cancelled_step(_sliding_trimmed_mean(log_rg, w_med, trim_med), w_med)
    m_bg = _ramp_cancelled_step(_sliding_trimmed_mean(log_bg, w_med, trim_med), w_med)
    m_g = _ramp_cancelled_step(_sliding_trimmed_mean(log_g, w_med, trim_med), w_med)
    max_ratio_med = float(
        max(
            _agreeing_step_series(m_rg, min_agree).max(initial=0.0),
            _agreeing_step_series(m_bg, min_agree).max(initial=0.0),
        )
    )
    max_luma_med = float(_agreeing_step_series(m_g, min_agree).max(initial=0.0))

    # Edge margins via W_edge=3 median.
    e_idx = _edge_indices(t_len, w_edge, w_short)
    med_rg_e = _sliding_median(log_rg, w_edge)
    med_bg_e = _sliding_median(log_bg, w_edge)
    max_edge = float(
        max(
            _agreeing_step_series(med_rg_e[e_idx] - med_rg_e[e_idx - w_edge], min_agree).max(initial=0.0),
            _agreeing_step_series(med_bg_e[e_idx] - med_bg_e[e_idx - w_edge], min_agree).max(initial=0.0),
        )
    )

    triggered = (
        max_ratio_short > ratio_short_limit
        or max_luma_short > luma_short_limit
        or max_ratio_med > ratio_med_limit
        or max_luma_med > luma_med_limit
        or max_edge > edge_ratio_limit
    )
    return triggered, {
        "max_ratio_short": max_ratio_short,
        "max_ratio_med": max_ratio_med,
        "max_luma_short": max_luma_short,
        "max_luma_med": max_luma_med,
        "max_edge_ratio": max_edge,
    }


def detect_awb_dual_scale_box(
    rgb: np.ndarray,
    *,
    w_short: int = 6,
    w_med: int = 18,
    w_edge: int = 3,
    rg_bg_short: float = 0.024,
    rb_short: float = 0.038,
    luma_short: float = 0.035,
    rg_bg_med: float = 0.018,
    rb_med: float = 0.028,
    luma_med: float = 0.030,
    rg_bg_edge: float = 0.045,
    rb_edge: float = 0.070,
    min_agree: int = 2,
) -> tuple[bool, dict[str, float]]:
    """Candidate 3: O(T) cumsum dual-scale box-mean + ramp discriminator (fixed thresholds)."""
    log_rg, log_bg, log_rb, log_g = _extract_log_channels(rgb)
    t_len = log_rg.shape[0]

    def scale_max(w: int) -> tuple[float, float, float]:
        s_rg = _ramp_cancelled_step(_sliding_box_mean(log_rg, w), w)
        s_bg = _ramp_cancelled_step(_sliding_box_mean(log_bg, w), w)
        s_rb = _ramp_cancelled_step(_sliding_box_mean(log_rb, w), w)
        s_g = _ramp_cancelled_step(_sliding_box_mean(log_g, w), w)
        rg_bg = float(
            max(
                _agreeing_step_series(s_rg, min_agree).max(initial=0.0),
                _agreeing_step_series(s_bg, min_agree).max(initial=0.0),
            )
        )
        rb = float(_agreeing_step_series(s_rb, min_agree).max(initial=0.0))
        luma = float(_agreeing_step_series(s_g, min_agree).max(initial=0.0))
        return rg_bg, rb, luma

    s_rg_bg, s_rb, s_luma = scale_max(w_short)
    m_rg_bg, m_rb, m_luma = scale_max(w_med)

    e_idx = _edge_indices(t_len, w_edge, w_short)
    e_rg = _sliding_box_mean(log_rg, w_edge)
    e_bg = _sliding_box_mean(log_bg, w_edge)
    e_rb = _sliding_box_mean(log_rb, w_edge)
    edge_rg_bg = float(
        max(
            _agreeing_step_series(e_rg[e_idx] - e_rg[e_idx - w_edge], min_agree).max(initial=0.0),
            _agreeing_step_series(e_bg[e_idx] - e_bg[e_idx - w_edge], min_agree).max(initial=0.0),
        )
    )
    edge_rb = float(
        _agreeing_step_series(e_rb[e_idx] - e_rb[e_idx - w_edge], min_agree).max(initial=0.0)
    )

    triggered = (
        s_rg_bg > rg_bg_short
        or s_rb > rb_short
        or s_luma > luma_short
        or m_rg_bg > rg_bg_med
        or m_rb > rb_med
        or m_luma > luma_med
        or edge_rg_bg > rg_bg_edge
        or edge_rb > rb_edge
    )
    return triggered, {
        "short_rg_bg": s_rg_bg,
        "short_rb": s_rb,
        "med_rg_bg": m_rg_bg,
        "med_rb": m_rb,
        "max_luma": max(s_luma, m_luma),
        "edge_rg_bg": edge_rg_bg,
        "edge_rb": edge_rb,
    }


def _coherent_hit_scores(
    step_arr: np.ndarray,
    sigma_step: np.ndarray,
    abs_limit: float,
    z_3roi: float,
    z_2roi: float,
) -> tuple[np.ndarray, float]:
    """Return normalized coherent hit score series (M,) (>0 where triggered) and max z."""
    if step_arr.size == 0:
        return np.zeros((0,), dtype=np.float64), 0.0
    z_arr = step_arr / sigma_step[None, :]
    pos3 = ((step_arr > abs_limit) & (z_arr > z_3roi)).sum(axis=1) >= 3
    neg3 = ((step_arr < -abs_limit) & (z_arr < -z_3roi)).sum(axis=1) >= 3
    pos2 = ((step_arr > abs_limit) & (z_arr > z_2roi)).sum(axis=1) >= 2
    neg2 = ((step_arr < -abs_limit) & (z_arr < -z_2roi)).sum(axis=1) >= 2
    hit = pos3 | neg3 | pos2 | neg2
    agree2 = _agreeing_step_series(step_arr, 2)
    scores = np.where(hit, agree2 / abs_limit, 0.0)
    max_z = float(_agreeing_step_series(z_arr, 2).max(initial=0.0))
    return scores, max_z


def _count_distinct_peaks(scores: np.ndarray, min_sep: int = 8) -> int:
    """Greedy NMS distinct peak count on positive score series (separation >= min_sep)."""
    work = scores.copy()
    count = 0
    n = len(work)
    while True:
        idx = int(np.argmax(work))
        if work[idx] <= 0.0:
            break
        count += 1
        lo = max(0, idx - min_sep)
        hi = min(n, idx + min_sep + 1)
        work[lo:hi] = 0.0
    return count


def _evaluate_multi_roi_coherent_core(
    rgb: np.ndarray,
    *,
    w_short: int = 6,
    w_med: int = 18,
    w_edge: int = 3,
    rg_bg_short: float = 0.022,
    rb_short: float = 0.035,
    luma_short: float = 0.035,
    rg_bg_med: float = 0.018,
    rb_med: float = 0.026,
    luma_med: float = 0.030,
    rg_bg_edge: float = 0.040,
    rb_edge: float = 0.065,
    z_3roi: float = 3.8,
    z_2roi: float = 4.6,
    severe_rg_bg: float = 0.080,
    severe_rb: float = 0.140,
    severe_luma: float = 0.060,
    severe_z_3roi: float = 4.2,
    severe_z_2roi: float = 5.0,
) -> tuple[np.ndarray, bool, dict[str, float]]:
    """Shared O(T) cumsum + ramp cancellation + VFR-safe MAD multi-ROI coherent core."""
    log_rg, log_bg, log_rb, log_g = _extract_log_channels(rgb)
    t_len = log_rg.shape[0]

    sig_rg = robust_noise_std(log_rg)
    sig_bg = robust_noise_std(log_bg)
    sig_rb = robust_noise_std(log_rb)
    sig_g = robust_noise_std(log_g)

    timeline = np.zeros(t_len, dtype=np.float64)
    severe_hit = False
    max_z_overall = 0.0

    def process_scale(
        w: int, rg_bg_lim: float, rb_lim: float, luma_lim: float
    ) -> None:
        nonlocal severe_hit, max_z_overall
        scale = float(np.sqrt(2.0 / w))
        t_slice = slice(w, t_len - w + 1)
        for arr, sig, lim, sev_lim in (
            (log_rg, sig_rg, rg_bg_lim, severe_rg_bg),
            (log_bg, sig_bg, rg_bg_lim, severe_rg_bg),
            (log_rb, sig_rb, rb_lim, severe_rb),
            (log_g, sig_g, luma_lim, severe_luma),
        ):
            step = _ramp_cancelled_step(_sliding_box_mean(arr, w), w)
            scores, mz = _coherent_hit_scores(step, sig * scale, lim, z_3roi, z_2roi)
            max_z_overall = max(max_z_overall, mz)
            np.maximum(timeline[t_slice], scores, out=timeline[t_slice])
            sev_scores, _ = _coherent_hit_scores(
                step, sig * scale, sev_lim, severe_z_3roi, severe_z_2roi
            )
            if bool(np.any(sev_scores > 0.0)):
                severe_hit = True

    process_scale(w_short, rg_bg_short, rb_short, luma_short)
    process_scale(w_med, rg_bg_med, rb_med, luma_med)

    # Edge margins [w_edge..w_short] and [T-w_short..T-w_edge].
    e_idx = _edge_indices(t_len, w_edge, w_short)
    e_scale = float(np.sqrt(2.0 / w_edge))
    for arr, sig, lim, sev_lim in (
        (log_rg, sig_rg, rg_bg_edge, severe_rg_bg),
        (log_bg, sig_bg, rg_bg_edge, severe_rg_bg),
        (log_rb, sig_rb, rb_edge, severe_rb),
    ):
        bm = _sliding_box_mean(arr, w_edge)
        step_e = bm[e_idx] - bm[e_idx - w_edge]
        scores, mz = _coherent_hit_scores(step_e, sig * e_scale, lim, z_3roi, z_2roi)
        max_z_overall = max(max_z_overall, mz)
        timeline[e_idx] = np.maximum(timeline[e_idx], scores)
        sev_scores, _ = _coherent_hit_scores(
            step_e, sig * e_scale, sev_lim, severe_z_3roi, severe_z_2roi
        )
        if bool(np.any(sev_scores > 0.0)):
            severe_hit = True

    n_peaks = _count_distinct_peaks(timeline, min_sep=8)
    diag = {
        "max_norm_score": float(timeline.max(initial=0.0)),
        "max_z_2roi": max_z_overall,
        "distinct_steps": float(n_peaks),
        "severe_single_step": float(1.0 if severe_hit else 0.0),
        "sigma_hat_bg_med": float(np.median(sig_bg)),
    }
    return timeline, severe_hit, diag


def detect_awb_multi_roi_coherent(rgb: np.ndarray) -> tuple[bool, dict[str, float]]:
    """Candidate 4: Multi-ROI coherent O(T) AWB jump detector with MAD SNR gating."""
    timeline, _, diag = _evaluate_multi_roi_coherent_core(rgb)
    triggered = bool(np.any(timeline > 0.0))
    return triggered, diag


def detect_awb_hunting_tiered(
    rgb: np.ndarray, *, min_hunting_steps: int = 2
) -> tuple[bool, dict[str, float]]:
    """Candidate 5: Hunting-prioritized tiered multi-ROI coherent + MAD guard."""
    _, severe_hit, diag = _evaluate_multi_roi_coherent_core(rgb)
    triggered = bool(severe_hit or diag["distinct_steps"] >= float(min_hunting_steps))
    return triggered, diag


def _ramp_cancelled_step_3d(m: np.ndarray, w: int) -> np.ndarray:
    """Vectorized symmetric same-sign flanking ramp cancellation on (L, C, 3)."""
    m_len = m.shape[0] - w
    if m_len <= 0:
        return np.zeros((0, m.shape[1], m.shape[2]), dtype=np.float64)
    center = m[w:] - m[:-w]
    if m_len <= w:
        return center

    flank = np.empty_like(center)
    flank[:w] = m[2 * w : 3 * w] - m[w : 2 * w]
    flank[m_len - w :] = m[m_len - w : m_len] - m[m_len - 2 * w : m_len - w]
    if m_len > 2 * w:
        flank[w : m_len - w] = 0.5 * (
            (m[w : m_len - w] - m[0 : m_len - 2 * w])
            + (m[3 * w : m_len + w] - m[2 * w : m_len])
        )

    sign_c = np.sign(center)
    ramp = np.maximum(0.0, sign_c * flank)
    return sign_c * np.maximum(0.0, np.abs(center) - ramp)


def _coherent_quorum_triggered(
    step: np.ndarray,
    sigma_step: np.ndarray,
    abs_limits: np.ndarray,
    z_3roi: float,
    z_2roi: float,
) -> bool:
    """Branchless 3-of-3 / 2-of-3 coherent ROI check on (M, C, 3) with zero np.sort."""
    if step.size == 0:
        return False
    thr3 = np.maximum(abs_limits[:, None], z_3roi * sigma_step)[None, :, :]
    thr2 = np.maximum(abs_limits[:, None], z_2roi * sigma_step)[None, :, :]

    p3 = step > thr3
    if bool((p3[:, :, 0] & p3[:, :, 1] & p3[:, :, 2]).any()):
        return True
    n3 = step < -thr3
    if bool((n3[:, :, 0] & n3[:, :, 1] & n3[:, :, 2]).any()):
        return True

    p2 = step > thr2
    if bool(
        ((p2[:, :, 0] & p2[:, :, 1]) | (p2[:, :, 0] & p2[:, :, 2]) | (p2[:, :, 1] & p2[:, :, 2])).any()
    ):
        return True
    n2 = step < -thr2
    if bool(
        ((n2[:, :, 0] & n2[:, :, 1]) | (n2[:, :, 0] & n2[:, :, 2]) | (n2[:, :, 1] & n2[:, :, 2])).any()
    ):
        return True
    return False


def _detect_awb_coherent_v2(
    rgb: np.ndarray,
    *,
    scales: tuple[tuple[int, tuple[float, float, float, float]], ...],
    w_edge: int = 3,
    edge_limits: tuple[float, float, float] = (0.040, 0.040, 0.065),
    z_3roi: float = 3.8,
    z_2roi: float = 4.6,
) -> tuple[bool, dict[str, float]]:
    """Stacked O(T) vectorized multi-ROI coherent + ramp-cancelled + MAD AWB guard."""
    safe = np.maximum(np.asarray(rgb, dtype=np.float64), 1.0)
    log_rgb = np.log(safe)  # (T, 3, 3)
    t_len = log_rgb.shape[0]

    ch = np.empty((t_len, 4, 3), dtype=np.float64)
    ch[:, 0, :] = log_rgb[:, :, 0] - log_rgb[:, :, 1]  # ln(R/G)
    ch[:, 1, :] = log_rgb[:, :, 2] - log_rgb[:, :, 1]  # ln(B/G)
    ch[:, 2, :] = log_rgb[:, :, 0] - log_rgb[:, :, 2]  # ln(R/B)
    ch[:, 3, :] = log_rgb[:, :, 1]  # ln(G)

    # Stacked VFR-safe max(lag-1, lag-2) MAD white-noise std -> (4, 3).
    d1 = ch[1:] - ch[:-1]
    s1 = np.median(np.abs(d1 - np.median(d1, axis=0, keepdims=True)), axis=0) / _MAD_TO_STD_DIFF
    if t_len >= 4:
        d2 = ch[2:] - ch[:-2]
        s2 = (
            np.median(np.abs(d2 - np.median(d2, axis=0, keepdims=True)), axis=0)
            / _MAD_TO_STD_DIFF
        )
    else:
        s2 = s1
    sigma = np.maximum(np.maximum(s1, s2), 1e-4)

    # Single shared prefix sum for all scales and edge margins.
    cs = np.empty((t_len + 1, 4, 3), dtype=np.float64)
    cs[0] = 0.0
    np.cumsum(ch, axis=0, out=cs[1:])

    diag: dict[str, float] = {"sigma_hat_bg_med": float(np.median(sigma[1]))}

    for w, lims in scales:
        m = (cs[w:] - cs[:-w]) * (1.0 / float(w))
        step = _ramp_cancelled_step_3d(m, w)
        sigma_step = sigma * float(np.sqrt(2.0 / w))
        if _coherent_quorum_triggered(
            step, sigma_step, np.asarray(lims, dtype=np.float64), z_3roi, z_2roi
        ):
            diag["triggered_scale"] = float(w)
            return True, diag

    # Outer edge margins covered by smoothed W_edge=3 box mean (no 1-sample diff).
    w_min = min(w for w, _ in scales)
    e_idx = _edge_indices(t_len, w_edge, w_min)
    m_e = (cs[w_edge:, :3, :] - cs[:-w_edge, :3, :]) * (1.0 / float(w_edge))
    step_e = m_e[e_idx] - m_e[e_idx - w_edge]
    sigma_e = sigma[:3, :] * float(np.sqrt(2.0 / w_edge))
    if _coherent_quorum_triggered(
        step_e, sigma_e, np.asarray(edge_limits, dtype=np.float64), z_3roi, z_2roi
    ):
        diag["triggered_scale"] = float(w_edge)
        return True, diag

    diag["triggered_scale"] = 0.0
    return False, diag


def detect_awb_coherent_v2_dual(rgb: np.ndarray) -> tuple[bool, dict[str, float]]:
    """Iteration 2 Candidate A: Vectorized dual-scale (W=6, W=10) + W_edge=3 MAD coherent guard."""
    return _detect_awb_coherent_v2(
        rgb,
        scales=(
            (6, (0.022, 0.022, 0.035, 0.035)),
            (10, (0.020, 0.020, 0.032, 0.030)),
        ),
    )


def detect_awb_coherent_v2_single(rgb: np.ndarray) -> tuple[bool, dict[str, float]]:
    """Iteration 2 Candidate B: Simpler single-scale (W=7) + W_edge=3 MAD coherent guard."""
    return _detect_awb_coherent_v2(
        rgb,
        scales=((7, (0.022, 0.022, 0.035, 0.035)),),
    )


def preprocess_awb_window(
    pipeline: str,
    times: np.ndarray,
    colors: np.ndarray,
    *,
    duration: float = DEFAULT_WINDOW_SECONDS,
) -> PreprocessResult:
    """Run read-only macpulse.features.resample followed by the selected AWB guard."""
    if pipeline not in ALL_AWB_GUARD_PIPELINES:
        raise ValueError(f"Unknown AWB guard pipeline: {pipeline}")

    flags: set[str] = set()
    x = mac_features.resample(times, colors, flags, duration=duration)
    if x is None:
        return PreprocessResult(None, tuple(sorted(flags)), {})

    if pipeline == "mac_linear":
        return PreprocessResult(x, (), {})

    if pipeline == "awb_proto_1sample":
        triggered, diag = detect_awb_step(x)
    elif pipeline == "awb_median_short":
        triggered, diag = detect_awb_median_short(x)
    elif pipeline == "awb_trimmed_ramp":
        triggered, diag = detect_awb_trimmed_ramp(x)
    elif pipeline == "awb_dual_scale_box":
        triggered, diag = detect_awb_dual_scale_box(x)
    elif pipeline == "awb_multi_roi_coherent":
        triggered, diag = detect_awb_multi_roi_coherent(x)
    elif pipeline == "awb_hunting_tiered":
        triggered, diag = detect_awb_hunting_tiered(x)
    elif pipeline == "awb_coherent_v2_dual":
        triggered, diag = detect_awb_coherent_v2_dual(x)
    elif pipeline == "awb_coherent_v2_single":
        triggered, diag = detect_awb_coherent_v2_single(x)
    else:
        raise AssertionError(f"Unhandled pipeline: {pipeline}")

    if triggered:
        return PreprocessResult(None, ("awb_step",), diag)
    return PreprocessResult(x, (), diag)


def run_awb_pipeline(
    pipeline: str,
    times: np.ndarray,
    colors: np.ndarray,
    *,
    duration: float = DEFAULT_WINDOW_SECONDS,
    weights: np.ndarray | None = None,
) -> dict[str, Any]:
    """End-to-end mac_linear + AWB guard + read-only macpulse evaluation."""
    prep = preprocess_awb_window(pipeline, times, colors, duration=duration)
    if prep.rgb is None:
        return {
            "bpm": None,
            "pos_bpm": None,
            "quality": 0.0,
            "reasons": list(prep.flags),
            "awb_triggered": "awb_step" in prep.flags,
            "diagnostics": prep.diagnostics,
        }
    row = score_resampled_rgb(prep.rgb, weights=weights)
    row["awb_triggered"] = False
    row["diagnostics"] = prep.diagnostics
    return row
