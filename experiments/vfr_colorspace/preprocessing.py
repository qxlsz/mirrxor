"""Prototype monotonic resampling, gap-aware abstention, and AWB/color guards.

Imports macpulse.features and macpulse.fixtures read-only without modifying
production mac_app/ or macpulse/ modules. Uses NumPy only for runtime paths.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from macpulse import features as mac_features
from macpulse.fixtures import synthetic_ranker_weights

BPM = mac_features.BPM
GRID = mac_features.GRID
TILT = np.clip(BPM / 90.0, 0.4, 1.5).astype(np.float32)

# Pre-registered thresholds (locked in PROTOCOL.md).
DEFAULT_WINDOW_SECONDS = 20.0
GAP_SINGLE_LIMIT_S = 0.35
GAP_EXCESS_BASE_S = 0.12
GAP_EXCESS_SUM_LIMIT_S = 0.80
GAP_BURST_CUTOFF_S = 0.20
GAP_MAX_BURSTS = 2

AWB_HALF_WINDOW_SAMPLES = 24  # 0.8 s at 30 Hz
AWB_RATIO_STEP_LIMIT = 0.015  # 1.5% sustained log(R/G) or log(B/G) step
AWB_INSTANT_RATIO_LIMIT = 0.025  # 2.5% single-step log-ratio jump
AWB_LUMA_STEP_LIMIT = 0.030  # 3.0% sustained log(G) AE step
AWB_MIN_AGREEING_ROIS = 2

REFERENCE_SKIN_RGB = np.array([165.0, 122.0, 95.0], dtype=np.float64)

CANDIDATE_PIPELINES = (
    "uniform_index",
    "mac_linear",
    "mono_cubic",
    "gap_aware_linear",
    "gap_aware_cubic",
    "awb_guard_linear",
    "awb_guard_cubic",
    "awb_guard_color_norm",
)


@dataclass(frozen=True)
class PreprocessResult:
    """Output of a preprocessing + gating stage prior to feature extraction."""

    rgb: np.ndarray | None
    flags: tuple[str, ...]
    diagnostics: dict[str, float] = field(default_factory=dict)


def ycbcr_matrix(kr: float, kg: float, kb: float) -> np.ndarray:
    """Return exact 3x3 ITU-R RGB -> Y'CbCr matrix for luma weights (kr, kg, kb)."""
    if not np.isclose(kr + kg + kb, 1.0, atol=1e-9):
        raise ValueError("Luma weights must sum to 1.0")
    return np.array(
        [
            [kr, kg, kb],
            [-0.5 * kr / (1.0 - kb), -0.5 * kg / (1.0 - kb), 0.5],
            [0.5, -0.5 * kg / (1.0 - kr), -0.5 * kb / (1.0 - kr)],
        ],
        dtype=np.float64,
    )


BT601_RGB_TO_YCBCR = ycbcr_matrix(0.299, 0.587, 0.114)
BT709_RGB_TO_YCBCR = ycbcr_matrix(0.2126, 0.7152, 0.0722)
BT601_YCBCR_TO_RGB = np.linalg.inv(BT601_RGB_TO_YCBCR)
BT709_YCBCR_TO_RGB = np.linalg.inv(BT709_RGB_TO_YCBCR)

# Exact cross-matrix transforms when encoded with one standard and decoded with the other.
MATRIX_709_TO_601 = BT601_YCBCR_TO_RGB @ BT709_RGB_TO_YCBCR
MATRIX_601_TO_709 = BT709_YCBCR_TO_RGB @ BT601_RGB_TO_YCBCR


def apply_colorspace_mismatch(
    rgb: np.ndarray,
    encode_std: str,
    decode_std: str,
    *,
    encode_limited: bool = False,
    decode_limited: bool = False,
) -> np.ndarray:
    """Simulate Y'CbCr matrix and/or limited-vs-full range conversion mismatch."""
    enc = BT601_RGB_TO_YCBCR if encode_std == "bt601" else BT709_RGB_TO_YCBCR
    dec = BT601_YCBCR_TO_RGB if decode_std == "bt601" else BT709_YCBCR_TO_RGB
    flat = np.asarray(rgb, dtype=np.float64).reshape(-1, 3)
    ycbcr = flat @ enc.T  # Y in [0, 255], Cb/Cr in [-127.5, 127.5]
    if encode_limited:
        ycbcr = np.column_stack(
            [
                16.0 + (219.0 / 255.0) * ycbcr[:, 0],
                (224.0 / 255.0) * ycbcr[:, 1],
                (224.0 / 255.0) * ycbcr[:, 2],
            ]
        )
    if decode_limited:
        ycbcr = np.column_stack(
            [
                (ycbcr[:, 0] - 16.0) * (255.0 / 219.0),
                ycbcr[:, 1] * (255.0 / 224.0),
                ycbcr[:, 2] * (255.0 / 224.0),
            ]
        )
    out = ycbcr @ dec.T
    return np.clip(out, 0.0, 255.0).reshape(rgb.shape)


def _pchip_endpoint_slope(
    h0: float, h1: float, d0: np.ndarray, d1: np.ndarray
) -> np.ndarray:
    """Shape-preserving non-centered 3-point endpoint derivative (Fritsch-Carlson)."""
    slope = ((2.0 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
    same_sign_d0 = (slope * d0) > 0.0
    slope = np.where(same_sign_d0, slope, 0.0)
    sign_change = (d0 * d1) < 0.0
    too_steep = np.abs(slope) > 3.0 * np.abs(d0)
    slope = np.where(sign_change & too_steep, 3.0 * d0, slope)
    return slope


def pchip_interp_matrix(
    x_query: np.ndarray, x_obs: np.ndarray, y_obs: np.ndarray
) -> np.ndarray:
    """Vectorized Fritsch-Carlson monotone cubic Hermite interpolation.

    Parameters
    ----------
    x_query : (M,) array of query timestamps.
    x_obs : (N,) strictly increasing observed timestamps (N >= 2).
    y_obs : (N, K) observed values across K channels.

    Returns
    -------
    (M, K) interpolated values with endpoint clamping matching np.interp.
    """
    x_obs = np.asarray(x_obs, dtype=np.float64)
    y_obs = np.asarray(y_obs, dtype=np.float64)
    x_query = np.asarray(x_query, dtype=np.float64)
    n = len(x_obs)
    if n < 2:
        raise ValueError("pchip_interp_matrix requires at least 2 samples")
    h = np.diff(x_obs)
    if np.any(h <= 0.0):
        raise ValueError("x_obs must be strictly increasing")
    delta = np.diff(y_obs, axis=0) / h[:, None]

    if n == 2:
        slopes = np.vstack([delta[0], delta[0]])
    else:
        slopes = np.zeros_like(y_obs)
        # Interior points: weighted harmonic mean where adjacent slopes agree in sign.
        h_prev = h[:-1, None]
        h_next = h[1:, None]
        d_prev = delta[:-1]
        d_next = delta[1:]
        same = (d_prev * d_next) > 0.0
        w1 = 2.0 * h_next + h_prev
        w2 = h_next + 2.0 * h_prev
        # Safe division only where same is True.
        safe_prev = np.where(same, d_prev, 1.0)
        safe_next = np.where(same, d_next, 1.0)
        harmonic = (w1 + w2) / (w1 / safe_prev + w2 / safe_next)
        slopes[1:-1] = np.where(same, harmonic, 0.0)
        slopes[0] = _pchip_endpoint_slope(h[0], h[1], delta[0], delta[1])
        slopes[-1] = _pchip_endpoint_slope(h[-1], h[-2], delta[-1], delta[-2])

    xq = np.clip(x_query, x_obs[0], x_obs[-1])
    idx = np.clip(np.searchsorted(x_obs, xq, side="right") - 1, 0, n - 2)
    hi = h[idx][:, None]
    s = ((xq - x_obs[idx]) / h[idx])[:, None]
    s2 = s * s
    s3 = s2 * s

    h00 = 2.0 * s3 - 3.0 * s2 + 1.0
    h10 = (s3 - 2.0 * s2 + s) * hi
    h01 = -2.0 * s3 + 3.0 * s2
    h11 = (s3 - s2) * hi
    return h00 * y_obs[idx] + h10 * slopes[idx] + h01 * y_obs[idx + 1] + h11 * slopes[idx + 1]


def check_gap_budget(
    times_valid: np.ndarray,
    duration: float = DEFAULT_WINDOW_SECONDS,
    *,
    max_gap: float = GAP_SINGLE_LIMIT_S,
    excess_base: float = GAP_EXCESS_BASE_S,
    max_excess_sum: float = GAP_EXCESS_SUM_LIMIT_S,
    burst_cutoff: float = GAP_BURST_CUTOFF_S,
    max_bursts: int = GAP_MAX_BURSTS,
) -> tuple[bool, dict[str, float]]:
    """Evaluate single-gap, cumulative-excess-gap, and burst-count limits."""
    gaps = np.diff(np.r_[0.0, times_valid, duration])
    max_observed = float(gaps.max()) if len(gaps) else float(duration)
    excess_sum = float(np.maximum(0.0, gaps - excess_base).sum())
    burst_count = int(np.sum(gaps > burst_cutoff))
    rejected = (
        max_observed > max_gap
        or excess_sum > max_excess_sum
        or burst_count > max_bursts
    )
    return rejected, {
        "max_gap_s": max_observed,
        "excess_gap_sum_s": excess_sum,
        "burst_count": float(burst_count),
    }


def _max_agreeing_step(diffs: np.ndarray, min_agree: int) -> float:
    """Return largest step magnitude achieved with consistent sign across >= min_agree ROIs."""
    # diffs shape: (M, 3) for 3 ROIs.
    if diffs.size == 0:
        return 0.0
    # Positive agreement: sort descending along ROI axis, take the (min_agree-1)-th value.
    pos_sorted = np.sort(diffs, axis=1)[:, ::-1]
    pos_support = pos_sorted[:, min_agree - 1]
    neg_sorted = np.sort(-diffs, axis=1)[:, ::-1]
    neg_support = neg_sorted[:, min_agree - 1]
    best_pos = float(np.maximum(0.0, pos_support).max())
    best_neg = float(np.maximum(0.0, neg_support).max())
    return max(best_pos, best_neg)


def detect_awb_step(
    rgb: np.ndarray,
    *,
    half_window: int = AWB_HALF_WINDOW_SAMPLES,
    ratio_step_limit: float = AWB_RATIO_STEP_LIMIT,
    instant_ratio_limit: float = AWB_INSTANT_RATIO_LIMIT,
    luma_step_limit: float = AWB_LUMA_STEP_LIMIT,
    min_agreeing_rois: int = AWB_MIN_AGREEING_ROIS,
) -> tuple[bool, dict[str, float]]:
    """Detect abrupt mid-window AWB channel-ratio or AE luminance steps.

    Uses O(T) cumulative sums over two-sided 0.8 s windows on per-ROI
    ln(R/G), ln(B/G), and ln(G), requiring consistent sign across at least
    min_agreeing_rois facial regions.
    """
    safe = np.maximum(np.asarray(rgb, dtype=np.float64), 1.0)
    log_rgb = np.log(safe)  # (T, 3, 3)
    log_rg = log_rgb[:, :, 0] - log_rgb[:, :, 1]  # (T, 3)
    log_bg = log_rgb[:, :, 2] - log_rgb[:, :, 1]  # (T, 3)
    log_g = log_rgb[:, :, 1]  # (T, 3)

    t_len = safe.shape[0]
    w = half_window
    max_ratio_step = 0.0
    max_luma_step = 0.0
    if t_len >= 2 * w:
        def two_sided_diff(arr: np.ndarray) -> np.ndarray:
            cs = np.vstack([np.zeros((1, arr.shape[1])), np.cumsum(arr, axis=0)])
            pre = (cs[w : t_len - w + 1] - cs[0 : t_len - 2 * w + 1]) / w
            post = (cs[2 * w : t_len + 1] - cs[w : t_len - w + 1]) / w
            return post - pre

        diff_rg = two_sided_diff(log_rg)
        diff_bg = two_sided_diff(log_bg)
        diff_g = two_sided_diff(log_g)
        max_ratio_step = max(
            _max_agreeing_step(diff_rg, min_agreeing_rois),
            _max_agreeing_step(diff_bg, min_agreeing_rois),
        )
        max_luma_step = _max_agreeing_step(diff_g, min_agreeing_rois)

    inst_rg = np.diff(log_rg, axis=0)
    inst_bg = np.diff(log_bg, axis=0)
    max_instant_ratio = max(
        _max_agreeing_step(inst_rg, min_agreeing_rois),
        _max_agreeing_step(inst_bg, min_agreeing_rois),
    )

    triggered = (
        max_ratio_step > ratio_step_limit
        or max_instant_ratio > instant_ratio_limit
        or max_luma_step > luma_step_limit
    )
    return triggered, {
        "max_ratio_step": max_ratio_step,
        "max_instant_ratio_step": max_instant_ratio,
        "max_luma_step": max_luma_step,
    }


def normalize_static_color(
    rgb: np.ndarray, reference_rgb: np.ndarray = REFERENCE_SKIN_RGB
) -> np.ndarray:
    """Blind static per-channel mean alignment to a canonical skin whitepoint."""
    arr = np.asarray(rgb, dtype=np.float64)
    channel_means = np.maximum(arr.mean(axis=(0, 1)), 1.0)
    scale = reference_rgb / channel_means
    return np.clip(arr * scale[None, None, :], 1.0, 255.0)


def _mac_color_jump_triggered(rgb_600: np.ndarray) -> bool:
    """Exact replica of macpulse/features.py:resample's p95 color_jump check."""
    smooth = np.stack(
        [
            np.convolve(np.pad(a, 3, mode="reflect"), np.ones(7) / 7.0, "valid")
            for a in rgb_600.mean(1).T
        ],
        axis=1,
    )
    return bool(np.percentile(np.abs(np.diff(smooth, axis=0)), 95) > 3.0)


def preprocess_window(
    pipeline: str,
    times: np.ndarray,
    colors: np.ndarray,
    *,
    uniform_colors: np.ndarray | None = None,
    duration: float = DEFAULT_WINDOW_SECONDS,
) -> PreprocessResult:
    """Run a named candidate preprocessing pipeline on a single window.

    Parameters
    ----------
    pipeline : Name in CANDIDATE_PIPELINES.
    times : Monotonic relative timestamps in [0, duration) for timestamp methods.
    colors : (N, 3, 3) RGB ROI means aligned with `times`.
    uniform_colors : Optional (600, 3, 3) first-600-frame buffer for `uniform_index`.
    duration : Nominal window duration in seconds (20.0).
    """
    if pipeline not in CANDIDATE_PIPELINES:
        raise ValueError(f"Unknown pipeline: {pipeline}")

    flags: set[str] = set()
    diag: dict[str, float] = {}

    if pipeline == "uniform_index":
        src = colors if uniform_colors is None else uniform_colors
        if len(src) < 600:
            return PreprocessResult(None, ("short",), diag)
        x = np.asarray(src[:600], dtype=np.float64)
        if not np.isfinite(x).all():
            return PreprocessResult(None, ("face",), diag)
        if _mac_color_jump_triggered(x):
            return PreprocessResult(None, ("color_jump",), diag)
        return PreprocessResult(x, (), diag)

    if pipeline == "mac_linear":
        # Direct read-only call into production macpulse.features.resample!
        x = mac_features.resample(times, colors, flags, duration=duration)
        return PreprocessResult(x, tuple(sorted(flags)), diag)

    # Timestamp-based prototype pipelines share macpulse's base validity gates.
    valid = np.isfinite(colors).all((1, 2))
    if duration < 19.9:
        flags.add("short")
    if len(times) < 300:
        flags.add("low_fps")
    if len(times) == 0 or valid.sum() < 0.85 * len(times):
        flags.add("face")
    t_valid = np.asarray(times[valid], dtype=np.float64)
    c_valid = np.asarray(colors[valid], dtype=np.float64)
    if len(t_valid) < 2 or np.any(np.diff(t_valid) <= 0.0):
        flags.add("nonmonotonic")

    use_gap_aware = pipeline in (
        "gap_aware_linear",
        "gap_aware_cubic",
        "awb_guard_linear",
        "awb_guard_cubic",
        "awb_guard_color_norm",
    )
    if not flags:
        if use_gap_aware:
            gap_bad, gap_diag = check_gap_budget(t_valid, duration=duration)
            diag.update(gap_diag)
            if gap_bad:
                flags.add("burst_gap")
        else:
            max_gap = float(np.diff(np.r_[0.0, t_valid, duration]).max())
            diag["max_gap_s"] = max_gap
            if max_gap > 0.55:
                flags.add("gap")

    if flags:
        return PreprocessResult(None, tuple(sorted(flags)), diag)

    use_cubic = pipeline in ("mono_cubic", "gap_aware_cubic", "awb_guard_cubic")
    if use_cubic:
        x = pchip_interp_matrix(GRID, t_valid, c_valid.reshape(-1, 9)).reshape(600, 3, 3)
    else:
        x = np.stack(
            [np.interp(GRID, t_valid, v) for v in c_valid.reshape(-1, 9).T],
            axis=1,
        ).reshape(600, 3, 3)

    if _mac_color_jump_triggered(x):
        return PreprocessResult(None, ("color_jump",), diag)

    use_awb_guard = pipeline in (
        "awb_guard_linear",
        "awb_guard_cubic",
        "awb_guard_color_norm",
    )
    if use_awb_guard:
        awb_bad, awb_diag = detect_awb_step(x)
        diag.update(awb_diag)
        if awb_bad:
            return PreprocessResult(None, ("awb_step",), diag)

    if pipeline == "awb_guard_color_norm":
        x = normalize_static_color(x)

    return PreprocessResult(x, (), diag)


def balanced_multichannel_weights() -> np.ndarray:
    """Secondary analytic ranker weighting pooled POS, regional POS, CHROM, and color groups.

    Used strictly as a sensitivity check alongside macpulse's public
    synthetic_ranker_weights() to verify whether color/AWB conclusions depend
    on pooled-POS-only ranker indices.
    """
    w = np.zeros(35, dtype=np.float32)
    # 7 feature groups x 5 columns (sqrt_mean, sqrt_min, max, sqrt_agree, transform_col4).
    # Give balanced weight to pooled POS (g0), regional POS (g1), CHROM (g2), and color diffs (g4,g5,g6).
    for group_idx, group_weight in ((0, 0.25), (1, 0.25), (2, 0.25), (4, 0.10), (5, 0.08), (6, 0.07)):
        base = group_idx * 5
        w[base + 0] = np.float32(0.5 * group_weight)
        w[base + 4] = np.float32(0.5 * group_weight)
    return w


def score_resampled_rgb(
    rgb_600: np.ndarray, weights: np.ndarray | None = None
) -> dict[str, Any]:
    """Run exact read-only macpulse.features extraction, ranking, and decision gates."""
    w = synthetic_ranker_weights() if weights is None else np.asarray(weights, dtype=np.float32)
    inputs = mac_features.features(rgb_600)
    data = mac_features.transform(inputs)
    scores = (data[0].astype(np.float32) @ w) * TILT
    values = mac_features.measurements(data, scores)
    peak = float(scores.max())
    margin = peak - float(scores[np.abs(BPM - values[0]) > 10].max())
    row = mac_features.decide((values, peak, margin), mac_features.GATES)
    return row


def run_pipeline(
    pipeline: str,
    times: np.ndarray,
    colors: np.ndarray,
    *,
    uniform_colors: np.ndarray | None = None,
    duration: float = DEFAULT_WINDOW_SECONDS,
    weights: np.ndarray | None = None,
) -> dict[str, Any]:
    """End-to-end preprocessing + read-only macpulse evaluation for one window."""
    prep = preprocess_window(
        pipeline,
        times,
        colors,
        uniform_colors=uniform_colors,
        duration=duration,
    )
    if prep.rgb is None:
        return {
            "bpm": None,
            "pos_bpm": None,
            "quality": 0.0,
            "reasons": list(prep.flags),
            "diagnostics": prep.diagnostics,
        }
    row = score_resampled_rgb(prep.rgb, weights=weights)
    row["diagnostics"] = prep.diagnostics
    return row
