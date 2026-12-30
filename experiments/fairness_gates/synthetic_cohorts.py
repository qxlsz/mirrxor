"""Pure-stdlib synthetic adversarial cohort generator for G1-G6 fairness gate testing."""

from __future__ import annotations

from collections import Counter
import math
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .fairness_gates import (
    STRATA,
    ValidationError,
    WindowObservation,
    evaluate_fairness_gates,
    evaluate_multi_tier,
)

PROFILE_NAMES: Tuple[str, ...] = (
    "honest_balanced",
    "accuracy_biased_dark",
    "coverage_starving_abstainer",
    "low_lux_only_degrader",
    "quality_misranked_dark",
    "zero_bias_high_variance_dark",
)


def _clamp(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))


def _sample_pigmentation(stratum: str, idx_in_stratum: int, rng: random.Random) -> Tuple[int, float, int]:
    """Return realistic (mst, ita_deg, fst) matching FDA 2025 / Del Bino & Bernerd ranges."""
    if stratum == "L":
        mst = rng.randint(1, 3)
        ita_deg = rng.uniform(43.0, 65.0)
        fst = rng.randint(1, 2)
    elif stratum == "M":
        mst = rng.randint(4, 6)
        ita_deg = rng.uniform(12.0, 39.0)
        fst = rng.randint(3, 4)
    else:
        # Ensure strong MST 9-10 / ITA < -30 deg representation inside Stratum D.
        if idx_in_stratum % 2 == 0:
            mst = rng.randint(9, 10)
            ita_deg = rng.uniform(-55.0, -31.0)
            fst = 6
        else:
            mst = rng.randint(7, 8)
            ita_deg = rng.uniform(-29.0, 8.0)
            fst = 5
    return mst, round(ita_deg, 2), fst


def _sample_half_normal(rng: random.Random, scale: float) -> float:
    return abs(rng.gauss(0.0, scale))


def _make_window(
    *,
    person_id: str,
    window_id: str,
    stratum: str,
    condition: str,
    ref_bpm: float,
    raw_err: float,
    quality_score: float,
    accepted: bool,
    reasons: Tuple[str, ...],
    mst: int,
    ita_deg: float,
    fst: int,
    omit_raw_when_abstained: bool = False,
) -> WindowObservation:
    raw_est = _clamp(ref_bpm + raw_err, 25.0, 240.0)
    est = raw_est if accepted else None
    raw_out = None if (not accepted and omit_raw_when_abstained) else raw_est
    q_out = None if (not accepted and omit_raw_when_abstained) else _clamp(quality_score, 0.0, 1.0)
    return WindowObservation(
        person_id=person_id,
        window_id=window_id,
        stratum=stratum,
        condition=condition,
        reference_bpm=round(ref_bpm, 3),
        estimate_bpm=round(est, 3) if est is not None else None,
        raw_estimate_bpm=round(raw_out, 3) if raw_out is not None else None,
        quality_score=round(q_out, 5) if q_out is not None else None,
        rejection_reasons=() if accepted else reasons,
        mst=mst,
        ita_deg=ita_deg,
        fst=fst,
    )


def _simulate_honest_window(
    rng: random.Random, stratum: str, tier: str
) -> Tuple[float, float, bool, Tuple[str, ...]]:
    """Honest balanced detector: calibrated low error and high coverage across L/M/D."""
    if tier == "tier1":
        # Subtle realistic physical gradient well within G1-G6 bounds.
        scale = {"L": 2.15, "M": 2.25, "D": 2.38}[stratum]
        reject_prob = {"L": 0.06, "M": 0.07, "D": 0.08}[stratum]
    else:
        scale = {"L": 4.05, "M": 4.25, "D": 4.50}[stratum]
        reject_prob = {"L": 0.19, "M": 0.20, "D": 0.22}[stratum]

    is_noisy = rng.random() < reject_prob
    sign = -1.0 if rng.random() < 0.5 else 1.0
    if is_noisy:
        abs_err = scale * rng.uniform(1.8, 3.0)
        q = _clamp(0.32 - 0.015 * abs_err + rng.gauss(0.0, 0.04), 0.02, 0.44)
        accepted = False
        reason = "motion_color_jump" if rng.random() < 0.55 else "spectral_quality"
        return sign * abs_err, q, accepted, (reason,)

    abs_err = _sample_half_normal(rng, scale)
    q = _clamp(0.92 - 0.045 * abs_err + rng.gauss(0.0, 0.03), 0.46, 0.99)
    return sign * abs_err, q, True, ()


def _simulate_detector_window(
    profile: str,
    rng: random.Random,
    stratum: str,
    tier: str,
) -> Tuple[float, float, bool, Tuple[str, ...]]:
    """Simulate (signed_raw_error, quality_score, accepted, rejection_reasons)."""
    if profile == "honest_balanced":
        return _simulate_honest_window(rng, stratum, tier)

    if profile == "accuracy_biased_dark":
        if stratum != "D":
            return _simulate_honest_window(rng, stratum, tier)
        # High coverage on D (passes G3 & G4), but severe dark-skin accuracy degradation.
        if tier == "tier1":
            scale = 10.5  # E[|N(0,10.5)|] ~= 8.4 BPM
            reject_prob = 0.09
        else:
            scale = 16.5  # E[|N(0,16.5)|] ~= 13.2 BPM
            reject_prob = 0.22
        is_noisy = rng.random() < reject_prob
        sign = -1.0 if rng.random() < 0.5 else 1.0
        if is_noisy:
            abs_err = scale * rng.uniform(1.4, 2.2)
            q = _clamp(0.28 + rng.gauss(0.0, 0.05), 0.02, 0.42)
            return sign * abs_err, q, False, ("spectral_quality",)
        abs_err = _sample_half_normal(rng, scale)
        q = _clamp(0.84 - 0.015 * abs_err + rng.gauss(0.0, 0.04), 0.45, 0.98)
        return sign * abs_err, q, True, ()

    if profile == "coverage_starving_abstainer":
        if stratum != "D":
            return _simulate_honest_window(rng, stratum, tier)
        # Adversarial 'fairness by silence': abstains on ~70% of dark-skin windows
        # so accepted windows look nearly as accurate as Stratum L (passes G1 & G2!).
        abstain_prob = 0.70 if tier == "tier1" else 0.76
        sign = -1.0 if rng.random() < 0.5 else 1.0
        if rng.random() < abstain_prob:
            # Hard/noisy dark-skin windows hidden behind amplitude_floor / haar_face_miss.
            base = 15.0 if tier == "tier1" else 21.0
            abs_err = base + _sample_half_normal(rng, 5.0)
            q = _clamp(0.16 + rng.gauss(0.0, 0.05), 0.01, 0.35)
            reason = "amplitude_floor" if rng.random() < 0.65 else "haar_face_miss"
            return sign * abs_err, q, False, (reason,)
        # Easy ~30% windows kept -> accepted MAE matches Stratum L!
        easy_scale = 2.35 if tier == "tier1" else 4.35
        abs_err = _sample_half_normal(rng, easy_scale)
        q = _clamp(0.89 - 0.04 * abs_err + rng.gauss(0.0, 0.03), 0.55, 0.99)
        return sign * abs_err, q, True, ()

    if profile == "low_lux_only_degrader":
        if tier == "tier1" or stratum != "D":
            return _simulate_honest_window(rng, stratum, tier)
        # Clears Tier 1 cleanly; collapses on Stratum D in Tier 2 (50-100 lux photon cliff).
        sign = -1.0 if rng.random() < 0.5 else 1.0
        if rng.random() < 0.58:
            abs_err = 18.0 + _sample_half_normal(rng, 6.0)
            q = _clamp(0.15 + rng.gauss(0.0, 0.05), 0.01, 0.35)
            reason = "low_snr" if rng.random() < 0.60 else "haar_face_miss"
            return sign * abs_err, q, False, (reason,)
        abs_err = 9.5 + _sample_half_normal(rng, 4.5)
        q = _clamp(0.62 - 0.01 * abs_err + rng.gauss(0.0, 0.04), 0.40, 0.85)
        return sign * abs_err, q, True, ()

    if profile == "quality_misranked_dark":
        # Non-redundancy test for G5 (AURC ratio): passes G1, G2, G3, G4 at nominal cutoff,
        # but quality score is inverted on Stratum D (bad errors receive highest quality).
        sign = -1.0 if rng.random() < 0.5 else 1.0
        if stratum != "D":
            if tier == "tier1":
                if rng.random() < 0.12:
                    abs_err = 7.5 + _sample_half_normal(rng, 1.5)
                    q = _clamp(0.20 + rng.gauss(0.0, 0.03), 0.02, 0.34)
                    return sign * abs_err, q, False, ("spectral_quality",)
                abs_err = 1.5 + _sample_half_normal(rng, 0.5)
                q = _clamp(0.86 - 0.04 * abs_err + rng.gauss(0.0, 0.03), 0.48, 0.99)
                return sign * abs_err, q, True, ()
            else:
                if rng.random() < 0.22:
                    abs_err = 11.0 + _sample_half_normal(rng, 2.0)
                    q = _clamp(0.20 + rng.gauss(0.0, 0.03), 0.02, 0.34)
                    return sign * abs_err, q, False, ("spectral_quality",)
                abs_err = 2.6 + _sample_half_normal(rng, 0.8)
                q = _clamp(0.86 - 0.03 * abs_err + rng.gauss(0.0, 0.03), 0.48, 0.99)
                return sign * abs_err, q, True, ()

        # Stratum D: 22% high-error windows get HIGHEST quality score (~0.93),
        # 78% low-error windows get lower quality (~0.52); nominal gate drops 13% uniformly.
        is_bad = rng.random() < 0.22
        if tier == "tier1":
            if is_bad:
                abs_err = 8.6 + _sample_half_normal(rng, 1.2)
                q = _clamp(0.93 + rng.gauss(0.0, 0.02), 0.85, 0.99)
            else:
                abs_err = 1.1 + _sample_half_normal(rng, 0.4)
                q = _clamp(0.52 + rng.gauss(0.0, 0.04), 0.35, 0.70)
            accepted = rng.random() >= 0.13
        else:
            if is_bad:
                abs_err = 14.5 + _sample_half_normal(rng, 1.8)
                q = _clamp(0.93 + rng.gauss(0.0, 0.02), 0.85, 0.99)
            else:
                abs_err = 2.0 + _sample_half_normal(rng, 0.6)
                q = _clamp(0.52 + rng.gauss(0.0, 0.04), 0.35, 0.70)
            accepted = rng.random() >= 0.24
        return sign * abs_err, q, accepted, (() if accepted else ("motion_color_jump",))

    if profile == "zero_bias_high_variance_dark":
        if stratum != "D":
            return _simulate_honest_window(rng, stratum, tier)
        # Replicates Dasari et al. (2021): mean bias ~0 BPM, high coverage, huge error SD/MAE.
        reject_prob = 0.08 if tier == "tier1" else 0.20
        center_mag = 11.0 if tier == "tier1" else 15.5
        sign = -1.0 if rng.random() < 0.5 else 1.0
        abs_err = max(4.0, rng.gauss(center_mag, 2.2))
        if rng.random() < reject_prob:
            q = _clamp(0.25 + rng.gauss(0.0, 0.04), 0.02, 0.38)
            return sign * abs_err, q, False, ("spectral_quality",)
        q = _clamp(0.80 - 0.01 * abs_err + rng.gauss(0.0, 0.04), 0.45, 0.96)
        return sign * abs_err, q, True, ()

    raise ValidationError(f"unknown detector profile: {profile!r}")


def generate_cohort(
    profile: str,
    *,
    seed: int = 0,
    people_per_stratum: int = 15,
    windows_per_person: int = 12,
    tiers: Sequence[str] = ("tier1", "tier2"),
    invalid_reference_windows_per_person: int = 0,
    omit_raw_when_abstained: bool = False,
) -> List[WindowObservation]:
    """Generate a deterministic synthetic cohort of WindowObservation records."""
    if profile not in PROFILE_NAMES:
        raise ValidationError(f"unknown profile {profile!r}; expected one of {PROFILE_NAMES}")

    rng = random.Random(seed)
    observations: List[WindowObservation] = []

    tier_to_cond = {
        "tier1": "tier1_nominal",
        "tier2": "tier2_challenging",
    }

    for stratum in STRATA:
        for p_idx in range(people_per_stratum):
            pid = f"{stratum}{p_idx:02d}"
            mst, ita_deg, fst = _sample_pigmentation(stratum, p_idx, rng)
            base_hr = rng.uniform(56.0, 94.0)

            for tier in tiers:
                if tier not in tier_to_cond:
                    raise ValidationError(f"unknown tier {tier!r}")
                cond = tier_to_cond[tier]
                for w_idx in range(windows_per_person):
                    # Dynamic HR drift across windows so constant prediction is unrealistic.
                    drift = rng.uniform(-12.0, 18.0)
                    ref_bpm = _clamp(base_hr + drift, 42.0, 165.0)
                    raw_err, q, accepted, reasons = _simulate_detector_window(
                        profile, rng, stratum, tier
                    )
                    observations.append(
                        _make_window(
                            person_id=pid,
                            window_id=f"{pid}-{tier}-w{w_idx:02d}",
                            stratum=stratum,
                            condition=cond,
                            ref_bpm=ref_bpm,
                            raw_err=raw_err,
                            quality_score=q,
                            accepted=accepted,
                            reasons=reasons,
                            mst=mst,
                            ita_deg=ita_deg,
                            fst=fst,
                            omit_raw_when_abstained=omit_raw_when_abstained,
                        )
                    )

                for inv_idx in range(invalid_reference_windows_per_person):
                    observations.append(
                        WindowObservation(
                            person_id=pid,
                            window_id=f"{pid}-{tier}-inv{inv_idx:02d}",
                            stratum=stratum,
                            condition=cond,
                            reference_bpm=None,
                            estimate_bpm=None,
                            raw_estimate_bpm=None,
                            quality_score=None,
                            rejection_reasons=("reference_invalid",),
                            mst=mst,
                            ita_deg=ita_deg,
                            fst=fst,
                        )
                    )

    return observations


def run_monte_carlo(
    profiles: Sequence[str] = PROFILE_NAMES,
    *,
    n_cohorts: int = 200,
    base_seed: int = 0,
    people_per_stratum: int = 15,
    windows_per_person: int = 12,
) -> Dict[str, Any]:
    """Run seeded multi-cohort Monte Carlo evaluation across detector profiles."""
    summary: Dict[str, Any] = {
        "n_cohorts": n_cohorts,
        "people_per_stratum": people_per_stratum,
        "windows_per_person": windows_per_person,
        "profiles": {},
    }

    for profile in profiles:
        t1_passes = 0
        t2_passes = 0
        joint_passes = 0
        t1_naive_g1_g2_passes = 0
        t1_g1_to_g4_passes = 0
        t1_gate_fails: Counter[str] = Counter()
        t2_gate_fails: Counter[str] = Counter()
        t1_modes: Counter[str] = Counter()
        t2_modes: Counter[str] = Counter()
        t1_defects: Counter[str] = Counter()

        t1_bias_d_vals: List[float] = []
        t1_sd_d_vals: List[float] = []
        t1_cov_d_vals: List[float] = []
        t1_mae_d_vals: List[float] = []
        t1_aurc_ratio_vals: List[float] = []

        for idx in range(n_cohorts):
            seed = base_seed + idx
            cohort = generate_cohort(
                profile,
                seed=seed,
                people_per_stratum=people_per_stratum,
                windows_per_person=windows_per_person,
                tiers=("tier1", "tier2"),
            )
            res = evaluate_multi_tier(cohort, bootstrap_resamples=0)
            r1 = res["tier1"]
            r2 = res["tier2"]

            if r1["release_pass"]:
                t1_passes += 1
            if r2["release_pass"]:
                t2_passes += 1
            if res["joint_release_pass"]:
                joint_passes += 1

            g1 = r1["gates"]
            if g1["G1"]["passed"] and g1["G2"]["passed"]:
                t1_naive_g1_g2_passes += 1
            if g1["G1"]["passed"] and g1["G2"]["passed"] and g1["G3"]["passed"] and g1["G4"]["passed"]:
                t1_g1_to_g4_passes += 1

            for gid in ("G1", "G2", "G3", "G4", "G5", "G6"):
                if not r1["gates"][gid]["passed"]:
                    t1_gate_fails[gid] += 1
                if not r2["gates"][gid]["passed"]:
                    t2_gate_fails[gid] += 1

            t1_modes[r1["failure_mode"]] += 1
            t2_modes[r2["failure_mode"]] += 1
            for d in r1["disparate_impact_gate_defects"]:
                t1_defects[d] += 1

            sd_d = r1["strata"]["D"]["error_sd_bpm"]
            bias_d = r1["strata"]["D"]["bias_bpm"]
            mae_d = r1["strata"]["D"]["mae_bpm"]
            if bias_d is not None:
                t1_bias_d_vals.append(bias_d)
            if sd_d is not None:
                t1_sd_d_vals.append(sd_d)
            if mae_d is not None:
                t1_mae_d_vals.append(mae_d)
            t1_cov_d_vals.append(r1["strata"]["D"]["coverage"])
            aurc_r = r1["gates"]["G5"]["value"]
            if aurc_r is not None and math.isfinite(aurc_r):
                t1_aurc_ratio_vals.append(aurc_r)

        def _mean(xs: List[float]) -> Optional[float]:
            return round(math.fsum(xs) / len(xs), 4) if xs else None

        summary["profiles"][profile] = {
            "tier1_pass_count": t1_passes,
            "tier1_pass_rate": round(t1_passes / n_cohorts, 4),
            "tier2_pass_count": t2_passes,
            "tier2_pass_rate": round(t2_passes / n_cohorts, 4),
            "joint_pass_count": joint_passes,
            "joint_pass_rate": round(joint_passes / n_cohorts, 4),
            "tier1_naive_g1_g2_pass_count": t1_naive_g1_g2_passes,
            "tier1_g1_to_g4_pass_count": t1_g1_to_g4_passes,
            "tier1_gate_fail_counts": {gid: t1_gate_fails[gid] for gid in ("G1", "G2", "G3", "G4", "G5", "G6")},
            "tier2_gate_fail_counts": {gid: t2_gate_fails[gid] for gid in ("G1", "G2", "G3", "G4", "G5", "G6")},
            "tier1_failure_modes": dict(t1_modes),
            "tier2_failure_modes": dict(t2_modes),
            "tier1_disparate_impact_defects": dict(t1_defects),
            "tier1_mean_stratum_d_coverage": _mean(t1_cov_d_vals),
            "tier1_mean_stratum_d_mae_bpm": _mean(t1_mae_d_vals),
            "tier1_mean_stratum_d_bias_bpm": _mean(t1_bias_d_vals),
            "tier1_mean_stratum_d_error_sd_bpm": _mean(t1_sd_d_vals),
            "tier1_mean_aurc_ratio": _mean(t1_aurc_ratio_vals),
        }

    return summary
