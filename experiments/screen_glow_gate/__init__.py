"""Isolated pure-stdlib synthetic benchmark for Capture Gates CG1-CG6.

Advances ``origin/qxlsz/sprint-lighting-spectrum-rppg`` (``ee6c68f``,
``docs/lighting-spectrum-cri-rppg.md``) into a reproducible synthetic benchmark
evaluating CG1-CG6 against unguarded CHROM, unguarded POS, and MirrXor's
``detect_awb_step`` + ``common`` baseline.
"""

from .dsp import (
    FPS,
    N_FRAMES,
    N_FFT,
    chrom_trace,
    common_mode_ratio,
    detect_awb_step,
    estimate_hr_and_snr,
    g_minus_r_trace,
    pos_trace,
)
from .gates import (
    CGResult,
    WindowObservables,
    evaluate_baseline,
    evaluate_cg_calibrated,
    evaluate_cg_verbatim,
    extract_observables,
)
from .scenarios import (
    SCENARIO_SPECS,
    ScenarioSpec,
    SyntheticTrial,
    generate_trial,
)

__all__ = [
    "CGResult",
    "FPS",
    "N_FFT",
    "N_FRAMES",
    "SCENARIO_SPECS",
    "ScenarioSpec",
    "SyntheticTrial",
    "WindowObservables",
    "chrom_trace",
    "common_mode_ratio",
    "detect_awb_step",
    "estimate_hr_and_snr",
    "evaluate_baseline",
    "evaluate_cg_calibrated",
    "evaluate_cg_verbatim",
    "extract_observables",
    "g_minus_r_trace",
    "generate_trial",
    "pos_trace",
]
