"""Isolated pure-stdlib Hann-kernel lag-matched reference alignment benchmark."""
from __future__ import annotations

from .alignment import (
    CleanedReferenceSeries,
    POLICY_SPECS,
    PolicyDecision,
    PolicySpec,
    RefGuardStats,
    VALID_REF_SOURCES,
    clean_reference_series,
    evaluate_policy,
    evaluate_ref_guard,
    group_strap_means,
    hann_mass_integral,
    hann_matched_reference,
    resolve_ref_source,
)
from .scenarios import (
    ADVERSARIAL_SCENARIO_SPECS,
    CORE_SCENARIO_SPECS,
    SCENARIO_SPECS,
    RefSample,
    ScenarioSpec,
    TrialData,
    generate_trial,
)
from .spectral import (
    CameraWindowEstimate,
    HALF_MASS_DENSITY_ENBW,
    estimate_camera_window,
    hann_peak_bpm,
    radix2_fft,
)

__all__ = [
    "ADVERSARIAL_SCENARIO_SPECS",
    "CORE_SCENARIO_SPECS",
    "CameraWindowEstimate",
    "HALF_MASS_DENSITY_ENBW",
    "POLICY_SPECS",
    "PolicyDecision",
    "PolicySpec",
    "RefGuardStats",
    "RefSample",
    "SCENARIO_SPECS",
    "ScenarioSpec",
    "TrialData",
    "estimate_camera_window",
    "evaluate_policy",
    "evaluate_ref_guard",
    "generate_trial",
    "hann_mass_integral",
    "hann_matched_reference",
    "hann_peak_bpm",
    "radix2_fft",
]
