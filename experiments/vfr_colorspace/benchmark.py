"""Offline benchmark runner for cross-device VFR, burst-drop, colorspace, and AWB evaluation.

Run from repository root:
    <venv>/bin/python -m experiments.vfr_colorspace.benchmark
"""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from typing import Any

import numpy as np

from macpulse.fixtures import synthetic_ranker_weights
from .preprocessing import (
    CANDIDATE_PIPELINES,
    balanced_multichannel_weights,
    preprocess_window,
    run_pipeline,
    score_resampled_rgb,
)
from .streams import (
    ALL_SCENARIOS,
    HR_GRID,
    SEEDS_PER_HR,
    SyntheticWindow,
    build_benchmark_dataset,
)

CLEAN_VFR_SCENARIOS = (
    "control_30fps",
    "vfr_drift_18_30",
    "vfr_low_steady_20",
    "jitter_periodic",
    "jitter_random",
    "device_composite_usb_iphone",
)
SEVERE_PULSE_SCENARIOS = (
    "burst_drop_sub_200_500ms",
    "burst_drop_severe_600_800ms",
    "awb_step_mild_moderate",
    "awb_step_severe",
    "neg_awb_plus_burst_severe",
)
NOPULSE_SCENARIOS = (
    "neg_awb_step_noise",
    "neg_burst_drop_corrupted",
)


def summarize_scenario(rows: list[dict[str, Any]], true_bpms: list[int | None]) -> dict[str, Any]:
    """Compute exact MAE, within-5-BPM, coverage, FAR, and rejection breakdown."""
    total = len(rows)
    accepted_rows = [(r, tb) for r, tb in zip(rows, true_bpms) if r["bpm"] is not None]
    n_acc = len(accepted_rows)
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
        "reasons": dict(sorted(reasons.items())),
    }


def measure_latency_ms(
    windows: list[SyntheticWindow],
    pipeline: str,
    weights: np.ndarray,
    *,
    warmup: int = 10,
    sample_count: int = 120,
) -> dict[str, float]:
    """Measure median (p50) and p95 per-window preprocessing and total latency in ms.

    Records both process CPU time (immune to host multi-process scheduling) and
    wall-clock time.
    """
    subset = windows[:sample_count]
    for w in subset[:warmup]:
        run_pipeline(pipeline, w.times, w.colors, uniform_colors=w.uniform_colors, weights=weights)

    cpu_prep_ms: list[float] = []
    cpu_total_ms: list[float] = []
    wall_prep_ms: list[float] = []
    wall_total_ms: list[float] = []
    for w in subset:
        c0, t0 = process_time_ns(), perf_counter_ns()
        prep = preprocess_window(pipeline, w.times, w.colors, uniform_colors=w.uniform_colors)
        c1, t1 = process_time_ns(), perf_counter_ns()
        if prep.rgb is not None:
            score_resampled_rgb(prep.rgb, weights=weights)
        c2, t2 = process_time_ns(), perf_counter_ns()
        cpu_prep_ms.append((c1 - c0) / 1e6)
        cpu_total_ms.append((c2 - c0) / 1e6)
        wall_prep_ms.append((t1 - t0) / 1e6)
        wall_total_ms.append((t2 - t0) / 1e6)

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


def evaluate_all(
    dataset: list[SyntheticWindow] | None = None,
    *,
    pipelines: tuple[str, ...] = CANDIDATE_PIPELINES,
    weights: np.ndarray | None = None,
    measure_timing: bool = True,
) -> dict[str, Any]:
    """Evaluate all candidate pipelines across all scenarios."""
    windows = build_benchmark_dataset() if dataset is None else dataset
    w = synthetic_ranker_weights() if weights is None else weights

    by_scenario: dict[str, list[SyntheticWindow]] = {}
    for win in windows:
        by_scenario.setdefault(win.scenario, []).append(win)

    results: dict[str, Any] = {}
    # Use clean/VFR windows for apples-to-apples latency benchmarking so every pipeline
    # executes the full resampling + scoring path.
    timing_windows = [win for win in windows if win.scenario in ("control_30fps", "vfr_drift_18_30")]

    for pipe in pipelines:
        scenario_metrics: dict[str, Any] = {}
        for scenario, swins in by_scenario.items():
            rows = [
                run_pipeline(
                    pipe,
                    win.times,
                    win.colors,
                    uniform_colors=win.uniform_colors,
                    weights=w,
                )
                for win in swins
            ]
            scenario_metrics[scenario] = summarize_scenario(
                rows, [win.true_bpm for win in swins]
            )

        # Aggregate summary metrics matching PROTOCOL.md pass/fail criteria.
        clean_within5 = [
            scenario_metrics[s]["within_5_uncond"]
            for s in CLEAN_VFR_SCENARIOS
            if s in scenario_metrics
        ]
        clean_maes = [
            scenario_metrics[s]["mae_bpm"]
            for s in CLEAN_VFR_SCENARIOS
            if s in scenario_metrics and scenario_metrics[s]["mae_bpm"] is not None
        ]
        severe_bad = [
            scenario_metrics[s]["bad_accept_rate"]
            for s in SEVERE_PULSE_SCENARIOS
            if s in scenario_metrics
        ]
        severe_acc = [
            scenario_metrics[s]["accept_rate"]
            for s in SEVERE_PULSE_SCENARIOS
            if s in scenario_metrics
        ]
        nopulse_far = [
            scenario_metrics[s]["false_accept_rate"]
            for s in NOPULSE_SCENARIOS
            if s in scenario_metrics
        ]

        entry: dict[str, Any] = {
            "scenarios": scenario_metrics,
            "summary": {
                "clean_vfr_min_within5_uncond": round(min(clean_within5), 6) if clean_within5 else None,
                "clean_vfr_mean_within5_uncond": round(float(np.mean(clean_within5)), 6) if clean_within5 else None,
                "clean_vfr_max_mae_bpm": round(max(clean_maes), 4) if clean_maes else None,
                "severe_pulse_max_bad_accept": round(max(severe_bad), 6) if severe_bad else None,
                "severe_pulse_mean_bad_accept": round(float(np.mean(severe_bad)), 6) if severe_bad else None,
                "severe_pulse_mean_accept": round(float(np.mean(severe_acc)), 6) if severe_acc else None,
                "nopulse_max_far": round(max(nopulse_far), 6) if nopulse_far else None,
                "nopulse_mean_far": round(float(np.mean(nopulse_far)), 6) if nopulse_far else None,
            },
        }
        if measure_timing and timing_windows:
            entry["latency"] = measure_latency_ms(timing_windows, pipe, w)
        results[pipe] = entry
    return results


def run_full_benchmark(output_path: Path | None = None) -> dict[str, Any]:
    """Run primary (synthetic_ranker_weights) + secondary (balanced multichannel) benchmark."""
    dataset = build_benchmark_dataset()
    primary = evaluate_all(dataset, weights=synthetic_ranker_weights(), measure_timing=True)
    secondary = evaluate_all(
        dataset,
        pipelines=("mac_linear", "mono_cubic", "awb_guard_linear", "awb_guard_color_norm"),
        weights=balanced_multichannel_weights(),
        measure_timing=False,
    )
    payload = {
        "config": {
            "hr_grid": list(HR_GRID),
            "seeds_per_hr": SEEDS_PER_HR,
            "scenarios": list(ALL_SCENARIOS),
            "windows_per_scenario": len(HR_GRID) * SEEDS_PER_HR,
            "total_windows_per_pipeline": len(dataset),
        },
        "primary_synthetic_ranker": primary,
        "secondary_multichannel_ranker": secondary,
    }
    if output_path is not None:
        output_path.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n")
    return payload


def _format_table(primary: dict[str, Any]) -> str:
    lines = []
    header = f"{'Scenario':30s} | " + " | ".join(f"{p[:14]:14s}" for p in CANDIDATE_PIPELINES)
    lines.append(header)
    lines.append("-" * len(header))
    for scenario in ALL_SCENARIOS:
        cells = []
        for pipe in CANDIDATE_PIPELINES:
            m = primary[pipe]["scenarios"][scenario]
            if "false_accept_rate" in m:
                cells.append(f"FAR {m['false_accept_rate']*100:5.1f}%   ")
            else:
                mae_s = "--" if m["mae_bpm"] is None else f"{m['mae_bpm']:4.2f}"
                w5_s = f"{m['within_5_uncond']*100:4.0f}%"
                bad_s = f"{m['bad_accept_rate']*100:3.0f}%"
                cells.append(f"{mae_s:>4s}/{w5_s:>4s}/b{bad_s:>3s}")
        lines.append(f"{scenario:30s} | " + " | ".join(cells))
    return "\n".join(lines)


if __name__ == "__main__":
    out_file = Path(__file__).resolve().parent / "results.json"
    report = run_full_benchmark(out_file)
    print(_format_table(report["primary_synthetic_ranker"]))
    print("\nLatency (ms per window, CPU p50 / p95):")
    for pipe in CANDIDATE_PIPELINES:
        lat = report["primary_synthetic_ranker"][pipe]["latency"]
        print(
            f"  {pipe:22s}: prep={lat['cpu_prep_p50_ms']:.3f}/{lat['cpu_prep_p95_ms']:.3f} ms, "
            f"total={lat['cpu_total_p50_ms']:.3f}/{lat['cpu_total_p95_ms']:.3f} ms"
        )
    print(f"\nSaved full JSON report to {out_file}")
