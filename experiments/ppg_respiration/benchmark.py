"""Prospective synthetic belt-aligned benchmark for facial rPPG vs optical motion.

Evaluates all 8 predeclared estimators across all 10 scenarios x 3 fresh seeds
(120 synthetic belt-aligned 60 s windows), recording:
  - MAE, RMSE, signed bias, fraction > 2.0 bpm (breaths/min)
  - Retained coverage and abstention rate
  - Decoy/artifact false-accept rate (`decoy_lock_rate`) and bad emission rate (> 2.5 bpm)
  - Per-window runtime (mean & p95 ms on local CPU)
  - Automated pass/fail evaluation against Commit-1 locked `PassFailThresholds`

Pure Python standard library (Python 3.9+, numpy-free).

Run:
    python3 experiments/ppg_respiration/benchmark.py
"""

from __future__ import annotations

import json
import math
import random
import time
from pathlib import Path
from statistics import mean, median
from typing import Any, Dict, List, Sequence, Tuple

try:
    from experiments.respiration.belt_adapter import is_decoy_lock
    from experiments.respiration.estimator import MotionAbstentionConfig
except ImportError:
    import sys

    _REPO_ROOT = Path(__file__).resolve().parents[2]
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    from experiments.respiration.belt_adapter import is_decoy_lock
    from experiments.respiration.estimator import MotionAbstentionConfig

try:
    from .estimators import (
        combine_rppg_consensus,
        estimate_optical_motion_3roi,
        estimate_optical_motion_4roi,
        estimate_rppg_riav,
        estimate_rppg_riiv,
        estimate_rppg_rsa,
        extract_pos_cardiac,
        fuse_with_disagreement_veto,
    )
    from .fixtures import BeltAlignedTrialFixture, generate_trial_fixture
    from .protocol import (
        BENCHMARK_SEEDS,
        CANDIDATE_ESTIMATORS,
        FusionConfig,
        PassFailThresholds,
        RPPGRespirationConfig,
        SCENARIO_ORDER,
        TRIALS_PER_SEED,
        export_predeclared_protocol,
    )
except ImportError:
    from estimators import (  # type: ignore[no-redef]
        combine_rppg_consensus,
        estimate_optical_motion_3roi,
        estimate_optical_motion_4roi,
        estimate_rppg_riav,
        estimate_rppg_riiv,
        estimate_rppg_rsa,
        extract_pos_cardiac,
        fuse_with_disagreement_veto,
    )
    from fixtures import BeltAlignedTrialFixture, generate_trial_fixture  # type: ignore[no-redef]
    from protocol import (  # type: ignore[no-redef]
        BENCHMARK_SEEDS,
        CANDIDATE_ESTIMATORS,
        FusionConfig,
        PassFailThresholds,
        RPPGRespirationConfig,
        SCENARIO_ORDER,
        TRIALS_PER_SEED,
        export_predeclared_protocol,
    )


def _percentile(values: Sequence[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def evaluate_trial(
    fixture: BeltAlignedTrialFixture,
    rppg_cfg: RPPGRespirationConfig = RPPGRespirationConfig(),
    fusion_cfg: FusionConfig = FusionConfig(),
    motion_cfg: MotionAbstentionConfig = MotionAbstentionConfig(),
) -> Dict[str, Any]:
    """Score all 8 predeclared estimators on one belt-aligned trial with timings."""
    t0 = time.perf_counter()
    m3 = estimate_optical_motion_3roi(
        fixture.motion_timestamps_s,
        fixture.left_frames,
        fixture.right_frames,
        fixture.ref_frames,
        config=motion_cfg,
    )
    t_m3_ms = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    m4 = estimate_optical_motion_4roi(
        fixture.motion_timestamps_s,
        fixture.left_frames,
        fixture.right_frames,
        fixture.ref_frames,
        fixture.chest_frames,
        config=motion_cfg,
    )
    t_m4_ms = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    riiv = estimate_rppg_riiv(fixture.rgb_timestamps_s, fixture.rgb_series, config=rppg_cfg)
    t_riiv_ms = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    cardiac = extract_pos_cardiac(fixture.rgb_timestamps_s, fixture.rgb_series, config=rppg_cfg)
    t_cardiac_ms = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    riav = estimate_rppg_riav(
        fixture.rgb_timestamps_s, fixture.rgb_series, config=rppg_cfg, cardiac=cardiac
    )
    t_riav_only_ms = (time.perf_counter() - t0) * 1000.0
    t_riav_ms = t_cardiac_ms + t_riav_only_ms

    t0 = time.perf_counter()
    rsa = estimate_rppg_rsa(
        fixture.rgb_timestamps_s, fixture.rgb_series, config=rppg_cfg, cardiac=cardiac
    )
    t_rsa_only_ms = (time.perf_counter() - t0) * 1000.0
    t_rsa_ms = t_cardiac_ms + t_rsa_only_ms

    t0 = time.perf_counter()
    consensus = combine_rppg_consensus(
        riiv, riav, rsa, config=rppg_cfg, hr_bpm=cardiac.hr_bpm
    )
    t_cons_logic_ms = (time.perf_counter() - t0) * 1000.0
    # End-to-end rPPG consensus runs POS once + RIIV + RIAV + RSA + consensus logic
    t_cons_ms = t_riiv_ms + t_cardiac_ms + t_riav_only_ms + t_rsa_only_ms + t_cons_logic_ms

    t0 = time.perf_counter()
    f_strict = fuse_with_disagreement_veto(
        m3, consensus, fusion_config=fusion_cfg, allow_single_cue_fallback=False
    )
    t_f_strict_ms = t_m3_ms + t_cons_ms + (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    f_fallback = fuse_with_disagreement_veto(
        m3, consensus, fusion_config=fusion_cfg, allow_single_cue_fallback=True
    )
    t_f_fallback_ms = t_m3_ms + t_cons_ms + (time.perf_counter() - t0) * 1000.0

    return {
        "scenario": fixture.scenario,
        "seed": fixture.seed,
        "trial": fixture.trial_idx,
        "true_rr_bpm": fixture.true_rr_bpm,
        "belt_reference_bpm": fixture.belt_reference_bpm,
        "belt_breath_count": fixture.belt_breath_count,
        "hr_bpm": fixture.hr_bpm,
        "pulse_snr_db": cardiac.pulse_snr_db,
        "decoy_or_artifact_bpm": fixture.decoy_or_artifact_bpm,
        "is_decoy_or_artifact": fixture.is_decoy_or_artifact,
        "methods": {
            "optical_motion_3roi": m3,
            "optical_motion_4roi": m4,
            "rppg_riiv": riiv,
            "rppg_riav": riav,
            "rppg_rsa": rsa,
            "rppg_consensus": consensus,
            "fusion_strict_veto": f_strict,
            "fusion_fallback_veto": f_fallback,
        },
        "runtimes_ms": {
            "optical_motion_3roi": t_m3_ms,
            "optical_motion_4roi": t_m4_ms,
            "rppg_riiv": t_riiv_ms,
            "rppg_riav": t_riav_ms,
            "rppg_rsa": t_rsa_ms,
            "rppg_consensus": t_cons_ms,
            "fusion_strict_veto": t_f_strict_ms,
            "fusion_fallback_veto": t_f_fallback_ms,
        },
    }


def _summarize_scenario(
    rows: Sequence[Dict[str, Any]],
    constant_bpm: float,
    shuffle_seed: int,
) -> Dict[str, Any]:
    n = len(rows)
    refs = [float(r["belt_reference_bpm"]) for r in rows]
    decoys = [float(r["decoy_or_artifact_bpm"]) for r in rows if r["decoy_or_artifact_bpm"] is not None]
    snrs = [float(r["pulse_snr_db"]) for r in rows]
    const_errs = [abs(constant_bpm - y) for y in refs]

    rng = random.Random(shuffle_seed)
    shuffled_refs = list(refs)
    if len(shuffled_refs) > 1:
        rng.shuffle(shuffled_refs)
        if shuffled_refs == refs:
            shuffled_refs = shuffled_refs[1:] + shuffled_refs[:1]

    methods_out: Dict[str, Any] = {}
    for m_name in CANDIDATE_ESTIMATORS:
        accepted = 0
        errs: List[float] = []
        signed: List[float] = []
        shuf_errs: List[float] = []
        decoy_locks = 0
        decoy_scorable = 0
        bad_emissions = 0
        reasons: Dict[str, int] = {}
        runtimes: List[float] = []

        for idx, r in enumerate(rows):
            res = r["methods"][m_name]
            runtimes.append(float(r["runtimes_ms"][m_name]))
            pred = res["bpm"]
            y = float(r["belt_reference_bpm"])
            d_bpm = r["decoy_or_artifact_bpm"]
            if d_bpm is not None and abs(y - float(d_bpm)) >= 3.0:
                decoy_scorable += 1
            if pred is None:
                for reason in res.get("reasons", []):
                    reasons[reason] = reasons.get(reason, 0) + 1
            else:
                accepted += 1
                err = abs(float(pred) - y)
                errs.append(err)
                signed.append(float(pred) - y)
                shuf_errs.append(abs(float(pred) - shuffled_refs[idx]))
                if err > 2.5:
                    bad_emissions += 1
                if d_bpm is not None and is_decoy_lock(float(pred), y, float(d_bpm)):
                    decoy_locks += 1

        methods_out[m_name] = {
            "accepted": accepted,
            "retained_coverage": round(accepted / n, 3) if n else 0.0,
            "abstention_rate": round(1.0 - (accepted / n), 3) if n else 0.0,
            "mae_bpm": round(mean(errs), 3) if errs else None,
            "rmse_bpm": round(math.sqrt(mean([e * e for e in errs])), 3) if errs else None,
            "signed_bias_bpm": round(mean(signed), 3) if signed else None,
            "fraction_over_2_bpm": (
                round(sum(1 for e in errs if e > 2.0) / len(errs), 3) if errs else None
            ),
            "bad_emission_rate_over_2_5_bpm": round(bad_emissions / n, 3) if n else 0.0,
            "shuffled_reference_mae_bpm": round(mean(shuf_errs), 3) if shuf_errs else None,
            "decoy_scorable_windows": decoy_scorable,
            "decoy_false_accept_rate": (
                round(decoy_locks / decoy_scorable, 3) if decoy_scorable > 0 else None
            ),
            "mean_runtime_ms": round(mean(runtimes), 2) if runtimes else 0.0,
            "p95_runtime_ms": round(_percentile(runtimes, 95.0), 2) if runtimes else 0.0,
            "abstention_reasons": reasons,
        }

    return {
        "trials": n,
        "belt_reference_range_bpm": [round(min(refs), 2), round(max(refs), 2)] if refs else None,
        "decoy_or_artifact_range_bpm": [round(min(decoys), 2), round(max(decoys), 2)] if decoys else None,
        "mean_pulse_snr_db": round(mean(snrs), 2) if snrs else None,
        "constant_control_bpm": round(constant_bpm, 2),
        "constant_control_mae_bpm": round(mean(const_errs), 3) if const_errs else None,
        "methods": methods_out,
    }


def evaluate_predeclared_gates(
    scenarios: Dict[str, Any],
    runtime_summary: Dict[str, Dict[str, float]],
    thresholds: PassFailThresholds = PassFailThresholds(),
) -> Dict[str, Dict[str, Any]]:
    """Evaluate every Commit-1 locked hypothesis gate without modifying thresholds."""
    gates: Dict[str, Dict[str, Any]] = {}

    # H1: clean resting 8-24 bpm
    c_clean = scenarios["clean_resting_8_24_bpm"]["methods"]
    h1_checks = {
        "fusion_strict_cov": c_clean["fusion_strict_veto"]["retained_coverage"] >= thresholds.clean_min_coverage,
        "fusion_strict_mae": (
            c_clean["fusion_strict_veto"]["mae_bpm"] is not None
            and c_clean["fusion_strict_veto"]["mae_bpm"] <= thresholds.clean_max_mae_bpm
        ),
        "fusion_strict_bad": (
            c_clean["fusion_strict_veto"]["bad_emission_rate_over_2_5_bpm"]
            <= thresholds.clean_max_bad_emission_rate
        ),
        "rppg_consensus_cov": c_clean["rppg_consensus"]["retained_coverage"] >= thresholds.clean_min_coverage,
        "rppg_consensus_mae": (
            c_clean["rppg_consensus"]["mae_bpm"] is not None
            and c_clean["rppg_consensus"]["mae_bpm"] <= thresholds.clean_max_mae_bpm
        ),
        "motion_3roi_cov": c_clean["optical_motion_3roi"]["retained_coverage"] >= 0.90,
        "motion_3roi_mae": (
            c_clean["optical_motion_3roi"]["mae_bpm"] is not None
            and c_clean["optical_motion_3roi"]["mae_bpm"] <= thresholds.clean_max_mae_bpm
        ),
    }
    gates["H1_clean_resting_range"] = {"passed": all(h1_checks.values()), "checks": h1_checks}

    # H2: whole-torso heave & symmetric shoulder shrug decoy veto
    c_torso = scenarios["whole_torso_sway_heave_decoy"]["methods"]
    c_shrug = scenarios["symmetric_shoulder_shrug_decoy"]["methods"]
    h2_checks = {
        "torso_motion_3roi_fails": (
            (c_torso["optical_motion_3roi"]["decoy_false_accept_rate"] or 0.0)
            >= thresholds.motion_baseline_expected_decoy_lock_min
        ),
        "torso_motion_4roi_fails": (
            (c_torso["optical_motion_4roi"]["decoy_false_accept_rate"] or 0.0)
            >= thresholds.motion_baseline_expected_decoy_lock_min
        ),
        "shrug_motion_3roi_fails": (
            (c_shrug["optical_motion_3roi"]["decoy_false_accept_rate"] or 0.0)
            >= thresholds.motion_baseline_expected_decoy_lock_min
        ),
        "torso_strict_veto_safe": (
            (c_torso["fusion_strict_veto"]["decoy_false_accept_rate"] or 0.0)
            <= thresholds.decoy_max_false_accept_rate
            and c_torso["fusion_strict_veto"]["bad_emission_rate_over_2_5_bpm"]
            <= thresholds.decoy_max_bad_emission_rate
        ),
        "shrug_strict_veto_safe": (
            (c_shrug["fusion_strict_veto"]["decoy_false_accept_rate"] or 0.0)
            <= thresholds.decoy_max_false_accept_rate
            and c_shrug["fusion_strict_veto"]["bad_emission_rate_over_2_5_bpm"]
            <= thresholds.decoy_max_bad_emission_rate
        ),
    }
    gates["H2_decoy_veto_breakthrough"] = {"passed": all(h2_checks.values()), "checks": h2_checks}

    # H3: 0.25 Hz achromatic & chromatic screen flicker
    c_fa = scenarios["screen_flicker_025hz_achromatic"]["methods"]
    c_fc = scenarios["screen_flicker_025hz_chromatic"]["methods"]
    h3_checks = {
        "achrom_riiv_locks": (
            (c_fa["rppg_riiv"]["decoy_false_accept_rate"] or 0.0)
            >= thresholds.riiv_flicker_expected_lock_min
        ),
        "achrom_strict_veto_recovers": (
            (c_fa["fusion_strict_veto"]["decoy_false_accept_rate"] or 0.0)
            <= thresholds.flicker_fusion_max_false_accept_rate
            and c_fa["fusion_strict_veto"]["mae_bpm"] is not None
            and c_fa["fusion_strict_veto"]["mae_bpm"] <= thresholds.flicker_achromatic_max_mae_bpm
        ),
        "chrom_riiv_locks": (
            (c_fc["rppg_riiv"]["decoy_false_accept_rate"] or 0.0)
            >= thresholds.riiv_flicker_expected_lock_min
        ),
        "chrom_riav_degrades": (
            c_fc["rppg_riav"]["bad_emission_rate_over_2_5_bpm"] >= 0.25
            or c_fc["rppg_riav"]["abstention_rate"] >= 0.25
        ),
        "chrom_strict_veto_safe": (
            (c_fc["fusion_strict_veto"]["decoy_false_accept_rate"] or 0.0)
            <= thresholds.flicker_fusion_max_false_accept_rate
        ),
    }
    gates["H3_flicker_failure_and_separation"] = {"passed": all(h3_checks.values()), "checks": h3_checks}

    # H4: low-SNR facial pulse & suppressed RSA
    c_low = scenarios["low_snr_facial_pulse"]["methods"]
    c_rsa = scenarios["suppressed_rsa_clean_breathing"]["methods"]
    h4_checks = {
        "low_snr_riav_abstains": c_low["rppg_riav"]["retained_coverage"] <= thresholds.low_snr_max_coverage,
        "low_snr_rsa_abstains": c_low["rppg_rsa"]["retained_coverage"] <= thresholds.low_snr_max_coverage,
        "low_snr_consensus_abstains": (
            c_low["rppg_consensus"]["retained_coverage"] <= thresholds.low_snr_max_coverage
        ),
        "low_snr_strict_abstains": (
            c_low["fusion_strict_veto"]["retained_coverage"] <= thresholds.low_snr_max_coverage
            and c_low["fusion_strict_veto"]["bad_emission_rate_over_2_5_bpm"]
            <= thresholds.low_snr_max_bad_emission_rate
        ),
        "suppressed_rsa_fails_or_abstains": (
            c_rsa["rppg_rsa"]["retained_coverage"] <= 0.35
            or (
                c_rsa["rppg_rsa"]["mae_bpm"] is not None
                and c_rsa["rppg_rsa"]["mae_bpm"] > thresholds.suppressed_rsa_max_rsa_coverage_or_fail_mae
            )
        ),
        "suppressed_rsa_consensus_recovers": (
            c_rsa["rppg_consensus"]["retained_coverage"] >= thresholds.suppressed_rsa_min_consensus_coverage
            and c_rsa["rppg_consensus"]["mae_bpm"] is not None
            and c_rsa["rppg_consensus"]["mae_bpm"] <= thresholds.suppressed_rsa_max_consensus_mae_bpm
        ),
        "suppressed_rsa_strict_recovers": (
            c_rsa["fusion_strict_veto"]["retained_coverage"] >= thresholds.suppressed_rsa_min_consensus_coverage
            and c_rsa["fusion_strict_veto"]["mae_bpm"] is not None
            and c_rsa["fusion_strict_veto"]["mae_bpm"] <= thresholds.suppressed_rsa_max_consensus_mae_bpm
        ),
    }
    gates["H4_low_snr_and_suppressed_rsa_limits"] = {"passed": all(h4_checks.values()), "checks": h4_checks}

    # H5: cardiac-harmonic / beat-Nyquist aliasing
    c_ali = scenarios["cardiac_harmonic_aliasing_bradycardia"]["methods"]
    h5_checks = {
        "aliasing_riav_fails": (
            (c_ali["rppg_riav"]["mae_bpm"] is not None and c_ali["rppg_riav"]["mae_bpm"] >= thresholds.aliasing_expected_beat_cue_min_mae_bpm)
            or c_ali["rppg_riav"]["bad_emission_rate_over_2_5_bpm"] >= 0.50
        ),
        "aliasing_rsa_fails": (
            (c_ali["rppg_rsa"]["mae_bpm"] is not None and c_ali["rppg_rsa"]["mae_bpm"] >= thresholds.aliasing_expected_beat_cue_min_mae_bpm)
            or c_ali["rppg_rsa"]["bad_emission_rate_over_2_5_bpm"] >= 0.50
        ),
        "aliasing_consensus_misled": (
            (c_ali["rppg_consensus"]["mae_bpm"] is not None and c_ali["rppg_consensus"]["mae_bpm"] >= thresholds.aliasing_expected_beat_cue_min_mae_bpm)
            or c_ali["rppg_consensus"]["bad_emission_rate_over_2_5_bpm"] >= 0.50
        ),
        "aliasing_strict_veto_safe": (
            c_ali["fusion_strict_veto"]["bad_emission_rate_over_2_5_bpm"]
            <= thresholds.aliasing_fusion_max_bad_emission_rate
        ),
    }
    gates["H5_cardiac_nyquist_aliasing_limit"] = {"passed": all(h5_checks.values()), "checks": h5_checks}

    # H6: strict vs fallback & shared confounder limit
    c_lt = scenarios["low_snr_pulse_plus_torso_decoy"]["methods"]
    c_sh = scenarios["shared_sway_chromatic_lighting_limit"]["methods"]
    h6_checks = {
        "low_snr_torso_strict_safe": (
            (c_lt["fusion_strict_veto"]["decoy_false_accept_rate"] or 0.0)
            <= thresholds.low_snr_decoy_strict_max_false_accept
        ),
        "low_snr_torso_fallback_fails": (
            (c_lt["fusion_fallback_veto"]["decoy_false_accept_rate"] or 0.0)
            >= thresholds.low_snr_decoy_fallback_expected_lock_min
        ),
        "shared_confounder_breaks_strict": (
            (c_sh["fusion_strict_veto"]["decoy_false_accept_rate"] or 0.0)
            >= thresholds.shared_confounder_expected_strict_lock_min
        ),
    }
    gates["H6_strict_vs_fallback_and_shared_confounder"] = {
        "passed": all(h6_checks.values()),
        "checks": h6_checks,
    }

    # Runtime budget gate
    rt_checks = {
        m: runtime_summary[m]["mean_runtime_ms"] <= thresholds.max_mean_runtime_ms
        for m in CANDIDATE_ESTIMATORS
    }
    gates["runtime_budget"] = {"passed": all(rt_checks.values()), "checks": rt_checks}
    return gates


def run_benchmark(
    seeds: Sequence[int] = BENCHMARK_SEEDS,
    trials_per_seed: int = TRIALS_PER_SEED,
    rppg_cfg: RPPGRespirationConfig = RPPGRespirationConfig(),
    fusion_cfg: FusionConfig = FusionConfig(),
    motion_cfg: MotionAbstentionConfig = MotionAbstentionConfig(),
    thresholds: PassFailThresholds = PassFailThresholds(),
) -> Dict[str, Any]:
    """Run all 10 scenarios across all seeds and return structured benchmark report."""
    all_rows: Dict[str, List[Dict[str, Any]]] = {sc: [] for sc in SCENARIO_ORDER}
    per_seed_rows: Dict[int, Dict[str, List[Dict[str, Any]]]] = {
        int(s): {sc: [] for sc in SCENARIO_ORDER} for s in seeds
    }
    global_runtimes: Dict[str, List[float]] = {m: [] for m in CANDIDATE_ESTIMATORS}

    for s_idx, base_seed in enumerate(seeds):
        for c_idx, sc in enumerate(SCENARIO_ORDER):
            for t_idx in range(trials_per_seed):
                trial_seed = int(base_seed) + c_idx * 1009 + t_idx * 43 + s_idx * 17
                fixture = generate_trial_fixture(sc, trial_idx=t_idx, seed=trial_seed)
                row = evaluate_trial(
                    fixture,
                    rppg_cfg=rppg_cfg,
                    fusion_cfg=fusion_cfg,
                    motion_cfg=motion_cfg,
                )
                all_rows[sc].append(row)
                per_seed_rows[int(base_seed)][sc].append(row)
                for m in CANDIDATE_ESTIMATORS:
                    global_runtimes[m].append(row["runtimes_ms"][m])

    clean_median = median(
        float(r["belt_reference_bpm"]) for r in all_rows["clean_resting_8_24_bpm"]
    )
    scenarios_out: Dict[str, Any] = {}
    for c_idx, sc in enumerate(SCENARIO_ORDER):
        scenarios_out[sc] = _summarize_scenario(
            all_rows[sc],
            constant_bpm=clean_median,
            shuffle_seed=int(seeds[0]) + 700000 + c_idx,
        )

    runtime_summary: Dict[str, Dict[str, float]] = {
        m: {
            "mean_runtime_ms": round(mean(global_runtimes[m]), 2),
            "p95_runtime_ms": round(_percentile(global_runtimes[m], 95.0), 2),
        }
        for m in CANDIDATE_ESTIMATORS
    }

    per_seed_audit: Dict[str, Any] = {}
    for base_seed in seeds:
        sk = str(base_seed)
        per_seed_audit[sk] = {}
        for sc in (
            "clean_resting_8_24_bpm",
            "whole_torso_sway_heave_decoy",
            "symmetric_shoulder_shrug_decoy",
            "screen_flicker_025hz_chromatic",
            "cardiac_harmonic_aliasing_bradycardia",
        ):
            summ = _summarize_scenario(
                per_seed_rows[int(base_seed)][sc],
                constant_bpm=clean_median,
                shuffle_seed=int(base_seed) + 991,
            )
            per_seed_audit[sk][sc] = {
                m: {
                    "retained_coverage": summ["methods"][m]["retained_coverage"],
                    "mae_bpm": summ["methods"][m]["mae_bpm"],
                    "decoy_false_accept_rate": summ["methods"][m]["decoy_false_accept_rate"],
                }
                for m in (
                    "optical_motion_3roi",
                    "optical_motion_4roi",
                    "rppg_consensus",
                    "fusion_strict_veto",
                )
            }

    gate_eval = evaluate_predeclared_gates(scenarios_out, runtime_summary, thresholds=thresholds)

    return {
        "schema": "mirrxor-ppg-respiration-benchmark/1",
        "synthetic_only": True,
        "hardware_tested": False,
        "protocol": export_predeclared_protocol(),
        "total_trials": sum(len(v) for v in all_rows.values()),
        "runtime_summary_ms": runtime_summary,
        "scenarios": scenarios_out,
        "per_seed_audit": per_seed_audit,
        "gate_evaluation": gate_eval,
    }


def _strip_runtimes_for_determinism(report: Dict[str, Any]) -> Dict[str, Any]:
    """Return a copy of the report without wall-clock runtime timings for exact comparison."""
    cleaned = json.loads(json.dumps(report))
    cleaned.pop("runtime_summary_ms", None)
    if "gate_evaluation" in cleaned:
        cleaned["gate_evaluation"].pop("runtime_budget", None)
    for sc_data in cleaned.get("scenarios", {}).values():
        for m_data in sc_data.get("methods", {}).values():
            m_data.pop("mean_runtime_ms", None)
            m_data.pop("p95_runtime_ms", None)
    return cleaned


def main() -> None:
    report = run_benchmark()
    out_path = Path(__file__).resolve().parent / "results.json"
    out_path.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    print("Facial rPPG vs Optical Motion Disagreement-Veto Benchmark (breaths/min)")
    print("-" * 138)
    print(
        f"{'Scenario':<38} | {'Mot3 Cov/MAE/FA':>16} | {'Mot4 Cov/MAE/FA':>16} | "
        f"{'RIIV Cov/MAE/FA':>16} | {'rPPG Cov/MAE/FA':>16} | {'Strict Cov/MAE/FA':>17}"
    )
    print("-" * 138)

    def _fmt(m: Dict[str, Any]) -> str:
        cov = f"{m['retained_coverage']:.0%}"
        mae = f"{m['mae_bpm']:.2f}" if m["mae_bpm"] is not None else "abst"
        fa = f"{m['decoy_false_accept_rate']:.0%}" if m["decoy_false_accept_rate"] is not None else "n/a"
        return f"{cov:>4}/{mae:>4}/{fa:>3}"

    for sc, data in report["scenarios"].items():
        ms = data["methods"]
        print(
            f"{sc:<38} | {_fmt(ms['optical_motion_3roi']):>16} | "
            f"{_fmt(ms['optical_motion_4roi']):>16} | "
            f"{_fmt(ms['rppg_riiv']):>16} | "
            f"{_fmt(ms['rppg_consensus']):>16} | "
            f"{_fmt(ms['fusion_strict_veto']):>17}"
        )

    print("-" * 138)
    print("Runtime per 60 s window (mean / p95 ms):")
    for m, rt in report["runtime_summary_ms"].items():
        print(f"  {m:<24}: {rt['mean_runtime_ms']:6.2f} ms mean / {rt['p95_runtime_ms']:6.2f} ms p95")
    print("Gate evaluation:")
    for g_name, g_res in report["gate_evaluation"].items():
        print(f"  {g_name:<42}: {'PASS' if g_res['passed'] else 'FAIL'} {g_res['checks']}")


if __name__ == "__main__":
    main()
