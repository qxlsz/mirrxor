"""Offline belt-reference adapter and asynchronous clock-alignment engine.

Pure Python standard library implementation (Python 3.9+) for aligning offline
asynchronous respiratory-belt logs against a master video monotonic clock
using physical co-registered sync bursts (outer affine fit + withheld midpoint
validation), plus two naive alignment baselines for fair comparison:
  1. affine_trigger_gated (adapter):
     Groups start/midpoint/end uneven tap bursts, fits
     `video_s = intercept + slope * (belt_s - belt_origin)` on outer bursts
     only, validates withheld midpoint residual + quantization uncertainty
     <= 100 ms, rejects missing/ambiguous triggers and clock resets, and
     extracts quality-gated 60 s belt reference rates
     `60 * (N - 1) / (t_last - t_first)` requiring N >= 3 breaths, no gaps
     > 100 ms, no dropped/flat/clipped spans, and full bracket coverage.
  2. naive_start_offset (naive comparator):
     Aligns by initial start offset assuming nominal unit clock slope (no
     drift fit, no withheld midpoint check, no trigger completeness gate,
     and no belt gap/dropout span rejection).
  3. naive_xcorr_align (forbidden signal-correlation comparator):
     Aligns by maximizing normalized cross-correlation between pooled video
     motion and belt waveform (violates blinded reference separation; tested
     explicitly to quantify silent nod decoy and drift failure modes).

Synthetic/offline analysis only. Makes no hardware, driver, firmware, or
clinical validation claims.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import mean, median
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from .estimator import _bandpass_smooth, _moving_average, _pearson, _std
except ImportError:
    from estimator import _bandpass_smooth, _moving_average, _pearson, _std


MIN_RESP_BPM = 6.0
MAX_RESP_BPM = 30.0
DEFAULT_MAX_MIDPOINT_ERROR_MS = 100.0
DEFAULT_MAX_BELT_GAP_S = 0.100
DEFAULT_DROPOUT_SPAN_S = 1.000
DEFAULT_MAX_PLAUSIBLE_DRIFT_PPM = 50000.0  # 5% ceiling catches bogus pairings


@dataclass(frozen=True)
class VideoStreamLog:
    """Offline video timing and visible sync-marker log (master clock)."""

    clock_domain: str
    fps_nominal: float
    frame_timestamps_s: Tuple[float, ...]
    sync_events_s: Tuple[float, ...]
    marker_uncertainty_ms: float = 5.0


@dataclass(frozen=True)
class BeltStreamLog:
    """Offline asynchronous respiratory-belt waveform and sync-marker log."""

    clock_domain: str
    nominal_hz: float
    sample_timestamps_s: Tuple[float, ...]
    force_values: Tuple[float, ...]
    sync_events_s: Tuple[float, ...]
    host_receive_timestamps_s: Optional[Tuple[float, ...]] = None
    clip_low: Optional[float] = None
    clip_high: Optional[float] = None


@dataclass(frozen=True)
class SyncFitResult:
    """Outcome of aligning a belt clock onto the master video clock."""

    method: str
    valid: bool
    reasons: Tuple[str, ...] = ()
    belt_origin_s: float = 0.0
    intercept_s: float = 0.0
    slope: float = 1.0
    drift_ppm: Optional[float] = None
    outer_span_s: Optional[float] = None
    predicted_uncorrected_end_error_ms: Optional[float] = None
    midpoint_max_residual_ms: Optional[float] = None
    uncertainty_ms: Optional[float] = None
    midpoint_bound_ms: Optional[float] = None
    bracket_video_start_s: Optional[float] = None
    bracket_video_end_s: Optional[float] = None
    burst_counts: Tuple[int, int] = (0, 0)
    transport_delay_ms: Optional[Dict[str, float]] = None

    def map_belt_to_video(self, belt_s: float) -> float:
        return self.intercept_s + self.slope * (belt_s - self.belt_origin_s)


@dataclass(frozen=True)
class BeltWindowReference:
    """Quality-gated belt respiratory-rate reference for one video window."""

    window_index: int
    start_s: float
    end_s: float
    valid: bool
    reference_bpm: Optional[float]
    breath_count: int
    onset_timestamps_video_s: Tuple[float, ...] = ()
    max_gap_ms: Optional[float] = None
    sample_coverage: float = 0.0
    reasons: Tuple[str, ...] = ()


@dataclass(frozen=True)
class SyncConfig:
    """Engineering gate parameters matching docs/reference-recorder.md and brief."""

    expected_taps_per_burst: int = 3
    burst_gap_s: float = 2.0
    interval_pattern_tol_s: float = 0.12
    max_midpoint_error_ms: float = DEFAULT_MAX_MIDPOINT_ERROR_MS
    max_plausible_drift_ppm: float = DEFAULT_MAX_PLAUSIBLE_DRIFT_PPM
    max_belt_gap_s: float = DEFAULT_MAX_BELT_GAP_S
    dropout_span_s: float = DEFAULT_DROPOUT_SPAN_S
    max_flat_span_s: float = 2.0
    max_edge_gap_s: float = 0.25
    min_sample_coverage: float = 0.85
    max_clip_fraction: float = 0.02
    min_belt_std: float = 0.02
    min_breaths_per_window: int = 3
    min_breath_span_fraction: float = 0.45
    min_bpm: float = MIN_RESP_BPM
    max_bpm: float = MAX_RESP_BPM


def _is_valid_clock_domain(domain: str) -> bool:
    cleaned = (domain or "").strip().lower()
    return bool(cleaned) and cleaned not in ("unknown", "unspecified", "none", "null")


def _group_bursts(events_s: Sequence[float], burst_gap_s: float) -> List[List[float]]:
    """Group sorted event timestamps into contiguous bursts separated by > burst_gap_s."""
    if not events_s:
        return []
    ordered = sorted(events_s)
    bursts: List[List[float]] = [[ordered[0]]]
    for ts in ordered[1:]:
        if ts - bursts[-1][-1] <= burst_gap_s:
            bursts[-1].append(ts)
        else:
            bursts.append([ts])
    return bursts


def _check_monotonic(timestamps_s: Sequence[float]) -> bool:
    for i in range(1, len(timestamps_s)):
        if timestamps_s[i] <= timestamps_s[i - 1]:
            return False
    return True


def _ols_affine(xs: Sequence[float], ys: Sequence[float]) -> Tuple[float, float]:
    """Ordinary least squares fit y = intercept + slope * x."""
    n = len(xs)
    if n < 2:
        return (ys[0] if ys else 0.0), 1.0
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 1e-12:
        return my, 1.0
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = my - slope * mx
    return intercept, slope


def _burst_pattern_matches(
    video_burst: Sequence[float],
    belt_burst: Sequence[float],
    tol_s: float,
) -> bool:
    """Verify relative inter-tap intervals within a burst agree between streams."""
    if len(video_burst) != len(belt_burst):
        return False
    if len(video_burst) <= 1:
        return True
    v_dts = [video_burst[i] - video_burst[i - 1] for i in range(1, len(video_burst))]
    b_dts = [belt_burst[i] - belt_burst[i - 1] for i in range(1, len(belt_burst))]
    return all(abs(vd - bd) <= tol_s for vd, bd in zip(v_dts, b_dts))


def _summarize_transport_delay(
    belt: BeltStreamLog,
    fit: SyncFitResult,
) -> Optional[Dict[str, float]]:
    """Compute host-receive minus mapped-sample transport delay diagnostics (ms)."""
    if belt.host_receive_timestamps_s is None:
        return None
    if len(belt.host_receive_timestamps_s) != len(belt.sample_timestamps_s):
        return None
    if not belt.sample_timestamps_s:
        return None
    delays_ms = sorted(
        (rx - fit.map_belt_to_video(ts)) * 1000.0
        for rx, ts in zip(belt.host_receive_timestamps_s, belt.sample_timestamps_s)
    )
    n = len(delays_ms)
    p95_idx = min(n - 1, int(math.ceil(0.95 * n)) - 1)
    return {
        "median_ms": round(median(delays_ms), 2),
        "p95_ms": round(delays_ms[p95_idx], 2),
        "max_ms": round(delays_ms[-1], 2),
        "min_ms": round(delays_ms[0], 2),
    }


def detect_belt_tap_events(
    sample_timestamps_s: Sequence[float],
    force_values: Sequence[float],
    nominal_hz: float,
    min_spike_slope: float = 18.0,
    min_sep_s: float = 0.25,
) -> Tuple[float, ...]:
    """Detect sharp mechanical tap transients on a belt force waveform.

    Uses a high-pass first-difference filter (breathing slope is ~0.5-3 units/s,
    whereas brief mechanical fingertip taps produce > 18 units/s impulses).
    """
    n = len(sample_timestamps_s)
    if n < 5 or len(force_values) != n or nominal_hz <= 0:
        return ()
    slopes: List[Tuple[int, float]] = []
    for i in range(1, n):
        dt = sample_timestamps_s[i] - sample_timestamps_s[i - 1]
        if dt <= 0 or dt > 0.25:
            continue
        slope = (force_values[i] - force_values[i - 1]) / dt
        if slope >= min_spike_slope:
            slopes.append((i, slope))
    if not slopes:
        return ()
    selected: List[int] = []
    for idx, _ in sorted(slopes, key=lambda x: -x[1]):
        ts = sample_timestamps_s[idx]
        if all(abs(ts - sample_timestamps_s[s]) >= min_sep_s for s in selected):
            selected.append(idx)
    selected.sort()
    return tuple(sample_timestamps_s[i] for i in selected)


def fit_affine_trigger_gated(
    video: VideoStreamLog,
    belt: BeltStreamLog,
    config: Optional[SyncConfig] = None,
) -> SyncFitResult:
    """Fit outer-burst affine clock map and validate against withheld midpoint burst."""
    cfg = config or SyncConfig()
    reasons: List[str] = []

    if not _is_valid_clock_domain(video.clock_domain) or not _is_valid_clock_domain(belt.clock_domain):
        reasons.append("unknown_clock_domain")
    if video.fps_nominal <= 0 or belt.nominal_hz <= 0:
        reasons.append("invalid_nominal_rate")
    if len(video.frame_timestamps_s) < 2 or not _check_monotonic(video.frame_timestamps_s):
        reasons.append("video_clock_nonmonotonic")
    if len(belt.sample_timestamps_s) < 2 or len(belt.sample_timestamps_s) != len(belt.force_values):
        reasons.append("invalid_belt_stream")
    elif not _check_monotonic(belt.sample_timestamps_s):
        reasons.append("belt_clock_reset_or_nonmonotonic")

    v_bursts = _group_bursts(video.sync_events_s, cfg.burst_gap_s)
    b_bursts = _group_bursts(belt.sync_events_s, cfg.burst_gap_s)

    if len(v_bursts) < 2 or len(b_bursts) < 2:
        reasons.append("missing_outer_triggers")
    elif len(v_bursts) == 2 and len(b_bursts) == 2:
        reasons.append("missing_midpoint_trigger")
    elif len(v_bursts) < 3 or len(b_bursts) < 3:
        reasons.append("missing_sync_burst")
    elif len(v_bursts) != len(b_bursts):
        reasons.append("ambiguous_trigger_match")

    if reasons:
        return SyncFitResult(
            method="affine_trigger_gated",
            valid=False,
            reasons=tuple(dict.fromkeys(reasons)),
            burst_counts=(len(v_bursts), len(b_bursts)),
        )

    # Verify each burst has expected tap count and matching uneven inter-tap pattern
    for vb, bb in zip(v_bursts, b_bursts):
        if len(vb) < cfg.expected_taps_per_burst or len(bb) < cfg.expected_taps_per_burst:
            reasons.append("missed_trigger_pulse")
        elif len(vb) > cfg.expected_taps_per_burst or len(bb) > cfg.expected_taps_per_burst:
            reasons.append("ambiguous_trigger_match")
        elif not _burst_pattern_matches(vb, bb, cfg.interval_pattern_tol_s):
            reasons.append("ambiguous_trigger_match")

    if reasons:
        return SyncFitResult(
            method="affine_trigger_gated",
            valid=False,
            reasons=tuple(dict.fromkeys(reasons)),
            burst_counts=(len(v_bursts), len(b_bursts)),
        )

    # Fit affine map using ONLY outer bursts (first and last)
    outer_v = list(v_bursts[0]) + list(v_bursts[-1])
    outer_b = list(b_bursts[0]) + list(b_bursts[-1])
    belt_origin_s = outer_b[0]
    outer_b_rel = [t - belt_origin_s for t in outer_b]
    outer_span_s = outer_b[-1] - outer_b[0]
    if outer_span_s <= 10.0:
        return SyncFitResult(
            method="affine_trigger_gated",
            valid=False,
            reasons=("short_sync_bracket",),
            burst_counts=(len(v_bursts), len(b_bursts)),
        )

    intercept_s, slope = _ols_affine(outer_b_rel, outer_v)
    drift_ppm = (slope - 1.0) * 1e6
    if slope <= 0.0 or abs(drift_ppm) > cfg.max_plausible_drift_ppm:
        return SyncFitResult(
            method="affine_trigger_gated",
            valid=False,
            reasons=("implausible_clock_drift",),
            belt_origin_s=belt_origin_s,
            intercept_s=intercept_s,
            slope=slope,
            drift_ppm=round(drift_ppm, 2),
            outer_span_s=round(outer_span_s, 3),
            burst_counts=(len(v_bursts), len(b_bursts)),
        )

    # Evaluate withheld middle burst(s) independently
    mid_residuals_ms: List[float] = []
    for vb, bb in zip(v_bursts[1:-1], b_bursts[1:-1]):
        for vt, bt in zip(vb, bb):
            v_pred = intercept_s + slope * (bt - belt_origin_s)
            mid_residuals_ms.append(abs(v_pred - vt) * 1000.0)

    max_mid_res_ms = max(mid_residuals_ms)
    uncertainty_ms = (
        (0.5 / video.fps_nominal) * 1000.0
        + (0.5 / belt.nominal_hz) * 1000.0
        + max(0.0, video.marker_uncertainty_ms)
    )
    midpoint_bound_ms = max_mid_res_ms + uncertainty_ms
    uncorrected_end_err_ms = abs(slope - 1.0) * outer_span_s * 1000.0

    valid = midpoint_bound_ms <= cfg.max_midpoint_error_ms
    final_reasons = () if valid else ("midpoint_residual_exceeded",)

    prelim = SyncFitResult(
        method="affine_trigger_gated",
        valid=valid,
        reasons=final_reasons,
        belt_origin_s=belt_origin_s,
        intercept_s=intercept_s,
        slope=slope,
        drift_ppm=round(drift_ppm, 2),
        outer_span_s=round(outer_span_s, 3),
        predicted_uncorrected_end_error_ms=round(uncorrected_end_err_ms, 2),
        midpoint_max_residual_ms=round(max_mid_res_ms, 2),
        uncertainty_ms=round(uncertainty_ms, 2),
        midpoint_bound_ms=round(midpoint_bound_ms, 2),
        bracket_video_start_s=v_bursts[0][-1],
        bracket_video_end_s=v_bursts[-1][0],
        burst_counts=(len(v_bursts), len(b_bursts)),
    )
    delay_stats = _summarize_transport_delay(belt, prelim)
    return SyncFitResult(
        method=prelim.method,
        valid=prelim.valid,
        reasons=prelim.reasons,
        belt_origin_s=prelim.belt_origin_s,
        intercept_s=prelim.intercept_s,
        slope=prelim.slope,
        drift_ppm=prelim.drift_ppm,
        outer_span_s=prelim.outer_span_s,
        predicted_uncorrected_end_error_ms=prelim.predicted_uncorrected_end_error_ms,
        midpoint_max_residual_ms=prelim.midpoint_max_residual_ms,
        uncertainty_ms=prelim.uncertainty_ms,
        midpoint_bound_ms=prelim.midpoint_bound_ms,
        bracket_video_start_s=prelim.bracket_video_start_s,
        bracket_video_end_s=prelim.bracket_video_end_s,
        burst_counts=prelim.burst_counts,
        transport_delay_ms=delay_stats,
    )


def fit_naive_start_offset(
    video: VideoStreamLog,
    belt: BeltStreamLog,
) -> SyncFitResult:
    """Naive alignment baseline: single start anchor with nominal slope=1.0, no gates.

    Matches the common ad hoc pattern of anchoring the start of the belt log
    (first trigger if present, otherwise first sample timestamp) to the video
    start without fitting clock drift, checking a withheld midpoint, or
    rejecting missing/corrupted triggers.
    """
    if not video.frame_timestamps_s or not belt.sample_timestamps_s:
        return SyncFitResult(method="naive_start_offset", valid=False, reasons=("empty_stream",))

    if video.sync_events_s and belt.sync_events_s:
        v0 = min(video.sync_events_s)
        b0 = min(belt.sync_events_s)
    else:
        v0 = video.frame_timestamps_s[0]
        b0 = belt.sample_timestamps_s[0]

    v_bursts = _group_bursts(video.sync_events_s, 2.0)
    b_bursts = _group_bursts(belt.sync_events_s, 2.0)
    # Diagnostics only (naive baseline never rejects on midpoint residual)
    mid_res_ms: Optional[float] = None
    if len(v_bursts) >= 3 and len(b_bursts) >= 3 and len(v_bursts) == len(b_bursts):
        res: List[float] = []
        for vb, bb in zip(v_bursts[1:-1], b_bursts[1:-1]):
            for vt, bt in zip(vb, bb):
                res.append(abs((v0 + (bt - b0)) - vt) * 1000.0)
        if res:
            mid_res_ms = round(max(res), 2)

    return SyncFitResult(
        method="naive_start_offset",
        valid=True,
        reasons=(),
        belt_origin_s=b0,
        intercept_s=v0,
        slope=1.0,
        drift_ppm=0.0,
        midpoint_max_residual_ms=mid_res_ms,
        bracket_video_start_s=video.frame_timestamps_s[0],
        bracket_video_end_s=video.frame_timestamps_s[-1],
        burst_counts=(len(v_bursts), len(b_bursts)),
    )


def _resample_linear(
    timestamps_s: Sequence[float],
    values: Sequence[float],
    grid_s: Sequence[float],
) -> List[float]:
    """Piecewise-linear interpolation onto a uniform time grid."""
    n = len(timestamps_s)
    if n == 0 or not grid_s:
        return [0.0] * len(grid_s)
    out: List[float] = []
    j = 0
    for t in grid_s:
        while j + 1 < n and timestamps_s[j + 1] < t:
            j += 1
        if t <= timestamps_s[0]:
            out.append(values[0])
        elif j + 1 >= n or t >= timestamps_s[-1]:
            out.append(values[-1])
        else:
            t0, t1 = timestamps_s[j], timestamps_s[j + 1]
            dt = t1 - t0
            if dt <= 1e-12:
                out.append(values[j])
            else:
                alpha = (t - t0) / dt
                out.append(values[j] + alpha * (values[j + 1] - values[j]))
    return out


def fit_naive_xcorr_align(
    video: VideoStreamLog,
    belt: BeltStreamLog,
    video_motion_trace: Sequence[float],
    max_lag_s: float = 12.0,
    lag_step_s: float = 0.20,
    grid_hz: float = 5.0,
) -> SyncFitResult:
    """Forbidden signal-agreement comparator: maximize video-to-belt correlation.

    First aligns session starts roughly, then searches a constant lag shift
    `tau in [-max_lag_s, +max_lag_s]` maximizing Pearson correlation between
    bandpassed video motion and bandpassed belt waveform. Intentionally omits
    external trigger validation and drift regression to expose leakage and
    silent-nod-decoy failure modes.
    """
    if (
        len(video.frame_timestamps_s) < 30
        or len(video_motion_trace) != len(video.frame_timestamps_s)
        or len(belt.sample_timestamps_s) < 30
    ):
        return SyncFitResult(method="naive_xcorr_align", valid=False, reasons=("empty_stream",))

    v0 = video.frame_timestamps_s[0]
    b0 = belt.sample_timestamps_s[0]
    duration_s = min(
        video.frame_timestamps_s[-1] - v0,
        belt.sample_timestamps_s[-1] - b0,
    )
    if duration_s <= 2.0 * max_lag_s + 10.0:
        return fit_naive_start_offset(video, belt)

    n_grid = int(round(duration_s * grid_hz))
    v_grid_s = [v0 + i / grid_hz for i in range(n_grid)]
    b_grid_s = [b0 + i / grid_hz for i in range(n_grid)]

    v_sig = _bandpass_smooth(
        _resample_linear(video.frame_timestamps_s, video_motion_trace, v_grid_s),
        grid_hz,
    )
    b_sig = _bandpass_smooth(
        _resample_linear(belt.sample_timestamps_s, belt.force_values, b_grid_s),
        grid_hz,
    )

    step_samples = max(1, int(round(lag_step_s * grid_hz)))
    max_samples = int(round(max_lag_s * grid_hz))
    best_corr = -2.0
    best_lag_samples = 0
    for lag in range(-max_samples, max_samples + 1, step_samples):
        if lag >= 0:
            va = v_sig[lag:]
            ba = b_sig[: len(b_sig) - lag]
        else:
            va = v_sig[: len(v_sig) + lag]
            ba = b_sig[-lag:]
        c = _pearson(va, ba)
        if c > best_corr:
            best_corr = c
            best_lag_samples = lag

    best_tau_s = best_lag_samples / grid_hz
    intercept_s = v0 + best_tau_s
    return SyncFitResult(
        method="naive_xcorr_align",
        valid=True,
        reasons=(),
        belt_origin_s=b0,
        intercept_s=intercept_s,
        slope=1.0,
        drift_ppm=0.0,
        bracket_video_start_s=video.frame_timestamps_s[0],
        bracket_video_end_s=video.frame_timestamps_s[-1],
    )


def _detect_belt_inspiratory_onsets(
    timestamps_s: Sequence[float],
    force_values: Sequence[float],
    nominal_hz: float,
) -> List[float]:
    """Detect unambiguous inspiratory upstroke onsets on a belt effort waveform.

    Works on both symmetric quiet-rest breathing and asymmetric sawtooth speech
    breathing by detecting sustained positive-slope inspiratory velocity bursts
    paired with local amplitude prominence.
    """
    n = len(timestamps_s)
    if n < 20:
        return []
    # Resample onto a uniform 10 Hz grid inside the window so velocity thresholds
    # are independent of belt sampling rate (20-500 Hz).
    grid_hz = 10.0
    t_start = timestamps_s[0]
    t_end = timestamps_s[-1]
    span_s = t_end - t_start
    if span_s < 5.0:
        return []
    m = int(round(span_s * grid_hz)) + 1
    grid_t = [t_start + i / grid_hz for i in range(m)]
    uniform = _resample_linear(timestamps_s, force_values, grid_t)
    filtered = _bandpass_smooth(uniform, grid_hz)
    sig_std = _std(filtered)
    if sig_std < 1e-4:
        return []

    sm = _moving_average(filtered, max(1, int(round(grid_hz * 0.20))))
    stride = max(1, int(round(grid_hz * 0.25)))
    vel = [0.0] * m
    for i in range(stride, m):
        vel[i] = (sm[i] - sm[i - stride]) / (stride / grid_hz)

    pos_vel = sorted(v for v in vel if v > 0.0)
    if len(pos_vel) < 10:
        return []
    q75 = pos_vel[int(0.75 * (len(pos_vel) - 1))]
    q95 = pos_vel[int(0.95 * (len(pos_vel) - 1))]
    vel_thresh = max(0.25 * sig_std, 0.36 * q95, 0.80 * q75)

    min_sep = max(2, int(round(grid_hz * 1.8)))
    look = max(2, int(round(grid_hz * 0.35)))
    candidates: List[Tuple[int, float]] = []
    for i in range(look, m - look):
        v = vel[i]
        if v < vel_thresh:
            continue
        if all(v >= vel[j] for j in range(i - look, i + look + 1)):
            pre_lo = max(0, i - int(round(grid_hz * 0.8)))
            post_hi = min(m, i + int(round(grid_hz * 1.0)))
            excursion = max(sm[i:post_hi]) - min(sm[pre_lo : i + 1])
            if excursion >= 0.45 * sig_std:
                candidates.append((i, v))

    selected: List[int] = []
    for idx, _ in sorted(candidates, key=lambda x: -x[1]):
        if all(abs(idx - s) >= min_sep for s in selected):
            selected.append(idx)
    selected.sort()
    return [grid_t[i] for i in selected]


def _max_flat_span_s(
    timestamps_s: Sequence[float],
    values: Sequence[float],
    eps: float = 1e-4,
) -> float:
    """Return longest contiguous duration (seconds) where values stay frozen/flat."""
    if len(timestamps_s) < 2:
        return 0.0
    max_span = 0.0
    run_start = timestamps_s[0]
    for i in range(1, len(timestamps_s)):
        if abs(values[i] - values[i - 1]) <= eps:
            span = timestamps_s[i] - run_start
            if span > max_span:
                max_span = span
        else:
            run_start = timestamps_s[i]
    return max_span


def extract_belt_window_reference(
    belt: BeltStreamLog,
    sync_fit: SyncFitResult,
    window_index: int,
    start_s: float,
    end_s: float,
    config: Optional[SyncConfig] = None,
    enforce_gates: bool = True,
) -> BeltWindowReference:
    """Extract belt reference BPM for one video window [start_s, end_s].

    When `enforce_gates=True` (adapter mode), applies all sync, bracket,
    gap/dropout, flat-span, clipping, and minimum-breath gates.
    When `enforce_gates=False` (naive mode), skips gap/span/clipping/bracket
    gates so naive alignment's bias under dropped spans can be quantified.
    """
    cfg = config or SyncConfig()
    duration_s = end_s - start_s
    if duration_s <= 0.0:
        return BeltWindowReference(
            window_index=window_index,
            start_s=start_s,
            end_s=end_s,
            valid=False,
            reference_bpm=None,
            breath_count=0,
            reasons=("invalid_window",),
        )

    if enforce_gates and not sync_fit.valid:
        return BeltWindowReference(
            window_index=window_index,
            start_s=start_s,
            end_s=end_s,
            valid=False,
            reference_bpm=None,
            breath_count=0,
            reasons=("sync_unverified",) + sync_fit.reasons,
        )

    reasons: List[str] = []
    if enforce_gates:
        if (
            sync_fit.bracket_video_start_s is not None
            and sync_fit.bracket_video_end_s is not None
            and (
                start_s < sync_fit.bracket_video_start_s - 0.5
                or end_s > sync_fit.bracket_video_end_s + 0.5
            )
        ):
            reasons.append("outside_sync_bracket")

    # Map belt samples into video clock and slice [start_s, end_s]
    win_t: List[float] = []
    win_v: List[float] = []
    for bt, fv in zip(belt.sample_timestamps_s, belt.force_values):
        vt = sync_fit.map_belt_to_video(bt)
        if start_s <= vt <= end_s:
            win_t.append(vt)
            win_v.append(fv)

    expected_samples = max(1.0, duration_s * belt.nominal_hz)
    coverage = min(1.0, len(win_t) / expected_samples)

    if len(win_t) < 20:
        return BeltWindowReference(
            window_index=window_index,
            start_s=start_s,
            end_s=end_s,
            valid=False,
            reference_bpm=None,
            breath_count=0,
            sample_coverage=round(coverage, 3),
            reasons=tuple(dict.fromkeys(reasons + ["belt_dropout_span"])),
        )

    dts = [win_t[i] - win_t[i - 1] for i in range(1, len(win_t))]
    max_gap_s = max(dts)
    max_gap_ms = round(max_gap_s * 1000.0, 2)

    if enforce_gates:
        if any(dt <= 0.0 for dt in dts):
            reasons.append("belt_clock_nonmonotonic")
        if (win_t[0] - start_s) > cfg.max_edge_gap_s or (end_s - win_t[-1]) > cfg.max_edge_gap_s:
            reasons.append("belt_span_incomplete")
        if max_gap_s > cfg.max_belt_gap_s:
            reasons.append("belt_gap_exceeded")
        if max_gap_s > cfg.dropout_span_s or coverage < cfg.min_sample_coverage:
            reasons.append("belt_dropout_span")
        if _max_flat_span_s(win_t, win_v) > cfg.max_flat_span_s:
            reasons.append("belt_flat_span")
        if belt.clip_low is not None or belt.clip_high is not None:
            clipped = 0
            for v in win_v:
                if (belt.clip_low is not None and v <= belt.clip_low + 1e-6) or (
                    belt.clip_high is not None and v >= belt.clip_high - 1e-6
                ):
                    clipped += 1
            if clipped / len(win_v) > cfg.max_clip_fraction:
                reasons.append("belt_clipping")
        if _std(win_v) < cfg.min_belt_std:
            reasons.append("belt_flatline")

        if reasons:
            return BeltWindowReference(
                window_index=window_index,
                start_s=start_s,
                end_s=end_s,
                valid=False,
                reference_bpm=None,
                breath_count=0,
                max_gap_ms=max_gap_ms,
                sample_coverage=round(coverage, 3),
                reasons=tuple(dict.fromkeys(reasons)),
            )

    onsets = _detect_belt_inspiratory_onsets(win_t, win_v, belt.nominal_hz)
    min_breaths = cfg.min_breaths_per_window if enforce_gates else 2
    if len(onsets) < min_breaths:
        return BeltWindowReference(
            window_index=window_index,
            start_s=start_s,
            end_s=end_s,
            valid=False,
            reference_bpm=None,
            breath_count=len(onsets),
            onset_timestamps_video_s=tuple(round(t, 3) for t in onsets),
            max_gap_ms=max_gap_ms,
            sample_coverage=round(coverage, 3),
            reasons=("belt_insufficient_breaths",),
        )

    span_s = onsets[-1] - onsets[0]
    if span_s <= 0.0:
        return BeltWindowReference(
            window_index=window_index,
            start_s=start_s,
            end_s=end_s,
            valid=False,
            reference_bpm=None,
            breath_count=len(onsets),
            max_gap_ms=max_gap_ms,
            sample_coverage=round(coverage, 3),
            reasons=("belt_insufficient_breaths",),
        )

    if enforce_gates and span_s < cfg.min_breath_span_fraction * duration_s:
        return BeltWindowReference(
            window_index=window_index,
            start_s=start_s,
            end_s=end_s,
            valid=False,
            reference_bpm=None,
            breath_count=len(onsets),
            onset_timestamps_video_s=tuple(round(t, 3) for t in onsets),
            max_gap_ms=max_gap_ms,
            sample_coverage=round(coverage, 3),
            reasons=("belt_sparse_breaths",),
        )

    bpm = 60.0 * (len(onsets) - 1) / span_s
    if enforce_gates and (bpm < cfg.min_bpm or bpm > cfg.max_bpm):
        return BeltWindowReference(
            window_index=window_index,
            start_s=start_s,
            end_s=end_s,
            valid=False,
            reference_bpm=None,
            breath_count=len(onsets),
            onset_timestamps_video_s=tuple(round(t, 3) for t in onsets),
            max_gap_ms=max_gap_ms,
            sample_coverage=round(coverage, 3),
            reasons=("belt_out_of_band_rate",),
        )

    return BeltWindowReference(
        window_index=window_index,
        start_s=start_s,
        end_s=end_s,
        valid=True,
        reference_bpm=round(bpm, 2),
        breath_count=len(onsets),
        onset_timestamps_video_s=tuple(round(t, 3) for t in onsets),
        max_gap_ms=max_gap_ms,
        sample_coverage=round(coverage, 3),
        reasons=(),
    )


def align_session_windows(
    video: VideoStreamLog,
    belt: BeltStreamLog,
    windows: Sequence[Tuple[float, float]],
    method: str = "affine_trigger_gated",
    config: Optional[SyncConfig] = None,
    video_motion_trace: Optional[Sequence[float]] = None,
) -> Dict[str, Any]:
    """Run offline alignment and extract per-window belt references.

    Supported methods:
      - "affine_trigger_gated": outer-burst affine fit + midpoint gate + belt QC
      - "naive_start_offset": single start anchor, unit slope, ungated belt
      - "naive_xcorr_align": video-belt cross-correlation lag, ungated belt
    """
    cfg = config or SyncConfig()
    if method == "affine_trigger_gated":
        fit = fit_affine_trigger_gated(video, belt, config=cfg)
        enforce_gates = True
    elif method == "naive_start_offset":
        fit = fit_naive_start_offset(video, belt)
        enforce_gates = False
    elif method == "naive_xcorr_align":
        if video_motion_trace is None:
            raise ValueError("video_motion_trace is required for naive_xcorr_align")
        fit = fit_naive_xcorr_align(video, belt, video_motion_trace=video_motion_trace)
        enforce_gates = False
    else:
        raise ValueError(f"Unknown alignment method: {method}")

    refs = [
        extract_belt_window_reference(
            belt=belt,
            sync_fit=fit,
            window_index=idx,
            start_s=w_start,
            end_s=w_end,
            config=cfg,
            enforce_gates=enforce_gates,
        )
        for idx, (w_start, w_end) in enumerate(windows)
    ]

    return {
        "schema": "mirrxor-respiration-belt-sync/1",
        "method": method,
        "sync_fit": fit,
        "windows": refs,
    }


def is_decoy_lock(
    pred_bpm: Optional[float],
    true_belt_bpm: Optional[float],
    decoy_bpm: Optional[float],
    decoy_tol_bpm: float = 1.5,
    min_separation_bpm: float = 3.0,
) -> bool:
    """Block D decoy-lock rule from experiments/respiration/README.md Section 5.

    Returns True iff the estimator emitted a non-null rate within +/-1.5 bpm of
    the decoy nod frequency while true belt RR differs by >= 3.0 bpm.
    """
    if pred_bpm is None or true_belt_bpm is None or decoy_bpm is None:
        return False
    if abs(true_belt_bpm - decoy_bpm) < min_separation_bpm:
        return False
    return abs(pred_bpm - decoy_bpm) <= decoy_tol_bpm


def session_from_dict(payload: Dict[str, Any]) -> Tuple[VideoStreamLog, BeltStreamLog, List[Tuple[float, float]]]:
    """Parse an offline JSON-compatible dict into typed stream logs and windows."""
    v = payload["video"]
    b = payload["belt"]
    video = VideoStreamLog(
        clock_domain=str(v.get("clock_domain", "")),
        fps_nominal=float(v["fps_nominal"]),
        frame_timestamps_s=tuple(float(x) for x in v["frame_timestamps_s"]),
        sync_events_s=tuple(float(x) for x in v.get("sync_events_s", ())),
        marker_uncertainty_ms=float(v.get("marker_uncertainty_ms", 5.0)),
    )
    host_rx = b.get("host_receive_timestamps_s")
    belt = BeltStreamLog(
        clock_domain=str(b.get("clock_domain", "")),
        nominal_hz=float(b["nominal_hz"]),
        sample_timestamps_s=tuple(float(x) for x in b["sample_timestamps_s"]),
        force_values=tuple(float(x) for x in b["force_values"]),
        sync_events_s=tuple(float(x) for x in b.get("sync_events_s", ())),
        host_receive_timestamps_s=tuple(float(x) for x in host_rx) if host_rx is not None else None,
        clip_low=float(b["clip_low"]) if b.get("clip_low") is not None else None,
        clip_high=float(b["clip_high"]) if b.get("clip_high") is not None else None,
    )
    windows = [(float(w[0]), float(w[1])) for w in payload.get("windows", ())]
    return video, belt, windows


def alignment_to_dict(result: Dict[str, Any]) -> Dict[str, Any]:
    """Serialize alignment result to a waveform-free JSON-safe summary dict."""
    fit: SyncFitResult = result["sync_fit"]
    windows: Sequence[BeltWindowReference] = result["windows"]
    return {
        "schema": result["schema"],
        "method": result["method"],
        "sync_fit": {
            "method": fit.method,
            "valid": fit.valid,
            "reasons": list(fit.reasons),
            "slope": round(fit.slope, 9),
            "drift_ppm": fit.drift_ppm,
            "outer_span_s": fit.outer_span_s,
            "predicted_uncorrected_end_error_ms": fit.predicted_uncorrected_end_error_ms,
            "midpoint_max_residual_ms": fit.midpoint_max_residual_ms,
            "uncertainty_ms": fit.uncertainty_ms,
            "midpoint_bound_ms": fit.midpoint_bound_ms,
            "burst_counts": list(fit.burst_counts),
            "transport_delay_ms": fit.transport_delay_ms,
        },
        "windows": [
            {
                "window_index": w.window_index,
                "start_s": w.start_s,
                "end_s": w.end_s,
                "valid": w.valid,
                "reference_bpm": w.reference_bpm,
                "breath_count": w.breath_count,
                "max_gap_ms": w.max_gap_ms,
                "sample_coverage": w.sample_coverage,
                "reasons": list(w.reasons),
            }
            for w in windows
        ],
    }

