"""MirrXor isolated dual-metric skin-tone fairness gates (G1-G6) benchmark module."""

from .fairness_gates import (
    DISPARATE_IMPACT_GATE_GAP,
    OVER_BPM,
    STRATA,
    TIER_CONFIGS,
    UNESTIMABLE_PENALTY_BPM,
    TierThresholds,
    ValidationError,
    WindowObservation,
    evaluate_fairness_gates,
    evaluate_multi_tier,
    from_bench_records,
    map_stratum,
    render_summary,
)
from .synthetic_cohorts import (
    PROFILE_NAMES,
    generate_cohort,
    run_monte_carlo,
)

__all__ = [
    "DISPARATE_IMPACT_GATE_GAP",
    "OVER_BPM",
    "PROFILE_NAMES",
    "STRATA",
    "TIER_CONFIGS",
    "UNESTIMABLE_PENALTY_BPM",
    "TierThresholds",
    "ValidationError",
    "WindowObservation",
    "evaluate_fairness_gates",
    "evaluate_multi_tier",
    "from_bench_records",
    "generate_cohort",
    "map_stratum",
    "render_summary",
    "run_monte_carlo",
]
