"""Predeclared, frozen protocol for background/ambient spill veto & multi-ROI coherence.

Locked in Commit 1 BEFORE implementing estimators or running any benchmarks,
following `research-value-loop`:
  - Hypotheses (BG-H1 to BG-H5) addressing the 91.7% shared sway-chromatic lighting
    failure mode exposed in commit 865f6cf
  - Candidate mitigations:
      * `fusion_bg_ref_veto`: background/wall spill reference veto
      * `fusion_multi_roi_veto`: multi-ROI facial spatial phase & specular-gradient coherence
      * `fusion_bg_multi_roi_strict_veto`: combined strict veto
    benchmarked alongside 865f6cf baselines (`optical_motion_3roi`,
    `optical_motion_4roi`, `rppg_consensus`, `fusion_strict_veto`)
  - 11 synthetic belt-aligned scenarios x 3 fresh seeds (132 new trials extending
    the frozen 120-trial 865f6cf suite to 252 total trials)
  - Frozen signal-processing & abstention thresholds
  - Predeclared pass/fail criteria and prospective predictions

Pure Python standard library (Python 3.9+, numpy-free). No cameras, participant
data, hardware tests, external transfers, or production code modifications.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, Tuple


BG_VETO_SEEDS: Tuple[int, ...] = (20270703, 20270810, 20270917)
BG_VETO_TRIALS_PER_SEED: int = 4  # 12 trials/scenario, 132 new trials (+120 base = 252)
VIDEO_RGB_FPS: float = 30.0
MOTION_FPS: float = 15.0
BELT_HZ: float = 50.0
WINDOW_DURATION_S: float = 60.0

FACIAL_ROI_NAMES: Tuple[str, ...] = ("forehead", "left_cheek", "right_cheek")


@dataclass(frozen=True)
class BackgroundReferenceVetoConfig:
    """Frozen pure-stdlib thresholds for static background/wall spill reference veto."""

    resp_min_bpm: float = 6.0
    resp_max_bpm: float = 30.0
    bpm_step: float = 0.25
    decimate_factor: int = 6             # 30 fps -> 5.0 Hz post-bandpass (Nyquist 150 bpm)
    candidate_match_tol_bpm: float = 1.5 # Match window around candidate RR
    noise_exclude_tol_bpm: float = 2.5   # Exclude +/- 2.5 bpm when estimating off-peak floor
    min_bg_mean_rgb: float = 8.0         # Reject unlit/black background ROI
    max_bg_mean_rgb: float = 250.0       # Reject saturated/clipped background ROI
    max_frozen_frac: float = 0.80
    # Dual-evidence candidate-locked veto: narrowband SNR at f_cand + zero-lag face correlation
    veto_min_snr_db: float = 8.5         # Peak/off-peak-mean power >= 7.08x at f_cand
    veto_min_abs_corr: float = 0.35      # Zero-lag bandpassed |r(bg_c, face_c)|
    # High-confidence standalone background spill veto (even if face phase shifted)
    standalone_veto_min_snr_db: float = 12.0
    standalone_veto_min_conc: float = 0.35


@dataclass(frozen=True)
class MultiROICoherenceConfig:
    """Frozen pure-stdlib thresholds for 3-ROI facial spatial phase & specular coherence."""

    resp_min_bpm: float = 6.0
    resp_max_bpm: float = 30.0
    min_roi_mean_rgb: float = 8.0
    max_roi_mean_rgb: float = 250.0
    max_frozen_frac: float = 0.80
    # Inter-ROI physiological phase consistency at candidate RR (forehead, left/right cheeks)
    max_spatial_phase_spread_deg: float = 35.0
    # Minimum pairwise full-band [0.10, 0.50] Hz green RIIV correlation across facial ROIs
    min_pairwise_corr: float = 0.55
    # Maximum spatial-gradient-to-common-mode phasor ratio max_{i<j}|Z_i - Z_j| / |mean(Z)|
    max_spatial_gradient_ratio: float = 0.85
    # Maximum pairwise L2 dispersion of normalized RGB modulation vectors at f_cand
    max_chromatic_dispersion: float = 0.28


@dataclass(frozen=True)
class BGVetoPassFailThresholds:
    """Predeclared prospective pass/fail gates locked in Commit 1 prior to execution."""

    # Clean resting 8-24 bpm across normal, static dim, and static bright backgrounds
    clean_min_coverage: float = 0.85
    clean_max_mae_bpm: float = 1.0
    clean_max_bad_emission_rate: float = 0.05

    # Torso heave & symmetric shoulder shrug decoys MUST remain strictly 0% FAR
    torso_shrug_exact_max_far: float = 0.0

    # Low-SNR facial pulse abstention
    low_snr_max_coverage: float = 0.15
    low_snr_max_bad_emission_rate: float = 0.05

    # Baseline expected failure floor on shared sway-chromatic & static uneven sway
    baseline_shared_sway_expected_far_min: float = 0.50

    # Shared sway-chromatic with 10% and 30% wall spill: BG veto & combined must close it
    spill_10_30_max_far: float = 0.10

    # Shared sway-chromatic with 2% wall spill (near noise floor): significant reduction gate
    spill_2_max_far: float = 0.35

    # Static uneven lighting + sway (0% wall spill): multi-ROI & combined must close it
    static_uneven_sway_max_far: float = 0.10

    # 0% spill spatially uniform face-only illumination + sway: exact identifiability limit
    zero_spill_limit_expected_far_min: float = 0.50

    # Pure-stdlib runtime budget per 60 s window and overhead ceiling vs fusion_strict_veto
    max_total_mean_runtime_ms: float = 250.0
    max_veto_overhead_ms: float = 50.0


BG_VETO_CANDIDATE_ESTIMATORS: Tuple[str, ...] = (
    "optical_motion_3roi",
    "optical_motion_4roi",
    "rppg_consensus",
    "fusion_strict_veto",
    "fusion_bg_ref_veto",
    "fusion_multi_roi_veto",
    "fusion_bg_multi_roi_strict_veto",
)


BG_VETO_SCENARIO_ORDER: Tuple[str, ...] = (
    "clean_resting_8_24_bpm_static_normal",
    "clean_resting_8_24_bpm_static_dim_bg",
    "clean_resting_8_24_bpm_static_bright_bg",
    "whole_torso_sway_heave_decoy",
    "symmetric_shoulder_shrug_decoy",
    "low_snr_facial_pulse",
    "shared_sway_chromatic_spill_30pct",
    "shared_sway_chromatic_spill_10pct",
    "shared_sway_chromatic_spill_2pct",
    "static_uneven_lighting_with_sway",
    "shared_sway_chromatic_spill_0pct_limit",
)


BG_VETO_HYPOTHESES: Dict[str, str] = {
    "BG_H1_clean_and_bg_brightness_invariance": (
        "On clean 8-24 bpm resting breathing under normal, static dim (B0 ~ 35-55), "
        "and static bright (B0 ~ 205-230, including static uneven facial DC lighting "
        "without sway) backgrounds, fusion_bg_ref_veto, fusion_multi_roi_veto, and "
        "fusion_bg_multi_roi_strict_veto each preserve >=85% coverage, <=1.0 bpm MAE, "
        "and <=5% bad emissions without brightness-induced false vetoes."
    ),
    "BG_H2_regression_safety_decoys_and_low_snr": (
        "Because all candidate mitigations strictly tighten fusion_strict_veto via "
        "veto-only intersection, whole-torso sway/heave decoy FAR and symmetric "
        "shoulder shrug decoy FAR remain strictly 0.0%, and low-SNR facial pulse "
        "(<0 dB cardiac POS SNR) retains honest abstention (<=15% coverage, <=5% bad)."
    ),
    "BG_H3_background_spill_dose_response": (
        "Under shared sway-chromatic flickering lighting (where 865f6cf "
        "fusion_strict_veto fails at >=50% FAR), fusion_bg_ref_veto and "
        "fusion_bg_multi_roi_strict_veto reduce FAR to <=10% (target 0%) at 30% and "
        "10% background wall spill and to <=35% (target <=10%) at 2% near-noise-floor "
        "spill, while fusion_multi_roi_veto alone still fails (>=50% FAR) because "
        "spatially uniform display flicker creates no inter-ROI facial gradient."
    ),
    "BG_H4_static_uneven_lighting_multi_roi_separation": (
        "Under static uneven directional/specular lighting combined with coupled torso "
        "sway (0% background wall spill because lamps are static), fusion_strict_veto "
        "and fusion_bg_ref_veto both fail (>=50% FAR), whereas fusion_multi_roi_veto "
        "and fusion_bg_multi_roi_strict_veto detect inter-ROI spatial phase divergence "
        "and specular-gradient disparity and hold FAR <=10% (target 0%)."
    ),
    "BG_H5_zero_spill_uniform_identifiability_limit": (
        "Under 0% background wall spill with spatially uniform face-only flickering "
        "chromatic illumination + coupled torso sway (zero ambient background cue and "
        "zero facial spatial gradient), all camera-only strict vetoes including "
        "fusion_bg_multi_roi_strict_veto remain fundamentally unidentifiable and fail "
        "(>=50% FAR), pinning the exact physical identifiability boundary."
    ),
}


BG_VETO_SCENARIO_SPECS: Dict[str, Dict[str, Any]] = {
    "clean_resting_8_24_bpm_static_normal": {
        "category": "positive_control",
        "bg_spill_frac": 0.0,
        "bg_brightness_range": [115.0, 145.0],
        "true_rr_range_bpm": [8.0, 24.0],
        "purpose": "Clean 8-24 bpm baseline under normal static indoor wall.",
    },
    "clean_resting_8_24_bpm_static_dim_bg": {
        "category": "positive_control",
        "bg_spill_frac": 0.0,
        "bg_brightness_range": [35.0, 55.0],
        "true_rr_range_bpm": [8.0, 24.0],
        "purpose": "Tests scale-invariant SNR gate against higher relative noise on a static dim wall.",
    },
    "clean_resting_8_24_bpm_static_bright_bg": {
        "category": "positive_control",
        "bg_spill_frac": 0.0,
        "bg_brightness_range": [205.0, 230.0],
        "true_rr_range_bpm": [8.0, 24.0],
        "purpose": "Tests static bright wall + static uneven facial DC illumination (no sway) for zero false vetoes.",
    },
    "whole_torso_sway_heave_decoy": {
        "category": "motion_decoy_regression",
        "bg_spill_frac": 0.0,
        "bg_brightness_range": [115.0, 145.0],
        "true_rr_range_bpm": [9.0, 23.0],
        "purpose": "Regression check: torso sway/heave decoy FAR must remain strictly 0%.",
    },
    "symmetric_shoulder_shrug_decoy": {
        "category": "motion_decoy_regression",
        "bg_spill_frac": 0.0,
        "bg_brightness_range": [115.0, 145.0],
        "true_rr_range_bpm": [9.0, 23.0],
        "purpose": "Regression check: symmetric shoulder shrug decoy FAR must remain strictly 0%.",
    },
    "low_snr_facial_pulse": {
        "category": "rppg_failure_regression",
        "bg_spill_frac": 0.0,
        "bg_brightness_range": [80.0, 130.0],
        "true_rr_range_bpm": [10.0, 22.0],
        "purpose": "Regression check: low-SNR facial pulse (<0 dB) must abstain honestly.",
    },
    "shared_sway_chromatic_spill_30pct": {
        "category": "shared_sway_lighting_spill",
        "bg_spill_frac": 0.30,
        "bg_brightness_range": [110.0, 145.0],
        "true_rr_range_bpm": [9.0, 23.0],
        "purpose": "Strong wall spill (30%) of chromatic flicker co-oscillating with torso sway.",
    },
    "shared_sway_chromatic_spill_10pct": {
        "category": "shared_sway_lighting_spill",
        "bg_spill_frac": 0.10,
        "bg_brightness_range": [110.0, 145.0],
        "true_rr_range_bpm": [9.0, 23.0],
        "purpose": "Moderate realistic monitor/lamp wall spill (10%) co-oscillating with torso sway.",
    },
    "shared_sway_chromatic_spill_2pct": {
        "category": "shared_sway_lighting_spill",
        "bg_spill_frac": 0.02,
        "bg_brightness_range": [110.0, 145.0],
        "true_rr_range_bpm": [9.0, 23.0],
        "purpose": "Near-noise-floor faint wall spill (2%) probing background veto sensitivity boundary.",
    },
    "static_uneven_lighting_with_sway": {
        "category": "spatial_gradient_sway",
        "bg_spill_frac": 0.0,
        "bg_brightness_range": [110.0, 145.0],
        "true_rr_range_bpm": [9.0, 23.0],
        "purpose": "0% wall spill (static lamps); sway across directional/specular face gradient separates multi-ROI from BG veto.",
    },
    "shared_sway_chromatic_spill_0pct_limit": {
        "category": "fundamental_identifiability_limit",
        "bg_spill_frac": 0.0,
        "bg_brightness_range": [110.0, 145.0],
        "true_rr_range_bpm": [9.0, 23.0],
        "purpose": "Exact identifiability limit: 0% wall spill + spatially uniform face-only chromatic flicker + sway.",
    },
}


BG_VETO_PREDICTIONS: Dict[str, Dict[str, str]] = {
    "clean_resting_8_24_bpm_static_normal": {
        "fusion_strict_veto": "PASS: >=95% cov, <=0.25 bpm MAE",
        "fusion_bg_ref_veto": "PASS: >=90% cov, <=0.25 bpm MAE",
        "fusion_multi_roi_veto": "PASS: >=90% cov, <=0.25 bpm MAE",
        "fusion_bg_multi_roi_strict_veto": "PASS: >=90% cov, <=0.25 bpm MAE",
    },
    "clean_resting_8_24_bpm_static_dim_bg": {
        "fusion_strict_veto": "PASS: >=95% cov, <=0.25 bpm MAE",
        "fusion_bg_ref_veto": "PASS: >=85% cov, <=0.50 bpm MAE (scale-invariant SNR resists dim wall noise)",
        "fusion_multi_roi_veto": "PASS: >=90% cov, <=0.50 bpm MAE",
        "fusion_bg_multi_roi_strict_veto": "PASS: >=85% cov, <=0.50 bpm MAE",
    },
    "clean_resting_8_24_bpm_static_bright_bg": {
        "fusion_strict_veto": "PASS: >=95% cov, <=0.25 bpm MAE",
        "fusion_bg_ref_veto": "PASS: >=90% cov, <=0.25 bpm MAE",
        "fusion_multi_roi_veto": "PASS: >=90% cov, <=0.25 bpm MAE (DC normalization cancels static uneven brightness)",
        "fusion_bg_multi_roi_strict_veto": "PASS: >=90% cov, <=0.25 bpm MAE",
    },
    "whole_torso_sway_heave_decoy": {
        "fusion_strict_veto": "PASS: 0% FAR",
        "fusion_bg_ref_veto": "PASS: 0% FAR",
        "fusion_multi_roi_veto": "PASS: 0% FAR",
        "fusion_bg_multi_roi_strict_veto": "PASS: 0% FAR",
    },
    "symmetric_shoulder_shrug_decoy": {
        "fusion_strict_veto": "PASS: 0% FAR",
        "fusion_bg_ref_veto": "PASS: 0% FAR",
        "fusion_multi_roi_veto": "PASS: 0% FAR",
        "fusion_bg_multi_roi_strict_veto": "PASS: 0% FAR",
    },
    "low_snr_facial_pulse": {
        "fusion_strict_veto": "PASS: 0% cov (abstain)",
        "fusion_bg_ref_veto": "PASS: 0% cov (abstain)",
        "fusion_multi_roi_veto": "PASS: 0% cov (abstain)",
        "fusion_bg_multi_roi_strict_veto": "PASS: 0% cov (abstain)",
    },
    "shared_sway_chromatic_spill_30pct": {
        "fusion_strict_veto": "FAIL (expected baseline): >=50% FAR (~92%)",
        "fusion_bg_ref_veto": "PASS: <=10% FAR (target 0%)",
        "fusion_multi_roi_veto": "FAIL (expected): >=50% FAR (spatially uniform face flicker)",
        "fusion_bg_multi_roi_strict_veto": "PASS: <=10% FAR (target 0%)",
    },
    "shared_sway_chromatic_spill_10pct": {
        "fusion_strict_veto": "FAIL (expected baseline): >=50% FAR (~92%)",
        "fusion_bg_ref_veto": "PASS: <=10% FAR (target 0%)",
        "fusion_multi_roi_veto": "FAIL (expected): >=50% FAR (spatially uniform face flicker)",
        "fusion_bg_multi_roi_strict_veto": "PASS: <=10% FAR (target 0%)",
    },
    "shared_sway_chromatic_spill_2pct": {
        "category_note": "Near-threshold spill boundary",
        "fusion_strict_veto": "FAIL (expected baseline): >=50% FAR (~92%)",
        "fusion_bg_ref_veto": "PASS/BOUNDARY: <=35% FAR (target <=10%)",
        "fusion_multi_roi_veto": "FAIL (expected): >=50% FAR (spatially uniform face flicker)",
        "fusion_bg_multi_roi_strict_veto": "PASS/BOUNDARY: <=35% FAR (target <=10%)",
    },
    "static_uneven_lighting_with_sway": {
        "fusion_strict_veto": "FAIL (expected baseline): >=50% FAR (~83-92%)",
        "fusion_bg_ref_veto": "FAIL (expected): >=50% FAR (0% wall spill from static lamps)",
        "fusion_multi_roi_veto": "PASS: <=10% FAR (target 0%, spatial phase & specular gradient)",
        "fusion_bg_multi_roi_strict_veto": "PASS: <=10% FAR (target 0%)",
    },
    "shared_sway_chromatic_spill_0pct_limit": {
        "fusion_strict_veto": "FAIL LIMIT (expected): >=50% FAR (~92%)",
        "fusion_bg_ref_veto": "FAIL LIMIT (expected): >=50% FAR (0% wall spill)",
        "fusion_multi_roi_veto": "FAIL LIMIT (expected): >=50% FAR (0% spatial gradient)",
        "fusion_bg_multi_roi_strict_veto": "FAIL LIMIT (expected): >=50% FAR (exact camera-only identifiability limit)",
    },
}


def export_bg_veto_protocol() -> Dict[str, Any]:
    """Serialize the complete Commit-1 locked background-veto protocol for auditability."""
    return {
        "schema": "mirrxor-ppg-respiration-bg-veto-protocol/1",
        "extends_base_protocol": "mirrxor-ppg-respiration-protocol/1",
        "seeds": list(BG_VETO_SEEDS),
        "trials_per_seed": BG_VETO_TRIALS_PER_SEED,
        "trials_per_scenario": len(BG_VETO_SEEDS) * BG_VETO_TRIALS_PER_SEED,
        "new_suite_total_trials": len(BG_VETO_SEEDS) * BG_VETO_TRIALS_PER_SEED * len(BG_VETO_SCENARIO_ORDER),
        "combined_total_trials_with_base": 120 + len(BG_VETO_SEEDS) * BG_VETO_TRIALS_PER_SEED * len(BG_VETO_SCENARIO_ORDER),
        "facial_roi_names": list(FACIAL_ROI_NAMES),
        "bg_ref_veto_config": asdict(BackgroundReferenceVetoConfig()),
        "multi_roi_coherence_config": asdict(MultiROICoherenceConfig()),
        "pass_fail_thresholds": asdict(BGVetoPassFailThresholds()),
        "candidate_estimators": list(BG_VETO_CANDIDATE_ESTIMATORS),
        "scenario_order": list(BG_VETO_SCENARIO_ORDER),
        "hypotheses": BG_VETO_HYPOTHESES,
        "scenario_specs": BG_VETO_SCENARIO_SPECS,
        "predictions": BG_VETO_PREDICTIONS,
    }
