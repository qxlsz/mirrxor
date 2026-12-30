"""Single-threaded pure-stdlib runner for the preregistered Flicker Veto V1-V4 benchmark."""

from __future__ import annotations

import argparse
import json
import os
import resource
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

from .dsp import SpectralBasis
from .simulator import build_preregistered_scenarios, simulate_window
from .veto import (
    CALIBRATED_CONFIG,
    UNIFIED_FLOOR_CONFIG,
    VERBATIM_CONFIG,
    VetoConfig,
    apply_veto_config,
    prepare_window_evaluations,
)

MANDATORY_TMP_ROOT = "/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp"
MANDATORY_THREAD_ENVS = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
)


def _enforce_runtime_env() -> None:
    """Ensure single-threaded env vars and temp dir routing."""
    for key in MANDATORY_THREAD_ENVS:
        os.environ.setdefault(key, "1")
    os.environ.setdefault("TMPDIR", MANDATORY_TMP_ROOT)
    os.environ.setdefault("PYTHONPYCACHEPREFIX", f"{MANDATORY_TMP_ROOT}/pycache")


def _rss_mb() -> float:
    # macOS ru_maxrss is in bytes; Linux is in kilobytes.
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return ru / (1024.0 * 1024.0)
    return ru / 1024.0


def run_benchmark(n_seeds: int = 20, seed_offset: int = 1000) -> Dict[str, Any]:
    _enforce_runtime_env()
    t0 = time.perf_counter()

    basis = SpectralBasis(n_rows=32)
    scenarios = build_preregistered_scenarios()

    v1_only_cfg = VetoConfig(enable_v1=True, enable_v2=False, enable_v3=False, enable_v4_tightening=True)
    v1_floor_only_cfg = VetoConfig(
        enable_v1=True,
        enable_v2=False,
        enable_v3=False,
        enable_v4_tightening=True,
        v1_rms_floor_nominal=0.0015,
        v1_rms_floor_vfr=0.0010,
    )
    v2_only_cfg = VetoConfig(
        enable_v1=False, enable_v2=True, enable_v3=False, enable_v4_tightening=True, v2_bilateral_guard=True
    )
    v3_only_cfg = VetoConfig(
        enable_v1=False,
        enable_v2=False,
        enable_v3=True,
        enable_v4_tightening=True,
        v3_ratio_nominal=16.0,
        v3_ratio_vfr=13.5,
        v3_rms_floor_nominal=0.0015,
        v3_rms_floor_vfr=0.0010,
    )

    methods = (
        "unguarded_pos",
        "unguarded_chrom",
        "naive_bg_sub",
        "veto_v1_v4_verbatim",
        "veto_v1_v4_calibrated",
        "veto_v1_v4_unified_s2",
        "ablation_v1_only",
        "ablation_v1_floor",
        "ablation_v2_only",
        "ablation_v3_only",
    )

    per_scenario: List[Dict[str, Any]] = []
    # Aggregate group counters per method.
    agg: Dict[str, Dict[str, Any]] = {
        m: {
            "flicker_n": 0,
            "flicker_accepts": 0,
            "contam_n": 0,
            "contam_wrong_accepts": 0,
            "contam_vetoed": 0,
            "clean_n": 0,
            "clean_base_accepts": 0,
            "clean_accepts": 0,
            "clean_false_vetoes": 0,
            "clean_abs_errs": [],
        }
        for m in methods
    }

    for sc_idx, spec in enumerate(scenarios):
        sc_stats: Dict[str, Dict[str, Any]] = {
            m: {
                "n": 0,
                "accepted": 0,
                "wrong_bpm_accepted": 0,
                "false_vetoed": 0,
                "abs_errs": [],
                "reason_counts": {},
                "vfr_danger_count": 0,
            }
            for m in methods
        }

        for s in range(n_seeds):
            trial_seed = seed_offset + sc_idx * 100 + s
            win = simulate_window(spec, seed=trial_seed)
            pos_res, chr_res, nbg_res, ctx = prepare_window_evaluations(win, basis)

            res_map = {
                "unguarded_pos": pos_res,
                "unguarded_chrom": chr_res,
                "naive_bg_sub": nbg_res,
                "veto_v1_v4_verbatim": apply_veto_config(ctx, VERBATIM_CONFIG),
                "veto_v1_v4_calibrated": apply_veto_config(ctx, CALIBRATED_CONFIG),
                "veto_v1_v4_unified_s2": apply_veto_config(ctx, UNIFIED_FLOOR_CONFIG),
                "ablation_v1_only": apply_veto_config(ctx, v1_only_cfg),
                "ablation_v1_floor": apply_veto_config(ctx, v1_floor_only_cfg),
                "ablation_v2_only": apply_veto_config(ctx, v2_only_cfg),
                "ablation_v3_only": apply_veto_config(ctx, v3_only_cfg),
            }
            base_pos_accepted = res_map["unguarded_pos"].bpm is not None

            for m in methods:
                res = res_map[m]
                st = sc_stats[m]
                ag = agg[m]
                st["n"] += 1
                accepted = res.bpm is not None
                if accepted:
                    st["accepted"] += 1
                for r in res.reasons:
                    st["reason_counts"][r] = st["reason_counts"].get(r, 0) + 1
                if res.metadata.get("vfr_danger"):
                    st["vfr_danger_count"] += 1

                if spec.group == "flicker_only":
                    ag["flicker_n"] += 1
                    if accepted:
                        ag["flicker_accepts"] += 1
                elif spec.group == "contaminated":
                    ag["contam_n"] += 1
                    assert win.true_hr_bpm is not None
                    if accepted:
                        err = abs(res.bpm - win.true_hr_bpm)  # type: ignore[operator]
                        st["abs_errs"].append(err)
                        if err > 5.0:
                            st["wrong_bpm_accepted"] += 1
                            ag["contam_wrong_accepts"] += 1
                    else:
                        ag["contam_vetoed"] += 1
                elif spec.group == "clean_pulse":
                    ag["clean_n"] += 1
                    if base_pos_accepted:
                        ag["clean_base_accepts"] += 1
                    if accepted:
                        assert win.true_hr_bpm is not None
                        err = abs(res.bpm - win.true_hr_bpm)  # type: ignore[operator]
                        st["abs_errs"].append(err)
                        ag["clean_accepts"] += 1
                        ag["clean_abs_errs"].append(err)
                    elif base_pos_accepted:
                        st["false_vetoed"] += 1
                        ag["clean_false_vetoes"] += 1

        sc_row: Dict[str, Any] = {
            "scenario_id": spec.scenario_id,
            "group": spec.group,
            "description": spec.description,
            "methods": {},
        }
        for m in methods:
            st = sc_stats[m]
            n = st["n"]
            mae = sum(st["abs_errs"]) / len(st["abs_errs"]) if st["abs_errs"] else None
            sc_row["methods"][m] = {
                "n": n,
                "accepted": st["accepted"],
                "accept_rate": round(st["accepted"] / n, 4),
                "wrong_bpm_accepted": st["wrong_bpm_accepted"],
                "wrong_bpm_rate": round(st["wrong_bpm_accepted"] / n, 4),
                "false_vetoed": st["false_vetoed"],
                "fvr_rate": round(st["false_vetoed"] / n, 4),
                "mae_bpm": round(mae, 3) if mae is not None else None,
                "vfr_danger_count": st["vfr_danger_count"],
                "reasons": st["reason_counts"],
            }
        per_scenario.append(sc_row)

    wall_s = time.perf_counter() - t0
    rss_mb = _rss_mb()

    summary: Dict[str, Any] = {}
    for m in methods:
        ag = agg[m]
        far_f = ag["flicker_accepts"] / ag["flicker_n"] if ag["flicker_n"] else 0.0
        far_c = ag["contam_wrong_accepts"] / ag["contam_n"] if ag["contam_n"] else 0.0
        fvr_denom = ag["clean_base_accepts"] if ag["clean_base_accepts"] else ag["clean_n"]
        fvr = ag["clean_false_vetoes"] / fvr_denom if fvr_denom else 0.0
        mae = (
            sum(ag["clean_abs_errs"]) / len(ag["clean_abs_errs"])
            if ag["clean_abs_errs"]
            else None
        )
        summary[m] = {
            "flicker_only_far": round(far_f, 4),
            "flicker_only_accepts": f"{ag['flicker_accepts']}/{ag['flicker_n']}",
            "contaminated_wrong_far": round(far_c, 4),
            "contaminated_wrong_accepts": f"{ag['contam_wrong_accepts']}/{ag['contam_n']}",
            "clean_fvr": round(fvr, 4),
            "clean_false_vetoes": f"{ag['clean_false_vetoes']}/{fvr_denom}",
            "clean_yield": f"{ag['clean_accepts']}/{ag['clean_n']}",
            "clean_mae_bpm": round(mae, 3) if mae is not None else None,
        }

    def _eval_gates(s: Dict[str, Any]) -> Dict[str, bool]:
        return {
            "FAR_flicker_le_1pct": s["flicker_only_far"] <= 0.01,
            "FAR_contaminated_le_2pct": s["contaminated_wrong_far"] <= 0.02,
            "FVR_clean_le_2pct": s["clean_fvr"] <= 0.02,
            "MAE_clean_le_2bpm": (s["clean_mae_bpm"] is not None) and (s["clean_mae_bpm"] <= 2.0),
            "wall_time_lt_15s": wall_s < 15.0,
            "peak_ram_lt_100mb": rss_mb < 100.0,
        }

    gates_prereg_cal = _eval_gates(summary["veto_v1_v4_calibrated"])
    gates_unified_s2 = _eval_gates(summary["veto_v1_v4_unified_s2"])

    return {
        "benchmark": "row_aligned_led_pwm_flicker_veto_v1_v4",
        "seed_offset": seed_offset,
        "n_scenarios": len(scenarios),
        "n_seeds": n_seeds,
        "total_trials": len(scenarios) * n_seeds,
        "runtime": {
            "wall_s": round(wall_s, 3),
            "process_max_rss_mb": round(rss_mb, 2),
            "single_threaded_env": {k: os.environ.get(k) for k in MANDATORY_THREAD_ENVS},
        },
        "gates_prereg_calibrated": gates_prereg_cal,
        "gates_unified_stage2": gates_unified_s2,
        "all_gates_passed_prereg_calibrated": all(gates_prereg_cal.values()),
        "all_gates_passed_unified_stage2": all(gates_unified_s2.values()),
        "summary": summary,
        "scenarios": per_scenario,
    }


def _print_report(report: Dict[str, Any]) -> None:
    rt = report["runtime"]
    print(
        f"Benchmark complete: {report['total_trials']} trials "
        f"({report['n_scenarios']} scenarios x {report['n_seeds']} seeds) "
        f"in {rt['wall_s']:.2f} s | process max RSS {rt['process_max_rss_mb']:.2f} MB"
    )
    print("\n=== Aggregate Comparison ===")
    hdr = f"{'Method':<24} {'FAR(Flicker)':>14} {'FAR(Contam)':>13} {'FVR(Clean)':>12} {'Clean Yield':>12} {'Clean MAE':>10}"
    print(hdr)
    print("-" * len(hdr))
    for m, s in report["summary"].items():
        mae_str = f"{s['clean_mae_bpm']:.2f} BPM" if s["clean_mae_bpm"] is not None else "n/a"
        print(
            f"{m:<24} "
            f"{100*s['flicker_only_far']:5.1f}% ({s['flicker_only_accepts']:>6}) "
            f"{100*s['contaminated_wrong_far']:5.1f}% ({s['contaminated_wrong_accepts']:>4}) "
            f"{100*s['clean_fvr']:5.1f}% ({s['clean_false_vetoes']:>4}) "
            f"{s['clean_yield']:>10} "
            f"{mae_str:>10}"
        )

    print("\n=== Per-Scenario Breakdown (Accept Rate %; Clean shows FVR %) ===")
    shdr = f"{'Scenario':<38} {'Group':<12} {'POS':>5} {'CHR':>5} {'NBG':>5} {'Verb':>5} {'Cal':>5} {'Unif':>5} {'V1f':>5} {'V2':>5} {'V3':>5}"
    print(shdr)
    print("-" * len(shdr))
    for sc in report["scenarios"]:
        ms = sc["methods"]
        col_keys = (
            "unguarded_pos", "unguarded_chrom", "naive_bg_sub",
            "veto_v1_v4_verbatim", "veto_v1_v4_calibrated", "veto_v1_v4_unified_s2",
            "ablation_v1_floor", "ablation_v2_only", "ablation_v3_only",
        )
        if sc["group"] == "clean_pulse":
            vals = [100.0 * ms[k]["fvr_rate"] for k in col_keys]
        elif sc["group"] == "contaminated":
            vals = [100.0 * ms[k]["wrong_bpm_rate"] for k in col_keys]
        else:
            vals = [100.0 * ms[k]["accept_rate"] for k in col_keys]
        print(
            f"{sc['scenario_id']:<38} {sc['group']:<12} "
            f"{vals[0]:4.0f}% {vals[1]:4.0f}% {vals[2]:4.0f}% "
            f"{vals[3]:4.0f}% {vals[4]:4.0f}% {vals[5]:4.0f}% "
            f"{vals[6]:4.0f}% {vals[7]:4.0f}% {vals[8]:4.0f}%"
        )

    print("\n=== Preregistered Gates (veto_v1_v4_calibrated — preregistered V2+V3 fixes) ===")
    for k, ok in report["gates_prereg_calibrated"].items():
        print(f"  {k}: {'PASS' if ok else 'FAIL'}")
    print("\n=== Stage-2 Unified-Floor Gates (veto_v1_v4_unified_s2 — adds V1 RMS floor) ===")
    for k, ok in report["gates_unified_stage2"].items():
        print(f"  {k}: {'PASS' if ok else 'FAIL'}")
    print(f"STAGE-2 OVERALL: {'ALL GATES PASSED' if report['all_gates_passed_unified_stage2'] else 'GATE FAILURE'}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Flicker Veto V1-V4 synthetic benchmark.")
    parser.add_argument("--seeds", type=int, default=20, help="Seeds per scenario (default: 20)")
    parser.add_argument("--seed-offset", type=int, default=1000, help="Base seed offset (default: 1000)")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent / "results.json",
        help="Path to write JSON results (allow_nan=False)",
    )
    args = parser.parse_args()
    report = run_benchmark(n_seeds=args.seeds, seed_offset=args.seed_offset)
    _print_report(report)
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(f"\nWrote JSON results to {args.out}")
    return 0 if report["all_gates_passed_unified_stage2"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
