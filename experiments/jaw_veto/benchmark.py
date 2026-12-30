"""Pure-stdlib single-threaded benchmark runner for experiments/jaw_veto/.

Enforces cache/temp routing and single-threaded environment hygiene, runs all
11 locked scenarios x 25 seeds = 275 trials across all 5 policies, evaluates
all 5 preregistered acceptance gates and 7 falsifiable predictions, and writes
experiments/jaw_veto/results.json.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List, Optional

# Enforce single-threaded BLAS/OpenMP and cache routing hygiene before any work
_TMP_ROOT = "/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp"
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_var, "1")
os.environ.setdefault("TMPDIR", _TMP_ROOT)

from .scenarios import SCENARIOS, generate_trial
from .veto import POLICIES, VetoResult, evaluate_precomputed, precompute_window


class _BucketAccum:
    __slots__ = ("n", "n_acc", "n_wrong", "n_acc5", "abs_err_sum", "abs_err_n", "modes", "reasons")

    def __init__(self) -> None:
        self.n = 0
        self.n_acc = 0
        self.n_wrong = 0
        self.n_acc5 = 0
        self.abs_err_sum = 0.0
        self.abs_err_n = 0
        self.modes: Dict[str, int] = {}
        self.reasons: Dict[str, int] = {}

    def add(self, hr_true_bpm: Optional[float], res: VetoResult) -> None:
        self.n += 1
        self.modes[res.mode] = self.modes.get(res.mode, 0) + 1
        for r in res.reasons:
            self.reasons[r] = self.reasons.get(r, 0) + 1
        if res.accepted and res.bpm is not None:
            self.n_acc += 1
            if hr_true_bpm is None:
                self.n_wrong += 1
            else:
                err = abs(float(res.bpm) - hr_true_bpm)
                self.abs_err_sum += err
                self.abs_err_n += 1
                if err > 5.0:
                    self.n_wrong += 1
                else:
                    self.n_acc5 += 1

    def to_dict(self) -> Dict[str, Any]:
        n = self.n
        yield_pct = 100.0 * self.n_acc / n if n else 0.0
        far_wrong_pct = 100.0 * self.n_wrong / n if n else 0.0
        acc_within_5_pct = 100.0 * self.n_acc5 / n if n else 0.0
        mae = (self.abs_err_sum / self.abs_err_n) if self.abs_err_n else None
        return {
            "n": n,
            "accepted": self.n_acc,
            "yield_pct": round(yield_pct, 2),
            "accurate_within_5bpm_pct": round(acc_within_5_pct, 2),
            "far_wrong_or_nopulse_pct": round(far_wrong_pct, 2),
            "far_any_accept_pct": round(yield_pct, 2),
            "mae_bpm": round(mae, 3) if mae is not None else None,
            "modes": dict(self.modes),
            "reasons": dict(self.reasons),
        }


def _peak_rss_mb() -> float:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports ru_maxrss in bytes; Linux reports KiB
    if sys.platform == "darwin":
        return rss / (1024.0 * 1024.0)
    return rss / 1024.0


def run_benchmark(seeds_per_scenario: int = 25, write_json: bool = True) -> Dict[str, Any]:
    t0 = time.perf_counter()

    groups = ("A_recoverable", "B_aliasing_decoy", "C_guardrail_violation")
    group_acc: Dict[str, Dict[str, _BucketAccum]] = {
        pol: {g: _BucketAccum() for g in groups} for pol in POLICIES
    }
    scen_acc: Dict[str, Dict[str, _BucketAccum]] = {
        pol: {spec.scenario_id: _BucketAccum() for spec in SCENARIOS} for pol in POLICIES
    }

    total_trials = 0
    # Stream one trial at a time to keep peak RSS strictly minimal (< 30 MB)
    for spec in SCENARIOS:
        for seed in range(seeds_per_scenario):
            tr = generate_trial(spec.scenario_id, seed)
            pre = precompute_window(tr.rois, tr.kin)
            for pol in POLICIES:
                res = evaluate_precomputed(pre, pol)
                group_acc[pol][spec.group].add(tr.hr_true_bpm, res)
                scen_acc[pol][spec.scenario_id].add(tr.hr_true_bpm, res)
            total_trials += 1

    wall_s = time.perf_counter() - t0
    peak_mb = _peak_rss_mb()

    summary_by_policy: Dict[str, Any] = {
        pol: {
            "by_group": {g: group_acc[pol][g].to_dict() for g in groups},
            "by_scenario": {spec.scenario_id: scen_acc[pol][spec.scenario_id].to_dict() for spec in SCENARIOS},
        }
        for pol in POLICIES
    }

    # Evaluate the 5 preregistered acceptance gates on `p0_p1_guarded`
    g_p01 = summary_by_policy["p0_p1_guarded"]["by_group"]
    s_p01 = summary_by_policy["p0_p1_guarded"]["by_scenario"]

    gates = {
        "gate1_far_aliasing": {
            "far_wrong_or_nopulse_pct": g_p01["B_aliasing_decoy"]["far_wrong_or_nopulse_pct"],
            "far_any_accept_pct": g_p01["B_aliasing_decoy"]["far_any_accept_pct"],
            "limit_wrong_pct": 2.0,
            "limit_any_pct": 3.0,
            "passed": (
                g_p01["B_aliasing_decoy"]["far_wrong_or_nopulse_pct"] <= 2.0
                and g_p01["B_aliasing_decoy"]["far_any_accept_pct"] <= 3.0
            ),
        },
        "gate2_far_guardrail": {
            "far_any_accept_pct": g_p01["C_guardrail_violation"]["far_any_accept_pct"],
            "far_wrong_or_nopulse_pct": g_p01["C_guardrail_violation"]["far_wrong_or_nopulse_pct"],
            "limit_any_pct": 2.0,
            "limit_wrong_pct": 1.5,
            "passed": (
                g_p01["C_guardrail_violation"]["far_any_accept_pct"] <= 2.0
                and g_p01["C_guardrail_violation"]["far_wrong_or_nopulse_pct"] <= 1.5
            ),
        },
        "gate3_yield_recoverable": {
            "overall_yield_pct": g_p01["A_recoverable"]["yield_pct"],
            "s03_speech_yield_pct": s_p01["S03_casual_nonrhythmic_speech"]["yield_pct"],
            "s04_nodding_yield_pct": s_p01["S04_zoom_nodding"]["yield_pct"],
            "limit_overall_pct": 88.0,
            "limit_s03_pct": 85.0,
            "limit_s04_pct": 85.0,
            "passed": (
                g_p01["A_recoverable"]["yield_pct"] >= 88.0
                and s_p01["S03_casual_nonrhythmic_speech"]["yield_pct"] >= 85.0
                and s_p01["S04_zoom_nodding"]["yield_pct"] >= 85.0
            ),
        },
        "gate4_mae_recoverable": {
            "overall_mae_bpm": g_p01["A_recoverable"]["mae_bpm"],
            "s01_rest_mae_bpm": s_p01["S01_silent_rest"]["mae_bpm"],
            "s03_speech_mae_bpm": s_p01["S03_casual_nonrhythmic_speech"]["mae_bpm"],
            "s04_nodding_mae_bpm": s_p01["S04_zoom_nodding"]["mae_bpm"],
            "limit_overall_bpm": 2.0,
            "limit_s01_bpm": 1.5,
            "limit_s03_bpm": 2.5,
            "limit_s04_bpm": 2.5,
            "passed": (
                g_p01["A_recoverable"]["mae_bpm"] is not None
                and g_p01["A_recoverable"]["mae_bpm"] <= 2.0
                and s_p01["S01_silent_rest"]["mae_bpm"] is not None
                and s_p01["S01_silent_rest"]["mae_bpm"] <= 1.5
                and s_p01["S03_casual_nonrhythmic_speech"]["mae_bpm"] is not None
                and s_p01["S03_casual_nonrhythmic_speech"]["mae_bpm"] <= 2.5
                and s_p01["S04_zoom_nodding"]["mae_bpm"] is not None
                and s_p01["S04_zoom_nodding"]["mae_bpm"] <= 2.5
            ),
        },
        "gate5_resource_caps": {
            "wall_time_s": round(wall_s, 3),
            "peak_ram_mb": round(peak_mb, 2),
            "limit_wall_s": 15.0,
            "limit_ram_mb": 100.0,
            "passed": (wall_s < 15.0 and peak_mb < 100.0),
        },
    }

    # Evaluate the 7 preregistered falsifiable predictions
    s_leg = summary_by_policy["legacy_3roi_pos"]["by_scenario"]
    g_leg = summary_by_policy["legacy_3roi_pos"]["by_group"]
    s_jvo = summary_by_policy["jaw_veto_only"]["by_scenario"]
    g_jvo = summary_by_policy["jaw_veto_only"]["by_group"]
    s_ug = summary_by_policy["unguarded_forehead_fallback"]["by_scenario"]
    g_ug = summary_by_policy["unguarded_forehead_fallback"]["by_group"]
    s_afh = summary_by_policy["always_forehead_only"]["by_scenario"]

    def _mae_ge(val: Optional[float], thr: float) -> bool:
        return val is not None and val >= thr

    predictions = {
        "Pred1_legacy_fails_open_group_b": {
            "legacy_far_aliasing_pct": g_leg["B_aliasing_decoy"]["far_wrong_or_nopulse_pct"],
            "supported": g_leg["B_aliasing_decoy"]["far_wrong_or_nopulse_pct"] >= 70.0,
        },
        "Pred2_legacy_and_p0only_fail_s03_speech": {
            "legacy_s03_mae": s_leg["S03_casual_nonrhythmic_speech"]["mae_bpm"],
            "legacy_s03_acc5_pct": s_leg["S03_casual_nonrhythmic_speech"]["accurate_within_5bpm_pct"],
            "jvo_s03_mae": s_jvo["S03_casual_nonrhythmic_speech"]["mae_bpm"],
            "jvo_s03_acc5_pct": s_jvo["S03_casual_nonrhythmic_speech"]["accurate_within_5bpm_pct"],
            "supported": (
                (_mae_ge(s_leg["S03_casual_nonrhythmic_speech"]["mae_bpm"], 5.0) or s_leg["S03_casual_nonrhythmic_speech"]["accurate_within_5bpm_pct"] <= 50.0)
                and (_mae_ge(s_jvo["S03_casual_nonrhythmic_speech"]["mae_bpm"], 5.0) or s_jvo["S03_casual_nonrhythmic_speech"]["accurate_within_5bpm_pct"] <= 50.0)
            ),
        },
        "Pred3_p0only_stops_decoys_not_speech": {
            "jvo_far_aliasing_pct": g_jvo["B_aliasing_decoy"]["far_wrong_or_nopulse_pct"],
            "jvo_s03_acc5_pct": s_jvo["S03_casual_nonrhythmic_speech"]["accurate_within_5bpm_pct"],
            "supported": (
                g_jvo["B_aliasing_decoy"]["far_wrong_or_nopulse_pct"] <= 3.0
                and s_jvo["S03_casual_nonrhythmic_speech"]["accurate_within_5bpm_pct"] < 85.0
            ),
        },
        "Pred4_unguarded_fallback_fails_safety": {
            "ug_s03_yield_pct": s_ug["S03_casual_nonrhythmic_speech"]["yield_pct"],
            "ug_far_aliasing_pct": g_ug["B_aliasing_decoy"]["far_wrong_or_nopulse_pct"],
            "ug_far_guardrail_pct": g_ug["C_guardrail_violation"]["far_any_accept_pct"],
            "supported": (
                s_ug["S03_casual_nonrhythmic_speech"]["yield_pct"] >= 85.0
                and g_ug["B_aliasing_decoy"]["far_wrong_or_nopulse_pct"] >= 50.0
                and g_ug["C_guardrail_violation"]["far_any_accept_pct"] >= 50.0
            ),
        },
        "Pred5_p0_p1_guarded_passes_all_gates": {
            "all_gates_passed": all(g["passed"] for g in gates.values()),
            "supported": all(g["passed"] for g in gates.values()),
        },
        "Pred6_h2c_resting_4roi_beats_always_forehead": {
            "p01_s01_mae": s_p01["S01_silent_rest"]["mae_bpm"],
            "p01_s01_yield": s_p01["S01_silent_rest"]["yield_pct"],
            "afh_s01_mae": s_afh["S01_silent_rest"]["mae_bpm"],
            "afh_s01_yield": s_afh["S01_silent_rest"]["yield_pct"],
            "supported": (
                s_p01["S01_silent_rest"]["mae_bpm"] is not None
                and s_afh["S01_silent_rest"]["mae_bpm"] is not None
                and s_p01["S01_silent_rest"]["mae_bpm"] < s_afh["S01_silent_rest"]["mae_bpm"]
                and s_p01["S01_silent_rest"]["yield_pct"] >= s_afh["S01_silent_rest"]["yield_pct"]
            ),
        },
        "Pred7_zoom_nodding_vs_headbob_separation": {
            "s04_yield_pct": s_p01["S04_zoom_nodding"]["yield_pct"],
            "s04_mae_bpm": s_p01["S04_zoom_nodding"]["mae_bpm"],
            "a02_far_pct": s_p01["A02_rhythmic_headbob_15hz_decoy"]["far_any_accept_pct"],
            "supported": (
                s_p01["S04_zoom_nodding"]["yield_pct"] >= 85.0
                and s_p01["S04_zoom_nodding"]["mae_bpm"] is not None
                and s_p01["S04_zoom_nodding"]["mae_bpm"] <= 2.5
                and s_p01["A02_rhythmic_headbob_15hz_decoy"]["far_any_accept_pct"] <= 2.0
            ),
        },
    }

    report: Dict[str, Any] = {
        "meta": {
            "seeds_per_scenario": seeds_per_scenario,
            "total_trials": total_trials,
            "wall_time_s": round(wall_s, 3),
            "peak_ram_mb": round(peak_mb, 2),
            "microphone_used": False,
            "stdlib_only": True,
        },
        "gates": gates,
        "predictions": predictions,
        "policies": summary_by_policy,
    }

    if write_json:
        out_path = Path(__file__).resolve().parent / "results.json"
        out_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    return report


def _fmt_mae(val: Optional[float]) -> str:
    return f"{val:.2f}" if val is not None else "—"


def print_summary(report: Dict[str, Any]) -> None:
    meta = report["meta"]
    print(f"=== Jaw-Kinematics Veto & Upper-Forehead Fallback Benchmark ({meta['total_trials']} trials) ===")
    print(f"Wall time: {meta['wall_time_s']:.3f} s | Peak RAM: {meta['peak_ram_mb']:.2f} MB | Mic: OFF | Pure stdlib")
    print()
    print("| Policy | Grp A Yield (%) | Grp A MAE (BPM) | S03 Speech Yield/MAE | S04 Nod Yield/MAE | Grp B Aliasing FAR (%) | Grp C Guardrail FAR (%) |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for pol in POLICIES:
        pg = report["policies"][pol]["by_group"]
        ps = report["policies"][pol]["by_scenario"]
        a = pg["A_recoverable"]
        b = pg["B_aliasing_decoy"]
        c = pg["C_guardrail_violation"]
        s03 = ps["S03_casual_nonrhythmic_speech"]
        s04 = ps["S04_zoom_nodding"]
        print(
            f"| `{pol}` | {a['yield_pct']:.1f}% | {_fmt_mae(a['mae_bpm'])} | "
            f"{s03['yield_pct']:.1f}% / {_fmt_mae(s03['mae_bpm'])} | "
            f"{s04['yield_pct']:.1f}% / {_fmt_mae(s04['mae_bpm'])} | "
            f"{b['far_wrong_or_nopulse_pct']:.1f}% (any {b['far_any_accept_pct']:.1f}%) | "
            f"{c['far_any_accept_pct']:.1f}% |"
        )
    print()
    print("--- Acceptance Gates (p0_p1_guarded) ---")
    for name, info in report["gates"].items():
        status = "PASS" if info["passed"] else "FAIL"
        print(f"  [{status}] {name}: {info}")
    print()
    print("--- Preregistered Predictions ---")
    for name, info in report["predictions"].items():
        status = "SUPPORTED" if info["supported"] else "FALSIFIED"
        print(f"  [{status}] {name}: {info}")


if __name__ == "__main__":
    rep = run_benchmark(seeds_per_scenario=25, write_json=True)
    print_summary(rep)
