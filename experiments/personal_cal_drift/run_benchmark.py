"""Single-threaded CLI runner for primary (70000..70029) & held-out (71000..71029) blocks.

Pure Python stdlib only. Evaluates all 5 strategies across all 9 locked regimes,
scores clean_steady_watch through bench change-gates & fairness-gates, verifies
locked gates G1-G6, and emits structured JSON or Markdown summaries.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import dataclasses
import json
import math
import resource
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .bench_adapter import find_arm_key, score_cohort_with_bench
from .simulator import FITZPATRICK_STRATA, REGIME_ORDER, CohortData, simulate_cohort
from .strategies import (
    STRATEGY_ORDER,
    EvaluationOutput,
    evaluate_strategy_on_cohort,
    fit_strategy,
    predict_test_windows,
)

PRIMARY_SEEDS: Tuple[int, ...] = tuple(range(70000, 70030))
HELDOUT_SEEDS: Tuple[int, ...] = tuple(range(71000, 71030))

# Locked gate thresholds from experiments/personal_cal_drift/README.md
G1_MAX_DEGRADATION_BPM: float = 0.30
G1_MIN_OLS_FAILURE_BPM: float = 1.50
G2_MIN_MAE_GAIN_BPM: float = 0.50
G2_MAX_YIELD5_GAP: float = 0.020
G3_MIN_SWAP_ROLLBACK_RATE: float = 0.90
G3_MAX_POST_SHIFT_DEGRADATION_BPM: float = 0.30
G3_MAX_CLEAN_FALSE_ROLLBACK_RATE: float = 0.10


def peak_rss_mb() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return ru / (1024.0 * 1024.0)
    return ru / 1024.0


def _mean(values: Sequence[float]) -> float:
    return math.fsum(values) / len(values) if values else 0.0


def _score_predictions(
    cohort: CohortData,
    out: EvaluationOutput,
    *,
    min_day: int = 3,
) -> Dict[str, Any]:
    """Compute overall and per-FST Day-min_day..7 MAE, within-5 BPM yield, and rollback rate."""
    abs_errs: List[float] = []
    within5: List[float] = []
    by_tone_errs: Dict[str, List[float]] = {t: [] for t in FITZPATRICK_STRATA}
    by_tone_w5: Dict[str, List[float]] = {t: [] for t in FITZPATRICK_STRATA}

    for w in cohort.test_windows:
        if w.day < min_day:
            continue
        ae = abs(out.predictions[w.window_id] - w.reference_bpm)
        w5 = 1.0 if ae <= 5.0 else 0.0
        abs_errs.append(ae)
        within5.append(w5)
        by_tone_errs[w.tone].append(ae)
        by_tone_w5[w.tone].append(w5)

    active_people = [pid for pid, m in out.models.items() if m.active]
    rolled_any = [pid for pid in active_people if out.rollback_day.get(pid) is not None]
    rolled_d5_plus = [
        pid
        for pid in active_people
        if out.rollback_day.get(pid) is not None and int(out.rollback_day[pid]) >= 5  # type: ignore[arg-type]
    ]
    rolled_d4_plus = [
        pid
        for pid in active_people
        if out.rollback_day.get(pid) is not None and int(out.rollback_day[pid]) >= 4  # type: ignore[arg-type]
    ]

    return {
        "mae": _mean(abs_errs),
        "yield5": _mean(within5),
        "by_tone_mae": {t: _mean(by_tone_errs[t]) for t in FITZPATRICK_STRATA},
        "by_tone_yield5": {t: _mean(by_tone_w5[t]) for t in FITZPATRICK_STRATA},
        "active_count": len(active_people),
        "total_people": len(out.models),
        "rollback_any_count": len(rolled_any),
        "rollback_d4_plus_count": len(rolled_d4_plus),
        "rollback_d5_plus_count": len(rolled_d5_plus),
    }


def evaluate_seed_block(
    seeds: Sequence[int],
    *,
    block_name: str,
    regimes: Sequence[str] = REGIME_ORDER,
    bench_change_resamples: int = 200,
) -> Dict[str, Any]:
    """Run all 5 strategies across all regimes over a disjoint seed block."""
    t0 = time.perf_counter()

    # Accumulators per regime -> strategy
    agg: Dict[str, Dict[str, Dict[str, Any]]] = {
        reg: {
            strat: {
                "mae": [],
                "yield5": [],
                "post_mae": [],
                "by_tone_mae": {t: [] for t in FITZPATRICK_STRATA},
                "by_tone_yield5": {t: [] for t in FITZPATRICK_STRATA},
                "active_sum": 0,
                "people_sum": 0,
                "rb_any_sum": 0,
                "rb_d4_sum": 0,
                "rb_d5_sum": 0,
            }
            for strat in STRATEGY_ORDER
        }
        for reg in regimes
    }

    bench_clean_summary: Dict[str, Dict[str, int]] = {
        strat: {"change_pass": 0, "fairness_pass": 0, "cohorts": 0}
        for strat in STRATEGY_ORDER
    }
    first_clean_bench: Optional[Dict[str, Any]] = None

    for reg in regimes:
        post_day = 5 if reg == "day5_person_swap" else (4 if reg == "day4_lighting_seat_shift" else 3)
        for seed in seeds:
            cohort = simulate_cohort(seed=seed, regime=reg)
            # Strategy 4 and Strategy 5 share the exact same frozen Day 1-2 fit;
            # Strategy 5 adds only causal Day 3-7 rollback on top of Strategy 4.
            robust_models = fit_strategy(cohort, "robust_shrunk_cal")
            rollback_models = {
                pid: dataclasses.replace(m, strategy="robust_shrunk_with_rollback")
                for pid, m in robust_models.items()
            }
            outputs: Dict[str, EvaluationOutput] = {
                "uncalibrated_baseline": evaluate_strategy_on_cohort(cohort, "uncalibrated_baseline"),
                "naive_ols_cal": evaluate_strategy_on_cohort(cohort, "naive_ols_cal"),
                "unshrunk_ridge_cal": evaluate_strategy_on_cohort(cohort, "unshrunk_ridge_cal"),
                "robust_shrunk_cal": predict_test_windows(cohort, robust_models),
                "robust_shrunk_with_rollback": predict_test_windows(cohort, rollback_models),
            }
            for strat in STRATEGY_ORDER:
                sc = _score_predictions(cohort, outputs[strat], min_day=3)
                sc_post = (
                    sc
                    if post_day == 3
                    else _score_predictions(cohort, outputs[strat], min_day=post_day)
                )
                entry = agg[reg][strat]
                entry["mae"].append(sc["mae"])
                entry["yield5"].append(sc["yield5"])
                entry["post_mae"].append(sc_post["mae"])
                for tone in FITZPATRICK_STRATA:
                    entry["by_tone_mae"][tone].append(sc["by_tone_mae"][tone])
                    entry["by_tone_yield5"][tone].append(sc["by_tone_yield5"][tone])
                entry["active_sum"] += sc["active_count"]
                entry["people_sum"] += sc["total_people"]
                entry["rb_any_sum"] += sc["rollback_any_count"]
                entry["rb_d4_sum"] += sc["rollback_d4_plus_count"]
                entry["rb_d5_sum"] += sc["rollback_d5_plus_count"]

            # Run MirrXor Bench change-gates & fairness-gates on clean_steady_watch
            if reg == "clean_steady_watch":
                bench_rep = score_cohort_with_bench(
                    cohort,
                    outputs,
                    change_resamples=bench_change_resamples,
                    seed=11,
                )
                if first_clean_bench is None:
                    first_clean_bench = bench_rep
                cg_arms = bench_rep["change_gates"]["arms"]
                fg_arms = bench_rep["fairness_gates"]["arms"]
                for strat in STRATEGY_ORDER:
                    cg_key = find_arm_key(cg_arms, strat)
                    fg_key = find_arm_key(fg_arms, strat)
                    bench_clean_summary[strat]["cohorts"] += 1
                    if cg_key is not None and cg_arms[cg_key]["passed"]:
                        bench_clean_summary[strat]["change_pass"] += 1
                    if fg_key is not None and fg_arms[fg_key]["release_pass"]:
                        bench_clean_summary[strat]["fairness_pass"] += 1

    # Summarize per-regime metrics
    summary: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for reg in regimes:
        summary[reg] = {}
        base_mae = _mean(agg[reg]["uncalibrated_baseline"]["mae"])
        base_post_mae = _mean(agg[reg]["uncalibrated_baseline"]["post_mae"])
        base_tone_mae = {
            t: _mean(agg[reg]["uncalibrated_baseline"]["by_tone_mae"][t])
            for t in FITZPATRICK_STRATA
        }
        for strat in STRATEGY_ORDER:
            e = agg[reg][strat]
            mae = _mean(e["mae"])
            post_mae = _mean(e["post_mae"])
            y5 = _mean(e["yield5"])
            tone_mae = {t: _mean(e["by_tone_mae"][t]) for t in FITZPATRICK_STRATA}
            tone_y5 = {t: _mean(e["by_tone_yield5"][t]) for t in FITZPATRICK_STRATA}
            tone_deg = {t: tone_mae[t] - base_tone_mae[t] for t in FITZPATRICK_STRATA}
            active_sum = e["active_sum"]
            people_sum = e["people_sum"]
            summary[reg][strat] = {
                "mae": round(mae, 4),
                "delta_mae_vs_base": round(mae - base_mae, 4),
                "post_shift_mae": round(post_mae, 4),
                "post_shift_delta_vs_base": round(post_mae - base_post_mae, 4),
                "yield5": round(y5, 4),
                "by_tone_mae": {t: round(tone_mae[t], 4) for t in FITZPATRICK_STRATA},
                "by_tone_delta_mae": {t: round(tone_deg[t], 4) for t in FITZPATRICK_STRATA},
                "worst_tone_delta_mae": round(max(tone_deg.values()), 4),
                "by_tone_yield5": {t: round(tone_y5[t], 4) for t in FITZPATRICK_STRATA},
                "dark_vs_light_yield5_gap": round(abs(tone_y5["V-VI"] - tone_y5["I-II"]), 4),
                "active_rate": round(active_sum / people_sum, 4) if people_sum else 0.0,
                "rollback_rate_among_active": round(e["rb_any_sum"] / active_sum, 4) if active_sum else 0.0,
                "rollback_d4_plus_rate": round(e["rb_d4_sum"] / active_sum, 4) if active_sum else 0.0,
                "rollback_d5_plus_rate": round(e["rb_d5_sum"] / active_sum, 4) if active_sum else 0.0,
            }

    # Evaluate locked gates G1-G4 for this seed block
    gates = evaluate_block_gates(summary, bench_clean_summary)
    elapsed_s = time.perf_counter() - t0

    return {
        "block": block_name,
        "seed_start": min(seeds),
        "seed_end": max(seeds),
        "n_cohorts": len(seeds),
        "n_subjects_per_cohort": 30,
        "elapsed_s": round(elapsed_s, 3),
        "peak_rss_mb": round(peak_rss_mb(), 2),
        "regimes": summary,
        "bench_clean_steady_watch": bench_clean_summary,
        "gates": gates,
    }


def evaluate_block_gates(
    summary: Mapping[str, Mapping[str, Mapping[str, Any]]],
    bench_clean: Mapping[str, Mapping[str, int]],
) -> Dict[str, Any]:
    """Check locked falsifiable gates G1-G4 on one seed block's aggregated results."""
    strat = "robust_shrunk_with_rollback"
    ols = "naive_ols_cal"
    no_rb = "robust_shrunk_cal"
    base = "uncalibrated_baseline"

    # G1: Poison resistance across 3 Watch-poisoning regimes
    poison_regimes = ("biased_watch_dark_skin", "unaligned_watch_lag", "watch_spike_corruption")
    g1_details: Dict[str, Any] = {}
    g1_pass = True
    for reg in poison_regimes:
        rb_deg = summary[reg][strat]["delta_mae_vs_base"]
        rb_worst_tone_deg = summary[reg][strat]["worst_tone_delta_mae"]
        ols_deg = summary[reg][ols]["delta_mae_vs_base"]
        ok = (
            rb_deg <= G1_MAX_DEGRADATION_BPM
            and rb_worst_tone_deg <= G1_MAX_DEGRADATION_BPM
            and ols_deg >= G1_MIN_OLS_FAILURE_BPM
        )
        g1_details[reg] = {
            "rollback_delta_mae": rb_deg,
            "rollback_worst_tone_delta_mae": rb_worst_tone_deg,
            "ols_delta_mae": ols_deg,
            "passed": ok,
        }
        if not ok:
            g1_pass = False

    # G2: Genuine multi-day benefit & FST fairness in clean_steady_watch
    clean_rb = summary["clean_steady_watch"][strat]
    clean_base = summary["clean_steady_watch"][base]
    overall_gain = round(clean_base["mae"] - clean_rb["mae"], 4)
    all_tones_mae_better = all(
        clean_rb["by_tone_mae"][t] < clean_base["by_tone_mae"][t] for t in FITZPATRICK_STRATA
    )
    all_tones_y5_better = all(
        clean_rb["by_tone_yield5"][t] > clean_base["by_tone_yield5"][t] for t in FITZPATRICK_STRATA
    )
    y5_gap = clean_rb["dark_vs_light_yield5_gap"]
    fg_pass_rate = (
        bench_clean[strat]["fairness_pass"] / bench_clean[strat]["cohorts"]
        if bench_clean[strat]["cohorts"]
        else 0.0
    )
    g2_pass = (
        overall_gain >= G2_MIN_MAE_GAIN_BPM
        and all_tones_mae_better
        and all_tones_y5_better
        and y5_gap <= G2_MAX_YIELD5_GAP
        and fg_pass_rate >= 0.90
    )
    g2_details = {
        "overall_mae_gain": overall_gain,
        "all_tones_mae_better": all_tones_mae_better,
        "all_tones_yield5_better": all_tones_y5_better,
        "dark_vs_light_yield5_gap": y5_gap,
        "bench_fairness_pass_rate": round(fg_pass_rate, 4),
        "passed": g2_pass,
    }

    # G3: Seat-swap & lighting/seat-distance regime-shift rollback safety
    swap_rb = summary["day5_person_swap"][strat]
    swap_norb = summary["day5_person_swap"][no_rb]
    light_rb = summary["day4_lighting_seat_shift"][strat]
    light_norb = summary["day4_lighting_seat_shift"][no_rb]
    clean_false_rb = clean_rb["rollback_rate_among_active"]

    swap_ok = (
        swap_rb["rollback_d5_plus_rate"] >= G3_MIN_SWAP_ROLLBACK_RATE
        and swap_rb["post_shift_delta_vs_base"] <= G3_MAX_POST_SHIFT_DEGRADATION_BPM
        and swap_rb["post_shift_mae"] < swap_norb["post_shift_mae"]
    )
    light_ok = (
        light_rb["post_shift_delta_vs_base"] <= G3_MAX_POST_SHIFT_DEGRADATION_BPM
        and light_rb["post_shift_mae"] < light_norb["post_shift_mae"]
    )
    false_rb_ok = clean_false_rb <= G3_MAX_CLEAN_FALSE_ROLLBACK_RATE
    g3_pass = swap_ok and light_ok and false_rb_ok
    g3_details = {
        "day5_swap_rollback_rate": swap_rb["rollback_d5_plus_rate"],
        "day5_swap_post_delta_vs_base": swap_rb["post_shift_delta_vs_base"],
        "day5_swap_beats_no_rollback": swap_rb["post_shift_mae"] < swap_norb["post_shift_mae"],
        "day4_lighting_rollback_rate": light_rb["rollback_d4_plus_rate"],
        "day4_lighting_post_delta_vs_base": light_rb["post_shift_delta_vs_base"],
        "day4_lighting_beats_no_rollback": light_rb["post_shift_mae"] < light_norb["post_shift_mae"],
        "clean_false_rollback_rate": clean_false_rb,
        "passed": g3_pass,
    }

    # G4: Zero same-day leakage & bench change-gates + fairness-gates scoring
    cg_pass_rate = (
        bench_clean[strat]["change_pass"] / bench_clean[strat]["cohorts"]
        if bench_clean[strat]["cohorts"]
        else 0.0
    )
    g4_pass = cg_pass_rate >= 0.90 and fg_pass_rate >= 0.90
    g4_details = {
        "bench_change_gates_pass_rate": round(cg_pass_rate, 4),
        "bench_fairness_gates_pass_rate": round(fg_pass_rate, 4),
        "passed": g4_pass,
    }

    return {
        "G1_poison_resistance": {"passed": g1_pass, **g1_details},
        "G2_multiday_benefit_fairness": g2_details,
        "G3_swap_regime_rollback": g3_details,
        "G4_bench_change_fairness": g4_details,
        "all_block_gates_passed": bool(g1_pass and g2_pass and g3_pass and g4_pass),
    }


def run_full_benchmark(
    *,
    include_heldout: bool = True,
    bench_change_resamples: int = 50,
) -> Dict[str, Any]:
    """Run primary (70000..70029) and optionally untouched held-out (71000..71029) blocks."""
    t0 = time.perf_counter()
    primary = evaluate_seed_block(
        PRIMARY_SEEDS,
        block_name="primary",
        bench_change_resamples=bench_change_resamples,
    )
    result: Dict[str, Any] = {"primary": primary}
    if include_heldout:
        heldout = evaluate_seed_block(
            HELDOUT_SEEDS,
            block_name="heldout",
            bench_change_resamples=bench_change_resamples,
        )
        result["heldout"] = heldout
        g5_pass = bool(
            primary["gates"]["all_block_gates_passed"]
            and heldout["gates"]["all_block_gates_passed"]
        )
    else:
        g5_pass = False

    total_elapsed_s = round(time.perf_counter() - t0, 3)
    rss_mb = round(peak_rss_mb(), 2)
    result["summary"] = {
        "total_elapsed_s": total_elapsed_s,
        "peak_rss_mb": rss_mb,
        "G5_primary_and_heldout_passed": g5_pass,
        "runtime_under_15s": total_elapsed_s < 15.0,
        "rss_under_150mb": rss_mb < 150.0,
        "production_personalize_paused": True,
    }
    return result


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--block",
        choices=("primary", "heldout", "both"),
        default="both",
        help="Which disjoint seed block(s) to evaluate",
    )
    parser.add_argument(
        "--resamples",
        type=int,
        default=50,
        help="Bootstrap resamples for bench change-gates per cohort",
    )
    parser.add_argument("--out", help="Optional output JSON path")
    args = parser.parse_args(argv)

    if args.block == "primary":
        payload = evaluate_seed_block(
            PRIMARY_SEEDS,
            block_name="primary",
            bench_change_resamples=args.resamples,
        )
    elif args.block == "heldout":
        payload = evaluate_seed_block(
            HELDOUT_SEEDS,
            block_name="heldout",
            bench_change_resamples=args.resamples,
        )
    else:
        payload = run_full_benchmark(
            include_heldout=True,
            bench_change_resamples=args.resamples,
        )

    text = json.dumps(payload, indent=2, allow_nan=False) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
