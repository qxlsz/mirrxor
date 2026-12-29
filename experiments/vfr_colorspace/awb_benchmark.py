"""Offline benchmark runner for smoothed log-channel-ratio AWB step guards.

Run from repository root:
    <venv>/bin/python -m experiments.vfr_colorspace.awb_benchmark
"""
from __future__ import annotations

from collections import Counter
import gc
import json
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from typing import Any

import numpy as np

from macpulse.fixtures import synthetic_ranker_weights
from .awb_guards import (
    AWB_GUARD_PIPELINES,
    AWB_GUARD_V2_PIPELINES,
    preprocess_awb_window,
    run_awb_pipeline,
)
from .awb_streams import (
    AWB_STRESS_SCENARIOS,
    FLUSH_CONTROL_SCENARIOS,
    HUNTING_NOPULSE_SCENARIOS,
    NOISY_CLEAN_ALL_SCENARIOS,
    NOISY_CLEAN_TARGET_SCENARIOS,
    build_awb_benchmark_dataset,
    generate_awb_window,
)
from .boundary_probes import generate_boundary_window
from .preprocessing import balanced_multichannel_weights, score_resampled_rgb
from .streams import HR_GRID, SEEDS_PER_HR, SyntheticWindow


def summarize_awb_scenario(
    rows: list[dict[str, Any]], true_bpms: list[int | None]
) -> dict[str, Any]:
    """Compute exact FAR, AWB false-abstention rate, MAE, within-5-BPM, and reason counts."""
    total = len(rows)
    accepted_rows = [(r, tb) for r, tb in zip(rows, true_bpms) if r["bpm"] is not None]
    n_acc = len(accepted_rows)
    awb_triggers = sum(1 for r in rows if r.get("awb_triggered", False))
    reasons = Counter()
    for r in rows:
        key = "+".join(r["reasons"]) if r["reasons"] else "accepted"
        reasons[key] += 1

    has_truth = all(tb is not None for tb in true_bpms)
    if has_truth:
        errors = np.array([abs(r["bpm"] - tb) for r, tb in accepted_rows], dtype=np.float64)
        mae = float(errors.mean()) if n_acc else None
        within5_cond = float((errors <= 5.0).mean()) if n_acc else None
        within5_uncond = float((errors <= 5.0).sum() / total) if total else 0.0
        bad_accept_rate = float((errors > 5.0).sum() / total) if total else 0.0
        return {
            "total": total,
            "accepted": n_acc,
            "accept_rate": round(n_acc / total, 6),
            "awb_triggers": awb_triggers,
            "awb_trigger_rate": round(awb_triggers / total, 6),
            "mae_bpm": None if mae is None else round(mae, 4),
            "within_5_cond": None if within5_cond is None else round(within5_cond, 6),
            "within_5_uncond": round(within5_uncond, 6),
            "bad_accept_rate": round(bad_accept_rate, 6),
            "reasons": dict(sorted(reasons.items())),
        }
    return {
        "total": total,
        "accepted": n_acc,
        "false_accept_rate": round(n_acc / total, 6),
        "awb_triggers": awb_triggers,
        "awb_trigger_rate": round(awb_triggers / total, 6),
        "reasons": dict(sorted(reasons.items())),
    }


def measure_awb_latency_ms(
    windows: list[SyntheticWindow],
    pipeline: str,
    weights: np.ndarray,
    *,
    warmup: int = 15,
    sample_count: int = 120,
) -> dict[str, float]:
    """Measure GC-isolated CPU and wall-clock p50/p95 latency per window (ms)."""
    subset = windows[:sample_count]
    for w in subset[:warmup]:
        run_awb_pipeline(pipeline, w.times, w.colors, weights=weights)

    gc.collect()
    gc.disable()
    try:
        cpu_prep_ms: list[float] = []
        cpu_total_ms: list[float] = []
        wall_prep_ms: list[float] = []
        wall_total_ms: list[float] = []
        for w in subset:
            c0, t0 = process_time_ns(), perf_counter_ns()
            prep = preprocess_awb_window(pipeline, w.times, w.colors)
            c1, t1 = process_time_ns(), perf_counter_ns()
            if prep.rgb is not None:
                score_resampled_rgb(prep.rgb, weights=weights)
            c2, t2 = process_time_ns(), perf_counter_ns()
            cpu_prep_ms.append((c1 - c0) / 1e6)
            cpu_total_ms.append((c2 - c0) / 1e6)
            wall_prep_ms.append((t1 - t0) / 1e6)
            wall_total_ms.append((t2 - t0) / 1e6)
    finally:
        gc.enable()

    cp50, cp95 = np.percentile(cpu_prep_ms, [50, 95])
    ct50, ct95 = np.percentile(cpu_total_ms, [50, 95])
    wp50, wp95 = np.percentile(wall_prep_ms, [50, 95])
    wt50, wt95 = np.percentile(wall_total_ms, [50, 95])
    return {
        "cpu_prep_p50_ms": round(float(cp50), 4),
        "cpu_prep_p95_ms": round(float(cp95), 4),
        "cpu_total_p50_ms": round(float(ct50), 4),
        "cpu_total_p95_ms": round(float(ct95), 4),
        "wall_prep_p50_ms": round(float(wp50), 4),
        "wall_prep_p95_ms": round(float(wp95), 4),
        "wall_total_p50_ms": round(float(wt50), 4),
        "wall_total_p95_ms": round(float(wt95), 4),
    }


def evaluate_awb_guards(
    dataset: list[SyntheticWindow] | None = None,
    *,
    pipelines: tuple[str, ...] = AWB_GUARD_PIPELINES,
    weights: np.ndarray | None = None,
    measure_timing: bool = True,
) -> dict[str, Any]:
    """Evaluate all AWB guard pipelines across the locked 20-scenario stress matrix."""
    windows = build_awb_benchmark_dataset() if dataset is None else dataset
    w = synthetic_ranker_weights() if weights is None else weights

    by_sc: dict[str, list[SyntheticWindow]] = {}
    for win in windows:
        by_sc.setdefault(win.scenario, []).append(win)

    # Apples-to-apples timing on clean + noisy clean streams so every guard executes in full.
    timing_windows = [
        win
        for win in windows
        if win.scenario in ("control_clean_30fps", "noise_clean_sigma_065")
    ]

    results: dict[str, Any] = {}
    for pipe in pipelines:
        sc_metrics: dict[str, Any] = {}
        for sc, swins in by_sc.items():
            rows = [run_awb_pipeline(pipe, win.times, win.colors, weights=w) for win in swins]
            sc_metrics[sc] = summarize_awb_scenario(rows, [win.true_bpm for win in swins])

        # Pooled metrics directly tied to AWB_GUARD_PROTOCOL.md pass/fail criteria.
        hunt_acc = sum(sc_metrics[s]["accepted"] for s in HUNTING_NOPULSE_SCENARIOS if s in sc_metrics)
        hunt_tot = sum(sc_metrics[s]["total"] for s in HUNTING_NOPULSE_SCENARIOS if s in sc_metrics)
        noisy_trig = sum(
            sc_metrics[s]["awb_triggers"] for s in NOISY_CLEAN_TARGET_SCENARIOS if s in sc_metrics
        )
        noisy_tot = sum(
            sc_metrics[s]["total"] for s in NOISY_CLEAN_TARGET_SCENARIOS if s in sc_metrics
        )
        flush_trig = sum(
            sc_metrics[s]["awb_triggers"] for s in FLUSH_CONTROL_SCENARIOS if s in sc_metrics
        )
        flush_tot = sum(
            sc_metrics[s]["total"] for s in FLUSH_CONTROL_SCENARIOS if s in sc_metrics
        )

        entry: dict[str, Any] = {
            "scenarios": sc_metrics,
            "summary": {
                "hunting_nopulse_accepted": hunt_acc,
                "hunting_nopulse_total": hunt_tot,
                "hunting_nopulse_pooled_far": round(hunt_acc / hunt_tot, 6) if hunt_tot else None,
                "noisy_065_100_awb_triggers": noisy_trig,
                "noisy_065_100_total": noisy_tot,
                "noisy_065_100_false_abstention_rate": (
                    round(noisy_trig / noisy_tot, 6) if noisy_tot else None
                ),
                "sigma_150_false_abstention_rate": (
                    sc_metrics["noise_clean_sigma_150"]["awb_trigger_rate"]
                    if "noise_clean_sigma_150" in sc_metrics
                    else None
                ),
                "low_snr_vfr_false_abstention_rate": (
                    sc_metrics["low_snr_vfr_clean"]["awb_trigger_rate"]
                    if "low_snr_vfr_clean" in sc_metrics
                    else None
                ),
                "flush_pooled_false_abstention_rate": (
                    round(flush_trig / flush_tot, 6) if flush_tot else None
                ),
                "single_roi_glitch_false_abstention_rate": (
                    sc_metrics["single_roi_glitch_clean"]["awb_trigger_rate"]
                    if "single_roi_glitch_clean" in sc_metrics
                    else None
                ),
                "control_clean_within5_uncond": (
                    sc_metrics["control_clean_30fps"]["within_5_uncond"]
                    if "control_clean_30fps" in sc_metrics
                    else None
                ),
                "control_clean_mae_bpm": (
                    sc_metrics["control_clean_30fps"]["mae_bpm"]
                    if "control_clean_30fps" in sc_metrics
                    else None
                ),
            },
        }
        if measure_timing and timing_windows:
            entry["latency"] = measure_awb_latency_ms(timing_windows, pipe, w)
        results[pipe] = entry

    return results


def evaluate_pass_fail(primary: dict[str, Any], secondary: dict[str, Any]) -> dict[str, Any]:
    """Evaluate exact pre-registered pass/fail gates from AWB_GUARD_PROTOCOL.md."""
    base = primary["mac_linear"]
    verdicts: dict[str, Any] = {}
    for pipe, entry in primary.items():
        if pipe == "mac_linear":
            continue
        sc = entry["scenarios"]
        summ = entry["summary"]
        lat = entry["latency"]
        sec_far = 0.0
        if pipe in secondary:
            sec_far = secondary[pipe]["summary"]["hunting_nopulse_pooled_far"] or 0.0

        c1_hunting = (
            summ["hunting_nopulse_accepted"] == 0
            and sec_far == 0.0
            and sc["hunt_with_pulse_decoy"]["bad_accept_rate"] <= 0.02
        )
        c2_noisy = (
            summ["noisy_065_100_false_abstention_rate"] <= 0.01
            and sc["low_snr_vfr_clean"]["awb_trigger_rate"] <= (1.0 / 60.0 + 1e-9)
            and sc["noise_clean_sigma_050"]["awb_trigger_rate"] <= (1.0 / 60.0 + 1e-9)
        )
        # Clean/flushing/noisy coverage preservation vs mac_linear.
        clean_check_sc = (
            "control_clean_30fps",
            "single_roi_glitch_clean",
            "flush_slow_perfusion",
            "flush_fast_ambient_ramp",
            "noise_clean_sigma_050",
            "noise_clean_sigma_065",
            "low_snr_vfr_clean",
        )
        max_w5_drop = max(
            base["scenarios"][s]["within_5_uncond"] - sc[s]["within_5_uncond"]
            for s in clean_check_sc
        )
        max_mae_inc = max(
            (sc[s]["mae_bpm"] or 0.0) - (base["scenarios"][s]["mae_bpm"] or 0.0)
            for s in clean_check_sc
            if sc[s]["mae_bpm"] is not None and base["scenarios"][s]["mae_bpm"] is not None
        )
        c3_preserve = (
            sc["control_clean_30fps"]["awb_triggers"] == 0
            and sc["single_roi_glitch_clean"]["awb_triggers"] == 0
            and sc["flush_slow_perfusion"]["awb_triggers"] <= 1
            and sc["flush_fast_ambient_ramp"]["awb_triggers"] <= 1
            and max_w5_drop <= 0.01 + 1e-9
            and max_mae_inc <= 1e-9
        )
        c4_severe = (
            sc["single_awb_severe_10_20_pulse"]["bad_accept_rate"] == 0.0
            and sc["vfr_plus_awb_step_pulse"]["bad_accept_rate"] == 0.0
            and sc["single_awb_nopulse_3_20"]["false_accept_rate"] <= (1.0 / 60.0 + 1e-9)
        )
        c5_latency = lat["cpu_prep_p50_ms"] < 1.0 and lat["cpu_prep_p95_ms"] < 2.0

        verdicts[pipe] = {
            "pass_all": bool(c1_hunting and c2_noisy and c3_preserve and c4_severe and c5_latency),
            "c1_zero_hunting_far": c1_hunting,
            "c2_noisy_false_abstention_le_1pct": c2_noisy,
            "c3_clean_flush_single_roi_preserve": c3_preserve,
            "c4_severe_step_safety": c4_severe,
            "c5_latency_budget": c5_latency,
            "max_w5_drop_pp": round(max_w5_drop * 100.0, 3),
            "max_mae_inc_bpm": round(max_mae_inc, 4),
        }
    return verdicts


def run_full_awb_benchmark(output_path: Path | None = None) -> dict[str, Any]:
    """Run primary + secondary ranker benchmark and save JSON report."""
    dataset = build_awb_benchmark_dataset()
    primary = evaluate_awb_guards(
        dataset, pipelines=AWB_GUARD_PIPELINES, weights=synthetic_ranker_weights(), measure_timing=True
    )
    secondary = evaluate_awb_guards(
        dataset,
        pipelines=AWB_GUARD_PIPELINES,
        weights=balanced_multichannel_weights(),
        measure_timing=False,
    )
    verdicts = evaluate_pass_fail(primary, secondary)
    payload = {
        "config": {
            "hr_grid": list(HR_GRID),
            "seeds_per_hr": SEEDS_PER_HR,
            "scenarios": list(AWB_STRESS_SCENARIOS),
            "windows_per_scenario": len(HR_GRID) * SEEDS_PER_HR,
            "total_windows_per_pipeline": len(dataset),
            "pipelines": list(AWB_GUARD_PIPELINES),
        },
        "primary_synthetic_ranker": primary,
        "secondary_multichannel_ranker": secondary,
        "pass_fail_verdicts": verdicts,
    }
    if output_path is not None:
        output_path.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n")
    return payload


def _format_report(payload: dict[str, Any]) -> str:
    primary = payload["primary_synthetic_ranker"]
    verdicts = payload["pass_fail_verdicts"]
    lines = []
    header = f"{'Scenario':30s} | " + " | ".join(f"{p[:15]:15s}" for p in AWB_GUARD_PIPELINES)
    lines.append(header)
    lines.append("-" * len(header))
    for sc in AWB_STRESS_SCENARIOS:
        cells = []
        for p in AWB_GUARD_PIPELINES:
            m = primary[p]["scenarios"][sc]
            if "false_accept_rate" in m:
                cells.append(f"FAR{m['false_accept_rate']*100:4.1f}% a{m['awb_triggers']:2d}")
            else:
                mae_s = "--" if m["mae_bpm"] is None else f"{m['mae_bpm']:4.2f}"
                w5_s = f"{m['within_5_uncond']*100:3.0f}%"
                cells.append(f"{mae_s}/{w5_s}/a{m['awb_triggers']:2d}/b{m['bad_accept_rate']*100:2.0f}")
        lines.append(f"{sc:30s} | " + " | ".join(cells))

    lines.append("\n=== Summary & Pass/Fail Verdicts ===")
    for p in AWB_GUARD_PIPELINES:
        s = primary[p]["summary"]
        lat = primary[p]["latency"]
        v = verdicts.get(p, {})
        status = "BASELINE" if p == "mac_linear" else ("PASS" if v.get("pass_all") else "FAIL")
        lines.append(
            f"  {p:24s} [{status:8s}] | "
            f"HuntFAR={s['hunting_nopulse_accepted']:2d}/{s['hunting_nopulse_total']} "
            f"({s['hunting_nopulse_pooled_far']*100:4.1f}%) | "
            f"Noisy0.65-1.0={s['noisy_065_100_awb_triggers']:3d}/{s['noisy_065_100_total']} "
            f"({s['noisy_065_100_false_abstention_rate']*100:4.1f}%) | "
            f"s1.5={s['sigma_150_false_abstention_rate']*100:4.1f}% | "
            f"Flush={s['flush_pooled_false_abstention_rate']*100:4.1f}% | "
            f"prepCPU={lat['cpu_prep_p50_ms']:.3f}/{lat['cpu_prep_p95_ms']:.3f} ms"
        )
    return "\n".join(lines)


def run_v2_validation(output_path: Path | None = None) -> dict[str, Any]:
    """Run pre-registered Iteration 2 evaluation on primary, unseen held-out, and Item 394 b1/b4."""
    primary_ds = build_awb_benchmark_dataset()
    heldout_ds = [
        generate_awb_window(sc, bpm, seed)
        for sc in AWB_STRESS_SCENARIOS
        for bpm in HR_GRID
        for seed in range(100, 120)
    ]  # 20 seeds x 6 HRs = 120 windows/scenario = 2,400 unseen windows!

    w_prim = synthetic_ranker_weights()
    w_sec = balanced_multichannel_weights()

    prim_res = evaluate_awb_guards(
        primary_ds, pipelines=AWB_GUARD_V2_PIPELINES, weights=w_prim, measure_timing=True
    )
    prim_sec = evaluate_awb_guards(
        primary_ds, pipelines=AWB_GUARD_V2_PIPELINES, weights=w_sec, measure_timing=False
    )
    prim_verdicts = evaluate_pass_fail(prim_res, prim_sec)

    held_res = evaluate_awb_guards(
        heldout_ds, pipelines=AWB_GUARD_V2_PIPELINES, weights=w_prim, measure_timing=True
    )
    held_sec = evaluate_awb_guards(
        heldout_ds, pipelines=AWB_GUARD_V2_PIPELINES, weights=w_sec, measure_timing=False
    )
    # Note: heldout has 120 windows/scenario, so <= 1.7% allows <= 2/120; exact rate gates still apply.
    held_verdicts = {}
    base_h = held_res["mac_linear"]
    for pipe in AWB_GUARD_V2_PIPELINES:
        if pipe == "mac_linear":
            continue
        sc = held_res[pipe]["scenarios"]
        summ = held_res[pipe]["summary"]
        lat = held_res[pipe]["latency"]
        sec_far = held_sec[pipe]["summary"]["hunting_nopulse_pooled_far"] or 0.0
        c1 = (
            summ["hunting_nopulse_accepted"] == 0
            and sec_far == 0.0
            and sc["hunt_with_pulse_decoy"]["bad_accept_rate"] <= 0.02
        )
        c2 = (
            summ["noisy_065_100_false_abstention_rate"] <= 0.01
            and sc["low_snr_vfr_clean"]["awb_trigger_rate"] <= 0.017
            and sc["noise_clean_sigma_050"]["awb_trigger_rate"] <= 0.017
        )
        clean_check_sc = (
            "control_clean_30fps",
            "single_roi_glitch_clean",
            "flush_slow_perfusion",
            "flush_fast_ambient_ramp",
            "noise_clean_sigma_050",
            "noise_clean_sigma_065",
            "low_snr_vfr_clean",
        )
        max_w5_drop = max(
            base_h["scenarios"][s]["within_5_uncond"] - sc[s]["within_5_uncond"]
            for s in clean_check_sc
        )
        max_mae_inc = max(
            (sc[s]["mae_bpm"] or 0.0) - (base_h["scenarios"][s]["mae_bpm"] or 0.0)
            for s in clean_check_sc
            if sc[s]["mae_bpm"] is not None and base_h["scenarios"][s]["mae_bpm"] is not None
        )
        c3 = (
            sc["control_clean_30fps"]["awb_triggers"] == 0
            and sc["single_roi_glitch_clean"]["awb_triggers"] == 0
            and sc["flush_slow_perfusion"]["awb_trigger_rate"] <= 0.017
            and sc["flush_fast_ambient_ramp"]["awb_trigger_rate"] <= 0.017
            and max_w5_drop <= 0.01 + 1e-9
            and max_mae_inc <= 1e-9
        )
        c4 = (
            sc["single_awb_severe_10_20_pulse"]["bad_accept_rate"] == 0.0
            and sc["vfr_plus_awb_step_pulse"]["bad_accept_rate"] == 0.0
            and sc["single_awb_nopulse_3_20"]["false_accept_rate"] <= 0.017
        )
        c5 = lat["cpu_prep_p50_ms"] < 1.0 and lat["cpu_prep_p95_ms"] < 2.0
        held_verdicts[pipe] = {
            "pass_all": bool(c1 and c2 and c3 and c4 and c5),
            "c1_zero_hunting_far": c1,
            "c2_noisy_false_abstention_le_1pct": c2,
            "c3_clean_flush_single_roi_preserve": c3,
            "c4_severe_step_safety": c4,
            "c5_latency_budget": c5,
            "max_w5_drop_pp": round(max_w5_drop * 100.0, 3),
            "max_mae_inc_bpm": round(max_mae_inc, 4),
        }

    # Exact Item 394 boundary_probes b1 and b4 direct regression check.
    item394_probes: dict[str, Any] = {}
    for b_sc in ("b1_low_snr_vfr_18_30", "b4_neg_awb_hunting_roi_drift"):
        bwins = [generate_boundary_window(b_sc, bpm, s) for bpm in HR_GRID for s in range(10)]
        item394_probes[b_sc] = {}
        for pipe in ("mac_linear", "awb_proto_1sample", "awb_coherent_v2_dual", "awb_coherent_v2_single"):
            rows = [run_awb_pipeline(pipe, w.times, w.colors, weights=w_prim) for w in bwins]
            item394_probes[b_sc][pipe] = summarize_awb_scenario(rows, [w.true_bpm for w in bwins])

    payload = {
        "config": {
            "pipelines": list(AWB_GUARD_V2_PIPELINES),
            "primary_seeds": "0..9 (60/scenario, 1200 total)",
            "heldout_seeds": "100..119 (120/scenario, 2400 total)",
            "scenarios": list(AWB_STRESS_SCENARIOS),
        },
        "primary_split": {
            "primary_synthetic_ranker": prim_res,
            "secondary_multichannel_ranker": prim_sec,
            "pass_fail_verdicts": prim_verdicts,
        },
        "heldout_split": {
            "primary_synthetic_ranker": held_res,
            "secondary_multichannel_ranker": held_sec,
            "pass_fail_verdicts": held_verdicts,
        },
        "item394_b1_b4_regression": item394_probes,
    }
    if output_path is not None:
        output_path.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n")
    return payload


if __name__ == "__main__":
    import sys

    if "--v2" in sys.argv:
        out_v2 = Path(__file__).resolve().parent / "awb_results_v2.json"
        rep_v2 = run_v2_validation(out_v2)
        for split_name in ("primary_split", "heldout_split"):
            print(f"\n================ {split_name.upper()} ================")
            prim = rep_v2[split_name]["primary_synthetic_ranker"]
            verdicts = rep_v2[split_name]["pass_fail_verdicts"]
            for p in AWB_GUARD_V2_PIPELINES:
                s = prim[p]["summary"]
                lat = prim[p]["latency"]
                v = verdicts.get(p, {})
                status = "BASELINE" if p == "mac_linear" else ("PASS" if v.get("pass_all") else "FAIL")
                print(
                    f"  {p:24s} [{status:8s}] | "
                    f"HuntFAR={s['hunting_nopulse_accepted']:2d}/{s['hunting_nopulse_total']} "
                    f"({s['hunting_nopulse_pooled_far']*100:4.1f}%) | "
                    f"Noisy0.65-1.0={s['noisy_065_100_awb_triggers']:3d}/{s['noisy_065_100_total']} "
                    f"({s['noisy_065_100_false_abstention_rate']*100:4.1f}%) | "
                    f"s1.5={s['sigma_150_false_abstention_rate']*100:4.1f}% | "
                    f"Flush={s['flush_pooled_false_abstention_rate']*100:4.1f}% | "
                    f"prepCPU={lat['cpu_prep_p50_ms']:.3f}/{lat['cpu_prep_p95_ms']:.3f} ms"
                )
        print("\n================ ITEM 394 B1/B4 DIRECT CHECK ================")
        for b_sc, block in rep_v2["item394_b1_b4_regression"].items():
            print(f"[{b_sc}]")
            for p, m in block.items():
                if "false_accept_rate" in m:
                    print(f"  {p:24s}: FAR={m['false_accept_rate']*100:5.1f}% ({m['accepted']}/{m['total']}) awb_trig={m['awb_triggers']}/{m['total']}")
                else:
                    print(f"  {p:24s}: acc={m['accepted']}/{m['total']} w5={m['within_5_uncond']*100:5.1f}% awb_trig={m['awb_triggers']}/{m['total']}")
        print(f"\nSaved V2 JSON report to {out_v2}")
    else:
        out_file = Path(__file__).resolve().parent / "awb_results.json"
        rep = run_full_awb_benchmark(out_file)
        print(_format_report(rep))
        print(f"\nSaved full JSON report to {out_file}")
