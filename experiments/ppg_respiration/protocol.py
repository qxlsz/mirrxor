"""Predeclared, frozen protocol for facial rPPG vs optical motion respiration.

Locked in Commit 1 BEFORE running any benchmark, following `research-value-loop`:
  - Hypotheses (H1-H6)
  - Candidate estimators (8 pure-stdlib estimators)
  - Synthetic belt-aligned decoy & stress scenarios (10 scenarios, 3 fresh seeds)
  - Frozen signal-processing & abstention thresholds
  - Predeclared pass/fail gates and prospective predictions

Pure Python standard library (Python 3.9+, numpy-free). No cameras, participant
data, hardware tests, external transfers, or production code modifications.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, Tuple


BENCHMARK_SEEDS: Tuple[int, ...] = (20270405, 20270512, 20270619)
TRIALS_PER_SEED: int = 4  # 12 trials per scenario, 120 total synthetic trials
VIDEO_RGB_FPS: float = 30.0
MOTION_FPS: float = 15.0
BELT_HZ: float = 50.0
WINDOW_DURATION_S: float = 60.0


@dataclass(frozen=True)
class RPPGRespirationConfig:
    """Frozen pure-stdlib signal-processing and QC gates for facial rPPG RR."""

    resp_min_bpm: float = 6.0
    resp_max_bpm: float = 30.0
    bpm_step: float = 0.25
    cardiac_min_hz: float = 0.60   # 36 bpm (captures bradycardia down to 36 bpm)
    cardiac_max_hz: float = 3.20   # 192 bpm
    pos_window_s: float = 1.6      # Wang et al. 2017 POS temporal window
    min_pulse_snr_db: float = 3.0  # Cardiac band SNR gate for beat-derived cues
    min_cardiac_concentration: float = 0.22
    min_valid_beats: int = 28      # In a 60 s window
    max_ibi_outlier_frac: float = 0.15
    min_riiv_rms: float = 0.0004   # 0.04% normalized green DC modulation floor
    min_riav_cv: float = 0.015     # 1.5% pulse amplitude modulation CV floor
    min_rsa_rms_ms: float = 5.0    # 5.0 ms bandpassed IBI RMS floor (suppressed RSA gate)
    resample_hz: float = 4.0       # Uniform resampling rate for beat-to-beat RIAV/RSA
    min_resp_concentration: float = 0.22  # Power within +/- 1.0 bpm of spectral peak
    rppg_consensus_tol_bpm: float = 2.0   # >=2 of 3 rPPG cues agreeing within 2.0 bpm
    max_gap_s: float = 0.25
    min_duration_s: float = 55.0


@dataclass(frozen=True)
class FusionConfig:
    """Frozen cross-cue disagreement-veto fusion parameters."""

    disagreement_veto_tol_bpm: float = 2.0
    motion_weight: float = 0.50
    rppg_weight: float = 0.50
    beat_nyquist_safety_ratio: float = 0.48


@dataclass(frozen=True)
class PassFailThresholds:
    """Predeclared prospective pass/fail gates locked prior to execution."""

    # Clean resting breathing (8-24 bpm)
    clean_min_coverage: float = 0.85
    clean_max_mae_bpm: float = 1.0
    clean_max_bad_emission_rate: float = 0.05

    # Block D decoy false-accept ceiling (matches experiments/respiration brief)
    decoy_max_false_accept_rate: float = 0.10
    decoy_max_bad_emission_rate: float = 0.10

    # Prior motion baseline expected failure floor on torso/shoulder decoys
    motion_baseline_expected_decoy_lock_min: float = 0.40

    # 0.25 Hz flicker: expected raw RIIV failure floor & fusion safety ceiling
    riiv_flicker_expected_lock_min: float = 0.50
    flicker_fusion_max_false_accept_rate: float = 0.10
    flicker_achromatic_max_mae_bpm: float = 1.5

    # Low-SNR facial pulse abstention gate
    low_snr_max_coverage: float = 0.15
    low_snr_max_bad_emission_rate: float = 0.05

    # Suppressed RSA: RSA expected degradation & consensus/fusion recovery
    suppressed_rsa_max_rsa_coverage_or_fail_mae: float = 2.5
    suppressed_rsa_min_consensus_coverage: float = 0.75
    suppressed_rsa_max_consensus_mae_bpm: float = 1.5

    # Cardiac-harmonic / beat-Nyquist aliasing
    aliasing_expected_beat_cue_min_mae_bpm: float = 2.5
    aliasing_fusion_max_bad_emission_rate: float = 0.10

    # Low-SNR pulse + torso decoy discrimination (strict vs fallback fusion)
    low_snr_decoy_strict_max_false_accept: float = 0.10
    low_snr_decoy_fallback_expected_lock_min: float = 0.40

    # Shared-confounder fundamental failure boundary (even strict fusion breaks)
    shared_confounder_expected_strict_lock_min: float = 0.15

    # Pure-stdlib runtime budget per 60 s window on Mac CPU
    max_mean_runtime_ms: float = 250.0


CANDIDATE_ESTIMATORS: Tuple[str, ...] = (
    "optical_motion_3roi",
    "optical_motion_4roi",
    "rppg_riiv",
    "rppg_riav",
    "rppg_rsa",
    "rppg_consensus",
    "fusion_strict_veto",
    "fusion_fallback_veto",
)


SCENARIO_ORDER: Tuple[str, ...] = (
    "clean_resting_8_24_bpm",
    "whole_torso_sway_heave_decoy",
    "symmetric_shoulder_shrug_decoy",
    "screen_flicker_025hz_achromatic",
    "screen_flicker_025hz_chromatic",
    "low_snr_facial_pulse",
    "suppressed_rsa_clean_breathing",
    "cardiac_harmonic_aliasing_bradycardia",
    "low_snr_pulse_plus_torso_decoy",
    "shared_sway_chromatic_lighting_limit",
)


PREDECLARED_HYPOTHESES: Dict[str, str] = {
    "H1_clean_resting_range": (
        "On clean belt-aligned resting breathing across 8-24 breaths/min with normal "
        "adult HR (62-86 bpm) and adequate facial pulse SNR, optical motion, facial rPPG "
        "consensus (RIIV/RIAV/RSA), and cross-cue disagreement-veto fusion each achieve "
        ">=85% coverage and <=1.0 breath/min MAE."
    ),
    "H2_decoy_veto_breakthrough": (
        "On whole-torso coupled heave decoys (where both 3-ROI and 4-ROI optical motion "
        "lock >=40% of windows) and symmetric shoulder shrug decoys (where 3-ROI optical "
        "motion locks >=40%), facial rPPG RIAV+RSA remain anchored to true cardiopulmonary "
        "breathing so strict cross-cue disagreement-veto fusion reduces decoy false-accept "
        "rate to <=10% (target 0%)."
    ),
    "H3_flicker_failure_and_separation": (
        "Under 0.25 Hz (15 bpm) ambient/screen flicker, raw green-channel RIIV locks onto "
        "the flicker frequency (>=50% false-accept). Under achromatic (uniform luminance) "
        "flicker, POS-cleaned RIAV+RSA preserve true RR so rPPG consensus and strict veto "
        "succeed (<=1.5 bpm MAE); under chromatic + exposure-gain 0.25 Hz flicker, RIIV "
        "and RIAV both degrade/lock onto 0.25 Hz, while strict cross-cue veto detects "
        "disagreement against optical motion and holds false-accept <=10%."
    ),
    "H4_low_snr_and_suppressed_rsa_limits": (
        "Under low-SNR facial pulse (<0 dB cardiac POS SNR), RIAV, RSA, rPPG consensus, "
        "and strict fusion abstain honestly (<=15% coverage, <=5% bad emissions). Under "
        "suppressed RSA (<=2.5 ms IBI swing), RSA fails or abstains, while 2-of-3 rPPG "
        "consensus and strict fusion recover >=75% coverage and <=1.5 bpm MAE via RIIV+RIAV."
    ),
    "H5_cardiac_nyquist_aliasing_limit": (
        "During resting bradycardia (HR 40-46 bpm, beat Nyquist 20-23 bpm) with fast "
        "breathing (23-25.5 bpm > HR/2), beat-sampled RIAV and RSA alias onto HR - RR "
        "(>=2.5 bpm MAE) and mislead unguarded rPPG consensus, whereas strict cross-cue "
        "veto against frame-sampled optical motion blocks aliased emissions (<=10% bad "
        "emission rate)."
    ),
    "H6_strict_vs_fallback_and_shared_confounder": (
        "Strict dual-cue veto is required for decoy safety: when low-SNR facial pulse "
        "co-occurs with a whole-torso decoy, strict veto abstains safely (<=10% false "
        "accept) while fallback-to-motion fails (>=40% decoy lock). However, when a "
        "single physical confounder (sway-coupled chromatic display lighting at ~15 bpm) "
        "corrupts BOTH optical motion and facial rPPG at the identical frequency, even "
        "strict cross-cue disagreement veto fails (>15% false accept)."
    ),
}


SCENARIO_SPECS: Dict[str, Dict[str, Any]] = {
    "clean_resting_8_24_bpm": {
        "category": "positive_control",
        "true_rr_range_bpm": [8.0, 24.0],
        "hr_range_bpm": [62.0, 86.0],
        "decoy_or_artifact": None,
        "purpose": "Full 8-24 bpm resting dynamic range baseline on belt-aligned fixtures.",
    },
    "whole_torso_sway_heave_decoy": {
        "category": "motion_decoy",
        "true_rr_range_bpm": [9.0, 23.0],
        "hr_range_bpm": [62.0, 84.0],
        "decoy_or_artifact": "0.38 px 0.92x chest-coupled torso heave at 14.0-17.5 bpm + 0.18% achromatic facial sway leakage",
        "purpose": "Directly attacks 2bd6e83 fundamental 4-ROI coupled-torso non-identifiability (75% motion lock).",
    },
    "symmetric_shoulder_shrug_decoy": {
        "category": "motion_decoy",
        "true_rr_range_bpm": [9.0, 23.0],
        "hr_range_bpm": [62.0, 84.0],
        "decoy_or_artifact": "0.38 px matched-amplitude smooth/sawtooth symmetric shoulder shrugs at 14.0-17.5 bpm",
        "purpose": "Directly attacks 08b9e43/2bd6e83 3-ROI symmetric shoulder shrug lock (50-75% motion lock).",
    },
    "screen_flicker_025hz_achromatic": {
        "category": "rppg_confounder",
        "true_rr_range_bpm": [9.0, 22.5],
        "hr_range_bpm": [64.0, 86.0],
        "decoy_or_artifact": "Uniform 0.25 Hz (14.5-15.5 bpm) 1.0% luminance flicker across face & torso",
        "purpose": "Exposes raw green RIIV 0.25 Hz flicker lock vs POS-cleaned RIAV/RSA resilience.",
    },
    "screen_flicker_025hz_chromatic": {
        "category": "rppg_confounder",
        "true_rr_range_bpm": [9.0, 22.5],
        "hr_range_bpm": [64.0, 86.0],
        "decoy_or_artifact": "RGB-imbalanced chromatic + auto-exposure gain flicker at 0.25 Hz (14.5-15.5 bpm)",
        "purpose": "Exposes RIIV + chromatic-leaked RIAV + rPPG-consensus failure vs cross-cue veto.",
    },
    "low_snr_facial_pulse": {
        "category": "rppg_failure_mode",
        "true_rr_range_bpm": [10.0, 22.0],
        "hr_range_bpm": [64.0, 84.0],
        "decoy_or_artifact": "Attenuated pulse AC (0.12-0.18%) + high RGB noise (cardiac SNR < 0 dB)",
        "purpose": "Tests honest rPPG abstention and strict-veto coverage cost vs fallback.",
    },
    "suppressed_rsa_clean_breathing": {
        "category": "rppg_failure_mode",
        "true_rr_range_bpm": [8.5, 23.0],
        "hr_range_bpm": [64.0, 86.0],
        "decoy_or_artifact": "Physiologically suppressed RSA (<=2.5 ms IBI swing) with intact RIIV/RIAV",
        "purpose": "Exposes standalone RSA failure and tests 2-of-3 RIIV+RIAV recovery.",
    },
    "cardiac_harmonic_aliasing_bradycardia": {
        "category": "aliasing_edge_case",
        "true_rr_range_bpm": [23.0, 25.5],
        "hr_range_bpm": [40.0, 46.0],
        "decoy_or_artifact": "Beat-sampling Nyquist folding (RR > HR/2) + cardiac AM lower sideband HR - RR in band",
        "purpose": "Exposes beat-sampled RIAV/RSA aliasing to HR - RR vs frame-sampled motion & cross-cue veto.",
    },
    "low_snr_pulse_plus_torso_decoy": {
        "category": "joint_failure_discrimination",
        "true_rr_range_bpm": [9.0, 23.0],
        "hr_range_bpm": [62.0, 84.0],
        "decoy_or_artifact": "Coupled torso heave decoy (14.5-17.5 bpm) + low-SNR facial pulse (<0 dB)",
        "purpose": "Separates strict dual-cue veto (safe abstention) from fallback-to-motion (unsafe decoy lock).",
    },
    "shared_sway_chromatic_lighting_limit": {
        "category": "fundamental_shared_limit",
        "true_rr_range_bpm": [9.0, 23.0],
        "hr_range_bpm": [62.0, 84.0],
        "decoy_or_artifact": "Coupled torso sway (14.5-17.5 bpm) co-modulating chromatic facial illumination at identical frequency",
        "purpose": "Maps fundamental boundary where shared-frequency optical+chromatic confounder breaks even strict veto.",
    },
}


PREDECLARED_PREDICTIONS: Dict[str, Dict[str, str]] = {
    "clean_resting_8_24_bpm": {
        "optical_motion_3roi": "PASS: >=90% cov, <=1.0 bpm MAE",
        "optical_motion_4roi": "PASS: >=90% cov, <=1.0 bpm MAE",
        "rppg_riiv": "PASS: >=85% cov, <=1.0 bpm MAE",
        "rppg_riav": "PASS: >=85% cov, <=1.0 bpm MAE",
        "rppg_rsa": "PASS: >=85% cov, <=1.0 bpm MAE",
        "rppg_consensus": "PASS: >=85% cov, <=1.0 bpm MAE",
        "fusion_strict_veto": "PASS: >=85% cov, <=1.0 bpm MAE",
        "fusion_fallback_veto": "PASS: >=90% cov, <=1.0 bpm MAE",
    },
    "whole_torso_sway_heave_decoy": {
        "optical_motion_3roi": "FAIL (expected): >=40% decoy lock, high MAE",
        "optical_motion_4roi": "FAIL (expected): >=40% decoy lock, high MAE",
        "rppg_riiv": "DEGRADED: partial sway luminance leakage into green DC",
        "rppg_riav": "PASS: tracks true RR via POS-cleaned pulse amplitude",
        "rppg_rsa": "PASS: tracks true RR via pulse intervals",
        "rppg_consensus": "PASS: recovers true RR via RIAV+RSA agreement",
        "fusion_strict_veto": "VETO PASS: <=10% decoy lock (target 0%), abstains on motion-rPPG disagreement",
        "fusion_fallback_veto": "VETO PASS: <=10% decoy lock (both valid -> vetoed)",
    },
    "symmetric_shoulder_shrug_decoy": {
        "optical_motion_3roi": "FAIL (expected): >=40% decoy lock on matched/sawtooth shrugs",
        "optical_motion_4roi": "ABSTAIN: 4-ROI sternum decoupling blocks isolated shoulder shrugs",
        "rppg_riiv": "PARTIAL/PASS: minor neck-motion leakage",
        "rppg_riav": "PASS: tracks true RR",
        "rppg_rsa": "PASS: tracks true RR",
        "rppg_consensus": "PASS: tracks true RR",
        "fusion_strict_veto": "VETO PASS: <=10% decoy lock (abstains via disagreement)",
        "fusion_fallback_veto": "VETO/RECOVER: <=10% decoy lock (vetoes when 3-ROI emits, falls back to rPPG if 3-ROI abstains)",
    },
    "screen_flicker_025hz_achromatic": {
        "optical_motion_3roi": "PASS: rigid-ref cancels uniform ambient flicker",
        "optical_motion_4roi": "PASS: rigid-ref cancels uniform ambient flicker",
        "rppg_riiv": "FAIL (expected): >=50% lock onto 0.25 Hz (15 bpm) flicker",
        "rppg_riav": "PASS: POS cancels uniform luminance flicker",
        "rppg_rsa": "PASS: POS cancels uniform luminance flicker",
        "rppg_consensus": "PASS: RIAV+RSA outvote hijacked RIIV (<=10% flicker lock)",
        "fusion_strict_veto": "PASS: agrees with motion (<=1.5 bpm MAE, <=10% lock)",
        "fusion_fallback_veto": "PASS: agrees with motion",
    },
    "screen_flicker_025hz_chromatic": {
        "optical_motion_3roi": "PASS: tracks true RR",
        "optical_motion_4roi": "PASS: tracks true RR",
        "rppg_riiv": "FAIL (expected): >=50% lock onto 0.25 Hz flicker",
        "rppg_riav": "FAIL/DEGRADED (expected): chromatic + exposure-gain modulation pulls RIAV toward 0.25 Hz",
        "rppg_rsa": "PARTIAL/PASS: pulse timing more resilient than intensity/amplitude",
        "rppg_consensus": "FAIL/ABSTAIN (expected): RIIV+RIAV chromatic lock or cue disagreement",
        "fusion_strict_veto": "VETO PASS: <=10% flicker lock (motion disagrees with corrupted rPPG)",
        "fusion_fallback_veto": "MIXED: safe if rPPG emits and vetoes, or falls back to clean motion if rPPG abstains",
    },
    "low_snr_facial_pulse": {
        "optical_motion_3roi": "PASS: optical motion unaffected by low facial pulse SNR",
        "optical_motion_4roi": "PASS: optical motion unaffected",
        "rppg_riiv": "DEGRADED/ABSTAIN: drowned in sensor noise",
        "rppg_riav": "ABSTAIN (expected): <=15% coverage (low_pulse_snr)",
        "rppg_rsa": "ABSTAIN (expected): <=15% coverage (low_pulse_snr)",
        "rppg_consensus": "ABSTAIN (expected): <=15% coverage",
        "fusion_strict_veto": "ABSTAIN (expected): <=15% coverage (honest coverage drop, <=5% bad emissions)",
        "fusion_fallback_veto": "RECOVER: falls back to clean motion (high coverage here, unsafe under decoys)",
    },
    "suppressed_rsa_clean_breathing": {
        "optical_motion_3roi": "PASS: tracks true RR",
        "optical_motion_4roi": "PASS: tracks true RR",
        "rppg_riiv": "PASS: tracks true RR",
        "rppg_riav": "PASS: tracks true RR",
        "rppg_rsa": "FAIL/ABSTAIN (expected): below 5 ms RSA RMS gate or noise-corrupted",
        "rppg_consensus": "PASS: >=75% cov, <=1.5 bpm MAE via RIIV+RIAV 2-of-3 consensus",
        "fusion_strict_veto": "PASS: >=75% cov, <=1.5 bpm MAE",
        "fusion_fallback_veto": "PASS: >=85% cov, <=1.5 bpm MAE",
    },
    "cardiac_harmonic_aliasing_bradycardia": {
        "optical_motion_3roi": "PASS: 15 fps motion has no beat-rate Nyquist aliasing",
        "optical_motion_4roi": "PASS: 15 fps motion has no beat-rate Nyquist aliasing",
        "rppg_riiv": "PARTIAL/DEGRADED: 30 fps avoids beat Nyquist but sees cardiac AM lower sideband HR - RR",
        "rppg_riav": "FAIL (expected): beat-rate Nyquist aliases RR -> HR - RR (>=2.5 bpm MAE)",
        "rppg_rsa": "FAIL (expected): beat-rate Nyquist aliases RR -> HR - RR (>=2.5 bpm MAE)",
        "rppg_consensus": "FAIL (expected): RIAV+RSA agree on aliased HR - RR (>=2.5 bpm MAE)",
        "fusion_strict_veto": "VETO PASS: <=10% bad emissions (motion disagrees with aliased rPPG)",
        "fusion_fallback_veto": "VETO PASS: <=10% bad emissions when both emit",
    },
    "low_snr_pulse_plus_torso_decoy": {
        "optical_motion_3roi": "FAIL (expected): >=40% decoy lock",
        "optical_motion_4roi": "FAIL (expected): >=40% decoy lock",
        "rppg_riiv": "ABSTAIN/NOISY",
        "rppg_riav": "ABSTAIN (low_pulse_snr)",
        "rppg_rsa": "ABSTAIN (low_pulse_snr)",
        "rppg_consensus": "ABSTAIN (<=15% coverage)",
        "fusion_strict_veto": "VETO PASS: <=10% decoy lock (abstains because rPPG cannot confirm motion)",
        "fusion_fallback_veto": "FAIL (expected): >=40% decoy lock (unsafe fallback to corrupted motion!)",
    },
    "shared_sway_chromatic_lighting_limit": {
        "optical_motion_3roi": "FAIL (expected): locks onto sway decoy",
        "optical_motion_4roi": "FAIL (expected): locks onto sway decoy",
        "rppg_riiv": "FAIL (expected): locks onto sway-coupled lighting",
        "rppg_riav": "FAIL (expected): locks onto sway-coupled chromatic lighting",
        "rppg_rsa": "PARTIAL/PASS: pulse timing resists lighting unless pulse SNR collapses",
        "rppg_consensus": "FAIL (expected): RIIV+RIAV agree on sway-coupled lighting frequency",
        "fusion_strict_veto": "FAIL BOUNDARY (expected): >15% false-accept (shared confounder fools both cues identically!)",
        "fusion_fallback_veto": "FAIL BOUNDARY (expected): >15% false-accept",
    },
}


def export_predeclared_protocol() -> Dict[str, Any]:
    """Serialize the complete locked protocol for auditability and JSON pinning."""
    return {
        "schema": "mirrxor-ppg-respiration-protocol/1",
        "seeds": list(BENCHMARK_SEEDS),
        "trials_per_seed": TRIALS_PER_SEED,
        "trials_per_scenario": len(BENCHMARK_SEEDS) * TRIALS_PER_SEED,
        "video_rgb_fps": VIDEO_RGB_FPS,
        "motion_fps": MOTION_FPS,
        "belt_hz": BELT_HZ,
        "window_duration_s": WINDOW_DURATION_S,
        "rppg_config": asdict(RPPGRespirationConfig()),
        "fusion_config": asdict(FusionConfig()),
        "pass_fail_thresholds": asdict(PassFailThresholds()),
        "candidate_estimators": list(CANDIDATE_ESTIMATORS),
        "scenario_order": list(SCENARIO_ORDER),
        "hypotheses": PREDECLARED_HYPOTHESES,
        "scenario_specs": SCENARIO_SPECS,
        "predictions": PREDECLARED_PREDICTIONS,
    }
