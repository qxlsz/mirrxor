"""Sparse Apple Watch HR alignment and window-aggregation primitives.

Designed for MirrXor Sprint 01 Trial 4/200 (`experiments/sparse-watch/`).
Pure Python standard library implementation with explicit anti-leakage rules:
never optimize lag against held-out rPPG test windows.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import mean
from typing import Iterable, List, Optional, Sequence, Tuple

OPTICAL_MIN_BPM = 30.0
OPTICAL_MAX_BPM = 210.0


@dataclass(frozen=True)
class WatchSample:
    """Single heart rate observation exported from HealthKit / HKLiveWorkoutBuilder."""

    watch_time_s: float
    bpm: float
    motion_context: str = "notSet"  # "sedentary" | "active" | "notSet"
    creation_delay_s: float = 0.0


@dataclass(frozen=True)
class ClockFit:
    """Affine mapping t_host = offset_s + slope * t_watch from outer physical markers."""

    offset_s: float
    slope: float
    drift_ppm: float
    max_outer_residual_ms: float

    def to_host(self, watch_time_s: float) -> float:
        return self.offset_s + self.slope * watch_time_s


@dataclass(frozen=True)
class MidpointAudit:
    """Independent clock verification using withheld midpoint markers."""

    max_residual_ms: float
    mean_residual_ms: float
    threshold_ms: float
    passed: bool


@dataclass(frozen=True)
class WindowEstimate:
    """Aligned reference BPM estimate for one host video window [start_s, end_s]."""

    start_s: float
    end_s: float
    bpm: Optional[float]
    n_samples: int
    max_gap_s: Optional[float]
    span_fraction: float
    reasons: str


def fit_affine_clock(marker_pairs: Sequence[Tuple[float, float]]) -> ClockFit:
    """Fit t_host = offset_s + slope * t_watch via OLS on outer marker pairs."""
    if len(marker_pairs) < 2:
        raise ValueError("At least 2 marker pairs are required for an affine clock fit.")
    xs = [float(w) for w, _ in marker_pairs]
    ys = [float(h) for _, h in marker_pairs]
    mx = mean(xs)
    my = mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0.0:
        raise ValueError("Marker watch timestamps must span a nonzero interval.")
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx
    offset_s = my - slope * mx
    drift_ppm = (slope - 1.0) * 1e6
    residuals_ms = [abs((offset_s + slope * x) - y) * 1000.0 for x, y in zip(xs, ys)]
    return ClockFit(
        offset_s=offset_s,
        slope=slope,
        drift_ppm=drift_ppm,
        max_outer_residual_ms=max(residuals_ms),
    )


def verify_midpoint_residual(
    clock_fit: ClockFit,
    midpoint_pairs: Sequence[Tuple[float, float]],
    max_residual_ms: float = 100.0,
) -> MidpointAudit:
    """Verify an affine clock fit on withheld midpoint physical markers."""
    if not midpoint_pairs:
        return MidpointAudit(
            max_residual_ms=float("inf"),
            mean_residual_ms=float("inf"),
            threshold_ms=max_residual_ms,
            passed=False,
        )
    residuals_ms = [
        abs(clock_fit.to_host(float(w)) - float(h)) * 1000.0
        for w, h in midpoint_pairs
    ]
    worst = max(residuals_ms)
    return MidpointAudit(
        max_residual_ms=worst,
        mean_residual_ms=mean(residuals_ms),
        threshold_ms=max_residual_ms,
        passed=worst <= max_residual_ms,
    )


def _trapezoid_mean(points: Sequence[Tuple[float, float]]) -> float:
    """Time-weighted trapezoidal mean across sorted (time_s, value) samples."""
    if not points:
        raise ValueError("Cannot compute trapezoidal mean of empty sequence.")
    if len(points) == 1:
        return points[0][1]
    span = points[-1][0] - points[0][0]
    if span <= 0.0:
        return mean(v for _, v in points)
    area = 0.0
    for (t0, v0), (t1, v1) in zip(points[:-1], points[1:]):
        area += 0.5 * (v0 + v1) * (t1 - t0)
    return area / span


def align_nearest_wallclock(
    samples: Sequence[WatchSample],
    windows: Sequence[Tuple[float, float]],
    max_distance_s: float = 600.0,
) -> List[WindowEstimate]:
    """Closest baseline A: uncalibrated wall-clock nearest-sample join."""
    valid = sorted(
        (s for s in samples if OPTICAL_MIN_BPM <= s.bpm <= OPTICAL_MAX_BPM),
        key=lambda s: s.watch_time_s,
    )
    out: List[WindowEstimate] = []
    for w0, w1 in windows:
        mid = 0.5 * (w0 + w1)
        if not valid:
            out.append(WindowEstimate(w0, w1, None, 0, None, 0.0, "no_samples"))
            continue
        best = min(valid, key=lambda s: abs(s.watch_time_s - mid))
        dist = abs(best.watch_time_s - mid)
        if dist > max_distance_s:
            out.append(WindowEstimate(w0, w1, None, 0, dist, 0.0, "beyond_tolerance"))
        else:
            out.append(WindowEstimate(w0, w1, best.bpm, 1, dist, 0.0, ""))
    return out


def align_linear_interp_wallclock(
    samples: Sequence[WatchSample],
    windows: Sequence[Tuple[float, float]],
    step_s: float = 1.0,
) -> List[WindowEstimate]:
    """Closest baseline B: uncalibrated wall-clock unrestricted 1 Hz linear interpolation."""
    valid = sorted(
        (s for s in samples if OPTICAL_MIN_BPM <= s.bpm <= OPTICAL_MAX_BPM),
        key=lambda s: s.watch_time_s,
    )
    out: List[WindowEstimate] = []
    if len(valid) < 2:
        for w0, w1 in windows:
            out.append(WindowEstimate(w0, w1, None, len(valid), None, 0.0, "insufficient_samples"))
        return out

    ts = [s.watch_time_s for s in valid]
    vs = [s.bpm for s in valid]

    def interp_at(t: float) -> Optional[float]:
        if t < ts[0] or t > ts[-1]:
            return None
        # Binary search
        lo, hi = 0, len(ts) - 1
        while lo + 1 < hi:
            mid = (lo + hi) // 2
            if ts[mid] <= t:
                lo = mid
            else:
                hi = mid
        dt = ts[hi] - ts[lo]
        if dt <= 0.0:
            return 0.5 * (vs[lo] + vs[hi])
        alpha = (t - ts[lo]) / dt
        return vs[lo] + alpha * (vs[hi] - vs[lo])

    for w0, w1 in windows:
        grid_vals: List[float] = []
        t = w0
        while t <= w1 + 1e-9:
            v = interp_at(t)
            if v is not None:
                grid_vals.append(v)
            t += step_s
        in_win = [s for s in valid if w0 <= s.watch_time_s <= w1]
        if not grid_vals:
            out.append(WindowEstimate(w0, w1, None, len(in_win), None, 0.0, "outside_series"))
        else:
            out.append(WindowEstimate(w0, w1, mean(grid_vals), len(in_win), None, 1.0, ""))
    return out


def align_support_gated_window(
    samples: Sequence[WatchSample],
    windows: Sequence[Tuple[float, float]],
    clock_fit: ClockFit,
    midpoint_audit: MidpointAudit,
    bench_lag_s: float = 0.0,
    min_samples: Optional[int] = None,
    max_gap_s: float = 10.0,
    min_span_fraction: float = 0.60,
) -> List[WindowEstimate]:
    """Proposed sparse-watch method: affine clock + frozen bench lag + support/gap gates.

    Never interpolates across dropped intervals and abstains whenever window
    support or independent clock verification fails.
    """
    mapped: List[Tuple[float, float]] = []
    out_of_range_count = 0
    for s in samples:
        if OPTICAL_MIN_BPM <= s.bpm <= OPTICAL_MAX_BPM:
            t_phys = clock_fit.to_host(s.watch_time_s) - bench_lag_s
            mapped.append((t_phys, s.bpm))
        else:
            out_of_range_count += 1
    mapped.sort(key=lambda pair: pair[0])

    out: List[WindowEstimate] = []
    for w0, w1 in windows:
        dur = w1 - w0
        req_n = min_samples if min_samples is not None else max(3, int(dur // 8))
        in_win = [(t, v) for t, v in mapped if w0 <= t <= w1]
        reasons: List[str] = []

        if not midpoint_audit.passed:
            reasons.append("clock_unverified")

        if len(in_win) < req_n:
            reasons.append("insufficient_samples")

        if in_win:
            left_gap = in_win[0][0] - w0
            right_gap = w1 - in_win[-1][0]
            internal_gaps = [
                in_win[i + 1][0] - in_win[i][0] for i in range(len(in_win) - 1)
            ]
            worst_internal = max(internal_gaps) if internal_gaps else 0.0
            worst_gap = max(left_gap, right_gap, worst_internal)
            span_frac = (in_win[-1][0] - in_win[0][0]) / dur if dur > 0 else 0.0
            if worst_internal > max_gap_s:
                reasons.append("internal_gap")
            if max(left_gap, right_gap) > max_gap_s:
                reasons.append("boundary_gap")
            if span_frac < min_span_fraction:
                reasons.append("low_span_coverage")
        else:
            worst_gap = None
            span_frac = 0.0
            if "insufficient_samples" not in reasons:
                reasons.append("insufficient_samples")

        if reasons:
            out.append(
                WindowEstimate(
                    start_s=w0,
                    end_s=w1,
                    bpm=None,
                    n_samples=len(in_win),
                    max_gap_s=worst_gap,
                    span_fraction=span_frac,
                    reasons="|".join(reasons),
                )
            )
        else:
            out.append(
                WindowEstimate(
                    start_s=w0,
                    end_s=w1,
                    bpm=_trapezoid_mean(in_win),
                    n_samples=len(in_win),
                    max_gap_s=worst_gap,
                    span_fraction=span_frac,
                    reasons="",
                )
            )
    return out


def estimate_bench_lag_xcorr(
    watch_samples: Sequence[WatchSample],
    clock_fit: ClockFit,
    ecg_1hz_bpm: Sequence[float],
    lag_min_s: float = -5.0,
    lag_max_s: float = 25.0,
    lag_step_s: float = 0.5,
) -> Tuple[float, float]:
    """Calibration-only bench lag estimator (watch vs 1 Hz ECG on a bench ramp).

    WARNING: Use ONLY on a dedicated ECG-vs-watch bench characterization run.
    Never call this on held-out rPPG test windows (forbidden by MirrXor
    anti-leakage rules in docs/calibration-pilot.md and docs/reference-recorder.md).

    Returns (best_lag_s, bench_mae_bpm).
    """
    mapped = [
        (clock_fit.to_host(s.watch_time_s), s.bpm)
        for s in watch_samples
        if OPTICAL_MIN_BPM <= s.bpm <= OPTICAL_MAX_BPM
    ]
    if not mapped or not ecg_1hz_bpm:
        raise ValueError("Non-empty watch samples and ECG series are required.")

    n_ecg = len(ecg_1hz_bpm)
    best_lag = 0.0
    best_mae = float("inf")

    steps = int(round((lag_max_s - lag_min_s) / lag_step_s)) + 1
    for i in range(steps):
        lag = lag_min_s + i * lag_step_s
        errs: List[float] = []
        for t_host, bpm in mapped:
            t_phys = t_host - lag
            idx = int(round(t_phys))
            if 0 <= idx < n_ecg:
                errs.append(abs(bpm - ecg_1hz_bpm[idx]))
        if len(errs) >= max(5, len(mapped) // 2):
            cand_mae = mean(errs)
            if cand_mae < best_mae:
                best_mae = cand_mae
                best_lag = lag
    return best_lag, best_mae


def score_windows(
    estimates: Sequence[WindowEstimate],
    reference_bpm: Sequence[float],
) -> dict:
    """Compute MirrXor-aligned window coverage, MAE, bias, max error, and change MAE."""
    if len(estimates) != len(reference_bpm):
        raise ValueError("Estimates and reference_bpm must have equal length.")
    total = len(estimates)
    paired = [
        (est.bpm, ref, i)
        for i, (est, ref) in enumerate(zip(estimates, reference_bpm))
        if est.bpm is not None
    ]
    accepted = len(paired)
    if accepted == 0:
        return {
            "accepted": 0,
            "total": total,
            "coverage": 0.0,
            "mae_bpm": None,
            "bias_bpm": None,
            "max_abs_err_bpm": None,
            "change_mae_bpm": None,
        }

    abs_errs = [abs(p - r) for p, r, _ in paired]
    signed_errs = [p - r for p, r, _ in paired]

    # Adjacent window change tracking on mutually accepted consecutive windows
    change_errs: List[float] = []
    for i in range(total - 1):
        p0, p1 = estimates[i].bpm, estimates[i + 1].bpm
        if p0 is not None and p1 is not None:
            r0, r1 = reference_bpm[i], reference_bpm[i + 1]
            change_errs.append(abs((p1 - p0) - (r1 - r0)))

    return {
        "accepted": accepted,
        "total": total,
        "coverage": round(accepted / total, 4),
        "mae_bpm": round(mean(abs_errs), 3),
        "bias_bpm": round(mean(signed_errs), 3),
        "max_abs_err_bpm": round(max(abs_errs), 3),
        "change_mae_bpm": round(mean(change_errs), 3) if change_errs else None,
    }
