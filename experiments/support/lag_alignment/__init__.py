"""Isolated pure-stdlib Hann-kernel lag-matched reference alignment benchmark."""
from __future__ import annotations

from .alignment import (
    POLICY_SPECS,
    PolicyDecision,
    PolicySpec,
    RefGuardStats,
    evaluate_policy,
    evaluate_ref_guard,
    hann_mass_integral,
    hann_matched_reference,
)
from .scenarios import (
    SCENARIO_SPECS,
    RefSample,
    ScenarioSpec,
    TrialData,
    generate_trial,
)
from .spectral import (
    CameraWindowEstimate,
    estimate_camera_window,
    hann_peak_bpm,
    radix2_fft,
)

__all__ = [
    "CameraWindowEstimate",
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
