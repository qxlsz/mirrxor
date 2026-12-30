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
from .pipeline import METHODS, PipelineDecision, evaluate_all_methods
from .simulator import SCENARIO_SPECS, CompoundTrial, iter_split_trials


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


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Composite Preflight Fusion Benchmark")
    parser.add_argument("--split", choices=("primary", "heldout"), default="primary")
    parser.add_argument("--out", type=str, default=None)
    args = parser.parse_args()

    res = run_split(args.split)
    _print_console_report(res)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(res, indent=2, sort_keys=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
