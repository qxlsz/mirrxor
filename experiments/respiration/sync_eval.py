"""Deterministic synthetic asynchronous belt-video clock-sync benchmark.

Evaluates the offline belt-reference adapter (`affine_trigger_gated`) against
two naive alignment baselines (`naive_start_offset` and `naive_xcorr_align`)
across 8 synthetic asynchronous-clock and confounder stress conditions:
  1. clean_async_baseline: realistic offset + small crystal drift (35-65 ppm)
  2. clock_drift_moderate_gate: 450-750 ppm drift breaching 100 ms gate if uncorrected
  3. clock_drift_severe_rate_shift: 12,000-22,000 ppm nominal-rate skew across rate steps
  4. clock_reset_nonlinear_jump: mid-session forward/backward belt clock reset
  5. missed_triggers: missing midpoint/end bursts, dropped tap, or stray tap
  6. dropped_belt_spans: clean sync with per-window gaps, 14 s dropouts, flatlines, clipping
  7. silent_nod_decoy_rigid: Block D quiet breathing + common-mode 0.25-0.30 Hz head nods
  8. silent_nod_decoy_nonrigid_limit: Block D boundary test (symmetric non-rigid shoulder bob)

Pure Python standard library (Python 3.9+). Uses synthetic fixtures only: no
cameras, no physical sensors, no participant files, and no hardware claims.

Run:
    python3 experiments/respiration/sync_eval.py
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path
from statistics import mean
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from .belt_adapter import (
        BeltStreamLog,
        SyncConfig,
        VideoStreamLog,
        align_session_windows,
        is_decoy_lock,
    )
    from .estimator import (
        estimate_compensated_onset_hybrid,
        estimate_vertical_profile_fft,
    )
except ImportError:
    from belt_adapter import (
        BeltStreamLog,
        SyncConfig,
        VideoStreamLog,
        align_session_windows,
        is_decoy_lock,
    )
    from estimator import (
        estimate_compensated_onset_hybrid,
        estimate_vertical_profile_fft,
    )


BURST_OFFSETS_S = (0.0, 0.45, 1.30)


def _clothing_texture(y: float, x: int) -> float:
    """Identical collar/shoulder luminance texture to synthetic_eval.py."""
    edge = 42.0 / (1.0 + math.exp(-0.75 * (y - 10.0)))
    folds = 12.0 * math.sin(0.55 * y + 0.15 * x) + 6.0 * math.cos(0.9 * y - 0.1 * x)
    return 90.0 + edge + folds


def _render_patch(
    displacement_px: float,
    rng: random.Random,
    rows: int = 16,
    cols: int = 2,
    noise_sigma: float = 0.25,
) -> List[List[float]]:
    """Render a synthetic 2D grayscale ROI shifted upward by displacement_px."""
    patch: List[List[float]] = []
    for r in range(rows):
        y_src = r + displacement_px
        row_vals: List[float] = []
        for c in range(cols):
            val = _clothing_texture(y_src, c) + rng.gauss(0.0, noise_sigma)
            row_vals.append(max(0.0, min(255.0, val)))
        patch.append(row_vals)
    return patch


class _SessionPhysiology:
    """Piecewise-continuous synthetic respiratory signal across a multi-window session."""

    def __init__(
        self,
        window_specs: Sequence[Dict[str, Any]],
        session_duration_s: float,
        rng: random.Random,
    ) -> None:
        self.window_specs = list(window_specs)
        self.session_duration_s = session_duration_s
        # Build per-window continuous cycles and exact onset lists
        self._segments: List[Dict[str, Any]] = []
        self.true_window_bpms: List[float] = []

        # Partition entire timeline [0, session_duration_s] by window boundaries
        # so outside-window gaps smoothly continue neighboring rates.
        boundaries: List[Tuple[float, float, Dict[str, Any]]] = []
        for i, spec in enumerate(self.window_specs):
            seg_start = 0.0 if i == 0 else self.window_specs[i - 1]["end_s"]
            seg_end = session_duration_s if i == len(self.window_specs) - 1 else spec["end_s"]
            boundaries.append((seg_start, seg_end, spec))

        for seg_start, seg_end, spec in boundaries:
            kind = spec["kind"]
            amp = float(spec.get("amp_px", 0.36))
            if kind == "quiet":
                bpm = float(spec["bpm"])
                phase = rng.uniform(0.0, 2.0 * math.pi)
                self._segments.append(
                    {
                        "start_s": seg_start,
                        "end_s": seg_end,
                        "kind": "quiet",
                        "bpm": bpm,
                        "amp": amp,
                        "phase": phase,
                    }
                )
                self.true_window_bpms.append(round(bpm, 2))
            elif kind == "speech":
                mean_ibi = 60.0 / float(spec["bpm"])
                w_start = float(spec["start_s"])
                w_end = float(spec["end_s"])
                onsets: List[float] = []
                t_cur = seg_start + rng.uniform(0.6, min(2.8, mean_ibi * 0.5))
                while t_cur < seg_end - 0.5:
                    onsets.append(t_cur)
                    ibi = max(2.4, min(9.2, rng.gauss(mean_ibi, 0.25 * mean_ibi)))
                    t_cur += ibi
                insp_durs = [rng.uniform(0.40, 0.55) for _ in onsets]
                cycle_amps = [amp * rng.uniform(0.85, 1.20) for _ in onsets]
                win_onsets = [t for t in onsets if w_start <= t <= w_end]
                if len(win_onsets) >= 2:
                    true_bpm = 60.0 * (len(win_onsets) - 1) / (win_onsets[-1] - win_onsets[0])
                else:
                    true_bpm = float(spec["bpm"])
                self._segments.append(
                    {
                        "start_s": seg_start,
                        "end_s": seg_end,
                        "kind": "speech",
                        "onsets": onsets,
                        "insp_durs": insp_durs,
                        "cycle_amps": cycle_amps,
                        "mean_ibi": mean_ibi,
                    }
                )
                self.true_window_bpms.append(round(true_bpm, 2))
            else:
                raise ValueError(f"Unknown physiology kind: {kind}")

    def eval_at(self, t: float) -> float:
        """Evaluate true respiratory chest displacement (px-equivalent) at t_true."""
        seg = self._segments[-1]
        for cand in self._segments:
            if cand["start_s"] <= t < cand["end_s"]:
                seg = cand
                break
        if seg["kind"] == "quiet":
            freq_hz = seg["bpm"] / 60.0
            return seg["amp"] * math.sin(2.0 * math.pi * freq_hz * t + seg["phase"])

        onsets = seg["onsets"]
        if not onsets:
            return 0.0
        insp_durs = seg["insp_durs"]
        cycle_amps = seg["cycle_amps"]
        if t < onsets[0]:
            u = max(0.0, (t - seg["start_s"]) / max(0.5, onsets[0] - seg["start_s"]))
            return cycle_amps[0] * (0.6 - 1.6 * u)
        for idx, t0 in enumerate(onsets):
            t_next = onsets[idx + 1] if idx + 1 < len(onsets) else seg["end_s"] + seg["mean_ibi"]
            if t0 <= t < t_next:
                t_in = insp_durs[idx]
                a = cycle_amps[idx]
                dt = t - t0
                if dt <= t_in:
                    u = dt / t_in
                    return -a + 2.0 * a * 0.5 * (1.0 - math.cos(math.pi * u))
                exp_dur = max(0.5, (t_next - t0) - t_in)
                u = min(1.0, (dt - t_in) / exp_dur)
                return a * (1.0 - 2.0 * (u ** 0.85))
        return 0.0


def _build_layout(
    n_windows: int,
    window_dur_s: float = 60.0,
) -> Tuple[List[Tuple[float, float]], Tuple[float, float, float], float]:
    """Place start, withheld midpoint, and end bursts bracketing disjoint windows."""
    start_burst_t0 = 3.0
    first_half = n_windows // 2
    windows: List[Tuple[float, float]] = []
    cur = 8.0
    for _ in range(first_half):
        windows.append((cur, cur + window_dur_s))
        cur += window_dur_s
    mid_burst_t0 = cur + 3.0
    cur = mid_burst_t0 + 5.0
    for _ in range(n_windows - first_half):
        windows.append((cur, cur + window_dur_s))
        cur += window_dur_s
    end_burst_t0 = cur + 3.0
    total_dur_s = end_burst_t0 + 5.0
    return windows, (start_burst_t0, mid_burst_t0, end_burst_t0), total_dur_s


def _simulate_trial(
    condition: str,
    trial_idx: int,
    seed: int,
) -> Dict[str, Any]:
    """Build one asynchronous video + belt session and evaluate all 3 alignment methods."""
    rng = random.Random(seed)
    video_capture_fps = 30.0
    estimator_fps = 15.0
    belt_hz = 50.0

    # Configure condition-specific window schedules, clock drift, trigger/belt faults, and decoys
    window_faults: Dict[int, str] = {}
    trigger_fault: Optional[str] = None
    clock_jump: Optional[Tuple[float, float]] = None  # (at_true_s, jump_belt_s)
    decoy_mode: Optional[str] = None
    decoy_bpm: Optional[float] = None
    true_drift_ppm = rng.choice([-1.0, 1.0]) * rng.uniform(35.0, 65.0)
    expect_sync_valid = True

    if condition == "clean_async_baseline":
        n_windows = 3
        raw_specs = [
            {"kind": "quiet", "bpm": 10.0 + (trial_idx % 3) * 2.0},
            {"kind": "speech", "bpm": 10.0 + (trial_idx % 4) * 1.5},
            {"kind": "quiet", "bpm": 16.0 + (trial_idx % 3) * 2.0},
        ]
    elif condition == "clock_drift_moderate_gate":
        n_windows = 5
        true_drift_ppm = (1.0 if trial_idx % 2 == 0 else -1.0) * (480.0 + trial_idx * 75.0)
        raw_specs = [
            {"kind": "quiet", "bpm": 8.0 + (trial_idx % 2)},
            {"kind": "quiet", "bpm": 14.0 + (trial_idx % 2)},
            {"kind": "quiet", "bpm": 20.0 - (trial_idx % 2)},
            {"kind": "speech", "bpm": 11.0 + (trial_idx % 3)},
            {"kind": "quiet", "bpm": 17.0 + (trial_idx % 2)},
        ]
    elif condition == "clock_drift_severe_rate_shift":
        n_windows = 6
        # Severe nominal-rate skew (1.4% - 2.3%): stretches clock & shifts boundaries across rate steps
        true_drift_ppm = (1.0 if trial_idx % 2 == 0 else -1.0) * (14000.0 + trial_idx * 3000.0)
        raw_specs = [
            {"kind": "quiet", "bpm": 8.0},
            {"kind": "quiet", "bpm": 22.0},
            {"kind": "quiet", "bpm": 9.0},
            {"kind": "quiet", "bpm": 24.0},
            {"kind": "quiet", "bpm": 8.5},
            {"kind": "quiet", "bpm": 21.0},
        ]
    elif condition == "clock_reset_nonlinear_jump":
        n_windows = 3
        expect_sync_valid = False
        true_drift_ppm = 120.0
        # 2 inter-window jumps (t=70 s, cleanly before midpoint burst) and 2 mid-window jumps (t=105 s)
        jump_schedule = [(70.0, 2.4), (70.0, -3.5), (105.0, 3.8), (105.0, -5.0)]
        clock_jump = jump_schedule[trial_idx % len(jump_schedule)]
        raw_specs = [
            {"kind": "quiet", "bpm": 10.0},
            {"kind": "quiet", "bpm": 18.0},
            {"kind": "quiet", "bpm": 11.0},
        ]
    elif condition == "missed_triggers":
        n_windows = 3
        expect_sync_valid = False
        true_drift_ppm = 850.0
        faults = [
            "missing_midpoint_burst",
            "missing_end_burst",
            "dropped_tap_in_start",
            "stray_tap_near_midpoint",
        ]
        trigger_fault = faults[trial_idx % len(faults)]
        raw_specs = [
            {"kind": "quiet", "bpm": 10.0 + trial_idx},
            {"kind": "speech", "bpm": 12.0 + (trial_idx % 3)},
            {"kind": "quiet", "bpm": 18.0 - trial_idx},
        ]
    elif condition == "dropped_belt_spans":
        n_windows = 4
        true_drift_ppm = 320.0
        raw_specs = [
            {"kind": "quiet", "bpm": 12.0 + (trial_idx % 3)},
            {"kind": "quiet", "bpm": 15.0 + (trial_idx % 3)},
            {"kind": "speech", "bpm": 13.0 + (trial_idx % 3)},
            {"kind": "quiet", "bpm": 17.0 + (trial_idx % 3)},
        ]
        # Window 0 stays clean; windows 1..3 test distinct belt pathologies
        fault_cycle = ["gap_250ms", "dropout_14s", "flat_12s", "clip_rail"]
        window_faults = {
            1: fault_cycle[trial_idx % 4],
            2: fault_cycle[(trial_idx + 1) % 4],
            3: fault_cycle[(trial_idx + 2) % 4],
        }
    elif condition == "silent_nod_decoy_rigid":
        n_windows = 3
        true_drift_ppm = 600.0
        decoy_mode = "rigid_common_mode"
        decoy_bpm = 15.0 + (trial_idx % 2) * 2.0  # 15 or 17 bpm (0.25-0.283 Hz)
        # Keep true belt RR >= 4 bpm away from decoy_bpm
        raw_specs = [
            {"kind": "quiet", "bpm": 9.5 + (trial_idx % 2)},
            {"kind": "quiet", "bpm": 21.5 + (trial_idx % 2)},
            {"kind": "quiet", "bpm": 10.5 - (trial_idx % 2)},
        ]
    elif condition == "silent_nod_decoy_nonrigid_limit":
        n_windows = 3
        true_drift_ppm = 600.0
        decoy_mode = "nonrigid_shoulder_bob"
        decoy_bpm = 15.0 + (trial_idx % 2) * 2.0
        raw_specs = [
            {"kind": "quiet", "bpm": 9.5 + (trial_idx % 2)},
            {"kind": "quiet", "bpm": 21.5 + (trial_idx % 2)},
            {"kind": "quiet", "bpm": 10.5 - (trial_idx % 2)},
        ]
    else:
        raise ValueError(f"Unknown condition: {condition}")

    true_windows, (start_t0, mid_t0, end_t0), total_dur_s = _build_layout(n_windows)
    window_specs: List[Dict[str, Any]] = []
    for (ws, we), spec in zip(true_windows, raw_specs):
        merged = dict(spec)
        merged["start_s"] = ws
        merged["end_s"] = we
        window_specs.append(merged)

    phys = _SessionPhysiology(window_specs, total_dur_s, rng)

    # Independent asynchronous clock epochs
    video_epoch_s = 120.0 + rng.uniform(0.0, 40.0)
    belt_epoch_s = 4200.0 + rng.uniform(0.0, 500.0)
    true_slope = 1.0 + true_drift_ppm * 1e-6

    def true_to_video(t_true: float) -> float:
        return video_epoch_s + t_true

    def true_to_belt(t_true: float) -> float:
        jump = 0.0
        if clock_jump is not None and t_true >= clock_jump[0]:
            jump = clock_jump[1]
        return belt_epoch_s + (t_true / true_slope) + jump

    # Build true sync burst timestamps
    true_bursts = [
        [start_t0 + dt for dt in BURST_OFFSETS_S],
        [mid_t0 + dt for dt in BURST_OFFSETS_S],
        [end_t0 + dt for dt in BURST_OFFSETS_S],
    ]

    # Video sync events quantized to 30 fps camera frame timestamps + tiny onset jitter
    video_sync_events: List[float] = []
    for b_idx, burst in enumerate(true_bursts):
        if trigger_fault == "missing_midpoint_burst" and b_idx == 1:
            continue
        for t_ev in burst:
            q_true = round(t_ev * video_capture_fps) / video_capture_fps + rng.uniform(-0.003, 0.003)
            video_sync_events.append(true_to_video(q_true))

    # Belt sync events quantized to 50 Hz belt clock + tiny onset jitter
    belt_sync_events: List[float] = []
    for b_idx, burst in enumerate(true_bursts):
        if trigger_fault == "missing_midpoint_burst" and b_idx == 1:
            continue
        if trigger_fault == "missing_end_burst" and b_idx == 2:
            continue
        for tap_idx, t_ev in enumerate(burst):
            if trigger_fault == "dropped_tap_in_start" and b_idx == 0 and tap_idx == 1:
                continue
            b_raw = true_to_belt(t_ev)
            b_q = round(b_raw * belt_hz) / belt_hz + rng.uniform(-0.002, 0.002)
            belt_sync_events.append(b_q)
        if trigger_fault == "stray_tap_near_midpoint" and b_idx == 1:
            stray_b = true_to_belt(mid_t0 + 1.85)
            belt_sync_events.append(round(stray_b * belt_hz) / belt_hz)

    # Generate continuous asynchronous belt stream at nominal 50 Hz
    n_belt = int(round(total_dur_s * belt_hz)) + 1
    belt_ts: List[float] = []
    belt_force: List[float] = []
    belt_host_rx: List[float] = []
    clip_low, clip_high = 0.0, 20.0

    for i in range(n_belt):
        t_true = i / belt_hz
        # Check per-window dropout or gap faults
        skip_sample = False
        force_val: Optional[float] = None
        for w_idx, fault in window_faults.items():
            ws, we = true_windows[w_idx]
            if ws <= t_true <= we:
                rel = t_true - ws
                if fault == "gap_250ms" and 25.0 <= rel <= 25.26:
                    skip_sample = True
                elif fault == "dropout_14s" and 20.0 <= rel <= 34.0:
                    skip_sample = True
                elif fault == "flat_12s" and 22.0 <= rel <= 34.0:
                    force_val = 10.0  # stuck ADC reading
                elif fault == "clip_rail" and 18.0 <= rel <= 30.0:
                    force_val = clip_high
        if skip_sample:
            continue

        if force_val is None:
            # Belt force tracks true breathing + mild noise, unaffected by video decoys
            f = 10.0 + 3.2 * phys.eval_at(t_true) + rng.gauss(0.0, 0.03)
            force_val = max(clip_low, min(clip_high, f))

        b_ts = true_to_belt(t_true)
        belt_ts.append(b_ts)
        belt_force.append(force_val)
        # Simulate BLE batch delivery latency (15-45 ms)
        ble_delay_s = 0.018 + (i % 4) * 0.006 + rng.uniform(0.0, 0.008)
        belt_host_rx.append(true_to_video(t_true) + ble_delay_s)

    # Generate video frame timestamps (30 fps capture) and session-level video motion trace
    n_video = int(round(total_dur_s * video_capture_fps)) + 1
    video_frame_ts = [true_to_video(i / video_capture_fps) for i in range(n_video)]
    decoy_phase = rng.uniform(0.0, 2.0 * math.pi)

    def _video_displacements(t_true: float) -> Tuple[float, float, float]:
        r = phys.eval_at(t_true)
        sway = 0.02 * math.sin(2.0 * math.pi * 0.05 * t_true)
        if decoy_mode == "rigid_common_mode" and decoy_bpm is not None:
            nod = 1.05 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t_true + decoy_phase)
            return r + sway + nod, 0.95 * r + sway + nod, sway + nod
        if decoy_mode == "nonrigid_shoulder_bob" and decoy_bpm is not None:
            # Symmetric bilateral shoulder bob absent from rigid head/background reference
            bob = 0.78 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t_true + decoy_phase)
            return r + sway + bob, 0.96 * r + sway + bob, sway
        return r + sway, 0.95 * r + sway, sway

    # Pooled uncompensated video motion trace across the session (for naive_xcorr_align)
    session_video_motion = [
        0.5 * (dl + dr) + rng.gauss(0.0, 0.015)
        for dl, dr, _ in (_video_displacements(i / video_capture_fps) for i in range(n_video))
    ]

    video_log = VideoStreamLog(
        clock_domain="mac_monotonic_ns",
        fps_nominal=video_capture_fps,
        frame_timestamps_s=tuple(video_frame_ts),
        sync_events_s=tuple(sorted(video_sync_events)),
        marker_uncertainty_ms=5.0,
    )
    belt_log = BeltStreamLog(
        clock_domain="belt_device_ticks",
        nominal_hz=belt_hz,
        sample_timestamps_s=tuple(belt_ts),
        force_values=tuple(belt_force),
        sync_events_s=tuple(belt_sync_events),
        host_receive_timestamps_s=tuple(belt_host_rx),
        clip_low=clip_low,
        clip_high=clip_high,
    )

    video_windows = [(true_to_video(ws), true_to_video(we)) for ws, we in true_windows]

    # Run video estimators once per window on rendered 2D synthetic patches (15 fps strided)
    video_preds: List[Dict[str, Any]] = []
    for ws, we in true_windows:
        n_wf = int(round((we - ws) * estimator_fps)) + 1
        w_ts = [true_to_video(ws + i / estimator_fps) for i in range(n_wf)]
        left_frames: List[List[List[float]]] = []
        right_frames: List[List[List[float]]] = []
        ref_frames: List[List[List[float]]] = []
        for i in range(n_wf):
            dl, dr, dref = _video_displacements(ws + i / estimator_fps)
            left_frames.append(_render_patch(dl, rng))
            right_frames.append(_render_patch(dr, rng))
            ref_frames.append(_render_patch(dref, rng))
        fft_res = estimate_vertical_profile_fft(w_ts, left_frames, right_frames, rigid_ref=ref_frames)
        hyb_res = estimate_compensated_onset_hybrid(w_ts, left_frames, right_frames, rigid_ref=ref_frames)
        video_preds.append({"vertical_profile_fft": fft_res, "compensated_onset_hybrid": hyb_res})

    # Run all 3 alignment strategies on the identical session
    cfg = SyncConfig()
    alignments = {
        "affine_trigger_gated": align_session_windows(
            video_log, belt_log, video_windows, method="affine_trigger_gated", config=cfg
        ),
        "naive_start_offset": align_session_windows(
            video_log, belt_log, video_windows, method="naive_start_offset", config=cfg
        ),
        "naive_xcorr_align": align_session_windows(
            video_log,
            belt_log,
            video_windows,
            method="naive_xcorr_align",
            config=cfg,
            video_motion_trace=session_video_motion,
        ),
    }

    # Measure true clock-mapping timing error at window centers for accepted sessions only
    method_outputs: Dict[str, Any] = {}
    for m_name, res in alignments.items():
        fit = res["sync_fit"]
        win_refs = res["windows"]
        center_errs_ms: List[Optional[float]] = []
        for ws, we in true_windows:
            if not fit.valid:
                center_errs_ms.append(None)
                continue
            t_mid = 0.5 * (ws + we)
            v_true = true_to_video(t_mid)
            b_true = true_to_belt(t_mid)
            v_mapped = fit.map_belt_to_video(b_true)
            center_errs_ms.append(abs(v_mapped - v_true) * 1000.0)

        window_rows: List[Dict[str, Any]] = []
        for w_idx, wref in enumerate(win_refs):
            true_bpm = phys.true_window_bpms[w_idx]
            fault = window_faults.get(w_idx)
            expect_win_valid = expect_sync_valid and (fault is None)
            fft_bpm = video_preds[w_idx]["vertical_profile_fft"]["bpm"]
            hyb_bpm = video_preds[w_idx]["compensated_onset_hybrid"]["bpm"]
            err_ms = center_errs_ms[w_idx]
            window_rows.append(
                {
                    "window_index": w_idx,
                    "expect_valid": expect_win_valid,
                    "belt_fault": fault,
                    "true_bpm": true_bpm,
                    "decoy_bpm": decoy_bpm,
                    "adapter_valid": wref.valid,
                    "adapter_reference_bpm": wref.reference_bpm,
                    "adapter_reasons": list(wref.reasons),
                    "center_timing_err_ms": round(err_ms, 2) if err_ms is not None else None,
                    "fft_bpm": fft_bpm,
                    "hybrid_bpm": hyb_bpm,
                    "fft_decoy_lock": is_decoy_lock(fft_bpm, true_bpm, decoy_bpm),
                    "hybrid_decoy_lock": is_decoy_lock(hyb_bpm, true_bpm, decoy_bpm),
                }
            )

        valid_center_errs = [e for e in center_errs_ms if e is not None]
        drift_err_ppm = (
            round(abs(fit.drift_ppm - true_drift_ppm), 2)
            if fit.valid and fit.drift_ppm is not None and clock_jump is None
            else None
        )
        method_outputs[m_name] = {
            "sync_valid": fit.valid,
            "sync_reasons": list(fit.reasons),
            "true_drift_ppm": round(true_drift_ppm, 2),
            "estimated_drift_ppm": fit.drift_ppm if fit.valid else None,
            "drift_abs_error_ppm": drift_err_ppm,
            "midpoint_max_residual_ms": fit.midpoint_max_residual_ms,
            "midpoint_bound_ms": fit.midpoint_bound_ms,
            "max_window_center_timing_err_ms": (
                round(max(valid_center_errs), 2) if valid_center_errs else None
            ),
            "windows": window_rows,
        }

    return {
        "condition": condition,
        "trial": trial_idx,
        "expect_sync_valid": expect_sync_valid,
        "decoy_bpm": decoy_bpm,
        "methods": method_outputs,
    }


def _summarize_condition(trials: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate rejection rates, timing errors, reference errors, paired MAE, and decoy locks."""
    n_trials = len(trials)
    methods_summary: Dict[str, Any] = {}

    for m_name in ("affine_trigger_gated", "naive_start_offset", "naive_xcorr_align"):
        sync_accepted = 0
        sync_reasons: Dict[str, int] = {}
        drift_errs: List[float] = []
        mid_res_vals: List[float] = []
        mid_bound_vals: List[float] = []
        max_timing_errs: List[float] = []

        total_windows = 0
        clean_windows_total = 0
        clean_windows_accepted = 0
        corrupt_windows_total = 0
        corrupt_windows_rejected = 0
        accepted_windows = 0
        window_reasons: Dict[str, int] = {}

        ref_abs_errs: List[float] = []
        ref_signed_errs: List[float] = []
        fft_vs_belt_errs: List[float] = []
        hyb_vs_belt_errs: List[float] = []
        fft_decoy_locks = 0
        hyb_decoy_locks = 0
        decoy_scorable_windows = 0

        for tr in trials:
            md = tr["methods"][m_name]
            if md["sync_valid"]:
                sync_accepted += 1
            for r in md["sync_reasons"]:
                sync_reasons[r] = sync_reasons.get(r, 0) + 1
            if md["drift_abs_error_ppm"] is not None:
                drift_errs.append(md["drift_abs_error_ppm"])
            if md["midpoint_max_residual_ms"] is not None:
                mid_res_vals.append(md["midpoint_max_residual_ms"])
            if md["midpoint_bound_ms"] is not None:
                mid_bound_vals.append(md["midpoint_bound_ms"])
            if md["max_window_center_timing_err_ms"] is not None:
                max_timing_errs.append(md["max_window_center_timing_err_ms"])

            for w in md["windows"]:
                total_windows += 1
                if w["expect_valid"]:
                    clean_windows_total += 1
                    if w["adapter_valid"]:
                        clean_windows_accepted += 1
                else:
                    corrupt_windows_total += 1
                    if not w["adapter_valid"]:
                        corrupt_windows_rejected += 1

                if not w["adapter_valid"]:
                    for r in w["adapter_reasons"]:
                        window_reasons[r] = window_reasons.get(r, 0) + 1
                    continue

                accepted_windows += 1
                ref_bpm = w["adapter_reference_bpm"]
                true_bpm = w["true_bpm"]
                if ref_bpm is not None and true_bpm is not None:
                    ref_abs_errs.append(abs(ref_bpm - true_bpm))
                    ref_signed_errs.append(ref_bpm - true_bpm)
                if ref_bpm is not None and w["fft_bpm"] is not None:
                    fft_vs_belt_errs.append(abs(w["fft_bpm"] - ref_bpm))
                if ref_bpm is not None and w["hybrid_bpm"] is not None:
                    hyb_vs_belt_errs.append(abs(w["hybrid_bpm"] - ref_bpm))
                if w["decoy_bpm"] is not None:
                    decoy_scorable_windows += 1
                    if w["fft_decoy_lock"]:
                        fft_decoy_locks += 1
                    if w["hybrid_decoy_lock"]:
                        hyb_decoy_locks += 1

        methods_summary[m_name] = {
            "sessions_accepted": sync_accepted,
            "session_rejection_rate": round(1.0 - (sync_accepted / n_trials), 3) if n_trials else 0.0,
            "sync_rejection_reasons": sync_reasons,
            "windows_total": total_windows,
            "windows_accepted": accepted_windows,
            "window_rejection_rate": round(1.0 - (accepted_windows / total_windows), 3) if total_windows else 0.0,
            "clean_window_acceptance_rate": (
                round(clean_windows_accepted / clean_windows_total, 3) if clean_windows_total else None
            ),
            "corrupt_window_rejection_rate": (
                round(corrupt_windows_rejected / corrupt_windows_total, 3) if corrupt_windows_total else None
            ),
            "window_rejection_reasons": window_reasons,
            "mean_drift_abs_error_ppm": round(mean(drift_errs), 2) if drift_errs else None,
            "max_midpoint_residual_ms": round(max(mid_res_vals), 2) if mid_res_vals else None,
            "max_midpoint_bound_ms": round(max(mid_bound_vals), 2) if mid_bound_vals else None,
            "max_center_timing_err_ms": round(max(max_timing_errs), 2) if max_timing_errs else None,
            "mean_center_timing_err_ms": round(mean(max_timing_errs), 2) if max_timing_errs else None,
            "reference_mae_bpm": round(mean(ref_abs_errs), 3) if ref_abs_errs else None,
            "reference_signed_bias_bpm": round(mean(ref_signed_errs), 3) if ref_signed_errs else None,
            "reference_fraction_over_2_bpm": (
                round(sum(1 for e in ref_abs_errs if e > 2.0) / len(ref_abs_errs), 3)
                if ref_abs_errs
                else None
            ),
            "paired_fft_mae_bpm": round(mean(fft_vs_belt_errs), 3) if fft_vs_belt_errs else None,
            "paired_hybrid_mae_bpm": round(mean(hyb_vs_belt_errs), 3) if hyb_vs_belt_errs else None,
            "fft_decoy_lock_rate": (
                round(fft_decoy_locks / decoy_scorable_windows, 3) if decoy_scorable_windows else None
            ),
            "hybrid_decoy_lock_rate": (
                round(hyb_decoy_locks / decoy_scorable_windows, 3) if decoy_scorable_windows else None
            ),
        }

    return {
        "trials": n_trials,
        "expect_sync_valid": trials[0]["expect_sync_valid"] if trials else True,
        "methods": methods_summary,
    }


def run_sync_benchmark(seed: int = 20261229, trials_per_condition: int = 4) -> Dict[str, Any]:
    """Run all 8 asynchronous belt-video clock-sync conditions deterministically."""
    conditions = [
        "clean_async_baseline",
        "clock_drift_moderate_gate",
        "clock_drift_severe_rate_shift",
        "clock_reset_nonlinear_jump",
        "missed_triggers",
        "dropped_belt_spans",
        "silent_nod_decoy_rigid",
        "silent_nod_decoy_nonrigid_limit",
    ]
    summary: Dict[str, Any] = {
        "schema": "mirrxor-respiration-sync-benchmark/1",
        "seed": seed,
        "video_capture_fps": 30.0,
        "estimator_fps": 15.0,
        "belt_hz": 50.0,
        "synthetic_only": True,
        "hardware_tested": False,
        "conditions": {},
    }
    for c_idx, cond in enumerate(conditions):
        trials = [
            _simulate_trial(cond, t_idx, seed=seed + c_idx * 10000 + t_idx * 131)
            for t_idx in range(trials_per_condition)
        ]
        summary["conditions"][cond] = _summarize_condition(trials)
    return summary


def main() -> None:
    report = run_sync_benchmark()
    out_path = Path(__file__).resolve().parent / "sync_results.json"
    out_path.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    print("Synthetic Asynchronous Belt-Video Sync Benchmark (breaths/min & ms)")
    print("-" * 114)
    print(
        f"{'Condition':<32} | {'Adapter Rej':>11} {'Timing ms':>9} {'Ref MAE':>7} {'Hyb MAE':>7} | "
        f"{'Naive Rej':>9} {'Naive ms':>9} {'N-Ref MAE':>9}"
    )
    print("-" * 114)
    for cond, data in report["conditions"].items():
        ad = data["methods"]["affine_trigger_gated"]
        nv = data["methods"]["naive_start_offset"]
        ad_ref = f"{ad['reference_mae_bpm']:.2f}" if ad["reference_mae_bpm"] is not None else "reject"
        ad_hyb = f"{ad['paired_hybrid_mae_bpm']:.2f}" if ad["paired_hybrid_mae_bpm"] is not None else "reject"
        nv_ref = f"{nv['reference_mae_bpm']:.2f}" if nv["reference_mae_bpm"] is not None else "reject"
        ad_ms = f"{ad['max_center_timing_err_ms']:.1f}" if ad["max_center_timing_err_ms"] is not None else "reject"
        nv_ms = f"{nv['max_center_timing_err_ms']:.1f}" if nv["max_center_timing_err_ms"] is not None else "reject"
        print(
            f"{cond:<32} | {ad['window_rejection_rate']:>10.0%}  {ad_ms:>9} "
            f"{ad_ref:>7} {ad_hyb:>7} | {nv['window_rejection_rate']:>8.0%}  "
            f"{nv_ms:>9} {nv_ref:>9}"
        )


if __name__ == "__main__":
    main()
