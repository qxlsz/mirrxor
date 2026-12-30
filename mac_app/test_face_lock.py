"""Offline synthetic tests for 5-state primary-face lock integration in mac_app.

Covers pure-stdlib purity, 5-state transitions, Tier-1 background passerby &
persistent 35%-area background face recovery, brief occlusion coasting,
fail-closed foreground intrusion / overlap / seat-swap resets with zero silent
identity-mixed windows, SessionQualityTracker & Dashboard epoch-bump resets,
and MirrXor 0.4.1 / ISP-guard preservation.

Never touches hardware cameras, private weights, or external networks.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np

from .face_lock import (
    MULTI_FACE_RESET_REASONS,
    Box,
    FaceDetection,
    LockConfig,
    LockState,
    PrimaryFaceLock,
    box_iou,
    box_to_scaled_tuple,
    detections_from_boxes,
    face_lock_summary_payload,
    is_multi_face_reset_reason,
)
from .session_quality import SessionQualityTracker

REPO_ROOT = Path(__file__).resolve().parents[1]
FACE_LOCK_PATH = REPO_ROOT / "mac_app" / "face_lock.py"
CAPTURE_PATH = REPO_ROOT / "mac_app" / "capture.py"
CHARTS_PATH = REPO_ROOT / "mac_app" / "charts.py"
BUILD_CMD_PATH = REPO_ROOT / "mac_app" / "Build.command"


def _make_pulse_frame(
    t: float,
    box_bpm_pairs: list[tuple[Box, int]],
    *,
    width: int = 640,
    height: int = 480,
    bg_bgr: tuple[int, int, int] = (42, 46, 52),
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    """Render a deterministic 640x480 BGR frame with distinct pulse signals inside each face box."""
    from macpulse.stream import REGIONS

    frame = np.empty((height, width, 3), dtype=np.uint8)
    frame[:] = bg_bgr
    # Small unique frame stamp in corner (outside face boxes) so RepeatGuard sees unique frames.
    idx = int(round(t * 30.0))
    frame[0, 0] = (idx % 251, (idx // 251) % 251, 17)
    for box, bpm in box_bpm_pairs:
        x0, y0 = max(0, int(box.x)), max(0, int(box.y))
        x1, y1 = min(width, int(box.x2)), min(height, int(box.y2))
        if x1 <= x0 or y1 <= y0:
            continue
        frame[y0:y1, x0:x1] = (95, 122, 165)
        wave = np.sin(2.0 * np.pi * (bpm / 60.0) * t)
        for ri, (rx0, ry0, rx1, ry1) in enumerate(REGIONS):
            lx = max(0, int(box.x + rx0 * box.w))
            ty = max(0, int(box.y + ry0 * box.h))
            rx = min(width, int(box.x + rx1 * box.w))
            by = min(height, int(box.y + ry1 * box.h))
            if rx <= lx or by <= ty:
                continue
            noise = rng.normal(0.0, 0.20, 3) if rng is not None else np.zeros(3)
            rgb = np.array([165.0, 122.0, 95.0]) + wave * np.array([0.12, 0.60, 0.08]) + noise
            bgr = np.clip(rgb[::-1], 0.0, 255.0)
            patch = frame[ty:by, lx:rx]
            base = np.floor(bgr).astype(np.uint8)
            frac = bgr - base
            patch[:] = base
            if rng is not None:
                patch += (rng.random(patch.shape) < frac).astype(np.uint8)
    return frame


class _ScriptedDetector:
    """Multi-face detector stub returning scripted full-frame boxes scaled to small image."""

    def __init__(self, schedule_fn, full_w: int = 640, full_h: int = 480):
        self._schedule_fn = schedule_fn
        self._full_w = full_w
        self._full_h = full_h
        self.current_t = 0.0
        self.calls = 0

    def detectMultiScale(self, small, *args, **kwargs):
        self.calls += 1
        scale = min(1.0, 360.0 / max(self._full_w, self._full_h))
        boxes = self._schedule_fn(self.current_t)
        if not boxes:
            return ()
        return np.array([box_to_scaled_tuple(b, scale) for b in boxes], dtype=float)


class FaceLockPureStdlibTests(unittest.TestCase):
    """Pure-stdlib state-machine, purity, and contract tests (F1)."""

    def _lock_primary(
        self, lock: PrimaryFaceLock, box: Box, *, t0: float = 0.0, dt: float = 0.24
    ) -> float:
        t = t0
        for _ in range(3):
            out = lock.step(t, [FaceDetection(box, 0.95)], is_detector_tick=True)
            t += dt
        self.assertEqual(out.lock_state, LockState.LOCKED.value)
        return t

    def test_face_lock_imports_pure_stdlib_only(self) -> None:
        tree = ast.parse(FACE_LOCK_PATH.read_text(encoding="utf-8"))
        allowed = {"__future__", "dataclasses", "enum", "math", "typing"}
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
                    f"Forbidden builtin in face_lock.py: {node.func.id}",
                )
        self.assertTrue(
            imported.issubset(allowed),
            f"Unexpected non-stdlib imports in face_lock.py: {sorted(imported - allowed)}",
        )
        src = FACE_LOCK_PATH.read_text(encoding="utf-8")
        for forbidden in ("model.safetensors", "model.gguf", "mlx", "cv2", "PySide6"):
            self.assertNotIn(forbidden, src)

    def test_five_state_lifecycle_transitions_and_epoch_monotonicity(self) -> None:
        lock = PrimaryFaceLock(LockConfig())
        primary = Box(220.0, 150.0, 160.0, 190.0)

        o0 = lock.step(0.0, [], is_detector_tick=True)
        self.assertEqual(o0.lock_state, LockState.UNLOCKED.value)
        self.assertEqual(o0.identity_epoch, 0)
        self.assertIsNone(o0.primary_box)

        o1 = lock.step(0.24, [FaceDetection(primary, 0.95)], is_detector_tick=True)
        self.assertEqual(o1.lock_state, LockState.ACQUIRING.value)
        lock.step(0.48, [FaceDetection(primary, 0.95)], is_detector_tick=True)
        o3 = lock.step(0.72, [FaceDetection(primary, 0.95)], is_detector_tick=True)
        self.assertEqual(o3.lock_state, LockState.LOCKED.value)
        self.assertEqual(o3.identity_epoch, 1)

        # Brief 0.24 s occlusion coasts and re-attaches in the same epoch.
        oc1 = lock.step(0.96, [], is_detector_tick=True)
        self.assertEqual(oc1.lock_state, LockState.OCCLUDED_COAST.value)
        self.assertEqual(oc1.identity_epoch, 1)
        self.assertIsNotNone(oc1.primary_box)

        re1 = lock.step(1.20, [FaceDetection(primary, 0.95)], is_detector_tick=True)
        self.assertEqual(re1.lock_state, LockState.LOCKED.value)
        self.assertEqual(re1.identity_epoch, 1)

        # > 0.50 s occlusion fails closed into REACQUIRE_OR_RESET and bumps epoch.
        lock.step(1.44, [], is_detector_tick=True)
        lock.step(1.68, [], is_detector_tick=True)
        rst = lock.step(1.96, [], is_detector_tick=True)
        self.assertEqual(rst.lock_state, LockState.REACQUIRE_OR_RESET.value)
        self.assertEqual(rst.reason, "coast_timeout")
        self.assertEqual(rst.identity_epoch, 2)
        self.assertIsNone(rst.primary_box)
        self.assertFalse(rst.window_valid)

        # After cooldown -> UNLOCKED -> re-acquire in epoch 3.
        u = lock.step(2.24, [], is_detector_tick=True)
        self.assertEqual(u.lock_state, LockState.UNLOCKED.value)
        self._lock_primary(lock, primary, t0=2.48)
        self.assertEqual(lock.identity_epoch, 3)

    def test_persistent_35pct_background_face_and_passerby_recover(self) -> None:
        lock = PrimaryFaceLock(LockConfig())
        primary = Box(220.0, 150.0, 160.0, 190.0)
        bg_35 = Box(460.0, 170.0, 94.6, 112.4)
        self.assertAlmostEqual(bg_35.area / primary.area, 0.35, places=2)

        valid_seen = False
        for i in range(25 * 30):
            t = i / 30.0
            tick = i % 7 == 0
            dets = [FaceDetection(primary, 0.94), FaceDetection(bg_35, 0.90)]
            if 5.0 <= t <= 11.0:
                px = 20.0 + (t - 5.0) * 18.0
                dets.append(FaceDetection(Box(px, 120.0, 68.0, 80.0), 0.88))
            out = lock.step(t, dets, is_detector_tick=tick)
            if out.window_valid:
                valid_seen = True
        self.assertTrue(valid_seen)
        self.assertEqual(lock.identity_epoch, 1)
        self.assertGreater(lock.ignored_background_faces, 50)

    def test_overlap_crossing_peer_intrusion_and_frame_size_change_fail_closed(self) -> None:
        primary = Box(240.0, 160.0, 160.0, 190.0)

        # 1. Overlap (IoU > 0.05)
        lock = PrimaryFaceLock(LockConfig())
        t = self._lock_primary(lock, primary)
        overlapping = Box(340.0, 180.0, 100.0, 120.0)
        self.assertGreater(box_iou(primary, overlapping), 0.05)
        out = lock.step(t, [FaceDetection(primary), FaceDetection(overlapping)], is_detector_tick=True)
        self.assertEqual(out.lock_state, LockState.REACQUIRE_OR_RESET.value)
        self.assertEqual(out.reason, "overlapping_faces")
        self.assertTrue(is_multi_face_reset_reason(out.reason))
        self.assertGreater(out.identity_epoch, 1)

        # 2. Peer foreground intruder (>= 75% area)
        lock2 = PrimaryFaceLock(LockConfig())
        t = self._lock_primary(lock2, primary)
        peer = Box(20.0, 160.0, 155.0, 185.0)
        out2 = lock2.step(t, [FaceDetection(primary), FaceDetection(peer)], is_detector_tick=True)
        self.assertEqual(out2.lock_state, LockState.REACQUIRE_OR_RESET.value)
        self.assertEqual(out2.reason, "peer_foreground_intrusion")
        self.assertTrue(is_multi_face_reset_reason(out2.reason))
        self.assertGreater(out2.identity_epoch, 1)

        # 3. Frame resolution change while active resets fail-closed and bumps epoch.
        lock3 = PrimaryFaceLock(LockConfig(frame_width=640.0, frame_height=480.0))
        self._lock_primary(lock3, primary)
        ep = lock3.identity_epoch
        changed = lock3.set_frame_size(800.0, 450.0)
        self.assertTrue(changed)
        self.assertEqual(lock3.state, LockState.UNLOCKED)
        self.assertEqual(lock3.identity_epoch, ep + 1)

    def test_helpers_fail_closed_and_summary_payload_has_no_coordinates(self) -> None:
        dets = detections_from_boxes(
            [
                (100, 50, 80, 90),
                (float("nan"), 50, 80, 90),
                (10, 10, -5, 40),
                (10, 10, 0, 40),
                (10, 10, 40),
            ],
            scale=0.5,
        )
        self.assertEqual(len(dets), 1)
        self.assertEqual(dets[0].box, Box(200.0, 100.0, 160.0, 180.0))
        self.assertEqual(detections_from_boxes([(10, 10, 40, 40)], scale=0.0), [])
        self.assertEqual(detections_from_boxes([(10, 10, 40, 40)], scale=float("nan")), [])

        lock = PrimaryFaceLock(LockConfig())
        out = lock.step(0.0, [FaceDetection(Box(220.0, 150.0, 160.0, 190.0))], is_detector_tick=True)
        payload = face_lock_summary_payload(out, epoch_reset=False)
        self.assertEqual(
            set(payload.keys()),
            {
                "lock_state",
                "identity_epoch",
                "epoch_reset",
                "window_valid",
                "reason",
                "ignored_background_faces",
                "active_distractor_count",
            },
        )
        self.assertNotIn("primary_box", payload)
        self.assertNotIn("220", repr(payload))
        self.assertGreaterEqual(len(MULTI_FACE_RESET_REASONS), 10)

    def test_determinism_across_repeated_runs(self) -> None:
        def run_trace():
            lock = PrimaryFaceLock(LockConfig())
            primary = Box(220.0, 150.0, 160.0, 190.0)
            bg = Box(460.0, 170.0, 90.0, 108.0)
            trace = []
            for i in range(150):
                t = i / 30.0
                dets = [FaceDetection(primary, 0.94)]
                if 2.0 <= t <= 4.0:
                    dets.append(FaceDetection(bg, 0.88))
                out = lock.step(t, dets, is_detector_tick=(i % 7 == 0))
                trace.append((out.lock_state, out.identity_epoch, out.reason, out.ignored_background_faces))
            return trace

        self.assertEqual(run_trace(), run_trace())


class CaptureFaceLockIntegrationTests(unittest.TestCase):
    """End-to-end capture.py + FaceLockGuard + RepeatGuard + POS/PulseDecoder tests (F2, F3)."""

    def _run_capture_scenario(self, frame_iter, detector, *, use_pulse: bool = False):
        from macpulse.decoder import PulseDecoder
        from macpulse.fixtures import load_synthetic_weights, write_synthetic_model_pair
        from macpulse.pos_decoder import POSDecoder
        from . import capture

        stop = threading.Event()
        sent: list[dict] = []
        decoders: list = []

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
                detector.current_t = t
                return True, frame

            def release(self):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            if use_pulse:
                st_path, _ = write_synthetic_model_pair(tmp)

                def factory(_path):
                    dec = PulseDecoder(st_path, weight_loader=load_synthetic_weights)
                    dec.detector = detector
                    decoders.append(dec)
                    return dec
            else:
                def factory(_path):
                    dec = POSDecoder()
                    dec.detector = detector
                    decoders.append(dec)
                    return dec

            with patch.object(capture, "send", lambda m, p=b"": sent.append(m)):
                capture.run(None, stop, Source, factory)
        return sent, decoders[0]

    def test_capture_recovers_passerby_and_persistent_35pct_background_face_pos_and_pulse(self) -> None:
        primary = Box(220.0, 150.0, 160.0, 190.0)
        bg_35 = Box(460.0, 170.0, 94.6, 112.4)

        def schedule(t: float) -> list[Box]:
            boxes = [primary, bg_35]
            if 5.0 <= t <= 12.0:
                px = 20.0 + (t - 5.0) * 14.0
                boxes.append(Box(px, 110.0, 68.0, 80.0))
            return boxes

        for use_pulse in (False, True):
            with self.subTest(decoder="PulseDecoder" if use_pulse else "POSDecoder"):
                rng = np.random.default_rng(42)
                det = _ScriptedDetector(schedule)

                def frames():
                    for i in range(23 * 30):
                        t = 100.0 + i / 30.0
                        boxes = schedule(t - 100.0)
                        pairs = [(boxes[0], 72), (boxes[1], 114)]
                        if len(boxes) > 2:
                            pairs.append((boxes[2], 126))
                        yield t, _make_pulse_frame(t, pairs, rng=rng)

                # Adjust schedule to relative time (t - 100.0)
                det_rel = _ScriptedDetector(lambda t: schedule(t - 100.0))
                sent, dec = self._run_capture_scenario(frames(), det_rel, use_pulse=use_pulse)

                self.assertFalse(any("error" in m for m in sent))
                statuses = [m["result"]["status"] for m in sent]
                self.assertNotIn("multiple_faces", statuses)
                accepted = [m["result"] for m in sent if m["result"]["status"] == "accepted"]
                self.assertGreaterEqual(len(accepted), 1)
                self.assertEqual(accepted[-1]["bpm"], 72)

                fl_msgs = [m["face_lock"] for m in sent if "face_lock" in m]
                self.assertTrue(fl_msgs)
                self.assertEqual(max(m["identity_epoch"] for m in fl_msgs), 1)
                self.assertGreater(fl_msgs[-1]["ignored_background_faces"], 40)
                # Teardown cleanly cleared decoder buffer.
                self.assertFalse(dec.batch)

    def test_capture_brief_occlusion_coasts_without_epoch_reset(self) -> None:
        primary = Box(220.0, 150.0, 160.0, 190.0)

        def schedule(t: float) -> list[Box]:
            rel = t - 200.0
            if 10.0 <= rel <= 10.28:
                return []  # Brief <0.50 s hand wave / blink-out
            return [primary]

        rng = np.random.default_rng(7)
        det = _ScriptedDetector(schedule)

        def frames():
            for i in range(23 * 30):
                t = 200.0 + i / 30.0
                yield t, _make_pulse_frame(t, [(primary, 78)], rng=rng)

        sent, _ = self._run_capture_scenario(frames(), det, use_pulse=False)
        fl_msgs = [m["face_lock"] for m in sent if "face_lock" in m]
        states = {m["lock_state"] for m in fl_msgs}
        self.assertIn(LockState.OCCLUDED_COAST.value, states)
        self.assertNotIn(LockState.REACQUIRE_OR_RESET.value, states)
        self.assertEqual(max(m["identity_epoch"] for m in fl_msgs), 1)
        accepted = [m["result"] for m in sent if m["result"]["status"] == "accepted"]
        self.assertTrue(accepted)
        self.assertEqual(accepted[-1]["bpm"], 78)

    def test_capture_seat_swap_resets_optical_buffer_with_zero_mixed_windows(self) -> None:
        """Person A (72 BPM) leaves (>0.50 s) and Person B (108 BPM) sits down: 0 mixed windows."""
        primary = Box(220.0, 150.0, 160.0, 190.0)
        # Person A present [0, 22.0), empty chair [22.0, 23.0), Person B present [23.0, 47.0).
        def schedule(t: float) -> list[Box]:
            rel = t - 300.0
            if 22.0 <= rel < 23.0:
                return []
            return [primary]

        rng = np.random.default_rng(99)
        det = _ScriptedDetector(schedule)

        def frames():
            for i in range(47 * 30):
                t = 300.0 + i / 30.0
                rel = t - 300.0
                if rel < 22.0:
                    pairs = [(primary, 72)]
                elif rel < 23.0:
                    pairs = []
                else:
                    pairs = [(primary, 108)]
                yield t, _make_pulse_frame(t, pairs, rng=rng)

        sent, _ = self._run_capture_scenario(frames(), det, use_pulse=False)

        # Verify epoch reset occurred during the empty-chair gap (>0.50 s coast_timeout).
        resets = [m for m in sent if m.get("face_lock", {}).get("epoch_reset")]
        self.assertGreaterEqual(len(resets), 3)  # 0->1 (A lock), 1->2 (coast_timeout), 2->3 (B lock)
        reset_reasons = [m["face_lock"]["reason"] for m in resets]
        self.assertIn("coast_timeout", reset_reasons)

        # Audit EVERY emitted window: ZERO windows may straddle the swap boundary (322.0..323.0)!
        seen_ids: list[int] = []
        windows_by_id: dict[int, dict] = {}
        for m in sent:
            r = m["result"]
            if r["window_end"] is not None and r["reading_id"] not in windows_by_id:
                windows_by_id[r["reading_id"]] = r
                seen_ids.append(r["reading_id"])

        # reading_id must stay strictly monotonic across decoder resets!
        self.assertEqual(seen_ids, sorted(seen_ids))
        self.assertEqual(len(seen_ids), len(set(seen_ids)))
        self.assertGreaterEqual(len(windows_by_id), 2)

        a_windows = []
        b_windows = []
        for wid, r in windows_by_id.items():
            ws, we = r["window_start"], r["window_end"]
            # Must lie strictly inside Person A [300, 322) OR strictly inside Person B [323, 347)!
            strictly_a = ws >= 300.0 - 1e-6 and we <= 322.05
            strictly_b = ws >= 323.0 - 1e-6 and we <= 347.05
            self.assertTrue(
                strictly_a or strictly_b,
                f"Silent identity-mixed window {wid}: [{ws}, {we}] straddles swap 322..323!",
            )
            if strictly_a and r["status"] == "accepted":
                a_windows.append(r["bpm"])
            if strictly_b and r["status"] == "accepted":
                b_windows.append(r["bpm"])

        self.assertTrue(a_windows)
        self.assertTrue(b_windows)
        self.assertEqual(a_windows[-1], 72)
        self.assertEqual(b_windows[-1], 108)

    def test_capture_overlapping_intruder_and_pixel_cut_fail_closed_and_clear_buffer(self) -> None:
        from macpulse.pos_decoder import POSDecoder
        from .capture import FaceLockGuard

        primary = Box(220.0, 150.0, 160.0, 190.0)
        overlapping = Box(300.0, 165.0, 140.0, 170.0)
        self.assertGreater(box_iou(primary, overlapping), 0.05)

        mode = ["solo"]
        det = _ScriptedDetector(lambda _t: [primary] if mode[0] == "solo" else [primary, overlapping])
        dec = POSDecoder()
        dec.detector = det
        guard = FaceLockGuard(dec)
        rng = np.random.default_rng(13)

        # Acquire and lock over first 1.5 s.
        for i in range(45):
            t = 400.0 + i / 30.0
            det.current_t = t
            guard.push(_make_pulse_frame(t, [(primary, 75)], rng=rng), t)
        self.assertEqual(guard.lock.state, LockState.LOCKED)
        self.assertEqual(guard.lock.identity_epoch, 1)
        self.assertGreater(len(dec.batch), 10)

        # Overlapping intruder triggers immediate fail-closed reset + clears optical buffer!
        mode[0] = "overlap"
        hit = None
        for i in range(45, 60):
            t = 400.0 + i / 30.0
            det.current_t = t
            res = guard.push(_make_pulse_frame(t, [(primary, 75), (overlapping, 102)], rng=rng), t)
            if guard.last_epoch_reset:
                hit = res
                break
        self.assertIsNotNone(hit)
        self.assertEqual(hit["status"], "multiple_faces")
        self.assertIsNone(hit["bpm"])
        self.assertEqual(len(dec.batch), 0)
        self.assertEqual(guard.lock.state, LockState.REACQUIRE_OR_RESET)
        self.assertEqual(guard.lock.identity_epoch, 2)
        self.assertEqual(guard.status_payload()["epoch_reset"], True)

        # Re-lock solo, then inject abrupt pixel brightness cut -> epoch bumps and buffer wipes!
        mode[0] = "solo"
        for i in range(60, 110):
            t = 400.0 + i / 30.0
            det.current_t = t
            guard.push(_make_pulse_frame(t, [(primary, 75)], rng=rng), t)
        self.assertEqual(guard.lock.state, LockState.LOCKED)
        ep_before_cut = guard.lock.identity_epoch
        self.assertGreater(len(dec.batch), 5)

        t_cut = 400.0 + 110 / 30.0
        det.current_t = t_cut
        bright = _make_pulse_frame(t_cut, [(primary, 75)], bg_bgr=(240, 240, 240), rng=rng)
        res_cut = guard.push(bright, t_cut)
        self.assertIn("cut", res_cut["status"])
        self.assertEqual(len(dec.batch), 0)
        self.assertGreater(guard.lock.identity_epoch, ep_before_cut)
        self.assertTrue(guard.last_epoch_reset)


class SessionQualityAndDashboardEpochResetTests(unittest.TestCase):
    """SessionQualityTracker, Dashboard, and MirrXor 0.4.1 preservation tests (F3, F4)."""

    def test_session_quality_resets_cleanly_on_identity_epoch_bump(self) -> None:
        tracker = SessionQualityTracker()
        tracker.record_start(10.0)
        # Epoch 1 accumulates warmup + fresh reading time.
        tracker.record_capture_message(
            {
                "time": 10.0,
                "face_lock": {"lock_state": "LOCKED", "identity_epoch": 1, "epoch_reset": False},
                "result": {"status": "collecting", "reading_id": 0, "bpm": None},
            }
        )
        tracker.record_capture_message(
            {
                "time": 10.5,
                "face_lock": {"lock_state": "LOCKED", "identity_epoch": 1, "epoch_reset": False},
                "result": {"status": "accepted", "reading_id": 1, "bpm": 72.0},
            }
        )
        tracker.record_capture_message(
            {
                "time": 11.0,
                "face_lock": {"lock_state": "LOCKED", "identity_epoch": 1, "epoch_reset": False},
                "result": {"status": "accepted", "reading_id": 1, "bpm": 72.0},
            }
        )
        before = tracker.summary()
        self.assertAlmostEqual(before.warmup_seconds, 0.5, places=6)
        self.assertAlmostEqual(before.fresh_reading_seconds, 0.5, places=6)

        # Epoch bump 1 -> 2 resets prior-epoch quality state cleanly!
        tracker.record_capture_message(
            {
                "time": 11.2,
                "face_lock": {
                    "lock_state": "REACQUIRE_OR_RESET",
                    "identity_epoch": 2,
                    "epoch_reset": True,
                    "reason": "coast_timeout",
                },
                "result": {"status": "face", "reading_id": 1, "bpm": None},
            }
        )
        tracker.record_capture_message(
            {
                "time": 11.5,
                "face_lock": {"lock_state": "UNLOCKED", "identity_epoch": 2, "epoch_reset": False},
                "result": {"status": "face", "reading_id": 1, "bpm": None},
            }
        )
        tracker.record_stop(11.5)
        after = tracker.summary()
        # Cumulative session totals persist across identity-epoch bumps and add up to active_seconds.
        self.assertAlmostEqual(after.warmup_seconds, 0.5, places=6)
        self.assertAlmostEqual(after.fresh_reading_seconds, 0.7, places=6)
        self.assertAlmostEqual(after.missed_detection_seconds, 0.3, places=6)
        self.assertAlmostEqual(after.active_seconds, 1.5, places=6)
        payload_text = repr(after.to_dict())
        self.assertNotIn("identity_epoch", payload_text)
        self.assertNotIn("coast_timeout", payload_text)

    def test_dashboard_epoch_reset_clears_aged_display_and_pauses_on_foreground_multiface(self) -> None:
        from PySide6.QtWidgets import QApplication
        from . import app as app_mod
        from .app import Dashboard

        app = QApplication.instance() or QApplication([])
        clock = [500.0]
        with patch.object(app_mod.time, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(app_mod.time, "time", side_effect=lambda: 1700000000.0 + clock[0]):
            ui = Dashboard(public=True)
            self.addCleanup(ui.close)
            ui.proc = Mock()
            ui.started = 500.0
            ui.offset = 1700000000.0
            ui.quality.record_start(500.0)

            # 1. Locked with ignored Tier-1 background face -> stays live and records fresh reading.
            r1 = {
                "reading_id": 1,
                "window_start": 480.0,
                "window_end": 500.0,
                "status": "accepted",
                "progress": 1.0,
                "bpm": 74.0,
                "rois": [],
                "trace": [1.0, 2.0],
                "scores": [0.9],
                "bpm_axis": [74],
            }
            ui.accept(
                {
                    "time": 500.0,
                    "w": 2,
                    "h": 2,
                    "face_lock": {
                        "lock_state": "LOCKED",
                        "identity_epoch": 1,
                        "epoch_reset": False,
                        "ignored_background_faces": 5,
                        "active_distractor_count": 1,
                    },
                    "result": r1,
                },
                bytes(12),
            )
            clock[0] = 500.4
            ui.accept(
                {
                    "time": 500.4,
                    "w": 2,
                    "h": 2,
                    "result": dict(r1, status="awb_step", bpm=None, window_end=None),
                },
                bytes(12),
            )
            self.assertIsNotNone(ui.proc)
            self.assertEqual(ui.previous_estimate(), (74.0, 0))
            self.assertAlmostEqual(ui.quality_summary().fresh_reading_seconds, 0.4, places=6)

            # 2. Non-multi-face identity_epoch bump (coast_timeout) -> clears aged display & active freshness while preserving session totals.
            clock[0] = 500.7
            ui.accept(
                {
                    "time": 500.7,
                    "w": 2,
                    "h": 2,
                    "face_lock": {
                        "lock_state": "REACQUIRE_OR_RESET",
                        "identity_epoch": 2,
                        "epoch_reset": True,
                        "reason": "coast_timeout",
                    },
                    "result": dict(r1, status="face", bpm=None, window_end=None),
                },
                bytes(12),
            )
            self.assertIsNotNone(ui.proc)
            self.assertIsNone(ui.previous_estimate())
            self.assertIsNone(ui._last_display)
            self.assertAlmostEqual(ui.quality_summary().fresh_reading_seconds, 0.4, places=6)
            self.assertAlmostEqual(ui.quality_summary().active_seconds, 0.7, places=6)

            # 3. Foreground multi-face conflict -> resets quality AND pauses capture for privacy.
            clock[0] = 501.0
            ui.accept(
                {
                    "time": 501.0,
                    "w": 2,
                    "h": 2,
                    "face_lock": {
                        "lock_state": "REACQUIRE_OR_RESET",
                        "identity_epoch": 3,
                        "epoch_reset": True,
                        "reason": "overlapping_faces",
                    },
                    "result": dict(r1, status="multiple_faces", bpm=None, window_end=None),
                },
                bytes(12),
            )
            self.assertIsNone(ui.proc)
            self.assertIsNone(ui._last_display)
            self.assertIn("Multiple faces", ui.note)
        app.processEvents()

    def test_mirrxor_041_and_packaging_contracts_preserved(self) -> None:
        from . import portability, profile_ui

        self.assertTrue(profile_ui.PAUSED)
        self.assertIn("Built by Blood", CHARTS_PATH.read_text(encoding="utf-8"))
        self.assertIn("mac_app/face_lock.py", portability.SOURCE_FILES_TO_SCAN)
        self.assertIn("mac_app.test_face_lock", BUILD_CMD_PATH.read_text(encoding="utf-8"))
        self.assertIn("FaceLockGuard", CAPTURE_PATH.read_text(encoding="utf-8"))

    def test_second_face_memory_expires_for_solo_user_and_survives_freeze_reset_and_distant_pair(self) -> None:
        """Regression tests for re-audit conditions B3, B5, and B7."""
        from .capture import FaceLockGuard

        class _StubDecoder:
            def __init__(self, det):
                self.detector = det
                self.batch = []
                self.box = None
                self._seq = 0

            def reset(self):
                self.batch = []
                self.box = None

            def push(self, frame, t):
                self._seq += 1
                return dict(
                    reading_id=self._seq,
                    window_start=None,
                    window_end=None,
                    status="collecting",
                    progress=0.0,
                    bpm=None,
                    rois=[],
                    trace=[],
                    scores=[],
                    bpm_axis=[],
                )

        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        scale = 360.0 / 640.0

        def scaled(boxes):
            return np.array([[x * scale, y * scale, w * scale, h * scale] for x, y, w, h in boxes], dtype=float) if boxes else ()

        # B5: Two distant small faces (both ineligible -> no_eligible_primary) must emit multiple_faces immediately.
        far_det = Mock(detectMultiScale=Mock(return_value=scaled([(180.0, 200.0, 56.0, 66.0), (400.0, 200.0, 56.0, 66.0)])))
        far_guard = FaceLockGuard(_StubDecoder(far_det))
        res_b5 = far_guard.push(frame, 100.0)
        self.assertEqual(res_b5["status"], "multiple_faces")

        # B3: Brief passer-by at t=112..113 s must NOT cause multiple_faces when solo user looks away at t=130 s.
        user = (240.0, 145.0, 160.0, 190.0)
        passerby = (40.0, 170.0, 75.0, 90.0)
        current_boxes = [user]
        b3_det = Mock(detectMultiScale=Mock(side_effect=lambda *a, **k: scaled(current_boxes)))
        b3_guard = FaceLockGuard(_StubDecoder(b3_det))
        # Acquire lock on solo user (0..1 s), then brief passer-by at 12..13 s, then solo until 29 s, then look away at 30 s.
        for i in range(1, 30 * 30):
            t = 100.0 + i / 30.0
            if 112.0 <= t < 113.0:
                current_boxes = [user, passerby]
            elif 129.0 <= t < 130.0:
                current_boxes = []
            else:
                current_boxes = [user]
            out = b3_guard.push(frame, t)
            self.assertNotEqual(out["status"], "multiple_faces", f"unexpected multiple_faces at t={t:.2f}")

        # B7: Freeze reset (FaceLockGuard.reset()) while user leaves must retain recent second-face memory.
        b7_boxes = [user]
        b7_det = Mock(detectMultiScale=Mock(side_effect=lambda *a, **k: scaled(b7_boxes)))
        b7_guard = FaceLockGuard(_StubDecoder(b7_det))
        for i in range(1, 45):
            t = 200.0 + i / 30.0
            b7_boxes = [user, passerby] if t >= 201.0 else [user]
            b7_guard.push(frame, t)
        self.assertIsNotNone(b7_guard._second_face_t)
        # Simulate RepeatGuard freeze reset, then only bystander remains 1 s later.
        b7_guard.reset()
        b7_boxes = [passerby]
        out_b7 = b7_guard.push(frame, 202.5)
        self.assertEqual(out_b7["status"], "multiple_faces")


if __name__ == "__main__":
    unittest.main()
