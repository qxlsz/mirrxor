"""Multi-day personal rPPG calibration and biased-Watch poison-resistance benchmark.

Pure standard library, strictly single-threaded, isolated under
experiments/personal_cal_drift/. Production Personalize remains paused.
"""

from .simulator import (
    FITZPATRICK_STRATA,
    REGIME_ORDER,
    CohortData,
    SubjectProfile,
    WindowSample,
    simulate_cohort,
)
from .strategies import (
    STRATEGY_ORDER,
    CalibrationModel,
    EvaluationOutput,
    evaluate_strategy_on_cohort,
    fit_strategy,
    predict_test_windows,
)
from .bench_adapter import (
    export_bench_records,
    score_cohort_with_bench,
)

__all__ = [
    "FITZPATRICK_STRATA",
    "REGIME_ORDER",
    "STRATEGY_ORDER",
    "CohortData",
    "SubjectProfile",
    "WindowSample",
    "CalibrationModel",
    "EvaluationOutput",
    "simulate_cohort",
    "fit_strategy",
    "predict_test_windows",
    "evaluate_strategy_on_cohort",
    "export_bench_records",
    "score_cohort_with_bench",
]
