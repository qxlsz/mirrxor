"""End-to-end 4-stage Device Bench Session Replay Orchestrator."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import HARNESS_SCHEMA, SESSION_SCHEMA
from .bench_runner import run_bench_cohort_gates, run_compression_check
from .ble_validator import validate_ble_packets_file
from .lag_v3 import (
    CameraWindowEstimate,
    PairDecision,
    WINDOW_S,
    camera_window_from_dict,
    estimate_camera_window,
    normalize_ref_source,
    pair_window_lag_v3,
    summarize_pair_decisions,
)
from .shortcut_validator import validate_shortcut_file


def _reject_nan_constant(token: str) -> None:
    raise ValueError(f"Non-finite JSON constant not allowed: {token}")


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_nan_constant)


def _load_camera_windows(
    session_dir: Path,
    camera_cfg: Mapping[str, Any],
) -> Tuple[List[CameraWindowEstimate], Dict[str, Any]]:
    """Load camera windows from camera_trace.json (Lag-v3 FFT) or camera_windows.jsonl."""
    trace_rel = camera_cfg.get("trace_path")
    windows_rel = camera_cfg.get("windows_path")

    if trace_rel:
        trace_path = session_dir / str(trace_rel)
        data = _load_json(trace_path)
        signal = [float(x) for x in data["signal"]]
        fs_hz = float(data.get("fs_hz", 30.0))
        starts = data.get("window_starts_s")
        if starts is None:
            step_s = float(camera_cfg.get("window_step_s", 5.0))
            duration_s = len(signal) / fs_hz
            starts = []
            t = 0.0
            while t + WINDOW_S <= duration_s + 1e-9:
                starts.append(round(t, 4))
                t += step_s
        windows: List[CameraWindowEstimate] = []
        for idx, start_s in enumerate(starts):
            wid = f"w_{idx:04d}_{int(round(float(start_s)))}s"
            windows.append(
                estimate_camera_window(signal, float(start_s), window_id=wid, fs_hz=fs_hz)
            )
        meta = {
            "mode": "raw_trace_fft",
            "fs_hz": fs_hz,
            "sample_count": len(signal),
            "window_count": len(windows),
        }
        return windows, meta

    if windows_rel:
        win_path = session_dir / str(windows_rel)
        windows = []
        for idx, line in enumerate(win_path.read_text(encoding="utf-8").splitlines()):
            stripped = line.strip()
            if not stripped:
                continue
            row = json.loads(stripped, parse_constant=_reject_nan_constant)
            windows.append(camera_window_from_dict(row, idx))
        meta = {
            "mode": "pre_extracted_jsonl",
            "window_count": len(windows),
        }
        return windows, meta

    return [], {"mode": "none", "window_count": 0}


def _compute_cross_device_delta(
    decisions_by_source: Mapping[str, Sequence[PairDecision]],
) -> Optional[Dict[str, Any]]:
    """Compare paired reference estimates across Apple Watch and BLE strap without mixing."""
    watch_key = None
    ble_key = None
    for key, decs in decisions_by_source.items():
        if not decs:
            continue
        src = decs[0].ref_source
        if src == "apple_watch_workout" and watch_key is None:
            watch_key = key
        elif src == "ble_chest_strap" and ble_key is None:
            ble_key = key

    if watch_key is None or ble_key is None:
        return None

    watch_map = {
        d.window_id: d
        for d in decisions_by_source[watch_key]
        if d.accepted and d.ref_bpm is not None
    }
    ble_map = {
        d.window_id: d
        for d in decisions_by_source[ble_key]
        if d.accepted and d.ref_bpm is not None
    }
    shared_ids = sorted(set(watch_map) & set(ble_map))
    if not shared_ids:
        return {
            "provenance_separated": True,
            "watch_source_key": watch_key,
            "ble_source_key": ble_key,
            "overlap_windows": 0,
            "mean_signed_delta_bpm": None,
            "cross_device_mae_bpm": None,
            "max_abs_delta_bpm": None,
        }

    deltas = [
        watch_map[wid].ref_bpm - ble_map[wid].ref_bpm
        for wid in shared_ids
        if watch_map[wid].ref_bpm is not None and ble_map[wid].ref_bpm is not None
    ]
    abs_deltas = [abs(x) for x in deltas]
    return {
        "provenance_separated": True,
        "watch_source_key": watch_key,
        "ble_source_key": ble_key,
        "overlap_windows": len(deltas),
        "mean_signed_delta_bpm": round(sum(deltas) / len(deltas), 4),
        "cross_device_mae_bpm": round(sum(abs_deltas) / len(abs_deltas), 4),
        "max_abs_delta_bpm": round(max(abs_deltas), 4),
    }


def evaluate_session(session_dir: Path) -> Dict[str, Any]:
    """Run all 4 readiness stages on a session bundle directory fail-closed."""
    session_dir = Path(session_dir).resolve()
    manifest_path = session_dir / "session_manifest.json"
    manifest = _load_json(manifest_path)

    if not isinstance(manifest, Mapping) or manifest.get("schema") != SESSION_SCHEMA:
        raise ValueError(f"Unsupported or invalid session manifest schema in {manifest_path}")

    session_id = str(manifest["session_id"])
    description = str(manifest.get("description", ""))
    platform = str(manifest.get("platform", "unknown"))
    session_start_epoch_ms = int(manifest["session_start_epoch_ms"])
    sources_cfg: Mapping[str, Any] = manifest.get("sources", {})
    camera_cfg: Mapping[str, Any] = manifest.get("camera", {})
    capture_spec: Mapping[str, Any] = manifest["capture_spec"]
    cohort_cfg: Optional[Mapping[str, Any]] = manifest.get("bench_cohort")

    blocking_reasons: List[str] = []
    remediation_steps: List[str] = []

    # ------------------------------------------------------------------
    # STAGE 1: Packet Integrity & Clock-Skew Gate (<= 5 s)
    # ------------------------------------------------------------------
    source_results: Dict[str, Dict[str, Any]] = {}
    stage1_ok = True
    stage1_diagnostics: List[str] = []

    if "watch_shortcut" in sources_cfg:
        ws_cfg = sources_cfg["watch_shortcut"]
        ws_path = session_dir / str(ws_cfg["path"])
        ws_res = validate_shortcut_file(
            ws_path,
            session_start_epoch_ms=session_start_epoch_ms,
            require_clock_check=bool(ws_cfg.get("require_clock_check", True)),
        )
        canonical_ref, _ = normalize_ref_source(ws_cfg.get("ref_source", "apple_watch_workout"))
        ws_res["ref_source"] = canonical_ref
        ws_res["tau_mode"] = str(ws_cfg.get("tau_mode", "prior_7p0"))
        ws_res["tau_bench_cal_s"] = float(ws_cfg.get("tau_bench_cal_s", 7.0))
        source_results["watch_shortcut"] = ws_res
        stage1_diagnostics.extend(ws_res["diagnostics"])
        if not ws_res["ok"]:
            stage1_ok = False
            if ws_res["clock_skew_status"] == "warn_skew":
                blocking_reasons.append("watch_clock_skew_exceeded")
                remediation_steps.append(
                    "Enable Settings -> General -> Date & Time -> Set Automatically on iPhone and re-run MirrXor Watch Sync."
                )
            else:
                blocking_reasons.append("watch_shortcut_invalid")
                remediation_steps.append(
                    "Re-export Apple Watch Shortcut payload; fix malformed timestamps, ordering, or out-of-range BPM rows."
                )

    if "ble_hr" in sources_cfg:
        ble_cfg = sources_cfg["ble_hr"]
        ble_path = session_dir / str(ble_cfg["path"])
        ble_res = validate_ble_packets_file(
            ble_path,
            session_start_epoch_ms=session_start_epoch_ms,
        )
        canonical_ref, _ = normalize_ref_source(ble_cfg.get("ref_source", "ble_chest_strap"))
        ble_res["ref_source"] = canonical_ref
        ble_res["tau_mode"] = "none"
        ble_res["tau_bench_cal_s"] = 0.0
        source_results["ble_hr"] = ble_res
        stage1_diagnostics.extend(ble_res["diagnostics"])
        if not ble_res["ok"]:
            stage1_ok = False
            blocking_reasons.append("ble_packet_stream_invalid")
            remediation_steps.append(
                "Check BLE 0x180D strap connection and packet framing; truncated or out-of-order 0x2A37 frames were rejected fail-closed."
            )

    stage1_report = {
        "ok": stage1_ok,
        "status": "pass" if stage1_ok else "fail_closed",
        "sources": {
            key: {
                k: v
                for k, v in val.items()
                if k not in ("times_s", "bpms")
            }
            for key, val in sorted(source_results.items())
        },
        "diagnostics": stage1_diagnostics,
    }

    # ------------------------------------------------------------------
    # STAGE 2: Compression & Capture Preflight (bench compression-check)
    # ------------------------------------------------------------------
    stage2_res = run_compression_check(capture_spec)
    stage2_ok = bool(stage2_res["ok"])
    if not stage2_ok:
        blocking_reasons.append("compression_preflight_rejected")
        remediation_steps.append(
            "Record at lossless MRXR / ProRes or H.264 >= 0.08 bppf (CRF <= 22, >= 24 fps) before pairing."
        )

    # ------------------------------------------------------------------
    # STAGE 3: ref_source-Aware Lag-Alignment v3 Pairing
    # ------------------------------------------------------------------
    has_camera = bool(camera_cfg.get("trace_path") or camera_cfg.get("windows_path"))
    stage3_sources: Dict[str, Dict[str, Any]] = {}
    decisions_by_source: Dict[str, List[PairDecision]] = {}
    camera_meta: Dict[str, Any] = {"mode": "skipped", "window_count": 0}
    stage3_diagnostics: List[str] = []

    if not has_camera or not source_results:
        stage3_status = "skipped"
        stage3_ok = True
        stage3_diagnostics.append("Lag-v3 pairing skipped (no camera+wearable stream pair declared).")
    elif not stage1_ok or not stage2_ok:
        stage3_status = "blocked_by_preflight"
        stage3_ok = False
        stage3_diagnostics.append(
            "Lag-v3 pairing halted fail-closed by Stage 1/2 gate; 0 paired windows emitted."
        )
    else:
        camera_windows, camera_meta = _load_camera_windows(session_dir, camera_cfg)
        for src_key in sorted(source_results):
            src_data = source_results[src_key]
            times_s = src_data["times_s"]
            bpms = src_data["bpms"]
            ref_source = src_data["ref_source"]
            tau_mode = src_data["tau_mode"]
            tau_cal = src_data["tau_bench_cal_s"]

            decs: List[PairDecision] = [
                pair_window_lag_v3(
                    cam,
                    times_s,
                    bpms,
                    ref_source=ref_source,
                    tau_mode=tau_mode,
                    tau_bench_cal=tau_cal,
                )
                for cam in camera_windows
            ]
            decisions_by_source[src_key] = decs
            summary = summarize_pair_decisions(decs, wrong_threshold_bpm=2.0)
            stage3_sources[src_key] = summary
            mae_txt = f"{summary['mae_bpm']:.2f} BPM" if summary["mae_bpm"] is not None else "n/a"
            stage3_diagnostics.append(
                f"{src_key} ({summary['ref_source']}, tau={summary['tau_hat_s']:.1f}s): "
                f"{summary['accepted_windows']}/{summary['total_windows']} accepted "
                f"({summary['acceptance_rate'] * 100.0:.1f}%), MAE={mae_txt}, "
                f"wrong_accepts(>2 BPM)={summary['wrong_accept_count']} "
                f"({summary['wrong_accept_rate_pct']:.2f}%)."
            )

        total_acc = sum(s["accepted_windows"] for s in stage3_sources.values())
        any_wrong_exceeded = any(
            s["wrong_accept_rate_pct"] > 2.0 for s in stage3_sources.values()
        )
        if total_acc == 0:
            stage3_ok = False
            stage3_status = "fail_closed"
            blocking_reasons.append("lag_v3_no_steady_pairs")
            remediation_steps.append(
                "Zero steady camera+wearable windows passed Lag-v3 3-segment & reference guards (e.g., guided breathing or motion transient). Repeat steady resting capture."
            )
        elif any_wrong_exceeded:
            stage3_ok = False
            stage3_status = "fail_closed"
            blocking_reasons.append("lag_v3_wrong_accept_rate_exceeded")
            remediation_steps.append(
                "Lag-v3 wrong-accept rate exceeded 2% threshold; inspect ref_source provenance and device lag calibration."
            )
        else:
            stage3_ok = True
            stage3_status = "pass"

    cross_device = _compute_cross_device_delta(decisions_by_source)
    total_accepted_pairs = sum(s["accepted_windows"] for s in stage3_sources.values())
    stage3_report = {
        "ok": stage3_ok,
        "status": stage3_status,
        "camera": camera_meta,
        "total_accepted_pairs": total_accepted_pairs,
        "sources": stage3_sources,
        "cross_device_comparison": cross_device,
        "diagnostics": stage3_diagnostics,
    }

    # ------------------------------------------------------------------
    # STAGE 4: Unified bench change-gates & fairness-gates (Optional Cohort)
    # ------------------------------------------------------------------
    if cohort_cfg is not None:
        cohort_path = session_dir / str(cohort_cfg["windows_path"])
        stage4_report = run_bench_cohort_gates(cohort_path, cohort_cfg)
        stage4_ok = bool(stage4_report["ok"])
        if not stage4_ok:
            blocking_reasons.append("bench_cohort_gates_failed")
            remediation_steps.append(
                "Resolve unified bench change-gates / fairness-gates blockers (check people_not_scored, test_windows_without_reference, and people_without_calibration)."
            )
    else:
        stage4_ok = True
        stage4_report = {
            "ok": True,
            "status": "skipped",
            "validate": None,
            "change_gates": None,
            "fairness_gates": None,
            "r1_r3_guards": None,
            "diagnostics": ["Cohort bench gates skipped (single-session hardware preflight)."],
        }

    overall_go = stage1_ok and stage2_ok and stage3_ok and stage4_ok
    verdict = "GO" if overall_go else "FAIL-CLOSED"

    return {
        "schema": HARNESS_SCHEMA,
        "session_id": session_id,
        "description": description,
        "platform": platform,
        "verdict": verdict,
        "blocking_reasons": blocking_reasons,
        "remediation_steps": remediation_steps,
        "stages": {
            "stage1_clock_and_packets": stage1_report,
            "stage2_compression_preflight": {
                k: v for k, v in stage2_res.items() if k != "report"
            },
            "stage3_lag_v3_pairing": stage3_report,
            "stage4_bench_cohort_gates": stage4_report,
        },
    }
