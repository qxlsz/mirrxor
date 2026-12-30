"""Runner for the label-free anatomical multi-ROI quality weighting synthetic benchmark.

Enforces single-threaded execution, cache/temp isolation under
/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp, wall-time (<10 s) and RAM (<100 MB) budgets,
and automatically scores locked Gates G1-G5 and Predictions P1-P6.
"""
from __future__ import annotations

import json
import os
import resource
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

TMP_ROOT = "/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp"
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ[_var] = "1"
os.environ["TMPDIR"] = TMP_ROOT
os.environ["TEMP"] = TMP_ROOT
os.environ["TMP"] = TMP_ROOT

_THIS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _THIS_DIR.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from experiments.multi_roi_weight.estimators import (
    TILE_NAMES,
    EstimateResult,
    estimate_soft_quality_7tile,
    evaluate_all_methods,
)
from experiments.multi_roi_weight.synth import N_SEEDS_DEFAULT, SCENARIOS, Trial, iter_dataset

METHOD_NAMES: Tuple[str, ...] = (
    "uniform_3roi",
    "hard_best_roi",
    "soft_snr_only",
    "soft_quality_7tile",
)


@dataclass(frozen=True)
class TrialMeta:
    scenario_id: str
    group: str
    seed: int
    hr_true: Optional[float]
    f_decoy: Optional[float]
    corrupted_tiles: Tuple[int, ...]
    decoy_tile: Optional[int]


def _peak_rss_mb() -> float:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports ru_maxrss in bytes; Linux reports kilobytes.
    if sys.platform == "darwin":
        return rss / (1024.0 * 1024.0)
    return rss / 1024.0


def _summarize_bucket(rows: List[Tuple[TrialMeta, EstimateResult]]) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"n": 0}
    has_pulse = rows[0][0].hr_true is not None
    acc = [(t, r) for t, r in rows if r.bpm is not None]
    n_acc = len(acc)
    accept_rate = n_acc / n

    out: Dict[str, Any] = {
        "n": n,
        "n_accepted": n_acc,
        "accept_rate": round(accept_rate, 4),
    }

    if has_pulse:
        w5 = [t for t, r in acc if abs(r.bpm - t.hr_true) <= 5.0]  # type: ignore[operator]
        wrong = [t for t, r in acc if abs(r.bpm - t.hr_true) > 5.0]  # type: ignore[operator]
        out["n_within_5"] = len(w5)
        out["yield_w5"] = round(len(w5) / n, 4)
        out["wrong_acc_rate"] = round(len(wrong) / n, 4)
        if n_acc > 0:
            errs = [abs(r.bpm - t.hr_true) for t, r in acc]  # type: ignore[operator]
            out["mae_acc"] = round(sum(errs) / n_acc, 3)
        else:
            out["mae_acc"] = None
        if rows[0][0].f_decoy is not None:
            decoy_locks = [
                t for t, r in acc if t.f_decoy is not None and abs(r.bpm - t.f_decoy) <= 5.0  # type: ignore[operator]
            ]
            out["n_decoy_lock"] = len(decoy_locks)
            out["decoy_lock_rate"] = round(len(decoy_locks) / n, 4)
    else:
        out["far"] = round(n_acc / n, 4)

    corrupted_ws = [
        sum(r.weights[k] for k in t.corrupted_tiles)
        for t, r in rows
        if t.corrupted_tiles
    ]
    if corrupted_ws:
        out["mean_corrupted_weight"] = round(sum(corrupted_ws) / len(corrupted_ws), 4)
    decoy_ws = [r.weights[t.decoy_tile] for t, r in rows if t.decoy_tile is not None]
    if decoy_ws:
        out["mean_decoy_weight"] = round(sum(decoy_ws) / len(decoy_ws), 4)

    return out


def run_benchmark(n_seeds: int = N_SEEDS_DEFAULT) -> Dict[str, Any]:
    os.makedirs(TMP_ROOT, exist_ok=True)
    t0 = time.perf_counter()
    gen_s = 0.0
    eval_s = 0.0

    per_scenario: Dict[str, Dict[str, List[Tuple[TrialMeta, EstimateResult]]]] = {
        sid: {m: [] for m in METHOD_NAMES} for sid, _ in SCENARIOS
    }
    latency_samples: List[Trial] = []
    n_trials = 0

    it = iter_dataset(n_seeds=n_seeds)
    while True:
        tg0 = time.perf_counter()
        try:
            trial = next(it)
        except StopIteration:
            break
        tg1 = time.perf_counter()
        gen_s += tg1 - tg0

        te0 = time.perf_counter()
        res_map = evaluate_all_methods(trial.tiles_rgb)
        te1 = time.perf_counter()
        eval_s += te1 - te0

        meta = TrialMeta(
            scenario_id=trial.scenario_id,
            group=trial.group,
            seed=trial.seed,
            hr_true=trial.hr_true,
            f_decoy=trial.f_decoy,
            corrupted_tiles=trial.corrupted_tiles,
            decoy_tile=trial.decoy_tile,
        )
        for m in METHOD_NAMES:
            per_scenario[trial.scenario_id][m].append((meta, res_map[m]))

        if trial.seed == 0:
            latency_samples.append(trial)
        n_trials += 1

    wall_s = time.perf_counter() - t0

    # Standalone single-window latency measurement across 1 representative trial per scenario (9 windows).
    ts0 = time.perf_counter()
    for trial in latency_samples:
        estimate_soft_quality_7tile(trial.tiles_rgb)
    ts1 = time.perf_counter()
    soft_ms_per_window = ((ts1 - ts0) / max(1, len(latency_samples))) * 1000.0
    peak_mb = _peak_rss_mb()

    scenario_summary: Dict[str, Dict[str, Any]] = {}
    for sid, _ in SCENARIOS:
        scenario_summary[sid] = {
            m: _summarize_bucket(per_scenario[sid][m]) for m in METHOD_NAMES
        }

    group_defs = {
        "partial_occlusion": (
            "S02_half_face_window_shadow",
            "S03_specular_glare_eyeglass_rim",
            "S04_single_cheek_jaw_smile_motion",
        ),
        "dark_skin": (
            "S05_fitzpatrick_v_vi_dark_skin",
            "S06_fitzpatrick_v_vi_plus_shadow",
        ),
        "clean": ("S01_clean_fitzpatrick_ii_iii",),
        "decoy_pulse": ("S07_decoy_flicker_plus_pulse",),
        "decoy_null": ("S08_decoy_flicker_no_pulse",),
        "noise_null": ("S09_clean_noise_only_null",),
    }
    group_summary: Dict[str, Dict[str, Any]] = {}
    for gname, sids in group_defs.items():
        group_summary[gname] = {}
        for m in METHOD_NAMES:
            combined: List[Tuple[TrialMeta, EstimateResult]] = []
            for sid in sids:
                combined.extend(per_scenario[sid][m])
            group_summary[gname][m] = _summarize_bucket(combined)

    po_sq = group_summary["partial_occlusion"]["soft_quality_7tile"]["yield_w5"]
    po_u3 = group_summary["partial_occlusion"]["uniform_3roi"]["yield_w5"]
    g1_pass = (po_sq >= 0.85) and ((po_sq - po_u3) >= 0.15)

    ds_sq = group_summary["dark_skin"]["soft_quality_7tile"]["yield_w5"]
    ds_u3 = group_summary["dark_skin"]["uniform_3roi"]["yield_w5"]
    ds_hb = group_summary["dark_skin"]["hard_best_roi"]["yield_w5"]
    g2_pass = (ds_sq >= 0.75) and ((ds_sq - ds_u3) >= 0.10) and ((ds_sq - ds_hb) >= 0.25)

    s8_sq_far = scenario_summary["S08_decoy_flicker_no_pulse"]["soft_quality_7tile"]["far"]
    s8_u3_far = scenario_summary["S08_decoy_flicker_no_pulse"]["uniform_3roi"]["far"]
    s7_sq_lock = scenario_summary["S07_decoy_flicker_plus_pulse"]["soft_quality_7tile"]["decoy_lock_rate"]
    s7_sq_y5 = scenario_summary["S07_decoy_flicker_plus_pulse"]["soft_quality_7tile"]["yield_w5"]
    g3_pass = (
        (s8_sq_far <= (1.0 / n_seeds) + 1e-9)
        and (s8_sq_far <= s8_u3_far + 1e-9)
        and (s7_sq_lock <= (1.0 / n_seeds) + 1e-9)
        and (s7_sq_y5 >= 0.85)
    )

    s1_sq_y5 = scenario_summary["S01_clean_fitzpatrick_ii_iii"]["soft_quality_7tile"]["yield_w5"]
    s1_sq_mae = scenario_summary["S01_clean_fitzpatrick_ii_iii"]["soft_quality_7tile"]["mae_acc"]
    s1_u3_y5 = scenario_summary["S01_clean_fitzpatrick_ii_iii"]["uniform_3roi"]["yield_w5"]
    s9_sq_far = scenario_summary["S09_clean_noise_only_null"]["soft_quality_7tile"]["far"]
    g4_pass = (
        (s1_sq_y5 >= (n_seeds - 1) / n_seeds - 1e-9)
        and (s1_sq_mae is not None and s1_sq_mae <= 1.5)
        and ((s1_u3_y5 - s1_sq_y5) <= (1.0 / n_seeds) + 1e-9)
        and (s9_sq_far <= (1.0 / n_seeds) + 1e-9)
    )

    g5_pass = (wall_s < 10.0) and (peak_mb < 100.0)

    gates = {
        "G1_partial_occlusion_lift": {
            "pass": g1_pass,
            "soft_quality_yield_w5": po_sq,
            "uniform_3roi_yield_w5": po_u3,
            "lift_pp": round((po_sq - po_u3) * 100.0, 2),
        },
        "G2_dark_skin_lift": {
            "pass": g2_pass,
            "soft_quality_yield_w5": ds_sq,
            "uniform_3roi_yield_w5": ds_u3,
            "hard_best_roi_yield_w5": ds_hb,
            "lift_vs_uniform_pp": round((ds_sq - ds_u3) * 100.0, 2),
            "lift_vs_hard_best_pp": round((ds_sq - ds_hb) * 100.0, 2),
        },
        "G3_adversarial_flicker_safety": {
            "pass": g3_pass,
            "S08_soft_quality_far": s8_sq_far,
            "S08_uniform_3roi_far": s8_u3_far,
            "S07_soft_quality_decoy_lock_rate": s7_sq_lock,
            "S07_soft_quality_yield_w5": s7_sq_y5,
        },
        "G4_clean_and_noise_null": {
            "pass": g4_pass,
            "S01_soft_quality_yield_w5": s1_sq_y5,
            "S01_soft_quality_mae_acc": s1_sq_mae,
            "S01_uniform_3roi_yield_w5": s1_u3_y5,
            "S09_soft_quality_far": s9_sq_far,
        },
        "G5_resource_and_isolation": {
            "pass": g5_pass,
            "wall_s": round(wall_s, 3),
            "gen_s": round(gen_s, 3),
            "eval_s": round(eval_s, 3),
            "peak_ram_mb": round(peak_mb, 2),
            "soft_quality_ms_per_window": round(soft_ms_per_window, 2),
        },
    }

    po_hb = group_summary["partial_occlusion"]["hard_best_roi"]["yield_w5"]
    s7_hb_lock = scenario_summary["S07_decoy_flicker_plus_pulse"]["hard_best_roi"]["decoy_lock_rate"]
    s8_hb_far = scenario_summary["S08_decoy_flicker_no_pulse"]["hard_best_roi"]["far"]
    po_snr = group_summary["partial_occlusion"]["soft_snr_only"]["yield_w5"]
    ds_snr = group_summary["dark_skin"]["soft_snr_only"]["yield_w5"]
    s7_snr_lock = scenario_summary["S07_decoy_flicker_plus_pulse"]["soft_snr_only"]["decoy_lock_rate"]
    s8_snr_far = scenario_summary["S08_decoy_flicker_no_pulse"]["soft_snr_only"]["far"]

    w_s2 = scenario_summary["S02_half_face_window_shadow"]["soft_quality_7tile"]["mean_corrupted_weight"]
    w_s3 = scenario_summary["S03_specular_glare_eyeglass_rim"]["soft_quality_7tile"]["mean_corrupted_weight"]
    w_s4 = scenario_summary["S04_single_cheek_jaw_smile_motion"]["soft_quality_7tile"]["mean_corrupted_weight"]
    w_s7 = scenario_summary["S07_decoy_flicker_plus_pulse"]["soft_quality_7tile"]["mean_decoy_weight"]

    predictions = {
        "P1_uniform_3roi_degrades": {
            "supported": (po_u3 < 0.70) and (ds_u3 < 0.65),
            "observed": {"partial_occlusion_yield_w5": po_u3, "dark_skin_yield_w5": ds_u3},
        },
        "P2_hard_best_roi_dark_and_decoy_collapse": {
            "supported": (po_hb > po_u3) and (ds_hb <= 0.50) and (s7_hb_lock >= 0.80) and (s8_hb_far >= 0.80),
            "observed": {
                "partial_occlusion_yield_w5": po_hb,
                "dark_skin_yield_w5": ds_hb,
                "S07_decoy_lock_rate": s7_hb_lock,
                "S08_far": s8_hb_far,
            },
        },
        "P3_soft_snr_only_fails_decoy": {
            "supported": (po_snr > po_u3) and (ds_snr > ds_u3) and (s7_snr_lock >= 0.50) and (s8_snr_far >= 0.60),
            "observed": {
                "partial_occlusion_yield_w5": po_snr,
                "dark_skin_yield_w5": ds_snr,
                "S07_decoy_lock_rate": s7_snr_lock,
                "S08_far": s8_snr_far,
            },
        },
        "P4_soft_quality_clears_all_gates": {
            "supported": all(g["pass"] for g in gates.values()),
            "gates_passed": sum(1 for g in gates.values() if g["pass"]),
            "gates_total": len(gates),
        },
        "P5_corrupted_weight_suppression": {
            "supported": (w_s2 < 0.10) and (w_s3 < 0.10) and (w_s4 < 0.10) and (w_s7 < 0.05),
            "observed": {
                "S02_shadow_weight": w_s2,
                "S03_glare_weight": w_s3,
                "S04_motion_weight": w_s4,
                "S07_decoy_weight": w_s7,
            },
        },
        "P6_edge_latency_under_15ms": {
            "supported": soft_ms_per_window < 15.0,
            "observed_ms_per_window": round(soft_ms_per_window, 2),
        },
    }

    return {
        "benchmark": "label_free_anatomical_multi_roi_quality_weighting",
        "tiles": list(TILE_NAMES),
        "n_scenarios": len(SCENARIOS),
        "n_seeds_per_scenario": n_seeds,
        "n_trials_total": n_trials,
        "runtime": {
            "wall_s": round(wall_s, 3),
            "gen_s": round(gen_s, 3),
            "eval_s": round(eval_s, 3),
            "peak_ram_mb": round(peak_mb, 2),
            "soft_quality_ms_per_window": round(soft_ms_per_window, 2),
        },
        "gates": gates,
        "predictions": predictions,
        "groups": group_summary,
        "scenarios": scenario_summary,
    }


def _print_summary(report: Dict[str, Any]) -> None:
    rt = report["runtime"]
    print(
        f"Multi-ROI Weighting Benchmark ({report['n_trials_total']} trials) | "
        f"wall={rt['wall_s']:.2f}s (gen={rt['gen_s']:.2f}s, eval={rt['eval_s']:.2f}s) | "
        f"peak_ram={rt['peak_ram_mb']:.2f} MB | soft_quality={rt['soft_quality_ms_per_window']:.2f} ms/win"
    )
    print("-" * 104)
    print(f"{'Scenario':36s} | {'uniform_3roi':>14s} | {'hard_best_roi':>14s} | {'soft_snr_only':>14s} | {'soft_qual_7':>14s}")
    print("-" * 104)
    for sid, _ in SCENARIOS:
        row = report["scenarios"][sid]
        vals = []
        for m in METHOD_NAMES:
            d = row[m]
            if "yield_w5" in d:
                if "decoy_lock_rate" in d:
                    vals.append(f"{d['yield_w5']*100:5.1f}%/{d['decoy_lock_rate']*100:4.1f}%L")
                else:
                    vals.append(f"{d['yield_w5']*100:5.1f}% ({d['mae_acc'] if d['mae_acc'] is not None else '-':>4})")
            else:
                vals.append(f"FAR {d['far']*100:5.1f}%")
        print(f"{sid:36s} | {vals[0]:>14s} | {vals[1]:>14s} | {vals[2]:>14s} | {vals[3]:>14s}")
    print("-" * 104)
    print("GATES:")
    for gname, g in report["gates"].items():
        status = "PASS" if g["pass"] else "FAIL"
        print(f"  [{status}] {gname}: {g}")
    print("PREDICTIONS:")
    for pname, p in report["predictions"].items():
        status = "SUPPORTED" if p["supported"] else "REFUTED"
        print(f"  [{status}] {pname}: {p}")


def main() -> int:
    report = run_benchmark(n_seeds=N_SEEDS_DEFAULT)
    out_path = _THIS_DIR / "results.json"
    out_path.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    _print_summary(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
