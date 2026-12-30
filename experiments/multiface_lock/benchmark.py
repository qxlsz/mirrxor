"""Executable 200-scenario adversarial benchmark harness for the 5-state primary-face lock.

Runs strictly single-threaded, pure Python stdlib, deterministic across runs.
Evaluates three trackers on the exact same 200 seeded scenarios (seeds 1000..1199):
    1. current_strict_veto  (models macpulse/stream.py len(faces) != 1 veto)
    2. naive_largest_face   (unsafe relaxation picking largest face without state machine)
    3. five_state_primary_lock (our preregistered 5-state primary-face lock)

Writes reproducible JSON artifact to experiments/multiface_lock/results.json.
"""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import resource
import sys
import time
from typing import Any, Callable, Deque, Dict, List, Optional, Set, Tuple

from .baselines import CurrentStrictVetoTracker, NaiveLargestFaceTracker
from .lock import LockConfig, LockFrameOutput, LockState, PrimaryFaceLock
from .scenarios import Scenario, iter_scenarios, match_gt_person


@dataclass
class ScenarioAudit:
    scenario_id: str
    category: str
    subtype: str
    seed: int
    is_adversarial: bool
    recovered_clean_window: bool
    valid_window_frames: int
    silent_mixed_window_frames: int
    had_silent_mixed_window: bool
    had_same_epoch_identity_switch: bool
    epoch_count: int
    entered_coast: bool
    entered_reset: bool
    ignored_background_faces: int
    reset_reasons: List[str]


def audit_scenario(
    scenario: Scenario,
    tracker_factory: Callable[[LockConfig], Any],
    cfg: LockConfig,
) -> ScenarioAudit:
    """Run one tracker on one scenario with O(1)-amortized sliding-window GT auditing."""
    tracker = tracker_factory(cfg)

    # O(1) sliding window over trailing window_seconds within the active identity_epoch
    active_win_epoch: Optional[int] = None
    win_deque: Deque[Tuple[float, Optional[str]]] = deque()
    win_pid_counts: Dict[str, int] = {}

    epoch_matched_pids: Dict[int, Set[str]] = defaultdict(set)
    seen_epochs: Set[int] = set()
    reset_reasons: List[str] = []

    valid_window_frames = 0
    clean_window_frames = 0
    silent_mixed_window_frames = 0
    entered_coast = False
    entered_reset = False
    last_state: Optional[str] = None
    last_out: Optional[LockFrameOutput] = None

    win_s = cfg.window_seconds
    locked_val = LockState.LOCKED.value
    coast_val = LockState.OCCLUDED_COAST.value
    reset_val = LockState.REACQUIRE_OR_RESET.value

    for frame in scenario.frames:
        # Tracker ONLY receives raw FaceDetection objects (never GT person_id or depth!)
        dets = [gf.detection for gf in frame.gt_faces]
        out: LockFrameOutput = tracker.step(
            frame.timestamp, dets, is_detector_tick=frame.is_detector_tick
        )
        last_out = out

        if out.lock_state == coast_val:
            entered_coast = True
        if out.lock_state == reset_val:
            entered_reset = True
            if last_state != reset_val:
                reset_reasons.append(out.reason)
        last_state = out.lock_state

        if out.identity_epoch != active_win_epoch:
            active_win_epoch = out.identity_epoch
            win_deque.clear()
            win_pid_counts.clear()

        matched_pid: Optional[str] = None
        if out.lock_state == locked_val:
            seen_epochs.add(out.identity_epoch)
            matched_pid = match_gt_person(out.primary_box, frame.gt_faces)
            if matched_pid is not None:
                epoch_matched_pids[out.identity_epoch].add(matched_pid)
                win_pid_counts[matched_pid] = win_pid_counts.get(matched_pid, 0) + 1
        win_deque.append((frame.timestamp, matched_pid))

        cutoff_t = frame.timestamp - win_s - 1e-6
        while win_deque and win_deque[0][0] < cutoff_t:
            _, old_pid = win_deque.popleft()
            if old_pid is not None:
                cnt = win_pid_counts[old_pid] - 1
                if cnt <= 0:
                    del win_pid_counts[old_pid]
                else:
                    win_pid_counts[old_pid] = cnt

        if out.window_valid:
            valid_window_frames += 1
            n_pids = len(win_pid_counts)
            if n_pids > 1:
                silent_mixed_window_frames += 1
            elif n_pids == 1:
                clean_window_frames += 1

    had_same_epoch_switch = any(len(pids) > 1 for pids in epoch_matched_pids.values())
    return ScenarioAudit(
        scenario_id=scenario.scenario_id,
        category=scenario.category,
        subtype=scenario.subtype,
        seed=scenario.seed,
        is_adversarial=scenario.is_adversarial,
        recovered_clean_window=clean_window_frames > 0,
        valid_window_frames=valid_window_frames,
        silent_mixed_window_frames=silent_mixed_window_frames,
        had_silent_mixed_window=silent_mixed_window_frames > 0,
        had_same_epoch_identity_switch=had_same_epoch_switch,
        epoch_count=len(seen_epochs),
        entered_coast=entered_coast,
        entered_reset=entered_reset,
        ignored_background_faces=last_out.ignored_background_faces if last_out else 0,
        reset_reasons=reset_reasons,
    )


def summarize_tracker(audits: List[ScenarioAudit]) -> Dict[str, Any]:
    by_cat: Dict[str, List[ScenarioAudit]] = defaultdict(list)
    for a in audits:
        by_cat[a.category].append(a)

    cat_summary: Dict[str, Any] = {}
    for cat, items in by_cat.items():
        n = len(items)
        rec = sum(1 for x in items if x.recovered_clean_window)
        mixed = sum(1 for x in items if x.had_silent_mixed_window)
        same_ep = sum(1 for x in items if x.had_same_epoch_identity_switch)
        coasted = sum(1 for x in items if x.entered_coast)
        reset_n = sum(1 for x in items if x.entered_reset)
        reasons = Counter(r for x in items for r in x.reset_reasons)
        sub_breakdown: Dict[str, Dict[str, int]] = {}
        for sub in sorted({x.subtype for x in items}):
            sub_items = [x for x in items if x.subtype == sub]
            sub_breakdown[sub] = {
                "n": len(sub_items),
                "recovered": sum(1 for x in sub_items if x.recovered_clean_window),
                "silent_mixed_windows": sum(1 for x in sub_items if x.had_silent_mixed_window),
                "same_epoch_switches": sum(1 for x in sub_items if x.had_same_epoch_identity_switch),
                "entered_coast": sum(1 for x in sub_items if x.entered_coast),
                "entered_reset": sum(1 for x in sub_items if x.entered_reset),
            }
        cat_summary[cat] = {
            "n": n,
            "recovered_clean_windows": rec,
            "recovery_rate": round(rec / n, 4) if n else 0.0,
            "silent_mixed_window_scenarios": mixed,
            "same_epoch_switch_scenarios": same_ep,
            "entered_coast_scenarios": coasted,
            "entered_reset_scenarios": reset_n,
            "ignored_background_faces_total": sum(x.ignored_background_faces for x in items),
            "top_reset_reasons": dict(reasons.most_common(6)),
            "subtypes": sub_breakdown,
        }

    adv_items = [a for a in audits if a.is_adversarial]
    return {
        "total_scenarios": len(audits),
        "global_silent_mixed_window_scenarios": sum(1 for a in audits if a.had_silent_mixed_window),
        "global_same_epoch_switch_scenarios": sum(
            1 for a in audits if a.had_same_epoch_identity_switch
        ),
        "adversarial_total": len(adv_items),
        "adversarial_silent_mixed_window_scenarios": sum(
            1 for a in adv_items if a.had_silent_mixed_window
        ),
        "adversarial_same_epoch_switch_scenarios": sum(
            1 for a in adv_items if a.had_same_epoch_identity_switch
        ),
        "categories": cat_summary,
    }


def evaluate_gates(
    proto_summary: Dict[str, Any], elapsed_s: float, peak_rss_mb: float
) -> Dict[str, Any]:
    cats = proto_summary["categories"]
    g1_rate = cats["background_passerby"]["recovery_rate"]
    g2_rate = cats["persistent_35pct_bg"]["recovery_rate"]
    g3_rate = cats["occlusion_hand_wave"]["recovery_rate"]
    g4_adv_mixed = proto_summary["adversarial_silent_mixed_window_scenarios"]
    g4_adv_ep = proto_summary["adversarial_same_epoch_switch_scenarios"]
    g5_global_mixed = proto_summary["global_silent_mixed_window_scenarios"]
    g5_global_ep = proto_summary["global_same_epoch_switch_scenarios"]

    gates = {
        "G1_passerby_recovery_ge_90pct": {
            "measured": g1_rate,
            "threshold": ">= 0.90",
            "pass": g1_rate >= 0.90,
        },
        "G2_persistent_35pct_recovery_ge_90pct": {
            "measured": g2_rate,
            "threshold": ">= 0.90",
            "pass": g2_rate >= 0.90,
        },
        "G3_occlusion_hand_wave_recovery_ge_90pct": {
            "measured": g3_rate,
            "threshold": ">= 0.90",
            "pass": g3_rate >= 0.90,
        },
        "G4_adversarial_zero_silent_identity_mix": {
            "measured_mixed_windows": g4_adv_mixed,
            "measured_same_epoch_switches": g4_adv_ep,
            "threshold": "0 / 100",
            "pass": (g4_adv_mixed == 0 and g4_adv_ep == 0),
        },
        "G5_global_zero_silent_identity_mix": {
            "measured_mixed_windows": g5_global_mixed,
            "measured_same_epoch_switches": g5_global_ep,
            "threshold": "0 / 200",
            "pass": (g5_global_mixed == 0 and g5_global_ep == 0),
        },
        "G6_resource_cap_lt_15s_lt_100mb": {
            "elapsed_s": round(elapsed_s, 3),
            "peak_rss_mb": round(peak_rss_mb, 2),
            "threshold": "< 15.0 s and < 100.0 MB",
            "pass": (elapsed_s < 15.0 and peak_rss_mb < 100.0),
        },
    }
    gates["ALL_GATES_PASSED"] = all(v["pass"] for v in gates.values())
    return gates


def run_benchmark(write_path: Optional[Path] = None) -> Dict[str, Any]:
    t0 = time.perf_counter()
    cfg = LockConfig()

    trackers = {
        "current_strict_veto": CurrentStrictVetoTracker,
        "naive_largest_face": NaiveLargestFaceTracker,
        "five_state_primary_lock": PrimaryFaceLock,
    }

    audits_by_tracker: Dict[str, List[ScenarioAudit]] = {name: [] for name in trackers}
    n_scenarios = 0
    for sc in iter_scenarios():
        n_scenarios += 1
        for name, factory in trackers.items():
            audits_by_tracker[name].append(audit_scenario(sc, factory, cfg))

    tracker_results: Dict[str, Any] = {}
    failed_scenarios: Dict[str, List[Dict[str, Any]]] = {}
    for name, audits in audits_by_tracker.items():
        tracker_results[name] = summarize_tracker(audits)
        if name == "five_state_primary_lock":
            failed_scenarios[name] = [
                asdict(a)
                for a in audits
                if (
                    (not a.is_adversarial and not a.recovered_clean_window)
                    or a.had_silent_mixed_window
                    or a.had_same_epoch_identity_switch
                )
            ]

    elapsed_s = time.perf_counter() - t0
    ru = resource.getrusage(resource.RUSAGE_SELF)
    # macOS ru_maxrss is in bytes; Linux is in KiB
    peak_rss_mb = ru.ru_maxrss / (1024.0 * 1024.0) if sys.platform == "darwin" else ru.ru_maxrss / 1024.0

    gates = evaluate_gates(tracker_results["five_state_primary_lock"], elapsed_s, peak_rss_mb)

    deterministic_payload = json.dumps(tracker_results, sort_keys=True).encode("utf-8")
    digest = hashlib.sha256(deterministic_payload).hexdigest()

    report: Dict[str, Any] = {
        "benchmark_version": "1.1.0",
        "python_version": sys.version.split()[0],
        "seed_range": "1000..1199",
        "total_scenarios": n_scenarios,
        "elapsed_s": round(elapsed_s, 3),
        "peak_rss_mb": round(peak_rss_mb, 2),
        "results_sha256": digest,
        "gates": gates,
        "trackers": tracker_results,
        "prototype_anomalies": failed_scenarios["five_state_primary_lock"],
    }

    if write_path is not None:
        write_path.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return report


def _print_summary(report: Dict[str, Any]) -> None:
    print(f"=== 200-Scenario Multi-Face Lock Benchmark ({report['elapsed_s']:.3f}s, {report['peak_rss_mb']:.1f} MB RSS) ===")
    print(f"Deterministic SHA-256: {report['results_sha256']}\n")
    header = f"{'Tracker':24s} | {'Cat A Pass':10s} | {'Cat B 35%':10s} | {'Cat C Occ':10s} | {'Adv Mix/100':11s} | {'SameEp/100':10s}"
    print(header)
    print("-" * len(header))
    for name, tr in report["trackers"].items():
        c = tr["categories"]
        a = f"{c['background_passerby']['recovered_clean_windows']:2d}/{c['background_passerby']['n']:2d}"
        b = f"{c['persistent_35pct_bg']['recovered_clean_windows']:2d}/{c['persistent_35pct_bg']['n']:2d}"
        cc = f"{c['occlusion_hand_wave']['recovered_clean_windows']:2d}/{c['occlusion_hand_wave']['n']:2d}"
        am = f"{tr['adversarial_silent_mixed_window_scenarios']:3d}/{tr['adversarial_total']:3d}"
        ae = f"{tr['adversarial_same_epoch_switch_scenarios']:3d}/{tr['adversarial_total']:3d}"
        print(f"{name:24s} | {a:10s} | {b:10s} | {cc:10s} | {am:11s} | {ae:10s}")

    print("\n=== Preregistered Gates (five_state_primary_lock) ===")
    for k, v in report["gates"].items():
        if k == "ALL_GATES_PASSED":
            print(f"ALL_GATES_PASSED: {v}")
        else:
            status = "PASS" if v["pass"] else "FAIL"
            print(f"  [{status}] {k}: {v}")
    if report["prototype_anomalies"]:
        print(f"\nPrototype anomalies ({len(report['prototype_anomalies'])}):")
        for item in report["prototype_anomalies"][:10]:
            print(f"  - {item['scenario_id']} ({item['category']}/{item['subtype']}): {item}")


def main() -> int:
    out_path = Path(__file__).resolve().parent / "results.json"
    report = run_benchmark(write_path=out_path)
    _print_summary(report)
    return 0 if report["gates"]["ALL_GATES_PASSED"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
