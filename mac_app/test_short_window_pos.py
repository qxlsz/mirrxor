"""Offline synthetic tests for 10 s early POS, disturbance masking & seat-swap guard.

Covers preregistered acceptance criteria S1–S6:
- S1: Pure-stdlib AST purity of mac_app/short_window_pos.py & POS-only scope
- S2: 10 s early reading, seamless 20 s transition, & 5 s confirmed disturbance recovery
- S3: Seat-swap confirmation (same-box swap without lost face) & PrimaryFaceLock
      identity_epoch hard reset (0 old-person BPM carry-overs)
- S4: 0/N decoy false accepts (noise, static photo, coloured noise, AWB hunting,
      non-finite) + Early · provisional UI/SessionQuality/Trace labeling & strict
      exclusion from Watch MAE/bias and calibration/Personalize buffers
- S5: MirrXor 0.4.1, CameraISPGuard, PrimaryFaceLock, Build.command & portability wiring
"""
from __future__ import annotations

import ast
import json
import math
import os
from pathlib import Path
from random import Random
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import numpy as np

from . import camera_status, charts, comparison, portability, profile_ui
from .camera_status import CameraStatusController, make_host_environment
from .face_lock import Box, LockState, PrimaryFaceLock
from .session import Session
from .session_quality import SessionQualityTracker
from .short_window_pos import (
    CONFIRM_SECONDS,
    EARLY_PROVISIONAL_LABEL,
    FINE_RATE,
    FULL_WINDOW_SECONDS,
    LADDER,
    MIN_EARLY_SECONDS,
    OUTLIER_FACTOR,
    STRICT_SHARE,
    ShortWindowPOSGuard,
    evaluate_a10c_batch,
    find_awb_steps_30hz,
    is_admissible,
    judge_short_window,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SHORT_WINDOW_PATH = REPO_ROOT / "mac_app" / "short_window_pos.py"
BUILD_CMD_PATH = REPO_ROOT / "mac_app" / "Build.command"


def _make_fine_pulse(
    seconds: int,
    bpm: float,
    *,
    seed: int = 0,
    noise: float = 0.25,
    base: tuple[float, float, float] = (165.0, 122.0, 95.0),
    amp: float = 1.0,
    event_fn=None,
) -> list[list[float]]:
    """Generate 9-channel 30 Hz synthetic 3-ROI RGB streams with optional disturbance."""
    rng = Random(seed)
    n = seconds * FINE_RATE
    phase = rng.uniform(0.0, 2.0 * math.pi)
    pulse_rgb = (0.12 * amp, 0.55 * amp, 0.08 * amp)
    channels = [[0.0] * n for _ in range(9)]
    for i in range(n):
        t = i / float(FINE_RATE)
        wave = math.sin(2.0 * math.pi * bpm / 60.0 * t + phase)
        for r in range(3):
            gain = 1.0 + 0.08 * (r - 1)
            rgb = [
                base[c] + pulse_rgb[c] * gain * wave + rng.gauss(0.0, noise)
                for c in range(3)
            ]
            if event_fn is not None:
                rgb = list(event_fn(t, r, rgb))
            for c in range(3):
                channels[3 * r + c][i] = rgb[c]
    return channels


def _make_pulse_frame(
    t: float,
    box_bpm_pairs: list[tuple[Box, float | None]],
    *,
    width: int = 640,
    height: int = 480,
    bg_bgr: tuple[int, int, int] = (45, 52, 60),
    rng: np.random.Generator,
    base_rgb: tuple[float, float, float] = (165.0, 122.0, 95.0),
    scale_rgb: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> np.ndarray:
    from macpulse.stream import REGIONS

    frame = np.empty((height, width, 3), dtype=np.uint8)
    frame[:] = bg_bgr
    for box, bpm in box_bpm_pairs:
        x0 = max(0, int(round(box.x)))
        y0 = max(0, int(round(box.y)))
        x1 = min(width, int(round(box.x + box.w)))
        y1 = min(height, int(round(box.y + box.h)))
        if x1 <= x0 or y1 <= y0:
            continue
        frame[y0:y1, x0:x1] = (95, 122, 165)
        wave = math.sin(2.0 * math.pi * bpm / 60.0 * t + 0.7) if bpm is not None else 0.0
        for rx1, ry1, rx2, ry2 in REGIONS:
            lx = max(0, int(box.x + rx1 * box.w))
            ty = max(0, int(box.y + ry1 * box.h))
            rx = min(width, int(box.x + rx2 * box.w))
            by = min(height, int(box.y + ry2 * box.h))
            if rx <= lx or by <= ty:
                continue
            rgb = np.array(base_rgb, dtype=np.float64) * np.array(scale_rgb, dtype=np.float64)
            rgb += wave * np.array([0.12, 0.55, 0.08]) + rng.normal(0.0, 0.25, 3)
            bgr = np.clip(rgb[::-1], 1.0, 254.0)
            patch = frame[ty:by, lx:rx]
            floor = np.floor(bgr).astype(np.uint8)
            frac = bgr - floor
            patch[:] = floor + (rng.random(patch.shape) < frac).astype(np.uint8)
    return frame


class _ScriptedDetector:
    def __init__(self, schedule_fn) -> None:
        self._schedule_fn = schedule_fn
        self.current_t = 0.0

    def detectMultiScale(self, small, *args, **kwargs):
        h_s, w_s = small.shape[:2]
        scale = w_s / 640.0
        boxes = self._schedule_fn(self.current_t)
        if not boxes:
            return ()
        return np.array(
            [[b.x * scale, b.y * scale, b.w * scale, b.h * scale] for b in boxes],
            dtype=float,
        )


class PurityAndScopeTests(unittest.TestCase):
    """S1 & S5: Pure-stdlib AST check, locked A10C constants, and POS-only scope."""

    def test_short_window_pos_is_pure_stdlib_only(self) -> None:
        tree = ast.parse(SHORT_WINDOW_PATH.read_text(encoding="utf-8"))
        allowed = {
            "__future__",
            "bisect",
            "dataclasses",
            "itertools",
            "math",
            "operator",
            "statistics",
            "typing",
        }
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.add(node.module.split(".")[0])
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotIn(
                    node.func.id,
                    {"open", "exec", "eval", "__import__"},
                    f"Forbidden builtin call in short_window_pos.py: {node.func.id}",
                )
        self.assertTrue(
            imported.issubset(allowed),
            f"Unexpected imports in short_window_pos.py: {sorted(imported - allowed)}",
        )

    def test_locked_a10c_constants_and_admissibility_rules(self) -> None:
        self.assertEqual(LADDER, (20, 16, 12, 10))
        self.assertEqual(MIN_EARLY_SECONDS, 10)
        self.assertEqual(FULL_WINDOW_SECONDS, 20)
        self.assertEqual(CONFIRM_SECONDS, 5)
        self.assertEqual(OUTLIER_FACTOR, 2.5)
        self.assertEqual(dict(STRICT_SHARE), {20: 0.35, 16: 0.50, 12: 0.50, 10: 0.50})

        # 20 s = 200 samples -> 185 blocks. Dropping 20 interior blocks is admissible.
        keep_ok = [1] * 80 + [0] * 20 + [1] * 85
        self.assertIsNotNone(is_admissible(keep_ok, least=10))
        # Hole > 4 s (> 40 uncovered samples -> need > 55 dropped blocks) is inadmissible.
        keep_big_hole = [1] * 60 + [0] * 60 + [1] * 65
        self.assertIsNone(is_admissible(keep_big_hole, least=10))
        # > 40% lost on 20 s (> 74 blocks dropped) is inadmissible.
        keep_too_much = [1] * 40 + [0] * 40 + [1] * 40 + [0] * 40 + [1] * 25
        self.assertIsNone(is_admissible(keep_too_much, least=10))
        # No clean coverage in newest 1.6 s is inadmissible.
        keep_stale_tail = [1] * 165 + [0] * 20
        self.assertIsNone(is_admissible(keep_stale_tail, least=10))

    def test_pos_only_scope_never_wraps_pulse_decoder(self) -> None:
        from macpulse.decoder import PulseDecoder
        from macpulse.fixtures import load_synthetic_weights, write_synthetic_model_pair
        from macpulse.pos_decoder import POSDecoder
        from . import capture

        pos_dec = POSDecoder()
        self.assertTrue(capture._should_enable_short_window_pos(pos_dec, True))
        self.assertFalse(capture._should_enable_short_window_pos(pos_dec, False))
        self.assertFalse(capture._should_enable_short_window_pos(ShortWindowPOSGuard(pos_dec), True))
        self.assertFalse(capture._should_enable_short_window_pos(Mock(), True))

        with tempfile.TemporaryDirectory() as tmp:
            st_path, _ = write_synthetic_model_pair(tmp)
            pulse_dec = PulseDecoder(st_path, weight_loader=load_synthetic_weights)
            self.assertFalse(capture._should_enable_short_window_pos(pulse_dec, True))
            pulse_dec.close()

    def test_portability_build_command_and_mirrxor_invariants(self) -> None:
        self.assertIn("mac_app/short_window_pos.py", portability.SOURCE_FILES_TO_SCAN)
        build_text = BUILD_CMD_PATH.read_text(encoding="utf-8")
        self.assertIn("mac_app.test_short_window_pos", build_text)
        self.assertIn("mac_app.test_face_lock", build_text)
        self.assertIn("mac_app.test_camera_isp_guard", build_text)
        self.assertTrue(profile_ui.PAUSED)


class EarlyReadingAndDisturbanceMaskingTests(unittest.TestCase):
    """S2: 10 s early POS reading, 20 s handoff, and 5 s confirmed disturbance masking."""

    def test_clean_10s_early_reading_and_seamless_20s_transition(self) -> None:
        from macpulse.pos_decoder import POSDecoder
        from macpulse.verify import FixedFace, synthetic_frames

        dec = POSDecoder()
        dec.detector = FixedFace()
        guard = ShortWindowPOSGuard(dec)
        early_hits = []
        full_hits = []
        seen_ids = []
        last_id = -1

        # Stream 22 s (660 frames) of 90 BPM clean synthetic face.
        rng = np.random.default_rng(17)
        frames = list(synthetic_frames(90))
        # Append 2 more seconds continuing the same 90 BPM phase.
        extra_t = np.arange(600, 660) / 30.0
        for idx in range(600):
            t = 100.0 + idx / 30.0
            res = guard.push(frames[idx], t)
            rid = res["reading_id"]
            self.assertGreaterEqual(rid, last_id)
            if rid != last_id:
                seen_ids.append(rid)
                last_id = rid
            elapsed = (idx + 1) / 30.0
            if elapsed < 10.0 - 1e-6:
                self.assertIsNone(res["bpm"], f"Unexpected reading before 10 s at {elapsed:.2f}s")
            elif res["status"] == "accepted" and res["bpm"] is not None:
                if res.get("early"):
                    early_hits.append((elapsed, res))
                else:
                    full_hits.append((elapsed, res))

        self.assertTrue(early_hits, "Expected 10-19 s early POS reading on clean 90 BPM stream")
        first_t, first_res = early_hits[0]
        self.assertLessEqual(first_t, 11.0)
        self.assertGreaterEqual(first_t, 10.0 - 1e-6)
        self.assertLessEqual(abs(first_res["bpm"] - 90.0), 1.0)
        self.assertTrue(first_res["early"])
        self.assertTrue(first_res["provisional"])
        self.assertFalse(first_res["masked"])
        self.assertEqual(first_res["window_seconds"], 10)
        self.assertEqual(len(first_res["scores"]), 139)

        self.assertTrue(full_hits, "Expected seamless transition to full 20 s POS reading")
        full_t, full_res = full_hits[0]
        self.assertGreaterEqual(full_t, 19.95)
        self.assertEqual(full_res["bpm"], 90.0)
        self.assertFalse(full_res["early"])
        self.assertFalse(full_res["masked"])
        self.assertFalse(full_res["provisional"])
        self.assertEqual(full_res["window_seconds"], 20)
        # reading_id remained strictly monotonic across early -> full transition.
        self.assertEqual(seen_ids, sorted(seen_ids))
        self.assertEqual(len(seen_ids), len(set(seen_ids)))

    def test_awb_step_and_brightness_glance_recover_after_5s_confirmation(self) -> None:
        # 1. AWB step (+8% R, -6% B) at t = 12.0 s inside a 20 s window on a 78 BPM person.
        def awb_step_event(t, r, rgb):
            if t >= 12.0:
                return (rgb[0] * 1.08, rgb[1], rgb[2] * 0.94)
            return rgb

        fine = _make_fine_pulse(20, 78.0, seed=11, noise=0.25, event_fn=awb_step_event)
        steps = find_awb_steps_30hz(fine)
        self.assertTrue(steps, "AWB step at t=12 s must be localized")

        # 8 s remain after t=12 s (>= 5 s confirmation) -> A10C masks & confirms 78 BPM!
        ev_confirmed, adm = judge_short_window(fine, 20, allow_mask=True, require_confirm=True)
        self.assertTrue(adm)
        self.assertTrue(ev_confirmed.accepted, f"Expected confirmed masked recovery, got {ev_confirmed}")
        self.assertTrue(ev_confirmed.masked)
        self.assertTrue(ev_confirmed.confirmed)
        self.assertLessEqual(abs(ev_confirmed.bpm - 78), 1)

        # If the same AWB step happens at t = 17.0 s (only 3 s left < 5 s confirmation),
        # confirmation MUST withhold even though the strict gate alone would pass!
        def late_awb_event(t, r, rgb):
            if t >= 17.0:
                return (rgb[0] * 1.08, rgb[1], rgb[2] * 0.94)
            return rgb

        fine_late = _make_fine_pulse(20, 78.0, seed=12, noise=0.25, event_fn=late_awb_event)
        ev_unconfirmed, _ = judge_short_window(fine_late, 20, allow_mask=True, require_confirm=True)
        self.assertFalse(ev_unconfirmed.accepted)
        self.assertFalse(ev_unconfirmed.confirmed)

        # 2. Tracked 1.5 s brightness/expression disturbance at t = 11.0..12.5 s -> outlier mask + 5 s confirmation!
        def glance_event(t, r, rgb):
            if 11.0 <= t <= 12.5:
                bump = 9.0 * math.sin(math.pi * (t - 11.0) / 1.5)
                return (rgb[0] + bump, rgb[1] + bump, rgb[2] + bump)
            return rgb

        fine_glance = _make_fine_pulse(20, 84.0, seed=19, noise=0.25, event_fn=glance_event)
        ev_glance, adm_g = judge_short_window(fine_glance, 20, allow_mask=True, require_confirm=True)
        self.assertTrue(adm_g)
        self.assertTrue(ev_glance.accepted, f"Expected masked glance recovery, got {ev_glance}")
        self.assertTrue(ev_glance.masked)
        self.assertTrue(ev_glance.confirmed)
        self.assertLessEqual(abs(ev_glance.bpm - 84), 1)


class SeatSwapAndIdentityEpochGuardTests(unittest.TestCase):
    """S3: Seat-swap confirmation (G11) & PrimaryFaceLock identity_epoch hard reset (G8)."""

    def test_same_box_seat_swap_without_lost_face_never_carries_old_person_bpm(self) -> None:
        """G11: Seamless skin-color swap to different BPM or static photo fails confirmation."""
        stale_confirmed = 0
        unconfirmed_leaks = 0
        total_swaps = 12

        for idx in range(total_swaps):
            is_photo_newcomer = idx >= 6
            bpm_a = 66.0 + (idx % 3) * 6.0  # 66, 72, 78 BPM
            bpm_b = None if is_photo_newcomer else (bpm_a + 36.0)  # 102, 108, 114 BPM
            # Swap happens seamlessly at t = 13.5 s (6.5 s remain -> post-swap stretch has Person B or photo).
            swap_t = 13.5
            rng = Random(500 + idx)
            phase_a = rng.uniform(0.0, 2.0 * math.pi)
            phase_b = rng.uniform(0.0, 2.0 * math.pi)
            n = 20 * FINE_RATE
            fine = [[0.0] * n for _ in range(9)]
            for i in range(n):
                t = i / float(FINE_RATE)
                if t < swap_t:
                    base = (165.0, 122.0, 95.0)
                    wave = math.sin(2.0 * math.pi * bpm_a / 60.0 * t + phase_a)
                    pulse = (0.12 * wave, 0.55 * wave, 0.08 * wave)
                else:
                    # Different skin tone (+8% R, -7% B) — looks like an AWB step!
                    base = (178.2, 122.0, 88.35)
                    if bpm_b is None:
                        pulse = (0.0, 0.0, 0.0)
                    else:
                        wave = math.sin(2.0 * math.pi * bpm_b / 60.0 * t + phase_b)
                        pulse = (0.12 * wave, 0.55 * wave, 0.08 * wave)
                for r in range(3):
                    for c in range(3):
                        fine[3 * r + c][i] = base[c] + pulse[c] + rng.gauss(0.0, 0.25)

            # Check rejected rival A10M (require_confirm=False): bridges Person A's BPM across swap!
            ev_no_confirm, _ = judge_short_window(fine, 20, allow_mask=True, require_confirm=False)
            if ev_no_confirm.accepted and abs(ev_no_confirm.bpm - bpm_a) <= 10:
                unconfirmed_leaks += 1

            # Check shipped A10C (require_confirm=True): MUST NOT carry over Person A's BPM!
            ev_confirm, _ = judge_short_window(fine, 20, allow_mask=True, require_confirm=True)
            if ev_confirm.accepted and abs(ev_confirm.bpm - bpm_a) <= 10:
                stale_confirmed += 1

        self.assertGreater(
            unconfirmed_leaks,
            0,
            "Adversarial check: unconfirmed A10M should reproduce the G11 swap leak",
        )
        self.assertEqual(
            stale_confirmed,
            0,
            f"A10C confirmation leaked old person BPM in {stale_confirmed}/{total_swaps} same-box swaps!",
        )

    def test_identity_epoch_change_immediately_wipes_short_window_buffer_and_mask(self) -> None:
        from macpulse.pos_decoder import POSDecoder
        from macpulse.verify import FixedFace, synthetic_frames

        dec = POSDecoder()
        dec.detector = FixedFace()
        guard = ShortWindowPOSGuard(dec)

        frames_90 = list(synthetic_frames(90))
        # Build 12 s in identity_epoch=1 -> get an early 90 BPM reading.
        got_early = False
        for i in range(12 * 30):
            res = guard.push(frames_90[i], 100.0 + i / 30.0, identity_epoch=1)
            if res["status"] == "accepted" and res["bpm"] is not None:
                got_early = True
        self.assertTrue(got_early)
        self.assertGreater(len(dec.batch), 300)
        rid_before = guard._sequence

        # Bump identity_epoch from 1 -> 2: MUST wipe decoder.batch & active reading immediately!
        frames_60 = list(synthetic_frames(60))
        res_swap = guard.push(frames_60[0], 112.0, identity_epoch=2)
        self.assertIsNone(res_swap["bpm"])
        self.assertEqual(res_swap["status"], "collecting")
        self.assertEqual(len(dec.batch), 1)
        self.assertGreaterEqual(res_swap["reading_id"], rid_before)

        # Next 9 s in epoch 2 MUST stay collecting (0 carry-over of 90 BPM from epoch 1).
        for i in range(1, 9 * 30):
            res_w = guard.push(frames_60[i], 112.0 + i / 30.0, identity_epoch=2)
            self.assertIsNone(res_w["bpm"], f"Carry-over BPM at epoch-2 +{i/30:.2f}s!")

        # By 10-11 s in epoch 2, new person's 60 BPM arrives cleanly!
        epoch2_bpms = []
        for i in range(9 * 30, 12 * 30):
            res_b = guard.push(frames_60[i], 112.0 + i / 30.0, identity_epoch=2)
            if res_b["status"] == "accepted" and res_b["bpm"] is not None:
                epoch2_bpms.append(res_b["bpm"])
        self.assertTrue(epoch2_bpms)
        self.assertTrue(all(abs(b - 60.0) <= 2.0 for b in epoch2_bpms), epoch2_bpms)

    def test_capture_run_with_face_lock_early_reading_and_seat_swap_zero_mixed_windows(self) -> None:
        from macpulse.pos_decoder import POSDecoder
        from . import capture

        primary = Box(220.0, 150.0, 160.0, 190.0)
        # Person A (72 BPM) [0, 16.0), lost face [16.0, 17.0), Person B (108 BPM) [17.0, 33.0).
        def schedule(t: float) -> list[Box]:
            rel = t - 500.0
            if 16.0 <= rel < 17.0:
                return []
            return [primary]

        rng = np.random.default_rng(77)
        det = _ScriptedDetector(schedule)

        def frames():
            for i in range(33 * 30):
                t = 500.0 + i / 30.0
                rel = t - 500.0
                if rel < 16.0:
                    pairs = [(primary, 72.0)]
                elif rel < 17.0:
                    pairs = []
                else:
                    pairs = [(primary, 108.0)]
                yield t, _make_pulse_frame(t, pairs, rng=rng)

        stop = threading.Event()
        sent: list[dict] = []
        frame_iter = frames()

        class Source:
            code = 1
            stamp = 0.0

            def read(self):
                item = next(frame_iter, None)
                if item is None:
                    stop.set()
                    return False, None
                t, frame = item
                self.stamp = t
                det.current_t = t
                return True, frame

            def release(self):
                pass

        def factory(_path):
            dec = POSDecoder()
            dec.detector = det
            return dec

        with patch.object(capture, "send", lambda m, p=b"": sent.append(m)):
            capture.run(None, stop, Source, factory)

        self.assertFalse(any("error" in m for m in sent))
        seen_ids: list[int] = []
        by_id: dict[int, dict] = {}
        for m in sent:
            r = m["result"]
            if r["window_end"] is not None and r["reading_id"] not in by_id:
                by_id[r["reading_id"]] = r
                seen_ids.append(r["reading_id"])

        # Strictly monotonic reading IDs across identity_epoch reset!
        self.assertEqual(seen_ids, sorted(seen_ids))
        self.assertEqual(len(seen_ids), len(set(seen_ids)))

        a_early = []
        b_early = []
        for wid, r in by_id.items():
            ws, we = r["window_start"], r["window_end"]
            strictly_a = ws >= 500.0 - 1e-6 and we <= 516.05
            strictly_b = ws >= 517.0 - 1e-6 and we <= 533.05
            self.assertTrue(
                strictly_a or strictly_b,
                f"Mixed-identity window {wid}: [{ws}, {we}] straddles swap 516..517!",
            )
            if r["status"] == "accepted" and r["bpm"] is not None:
                if strictly_a:
                    a_early.append(r)
                else:
                    b_early.append(r)

        # Both Person A (16 s < 20 s!) and Person B (16 s < 20 s!) obtained accurate Early readings!
        self.assertTrue(a_early, "Expected 10-15 s early POS reading for Person A")
        self.assertTrue(b_early, "Expected 10-15 s early POS reading for Person B after swap")
        self.assertTrue(all(r["early"] and r["provisional"] for r in a_early + b_early))
        self.assertTrue(all(abs(r["bpm"] - 72.0) <= 2.0 for r in a_early), [r["bpm"] for r in a_early])
        self.assertTrue(all(abs(r["bpm"] - 108.0) <= 2.0 for r in b_early), [r["bpm"] for r in b_early])


class DecoyRejectionAndCalibrationExclusionTests(unittest.TestCase):
    """S4: 0/N decoy false accepts & Early · provisional UI / Session / Profile exclusion."""

    def test_zero_decoy_false_accepts_across_noise_photo_coloured_hunting_and_non_finite(self) -> None:
        false_accepts = 0
        total_judged = 0

        # 1. White sensor noise (12 seeds x 3 early lengths = 36 windows)
        for seed in range(12):
            rng = Random(1000 + seed)
            for seconds in (10, 12, 16):
                n = seconds * FINE_RATE
                fine = [[140.0 + rng.gauss(0.0, 0.40) for _ in range(n)] for _ in range(9)]
                ev, _ = judge_short_window(fine, seconds)
                total_judged += 1
                if ev.accepted:
                    false_accepts += 1

        # 2. Static photo decoy (codec-smoothed low-chroma noise + slow drift, 12 seeds x 3 lengths = 36)
        for seed in range(12):
            rng = Random(2000 + seed)
            for seconds in (10, 12, 16):
                n = seconds * FINE_RATE
                fine = [[0.0] * n for _ in range(9)]
                drift = 0.0
                for i in range(n):
                    drift = 0.99 * drift + rng.gauss(0.0, 0.01)
                    for r in range(3):
                        for c, base in enumerate((165.0, 122.0, 95.0)):
                            fine[3 * r + c][i] = base + drift + rng.gauss(0.0, 0.002)
                ev, _ = judge_short_window(fine, seconds)
                total_judged += 1
                if ev.accepted:
                    false_accepts += 1

        # 3. Coloured noise decoy (shared + per-region AR(1) colour noise, 12 seeds x 3 lengths = 36)
        for seed in range(12):
            rng = Random(3000 + seed)
            for seconds in (10, 12, 16):
                n = seconds * FINE_RATE
                fine = [[0.0] * n for _ in range(9)]
                sh = [0.0, 0.0, 0.0]
                pr = [[0.0, 0.0, 0.0] for _ in range(3)]
                for i in range(n):
                    for c in range(3):
                        sh[c] = 0.85 * sh[c] + rng.gauss(0.0, 0.18)
                    for r in range(3):
                        for c, base in enumerate((165.0, 122.0, 95.0)):
                            pr[r][c] = 0.80 * pr[r][c] + rng.gauss(0.0, 0.15)
                            fine[3 * r + c][i] = base + sh[c] + pr[r][c] + rng.gauss(0.0, 0.25)
                ev, _ = judge_short_window(fine, seconds)
                total_judged += 1
                if ev.accepted:
                    false_accepts += 1

        # 4. Periodic AWB-hunting decoy (0.9–1.4 Hz square/ramped AWB steps, 12 seeds x 2 lengths = 24)
        for seed in range(12):
            rng = Random(4000 + seed)
            freq_hz = 0.9 + (seed % 5) * 0.12
            for seconds in (10, 20):
                n = seconds * FINE_RATE
                fine = [[0.0] * n for _ in range(9)]
                for i in range(n):
                    t = i / float(FINE_RATE)
                    sq = 1.0 if math.sin(2.0 * math.pi * freq_hz * t) >= 0.0 else -1.0
                    for r in range(3):
                        fine[3 * r][i] = 165.0 * (1.0 + 0.05 * sq) + rng.gauss(0.0, 0.25)
                        fine[3 * r + 1][i] = 122.0 + rng.gauss(0.0, 0.25)
                        fine[3 * r + 2][i] = 95.0 * (1.0 - 0.05 * sq) + rng.gauss(0.0, 0.25)
                ev, _ = judge_short_window(fine, seconds)
                total_judged += 1
                if ev.accepted:
                    false_accepts += 1

        # 5. Non-finite NaN / ±Inf batch fail-closed checks
        for bad_val in (float("nan"), float("inf"), float("-inf")):
            batch = [(i / 30.0, [[165.0, 122.0, 95.0]] * 3, set()) for i in range(320)]
            batch[100] = (100 / 30.0, [[bad_val, 122.0, 95.0]] * 3, set())
            ev_bad = evaluate_a10c_batch(batch, 320 / 30.0)
            total_judged += 1
            if ev_bad is not None and ev_bad.accepted:
                false_accepts += 1

        self.assertGreaterEqual(total_judged, 130)
        self.assertEqual(
            false_accepts,
            0,
            f"Expected 0/{total_judged} decoy false accepts, got {false_accepts}/{total_judged}!",
        )

    def test_early_provisional_ui_session_quality_trace_and_calibration_exclusion(self) -> None:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PySide6.QtWidgets import QApplication
        from .app import Dashboard

        app = QApplication.instance() or QApplication([])
        ui = Dashboard(public=True)
        self.addCleanup(ui.close)
        ui.proc = Mock()
        ui.started = 100.0
        ui.offset = 1700000000.0
        ui.session = Session(comparison.CAMERAS[0], include_signal=True)
        ui.quality.record_start(100.0)
        # Attach a mock PersonalCalibration profile to prove early/masked NEVER enter it.
        mock_profile = Mock()
        mock_profile.observe.return_value = 72.5
        ui.profile = mock_profile

        # Check CameraStatusController headline directly.
        ctl = CameraStatusController(env=make_host_environment(frozen=False))
        early_res = dict(
            reading_id=1,
            window_start=100.0,
            window_end=110.0,
            bpm=74.0,
            status="accepted",
            early=True,
            masked=False,
            provisional=True,
            confirmed=True,
            window_seconds=10,
            progress=0.5,
            rois=[],
            trace=[122.0, 122.5],
            bpm_axis=list(range(42, 181)),
            scores=[0.01] * 139,
            quality=0.42,
        )
        self.assertEqual(ctl.status_headline(live=True, result=early_res), EARLY_PROVISIONAL_LABEL)

        masked_20_res = dict(
            early_res,
            reading_id=2,
            window_start=100.0,
            window_end=120.0,
            early=False,
            masked=True,
            provisional=True,
            window_seconds=20,
            progress=1.0,
        )
        self.assertEqual(ctl.status_headline(live=True, result=masked_20_res), "Bridged · provisional")

        full_20_res = dict(
            early_res,
            reading_id=3,
            window_start=101.0,
            window_end=121.0,
            early=False,
            masked=False,
            provisional=False,
            window_seconds=20,
            progress=1.0,
            green_ac=[-0.5, 0.5] * 100,
        )
        self.assertEqual(ctl.status_headline(live=True, result=full_20_res), "accepted")

        drawn_early: list[str] = []
        orig_label = charts.label

        def spy_label(p, x, y, text, *args, **kwargs):
            drawn_early.append(str(text))
            return orig_label(p, x, y, text, *args, **kwargs)

        with patch("mac_app.app.time.monotonic") as mono, patch("mac_app.app.time.time") as wall:
            # Feed 10 s early reading at t=110.0 and t=110.5.
            mono.return_value = 110.0
            wall.return_value = ui.offset + 110.0
            ui.accept(dict(time=110.0, w=2, h=2, result=early_res), bytes(12))
            mono.return_value = 110.5
            wall.return_value = ui.offset + 110.5
            ui.accept(dict(time=110.5, w=2, h=2, result=early_res), bytes(12))

            # Early reading MUST NOT touch PersonalCalibration or aged _last_display!
            mock_profile.observe.assert_not_called()
            self.assertIsNone(ui._last_display)
            self.assertEqual(ui.status_headline(), EARLY_PROVISIONAL_LABEL)
            self.assertIn("Early 10 s window", ui.guidance())

            # Paint offscreen and confirm "Early · provisional" appears on UI!
            with patch.object(charts, "label", side_effect=spy_label):
                self.assertFalse(ui.grab().isNull())
            self.assertTrue(
                any(EARLY_PROVISIONAL_LABEL in text for text in drawn_early),
                f"Expected '{EARLY_PROVISIONAL_LABEL}' in rendered UI text: {drawn_early}",
            )

            # Watch pairing MUST exclude early/provisional window from MAE/bias!
            pair_msg = ui.session.pair(ui.offset + 109.5, 75.0, "Relay")
            self.assertEqual(pair_msg, "Early provisional window")
            self.assertEqual(ui.session.stats(), (0, None, None))
            self.assertEqual(ui.session.usable, 0)
            self.assertEqual(ui.session.early_usable, 1)

            # Feed 20 s masked reading at t=111.0 -> ALSO excluded from profile & Watch pairing!
            masked_20_res["window_start"] = 91.0
            masked_20_res["window_end"] = 111.0
            mono.return_value = 111.0
            wall.return_value = ui.offset + 111.0
            ui.accept(dict(time=111.0, w=2, h=2, result=masked_20_res), bytes(12))
            mock_profile.observe.assert_not_called()
            self.assertIsNone(ui._last_display)
            self.assertEqual(ui.session.pair(ui.offset + 110.6, 75.0, "Relay"), "Early provisional window")

            # Feed full 20 s unmasked reading at t=111.5 -> accepted into Session.usable & profile!
            full_20_res["window_start"] = 91.5
            full_20_res["window_end"] = 111.5
            mono.return_value = 111.5
            wall.return_value = ui.offset + 111.5
            ui.accept(dict(time=111.5, w=2, h=2, result=full_20_res), bytes(12))
            mock_profile.observe.assert_called_once()
            self.assertEqual(ui.session.usable, 1)
            self.assertEqual(ui.session.early_usable, 2)
            self.assertEqual(ui.session.pair(ui.offset + 111.2, 75.0, "Relay"), "Paired")
            self.assertEqual(ui.session.stats()[0], 1)

            # Verify SessionQualitySummary tracks early_provisional separately while preserving exact 7-way partition.
            # 110.0..111.0 (1.0 s early 10 s) + 111.0..111.5 (0.5 s masked 20 s) = 1.5 s early_provisional.
            q = ui.quality_summary()
            self.assertAlmostEqual(q.early_provisional_seconds, 1.5, places=6)
            self.assertAlmostEqual(q.masked_reading_seconds, 0.5, places=6)
            self.assertEqual(q.early_provisional_updates, 2)
            self.assertEqual(q.masked_reading_updates, 1)
            total_parts = (
                q.fresh_reading_seconds
                + q.warmup_seconds
                + q.camera_loss_seconds
                + q.missed_detection_seconds
                + q.lost_frame_seconds
                + q.quality_abstention_seconds
                + q.unavailable_seconds
            )
            self.assertAlmostEqual(q.active_seconds, total_parts, places=9)
            self.assertAlmostEqual(
                q.full_fresh_reading_seconds + q.early_provisional_seconds,
                q.fresh_reading_seconds,
                places=9,
            )

            # Verify Trace JSON allowlist & non-200 green_ac omission.
            trace = json.loads(comparison.snapshot(ui.session, public=True))
            self.assertEqual(len(trace["windows"]), 3)
            self.assertTrue(trace["windows"][0]["early"])
            self.assertTrue(trace["windows"][0]["provisional"])
            self.assertEqual(trace["windows"][0]["window_seconds"], 10)
            self.assertIsNone(trace["windows"][0]["green_ac_10hz"])
            self.assertTrue(trace["windows"][1]["masked"])
            self.assertTrue(trace["windows"][1]["provisional"])
            self.assertFalse(trace["windows"][2]["early"])
            self.assertFalse(trace["windows"][2]["provisional"])
            self.assertEqual(len(trace["windows"][2]["green_ac_10hz"]), 200)

            # Epoch reset clears active reading freshness while preserving cumulative session totals.
            ui.quality.record_identity_epoch_reset(112.0)
            q_after = ui.quality.summary()
            self.assertAlmostEqual(q_after.early_provisional_seconds, q.early_provisional_seconds, places=9)
            self.assertAlmostEqual(q_after.masked_reading_seconds, q.masked_reading_seconds, places=9)
            self.assertEqual(q_after.early_provisional_updates, q.early_provisional_updates)
            self.assertEqual(q_after.masked_reading_updates, q.masked_reading_updates)
            self.assertIsNone(ui.quality._fresh_age)
            self.assertFalse(ui.quality._active_is_early_provisional)
            self.assertFalse(ui.quality._active_is_masked)


if __name__ == "__main__":
    unittest.main()
