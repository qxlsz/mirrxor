"""Reference alignment policies, Hann-kernel quadrature, and dual ramp/burst gates."""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

from .spectral import CameraWindowEstimate, WINDOW_S

# Preregistered constants (locked in experiments/support/lag_alignment/README.md)
CAUSAL_MAX_LAG_S = 1.6
HANN_MAX_GAP_HALF_S = 4.0
HANN_MIN_SAMPLES = 3
HANN_MIN_MASS = 0.75

REF_GUARD_PRE_S = 5.0
REF_GUARD_POST_S = 10.0
REF_GUARD_MAX_SLOPE = 0.25   # BPM/s
REF_GUARD_MAX_RANGE = 6.0    # BPM peak-to-peak
REF_GUARD_MAX_STEP = 4.0     # BPM consecutive sample jump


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
    min_samples: int = HANN_MIN_SAMPLES,
    min_mass: float = HANN_MIN_MASS,
) -> HannReferenceResult:
    """Compute Voronoi Hann-kernel-matched reference HR over [t_start+tau, t_end+tau]."""
    duration = window_end - window_start
    if duration <= 0.0:
        return HannReferenceResult(None, 0, 0.0, False)

    t_lo = window_start + tau_ref
    t_hi = window_end + tau_ref
    i0 = bisect_left(times, t_lo)
    i1 = bisect_right(times, t_hi)
    count = i1 - i0
    if count == 0:
        return HannReferenceResult(None, 0, 0.0, False)

    half_u = max_gap_half_s / duration
    us = [(times[i] - t_lo) / duration for i in range(i0, i1)]
    vals = [bpms[i] for i in range(i0, i1)]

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

    return HannReferenceResult(
        bpm=weighted_sum / total_mass,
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
) -> RefGuardStats:
    """Watch/reference-side OLS slope, peak-to-peak range, and burst-step guard."""
    t_lo = window_start - pre_s
    t_hi = window_end + post_s
    i0 = bisect_left(times, t_lo)
    i1 = bisect_right(times, t_hi)
    n = i1 - i0
    if n < 3:
        return RefGuardStats(n, None, None, None, False)

    ts = times[i0:i1]
    ys = bpms[i0:i1]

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
        return RefGuardStats(n, None, range_bpm, max_step_bpm, False)

    slope = s_ty / s_tt
    ok = (
        abs(slope) <= max_slope
        and range_bpm <= max_range
        and max_step_bpm <= max_step
    )
    return RefGuardStats(
        sample_count=n,
        slope_bpm_per_s=slope,
        range_bpm=range_bpm,
        max_step_bpm=max_step_bpm,
        ok=ok,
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
) -> PolicyDecision:
    """Evaluate a single policy on one reference-anchored scoring opportunity."""
    cam = cam_causal if policy.pairing_mode == "causal" else cam_mid

    # 1. Camera spectral validity.
    if not cam.spectral_ok or cam.bpm_full is None:
        return PolicyDecision(False, "camera_spectral_abstain", None, None, None)

    # 2. Camera ramp / half-window consistency gate.
    if not cam.half_spectral_ok:
        return PolicyDecision(False, "camera_half_abstain", cam.bpm_full, None, None)
    if policy.camera_gate == "legacy_5p0":
        if not cam.legacy_half_gate_ok:
            return PolicyDecision(False, "camera_legacy_ramp_reject", cam.bpm_full, None, None)
    elif policy.camera_gate == "tight_2p5":
        if not cam.tight_half_gate_ok:
            return PolicyDecision(False, "camera_tight_2p5_reject", cam.bpm_full, None, None)
    else:
        raise ValueError(f"Unknown camera_gate: {policy.camera_gate}")

    # 3. Reference pairing.
    if policy.pairing_mode == "causal":
        if anchor_time < cam.window_start or (cam.window_end - anchor_time) > CAUSAL_MAX_LAG_S or anchor_time > cam.window_end:
            return PolicyDecision(False, "causal_tolerance_miss", cam.bpm_full, None, None)
        ref_bpm = anchor_bpm
    elif policy.pairing_mode == "midpoint":
        if abs(cam.window_mid - anchor_time) > 1.0:
            return PolicyDecision(False, "midpoint_tolerance_miss", cam.bpm_full, None, None)
        ref_bpm = anchor_bpm
    elif policy.pairing_mode == "hann_matched":
        tau_hat = resolve_tau_hat(policy, is_ecg=is_ecg, tau_bench_cal=tau_bench_cal)
        matched = hann_matched_reference(
            ref_times,
            ref_bpms,
            cam.window_start,
            cam.window_end,
            tau_hat,
        )
        if not matched.ok or matched.bpm is None:
            return PolicyDecision(False, "hann_coverage_reject", cam.bpm_full, None, None)
        ref_bpm = matched.bpm
    else:
        raise ValueError(f"Unknown pairing_mode: {policy.pairing_mode}")

    # 4. Optional reference-side slope & burst guard.
    if policy.use_ref_guard:
        if align_ref_guard_to_hann_window:
            tau_hat = resolve_tau_hat(policy, is_ecg=is_ecg, tau_bench_cal=tau_bench_cal)
            guard = evaluate_ref_guard(
                ref_times,
                ref_bpms,
                cam.window_start + tau_hat,
                cam.window_end + tau_hat,
                pre_s=0.0,
                post_s=0.0,
            )
        else:
            guard = evaluate_ref_guard(
                ref_times,
                ref_bpms,
                cam.window_start,
                cam.window_end,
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
