"""CLI runner for the Composite Preflight Fusion Benchmark (primary & held-out splits).

Usage (single-threaded):
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
    python3 -m experiments.preflight_fusion.run_benchmark --split primary \
      --out experiments/preflight_fusion/results_primary.json
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import time
from typing import Any, Dict, List

from .dsp import FlickerSpectralBasis
from .pipeline import METHODS, V2_METHODS, PipelineDecision, evaluate_all_methods, evaluate_v2_methods
from .simulator import ALL_SCENARIO_SPECS, SCENARIO_SPECS, SEAM_SCENARIO_SPECS, CompoundTrial, iter_split_trials


def _pct(num: int, den: int) -> float:
    return round(100.0 * num / den, 2) if den > 0 else 0.0


def _mae(errs: List[float]) -> float | None:
    return round(sum(errs) / len(errs), 3) if errs else None


def run_split(split: str) -> Dict[str, Any]:
    t0 = time.perf_counter()
    basis = FlickerSpectralBasis()
    n_trials = 0

    # Per-method accumulators
    per_method_scen: Dict[str, Dict[str, Dict[str, Any]]] = {
        m: {
            s.scenario_id: {
                "group": s.group,
                "n": 0,
                "accepted": 0,
                "p1_accepted": 0,
                "wrong_lock": 0,  # accepted with |bpm - hr_true| > 5.0 BPM (or no pulse)
                "errs": [],
                "stage_fails": Counter(),
                "reasons": Counter(),
            }
            for s in SCENARIO_SPECS
        }
        for m in METHODS
    }

    # Fairness accumulators on Clean scenarios (matched FST12 vs FST34 vs FST56)
    fairness: Dict[str, Dict[str, Dict[str, Any]]] = {
        m: {
            stratum: {"n": 0, "accepted": 0, "errs": [], "reasons": Counter()}
            for stratum in ("FST12", "FST34", "FST56")
        }
        for m in METHODS
    }

    # Per-stratum accumulators across recoverable scenarios
    recov_fairness: Dict[str, Dict[str, Dict[str, Any]]] = {
        m: {
            stratum: {"n": 0, "accepted": 0, "errs": []}
            for stratum in ("FST12", "FST34", "FST56")
        }
        for m in METHODS
    }

    for trial in iter_split_trials(split):
        n_trials += 1
        decs: Dict[str, PipelineDecision] = evaluate_all_methods(trial, basis)
        for m, dec in decs.items():
            rec = per_method_scen[m][trial.scenario_id]
            rec["n"] += 1
            if dec.accepted and dec.bpm is not None:
                rec["accepted"] += 1
                if dec.p1_used:
                    rec["p1_accepted"] += 1
                if trial.hr_true_bpm is not None:
                    err = abs(dec.bpm - trial.hr_true_bpm)
                    rec["errs"].append(err)
                    if err > 5.0:
                        rec["wrong_lock"] += 1
                else:
                    rec["wrong_lock"] += 1
            else:
                if dec.stage_failed:
                    rec["stage_fails"][dec.stage_failed] += 1
                for r in dec.reasons:
                    rec["reasons"][r] += 1

            if trial.group == "clean":
                f_rec = fairness[m][trial.fst_stratum]
                f_rec["n"] += 1
                if dec.accepted and dec.bpm is not None and trial.hr_true_bpm is not None:
                    f_rec["accepted"] += 1
                    f_rec["errs"].append(abs(dec.bpm - trial.hr_true_bpm))
                else:
                    for r in dec.reasons:
                        f_rec["reasons"][r] += 1
            elif trial.group == "recoverable":
                rf = recov_fairness[m][trial.fst_stratum]
                rf["n"] += 1
                if dec.accepted and dec.bpm is not None and trial.hr_true_bpm is not None:
                    rf["accepted"] += 1
                    rf["errs"].append(abs(dec.bpm - trial.hr_true_bpm))

    elapsed_s = round(time.perf_counter() - t0, 3)

    # Summarize every method
    summary: Dict[str, Any] = {}
    for m in METHODS:
        scens_out: Dict[str, Any] = {}
        must_n = must_acc = 0
        seam_n = seam_wrong = seam_acc = 0
        seam_errs: List[float] = []
        rec_n = rec_acc = 0
        rec_errs: List[float] = []
        clean_n = clean_acc = 0
        clean_errs: List[float] = []

        for s in SCENARIO_SPECS:
            r = per_method_scen[m][s.scenario_id]
            n = r["n"]
            acc = r["accepted"]
            scens_out[s.scenario_id] = {
                "group": s.group,
                "n": n,
                "accepted": acc,
                "accept_pct": _pct(acc, n),
                "fvr_pct": _pct(n - acc, n),
                "p1_accepted": r["p1_accepted"],
                "wrong_lock": r["wrong_lock"],
                "wrong_lock_pct": _pct(r["wrong_lock"], n),
                "mae_bpm": _mae(r["errs"]),
                "stage_fails": dict(r["stage_fails"].most_common()),
                "top_reasons": dict(r["reasons"].most_common(5)),
            }
            if s.group == "must_abstain":
                must_n += n
                must_acc += acc
            elif s.group == "seam_stress":
                seam_n += n
                seam_acc += acc
                seam_wrong += r["wrong_lock"]
                seam_errs.extend(r["errs"])
            elif s.group == "recoverable":
                rec_n += n
                rec_acc += acc
                rec_errs.extend(r["errs"])
            elif s.group == "clean":
                clean_n += n
                clean_acc += acc
                clean_errs.extend(r["errs"])

        f12 = fairness[m]["FST12"]
        f34 = fairness[m]["FST34"]
        f56 = fairness[m]["FST56"]
        fvr12 = _pct(f12["n"] - f12["accepted"], f12["n"])
        fvr34 = _pct(f34["n"] - f34["accepted"], f34["n"])
        fvr56 = _pct(f56["n"] - f56["accepted"], f56["n"])

        a04 = scens_out["A04_compound_talking_60hz_flicker"]

        summary[m] = {
            "clean_yield_pct": _pct(clean_acc, clean_n),
            "clean_fvr_pct": _pct(clean_n - clean_acc, clean_n),
            "clean_mae_bpm": _mae(clean_errs),
            "clean_fst12_fvr_pct": fvr12,
            "clean_fst12_mae_bpm": _mae(f12["errs"]),
            "clean_fst34_fvr_pct": fvr34,
            "clean_fst34_mae_bpm": _mae(f34["errs"]),
            "clean_fst56_fvr_pct": fvr56,
            "clean_fst56_mae_bpm": _mae(f56["errs"]),
            "clean_fst56_reasons": dict(f56["reasons"].most_common(5)),
            "fairness_parity_gap_pp": round(abs(fvr56 - fvr12), 2),
            "recoverable_yield_pct": _pct(rec_acc, rec_n),
            "recoverable_mae_bpm": _mae(rec_errs),
            "recoverable_by_fst": {
                k: {
                    "n": recov_fairness[m][k]["n"],
                    "yield_pct": _pct(recov_fairness[m][k]["accepted"], recov_fairness[m][k]["n"]),
                    "mae_bpm": _mae(recov_fairness[m][k]["errs"]),
                }
                for k in ("FST12", "FST34", "FST56")
            },
            "must_abstain_far_pct": _pct(must_acc, must_n),
            "must_abstain_accepted": must_acc,
            "must_abstain_n": must_n,
            "seam_wrong_lock_far_pct": _pct(seam_wrong, seam_n),
            "seam_wrong_lock": seam_wrong,
            "seam_accept_pct": _pct(seam_acc, seam_n),
            "seam_mae_bpm": _mae(seam_errs),
            "a04_talking_flicker_far_pct": a04["accept_pct"],
            "a04_p1_bypasses": a04["p1_accepted"],
            "scenarios": scens_out,
        }

    # Evaluate locked Gates G1-G5 for ordered_composite
    oc = summary["ordered_composite"]
    leg = summary["legacy_3roi_pos"]
    par = summary["naive_parallel_and"]
    r01_y = oc["scenarios"]["R01_fst56_glare_1cheek_occl"]["accept_pct"]
    r02_y = oc["scenarios"]["R02_talking_xdr_clean_fh"]["accept_pct"]

    gates = {
        "G1_compound_far_le_1pct": (
            oc["must_abstain_far_pct"] <= 1.0 and oc["seam_wrong_lock_far_pct"] <= 1.0
        ),
        "G2_fst56_fairness_and_parity": (
            oc["clean_fst56_fvr_pct"] <= 5.0
            and oc["fairness_parity_gap_pp"] <= 5.0
            and (oc["clean_fst56_mae_bpm"] is not None and oc["clean_fst56_mae_bpm"] <= 1.5)
        ),
        "G3_recoverable_yield_ge_85pct_mae_le_1p5": (
            oc["recoverable_yield_pct"] >= 85.0
            and r01_y >= 80.0
            and r02_y >= 80.0
            and (oc["recoverable_mae_bpm"] is not None and oc["recoverable_mae_bpm"] <= 1.5)
        ),
        "G4_zero_p1_flicker_bypass": (
            oc["a04_talking_flicker_far_pct"] == 0.0 and oc["a04_p1_bypasses"] == 0
        ),
        "G5_beats_legacy_and_parallel_and": (
            (leg["must_abstain_far_pct"] - oc["must_abstain_far_pct"]) >= 25.0
            and (oc["recoverable_yield_pct"] - par["recoverable_yield_pct"]) >= 20.0
            and oc["clean_fst56_fvr_pct"] < par["clean_fst56_fvr_pct"]
        ),
    }

    return {
        "split": split,
        "n_trials": n_trials,
        "elapsed_s": elapsed_s,
        "gates": gates,
        "all_gates_passed": all(gates.values()),
        "methods": summary,
    }


def _print_console_report(res: Dict[str, Any]) -> None:
    print(f"=== Composite Preflight Fusion Benchmark [{res['split']}] (n={res['n_trials']}, {res['elapsed_s']:.2f}s) ===")
    print(f"{'Method':<24} {'FAR%':>6} {'SeamWL%':>8} {'FST56_FVR%':>10} {'Gap_pp':>7} {'RecovY%':>8} {'RecMAE':>7} {'A04_FAR%':>8}")
    for m in METHODS:
        d = res["methods"][m]
        mae_s = f"{d['recoverable_mae_bpm']:.2f}" if d["recoverable_mae_bpm"] is not None else "n/a"
        print(
            f"{m:<24} {d['must_abstain_far_pct']:>6.2f} {d['seam_wrong_lock_far_pct']:>8.2f} "
            f"{d['clean_fst56_fvr_pct']:>10.2f} {d['fairness_parity_gap_pp']:>7.2f} "
            f"{d['recoverable_yield_pct']:>8.2f} {mae_s:>7} {d['a04_talking_flicker_far_pct']:>8.2f}"
        )
    print("\nGates (ordered_composite):")
    for k, v in res["gates"].items():
        print(f"  [{'PASS' if v else 'FAIL'}] {k}")
    print(f"ALL GATES PASSED: {res['all_gates_passed']}")


def run_v2_unseen_split() -> Dict[str, Any]:
    """Run strictly disjoint v2_unseen split (seeds 50000..50099, n=504) comparing v1 vs v2."""
    t0 = time.perf_counter()
    basis = FlickerSpectralBasis()
    n_trials = 0

    per_method_scen: Dict[str, Dict[str, Dict[str, Any]]] = {
        m: {
            s.scenario_id: {
                "group": s.group,
                "n": 0,
                "accepted": 0,
                "p1_accepted": 0,
                "wrong_lock": 0,
                "errs": [],
                "stage_fails": Counter(),
                "reasons": Counter(),
                "cg5_1tile_deferred": 0,
                "awb_fh_quorum_used": 0,
            }
            for s in ALL_SCENARIO_SPECS
        }
        for m in V2_METHODS
    }

    orig_ids = {s.scenario_id for s in SCENARIO_SPECS}
    orig_fairness: Dict[str, Dict[str, Dict[str, Any]]] = {
        m: {st: {"n": 0, "accepted": 0, "errs": []} for st in ("FST12", "FST34", "FST56")}
        for m in V2_METHODS
    }
    all_fairness: Dict[str, Dict[str, Dict[str, Any]]] = {
        m: {st: {"n": 0, "accepted": 0, "errs": []} for st in ("FST12", "FST34", "FST56")}
        for m in V2_METHODS
    }

    for trial in iter_split_trials("v2_unseen"):
        n_trials += 1
        decs: Dict[str, PipelineDecision] = evaluate_v2_methods(trial, basis)
        for m, dec in decs.items():
            rec = per_method_scen[m][trial.scenario_id]
            rec["n"] += 1
            if dec.diagnostics.get("cg5_1tile_deferred"):
                rec["cg5_1tile_deferred"] += 1
            if dec.diagnostics.get("awb_forehead_quorum_used"):
                rec["awb_fh_quorum_used"] += 1
            if dec.accepted and dec.bpm is not None:
                rec["accepted"] += 1
                if dec.p1_used:
                    rec["p1_accepted"] += 1
                if trial.hr_true_bpm is not None:
                    err = abs(dec.bpm - trial.hr_true_bpm)
                    rec["errs"].append(err)
                    if err > 5.0:
                        rec["wrong_lock"] += 1
                else:
                    rec["wrong_lock"] += 1
            else:
                if dec.stage_failed:
                    rec["stage_fails"][dec.stage_failed] += 1
                for r in dec.reasons:
                    rec["reasons"][r] += 1

            if trial.group == "clean":
                af = all_fairness[m][trial.fst_stratum]
                af["n"] += 1
                if dec.accepted and dec.bpm is not None and trial.hr_true_bpm is not None:
                    af["accepted"] += 1
                    af["errs"].append(abs(dec.bpm - trial.hr_true_bpm))
                if trial.scenario_id in orig_ids:
                    of = orig_fairness[m][trial.fst_stratum]
                    of["n"] += 1
                    if dec.accepted and dec.bpm is not None and trial.hr_true_bpm is not None:
                        of["accepted"] += 1
                        of["errs"].append(abs(dec.bpm - trial.hr_true_bpm))

    elapsed_s = round(time.perf_counter() - t0, 3)

    summary: Dict[str, Any] = {}
    for m in V2_METHODS:
        scens_out: Dict[str, Any] = {}
        orig_must_n = orig_must_acc = 0
        orig_seam_n = orig_seam_wl = 0
        orig_rec_n = orig_rec_acc = 0
        orig_rec_errs: List[float] = []
        all_must_n = all_must_acc = 0
        all_rec_n = all_rec_acc = 0
        all_rec_errs: List[float] = []

        for s in ALL_SCENARIO_SPECS:
            r = per_method_scen[m][s.scenario_id]
            n = r["n"]
            acc = r["accepted"]
            scens_out[s.scenario_id] = {
                "group": s.group,
                "n": n,
                "accepted": acc,
                "accept_pct": _pct(acc, n),
                "fvr_pct": _pct(n - acc, n),
                "p1_accepted": r["p1_accepted"],
                "wrong_lock": r["wrong_lock"],
                "wrong_lock_pct": _pct(r["wrong_lock"], n),
                "mae_bpm": _mae(r["errs"]),
                "stage_fails": dict(r["stage_fails"].most_common()),
                "top_reasons": dict(r["reasons"].most_common(5)),
                "cg5_1tile_deferred": r["cg5_1tile_deferred"],
                "awb_fh_quorum_used": r["awb_fh_quorum_used"],
            }
            if s.group == "must_abstain":
                all_must_n += n
                all_must_acc += acc
                if s.scenario_id in orig_ids:
                    orig_must_n += n
                    orig_must_acc += acc
            elif s.group == "seam_stress":
                if s.scenario_id in orig_ids:
                    orig_seam_n += n
                    orig_seam_wl += r["wrong_lock"]
            elif s.group == "recoverable":
                all_rec_n += n
                all_rec_acc += acc
                all_rec_errs.extend(r["errs"])
                if s.scenario_id in orig_ids:
                    orig_rec_n += n
                    orig_rec_acc += acc
                    orig_rec_errs.extend(r["errs"])

        of12, of56 = orig_fairness[m]["FST12"], orig_fairness[m]["FST56"]
        af12, af34, af56 = all_fairness[m]["FST12"], all_fairness[m]["FST34"], all_fairness[m]["FST56"]
        orig_fvr12 = _pct(of12["n"] - of12["accepted"], of12["n"])
        orig_fvr56 = _pct(of56["n"] - of56["accepted"], of56["n"])
        all_fvr12 = _pct(af12["n"] - af12["accepted"], af12["n"])
        all_fvr34 = _pct(af34["n"] - af34["accepted"], af34["n"])
        all_fvr56 = _pct(af56["n"] - af56["accepted"], af56["n"])

        t01 = scens_out["T01_talking_plus_awb_step"]
        t02 = scens_out["T02_talking_only_expressive_cheeks"]
        t03 = scens_out["T03_tungsten_fst56_high_b_noise"]
        t04 = scens_out["T04_tungsten_fst12_high_b_noise"]
        t05 = scens_out["T05_tungsten_fst56_1tile_interference"]
        t06 = scens_out["T06_tungsten_dark_chromatic_swing"]
        t07 = scens_out["T07_tungsten_whole_cheek_gradient"]
        a03 = scens_out["A03_dark_0p8pct_screen_glow_fst56"]
        a04 = scens_out["A04_compound_talking_60hz_flicker"]
        c02 = scens_out["C02_clean_tungsten_fst56_motion"]
        c03 = scens_out["C03_clean_tungsten_fst12_34_motion"]
        r02 = scens_out["R02_talking_xdr_clean_fh"]
        s01 = scens_out["S01_1cheek_occl_1tile_flicker_seam"]

        summary[m] = {
            "orig13_must_abstain_far_pct": _pct(orig_must_acc, orig_must_n),
            "orig13_seam_wrong_lock_pct": _pct(orig_seam_wl, orig_seam_n),
            "orig13_clean_fst12_fvr_pct": orig_fvr12,
            "orig13_clean_fst56_fvr_pct": orig_fvr56,
            "orig13_fairness_gap_pp": round(abs(orig_fvr56 - orig_fvr12), 2),
            "orig13_recov_yield_pct": _pct(orig_rec_acc, orig_rec_n),
            "orig13_recov_mae_bpm": _mae(orig_rec_errs),
            "orig13_a04_p1_bypasses": a04["p1_accepted"],
            "all_clean_fst12_fvr_pct": all_fvr12,
            "all_clean_fst34_fvr_pct": all_fvr34,
            "all_clean_fst56_fvr_pct": all_fvr56,
            "all_clean_fairness_gap_pp": round(abs(all_fvr56 - all_fvr12), 2),
            "all_must_abstain_far_pct": _pct(all_must_acc, all_must_n),
            "all_recov_yield_pct": _pct(all_rec_acc, all_rec_n),
            "all_recov_mae_bpm": _mae(all_rec_errs),
            "t01_talking_awb_leak_pct": t01["accept_pct"],
            "t02_talking_only_fvr_pct": t02["fvr_pct"],
            "t02_talking_only_mae_bpm": t02["mae_bpm"],
            "t03_tungsten_fst56_fvr_pct": t03["fvr_pct"],
            "t04_tungsten_fst12_fvr_pct": t04["fvr_pct"],
            "t03_t04_fairness_gap_pp": round(abs(t03["fvr_pct"] - t04["fvr_pct"]), 2),
            "t05_tungsten_1tile_fvr_pct": t05["fvr_pct"],
            "t05_tungsten_1tile_wl_pct": t05["wrong_lock_pct"],
            "t05_tungsten_1tile_mae_bpm": t05["mae_bpm"],
            "t06_dark_swing_far_pct": t06["accept_pct"],
            "t07_whole_cheek_grad_far_pct": t07["accept_pct"],
            "s01_yield_pct": s01["accept_pct"],
            "s01_wrong_lock_pct": s01["wrong_lock_pct"],
            "s01_mae_bpm": s01["mae_bpm"],
            "c02_c03_fairness_gap_pp": round(abs(c02["fvr_pct"] - c03["fvr_pct"]), 2),
            "r02_talking_fvr_pct": r02["fvr_pct"],
            "a03_dark_glow_far_pct": a03["accept_pct"],
            "scenarios": scens_out,
        }

    v2 = summary["v2_seam_fixed"]
    v2_s = v2["scenarios"]
    gates = {
        "G_S1_LEAK_0pct": v2["t01_talking_awb_leak_pct"] == 0.0,
        "G_S1_FVR_0pct": (
            v2["t02_talking_only_fvr_pct"] == 0.0
            and v2["r02_talking_fvr_pct"] == 0.0
            and (v2["t02_talking_only_mae_bpm"] is not None and v2["t02_talking_only_mae_bpm"] <= 1.5)
        ),
        "G_S2_TUNGSTEN_FAIR_0pct_0pp": (
            v2_s["C02_clean_tungsten_fst56_motion"]["fvr_pct"] == 0.0
            and v2["c02_c03_fairness_gap_pp"] == 0.0
            and v2["t03_tungsten_fst56_fvr_pct"] == 0.0
            and v2["t03_t04_fairness_gap_pp"] == 0.0
            and v2["t05_tungsten_1tile_fvr_pct"] == 0.0
            and v2["t05_tungsten_1tile_wl_pct"] == 0.0
            and (v2["t05_tungsten_1tile_mae_bpm"] is not None and v2["t05_tungsten_1tile_mae_bpm"] <= 1.5)
        ),
        "G_S2_DARK_SWING_0pct": (
            v2["t06_dark_swing_far_pct"] == 0.0
            and v2["a03_dark_glow_far_pct"] == 0.0
            and v2["t07_whole_cheek_grad_far_pct"] == 0.0
        ),
        "G_REG_ORIG13": (
            v2["orig13_must_abstain_far_pct"] == 0.0
            and v2["orig13_seam_wrong_lock_pct"] == 0.0
            and v2["orig13_clean_fst56_fvr_pct"] == 0.0
            and v2["orig13_fairness_gap_pp"] == 0.0
            and v2["orig13_recov_yield_pct"] == 100.0
            and v2["orig13_a04_p1_bypasses"] == 0
        ),
        "G_S01_RECOVERY": (
            v2["s01_yield_pct"] >= 90.0
            and v2["s01_wrong_lock_pct"] == 0.0
            and (v2["s01_mae_bpm"] is not None and v2["s01_mae_bpm"] <= 1.5)
        ),
    }

    return {
        "split": "v2_unseen",
        "seed_range": "50000..50063 (disjoint from primary 1000..1035 and heldout 2000..2035)",
        "n_trials": n_trials,
        "elapsed_s": elapsed_s,
        "gates": gates,
        "all_gates_passed": all(gates.values()),
        "methods": summary,
    }


def _print_v2_console_report(res: Dict[str, Any]) -> None:
    print(f"=== V2 Seam-Fix Unseen Benchmark [{res['split']}] (n={res['n_trials']}, {res['elapsed_s']:.2f}s) ===")
    print(
        f"{'Method':<22} {'T01_Lk%':>7} {'T02_FVR':>7} {'T03_FVR':>7} {'T3-4Gap':>7} "
        f"{'T05_FVR':>7} {'T06_FAR':>7} {'T07_FAR':>7} {'S01_Y%':>7} {'OrigFAR':>7}"
    )
    for m in V2_METHODS:
        d = res["methods"][m]
        print(
            f"{m:<22} {d['t01_talking_awb_leak_pct']:>7.2f} {d['t02_talking_only_fvr_pct']:>7.2f} "
            f"{d['t03_tungsten_fst56_fvr_pct']:>7.2f} {d['t03_t04_fairness_gap_pp']:>7.2f} "
            f"{d['t05_tungsten_1tile_fvr_pct']:>7.2f} {d['t06_dark_swing_far_pct']:>7.2f} "
            f"{d['t07_whole_cheek_grad_far_pct']:>7.2f} {d['s01_yield_pct']:>7.2f} "
            f"{d['orig13_must_abstain_far_pct']:>7.2f}"
        )
    print("\nPreregistered Seam-Fix Gates (v2_seam_fixed):")
    for k, v in res["gates"].items():
        print(f"  [{'PASS' if v else 'FAIL'}] {k}")
    print(f"ALL GATES PASSED: {res['all_gates_passed']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Composite Preflight Fusion Benchmark")
    parser.add_argument("--split", choices=("primary", "heldout", "v2_unseen"), default="primary")
    parser.add_argument("--out", type=str, default=None)
    args = parser.parse_args()

    if args.split == "v2_unseen":
        res = run_v2_unseen_split()
        _print_v2_console_report(res)
    else:
        res = run_split(args.split)
        _print_console_report(res)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(res, indent=2, sort_keys=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
