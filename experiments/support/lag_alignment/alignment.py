"""Reference alignment policies, Hann-kernel quadrature, and dual ramp/burst gates."""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from .spectral import CameraWindowEstimate, WINDOW_S

# Preregistered constants (locked in experiments/support/lag_alignment/README.md & V3_PLAN.md)
CAUSAL_MAX_LAG_S = 1.6
HANN_MAX_GAP_HALF_S = 4.0
HANN_MAX_INTERNAL_GAP_S = 8.0
HANN_END_SETTLE_MARGIN_S = 2.5
HANN_MIN_SAMPLES = 3
HANN_MIN_MASS = 0.75

REF_GUARD_PRE_S = 5.0
REF_GUARD_POST_S = 10.0
REF_GUARD_EXT_PRE_S = 5.0
REF_GUARD_MAX_SLOPE = 0.25   # BPM/s
REF_GUARD_MAX_RANGE = 6.0    # BPM peak-to-peak
REF_GUARD_MAX_STEP = 4.0     # BPM consecutive sample jump
REF_GUARD_MAX_RESIDUAL_RANGE = 3.5  # BPM OLS-detrended residual range

STRAP_BIN_S = 5.0
UNKNOWN_SOURCE_MAX_SEG_SPREAD = 1.0
UNKNOWN_SOURCE_MAX_SLOPE = 0.10
UNKNOWN_SOURCE_MAX_RANGE = 4.0
UNKNOWN_SOURCE_MAX_STEP = 3.0
UNKNOWN_SOURCE_MAX_RESIDUAL_RANGE = 3.0
VALID_REF_SOURCES = ("chest_strap", "watch_workout", "unknown")


@dataclass(frozen=True)
class CleanedReferenceSeries:
    times: Tuple[float, ...]
    bpms: Tuple[float, ...]
    bad_times: Tuple[float, ...]
    invalid_global: bool


def clean_reference_series(
    times: Sequence[float],
    bpms: Sequence[float],
) -> CleanedReferenceSeries:
    """Sort by timestamp, deduplicate exact copies, and flag non-finite or conflicting readings."""
    if len(times) != len(bpms):
        return CleanedReferenceSeries((), (), (), True)

    valid_pairs: List[Tuple[float, float]] = []
    bad_times: List[float] = []
    for t_raw, b_raw in zip(times, bpms):
        t_val = float(t_raw)
        b_val = float(b_raw)
        if not math.isfinite(t_val):
            return CleanedReferenceSeries((), (), (), True)
        if not math.isfinite(b_val):
            bad_times.append(t_val)
            continue
        valid_pairs.append((t_val, b_val))

    valid_pairs.sort(key=lambda pair: pair[0])

    dedup_times: List[float] = []
    dedup_bpms: List[float] = []
    for t_val, b_val in valid_pairs:
        if dedup_times and abs(t_val - dedup_times[-1]) <= 1e-9:
            if abs(b_val - dedup_bpms[-1]) > 1e-6:
                bad_times.append(t_val)
            continue
        dedup_times.append(t_val)
        dedup_bpms.append(b_val)

    bad_times.sort()
    return CleanedReferenceSeries(
        times=tuple(dedup_times),
        bpms=tuple(dedup_bpms),
        bad_times=tuple(bad_times),
        invalid_global=False,
    )


def _has_bad_in_interval(bad_times: Sequence[float], t_lo: float, t_hi: float) -> bool:
    if not bad_times:
        return False
    idx = bisect_left(bad_times, t_lo)
    return idx < len(bad_times) and bad_times[idx] <= t_hi


def group_strap_means(
    times: Sequence[float],
    bpms: Sequence[float],
    window_start: float,
    window_end: float,
    bin_s: float = STRAP_BIN_S,
) -> Tuple[List[float], List[float]]:
    """Aggregate readings in [window_start, window_end] into equal-width bin means."""
    duration = window_end - window_start
    if duration <= 0.0 or bin_s <= 0.0 or not times:
        return [], []
    n_bins = max(1, int(round(duration / bin_s)))
    sums_t = [0.0] * n_bins
    sums_b = [0.0] * n_bins
    counts = [0] * n_bins
    for t_val, b_val in zip(times, bpms):
        if t_val < window_start or t_val > window_end:
            continue
        idx = int((t_val - window_start) / bin_s)
        if idx < 0:
            idx = 0
        elif idx >= n_bins:
            idx = n_bins - 1
        sums_t[idx] += t_val
        sums_b[idx] += b_val
        counts[idx] += 1
    out_t: List[float] = []
    out_b: List[float] = []
    for k in range(n_bins):
        if counts[k] > 0:
            out_t.append(sums_t[k] / float(counts[k]))
            out_b.append(sums_b[k] / float(counts[k]))
    return out_t, out_b


def hann_mass_integral(a: float, b: float) -> float:
    """Exact normalized Hann integral over [a, b] subset of [0, 1].

    Normalized so integral_0^1 w_Hann(u) du = 1.0 where w_Hann(u) = 1 - cos(2*pi*u).
    """
    a_c = max(0.0, min(1.0, a))
    b_c = max(0.0, min(1.0, b))
    if b_c <= a_c:
        return 0.0
    two_pi = 2.0 * math.pi
    return (b_c - a_c) - (math.sin(two_pi * b_c) - math.sin(two_pi * a_c)) / two_pi


@dataclass(frozen=True)
class HannReferenceResult:
    bpm: Optional[float]
    sample_count: int
    mass_coverage: float
    ok: bool


def hann_matched_reference(
    times: Sequence[float],
    bpms: Sequence[float],
    window_start: float,
    window_end: float,
    tau_ref: float,
    *,
    max_gap_half_s: float = HANN_MAX_GAP_HALF_S,
    max_internal_gap_s: float = HANN_MAX_INTERNAL_GAP_S,
    min_samples: int = HANN_MIN_SAMPLES,
    min_mass: float = HANN_MIN_MASS,
    now_s: Optional[float] = None,
) -> HannReferenceResult:
    """Compute cleaned Voronoi Hann-kernel-matched reference HR over [t_start+tau, t_end+tau]."""
    duration = window_end - window_start
    if duration <= 0.0 or not (math.isfinite(window_start) and math.isfinite(window_end) and math.isfinite(tau_ref)):
        return HannReferenceResult(None, 0, 0.0, False)

    cleaned = clean_reference_series(times, bpms)
    if cleaned.invalid_global or not cleaned.times:
        return HannReferenceResult(None, 0, 0.0, False)

    t_lo = window_start + tau_ref
    t_hi = window_end + tau_ref

    if _has_bad_in_interval(cleaned.bad_times, t_lo, t_hi):
        return HannReferenceResult(None, 0, 0.0, False)

    # Ensure the shifted Watch window has ended before emitting an accepted reference.
    if now_s is not None:
        if not math.isfinite(now_s) or now_s < t_hi:
            return HannReferenceResult(None, 0, 0.0, False)
    elif cleaned.times[-1] < t_hi - HANN_END_SETTLE_MARGIN_S:
        return HannReferenceResult(None, 0, 0.0, False)

    i0 = bisect_left(cleaned.times, t_lo)
    i1 = bisect_right(cleaned.times, t_hi)
    count = i1 - i0
    if count == 0:
        return HannReferenceResult(None, 0, 0.0, False)

    ts_in = cleaned.times[i0:i1]
    vals = cleaned.bpms[i0:i1]

    # Enforce maximum gap between consecutive distinct readings and window boundaries.
    if ts_in[0] - t_lo > max_internal_gap_s or t_hi - ts_in[-1] > max_internal_gap_s:
        return HannReferenceResult(None, count, 0.0, False)
    for j in range(1, count):
        if ts_in[j] - ts_in[j - 1] > max_internal_gap_s:
            return HannReferenceResult(None, count, 0.0, False)

    half_u = max_gap_half_s / duration
    us = [(t_val - t_lo) / duration for t_val in ts_in]

    total_mass = 0.0
    weighted_sum = 0.0
    for j in range(count):
        u_j = us[j]
        left_bound = 0.0 if j == 0 else 0.5 * (us[j - 1] + u_j)
        right_bound = 1.0 if j == count - 1 else 0.5 * (u_j + us[j + 1])
        a_j = max(0.0, left_bound, u_j - half_u)
        b_j = min(1.0, right_bound, u_j + half_u)
        m_j = hann_mass_integral(a_j, b_j)
        total_mass += m_j
        weighted_sum += m_j * vals[j]

    if count < min_samples or total_mass < min_mass or total_mass <= 0.0:
        return HannReferenceResult(None, count, total_mass, False)

    bpm_out = weighted_sum / total_mass
    if not math.isfinite(bpm_out):
        return HannReferenceResult(None, count, total_mass, False)

    return HannReferenceResult(
        bpm=bpm_out,
        sample_count=count,
        mass_coverage=total_mass,
        ok=True,
    )


@dataclass(frozen=True)
class RefGuardStats:
    sample_count: int
    slope_bpm_per_s: Optional[float]
    range_bpm: Optional[float]
    max_step_bpm: Optional[float]
    ok: bool
    residual_range_bpm: Optional[float] = None


def evaluate_ref_guard(
    times: Sequence[float],
    bpms: Sequence[float],
    window_start: float,
    window_end: float,
    *,
    pre_s: float = REF_GUARD_PRE_S,
    post_s: float = REF_GUARD_POST_S,
    max_slope: float = REF_GUARD_MAX_SLOPE,
    max_range: float = REF_GUARD_MAX_RANGE,
    max_step: float = REF_GUARD_MAX_STEP,
    group_bin_s: Optional[float] = None,
    max_residual_range: Optional[float] = None,
) -> RefGuardStats:
    """Cleaned Watch/reference-side OLS slope, range, burst-step, and optional residual guard."""
    cleaned = clean_reference_series(times, bpms)
    if cleaned.invalid_global or not cleaned.times:
        return RefGuardStats(0, None, None, None, False, None)

    t_lo = window_start - pre_s
    t_hi = window_end + post_s
    if _has_bad_in_interval(cleaned.bad_times, t_lo, t_hi):
        return RefGuardStats(0, None, None, None, False, None)

    i0 = bisect_left(cleaned.times, t_lo)
    i1 = bisect_right(cleaned.times, t_hi)
    ts: Sequence[float] = cleaned.times[i0:i1]
    ys: Sequence[float] = cleaned.bpms[i0:i1]

    if group_bin_s is not None and group_bin_s > 0.0:
        ts, ys = group_strap_means(ts, ys, t_lo, t_hi, bin_s=group_bin_s)

    n = len(ts)
    if n < 3:
        return RefGuardStats(n, None, None, None, False, None)

    y_min = min(ys)
    y_max = max(ys)
    range_bpm = y_max - y_min

    max_step_bpm = 0.0
    for j in range(1, n):
        step = abs(ys[j] - ys[j - 1])
        if step > max_step_bpm:
            max_step_bpm = step

    t_mean = sum(ts) / float(n)
    y_mean = sum(ys) / float(n)
    s_tt = 0.0
    s_ty = 0.0
    for t_val, y_val in zip(ts, ys):
        dt = t_val - t_mean
        s_tt += dt * dt
        s_ty += dt * (y_val - y_mean)

    if s_tt <= 1e-9:
        return RefGuardStats(n, None, range_bpm, max_step_bpm, False, None)

    slope = s_ty / s_tt
    intercept = y_mean - slope * t_mean
    res_min = float("inf")
    res_max = float("-inf")
    for t_val, y_val in zip(ts, ys):
        r_val = y_val - (intercept + slope * t_val)
        if r_val < res_min:
            res_min = r_val
        if r_val > res_max:
            res_max = r_val
    residual_range = res_max - res_min

    ok = (
        abs(slope) <= max_slope
        and range_bpm <= max_range
        and max_step_bpm <= max_step
        and (max_residual_range is None or residual_range <= max_residual_range)
    )
    return RefGuardStats(
        sample_count=n,
        slope_bpm_per_s=slope,
        range_bpm=range_bpm,
        max_step_bpm=max_step_bpm,
        ok=ok,
        residual_range_bpm=residual_range,
    )


@dataclass(frozen=True)
class PolicySpec:
    policy_id: str
    label: str
    pairing_mode: str        # "causal", "midpoint", "hann_matched"
    tau_mode: str            # "none", "prior_4p5", "prior_7p0", "bench_cal"
    camera_gate: str         # "legacy_5p0", "tight_2p5"
    use_ref_guard: bool


POLICY_SPECS: Tuple[PolicySpec, ...] = (
    PolicySpec(
        policy_id="P1_causal_legacy",
        label="Causal right-edge (Mac/Web live) + legacy ±5 BPM gate",
        pairing_mode="causal",
        tau_mode="none",
        camera_gate="legacy_5p0",
        use_ref_guard=False,
    ),
    PolicySpec(
        policy_id="P2_midpoint_legacy",
        label="Unshifted midpoint (Web correlation.js) + legacy ±5 BPM gate",
        pairing_mode="midpoint",
        tau_mode="none",
        camera_gate="legacy_5p0",
        use_ref_guard=False,
    ),
    PolicySpec(
        policy_id="P3_hann_prior4p5_legacy",
        label="Hann-matched (tau_hat=4.5 s audit prior) + legacy ±5 BPM gate",
        pairing_mode="hann_matched",
        tau_mode="prior_4p5",
        camera_gate="legacy_5p0",
        use_ref_guard=False,
    ),
    PolicySpec(
        policy_id="P4_hann_prior7p0_legacy",
        label="Hann-matched (tau_hat=7.0 s minimax prior) + legacy ±5 BPM gate",
        pairing_mode="hann_matched",
        tau_mode="prior_7p0",
        camera_gate="legacy_5p0",
        use_ref_guard=False,
    ),
    PolicySpec(
        policy_id="P5_hann_prior7p0_gate2p5_cam",
        label="Hann-matched (tau_hat=7.0 s) + camera 2.5 BPM inter-half gate",
        pairing_mode="hann_matched",
        tau_mode="prior_7p0",
        camera_gate="tight_2p5",
        use_ref_guard=False,
    ),
    PolicySpec(
        policy_id="P6_hann_prior7p0_gate2p5_dual",
        label="Hann-matched (tau_hat=7.0 s) + dual 2.5 BPM & Watch burst/slope gate",
        pairing_mode="hann_matched",
        tau_mode="prior_7p0",
        camera_gate="tight_2p5",
        use_ref_guard=True,
    ),
    PolicySpec(
        policy_id="P7_hann_benchcal_legacy",
        label="Hann-matched (bench-calibrated tau_hat) + legacy ±5 BPM gate",
        pairing_mode="hann_matched",
        tau_mode="bench_cal",
        camera_gate="legacy_5p0",
        use_ref_guard=False,
    ),
    PolicySpec(
        policy_id="P8_hann_benchcal_gate2p5_dual",
        label="Hann-matched (bench-calibrated tau_hat) + dual 2.5 BPM & Watch gate",
        pairing_mode="hann_matched",
        tau_mode="bench_cal",
        camera_gate="tight_2p5",
        use_ref_guard=True,
    ),
)


@dataclass(frozen=True)
class PolicyDecision:
    accepted: bool
    reason: str
    cam_bpm: Optional[float]
    ref_bpm: Optional[float]
    error_bpm: Optional[float]  # cam_bpm - ref_bpm


def resolve_tau_hat(policy: PolicySpec, is_ecg: bool, tau_bench_cal: float) -> float:
    if is_ecg:
        return 0.0
    if policy.tau_mode == "prior_4p5":
        return 4.5
    if policy.tau_mode == "prior_7p0":
        return 7.0
    if policy.tau_mode == "bench_cal":
        return tau_bench_cal
    return 0.0


def resolve_ref_source(is_ecg: bool, ref_source: Optional[str]) -> str:
    if ref_source is None:
        return "chest_strap" if is_ecg else "watch_workout"
    if ref_source not in VALID_REF_SOURCES:
        raise ValueError(f"Unknown ref_source: {ref_source!r}, expected one of {VALID_REF_SOURCES}")
    return ref_source


def _median_dt_in_window(
    times: Sequence[float],
    t_lo: float,
    t_hi: float,
) -> Optional[float]:
    i0 = bisect_left(times, t_lo)
    i1 = bisect_right(times, t_hi)
    if i1 - i0 < 2:
        return None
    dts = sorted(times[i] - times[i - 1] for i in range(i0 + 1, i1))
    m = len(dts)
    mid = m >> 1
    return dts[mid] if (m & 1) else 0.5 * (dts[mid - 1] + dts[mid])


def evaluate_policy(
    policy: PolicySpec,
    *,
    anchor_time: float,
    anchor_bpm: float,
    cam_causal: CameraWindowEstimate,
    cam_mid: CameraWindowEstimate,
    ref_times: Sequence[float],
    ref_bpms: Sequence[float],
    is_ecg: bool,
    tau_bench_cal: float,
    align_ref_guard_to_hann_window: bool = False,
    ref_source: Optional[str] = None,
    now_s: Optional[float] = None,
) -> PolicyDecision:
    """Evaluate a single policy on one reference-anchored scoring opportunity."""
    cam = cam_causal if policy.pairing_mode == "causal" else cam_mid
    effective_source = resolve_ref_source(is_ecg, ref_source)
    effective_is_ecg = effective_source == "chest_strap"

    # 1. Camera spectral validity.
    if not cam.spectral_ok or cam.bpm_full is None:
        return PolicyDecision(False, "camera_spectral_abstain", None, None, None)

    # 2. Camera ramp / multi-segment consistency gate.
    if not cam.half_spectral_ok:
        return PolicyDecision(False, "camera_half_abstain", cam.bpm_full, None, None)
    if policy.camera_gate == "legacy_5p0":
        if not cam.legacy_half_gate_ok:
            return PolicyDecision(False, "camera_legacy_ramp_reject", cam.bpm_full, None, None)
    elif policy.camera_gate == "tight_2p5":
        if not cam.tight_half_gate_ok:
            return PolicyDecision(False, "camera_tight_2p5_reject", cam.bpm_full, None, None)
        if effective_source == "unknown":
            if cam.seg_spread_bpm is None or cam.seg_spread_bpm > UNKNOWN_SOURCE_MAX_SEG_SPREAD:
                return PolicyDecision(False, "unknown_source_ramp_abstain", cam.bpm_full, None, None)
            if not cam.pre_window_20s_ok:
                return PolicyDecision(False, "unknown_source_pre_transient_abstain", cam.bpm_full, None, None)
    else:
        raise ValueError(f"Unknown camera_gate: {policy.camera_gate}")

    # 3. Reference pairing.
    if policy.pairing_mode == "causal":
        if (
            not (math.isfinite(anchor_time) and math.isfinite(anchor_bpm))
            or anchor_time < cam.window_start
            or (cam.window_end - anchor_time) > CAUSAL_MAX_LAG_S
            or anchor_time > cam.window_end
        ):
            return PolicyDecision(False, "causal_tolerance_miss", cam.bpm_full, None, None)
        ref_bpm = anchor_bpm
    elif policy.pairing_mode == "midpoint":
        if not (math.isfinite(anchor_time) and math.isfinite(anchor_bpm)) or abs(cam.window_mid - anchor_time) > 1.0:
            return PolicyDecision(False, "midpoint_tolerance_miss", cam.bpm_full, None, None)
        ref_bpm = anchor_bpm
    elif policy.pairing_mode == "hann_matched":
        tau_hat = resolve_tau_hat(policy, is_ecg=effective_is_ecg, tau_bench_cal=tau_bench_cal)
        matched = hann_matched_reference(
            ref_times,
            ref_bpms,
            cam.window_start,
            cam.window_end,
            tau_hat,
            now_s=now_s,
        )
        if not matched.ok or matched.bpm is None:
            return PolicyDecision(False, "hann_coverage_reject", cam.bpm_full, None, None)
        ref_bpm = matched.bpm
    else:
        raise ValueError(f"Unknown pairing_mode: {policy.pairing_mode}")

    # 4. Optional reference-side slope, burst & curvature guard.
    if policy.use_ref_guard:
        tau_hat = resolve_tau_hat(policy, is_ecg=effective_is_ecg, tau_bench_cal=tau_bench_cal)
        group_bin_s: Optional[float] = STRAP_BIN_S if effective_is_ecg else None
        if effective_source == "unknown":
            cleaned = clean_reference_series(ref_times, ref_bpms)
            if not cleaned.invalid_global:
                med_dt = _median_dt_in_window(
                    cleaned.times,
                    cam.window_start + tau_hat,
                    cam.window_end + tau_hat,
                )
                if med_dt is not None and med_dt < 2.0:
                    group_bin_s = STRAP_BIN_S

        max_slope = UNKNOWN_SOURCE_MAX_SLOPE if effective_source == "unknown" else REF_GUARD_MAX_SLOPE
        max_range = UNKNOWN_SOURCE_MAX_RANGE if effective_source == "unknown" else REF_GUARD_MAX_RANGE
        max_step = UNKNOWN_SOURCE_MAX_STEP if effective_source == "unknown" else REF_GUARD_MAX_STEP
        max_res: Optional[float] = (
            None
            if effective_is_ecg
            else (UNKNOWN_SOURCE_MAX_RESIDUAL_RANGE if effective_source == "unknown" else REF_GUARD_MAX_RESIDUAL_RANGE)
        )

        if align_ref_guard_to_hann_window:
            guard = evaluate_ref_guard(
                ref_times,
                ref_bpms,
                cam.window_start + tau_hat,
                cam.window_end + tau_hat,
                pre_s=0.0,
                post_s=0.0,
                max_slope=max_slope,
                max_range=max_range,
                max_step=max_step,
                group_bin_s=group_bin_s,
                max_residual_range=max_res,
            )
            if not guard.ok:
                return PolicyDecision(False, "ref_slope_burst_reject", cam.bpm_full, ref_bpm, None)
        else:
            guard = evaluate_ref_guard(
                ref_times,
                ref_bpms,
                cam.window_start,
                cam.window_end,
                max_slope=max_slope,
                max_range=max_range,
                max_step=max_step,
                group_bin_s=group_bin_s,
            )
            if not guard.ok:
                return PolicyDecision(False, "ref_slope_burst_reject", cam.bpm_full, ref_bpm, None)

    return PolicyDecision(
        accepted=True,
        reason="accepted",
        cam_bpm=cam.bpm_full,
        ref_bpm=ref_bpm,
        error_bpm=cam.bpm_full - ref_bpm,
    )
