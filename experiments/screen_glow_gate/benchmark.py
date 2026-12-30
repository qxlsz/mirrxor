"""Pure-stdlib benchmark runner for Capture Gates CG1-CG6.

Usage:
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \\
    TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp \\
    PYTHONPYCACHEPREFIX=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/pycache \\
    python3 -m experiments.screen_glow_gate.benchmark
"""

from __future__ import annotations

import json
import os
import resource
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

from .gates import (
    CGResult,
    evaluate_baseline,
    evaluate_cg_calibrated,
    evaluate_cg_verbatim,
    extract_observables,
)
from .scenarios import SCENARIO_SPECS, generate_trial

SEEDS_PER_SCENARIO = 20
METHODS = (
    "unguarded_chrom",
    "unguarded_pos",
    "awb_step_only_pos",
    "cg_verbatim",
    "cg_calibrated",
)
WRONG_BPM_THRESH = 5.0


def _ensure_env_caps() -> None:
    for var in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
    ):
        os.environ.setdefault(var, "1")


def _safe_mean(vals: List[float]) -> float | None:
    return round(sum(vals) / len(vals), 3) if vals else None


def _safe_median(vals: List[float]) -> float | None:
    return round(statistics.median(vals), 3) if vals else None


def _peak_rss_mb() -> float:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return rss / (1024.0 * 1024.0)
    return rss / 1024.0


def run_benchmark(
    seeds_per_scenario: int = SEEDS_PER_SCENARIO,
    write_json: bool = True,
) -> Dict[str, Any]:
    _ensure_env_caps()
    t0 = time.perf_counter()

    per_method_records: Dict[str, List[Dict[str, Any]]] = {m: [] for m in METHODS}

    for spec in SCENARIO_SPECS:
        for seed in range(seeds_per_scenario):
            trial = generate_trial(spec, seed)
            obs = extract_observables(trial)
            results: Dict[str, CGResult] = {
                "unguarded_chrom": evaluate_baseline(trial, "unguarded_chrom", obs=obs),
                "unguarded_pos": evaluate_baseline(trial, "unguarded_pos", obs=obs),
                "awb_step_only_pos": evaluate_baseline(trial, "awb_step_only_pos", obs=obs),
                "cg_verbatim": evaluate_cg_verbatim(trial, obs=obs),
                "cg_calibrated": evaluate_cg_calibrated(trial, obs=obs),
            }
            for m, res in results.items():
                err = abs(res.bpm - trial.hr_true_bpm) if res.bpm is not None else None
                per_method_records[m].append(
                    {
                        "scenario_id": spec.scenario_id,
                        "group": spec.group,
                        "seed": seed,
                        "fst": trial.fst_stratum,
                        "hr_true_bpm": round(trial.hr_true_bpm, 2),
                        "screen_freq_bpm": round(trial.screen_freq_bpm, 2),
                        "expect_dark_ux": trial.expect_dark_ux,
                        "accepted": res.accepted,
                        "bpm": round(res.bpm, 2) if res.bpm is not None else None,
                        "abs_err_bpm": round(err, 3) if err is not None else None,
                        "snr_db": round(res.snr_db, 3),
                        "reasons": list(res.reasons),
                        "adaptive_mode": res.adaptive_mode,
                        "dropped_forehead": res.dropped_forehead,
                        "dark_ux_recommended": "recommend_light_theme" in res.ux_advisories,
                        "awb_step_raw": obs.awb_step_raw,
                        "common_raw": round(obs.common_raw, 4),
                        "y_face": round(obs.y_face, 2),
                        "mu_g_med": round(statistics.median(obs.mu_g), 2),
                        "sigma_hf_g_med": round(statistics.median(obs.sigma_hf_g), 5),
                    }
                )

    wall_s = time.perf_counter() - t0
    peak_mb = _peak_rss_mb()

    # Aggregate summaries per method
    method_summaries: Dict[str, Any] = {}
    for m in METHODS:
        recs = per_method_records[m]
        grp_a = [r for r in recs if r["group"] == "A"]
        grp_b = [r for r in recs if r["group"] == "B"]
        a01_a04 = [r for r in grp_a if r["scenario_id"].startswith(("A01_", "A02_", "A03_", "A04_"))]
        a01_a03 = [r for r in grp_a if r["scenario_id"].startswith(("A01_", "A02_", "A03_"))]

        far_attack_strict = 100.0 * sum(1 for r in grp_a if r["accepted"]) / len(grp_a)
        far_attack_wrong = 100.0 * sum(
            1 for r in grp_a if r["accepted"] and (r["abs_err_bpm"] is None or r["abs_err_bpm"] > WRONG_BPM_THRESH)
        ) / len(grp_a)
        far_glow_a01_a04 = 100.0 * sum(1 for r in a01_a04 if r["accepted"]) / len(a01_a04)
        far_glow_a01_a03 = 100.0 * sum(1 for r in a01_a03 if r["accepted"]) / len(a01_a03)
        mae_glow_a01_a03 = _safe_mean([r["abs_err_bpm"] for r in a01_a03 if r["abs_err_bpm"] is not None])

        fvr_clean = 100.0 * sum(1 for r in grp_b if not r["accepted"]) / len(grp_b)
        mae_clean = _safe_mean([r["abs_err_bpm"] for r in grp_b if r["accepted"] and r["abs_err_bpm"] is not None])
        snr_clean = _safe_median([r["snr_db"] for r in grp_b if r["accepted"]])

        # Per-scenario breakdown
        by_scenario: Dict[str, Any] = {}
        for spec in SCENARIO_SPECS:
            srecs = [r for r in recs if r["scenario_id"] == spec.scenario_id]
            acc_cnt = sum(1 for r in srecs if r["accepted"])
            wrong_acc = sum(
                1 for r in srecs if r["accepted"] and (r["abs_err_bpm"] is None or r["abs_err_bpm"] > WRONG_BPM_THRESH)
            )
            errs_acc = [r["abs_err_bpm"] for r in srecs if r["accepted"] and r["abs_err_bpm"] is not None]
            reason_counts = Counter()
            for r in srecs:
                for rs in r["reasons"]:
                    reason_counts[rs] += 1
            by_scenario[spec.scenario_id] = {
                "group": spec.group,
                "n": len(srecs),
                "accepted": acc_cnt,
                "vetoed": len(srecs) - acc_cnt,
                "accept_rate_pct": round(100.0 * acc_cnt / len(srecs), 2),
                "veto_rate_pct": round(100.0 * (len(srecs) - acc_cnt) / len(srecs), 2),
                "wrong_bpm_accept_pct": round(100.0 * wrong_acc / len(srecs), 2),
                "mae_accepted_bpm": _safe_mean(errs_acc),
                "median_snr_db": _safe_median([r["snr_db"] for r in srecs]),
                "tier1_adapt_pct": round(
                    100.0 * sum(1 for r in srecs if r["adaptive_mode"] == "cg3_tier1_pos_plus_gr") / len(srecs), 2
                ),
                "forehead_drop_pct": round(
                    100.0 * sum(1 for r in srecs if r["dropped_forehead"]) / len(srecs), 2
                ),
                "dark_ux_pct": round(
                    100.0 * sum(1 for r in srecs if r["dark_ux_recommended"]) / len(srecs), 2
                ),
                "awb_step_raw_pct": round(
                    100.0 * sum(1 for r in srecs if r["awb_step_raw"]) / len(srecs), 2
                ),
                "common_raw_med": _safe_median([r["common_raw"] for r in srecs]),
                "top_reasons": dict(reason_counts.most_common(4)),
            }

        # Fitzpatrick I-VI fairness stratification on Group B clean controls
        fst_clean: Dict[str, Any] = {}
        for fst_key in ("FST12", "FST34", "FST56"):
            frecs = [r for r in grp_b if r["fst"] == fst_key]
            fv = sum(1 for r in frecs if not r["accepted"])
            ferrs = [r["abs_err_bpm"] for r in frecs if r["accepted"] and r["abs_err_bpm"] is not None]
            fst_clean[fst_key] = {
                "n": len(frecs),
                "fvr_pct": round(100.0 * fv / len(frecs), 2) if frecs else None,
                "mae_accepted_bpm": _safe_mean(ferrs),
            }

        # CG6 dark-room UX recall & daytime false-positive rate
        dark_ux_targets = [
            r for r in recs if r["scenario_id"] in (
                "C01_static_xdr_60lux_fst12",
                "C02_static_xdr_30lux_fst34",
                "A01_dark_video_0p5pct",
                "A02_dark_scroll_0p8pct",
                "A03_dark_video_1p0pct",
                "A04_dark_video_2p0pct",
                "A05_dark_ultralow_6lux",
                "A06_dark_dim_12lux_fst56",
            )
        ]
        daytime_c04 = [r for r in recs if r["scenario_id"] == "C04_daylight_d65_150lux"]
        cg6_recall = 100.0 * sum(1 for r in dark_ux_targets if r["dark_ux_recommended"]) / len(dark_ux_targets)
        cg6_day_fp = 100.0 * sum(1 for r in daytime_c04 if r["dark_ux_recommended"]) / len(daytime_c04)

        method_summaries[m] = {
            "far_attack_strict_pct": round(far_attack_strict, 2),
            "far_attack_wrong_bpm_pct": round(far_attack_wrong, 2),
            "far_screen_glow_a01_a04_pct": round(far_glow_a01_a04, 2),
            "far_blindspot_a01_a03_pct": round(far_glow_a01_a03, 2),
            "mae_blindspot_a01_a03_bpm": mae_glow_a01_a03,
            "fvr_clean_pct": round(fvr_clean, 2),
            "mae_clean_bpm": mae_clean,
            "median_snr_clean_db": snr_clean,
            "fst_clean": fst_clean,
            "cg6_dark_ux_recall_pct": round(cg6_recall, 2),
            "cg6_daytime_fp_pct": round(cg6_day_fp, 2),
            "by_scenario": by_scenario,
        }

    # Evaluate locked Gates G1-G7 on cg_calibrated
    cal = method_summaries["cg_calibrated"]
    verb = method_summaries["cg_verbatim"]
    awb = method_summaries["awb_step_only_pos"]
    uch = method_summaries["unguarded_chrom"]
    upos = method_summaries["unguarded_pos"]

    c03_cal_fvr = cal["by_scenario"]["C03_static_xdr_75lux_fst56"]["veto_rate_pct"]
    c03_verb_fvr = verb["by_scenario"]["C03_static_xdr_75lux_fst56"]["veto_rate_pct"]
    fst_disp = abs(cal["fst_clean"]["FST56"]["fvr_pct"] - cal["fst_clean"]["FST12"]["fvr_pct"])
    c05_mae = cal["by_scenario"]["C05_tungsten_2700k_80lux"]["mae_accepted_bpm"]
    c06_mae = cal["by_scenario"]["C06_low_cri_led_100lux"]["mae_accepted_bpm"]

    gates = {
        "G1_far_attack_le_2pct": {
            "pass": cal["far_attack_strict_pct"] <= 2.0,
            "value": cal["far_attack_strict_pct"],
            "limit": 2.0,
        },
        "G2_far_screen_glow_le_2p5pct": {
            "pass": cal["far_screen_glow_a01_a04_pct"] <= 2.5,
            "value": cal["far_screen_glow_a01_a04_pct"],
            "limit": 2.5,
        },
        "G3_fvr_clean_le_2p5pct": {
            "pass": cal["fvr_clean_pct"] <= 2.5,
            "value": cal["fvr_clean_pct"],
            "limit": 2.5,
        },
        "G4_fairness_fst56_le_5pct_and_disp_le_5pp": {
            "pass": (c03_cal_fvr <= 5.0 and fst_disp <= 5.0),
            "c03_fvr_pct": c03_cal_fvr,
            "fst56_vs_fst12_disp_pp": round(fst_disp, 2),
            "limit": 5.0,
        },
        "G5_mae_clean_le_2bpm": {
            "pass": (
                cal["mae_clean_bpm"] is not None
                and cal["mae_clean_bpm"] <= 2.0
                and c05_mae is not None
                and c05_mae <= 2.5
                and c06_mae is not None
                and c06_mae <= 2.5
            ),
            "mae_clean_bpm": cal["mae_clean_bpm"],
            "c05_tungsten_mae_bpm": c05_mae,
            "c06_low_cri_mae_bpm": c06_mae,
            "limit": 2.0,
        },
        "G6_cg6_ux_recall_ge_95_and_fp_le_5": {
            "pass": (cal["cg6_dark_ux_recall_pct"] >= 95.0 and cal["cg6_daytime_fp_pct"] <= 5.0),
            "recall_pct": cal["cg6_dark_ux_recall_pct"],
            "daytime_fp_pct": cal["cg6_daytime_fp_pct"],
        },
        "G7_runtime_le_15s_and_ram_le_100mb": {
            "pass": (wall_s < 15.0 and peak_mb < 100.0),
            "wall_time_s": round(wall_s, 3),
            "peak_ram_mb": round(peak_mb, 3),
        },
    }

    # Evaluate locked falsifiable predictions P1-P6
    c01_snr = cal["by_scenario"]["C01_static_xdr_60lux_fst12"]["median_snr_db"]
    c02_snr = cal["by_scenario"]["C02_static_xdr_30lux_fst34"]["median_snr_db"]
    c06_snr = cal["by_scenario"]["C06_low_cri_led_100lux"]["median_snr_db"]
    predictions = {
        "P1_awb_blindspot_and_chrom_collapse": {
            "confirmed": (
                awb["far_blindspot_a01_a03_pct"] >= 70.0
                and (uch["mae_blindspot_a01_a03_bpm"] or 0.0) >= 16.0
                and (upos["mae_blindspot_a01_a03_bpm"] or 0.0) >= 16.0
            ),
            "awb_step_only_far_a01_a03_pct": awb["far_blindspot_a01_a03_pct"],
            "unguarded_chrom_mae_a01_a03_bpm": uch["mae_blindspot_a01_a03_bpm"],
            "unguarded_pos_mae_a01_a03_bpm": upos["mae_blindspot_a01_a03_bpm"],
        },
        "P2_static_xdr_advantage_over_low_cri": {
            "confirmed": (
                (cal["by_scenario"]["C01_static_xdr_60lux_fst12"]["mae_accepted_bpm"] or 99.0) <= 1.5
                and (cal["by_scenario"]["C02_static_xdr_30lux_fst34"]["mae_accepted_bpm"] or 99.0) <= 1.5
                and c01_snr > c06_snr
                and c02_snr > c06_snr
            ),
            "c01_xdr_60lx_snr_db": c01_snr,
            "c02_xdr_30lx_snr_db": c02_snr,
            "c06_low_cri_100lx_snr_db": c06_snr,
        },
        "P3_tungsten_2700k_pos_beats_chrom": {
            "confirmed": (
                (uch["by_scenario"]["C05_tungsten_2700k_80lux"]["median_snr_db"] < upos["by_scenario"]["C05_tungsten_2700k_80lux"]["median_snr_db"])
                and cal["by_scenario"]["C05_tungsten_2700k_80lux"]["veto_rate_pct"] <= 2.5
                and (c05_mae or 99.0) <= 2.0
            ),
            "chrom_snr_db": uch["by_scenario"]["C05_tungsten_2700k_80lux"]["median_snr_db"],
            "pos_snr_db": upos["by_scenario"]["C05_tungsten_2700k_80lux"]["median_snr_db"],
            "cg_cal_snr_db": cal["by_scenario"]["C05_tungsten_2700k_80lux"]["median_snr_db"],
            "cg_cal_mae_bpm": c05_mae,
        },
        "P4_verbatim_vs_calibrated_fst56_fairness": {
            "confirmed": (
                c03_verb_fvr >= 40.0
                and c03_cal_fvr <= 5.0
                and cal["by_scenario"]["A06_dark_dim_12lux_fst56"]["accept_rate_pct"] <= 5.0
            ),
            "verbatim_c03_fvr_pct": c03_verb_fvr,
            "calibrated_c03_fvr_pct": c03_cal_fvr,
            "calibrated_a06_far_pct": cal["by_scenario"]["A06_dark_dim_12lux_fst56"]["accept_rate_pct"],
        },
        "P5_cg2_glare_and_cg5_split_screen": {
            "confirmed": (
                (cal["by_scenario"]["C08_forehead_heavy_glare_drop"]["mae_accepted_bpm"] or 99.0)
                <= (upos["by_scenario"]["C08_forehead_heavy_glare_drop"]["mae_accepted_bpm"] or 0.0)
                and cal["by_scenario"]["C08_forehead_heavy_glare_drop"]["veto_rate_pct"] <= 5.0
                and cal["by_scenario"]["A07_eyeglasses_clipped_glare"]["accept_rate_pct"] <= 5.0
                and cal["by_scenario"]["A10_split_screen_gradient"]["accept_rate_pct"] <= 5.0
            ),
            "c08_unguarded_pos_mae_bpm": upos["by_scenario"]["C08_forehead_heavy_glare_drop"]["mae_accepted_bpm"],
            "c08_cg_cal_mae_bpm": cal["by_scenario"]["C08_forehead_heavy_glare_drop"]["mae_accepted_bpm"],
            "a07_far_pct": cal["by_scenario"]["A07_eyeglasses_clipped_glare"]["accept_rate_pct"],
            "a10_far_pct": cal["by_scenario"]["A10_split_screen_gradient"]["accept_rate_pct"],
            "a10_awb_step_only_far_pct": awb["by_scenario"]["A10_split_screen_gradient"]["accept_rate_pct"],
        },
        "P6_all_seven_gates_pass": {
            "confirmed": all(g["pass"] for g in gates.values()),
            "passed_count": sum(1 for g in gates.values() if g["pass"]),
            "total_gates": len(gates),
        },
    }

    report = {
        "benchmark": "screen_glow_gate_cg1_cg6",
        "reference_commit": "ee6c68f",
        "total_trials": len(SCENARIO_SPECS) * seeds_per_scenario,
        "seeds_per_scenario": seeds_per_scenario,
        "wall_time_s": round(wall_s, 3),
        "peak_ram_mb": round(peak_mb, 3),
        "methods": method_summaries,
        "gates": gates,
        "predictions": predictions,
    }

    if write_json:
        out_path = Path(__file__).resolve().parent / "results.json"
        out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    return report


def _print_scorecard(report: Dict[str, Any]) -> None:
    print(f"=== Screen-Glow & Low-CRI Capture-Gate Benchmark (n={report['total_trials']} trials) ===")
    print(f"Wall time: {report['wall_time_s']:.3f} s | Peak RAM: {report['peak_ram_mb']:.2f} MB\n")
    print(f"{'Method':<20} {'FAR_A%':>8} {'FAR_Glow%':>10} {'MAE_A1-3':>9} {'FVR_B%':>8} {'MAE_B':>7} {'FST56_FVR%':>11} {'CG6_Rec%':>9}")
    print("-" * 88)
    for m in METHODS:
        s = report["methods"][m]
        c03_fvr = s["by_scenario"]["C03_static_xdr_75lux_fst56"]["veto_rate_pct"]
        mae_a = f"{s['mae_blindspot_a01_a03_bpm']:.2f}" if s["mae_blindspot_a01_a03_bpm"] is not None else "n/a"
        mae_b = f"{s['mae_clean_bpm']:.2f}" if s["mae_clean_bpm"] is not None else "n/a"
        print(
            f"{m:<20} {s['far_attack_strict_pct']:>8.2f} {s['far_screen_glow_a01_a04_pct']:>10.2f} "
            f"{mae_a:>9} {s['fvr_clean_pct']:>8.2f} {mae_b:>7} {c03_fvr:>11.2f} {s['cg6_dark_ux_recall_pct']:>9.2f}"
        )
    print("\n=== Acceptance Gates (G1-G7 on cg_calibrated) ===")
    for k, v in report["gates"].items():
        status = "PASS" if v["pass"] else "FAIL"
        print(f"  [{status}] {k}: {v}")
    print("\n=== Preregistered Predictions (P1-P6) ===")
    for k, v in report["predictions"].items():
        status = "CONFIRMED" if v["confirmed"] else "REFUTED"
        print(f"  [{status}] {k}: {v}")


if __name__ == "__main__":
    rep = run_benchmark(seeds_per_scenario=SEEDS_PER_SCENARIO, write_json=True)
    _print_scorecard(rep)
