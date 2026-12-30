"""Adapter bridging personal_cal_drift cohorts to MirrXor Bench (mirrxor-bench/1).

Exports validated mirrxor-bench/1 window records and scores them directly with
bench.schema.validate_records, bench.change_gates.score_change_gates, and
bench.fairness_gates.score_fairness_gates without modifying bench/.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence

from bench import SCHEMA
from bench.change_gates import score_change_gates
from bench.fairness_gates import score_fairness_gates
from bench.schema import validate_records

from .simulator import CohortData
from .strategies import EvaluationOutput, STRATEGY_ORDER


def export_bench_records(
    cohort: CohortData,
    outputs: Mapping[str, EvaluationOutput],
    *,
    strategies: Sequence[str] = STRATEGY_ORDER,
    condition: str = "original",
) -> List[Dict[str, Any]]:
    """Build and validate mirrxor-bench/1 records for one cohort across strategies."""
    # Compute minimum available valid calibration duration across participants so
    # calibrated arms report a truthful calibration_s <= every person's budget.
    person_cal_budget: Dict[str, float] = {}
    for w in cohort.calibration_windows:
        if w.watch_bpm is not None:
            person_cal_budget[w.person_id] = person_cal_budget.get(w.person_id, 0.0) + w.duration_s
    nominal_cal_s = min(person_cal_budget.values()) if person_cal_budget else 0.0
    # Use a positive multiple of 20 s when calibration references exist
    nominal_cal_s = max(0.0, float(int(nominal_cal_s // 20.0) * 20))

    raw_records: List[Dict[str, Any]] = []

    # Calibration records (Days 1-2): role="calibration", reference_bpm=watch_bpm
    for w in cohort.calibration_windows:
        raw_records.append(
            {
                "schema": SCHEMA,
                "person_id": w.person_id,
                "day": w.day,
                "start_s": w.start_s,
                "duration_s": w.duration_s,
                "window_id": w.window_id,
                "role": "calibration",
                "condition": condition,
                "reference_bpm": None if w.watch_bpm is None else round(w.watch_bpm, 4),
                "subgroups": {"tone": w.tone, "state": w.state},
                "estimates": [],
            }
        )

    # Unseen future test records (Days 3-7): role="test", reference_bpm=independent ECG/PPG
    for w in cohort.test_windows:
        estimates: List[Dict[str, Any]] = []
        for strat in strategies:
            out = outputs[strat]
            pred_bpm = out.predictions[w.window_id]
            cal_s = 0.0 if strat == "uncalibrated_baseline" else nominal_cal_s
            model = out.models[w.person_id]
            rb_day = out.rollback_day.get(w.person_id)
            rolled = rb_day is not None and w.day >= rb_day
            if strat in ("robust_shrunk_cal", "robust_shrunk_with_rollback") and model.active and not rolled:
                est_qual = (
                    model.weights[0] * w.roi_qualities[0]
                    + model.weights[1] * w.roi_qualities[1]
                    + model.weights[2] * w.roi_qualities[2]
                )
            else:
                est_qual = w.quality
            estimates.append(
                {
                    "method": strat,
                    "calibration_s": cal_s,
                    "bpm": round(pred_bpm, 4),
                    "quality": round(est_qual, 4),
                }
            )
        raw_records.append(
            {
                "schema": SCHEMA,
                "person_id": w.person_id,
                "day": w.day,
                "start_s": w.start_s,
                "duration_s": w.duration_s,
                "window_id": w.window_id,
                "role": "test",
                "condition": condition,
                "reference_bpm": round(w.reference_bpm, 4),
                "subgroups": {"tone": w.tone, "state": w.state},
                "estimates": estimates,
            }
        )

    return validate_records(raw_records)


def score_cohort_with_bench(
    cohort: CohortData,
    outputs: Mapping[str, EvaluationOutput],
    *,
    strategies: Sequence[str] = STRATEGY_ORDER,
    change_resamples: int = 200,
    fairness_tier: str = "tier1",
    fairness_min_group: int = 5,
    seed: int = 11,
) -> Dict[str, Any]:
    """Run unified bench change-gates and fairness-gates on one simulated cohort."""
    records = export_bench_records(cohort, outputs, strategies=strategies)
    change_report = score_change_gates(
        records,
        baseline_condition="original",
        state_key="state",
        subgroup_key="tone",
        min_people=10,
        min_group_people=10,
        resamples=change_resamples,
        seed=seed,
    )
    fairness_report = score_fairness_gates(
        records,
        tier=fairness_tier,
        condition="original",
        stratum_key="tone",
        min_people_per_stratum=fairness_min_group,
        bootstrap_resamples=0,
        bootstrap_seed=seed,
    )
    return {
        "n_records": len(records),
        "change_gates": change_report,
        "fairness_gates": fairness_report,
    }


def find_arm_key(arm_map: Mapping[str, Any], strategy: str) -> Optional[str]:
    """Locate arm key (either 'strategy' or 'strategy@<cal_s>s') in a bench report."""
    if strategy in arm_map:
        return strategy
    prefix = f"{strategy}@"
    for key in arm_map:
        if key.startswith(prefix):
            return key
    return None
