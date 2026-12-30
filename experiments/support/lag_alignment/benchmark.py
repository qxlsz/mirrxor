"""Locked single-threaded benchmark runner for Hann-kernel lag-matched alignment."""
from __future__ import annotations

import argparse
import json
import math
import platform
import resource
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .alignment import POLICY_SPECS, PolicySpec, evaluate_policy
from .scenarios import (
    ADVERSARIAL_SCENARIO_SPECS,
    CORE_SCENARIO_SPECS,
    SCENARIO_SPECS,
    STRATIFIED_LAGS_S,
    ScenarioSpec,
    TrialData,
    generate_trial,
)
from .spectral import (
    CameraWindowEstimate,
    HALF_MASS_DENSITY_ENBW,
    MASS_DENSITY_MIN,
    WINDOW_S,
    estimate_camera_window,
)

LOCKED_SEEDS: Tuple[int, ...] = tuple(range(20000, 20015))  # v1: 15 deterministic trials/scenario
PROSPECTIVE_V2_SEEDS: Tuple[int, ...] = tuple(range(30000, 30020))  # v2: 20 unseen trials/scenario
PROSPECTIVE_V3_SEEDS: Tuple[int, ...] = tuple(range(60000, 60020))  # v3: 20 fresh unseen trials/scenario
POOLED_RAMP_SCENARIOS: Tuple[str, ...] = ("ramp_0p50", "ramp_1p00", "ramp_2p00", "ramp_3p00")


@dataclass
class Accumulator:
    n_opp: int = 0
    n_accepted: int = 0
    n_gt2: int = 0
    errors: Optional[List[float]] = None
    abs_errors: Optional[List[float]] = None
    ramp_aligned_errors: Optional[List[float]] = None
    reject_reasons: Optional[Dict[str, int]] = None

    def __post_init__(self) -> None:
        self.errors = []
        self.abs_errors = []
        self.ramp_aligned_errors = []
        self.reject_reasons = {}

    def record(self, accepted: bool, reason: str, error_bpm: Optional[float], ramp_sign: float) -> None:
        self.n_opp += 1
        if accepted and error_bpm is not None:
            self.n_accepted += 1
            ae = abs(error_bpm)
            if ae > 2.0:
                self.n_gt2 += 1
            assert self.errors is not None and self.abs_errors is not None and self.ramp_aligned_errors is not None
            self.errors.append(error_bpm)
            self.abs_errors.append(ae)
            if ramp_sign != 0.0:
                self.ramp_aligned_errors.append(ramp_sign * error_bpm)
        else:
            assert self.reject_reasons is not None
            self.reject_reasons[reason] = self.reject_reasons.get(reason, 0) + 1

    def summary(self) -> Dict[str, Any]:
        assert self.errors is not None and self.abs_errors is not None and self.ramp_aligned_errors is not None
        assert self.reject_reasons is not None
        yield_pct = (100.0 * self.n_accepted / self.n_opp) if self.n_opp else 0.0
        gt2_overall_pct = (100.0 * self.n_gt2 / self.n_opp) if self.n_opp else 0.0
        if self.n_accepted > 0:
            gt2_accepted_pct: Optional[float] = 100.0 * self.n_gt2 / self.n_accepted
            mae_bpm: Optional[float] = sum(self.abs_errors) / self.n_accepted
            bias_bpm: Optional[float] = sum(self.errors) / self.n_accepted
            sorted_ae = sorted(self.abs_errors)
            p95_idx = min(len(sorted_ae) - 1, int(math.floor(0.95 * (len(sorted_ae) - 1))))
            p95_abs_err_bpm: Optional[float] = sorted_ae[p95_idx]
        else:
            gt2_accepted_pct = None
            mae_bpm = None
            bias_bpm = None
            p95_abs_err_bpm = None

        if self.ramp_aligned_errors:
            ramp_aligned_bias_bpm: Optional[float] = (
                sum(self.ramp_aligned_errors) / len(self.ramp_aligned_errors)
            )
        else:
            ramp_aligned_bias_bpm = None

        return {
            "n_opp": self.n_opp,
            "n_accepted": self.n_accepted,
            "n_gt2": self.n_gt2,
            "yield_pct": round(yield_pct, 2),
            "gt2_accepted_pct": round(gt2_accepted_pct, 2) if gt2_accepted_pct is not None else None,
            "gt2_overall_pct": round(gt2_overall_pct, 2),
            "mae_bpm": round(mae_bpm, 3) if mae_bpm is not None else None,
            "p95_abs_err_bpm": round(p95_abs_err_bpm, 3) if p95_abs_err_bpm is not None else None,
            "bias_bpm": round(bias_bpm, 3) if bias_bpm is not None else None,
            "ramp_aligned_bias_bpm": (
                round(ramp_aligned_bias_bpm, 3) if ramp_aligned_bias_bpm is not None else None
            ),
            "reject_reasons": dict(sorted(self.reject_reasons.items())),
        }


def _peak_rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports ru_maxrss in bytes; Linux reports KiB.
    if platform.system() == "Darwin":
        return usage / (1024.0 * 1024.0)
    return usage / 1024.0


def _evaluate_trial(
    trial: TrialData,
    policies: Sequence[PolicySpec],
    acc_by_policy: Dict[str, Accumulator],
    lag_bucket_acc: Optional[Dict[str, Accumulator]] = None,
    *,
    half_mass_density_min: float = MASS_DENSITY_MIN,
    align_ref_guard_to_hann_window: bool = False,
) -> int:
    """Evaluate all policies on one trial, caching camera Hann-FFT windows by integer t_end."""
    cam_cache: Dict[int, CameraWindowEstimate] = {}
    max_t_end = int(math.floor(trial.duration_s))

    def get_cam(t_end_int: int) -> CameraWindowEstimate:
        t_clamped = max(int(WINDOW_S), min(max_t_end, t_end_int))
        est = cam_cache.get(t_clamped)
        if est is None:
            est = estimate_camera_window(
                trial.cam_signal,
                float(t_clamped) - WINDOW_S,
                half_mass_density_min=half_mass_density_min,
            )
            cam_cache[t_clamped] = est
        return est

    for anchor in trial.anchors:
        t_end_causal = int(math.ceil(anchor.time_s))
        t_end_mid = int(round(anchor.time_s + 0.5 * WINDOW_S))
        cam_causal = get_cam(t_end_causal)
        cam_mid = get_cam(t_end_mid)

        for policy in policies:
            dec = evaluate_policy(
                policy,
                anchor_time=anchor.time_s,
                anchor_bpm=anchor.bpm,
                cam_causal=cam_causal,
                cam_mid=cam_mid,
                ref_times=trial.ref_times,
                ref_bpms=trial.ref_bpms,
                is_ecg=trial.is_ecg,
                tau_bench_cal=trial.tau_bench_cal,
                align_ref_guard_to_hann_window=align_ref_guard_to_hann_window,
            )
            acc_by_policy[policy.policy_id].record(
                dec.accepted, dec.reason, dec.error_bpm, anchor.ramp_sign
            )
            if lag_bucket_acc is not None:
                lag_bucket_acc[policy.policy_id].record(
                    dec.accepted, dec.reason, dec.error_bpm, anchor.ramp_sign
                )

    return len(cam_cache)


def _merge_accumulators(accs: Sequence[Accumulator]) -> Accumulator:
    merged = Accumulator()
    for a in accs:
        assert a.errors is not None and a.abs_errors is not None and a.ramp_aligned_errors is not None
        assert a.reject_reasons is not None
        assert merged.errors is not None and merged.abs_errors is not None and merged.ramp_aligned_errors is not None
        assert merged.reject_reasons is not None
        merged.n_opp += a.n_opp
        merged.n_accepted += a.n_accepted
        merged.n_gt2 += a.n_gt2
        merged.errors.extend(a.errors)
        merged.abs_errors.extend(a.abs_errors)
        merged.ramp_aligned_errors.extend(a.ramp_aligned_errors)
        for k, v in a.reject_reasons.items():
            merged.reject_reasons[k] = merged.reject_reasons.get(k, 0) + v
    return merged


def evaluate_gates(
    results_by_scenario: Dict[str, Dict[str, Dict[str, Any]]],
    pooled_ramps: Dict[str, Dict[str, Any]],
    lag_grid_by_tau: Dict[str, Dict[str, Dict[str, Any]]],
    wall_time_s: float,
    peak_rss_mb: float,
) -> Dict[str, Dict[str, Any]]:
    """Evaluate all 6 preregistered pass/fail gates G1-G6."""
    gates: Dict[str, Dict[str, Any]] = {}

    # G1: Ramp >2 BPM false-error reduction on pooled ramp_0p50..ramp_3p00
    p1_r = pooled_ramps["P1_causal_legacy"]["gt2_overall_pct"]
    p2_r = pooled_ramps["P2_midpoint_legacy"]["gt2_overall_pct"]
    p5_r = pooled_ramps["P5_hann_prior7p0_gate2p5_cam"]["gt2_overall_pct"]
    p6_r = pooled_ramps["P6_hann_prior7p0_gate2p5_dual"]["gt2_overall_pct"]
    p5_red_p1 = 100.0 * (1.0 - p5_r / p1_r) if p1_r > 0 else 0.0
    p5_red_p2 = 100.0 * (1.0 - p5_r / p2_r) if p2_r > 0 else 0.0
    p6_red_p1 = 100.0 * (1.0 - p6_r / p1_r) if p1_r > 0 else 0.0
    p6_red_p2 = 100.0 * (1.0 - p6_r / p2_r) if p2_r > 0 else 0.0
    g1_pass = (
        p5_red_p1 >= 85.0 and p5_red_p2 >= 85.0 and p5_r <= 2.0
        and p6_red_p1 >= 85.0 and p6_red_p2 >= 85.0 and p6_r <= 2.0
    )
    gates["G1_ramp_gt2_reduction"] = {
        "pass": g1_pass,
        "p1_gt2_overall_pct": p1_r,
        "p2_gt2_overall_pct": p2_r,
        "p5_gt2_overall_pct": p5_r,
        "p6_gt2_overall_pct": p6_r,
        "p5_rel_reduction_vs_p1_pct": round(p5_red_p1, 2),
        "p5_rel_reduction_vs_p2_pct": round(p5_red_p2, 2),
        "p6_rel_reduction_vs_p1_pct": round(p6_red_p1, 2),
        "p6_rel_reduction_vs_p2_pct": round(p6_red_p2, 2),
    }

    # G2: Boundary 0.25 BPM/s ramp safety
    r025_p6 = results_by_scenario["ramp_0p25"]["P6_hann_prior7p0_gate2p5_dual"]
    r025_p2 = results_by_scenario["ramp_0p25"]["P2_midpoint_legacy"]
    g2_pass = (
        r025_p6["gt2_accepted_pct"] is not None
        and r025_p6["mae_bpm"] is not None
        and r025_p2["gt2_accepted_pct"] is not None
        and r025_p6["gt2_accepted_pct"] <= 10.0
        and r025_p6["mae_bpm"] <= 1.25
        and r025_p6["gt2_accepted_pct"] < r025_p2["gt2_accepted_pct"]
    )
    gates["G2_boundary_0p25_safety"] = {
        "pass": g2_pass,
        "p6_gt2_accepted_pct": r025_p6["gt2_accepted_pct"],
        "p6_mae_bpm": r025_p6["mae_bpm"],
        "p2_gt2_accepted_pct": r025_p2["gt2_accepted_pct"],
        "p2_mae_bpm": r025_p2["mae_bpm"],
    }

    # G3: Steady-state yield preservation
    sc_p1 = results_by_scenario["steady_calm"]["P1_causal_legacy"]
    sc_p2 = results_by_scenario["steady_calm"]["P2_midpoint_legacy"]
    sc_p6 = results_by_scenario["steady_calm"]["P6_hann_prior7p0_gate2p5_dual"]
    sn_p6 = results_by_scenario["steady_hrv_noisy"]["P6_hann_prior7p0_gate2p5_dual"]
    drop_vs_p1 = sc_p1["yield_pct"] - sc_p6["yield_pct"]
    drop_vs_p2 = sc_p2["yield_pct"] - sc_p6["yield_pct"]
    g3_pass = (
        sc_p6["yield_pct"] >= 90.0
        and drop_vs_p1 <= 15.0
        and drop_vs_p2 <= 15.0
        and sn_p6["yield_pct"] >= 75.0
        and (sc_p6["gt2_accepted_pct"] is not None and sc_p6["gt2_accepted_pct"] <= 2.0)
        and (sn_p6["gt2_accepted_pct"] is not None and sn_p6["gt2_accepted_pct"] <= 5.0)
    )
    gates["G3_steady_non_starvation"] = {
        "pass": g3_pass,
        "steady_calm_p6_yield_pct": sc_p6["yield_pct"],
        "steady_calm_drop_vs_p1_pp": round(drop_vs_p1, 2),
        "steady_calm_drop_vs_p2_pp": round(drop_vs_p2, 2),
        "steady_calm_p6_gt2_accepted_pct": sc_p6["gt2_accepted_pct"],
        "steady_hrv_noisy_p6_yield_pct": sn_p6["yield_pct"],
        "steady_hrv_noisy_p6_gt2_accepted_pct": sn_p6["gt2_accepted_pct"],
    }

    # G4: Post-exertion recovery, orthostatic stand, and short burst protection
    g4_details: Dict[str, Any] = {}
    g4_pass = True
    for sid, min_yield in (
        ("post_exertion_recovery", 20.0),
        ("orthostatic_stand", 25.0),
        ("short_burst_transient", 35.0),
    ):
        m_p1 = results_by_scenario[sid]["P1_causal_legacy"]["gt2_overall_pct"]
        m_p2 = results_by_scenario[sid]["P2_midpoint_legacy"]["gt2_overall_pct"]
        m_p6 = results_by_scenario[sid]["P6_hann_prior7p0_gate2p5_dual"]["gt2_overall_pct"]
        y_p6 = results_by_scenario[sid]["P6_hann_prior7p0_gate2p5_dual"]["yield_pct"]
        red_p1 = 100.0 * (1.0 - m_p6 / m_p1) if m_p1 > 0 else 0.0
        red_p2 = 100.0 * (1.0 - m_p6 / m_p2) if m_p2 > 0 else 0.0
        ok = red_p1 >= 75.0 and red_p2 >= 75.0 and m_p6 <= 4.0 and y_p6 >= min_yield
        g4_pass = g4_pass and ok
        g4_details[sid] = {
            "pass": ok,
            "p1_gt2_overall_pct": m_p1,
            "p2_gt2_overall_pct": m_p2,
            "p6_gt2_overall_pct": m_p6,
            "p6_yield_pct": y_p6,
            "rel_reduction_vs_p1_pct": round(red_p1, 2),
            "rel_reduction_vs_p2_pct": round(red_p2, 2),
        }
    gates["G4_transient_protection"] = {"pass": g4_pass, "scenarios": g4_details}

    # G5: Variable 4-10 s Watch lag robustness & opposite-bias audit
    lg_all = results_by_scenario["watch_lag_grid_0p75"]
    p1_b4 = lag_grid_by_tau["4.0"]["P1_causal_legacy"]["ramp_aligned_bias_bpm"]
    p2_b4 = lag_grid_by_tau["4.0"]["P2_midpoint_legacy"]["ramp_aligned_bias_bpm"]
    p2_b10 = lag_grid_by_tau["10.0"]["P2_midpoint_legacy"]["ramp_aligned_bias_bpm"]
    p6_max_gt2_tau = max(
        lag_grid_by_tau[f"{tau:.1f}"]["P6_hann_prior7p0_gate2p5_dual"]["gt2_overall_pct"]
        for tau in STRATIFIED_LAGS_S
    )
    p4_mae = lg_all["P4_hann_prior7p0_legacy"]["mae_bpm"]
    p1_mae = lg_all["P1_causal_legacy"]["mae_bpm"]
    p2_mae = lg_all["P2_midpoint_legacy"]["mae_bpm"]
    p7_mae = lg_all["P7_hann_benchcal_legacy"]["mae_bpm"]
    g5_pass = (
        p1_b4 is not None and p1_b4 <= -3.0
        and p2_b4 is not None and p2_b4 >= 2.5
        and p2_b10 is not None and p2_b10 >= 6.5
        and p4_mae is not None and p1_mae is not None and p2_mae is not None
        and p4_mae < p1_mae and p4_mae < p2_mae
        and p6_max_gt2_tau <= 3.0
        and p7_mae is not None and p7_mae <= 1.25
    )
    gates["G5_watch_lag_4_to_10s_robustness"] = {
        "pass": g5_pass,
        "p1_bias_at_4s": p1_b4,
        "p2_bias_at_4s": p2_b4,
        "p2_bias_at_10s": p2_b10,
        "p1_pooled_mae": p1_mae,
        "p2_pooled_mae": p2_mae,
        "p4_pooled_mae": p4_mae,
        "p6_max_gt2_overall_across_lags": p6_max_gt2_tau,
        "p7_benchcal_mae": p7_mae,
    }

    # G6: ECG control, dropout integrity & resource cap
    ecg_p4_mae = results_by_scenario["ecg_zero_lag_control"]["P4_hann_prior7p0_legacy"]["mae_bpm"]
    ecg_p1_mae = results_by_scenario["ecg_zero_lag_control"]["P1_causal_legacy"]["mae_bpm"]
    gaps_p6_gt2 = results_by_scenario["watch_workout_gaps"]["P6_hann_prior7p0_gate2p5_dual"]["gt2_overall_pct"]
    g6_pass = (
        ecg_p4_mae is not None and ecg_p4_mae <= 0.75
        and ecg_p1_mae is not None and ecg_p1_mae >= 5.0
        and gaps_p6_gt2 <= 3.0
        and wall_time_s < 15.0
        and peak_rss_mb < 100.0
    )
    gates["G6_ecg_gaps_and_resources"] = {
        "pass": g6_pass,
        "ecg_p4_mae_bpm": ecg_p4_mae,
        "ecg_p1_mae_bpm": ecg_p1_mae,
        "gaps_p6_gt2_overall_pct": gaps_p6_gt2,
        "wall_time_s": round(wall_time_s, 3),
        "peak_rss_mb": round(peak_rss_mb, 2),
    }

    return gates


def audit_predictions(
    results_by_scenario: Dict[str, Dict[str, Dict[str, Any]]],
    lag_grid_by_tau: Dict[str, Dict[str, Dict[str, Any]]],
) -> Dict[str, Dict[str, Any]]:
    """Audit preregistered predictions PR1-PR6 honestly from locked measurements."""
    audits: Dict[str, Dict[str, Any]] = {}

    # PR1: Opposite-direction biases & P2 worse than P1 for tau >= 6 s (7.0, 8.5, 10.0)
    p1_b4 = lag_grid_by_tau["4.0"]["P1_causal_legacy"]["ramp_aligned_bias_bpm"]
    p2_b4 = lag_grid_by_tau["4.0"]["P2_midpoint_legacy"]["ramp_aligned_bias_bpm"]
    p2_gt2_hi = [
        lag_grid_by_tau[f"{tau:.1f}"]["P2_midpoint_legacy"]["gt2_overall_pct"]
        for tau in (7.0, 8.5, 10.0)
    ]
    p1_gt2_hi = [
        lag_grid_by_tau[f"{tau:.1f}"]["P1_causal_legacy"]["gt2_overall_pct"]
        for tau in (7.0, 8.5, 10.0)
    ]
    pr1_ok = (
        p1_b4 is not None and p1_b4 < 0.0
        and p2_b4 is not None and p2_b4 > 0.0
        and all(a > b for a, b in zip(p2_gt2_hi, p1_gt2_hi))
    )
    audits["PR1_opposite_biases"] = {
        "verdict": "CONFIRMED" if pr1_ok else "REFINED",
        "p1_bias_4s": p1_b4,
        "p2_bias_4s": p2_b4,
        "p1_gt2_7_8p5_10": p1_gt2_hi,
        "p2_gt2_7_8p5_10": p2_gt2_hi,
    }

    # PR2: Legacy ±5 BPM gate leaks >80% on ramp_0p50 and ramp_1p00 while rejecting ramp_2p00/3p00
    y050 = results_by_scenario["ramp_0p50"]["P2_midpoint_legacy"]["yield_pct"]
    y100 = results_by_scenario["ramp_1p00"]["P2_midpoint_legacy"]["yield_pct"]
    y200 = results_by_scenario["ramp_2p00"]["P2_midpoint_legacy"]["yield_pct"]
    y300 = results_by_scenario["ramp_3p00"]["P2_midpoint_legacy"]["yield_pct"]
    pr2_ok = y050 > 80.0 and y100 > 80.0 and y200 < 20.0 and y300 < 10.0
    audits["PR2_legacy_5bpm_leakage"] = {
        "verdict": "CONFIRMED" if pr2_ok else "REFINED",
        "p2_yield_0p50": y050,
        "p2_yield_1p00": y100,
        "p2_yield_2p00": y200,
        "p2_yield_3p00": y300,
    }

    # PR3: Centered-burst blind spot of camera-only inter-half gate (P5 vs P6 on short_burst_transient)
    sb_p5 = results_by_scenario["short_burst_transient"]["P5_hann_prior7p0_gate2p5_cam"]["gt2_overall_pct"]
    sb_p6 = results_by_scenario["short_burst_transient"]["P6_hann_prior7p0_gate2p5_dual"]["gt2_overall_pct"]
    pr3_ok = sb_p5 > sb_p6 and sb_p5 > 2.0 and sb_p6 <= 4.0
    audits["PR3_centered_burst_blindspot"] = {
        "verdict": "CONFIRMED" if pr3_ok else "REFINED",
        "short_burst_p5_gt2_overall_pct": sb_p5,
        "short_burst_p6_gt2_overall_pct": sb_p6,
    }

    # PR4: Minimax 7.0 s vs audit 4.5 s prior at 10 s lag (>40% MAE reduction)
    p3_10 = lag_grid_by_tau["10.0"]["P3_hann_prior4p5_legacy"]["mae_bpm"]
    p4_10 = lag_grid_by_tau["10.0"]["P4_hann_prior7p0_legacy"]["mae_bpm"]
    p3_4 = lag_grid_by_tau["4.0"]["P3_hann_prior4p5_legacy"]["mae_bpm"]
    p4_4 = lag_grid_by_tau["4.0"]["P4_hann_prior7p0_legacy"]["mae_bpm"]
    red_10 = (100.0 * (1.0 - p4_10 / p3_10)) if (p3_10 and p4_10 is not None) else 0.0
    pr4_ok = red_10 > 40.0
    audits["PR4_minimax_7s_vs_4p5s"] = {
        "verdict": "CONFIRMED" if pr4_ok else "REFINED",
        "p3_mae_at_10s": p3_10,
        "p4_mae_at_10s": p4_10,
        "mae_reduction_at_10s_pct": round(red_10, 2),
        "p3_mae_at_4s": p3_4,
        "p4_mae_at_4s": p4_4,
    }

    # PR5: RSA/HRV non-starvation
    yc = results_by_scenario["steady_calm"]["P6_hann_prior7p0_gate2p5_dual"]["yield_pct"]
    yn = results_by_scenario["steady_hrv_noisy"]["P6_hann_prior7p0_gate2p5_dual"]["yield_pct"]
    pr5_ok = yc >= 90.0 and yn >= 75.0
    audits["PR5_rsa_non_starvation"] = {
        "verdict": "CONFIRMED" if pr5_ok else "REFINED",
        "steady_calm_p6_yield_pct": yc,
        "steady_hrv_noisy_p6_yield_pct": yn,
    }

    # PR6: Bench calibration tracks 0.25-1.0 BPM/s ramps to <1.25 BPM MAE without 2.5 BPM gate
    m025 = results_by_scenario["ramp_0p25"]["P7_hann_benchcal_legacy"]["mae_bpm"]
    m050 = results_by_scenario["ramp_0p50"]["P7_hann_benchcal_legacy"]["mae_bpm"]
    m100 = results_by_scenario["ramp_1p00"]["P7_hann_benchcal_legacy"]["mae_bpm"]
    pr6_ok = all(m is not None and m < 1.25 for m in (m025, m050, m100))
    audits["PR6_benchcal_dynamic_tracking"] = {
        "verdict": "CONFIRMED" if pr6_ok else "REFINED",
        "p7_mae_0p25": m025,
        "p7_mae_0p50": m050,
        "p7_mae_1p00": m100,
    }

    return audits


def evaluate_v2_gates(
    results_by_scenario: Dict[str, Dict[str, Dict[str, Any]]],
    pooled_ramps: Dict[str, Dict[str, Any]],
    lag_grid_by_tau: Dict[str, Dict[str, Dict[str, Any]]],
    wall_time_s: float,
    peak_rss_mb: float,
    v1_unseen_by_scenario: Optional[Dict[str, Dict[str, Dict[str, Any]]]] = None,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Evaluate preregistered v2 gates (V2-G1..V2-G6) and negative controls (NC1..NC4)."""
    legacy = evaluate_gates(
        results_by_scenario, pooled_ramps, lag_grid_by_tau, wall_time_s, peak_rss_mb
    )
    gates: Dict[str, Dict[str, Any]] = {}

    # V2-G1: Ramp >2 BPM reduction (unchanged from v1)
    gates["V2_G1_ramp_gt2_reduction"] = dict(legacy["G1_ramp_gt2_reduction"])

    # V2-G2: 0.25 BPM/s boundary safety + >=15% yield recovery
    r025_p6 = results_by_scenario["ramp_0p25"]["P6_hann_prior7p0_gate2p5_dual"]
    r025_p2 = results_by_scenario["ramp_0p25"]["P2_midpoint_legacy"]
    g2_pass = (
        legacy["G2_boundary_0p25_safety"]["pass"]
        and r025_p6["yield_pct"] >= 15.0
    )
    gates["V2_G2_boundary_0p25_safety_and_yield"] = {
        "pass": g2_pass,
        "p6_yield_pct": r025_p6["yield_pct"],
        "p6_gt2_accepted_pct": r025_p6["gt2_accepted_pct"],
        "p6_mae_bpm": r025_p6["mae_bpm"],
        "p2_gt2_accepted_pct": r025_p2["gt2_accepted_pct"],
        "p2_mae_bpm": r025_p2["mae_bpm"],
    }

    # V2-G3: Steady-state non-starvation (unchanged from v1)
    gates["V2_G3_steady_non_starvation"] = dict(legacy["G3_steady_non_starvation"])

    # V2-G4: Transient, centered-burst & post-exertion protection (physically well-posed)
    g4_details: Dict[str, Any] = {}
    g4_pass = True
    for sid in ("post_exertion_recovery", "orthostatic_stand", "short_burst_transient"):
        m_p1 = results_by_scenario[sid]["P1_causal_legacy"]["gt2_overall_pct"]
        m_p2 = results_by_scenario[sid]["P2_midpoint_legacy"]["gt2_overall_pct"]
        m_p5 = results_by_scenario[sid]["P5_hann_prior7p0_gate2p5_cam"]["gt2_overall_pct"]
        m_p6 = results_by_scenario[sid]["P6_hann_prior7p0_gate2p5_dual"]["gt2_overall_pct"]
        y_p6 = results_by_scenario[sid]["P6_hann_prior7p0_gate2p5_dual"]["yield_pct"]
        red_p1 = 100.0 * (1.0 - m_p6 / m_p1) if m_p1 > 0 else 0.0
        red_p2 = 100.0 * (1.0 - m_p6 / m_p2) if m_p2 > 0 else 0.0
        err_ok = red_p1 >= 75.0 and red_p2 >= 75.0 and m_p6 <= 4.0

        extra: Dict[str, Any] = {}
        if sid == "orthostatic_stand":
            sub_ok = err_ok and y_p6 >= 25.0
        elif sid == "short_burst_transient":
            red_p5 = 100.0 * (1.0 - m_p6 / m_p5) if m_p5 > 0 else 0.0
            sub_ok = err_ok and y_p6 >= 14.0 and red_p5 >= 50.0
            extra["p5_gt2_overall_pct"] = m_p5
            extra["rel_reduction_vs_p5_pct"] = round(red_p5, 2)
        else:  # post_exertion_recovery
            p7 = results_by_scenario[sid]["P7_hann_benchcal_legacy"]
            p7_ok = (
                p7["yield_pct"] >= 55.0
                and p7["gt2_overall_pct"] <= 2.0
                and p7["mae_bpm"] is not None
                and p7["mae_bpm"] <= 0.75
            )
            sub_ok = err_ok and m_p6 <= 1.0 and p7_ok
            extra["p7_yield_pct"] = p7["yield_pct"]
            extra["p7_gt2_overall_pct"] = p7["gt2_overall_pct"]
            extra["p7_mae_bpm"] = p7["mae_bpm"]

        g4_pass = g4_pass and sub_ok
        g4_details[sid] = {
            "pass": sub_ok,
            "p1_gt2_overall_pct": m_p1,
            "p2_gt2_overall_pct": m_p2,
            "p6_gt2_overall_pct": m_p6,
            "p6_yield_pct": y_p6,
            "rel_reduction_vs_p1_pct": round(red_p1, 2),
            "rel_reduction_vs_p2_pct": round(red_p2, 2),
            **extra,
        }
    gates["V2_G4_transient_and_recovery_protection"] = {
        "pass": g4_pass,
        "scenarios": g4_details,
    }

    # V2-G5 & V2-G6: Unchanged from v1
    gates["V2_G5_watch_lag_4_to_10s_robustness"] = dict(legacy["G5_watch_lag_4_to_10s_robustness"])
    gates["V2_G6_ecg_gaps_and_resources"] = dict(legacy["G6_ecg_gaps_and_resources"])

    # V2-NC: Negative-Control & Adversarial Stress Cap (NC1..NC4)
    nc: Dict[str, Dict[str, Any]] = {}

    # NC1: neg_white_noise
    wn_p6 = results_by_scenario["neg_white_noise"]["P6_hann_prior7p0_gate2p5_dual"]
    wn_v1_y = (
        v1_unseen_by_scenario["neg_white_noise"]["P6_hann_prior7p0_gate2p5_dual"]["yield_pct"]
        if v1_unseen_by_scenario is not None
        else None
    )
    wn_delta = round(wn_p6["yield_pct"] - wn_v1_y, 2) if wn_v1_y is not None else None
    nc1_pass = wn_p6["yield_pct"] <= 1.0 and (wn_delta is None or wn_delta <= 1.0)
    nc["NC1_white_noise_false_accept"] = {
        "pass": nc1_pass,
        "p6_false_accept_pct": wn_p6["yield_pct"],
        "p6_n_accepted": wn_p6["n_accepted"],
        "p6_n_opp": wn_p6["n_opp"],
        "v1_unseen_false_accept_pct": wn_v1_y,
        "delta_vs_v1_pp": wn_delta,
    }

    # NC2: neg_colored_motion_noise
    cn_p6 = results_by_scenario["neg_colored_motion_noise"]["P6_hann_prior7p0_gate2p5_dual"]
    cn_v1_y = (
        v1_unseen_by_scenario["neg_colored_motion_noise"]["P6_hann_prior7p0_gate2p5_dual"]["yield_pct"]
        if v1_unseen_by_scenario is not None
        else None
    )
    cn_delta = round(cn_p6["yield_pct"] - cn_v1_y, 2) if cn_v1_y is not None else None
    nc2_pass = cn_p6["yield_pct"] <= 3.0 and (cn_delta is None or cn_delta <= 1.5)
    nc["NC2_colored_motion_false_accept"] = {
        "pass": nc2_pass,
        "p6_false_accept_pct": cn_p6["yield_pct"],
        "p6_n_accepted": cn_p6["n_accepted"],
        "p6_n_opp": cn_p6["n_opp"],
        "v1_unseen_false_accept_pct": cn_v1_y,
        "delta_vs_v1_pp": cn_delta,
    }

    # NC3: stress_low_snr_cardiac
    ls_p6 = results_by_scenario["stress_low_snr_cardiac"]["P6_hann_prior7p0_gate2p5_dual"]
    ls_v1_y = (
        v1_unseen_by_scenario["stress_low_snr_cardiac"]["P6_hann_prior7p0_gate2p5_dual"]["yield_pct"]
        if v1_unseen_by_scenario is not None
        else None
    )
    nc3_acc_ok = (
        True
        if ls_p6["n_accepted"] == 0
        else (
            ls_p6["gt2_accepted_pct"] is not None
            and ls_p6["gt2_accepted_pct"] <= 5.0
            and ls_p6["mae_bpm"] is not None
            and ls_p6["mae_bpm"] <= 1.00
        )
    )
    nc3_pass = ls_p6["gt2_overall_pct"] <= 2.0 and nc3_acc_ok
    nc["NC3_low_snr_cardiac_non_leakage"] = {
        "pass": nc3_pass,
        "p6_yield_pct": ls_p6["yield_pct"],
        "v1_unseen_yield_pct": ls_v1_y,
        "p6_gt2_overall_pct": ls_p6["gt2_overall_pct"],
        "p6_gt2_accepted_pct": ls_p6["gt2_accepted_pct"],
        "p6_mae_bpm": ls_p6["mae_bpm"],
    }

    # NC4: stress_adversarial_bursts (extreme lags {4.0, 10.0} s)
    ab_p1 = results_by_scenario["stress_adversarial_bursts"]["P1_causal_legacy"]["gt2_overall_pct"]
    ab_p2 = results_by_scenario["stress_adversarial_bursts"]["P2_midpoint_legacy"]["gt2_overall_pct"]
    ab_p5 = results_by_scenario["stress_adversarial_bursts"]["P5_hann_prior7p0_gate2p5_cam"]["gt2_overall_pct"]
    ab_p6 = results_by_scenario["stress_adversarial_bursts"]["P6_hann_prior7p0_gate2p5_dual"]
    ab_red_p1 = 100.0 * (1.0 - ab_p6["gt2_overall_pct"] / ab_p1) if ab_p1 > 0 else 0.0
    ab_red_p2 = 100.0 * (1.0 - ab_p6["gt2_overall_pct"] / ab_p2) if ab_p2 > 0 else 0.0
    nc4_pass = (
        ab_red_p1 >= 75.0
        and ab_red_p2 >= 75.0
        and ab_p6["gt2_overall_pct"] <= 4.0
        and ab_p6["gt2_overall_pct"] < ab_p5
        and ab_p6["yield_pct"] >= 20.0
    )
    nc["NC4_adversarial_extreme_lag_bursts"] = {
        "pass": nc4_pass,
        "p1_gt2_overall_pct": ab_p1,
        "p2_gt2_overall_pct": ab_p2,
        "p5_gt2_overall_pct": ab_p5,
        "p6_gt2_overall_pct": ab_p6["gt2_overall_pct"],
        "p6_yield_pct": ab_p6["yield_pct"],
        "p6_mae_bpm": ab_p6["mae_bpm"],
        "rel_reduction_vs_p1_pct": round(ab_red_p1, 2),
        "rel_reduction_vs_p2_pct": round(ab_red_p2, 2),
    }

    return gates, nc


def audit_v2_predictions(
    results_by_scenario: Dict[str, Dict[str, Dict[str, Any]]],
    v1_unseen_by_scenario: Dict[str, Dict[str, Dict[str, Any]]],
    v2_gates: Dict[str, Dict[str, Any]],
    v2_nc: Dict[str, Dict[str, Any]],
    legacy_v1_gates: Dict[str, Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """Audit preregistered v2 pre-execution predictions V2-PR1..V2-PR7."""
    audits: Dict[str, Dict[str, Any]] = {}

    # V2-PR1: steady_hrv_noisy yield recovery replicates
    sh_v2 = results_by_scenario["steady_hrv_noisy"]["P6_hann_prior7p0_gate2p5_dual"]
    sh_v1 = v1_unseen_by_scenario["steady_hrv_noisy"]["P6_hann_prior7p0_gate2p5_dual"]
    pr1_ok = (
        sh_v1["yield_pct"] < 30.0
        and sh_v2["yield_pct"] >= 95.0
        and sh_v2["gt2_accepted_pct"] is not None
        and sh_v2["gt2_accepted_pct"] <= 1.0
        and sh_v2["mae_bpm"] is not None
        and sh_v2["mae_bpm"] <= 0.50
    )
    audits["V2_PR1_steady_hrv_yield_replicates"] = {
        "verdict": "CONFIRMED" if pr1_ok else "REFINED",
        "v1_unseen_yield_pct": sh_v1["yield_pct"],
        "v2_yield_pct": sh_v2["yield_pct"],
        "v2_gt2_accepted_pct": sh_v2["gt2_accepted_pct"],
        "v2_mae_bpm": sh_v2["mae_bpm"],
    }

    # V2-PR2: 0.25 BPM/s boundary yield >= 5x v1 (>=18% vs <5%), gt2_acc <= 2%, MAE <= 0.75
    r25_v2 = results_by_scenario["ramp_0p25"]["P6_hann_prior7p0_gate2p5_dual"]
    r25_v1 = v1_unseen_by_scenario["ramp_0p25"]["P6_hann_prior7p0_gate2p5_dual"]
    ratio = (r25_v2["yield_pct"] / r25_v1["yield_pct"]) if r25_v1["yield_pct"] > 0 else float("inf")
    pr2_ok = (
        r25_v1["yield_pct"] < 5.0
        and r25_v2["yield_pct"] >= 18.0
        and ratio >= 5.0
        and r25_v2["gt2_accepted_pct"] is not None
        and r25_v2["gt2_accepted_pct"] <= 2.0
        and r25_v2["mae_bpm"] is not None
        and r25_v2["mae_bpm"] <= 0.75
    )
    audits["V2_PR2_ramp_0p25_yield_and_mae_replicate"] = {
        "verdict": "CONFIRMED" if pr2_ok else "REFINED",
        "v1_unseen_yield_pct": r25_v1["yield_pct"],
        "v2_yield_pct": r25_v2["yield_pct"],
        "yield_ratio": round(ratio, 2) if math.isfinite(ratio) else None,
        "v2_gt2_accepted_pct": r25_v2["gt2_accepted_pct"],
        "v2_mae_bpm": r25_v2["mae_bpm"],
    }

    # V2-PR3: Centered-burst blind spot closes prospectively
    sb_p5 = results_by_scenario["short_burst_transient"]["P5_hann_prior7p0_gate2p5_cam"]["gt2_overall_pct"]
    sb_p6 = results_by_scenario["short_burst_transient"]["P6_hann_prior7p0_gate2p5_dual"]
    sb_red = 100.0 * (1.0 - sb_p6["gt2_overall_pct"] / sb_p5) if sb_p5 > 0 else 0.0
    pr3_ok = sb_p5 >= 5.0 and sb_red >= 60.0 and sb_p6["gt2_overall_pct"] <= 2.5 and sb_p6["yield_pct"] >= 15.0
    audits["V2_PR3_centered_burst_blindspot_closes"] = {
        "verdict": "CONFIRMED" if pr3_ok else "REFINED",
        "p5_gt2_overall_pct": sb_p5,
        "p6_gt2_overall_pct": sb_p6["gt2_overall_pct"],
        "rel_reduction_vs_p5_pct": round(sb_red, 2),
        "p6_yield_pct": sb_p6["yield_pct"],
    }

    # V2-PR4: Zero non-cardiac noise leakage
    nc1 = v2_nc["NC1_white_noise_false_accept"]
    nc2 = v2_nc["NC2_colored_motion_false_accept"]
    pr4_ok = (
        nc1["p6_false_accept_pct"] <= 0.5
        and nc2["p6_false_accept_pct"] <= 2.0
        and (nc1["delta_vs_v1_pp"] is not None and nc1["delta_vs_v1_pp"] < 1.0)
        and (nc2["delta_vs_v1_pp"] is not None and nc2["delta_vs_v1_pp"] < 1.0)
    )
    audits["V2_PR4_non_cardiac_noise_non_leakage"] = {
        "verdict": "CONFIRMED" if pr4_ok else "REFINED",
        "white_false_accept_pct": nc1["p6_false_accept_pct"],
        "white_delta_vs_v1_pp": nc1["delta_vs_v1_pp"],
        "colored_false_accept_pct": nc2["p6_false_accept_pct"],
        "colored_delta_vs_v1_pp": nc2["delta_vs_v1_pp"],
    }

    # V2-PR5: Low-SNR cardiac cliff remains accurate
    ls_v2 = results_by_scenario["stress_low_snr_cardiac"]["P6_hann_prior7p0_gate2p5_dual"]
    ls_v1 = v1_unseen_by_scenario["stress_low_snr_cardiac"]["P6_hann_prior7p0_gate2p5_dual"]
    pr5_ok = (
        ls_v2["yield_pct"] > ls_v1["yield_pct"]
        and ls_v2["gt2_overall_pct"] <= 1.0
        and (ls_v2["mae_bpm"] is None or ls_v2["mae_bpm"] <= 0.75)
    )
    audits["V2_PR5_low_snr_cardiac_remains_accurate"] = {
        "verdict": "CONFIRMED" if pr5_ok else "REFINED",
        "v1_unseen_yield_pct": ls_v1["yield_pct"],
        "v2_yield_pct": ls_v2["yield_pct"],
        "v2_gt2_overall_pct": ls_v2["gt2_overall_pct"],
        "v2_mae_bpm": ls_v2["mae_bpm"],
    }

    # V2-PR6: 20 s Watch guard holds at extreme 4 s / 10 s lag mismatch
    nc4 = v2_nc["NC4_adversarial_extreme_lag_bursts"]
    pr6_ok = (
        nc4["rel_reduction_vs_p1_pct"] >= 80.0
        and nc4["rel_reduction_vs_p2_pct"] >= 80.0
        and nc4["p6_gt2_overall_pct"] <= 3.0
        and nc4["p6_gt2_overall_pct"] < nc4["p5_gt2_overall_pct"]
        and nc4["p6_yield_pct"] >= 25.0
    )
    audits["V2_PR6_extreme_lag_adversarial_bursts"] = {
        "verdict": "CONFIRMED" if pr6_ok else "REFINED",
        "p1_gt2_overall_pct": nc4["p1_gt2_overall_pct"],
        "p2_gt2_overall_pct": nc4["p2_gt2_overall_pct"],
        "p5_gt2_overall_pct": nc4["p5_gt2_overall_pct"],
        "p6_gt2_overall_pct": nc4["p6_gt2_overall_pct"],
        "p6_yield_pct": nc4["p6_yield_pct"],
    }

    # V2-PR7: Dual scorecard (6/6 V2 + 4/4 NC; 5/6 verbatim Legacy v1)
    v2_n = sum(1 for g in v2_gates.values() if g["pass"])
    nc_n = sum(1 for g in v2_nc.values() if g["pass"])
    leg_n = sum(1 for g in legacy_v1_gates.values() if g["pass"])
    pr7_ok = v2_n == 6 and nc_n == 4 and leg_n == 5
    audits["V2_PR7_honest_dual_scorecard"] = {
        "verdict": "CONFIRMED" if pr7_ok else "REFINED",
        "v2_gates_passed": v2_n,
        "v2_nc_passed": nc_n,
        "legacy_v1_gates_passed": leg_n,
    }

    return audits


def run_benchmark(
    seeds: Sequence[int] = LOCKED_SEEDS,
    *,
    ablation_enbw_and_20s_guard: bool = False,
    scenarios: Sequence[ScenarioSpec] = CORE_SCENARIO_SPECS,
    balanced_lag_kernels: bool = False,
    mode_label: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute the locked benchmark over the specified scenarios and seeds."""
    t0 = time.perf_counter()
    policy_ids = [p.policy_id for p in POLICY_SPECS]
    half_mass_min = HALF_MASS_DENSITY_ENBW if ablation_enbw_and_20s_guard else MASS_DENSITY_MIN

    scenario_accs: Dict[str, Dict[str, Accumulator]] = {}
    oracle_steady_counts: Dict[str, Tuple[int, int]] = {}
    lag_grid_accs: Dict[str, Dict[str, Accumulator]] = {
        f"{tau:.1f}": {pid: Accumulator() for pid in policy_ids}
        for tau in STRATIFIED_LAGS_S
    }
    total_unique_windows = 0
    total_trials = 0

    for spec in scenarios:
        accs = {pid: Accumulator() for pid in policy_ids}
        scenario_accs[spec.scenario_id] = accs
        n_steady = 0
        n_total_a = 0
        for idx, seed in enumerate(seeds):
            trial = generate_trial(
                spec.scenario_id,
                seed,
                trial_index=idx,
                balanced_lag_kernels=balanced_lag_kernels,
            )
            total_trials += 1
            if trial.anchor_oracle_steady is not None:
                n_steady += sum(1 for ok in trial.anchor_oracle_steady if ok)
                n_total_a += len(trial.anchor_oracle_steady)
            lag_bucket = (
                lag_grid_accs[f"{trial.tau_watch_true:.1f}"]
                if spec.scenario_id == "watch_lag_grid_0p75"
                else None
            )
            total_unique_windows += _evaluate_trial(
                trial,
                POLICY_SPECS,
                accs,
                lag_bucket_acc=lag_bucket,
                half_mass_density_min=half_mass_min,
                align_ref_guard_to_hann_window=ablation_enbw_and_20s_guard,
            )
        oracle_steady_counts[spec.scenario_id] = (n_steady, n_total_a)

    wall_time_s = time.perf_counter() - t0
    peak_rss_mb = _peak_rss_mb()

    results_by_scenario: Dict[str, Dict[str, Dict[str, Any]]] = {
        sid: {pid: acc.summary() for pid, acc in p_map.items()}
        for sid, p_map in scenario_accs.items()
    }
    pooled_ramps: Dict[str, Dict[str, Any]] = {
        pid: _merge_accumulators([scenario_accs[sid][pid] for sid in POOLED_RAMP_SCENARIOS]).summary()
        for pid in policy_ids
    }
    lag_grid_by_tau: Dict[str, Dict[str, Dict[str, Any]]] = {
        tau_key: {pid: acc.summary() for pid, acc in p_map.items()}
        for tau_key, p_map in lag_grid_accs.items()
    }
    oracle_steady_pct = {
        sid: round(100.0 * n_s / n_t, 2) if n_t else 0.0
        for sid, (n_s, n_t) in oracle_steady_counts.items()
    }

    gates = evaluate_gates(
        results_by_scenario, pooled_ramps, lag_grid_by_tau, wall_time_s, peak_rss_mb
    )
    predictions = audit_predictions(results_by_scenario, lag_grid_by_tau)

    mode = (
        mode_label
        if mode_label is not None
        else ("posthoc_ablation_enbw_20s_guard" if ablation_enbw_and_20s_guard else "preregistered_locked")
    )

    return {
        "meta": {
            "mode": mode,
            "half_mass_density_min": half_mass_min,
            "align_ref_guard_to_hann_window": ablation_enbw_and_20s_guard,
            "balanced_lag_kernels": balanced_lag_kernels,
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "seeds": list(seeds),
            "n_scenarios": len(scenarios),
            "n_trials": total_trials,
            "unique_camera_windows_evaluated": total_unique_windows,
            "wall_time_s": round(wall_time_s, 3),
            "peak_rss_mb": round(peak_rss_mb, 2),
        },
        "policies": [
            {
                "policy_id": p.policy_id,
                "label": p.label,
                "pairing_mode": p.pairing_mode,
                "tau_mode": p.tau_mode,
                "camera_gate": p.camera_gate,
                "use_ref_guard": p.use_ref_guard,
            }
            for p in POLICY_SPECS
        ],
        "scenarios": results_by_scenario,
        "oracle_steady_pct_by_scenario": oracle_steady_pct,
        "pooled_ramps_0p50_to_3p00": pooled_ramps,
        "watch_lag_grid_0p75_by_tau": lag_grid_by_tau,
        "gates": gates,
        "predictions": predictions,
        "all_gates_passed": all(g["pass"] for g in gates.values()),
    }


def run_v2_prospective(
    seeds: Sequence[int] = PROSPECTIVE_V2_SEEDS,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Run the preregistered v2 unseen-seed cohort + paired v1 unseen control."""
    v2_report = run_benchmark(
        seeds,
        ablation_enbw_and_20s_guard=True,
        scenarios=SCENARIO_SPECS,
        balanced_lag_kernels=True,
        mode_label="v2_prospective_unseen_seeds",
    )
    v1_control = run_benchmark(
        seeds,
        ablation_enbw_and_20s_guard=False,
        scenarios=SCENARIO_SPECS,
        balanced_lag_kernels=True,
        mode_label="v1_control_unseen_seeds",
    )

    v2_gates, v2_nc = evaluate_v2_gates(
        v2_report["scenarios"],
        v2_report["pooled_ramps_0p50_to_3p00"],
        v2_report["watch_lag_grid_0p75_by_tau"],
        v2_report["meta"]["wall_time_s"],
        v2_report["meta"]["peak_rss_mb"],
        v1_unseen_by_scenario=v1_control["scenarios"],
    )
    v2_predictions = audit_v2_predictions(
        v2_report["scenarios"],
        v1_control["scenarios"],
        v2_gates,
        v2_nc,
        v2_report["gates"],
    )

    # Paired v2 vs v1 P6 comparison table on the exact same unseen cohort.
    paired_p6: Dict[str, Dict[str, Any]] = {}
    for spec in SCENARIO_SPECS:
        sid = spec.scenario_id
        s_v1 = v1_control["scenarios"][sid]["P6_hann_prior7p0_gate2p5_dual"]
        s_v2 = v2_report["scenarios"][sid]["P6_hann_prior7p0_gate2p5_dual"]
        paired_p6[sid] = {
            "v1_yield_pct": s_v1["yield_pct"],
            "v2_yield_pct": s_v2["yield_pct"],
            "delta_yield_pp": round(s_v2["yield_pct"] - s_v1["yield_pct"], 2),
            "v1_gt2_overall_pct": s_v1["gt2_overall_pct"],
            "v2_gt2_overall_pct": s_v2["gt2_overall_pct"],
            "v1_mae_bpm": s_v1["mae_bpm"],
            "v2_mae_bpm": s_v2["mae_bpm"],
        }

    v2_report["v2_gates"] = v2_gates
    v2_report["v2_negative_controls"] = v2_nc
    v2_report["v2_predictions"] = v2_predictions
    v2_report["v2_vs_v1_unseen_p6"] = paired_p6
    v2_report["legacy_v1_gates_passed_count"] = sum(
        1 for g in v2_report["gates"].values() if g["pass"]
    )
    v2_report["all_v2_gates_passed"] = all(g["pass"] for g in v2_gates.values())
    v2_report["all_v2_nc_passed"] = all(g["pass"] for g in v2_nc.values())
    v2_report["promotion_ready"] = (
        v2_report["all_v2_gates_passed"] and v2_report["all_v2_nc_passed"]
    )
    v2_report["meta"]["v1_control_wall_time_s"] = v1_control["meta"]["wall_time_s"]
    return v2_report, v1_control


def _print_summary(report: Dict[str, Any]) -> None:
    meta = report["meta"]
    print(
        f"Lag-Alignment Benchmark [{meta['mode']}]: {meta['n_trials']} trials, "
        f"{meta['unique_camera_windows_evaluated']} unique 20 s windows | "
        f"wall={meta['wall_time_s']:.3f} s, peak_rss={meta['peak_rss_mb']:.2f} MB"
    )
    print("\n=== Pooled Ramps (0.50, 1.00, 2.00, 3.00 BPM/s) ===")
    for pid, stats in report["pooled_ramps_0p50_to_3p00"].items():
        print(
            f"  {pid:32s} yield={stats['yield_pct']:6.2f}%  "
            f"gt2_all={stats['gt2_overall_pct']:6.2f}%  "
            f"gt2_acc={str(stats['gt2_accepted_pct']):>6s}%  "
            f"mae={str(stats['mae_bpm']):>6s}  "
            f"bias_r={str(stats['ramp_aligned_bias_bpm']):>7s}"
        )

    print("\n=== Key Scenarios (P1 vs P2 vs P5 vs P6 vs P7) ===")
    focus = (
        "P1_causal_legacy",
        "P2_midpoint_legacy",
        "P5_hann_prior7p0_gate2p5_cam",
        "P6_hann_prior7p0_gate2p5_dual",
        "P7_hann_benchcal_legacy",
    )
    for sid, p_map in report["scenarios"].items():
        parts = []
        for pid in focus:
            short = pid.split("_")[0]
            st = p_map[pid]
            parts.append(f"{short}:y={st['yield_pct']:.1f}%/e2={st['gt2_overall_pct']:.1f}%/mae={st['mae_bpm']}")
        print(f"  {sid:26s} | " + " | ".join(parts))

    if "v2_gates" in report:
        print("\n=== V2 Prospective Gates (V2-G1..V2-G6) ===")
        for gid, g in report["v2_gates"].items():
            print(f"  [{'PASS' if g['pass'] else 'FAIL'}] {gid}")
        print("\n=== V2 Negative-Control & Stress Gates (NC1..NC4) ===")
        for gid, g in report["v2_negative_controls"].items():
            print(f"  [{'PASS' if g['pass'] else 'FAIL'}] {gid}")
        print("\n=== Legacy V1 Verbatim Audit (G1..G6 on Unseen Seeds) ===")
        for gid, g in report["gates"].items():
            print(f"  [{'PASS' if g['pass'] else 'FAIL'}] {gid}")
        print(
            f"\nV2 GATES: {sum(1 for g in report['v2_gates'].values() if g['pass'])}/6 | "
            f"NC CONTROLS: {sum(1 for g in report['v2_negative_controls'].values() if g['pass'])}/4 | "
            f"LEGACY V1: {report['legacy_v1_gates_passed_count']}/6 | "
            f"PROMOTION READY: {report['promotion_ready']}"
        )
    else:
        print("\n=== Gates (G1-G6) ===")
        for gid, g in report["gates"].items():
            status = "PASS" if g["pass"] else "FAIL"
            print(f"  [{status}] {gid}")
        print(f"\nALL GATES PASSED: {report['all_gates_passed']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Hann-kernel lag-matched alignment benchmark.")
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Path to write structured JSON results.",
    )
    parser.add_argument(
        "--ablation",
        action="store_true",
        help="Run v1 post-hoc diagnostic ablation on v1 seeds 20000..20014.",
    )
    parser.add_argument(
        "--v2-prospective",
        action="store_true",
        help="Run preregistered v2 unseen-seed prospective cohort (30000..30019) + adversarial controls + paired v1 control.",
    )
    parser.add_argument(
        "--v3-prospective",
        action="store_true",
        help="Run preregistered v3 unseen-seed prospective cohort (60000..60019) + adversarial controls.",
    )
    args = parser.parse_args()

    if args.v3_prospective:
        v3_report, v1_control = run_v2_prospective(PROSPECTIVE_V3_SEEDS)
        v3_report["meta"]["mode"] = "v3_prospective_unseen_seeds"
        out_v3 = args.output if args.output is not None else Path(__file__).with_name("results_v3_prospective.json")
        out_v3.write_text(json.dumps(v3_report, indent=2) + "\n", encoding="utf-8")
        _print_summary(v3_report)
        return

    if args.v2_prospective:
        v2_report, v1_control = run_v2_prospective(PROSPECTIVE_V2_SEEDS)
        out_v2 = args.output if args.output is not None else Path(__file__).with_name("results_v2_prospective.json")
        out_v1 = out_v2.with_name("results_v1_unseen_control.json")
        out_v2.write_text(json.dumps(v2_report, indent=2) + "\n", encoding="utf-8")
        out_v1.write_text(json.dumps(v1_control, indent=2) + "\n", encoding="utf-8")
        _print_summary(v2_report)
        return

    out_path = args.output
    if out_path is None:
        fname = "ablation_diagnostics.json" if args.ablation else "results.json"
        out_path = Path(__file__).with_name(fname)
    report = run_benchmark(
        LOCKED_SEEDS,
        ablation_enbw_and_20s_guard=args.ablation,
        scenarios=CORE_SCENARIO_SPECS,
    )
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    _print_summary(report)


if __name__ == "__main__":
    main()
