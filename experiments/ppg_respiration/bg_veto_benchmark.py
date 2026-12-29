"""Prospective synthetic benchmark for background/ambient spill veto & multi-ROI coherence.

Evaluates all 7 predeclared estimators across 11 scenarios x 3 fresh seeds
(132 new trials extending the frozen 120-trial 865f6cf suite to 252 total trials),
quantifying:
  - Shared sway-chromatic FAR before vs after across 0%, 2%, 10%, 30% background spill
  - Static uneven lighting + sway FAR (0% wall spill)
  - Torso heave and symmetric shoulder shrug decoy FAR (must remain 0%)
  - Clean 8-24 bpm coverage and MAE under normal, static dim, and static bright walls
  - Low-SNR facial pulse abstention
  - Per-window runtime and exact overhead ms over `fusion_strict_veto` (overall & active)
  - Automated evaluation against Commit-1 locked `BGVetoPassFailThresholds`

Pure Python standard library (Python 3.9+, numpy-free).

Run:
    python3 experiments/ppg_respiration/bg_veto_benchmark.py
"""

from __future__ import annotations

import json
import math
import random
import time
from pathlib import Path
from statistics import mean, median
from typing import Any, Dict, List, Sequence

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
    from .bg_veto_estimators import (
        fuse_with_bg_multi_roi_strict_veto,
        fuse_with_bg_ref_veto,
        fuse_with_multi_roi_veto,
    )
    from .bg_veto_fixtures import MultiROIBGTrialFixture, generate_bg_veto_trial_fixture
    from .bg_veto_protocol import (
        BG_VETO_CANDIDATE_ESTIMATORS,
        BG_VETO_SCENARIO_ORDER,
        BG_VETO_SEEDS,
        BG_VETO_TRIALS_PER_SEED,
        BGVetoPassFailThresholds,
        BackgroundReferenceVetoConfig,
        MultiROICoherenceConfig,
        export_bg_veto_protocol,
    )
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
    from .protocol import FusionConfig, RPPGRespirationConfig
except ImportError:
    from bg_veto_estimators import (  # type: ignore[no-redef]
        fuse_with_bg_multi_roi_strict_veto,
        fuse_with_bg_ref_veto,
        fuse_with_multi_roi_veto,
    )
    from bg_veto_fixtures import MultiROIBGTrialFixture, generate_bg_veto_trial_fixture  # type: ignore[no-redef]
    from bg_veto_protocol import (  # type: ignore[no-redef]
        BG_VETO_CANDIDATE_ESTIMATORS,
        BG_VETO_SCENARIO_ORDER,
        BG_VETO_SEEDS,
        BG_VETO_TRIALS_PER_SEED,
        BGVetoPassFailThresholds,
        BackgroundReferenceVetoConfig,
        MultiROICoherenceConfig,
        export_bg_veto_protocol,
    )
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
    from protocol import FusionConfig, RPPGRespirationConfig  # type: ignore[no-redef]


def _percentile(values: Sequence[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def evaluate_bg_veto_trial(
    fixture: MultiROIBGTrialFixture,
    rppg_cfg: RPPGRespirationConfig = RPPGRespirationConfig(),
    fusion_cfg: FusionConfig = FusionConfig(),
    motion_cfg: MotionAbstentionConfig = MotionAbstentionConfig(),
    bg_cfg: BackgroundReferenceVetoConfig = BackgroundReferenceVetoConfig(),
    multi_roi_cfg: MultiROICoherenceConfig = MultiROICoherenceConfig(),
) -> Dict[str, Any]:
    """Score all 7 predeclared estimators on one multi-ROI + background trial."""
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
    cardiac = extract_pos_cardiac(fixture.rgb_timestamps_s, fixture.rgb_series, config=rppg_cfg)
    riav = estimate_rppg_riav(
        fixture.rgb_timestamps_s, fixture.rgb_series, config=rppg_cfg, cardiac=cardiac
    )
    rsa = estimate_rppg_rsa(
        fixture.rgb_timestamps_s, fixture.rgb_series, config=rppg_cfg, cardiac=cardiac
    )
    consensus = combine_rppg_consensus(
        riiv, riav, rsa, config=rppg_cfg, hr_bpm=cardiac.hr_bpm
    )
    t_cons_ms = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    f_strict = fuse_with_disagreement_veto(
        m3, consensus, fusion_config=fusion_cfg, allow_single_cue_fallback=False
    )
    t_strict_ms = t_m3_ms + t_cons_ms + (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    f_bg = fuse_with_bg_ref_veto(
        f_strict,
        fixture.rgb_timestamps_s,
        fixture.bg_rgb_series,
        fixture.rgb_series,
        bg_config=bg_cfg,
    )
    t_bg_only_ms = (time.perf_counter() - t0) * 1000.0
    t_bg_ms = t_strict_ms + t_bg_only_ms

    t0 = time.perf_counter()
    f_multi = fuse_with_multi_roi_veto(
        f_strict,
        fixture.rgb_timestamps_s,
        fixture.roi_rgb_map,
        multi_roi_config=multi_roi_cfg,
    )
    t_multi_only_ms = (time.perf_counter() - t0) * 1000.0
    t_multi_ms = t_strict_ms + t_multi_only_ms

    t0 = time.perf_counter()
    f_comb = fuse_with_bg_multi_roi_strict_veto(
        f_strict,
        fixture.rgb_timestamps_s,
        fixture.bg_rgb_series,
        fixture.rgb_series,
        fixture.roi_rgb_map,
        bg_config=bg_cfg,
        multi_roi_config=multi_roi_cfg,
    )
    t_comb_only_ms = (time.perf_counter() - t0) * 1000.0
    t_comb_ms = t_strict_ms + t_comb_only_ms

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
        "bg_spill_frac": fixture.bg_spill_frac,
        "strict_emitted": f_strict["bpm"] is not None,
        "methods": {
            "optical_motion_3roi": m3,
            "optical_motion_4roi": m4,
            "rppg_consensus": consensus,
            "fusion_strict_veto": f_strict,
            "fusion_bg_ref_veto": f_bg,
            "fusion_multi_roi_veto": f_multi,
            "fusion_bg_multi_roi_strict_veto": f_comb,
        },
        "runtimes_ms": {
            "optical_motion_3roi": t_m3_ms,
            "optical_motion_4roi": t_m4_ms,
            "rppg_consensus": t_cons_ms,
            "fusion_strict_veto": t_strict_ms,
            "fusion_bg_ref_veto": t_bg_ms,
            "fusion_multi_roi_veto": t_multi_ms,
            "fusion_bg_multi_roi_strict_veto": t_comb_ms,
        },
        "overhead_ms": {
            "fusion_bg_ref_veto": t_bg_only_ms,
            "fusion_multi_roi_veto": t_multi_only_ms,
            "fusion_bg_multi_roi_strict_veto": t_comb_only_ms,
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
    for m_name in BG_VETO_CANDIDATE_ESTIMATORS:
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
        "bg_spill_frac": rows[0]["bg_spill_frac"] if rows else 0.0,
        "belt_reference_range_bpm": [round(min(refs), 2), round(max(refs), 2)] if refs else None,
        "decoy_or_artifact_range_bpm": [round(min(decoys), 2), round(max(decoys), 2)] if decoys else None,
        "mean_pulse_snr_db": round(mean(snrs), 2) if snrs else None,
        "constant_control_bpm": round(constant_bpm, 2),
        "constant_control_mae_bpm": round(mean(const_errs), 3) if const_errs else None,
        "methods": methods_out,
    }


def evaluate_bg_veto_gates(
    scenarios: Dict[str, Any],
    runtime_summary: Dict[str, Dict[str, float]],
    overhead_summary: Dict[str, Dict[str, float]],
    thresholds: BGVetoPassFailThresholds = BGVetoPassFailThresholds(),
) -> Dict[str, Dict[str, Any]]:
    """Evaluate every Commit-1 locked BG-veto hypothesis gate without altering thresholds."""
    gates: Dict[str, Dict[str, Any]] = {}

    # BG-H1: Clean 8-24 bpm across normal, static dim, static bright backgrounds
    h1_checks: Dict[str, bool] = {}
    for sc in (
        "clean_resting_8_24_bpm_static_normal",
        "clean_resting_8_24_bpm_static_dim_bg",
        "clean_resting_8_24_bpm_static_bright_bg",
    ):
        ms = scenarios[sc]["methods"]
        for m in ("fusion_bg_ref_veto", "fusion_multi_roi_veto", "fusion_bg_multi_roi_strict_veto"):
            tag = f"{sc.replace('clean_resting_8_24_bpm_', '')}_{m.replace('fusion_', '')}"
            h1_checks[tag] = (
                ms[m]["retained_coverage"] >= thresholds.clean_min_coverage
                and ms[m]["mae_bpm"] is not None
                and ms[m]["mae_bpm"] <= thresholds.clean_max_mae_bpm
                and ms[m]["bad_emission_rate_over_2_5_bpm"] <= thresholds.clean_max_bad_emission_rate
            )
    gates["BG_H1_clean_and_bg_brightness_invariance"] = {
        "passed": all(h1_checks.values()),
        "checks": h1_checks,
    }

    # BG-H2: Torso/shrug decoy FAR == 0% and low-SNR abstention
    h2_checks: Dict[str, bool] = {}
    for sc in ("whole_torso_sway_heave_decoy", "symmetric_shoulder_shrug_decoy"):
        ms = scenarios[sc]["methods"]
        for m in ("fusion_bg_ref_veto", "fusion_multi_roi_veto", "fusion_bg_multi_roi_strict_veto"):
            h2_checks[f"{sc}_{m}_zero_far"] = (
                (ms[m]["decoy_false_accept_rate"] or 0.0) <= thresholds.torso_shrug_exact_max_far
            )
    ms_low = scenarios["low_snr_facial_pulse"]["methods"]
    for m in ("fusion_bg_ref_veto", "fusion_multi_roi_veto", "fusion_bg_multi_roi_strict_veto"):
        h2_checks[f"low_snr_{m}_abstains"] = (
            ms_low[m]["retained_coverage"] <= thresholds.low_snr_max_coverage
            and ms_low[m]["bad_emission_rate_over_2_5_bpm"] <= thresholds.low_snr_max_bad_emission_rate
        )
    gates["BG_H2_regression_safety_decoys_and_low_snr"] = {
        "passed": all(h2_checks.values()),
        "checks": h2_checks,
    }

    # BG-H3: Background spill dose-response (30%, 10%, 2%)
    c30 = scenarios["shared_sway_chromatic_spill_30pct"]["methods"]
    c10 = scenarios["shared_sway_chromatic_spill_10pct"]["methods"]
    c02 = scenarios["shared_sway_chromatic_spill_2pct"]["methods"]
    h3_checks = {
        "spill_30_baseline_fails": (c30["fusion_strict_veto"]["decoy_false_accept_rate"] or 0.0) >= thresholds.baseline_shared_sway_expected_far_min,
        "spill_30_multi_roi_alone_fails": (c30["fusion_multi_roi_veto"]["decoy_false_accept_rate"] or 0.0) >= thresholds.baseline_shared_sway_expected_far_min,
        "spill_30_bg_ref_passes": (c30["fusion_bg_ref_veto"]["decoy_false_accept_rate"] or 0.0) <= thresholds.spill_10_30_max_far,
        "spill_30_combined_passes": (c30["fusion_bg_multi_roi_strict_veto"]["decoy_false_accept_rate"] or 0.0) <= thresholds.spill_10_30_max_far,
        "spill_10_baseline_fails": (c10["fusion_strict_veto"]["decoy_false_accept_rate"] or 0.0) >= thresholds.baseline_shared_sway_expected_far_min,
        "spill_10_multi_roi_alone_fails": (c10["fusion_multi_roi_veto"]["decoy_false_accept_rate"] or 0.0) >= thresholds.baseline_shared_sway_expected_far_min,
        "spill_10_bg_ref_passes": (c10["fusion_bg_ref_veto"]["decoy_false_accept_rate"] or 0.0) <= thresholds.spill_10_30_max_far,
        "spill_10_combined_passes": (c10["fusion_bg_multi_roi_strict_veto"]["decoy_false_accept_rate"] or 0.0) <= thresholds.spill_10_30_max_far,
        "spill_2_baseline_fails": (c02["fusion_strict_veto"]["decoy_false_accept_rate"] or 0.0) >= thresholds.baseline_shared_sway_expected_far_min,
        "spill_2_bg_ref_passes": (c02["fusion_bg_ref_veto"]["decoy_false_accept_rate"] or 0.0) <= thresholds.spill_2_max_far,
        "spill_2_combined_passes": (c02["fusion_bg_multi_roi_strict_veto"]["decoy_false_accept_rate"] or 0.0) <= thresholds.spill_2_max_far,
    }
    gates["BG_H3_background_spill_dose_response"] = {
        "passed": all(h3_checks.values()),
        "checks": h3_checks,
    }

    # BG-H4: Static uneven lighting + sway (0% wall spill)
    cu = scenarios["static_uneven_lighting_with_sway"]["methods"]
    h4_checks = {
        "uneven_baseline_fails": (cu["fusion_strict_veto"]["decoy_false_accept_rate"] or 0.0) >= thresholds.baseline_shared_sway_expected_far_min,
        "uneven_bg_ref_alone_fails": (cu["fusion_bg_ref_veto"]["decoy_false_accept_rate"] or 0.0) >= thresholds.baseline_shared_sway_expected_far_min,
        "uneven_multi_roi_passes": (cu["fusion_multi_roi_veto"]["decoy_false_accept_rate"] or 0.0) <= thresholds.static_uneven_sway_max_far,
        "uneven_combined_passes": (cu["fusion_bg_multi_roi_strict_veto"]["decoy_false_accept_rate"] or 0.0) <= thresholds.static_uneven_sway_max_far,
    }
    gates["BG_H4_static_uneven_lighting_multi_roi_separation"] = {
        "passed": all(h4_checks.values()),
        "checks": h4_checks,
    }

    # BG-H5: 0% spill spatially uniform face-only illumination + sway identifiability limit
    c0 = scenarios["shared_sway_chromatic_spill_0pct_limit"]["methods"]
    h5_checks = {
        "zero_spill_baseline_fails": (c0["fusion_strict_veto"]["decoy_false_accept_rate"] or 0.0) >= thresholds.zero_spill_limit_expected_far_min,
        "zero_spill_bg_ref_fails": (c0["fusion_bg_ref_veto"]["decoy_false_accept_rate"] or 0.0) >= thresholds.zero_spill_limit_expected_far_min,
        "zero_spill_multi_roi_fails": (c0["fusion_multi_roi_veto"]["decoy_false_accept_rate"] or 0.0) >= thresholds.zero_spill_limit_expected_far_min,
        "zero_spill_combined_fails": (c0["fusion_bg_multi_roi_strict_veto"]["decoy_false_accept_rate"] or 0.0) >= thresholds.zero_spill_limit_expected_far_min,
    }
    gates["BG_H5_zero_spill_uniform_identifiability_limit"] = {
        "passed": all(h5_checks.values()),
        "checks": h5_checks,
    }

    # Runtime budget & overhead gate
    rt_checks = {
        "combined_total_mean_le_250ms": (
            runtime_summary["fusion_bg_multi_roi_strict_veto"]["mean_runtime_ms"]
            <= thresholds.max_total_mean_runtime_ms
        ),
        "bg_ref_overhead_le_50ms": (
            overhead_summary["fusion_bg_ref_veto"]["overall_mean_overhead_ms"]
            <= thresholds.max_veto_overhead_ms
        ),
        "multi_roi_overhead_le_50ms": (
            overhead_summary["fusion_multi_roi_veto"]["overall_mean_overhead_ms"]
            <= thresholds.max_veto_overhead_ms
        ),
        "combined_overhead_le_50ms": (
            overhead_summary["fusion_bg_multi_roi_strict_veto"]["overall_mean_overhead_ms"]
            <= thresholds.max_veto_overhead_ms
        ),
    }
    gates["runtime_overhead_budget"] = {
        "passed": all(rt_checks.values()),
        "checks": rt_checks,
    }
    return gates


def run_bg_veto_benchmark(
    seeds: Sequence[int] = BG_VETO_SEEDS,
    trials_per_seed: int = BG_VETO_TRIALS_PER_SEED,
    rppg_cfg: RPPGRespirationConfig = RPPGRespirationConfig(),
    fusion_cfg: FusionConfig = FusionConfig(),
    motion_cfg: MotionAbstentionConfig = MotionAbstentionConfig(),
    bg_cfg: BackgroundReferenceVetoConfig = BackgroundReferenceVetoConfig(),
    multi_roi_cfg: MultiROICoherenceConfig = MultiROICoherenceConfig(),
    thresholds: BGVetoPassFailThresholds = BGVetoPassFailThresholds(),
) -> Dict[str, Any]:
    """Run all 11 scenarios across 3 fresh seeds (132 new trials)."""
    all_rows: Dict[str, List[Dict[str, Any]]] = {sc: [] for sc in BG_VETO_SCENARIO_ORDER}
    per_seed_rows: Dict[int, Dict[str, List[Dict[str, Any]]]] = {
        int(s): {sc: [] for sc in BG_VETO_SCENARIO_ORDER} for s in seeds
    }
    global_runtimes: Dict[str, List[float]] = {m: [] for m in BG_VETO_CANDIDATE_ESTIMATORS}
    overall_overheads: Dict[str, List[float]] = {
        "fusion_bg_ref_veto": [],
        "fusion_multi_roi_veto": [],
        "fusion_bg_multi_roi_strict_veto": [],
    }
    active_overheads: Dict[str, List[float]] = {
        "fusion_bg_ref_veto": [],
        "fusion_multi_roi_veto": [],
        "fusion_bg_multi_roi_strict_veto": [],
    }

    for s_idx, base_seed in enumerate(seeds):
        for c_idx, sc in enumerate(BG_VETO_SCENARIO_ORDER):
            for t_idx in range(trials_per_seed):
                trial_seed = int(base_seed) + c_idx * 1013 + t_idx * 47 + s_idx * 23
                fixture = generate_bg_veto_trial_fixture(sc, trial_idx=t_idx, seed=trial_seed)
                row = evaluate_bg_veto_trial(
                    fixture,
                    rppg_cfg=rppg_cfg,
                    fusion_cfg=fusion_cfg,
                    motion_cfg=motion_cfg,
                    bg_cfg=bg_cfg,
                    multi_roi_cfg=multi_roi_cfg,
                )
                all_rows[sc].append(row)
                per_seed_rows[int(base_seed)][sc].append(row)
                for m in BG_VETO_CANDIDATE_ESTIMATORS:
                    global_runtimes[m].append(row["runtimes_ms"][m])
                for m in overall_overheads:
                    oh = row["overhead_ms"][m]
                    overall_overheads[m].append(oh)
                    if row["strict_emitted"]:
                        active_overheads[m].append(oh)

    clean_median = median(
        float(r["belt_reference_bpm"]) for r in all_rows["clean_resting_8_24_bpm_static_normal"]
    )
    scenarios_out: Dict[str, Any] = {}
    for c_idx, sc in enumerate(BG_VETO_SCENARIO_ORDER):
        scenarios_out[sc] = _summarize_scenario(
            all_rows[sc],
            constant_bpm=clean_median,
            shuffle_seed=int(seeds[0]) + 800000 + c_idx,
        )

    runtime_summary: Dict[str, Dict[str, float]] = {
        m: {
            "mean_runtime_ms": round(mean(global_runtimes[m]), 2),
            "p95_runtime_ms": round(_percentile(global_runtimes[m], 95.0), 2),
        }
        for m in BG_VETO_CANDIDATE_ESTIMATORS
    }

    overhead_summary: Dict[str, Dict[str, float]] = {
        m: {
            "overall_mean_overhead_ms": round(mean(overall_overheads[m]), 2),
            "overall_p95_overhead_ms": round(_percentile(overall_overheads[m], 95.0), 2),
            "active_window_mean_overhead_ms": round(mean(active_overheads[m]), 2) if active_overheads[m] else 0.0,
            "active_window_p95_overhead_ms": round(_percentile(active_overheads[m], 95.0), 2) if active_overheads[m] else 0.0,
            "active_windows": len(active_overheads[m]),
        }
        for m in overall_overheads
    }

    per_seed_audit: Dict[str, Any] = {}
    for base_seed in seeds:
        sk = str(base_seed)
        per_seed_audit[sk] = {}
        for sc in (
            "clean_resting_8_24_bpm_static_normal",
            "clean_resting_8_24_bpm_static_dim_bg",
            "clean_resting_8_24_bpm_static_bright_bg",
            "shared_sway_chromatic_spill_30pct",
            "shared_sway_chromatic_spill_10pct",
            "shared_sway_chromatic_spill_2pct",
            "static_uneven_lighting_with_sway",
            "shared_sway_chromatic_spill_0pct_limit",
        ):
            summ = _summarize_scenario(
                per_seed_rows[int(base_seed)][sc],
                constant_bpm=clean_median,
                shuffle_seed=int(base_seed) + 997,
            )
            per_seed_audit[sk][sc] = {
                m: {
                    "retained_coverage": summ["methods"][m]["retained_coverage"],
                    "mae_bpm": summ["methods"][m]["mae_bpm"],
                    "decoy_false_accept_rate": summ["methods"][m]["decoy_false_accept_rate"],
                }
                for m in (
                    "fusion_strict_veto",
                    "fusion_bg_ref_veto",
                    "fusion_multi_roi_veto",
                    "fusion_bg_multi_roi_strict_veto",
                )
            }

    gate_eval = evaluate_bg_veto_gates(
        scenarios_out, runtime_summary, overhead_summary, thresholds=thresholds
    )

    return {
        "schema": "mirrxor-ppg-respiration-bg-veto-benchmark/1",
        "extends_base_benchmark": "mirrxor-ppg-respiration-benchmark/1",
        "synthetic_only": True,
        "hardware_tested": False,
        "protocol": export_bg_veto_protocol(),
        "total_trials": sum(len(v) for v in all_rows.values()),
        "combined_total_trials_with_base": 120 + sum(len(v) for v in all_rows.values()),
        "runtime_summary_ms": runtime_summary,
        "overhead_summary_ms": overhead_summary,
        "scenarios": scenarios_out,
        "per_seed_audit": per_seed_audit,
        "gate_evaluation": gate_eval,
    }


def _strip_runtimes_for_determinism(report: Dict[str, Any]) -> Dict[str, Any]:
    cleaned = json.loads(json.dumps(report))
    cleaned.pop("runtime_summary_ms", None)
    cleaned.pop("overhead_summary_ms", None)
    if "gate_evaluation" in cleaned:
        cleaned["gate_evaluation"].pop("runtime_overhead_budget", None)
    for sc_data in cleaned.get("scenarios", {}).values():
        for m_data in sc_data.get("methods", {}).values():
            m_data.pop("mean_runtime_ms", None)
            m_data.pop("p95_runtime_ms", None)
    return cleaned


def main() -> None:
    report = run_bg_veto_benchmark()
    out_path = Path(__file__).resolve().parent / "bg_veto_results.json"
    out_path.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    print("Background Spill Reference Veto & Multi-ROI Coherence Benchmark (breaths/min)")
    print("-" * 140)
    print(
        f"{'Scenario':<42} | {'Strict Cov/MAE/FA':>17} | {'BG-Ref Cov/MAE/FA':>17} | "
        f"{'MultiROI Cov/MAE/FA':>19} | {'Combined Cov/MAE/FA':>19}"
    )
    print("-" * 140)

    def _fmt(m: Dict[str, Any]) -> str:
        cov = f"{m['retained_coverage']:.0%}"
        mae = f"{m['mae_bpm']:.2f}" if m["mae_bpm"] is not None else "abst"
        fa = f"{m['decoy_false_accept_rate']:.0%}" if m["decoy_false_accept_rate"] is not None else "n/a"
        return f"{cov:>4}/{mae:>4}/{fa:>3}"

    for sc, data in report["scenarios"].items():
        ms = data["methods"]
        print(
            f"{sc:<42} | {_fmt(ms['fusion_strict_veto']):>17} | "
            f"{_fmt(ms['fusion_bg_ref_veto']):>17} | "
            f"{_fmt(ms['fusion_multi_roi_veto']):>19} | "
            f"{_fmt(ms['fusion_bg_multi_roi_strict_veto']):>19}"
        )

    print("-" * 140)
    print("Runtime per 60 s window (mean / p95 ms):")
    for m, rt in report["runtime_summary_ms"].items():
        print(f"  {m:<32}: {rt['mean_runtime_ms']:6.2f} ms mean / {rt['p95_runtime_ms']:6.2f} ms p95")
    print("Overhead vs fusion_strict_veto (overall / active-window mean ms):")
    for m, oh in report["overhead_summary_ms"].items():
        print(
            f"  {m:<32}: {oh['overall_mean_overhead_ms']:6.2f} ms overall / "
            f"{oh['active_window_mean_overhead_ms']:6.2f} ms active ({oh['active_windows']} active)"
        )
    print("Gate evaluation:")
    for g_name, g_res in report["gate_evaluation"].items():
        print(f"  {g_name:<48}: {'PASS' if g_res['passed'] else 'FAIL'} {g_res['checks']}")


if __name__ == "__main__":
    main()
