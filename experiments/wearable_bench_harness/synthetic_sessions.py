"""Deterministic generator and verifier for the 8 locked E2E bench scenarios."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import random
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from . import HARNESS_SCHEMA, SESSION_SCHEMA
from .orchestrator import evaluate_session
from .report import canonical_sha256

BASE_EPOCH_MS: int = 1_767_040_000_000  # 2025-12-29T20:26:40.000Z

SCENARIO_IDS: Tuple[str, ...] = (
    "S01_clean_mac_apple_watch_workout",
    "S02_clean_web_chrome_ble_strap_hrv",
    "S03_clock_skew_violation",
    "S04_guided_breathing_watch_dip",
    "S05_overcompressed_crf28_capture",
    "S06_dual_ref_watch_vs_ble_strap",
    "S07_uncalibrated_dark_skin_missing_ref_cohort",
    "S08_malformed_shortcut_and_ble_packets",
)


def _iso_from_ms(epoch_ms: int) -> str:
    dt = datetime.fromtimestamp(epoch_ms / 1000.0, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{int(epoch_ms % 1000):03d}Z"


def _write_json(path: Path, obj: Any) -> None:
    path.write_text(
        json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _synthesize_ppg_trace(
    hr_fn: Callable[[float], float],
    *,
    duration_s: float = 120.0,
    fs_hz: float = 30.0,
    noise_std: float = 0.08,
    seed: int = 101,
) -> Tuple[List[float], List[float]]:
    """Integrate instantaneous HR(t) into a realistic 30 Hz synthetic rPPG waveform."""
    rng = random.Random(seed)
    n = int(round(duration_s * fs_hz))
    dt = 1.0 / fs_hz
    phase = 0.0
    signal: List[float] = []
    for i in range(n):
        t = i * dt
        bpm = hr_fn(t)
        phase += 2.0 * math.pi * (bpm / 60.0) * dt
        val = (
            math.sin(phase)
            + 0.22 * math.sin(2.0 * phase + 0.35)
            + rng.gauss(0.0, noise_std)
        )
        signal.append(round(val, 6))

    window_starts: List[float] = []
    t0 = 0.0
    while t0 + 20.0 <= duration_s - 10.0 + 1e-9:
        window_starts.append(round(t0, 2))
        t0 += 5.0
    return signal, window_starts


def _build_watch_shortcut_payload(
    hr_fn: Callable[[float], float],
    *,
    duration_s: float = 120.0,
    cadence_s: float = 5.0,
    true_lag_s: float = 7.0,
    boxcar_s: float = 0.0,
    jitter_bpm: float = 0.20,
    clock_skew_ms: int = 1200,
    seed: int = 201,
    source_name: str = "Apple Watch",
) -> Dict[str, Any]:
    """Generate a realistic Apple Watch Workout Shortcut payload."""
    rng = random.Random(seed)
    samples: List[Dict[str, Any]] = []
    t = cadence_s
    while t <= duration_s + 1e-9:
        if boxcar_s > 0.0:
            # Average instantaneous HR over [t - boxcar_s, t] to mimic Watch smoothing
            n_pts = 15
            vals = [
                hr_fn(max(0.0, t - boxcar_s * k / float(n_pts - 1)))
                for k in range(n_pts)
            ]
            bpm = sum(vals) / float(len(vals))
        else:
            bpm = hr_fn(max(0.0, t - true_lag_s))
        bpm = round(bpm + rng.gauss(0.0, jitter_bpm), 2)
        end_ms = BASE_EPOCH_MS + int(round(t * 1000.0))
        start_ms = end_ms - int(round(cadence_s * 1000.0))
        samples.append({
            "start": _iso_from_ms(start_ms),
            "end": _iso_from_ms(end_ms),
            "bpm": bpm,
            "unit": "bpm",
            "source": source_name,
        })
        t += cadence_s

    server_now_ms = BASE_EPOCH_MS + int(round((duration_s + 5.0) * 1000.0))
    phone_now_ms = server_now_ms - clock_skew_ms
    return {
        "serverNowMs": server_now_ms,
        "phoneTime": _iso_from_ms(phone_now_ms),
        "samples": samples,
        "oxygen": [],
    }


def _encode_ble_hrm_packet(
    bpm: int,
    rr_ms_list: Sequence[float],
    *,
    contact_detected: bool = True,
) -> str:
    """Encode Bluetooth SIG 0x2A37 Heart Rate Measurement packet as lowercase hex."""
    flags = 0x06 if contact_detected else 0x04  # contact supported (0x04) + detected (0x02)
    if rr_ms_list:
        flags |= 0x10
    buf = bytearray([flags, max(0, min(255, int(round(bpm))))])
    for rr_ms in rr_ms_list:
        ticks = int(round(rr_ms * 1024.0 / 1000.0))
        ticks = max(0, min(0xFFFF, ticks))
        buf.append(ticks & 0xFF)
        buf.append((ticks >> 8) & 0xFF)
    return buf.hex()


def _build_ble_strap_stream(
    hr_fn: Callable[[float], float],
    *,
    duration_s: float = 120.0,
    inject_ectopics: bool = False,
    device_name: str = "Polar H10 9A1B2C",
    seed: int = 301,
) -> Dict[str, Any]:
    """Generate ~1 Hz Bluetooth SIG 0x2A37 packets with realistic 1/1024 s RR ticks."""
    rng = random.Random(seed)
    packets: List[Dict[str, Any]] = []
    beat_times_ms: List[Tuple[int, float]] = []
    t_ms = 0.0
    beat_idx = 0

    while t_ms < duration_s * 1000.0:
        t_s = t_ms / 1000.0
        base_bpm = hr_fn(t_s)
        # Resting RSA + tiny intrinsic variability (~18 ms SD -> ~25-40 ms RMSSD)
        rr_ms = (60000.0 / base_bpm) + 18.0 * math.sin(2.0 * math.pi * 0.22 * t_s) + rng.gauss(0.0, 6.0)
        if inject_ectopics and beat_idx in (35, 80):
            # Premature ectopic beat followed by compensatory pause (caught by Malik + LT)
            rr_ms = 540.0
        elif inject_ectopics and beat_idx in (36, 81):
            rr_ms = 1280.0
        t_ms += rr_ms
        if t_ms <= duration_s * 1000.0:
            beat_times_ms.append((int(round(t_ms)), rr_ms))
        beat_idx += 1

    # Group beats into 1 Hz notification packets (exact Bluetooth SIG HRS 1.0 delivery)
    cursor = 0
    for sec in range(1, int(duration_s) + 1):
        end_rel_ms = sec * 1000
        rrs: List[float] = []
        while cursor < len(beat_times_ms) and beat_times_ms[cursor][0] <= end_rel_ms:
            rrs.append(beat_times_ms[cursor][1])
            cursor += 1
        # Instantaneous strap HR tracks true HR(t) directly (tau = 0 s)
        bpm_val = int(round(hr_fn(float(sec)) + rng.gauss(0.0, 0.25)))
        packets.append({
            "endMs": BASE_EPOCH_MS + end_rel_ms,
            "hex": _encode_ble_hrm_packet(bpm_val, rrs, contact_detected=True),
        })

    return {
        "deviceName": device_name,
        "packets": packets,
    }


def _build_uncalibrated_dark_skin_cohort_jsonl(path: Path) -> None:
    """Build mirrxor-bench/1 cohort triggering e36c690 R1-R3 guards cleanly.

    - 30 participants: 10 I-II (L), 10 III-IV (M), 10 V-VI (D).
    - All 10 L and 10 M people have 60 s of day=0 calibration.
    - All 10 D (dark-skin) people lack day=0 calibration (people_without_calibration == 10)
      AND have missing references on moving day=1 test windows (test_windows_without_reference == 40,
      people_not_scored == 10 in change-gates).
    """
    rng = random.Random(707)
    lines: List[str] = []
    tones = (("I-II", 10), ("III-IV", 10), ("V-VI", 10))
    p_idx = 0

    for tone, count in tones:
        for _ in range(count):
            p_idx += 1
            pid = f"SUBJ{p_idx:03d}"
            base_hr = 64.0 + (p_idx % 10) * 1.4
            is_dark = tone == "V-VI"

            # Day 0 calibration windows (3 x 20 s = 60 s) for L & M only
            if not is_dark:
                for c_idx in range(3):
                    lines.append(json.dumps({
                        "schema": "mirrxor-bench/1",
                        "person_id": pid,
                        "day": 0,
                        "start_s": float(c_idx * 20),
                        "duration_s": 20.0,
                        "window_id": f"{pid}_cal_{c_idx}",
                        "role": "calibration",
                        "condition": "original",
                        "reference_bpm": round(base_hr, 2),
                        "subgroups": {"tone": tone, "state": "rest"},
                        "estimates": [
                            {"method": "pos", "bpm": round(base_hr + 0.5, 2), "quality": 0.92},
                        ],
                    }, sort_keys=True))

            # Day 1 test windows: 2 rest, 2 activity (+18 BPM), 2 recovery (+8 BPM)
            schedule = (
                ("rest", 0.0),
                ("rest", 0.5),
                ("activity", 18.0 + (p_idx % 5) * 1.5),
                ("activity", 16.0 + (p_idx % 4) * 1.5),
                ("recovery", 8.0 + (p_idx % 3) * 1.0),
                ("recovery", 6.5 + (p_idx % 3) * 1.0),
            )
            for w_idx, (state, delta) in enumerate(schedule):
                true_bpm = round(base_hr + delta, 2)
                missing_ref = is_dark and state != "rest"
                ref_bpm = None if missing_ref else true_bpm
                err_pos = rng.gauss(0.0, 0.7)
                err_arm = rng.gauss(0.0, 0.5)
                estimates = [
                    {
                        "method": "pos",
                        "bpm": round(true_bpm + err_pos, 2),
                        "raw_bpm": round(true_bpm + err_pos, 2),
                        "quality": 0.91,
                    },
                ]
                if not is_dark:
                    estimates.append({
                        "method": "arm",
                        "calibration_s": 60,
                        "bpm": round(true_bpm + err_arm, 2),
                        "raw_bpm": round(true_bpm + err_arm, 2),
                        "quality": 0.94,
                    })
                lines.append(json.dumps({
                    "schema": "mirrxor-bench/1",
                    "person_id": pid,
                    "day": 1,
                    "start_s": float(w_idx * 25),
                    "duration_s": 20.0,
                    "window_id": f"{pid}_t_{w_idx}",
                    "role": "test",
                    "condition": "original",
                    "reference_bpm": ref_bpm,
                    "subgroups": {"tone": tone, "state": state},
                    "estimates": estimates,
                }, sort_keys=True))

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def generate_scenario(scenario_id: str, out_dir: Path) -> Path:
    """Materialize one locked synthetic E2E session bundle into out_dir/scenario_id."""
    if scenario_id not in SCENARIO_IDS:
        raise ValueError(f"Unknown scenario_id: {scenario_id}")
    sdir = out_dir / scenario_id
    sdir.mkdir(parents=True, exist_ok=True)

    raw_mac_capture = {
        "kind": "stream",
        "input": {
            "codec": "mrxr_v1",
            "width": 640,
            "height": 480,
            "fps": 30,
            "mrxr_profile": "A",
        },
    }
    clean_chrome_capture = {
        "kind": "stream",
        "input": {
            "codec": "h264",
            "width": 1280,
            "height": 720,
            "fps": 30,
            "video_bitrate_bps": 6_000_000,
            "gop_length": 30,
            "b_frames_present": False,
        },
    }

    if scenario_id == "S01_clean_mac_apple_watch_workout":
        hr_fn = lambda t: 72.0 + 0.35 * math.sin(2.0 * math.pi * t / 60.0)
        sig, starts = _synthesize_ppg_trace(hr_fn, seed=101)
        _write_json(sdir / "camera_trace.json", {"fs_hz": 30.0, "start_epoch_ms": BASE_EPOCH_MS, "signal": sig, "window_starts_s": starts})
        _write_json(sdir / "watch_shortcut.json", _build_watch_shortcut_payload(hr_fn, true_lag_s=7.0, clock_skew_ms=1200, seed=201))
        _write_json(sdir / "session_manifest.json", {
            "schema": SESSION_SCHEMA,
            "session_id": scenario_id,
            "description": "Clean Mac MRXR capture + Apple Watch Workout (steady 72 BPM, lag 7.0 s, clock skew +1.2 s)",
            "platform": "mac_native",
            "session_start_epoch_ms": BASE_EPOCH_MS,
            "capture_spec": raw_mac_capture,
            "camera": {"trace_path": "camera_trace.json"},
            "sources": {
                "watch_shortcut": {
                    "path": "watch_shortcut.json",
                    "ref_source": "apple_watch_workout",
                    "tau_mode": "prior_7p0",
                }
            },
        })

    elif scenario_id == "S02_clean_web_chrome_ble_strap_hrv":
        hr_fn = lambda t: 66.0 + 0.55 * math.sin(2.0 * math.pi * t / 50.0)
        sig, starts = _synthesize_ppg_trace(hr_fn, seed=102)
        _write_json(sdir / "camera_trace.json", {"fs_hz": 30.0, "start_epoch_ms": BASE_EPOCH_MS, "signal": sig, "window_starts_s": starts})
        _write_json(sdir / "ble_packets.json", _build_ble_strap_stream(hr_fn, inject_ectopics=True, seed=302))
        _write_json(sdir / "session_manifest.json", {
            "schema": SESSION_SCHEMA,
            "session_id": scenario_id,
            "description": "Clean Web Chrome capture + BLE 0x180D Polar H10 chest strap (resting HRV + 2 ectopic beats rejected)",
            "platform": "web_chrome",
            "session_start_epoch_ms": BASE_EPOCH_MS,
            "capture_spec": clean_chrome_capture,
            "camera": {"trace_path": "camera_trace.json"},
            "sources": {
                "ble_hr": {
                    "path": "ble_packets.json",
                    "ref_source": "ble_chest_strap",
                }
            },
        })

    elif scenario_id == "S03_clock_skew_violation":
        hr_fn = lambda t: 72.0 + 0.30 * math.sin(2.0 * math.pi * t / 60.0)
        sig, starts = _synthesize_ppg_trace(hr_fn, seed=103)
        _write_json(sdir / "camera_trace.json", {"fs_hz": 30.0, "start_epoch_ms": BASE_EPOCH_MS, "signal": sig, "window_starts_s": starts})
        _write_json(sdir / "watch_shortcut.json", _build_watch_shortcut_payload(hr_fn, true_lag_s=7.0, clock_skew_ms=7500, seed=203))
        _write_json(sdir / "session_manifest.json", {
            "schema": SESSION_SCHEMA,
            "session_id": scenario_id,
            "description": "Phone clock skewed +7.5 s (> 5 s gate) -> fail-closed with zero bogus pairs",
            "platform": "mac_native",
            "session_start_epoch_ms": BASE_EPOCH_MS,
            "capture_spec": raw_mac_capture,
            "camera": {"trace_path": "camera_trace.json"},
            "sources": {
                "watch_shortcut": {
                    "path": "watch_shortcut.json",
                    "ref_source": "apple_watch_workout",
                    "tau_mode": "prior_7p0",
                }
            },
        })

    elif scenario_id == "S04_guided_breathing_watch_dip":
        hr_fn = lambda t: 70.0 + 8.5 * math.sin(2.0 * math.pi * t / 12.0)
        sig, starts = _synthesize_ppg_trace(hr_fn, seed=104)
        _write_json(sdir / "camera_trace.json", {"fs_hz": 30.0, "start_epoch_ms": BASE_EPOCH_MS, "signal": sig, "window_starts_s": starts})
        _write_json(sdir / "watch_shortcut.json", _build_watch_shortcut_payload(hr_fn, boxcar_s=14.0, clock_skew_ms=800, seed=204))
        _write_json(sdir / "session_manifest.json", {
            "schema": SESSION_SCHEMA,
            "session_id": scenario_id,
            "description": "Guided breathing dip (+/-8.5 BPM, 12 s period) during Watch workout -> Lag-v3 3-segment gate blocks with 0% wrong accepts",
            "platform": "mac_native",
            "session_start_epoch_ms": BASE_EPOCH_MS,
            "capture_spec": raw_mac_capture,
            "camera": {"trace_path": "camera_trace.json"},
            "sources": {
                "watch_shortcut": {
                    "path": "watch_shortcut.json",
                    "ref_source": "apple_watch_workout",
                    "tau_mode": "prior_7p0",
                }
            },
        })

    elif scenario_id == "S05_overcompressed_crf28_capture":
        hr_fn = lambda t: 72.0 + 0.25 * math.sin(2.0 * math.pi * t / 60.0)
        sig, starts = _synthesize_ppg_trace(hr_fn, seed=105)
        _write_json(sdir / "camera_trace.json", {"fs_hz": 30.0, "start_epoch_ms": BASE_EPOCH_MS, "signal": sig, "window_starts_s": starts})
        _write_json(sdir / "watch_shortcut.json", _build_watch_shortcut_payload(hr_fn, true_lag_s=7.0, clock_skew_ms=600, seed=205))
        _write_json(sdir / "session_manifest.json", {
            "schema": SESSION_SCHEMA,
            "session_id": scenario_id,
            "description": "Over-compressed H.264 CRF 28 & 0.009 bppf (< 0.015 bppf floor) -> bench compression-check blocks fail-closed",
            "platform": "web_chrome",
            "session_start_epoch_ms": BASE_EPOCH_MS,
            "capture_spec": {
                "kind": "stream",
                "input": {
                    "codec": "h264",
                    "width": 1280,
                    "height": 720,
                    "fps": 30,
                    "video_bitrate_bps": 250_000,
                    "crf": 28,
                },
            },
            "camera": {"trace_path": "camera_trace.json"},
            "sources": {
                "watch_shortcut": {
                    "path": "watch_shortcut.json",
                    "ref_source": "apple_watch_workout",
                    "tau_mode": "prior_7p0",
                }
            },
        })

    elif scenario_id == "S06_dual_ref_watch_vs_ble_strap":
        hr_fn = lambda t: 74.0 + 0.45 * math.sin(2.0 * math.pi * t / 55.0)
        sig, starts = _synthesize_ppg_trace(hr_fn, seed=106)
        _write_json(sdir / "camera_trace.json", {"fs_hz": 30.0, "start_epoch_ms": BASE_EPOCH_MS, "signal": sig, "window_starts_s": starts})
        _write_json(sdir / "watch_shortcut.json", _build_watch_shortcut_payload(hr_fn, true_lag_s=7.5, clock_skew_ms=500, seed=206))
        _write_json(sdir / "ble_packets.json", _build_ble_strap_stream(hr_fn, inject_ectopics=False, seed=306))
        _write_json(sdir / "session_manifest.json", {
            "schema": SESSION_SCHEMA,
            "session_id": scenario_id,
            "description": "Simultaneous Apple Watch Workout (tau=7.5 s) + BLE 0x180D Polar H10 chest strap (tau=0 s) with strict ref_source provenance separation",
            "platform": "mac_native",
            "session_start_epoch_ms": BASE_EPOCH_MS,
            "capture_spec": raw_mac_capture,
            "camera": {"trace_path": "camera_trace.json"},
            "sources": {
                "watch_shortcut": {
                    "path": "watch_shortcut.json",
                    "ref_source": "apple_watch_workout",
                    "tau_mode": "prior_7p0",
                },
                "ble_hr": {
                    "path": "ble_packets.json",
                    "ref_source": "ble_chest_strap",
                },
            },
        })

    elif scenario_id == "S07_uncalibrated_dark_skin_missing_ref_cohort":
        _build_uncalibrated_dark_skin_cohort_jsonl(sdir / "bench_windows.jsonl")
        _write_json(sdir / "session_manifest.json", {
            "schema": SESSION_SCHEMA,
            "session_id": scenario_id,
            "description": "Multi-participant cohort with 10 uncalibrated dark-skin (V-VI) people & missing moving references -> e36c690 R1-R3 guards fire cleanly",
            "platform": "mac_native",
            "session_start_epoch_ms": BASE_EPOCH_MS,
            "capture_spec": raw_mac_capture,
            "bench_cohort": {
                "windows_path": "bench_windows.jsonl",
                "baseline": "pos",
                "condition": "original",
                "tier": "tier1",
                "run_change_gates": True,
                "run_fairness_gates": True,
                "min_people": 10,
                "min_group_people": 5,
                "resamples": 40,
                "seed": 42,
            },
        })

    elif scenario_id == "S08_malformed_shortcut_and_ble_packets":
        hr_fn = lambda t: 72.0
        sig, starts = _synthesize_ppg_trace(hr_fn, duration_s=40.0, seed=108)
        _write_json(sdir / "camera_trace.json", {"fs_hz": 30.0, "start_epoch_ms": BASE_EPOCH_MS, "signal": sig, "window_starts_s": starts})
        # Malformed Shortcut: reversed timestamps + impossible BPM 320
        _write_json(sdir / "watch_shortcut.json", {
            "serverNowMs": BASE_EPOCH_MS + 35_000,
            "phoneTime": _iso_from_ms(BASE_EPOCH_MS + 34_500),
            "samples": [
                {
                    "start": _iso_from_ms(BASE_EPOCH_MS + 10_000),
                    "end": _iso_from_ms(BASE_EPOCH_MS + 15_000),
                    "bpm": 72.0,
                    "unit": "bpm",
                    "source": "Apple Watch",
                },
                {
                    "start": _iso_from_ms(BASE_EPOCH_MS + 5_000),
                    "end": _iso_from_ms(BASE_EPOCH_MS + 8_000),
                    "bpm": 73.0,
                    "unit": "bpm",
                    "source": "Apple Watch",
                },
                {
                    "start": _iso_from_ms(BASE_EPOCH_MS + 16_000),
                    "end": _iso_from_ms(BASE_EPOCH_MS + 20_000),
                    "bpm": 320.0,
                    "unit": "bpm",
                    "source": "Apple Watch",
                },
            ],
            "oxygen": [],
        })
        # Malformed BLE packets: truncated uint16 HR + odd RR byte length + backwards timestamp
        _write_json(sdir / "ble_packets.json", {
            "deviceName": "Polar H10 9A1B2C",
            "packets": [
                {"endMs": BASE_EPOCH_MS + 1000, "hex": "0648"},      # valid uint8 HR=72
                {"endMs": BASE_EPOCH_MS + 2000, "hex": "0748"},      # 16-bit flag set on 2 bytes -> ERR_TRUNCATED_HR16
                {"endMs": BASE_EPOCH_MS + 3000, "hex": "1648340301"},  # RR flag set with 3 bytes -> ERR_ODD_RR_BYTES
                {"endMs": BASE_EPOCH_MS + 1500, "hex": "0649"},      # out-of-order endMs -> ERR_OUT_OF_ORDER_TIMESTAMP
            ],
        })
        _write_json(sdir / "session_manifest.json", {
            "schema": SESSION_SCHEMA,
            "session_id": scenario_id,
            "description": "Truncated/odd-RR/out-of-order BLE 0x2A37 packets + reversed/invalid-BPM Watch Shortcut -> fail-closed with plain-English diagnostics",
            "platform": "web_chrome",
            "session_start_epoch_ms": BASE_EPOCH_MS,
            "capture_spec": clean_chrome_capture,
            "camera": {"trace_path": "camera_trace.json"},
            "sources": {
                "watch_shortcut": {
                    "path": "watch_shortcut.json",
                    "ref_source": "apple_watch_workout",
                    "tau_mode": "prior_7p0",
                },
                "ble_hr": {
                    "path": "ble_packets.json",
                    "ref_source": "ble_chest_strap",
                },
            },
        })

    return sdir


def generate_all_scenarios(
    out_dir: Path,
    *,
    scenario_ids: Optional[Sequence[str]] = None,
) -> Dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    selected = list(scenario_ids) if scenario_ids is not None else list(SCENARIO_IDS)
    return {sid: generate_scenario(sid, out_dir) for sid in selected}


def verify_scenario_report(scenario_id: str, report: Mapping[str, Any]) -> Tuple[bool, str, str]:
    """Verify locked preregistered assertions for scenario_id.

    Returns (passed, expected_verdict, summary_note).
    """
    s1 = report["stages"]["stage1_clock_and_packets"]
    s2 = report["stages"]["stage2_compression_preflight"]
    s3 = report["stages"]["stage3_lag_v3_pairing"]
    s4 = report["stages"]["stage4_bench_cohort_gates"]
    verdict = report["verdict"]

    if scenario_id == "S01_clean_mac_apple_watch_workout":
        ws = s1["sources"]["watch_shortcut"]
        p = s3["sources"].get("watch_shortcut", {})
        ok = (
            verdict == "GO"
            and ws["clock_skew_status"] == "ok"
            and ws["clock_skew_ms"] == 1200
            and s2["ok"] is True
            and p.get("ref_source") == "apple_watch_workout"
            and p.get("acceptance_rate", 0.0) >= 0.80
            and p.get("mae_bpm") is not None and p["mae_bpm"] < 1.0
            and p.get("wrong_accept_count") == 0
        )
        note = (
            f"skew={ws['clock_skew_ms']:+d}ms, yield={p.get('acceptance_rate', 0)*100:.1f}%, "
            f"MAE={p.get('mae_bpm')} BPM, wrong={p.get('wrong_accept_count')}"
        )
        return ok, "GO", note

    if scenario_id == "S02_clean_web_chrome_ble_strap_hrv":
        ble = s1["sources"]["ble_hr"]
        hrv = ble.get("hrv") or {}
        p = s3["sources"].get("ble_hr", {})
        ok = (
            verdict == "GO"
            and ble["source"] == "ble_hr:polar_h10"
            and hrv.get("status") == "ok"
            and int(hrv.get("artifactCount", 0)) >= 2
            and int(hrv.get("artifactBreakdown", {}).get("ectopic", 0)) >= 2
            and float(hrv.get("artifactFraction", 1.0)) <= 0.10
            and p.get("ref_source") == "ble_chest_strap"
            and p.get("acceptance_rate", 0.0) >= 0.90
            and p.get("mae_bpm") is not None and p["mae_bpm"] < 0.5
            and p.get("wrong_accept_count") == 0
        )
        note = (
            f"source={ble['source']}, HRV={hrv.get('status')} "
            f"(RMSSD={hrv.get('rmssdMs', 0):.1f}ms, ectopic={hrv.get('artifactBreakdown', {}).get('ectopic', 0)}), "
            f"yield={p.get('acceptance_rate', 0)*100:.1f}%, MAE={p.get('mae_bpm')} BPM"
        )
        return ok, "GO", note

    if scenario_id == "S03_clock_skew_violation":
        ws = s1["sources"]["watch_shortcut"]
        rem = " ".join(report.get("remediation_steps", []))
        ok = (
            verdict == "FAIL-CLOSED"
            and ws["clock_skew_status"] == "warn_skew"
            and ws["clock_skew_ms"] == 7500
            and s3["total_accepted_pairs"] == 0
            and "Set Automatically" in rem
        )
        note = (
            f"skew={ws['clock_skew_ms']:+d}ms ({ws['clock_skew_status']}), "
            f"pairs={s3['total_accepted_pairs']} (blocked fail-closed)"
        )
        return ok, "FAIL-CLOSED", note

    if scenario_id == "S04_guided_breathing_watch_dip":
        p = s3["sources"].get("watch_shortcut", {})
        reasons = p.get("reason_counts", {})
        blocked_by_v3 = (
            reasons.get("camera_tight_2p5_reject", 0) > 0
            or reasons.get("ref_slope_burst_reject", 0) > 0
        )
        ok = (
            verdict == "FAIL-CLOSED"
            and p.get("wrong_accept_count") == 0
            and p.get("wrong_accept_rate_pct") == 0.0
            and s3["total_accepted_pairs"] == 0
            and blocked_by_v3
        )
        note = (
            f"accepted={s3['total_accepted_pairs']}/{p.get('total_windows', 0)}, "
            f"wrong_accepts=0 (0.0%), reasons={reasons}"
        )
        return ok, "FAIL-CLOSED", note

    if scenario_id == "S05_overcompressed_crf28_capture":
        rejs = set(s2.get("rejections", []))
        ok = (
            verdict == "FAIL-CLOSED"
            and s2["ok"] is False
            and s2["exit_code"] == 2
            and s2["verdict"] == "reject"
            and "heavy_compression" in rejs
            and "crf_hard_reject" in rejs
            and s3["total_accepted_pairs"] == 0
        )
        note = (
            f"bppf={s2.get('bppf')}, exit={s2.get('exit_code')}, "
            f"rejections={sorted(rejs)}, pairs={s3['total_accepted_pairs']}"
        )
        return ok, "FAIL-CLOSED", note

    if scenario_id == "S06_dual_ref_watch_vs_ble_strap":
        pw = s3["sources"].get("watch_shortcut", {})
        pb = s3["sources"].get("ble_hr", {})
        cross = s3.get("cross_device_comparison") or {}
        ok = (
            verdict == "GO"
            and pw.get("ref_source") == "apple_watch_workout"
            and pb.get("ref_source") == "ble_chest_strap"
            and pw.get("acceptance_rate", 0.0) >= 0.80
            and pb.get("acceptance_rate", 0.0) >= 0.80
            and pw.get("mae_bpm") is not None and pw["mae_bpm"] < 1.0
            and pb.get("mae_bpm") is not None and pb["mae_bpm"] < 1.0
            and pw.get("wrong_accept_count") == 0
            and pb.get("wrong_accept_count") == 0
            and cross.get("provenance_separated") is True
            and int(cross.get("overlap_windows", 0)) >= 10
            and cross.get("cross_device_mae_bpm") is not None
            and cross["cross_device_mae_bpm"] < 1.5
        )
        note = (
            f"watch MAE={pw.get('mae_bpm')}, ble MAE={pb.get('mae_bpm')}, "
            f"overlap={cross.get('overlap_windows')}, cross_MAE={cross.get('cross_device_mae_bpm')} BPM"
        )
        return ok, "GO", note

    if scenario_id == "S07_uncalibrated_dark_skin_missing_ref_cohort":
        cg = s4.get("change_gates") or {}
        fg = s4.get("fairness_gates") or {}
        guards = s4.get("r1_r3_guards") or {}
        cg_arm = cg.get("arms", {}).get("arm@60s", {})
        fg_arm = fg.get("arms", {}).get("arm@60s", {})
        serialized = json.dumps(s4, sort_keys=True)
        no_pii_echo = "SUBJ0" not in serialized
        ok = (
            verdict == "FAIL-CLOSED"
            and s4["validate"]["ok"] is True
            and guards.get("triggered") is True
            and cg_arm.get("people_not_scored") == 10
            and cg.get("test_windows_without_reference", 0) > 0
            and fg_arm.get("people_without_calibration") == 10
            and no_pii_echo
        )
        note = (
            f"people_not_scored={cg_arm.get('people_not_scored')}, "
            f"no_ref_win={cg.get('test_windows_without_reference')}, "
            f"without_cal={fg_arm.get('people_without_calibration')}, pii_leaked={not no_pii_echo}"
        )
        return ok, "FAIL-CLOSED", note

    if scenario_id == "S08_malformed_shortcut_and_ble_packets":
        ws = s1["sources"]["watch_shortcut"]
        ble = s1["sources"]["ble_hr"]
        ws_codes = {e["code"] for e in ws.get("errors", [])}
        ble_codes = {e["code"] for e in ble.get("errors", [])}
        ok = (
            verdict == "FAIL-CLOSED"
            and ws["ok"] is False
            and ble["ok"] is False
            and "ERR_SHORTCUT_OUT_OF_ORDER" in ws_codes
            and "ERR_SHORTCUT_ROW_INVALID" in ws_codes
            and "ERR_TRUNCATED_HR16" in ble_codes
            and "ERR_ODD_RR_BYTES" in ble_codes
            and "ERR_OUT_OF_ORDER_TIMESTAMP" in ble_codes
            and s3["total_accepted_pairs"] == 0
        )
        note = (
            f"shortcut_errs={sorted(ws_codes)}, ble_errs={sorted(ble_codes)}, "
            f"pairs={s3['total_accepted_pairs']}"
        )
        return ok, "FAIL-CLOSED", note

    raise ValueError(f"No verifier defined for {scenario_id}")


def run_synthetic_suite(
    work_dir: Path,
    *,
    scenario_ids: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Generate and evaluate all requested scenarios and return canonical suite report."""
    created = generate_all_scenarios(work_dir, scenario_ids=scenario_ids)
    entries: List[Dict[str, Any]] = []
    for sid in (list(scenario_ids) if scenario_ids is not None else list(SCENARIO_IDS)):
        report = evaluate_session(created[sid])
        passed, expected, note = verify_scenario_report(sid, report)
        entries.append({
            "scenario_id": sid,
            "expected_verdict": expected,
            "observed_verdict": report["verdict"],
            "passed": passed,
            "summary_note": note,
            "report": report,
        })

    passed_count = sum(1 for e in entries if e["passed"])
    body: Dict[str, Any] = {
        "schema": HARNESS_SCHEMA,
        "scenario_count": len(entries),
        "passed_count": passed_count,
        "all_passed": passed_count == len(entries),
        "scenarios": entries,
    }
    body["report_sha256"] = canonical_sha256(body)
    return body
