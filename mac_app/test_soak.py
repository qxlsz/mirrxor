"""Bounded offline soak, GUI stall vs. stable delivery, and MLX timing tests.

Uses only deterministic synthetic fixtures from 84c4340, mocks camera and
permission bridges before Dashboard initialization, uses zero live network,
and enforces hard single-process RSS and wall-clock runtime caps. Build.command
runs this module in its own process under mac_app/offline.sb.
"""
from __future__ import annotations

import ctypes
import gc
import json
import math
import os
import resource
import sys
import tempfile
import time
import tracemalloc
import unittest
import weakref
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import mlx.core as mx
import numpy as np
from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QProcess, QTimer
from PySide6.QtWidgets import QApplication

from macpulse.decoder import PulseDecoder
from macpulse.fixtures import load_synthetic_weights, write_synthetic_model_pair
from macpulse.verify import FixedFace, synthetic_frames
from . import app as app_mod, capture, charts, native
from .app import Dashboard
from .comparison import CAMERAS, snapshot
from .session import Session, TYPED, Window
from .session_quality import SessionQualityTracker
from .watch_relay import Receiver

RSS_CAP_MB = 768.0
RUNTIME_CAP_S = 90.0
_SUITE_START = time.monotonic()


def current_rss_mb() -> float:
    """Return current process resident memory in MiB (macOS mach_task_basic_info)."""
    try:
        libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")

        class _MachTaskBasicInfo(ctypes.Structure):
            _fields_ = [
                ("virtual_size", ctypes.c_uint64),
                ("resident_size", ctypes.c_uint64),
                ("resident_size_max", ctypes.c_uint64),
                ("user_time_sec", ctypes.c_uint32),
                ("user_time_usec", ctypes.c_uint32),
                ("system_time_sec", ctypes.c_uint32),
                ("system_time_usec", ctypes.c_uint32),
                ("policy", ctypes.c_int32),
                ("suspend_count", ctypes.c_int32),
            ]

        info = _MachTaskBasicInfo()
        count = ctypes.c_uint32(ctypes.sizeof(info) // ctypes.sizeof(ctypes.c_uint32))
        libc.mach_task_self.restype = ctypes.c_uint32
        if libc.task_info(libc.mach_task_self(), 20, ctypes.byref(info), ctypes.byref(count)) == 0:
            return info.resident_size / (1024 * 1024)
    except Exception:
        pass
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)


def _mlx_mem_bytes() -> tuple[int, int, int]:
    def _get(name: str) -> int:
        fn = getattr(mx, name, None) or getattr(mx.metal, name, None)
        return int(fn()) if fn is not None else 0

    return (
        _get("get_active_memory"),
        _get("get_cache_memory"),
        _get("get_peak_memory"),
    )


def _clear_mlx_cache() -> None:
    fn = getattr(mx, "clear_cache", None) or getattr(mx.metal, "clear_cache", None)
    if fn is not None:
        fn()


def _reset_mlx_peak() -> None:
    fn = getattr(mx, "reset_peak_memory", None) or getattr(mx.metal, "reset_peak_memory", None)
    if fn is not None:
        fn()


def _assert_within_caps(test: unittest.TestCase, label: str) -> None:
    rss = current_rss_mb()
    elapsed = time.monotonic() - _SUITE_START
    test.assertLessEqual(
        rss, RSS_CAP_MB, f"Single-process RSS cap exceeded at {label}: {rss:.1f} MiB > {RSS_CAP_MB} MiB"
    )
    test.assertLessEqual(
        elapsed, RUNTIME_CAP_S, f"Runtime cap exceeded at {label}: {elapsed:.1f} s > {RUNTIME_CAP_S} s"
    )


class _Signal:
    def __init__(self):
        self._callbacks = []

    def connect(self, fn):
        self._callbacks.append(fn)

    def emit(self, *args):
        for fn in list(self._callbacks):
            fn(*args)


class _CleanFakeProcess:
    """Zero-call-recording QProcess stand-in that drops buffered bytes on stop/delete."""

    def __init__(self, *_a):
        self.readyReadStandardOutput = _Signal()
        self.finished = _Signal()
        self.errorOccurred = _Signal()
        self._buf = bytearray()
        self.closed = False

    def start(self, exe, args):
        pass

    def write(self, data):
        pass

    def feed(self, data: bytes):
        self._buf.extend(data)
        self.readyReadStandardOutput.emit()

    def canReadLine(self) -> bool:
        return b"\n" in self._buf

    def readLine(self) -> bytes:
        idx = self._buf.index(b"\n") + 1
        line = bytes(self._buf[:idx])
        del self._buf[:idx]
        return line

    def bytesAvailable(self) -> int:
        return len(self._buf)

    def read(self, n: int) -> bytes:
        chunk = bytes(self._buf[:n])
        del self._buf[:n]
        return chunk

    def closeWriteChannel(self):
        self.closed = True

    def waitForFinished(self, _ms: int) -> bool:
        self._buf.clear()
        return True

    def kill(self):
        self._buf.clear()

    def deleteLater(self):
        self._buf.clear()
        self.readyReadStandardOutput._callbacks.clear()
        self.finished._callbacks.clear()
        self.errorOccurred._callbacks.clear()


class _StubReceiver:
    def __init__(self):
        self.status = "connected"
        self.samples: list[tuple[float, float]] = []
        self.closed = False

    def poll(self):
        rows, self.samples = self.samples, []
        return rows

    def close(self):
        self.closed = True
        self.samples.clear()
        self.status = "closed"


class _StubDecoder:
    def push(self, frame, t):
        return {"reading_id": 0, "status": "collecting"}

    def reset(self):
        pass


class _CameraMockedTestCase(unittest.TestCase):
    """Base case that mocks camera and permissions before any Dashboard initializes."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.bridge_mock = Mock(side_effect=AssertionError("native.bridge must not run"))
        self.discover_mock = Mock(return_value=[("cam-1", "Synthetic USB Cam")])
        self.auth_mock = Mock(return_value=native.AUTH_AUTHORIZED)
        self.camera_mock = Mock(side_effect=AssertionError("native.Camera must not run"))
        self._patches = [
            patch.object(native, "bridge", self.bridge_mock),
            patch.object(native, "discover", self.discover_mock),
            patch.object(native, "auth_status", self.auth_mock),
            patch.object(native, "Camera", self.camera_mock),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        _assert_within_caps(self, self.id())

    def _make_dashboard(self) -> Dashboard:
        discover_before = self.discover_mock.call_count
        auth_before = self.auth_mock.call_count
        ui = Dashboard()
        self.assertEqual(self.discover_mock.call_count, discover_before)
        self.assertEqual(self.auth_mock.call_count, auth_before)
        self.bridge_mock.assert_not_called()
        self.camera_mock.assert_not_called()
        return ui


class AcceleratedMultiHourSessionSoakTests(_CameraMockedTestCase):
    """Bounded accelerated 8-hour session accounting, queue caps, and stop/reset cleanup."""

    def test_8h_session_accounting_stop_retention_and_reset_cleanup(self):
        clock_now = [1_800_000_000.0]
        clock = SimpleNamespace(
            time=lambda: clock_now[0],
            monotonic=lambda: clock_now[0] - 1_800_000_000.0,
        )
        gc.collect()
        tracemalloc.start()
        try:
            with (
                patch.object(app_mod, "QProcess", _CleanFakeProcess),
                patch.object(app_mod, "time", clock),
                patch.object(charts, "time", clock),
            ):
                ui = self._make_dashboard()
                ui.timer.stop()
                ui.show()
                self.app.processEvents()
                ui.find()
                ui.toggle()
                stub_recv = _StubReceiver()
                ui.receiver = stub_recv
                tiny_pixels = bytes(3)

                gc.collect()
                base_tm, _ = tracemalloc.get_traced_memory()

                # Simulate 8 hours (28,800 1-second windows): ~80% accepted, Watch every 6 s,
                # conflicting Watch dispute every 121 s, typed reading every 600 s.
                rid = 0
                for sec in range(1, 28_801):
                    t_mono = 20.0 + sec
                    clock_now[0] = 1_800_000_000.0 + t_mono
                    ui.last_frame = t_mono - 0.033
                    rid += 1
                    accepted = (sec % 5 != 0)
                    bpm = 72.0 + (sec % 7) * 0.5 if accepted else None
                    res = {
                        "window_start": t_mono - 20.0,
                        "window_end": t_mono,
                        "bpm": bpm,
                        "reading_id": rid,
                        "status": "accepted" if accepted else "motion",
                        "progress": 1.0,
                        "rois": [[10, 10, 20, 20]],
                        "trace": [120.0] * 10,
                        "scores": [0.1] * 10,
                        "bpm_axis": [60, 72, 90],
                    }
                    ui.accept({"time": t_mono, "w": 1, "h": 1, "result": res}, tiny_pixels)
                    if sec % 6 == 0:
                        watch_t = clock_now[0] - 0.4
                        samples = [(watch_t, 73.0)]
                        if sec % 121 == 0 and accepted:
                            samples.append((watch_t, 99.0))
                        stub_recv.samples = samples
                        ui.tick()
                    elif sec % 600 == 0:
                        ui.edit("74")
                        ui.entry.setText("74")
                        ui.submit()
                        ui.tick()
                    if sec % 7200 == 0:
                        _assert_within_caps(self, f"8h_soak_{sec}s")

                # Verify 8-hour accounting and bounded offscreen paint cost.
                self.assertEqual(len(ui.session.windows), 28_800)
                self.assertEqual(ui.session.usable, 23_040)
                self.assertGreater(len(ui.session.pairs), 3_700)
                self.assertGreaterEqual(len(ui.session.overlap), 4_800)
                self.assertGreater(len(ui.session.disputed), 25)
                self.assertEqual(len(ui.pending), 0)

                t0 = time.perf_counter()
                pixmap = ui.grab()
                paint_ms = (time.perf_counter() - t0) * 1000.0
                self.assertFalse(pixmap.isNull())
                self.assertLess(paint_ms, 80.0, f"8h offscreen paint took {paint_ms:.1f} ms")

                tm_8h, _ = tracemalloc.get_traced_memory()
                session_mb = (tm_8h - base_tm) / (1024 * 1024)
                self.assertLess(session_mb, 15.0, f"8h session heap unexpectedly large: {session_mb:.2f} MiB")

                # Stop clears live capture/relay buffers while preserving session for CSV export.
                ui.pending.append((clock_now[0] - 0.1, 72.0, "Relay"))
                ui.edit("72")
                ui.entry.setText("72")
                ui.stop()
                self.app.processEvents()
                self.assertIsNone(ui.proc)
                self.assertIsNone(ui.receiver)
                self.assertTrue(stub_recv.closed)
                self.assertIsNone(ui.image)
                self.assertIsNone(ui.header)
                self.assertIsNone(ui.personal)
                self.assertEqual(ui.result, {})
                self.assertEqual(ui.pending, [])
                self.assertIsNone(ui.edit_time)
                self.assertEqual(ui.entry.text(), "")
                self.assertIsNone(ui.watch_stamp)
                self.assertEqual(len(ui.session.windows), 28_800)

                # Reset clears all session histories and reclaims >= 85% of session heap.
                ui.reset()
                self.app.processEvents()
                gc.collect()
                self.assertEqual(len(ui.session.windows), 0)
                self.assertEqual(len(ui.session.pairs), 0)
                self.assertEqual(len(ui.session.overlap), 0)
                self.assertEqual(len(ui.session.disputed), 0)
                self.assertEqual(ui.session.usable, 0)
                self.assertEqual(ui.elapsed, 0)

                tm_after_reset, _ = tracemalloc.get_traced_memory()
                reclaimed_ratio = 1.0 - max(0.0, (tm_after_reset - base_tm)) / max(1.0, (tm_8h - base_tm))
                self.assertGreater(
                    reclaimed_ratio,
                    0.85,
                    f"reset() reclaimed only {reclaimed_ratio:.1%} of 8h session heap",
                )

                # Hide also clears in-memory session.
                ui.session.windows.append(Window(0.0, 20.0, 72.0))
                ui.hide()
                self.app.processEvents()
                self.assertEqual(len(ui.session.windows), 0)
                ui.close()
                self.app.processEvents()
        finally:
            tracemalloc.stop()

    def test_repeat_guard_and_receiver_queue_bounds(self):
        gc.collect()
        tracemalloc.start()
        try:
            base_tm, _ = tracemalloc.get_traced_memory()
            guard = capture.RepeatGuard(_StubDecoder())
            arr = np.zeros((16,), dtype=np.uint32)
            tm_at_20m = None
            # 1 simulated hour at 30 fps = 108,000 unique frames.
            for i in range(108_000):
                arr[0] = i
                guard.push(arr, i / 30.0)
                if i == 36_000:
                    tm_at_20m, _ = tracemalloc.get_traced_memory()
            tm_at_60m, _ = tracemalloc.get_traced_memory()
            self.assertEqual(len(guard.seen), 600)
            self.assertLess((tm_at_60m - base_tm) / 1024.0, 512.0)
            self.assertLess(abs(tm_at_60m - tm_at_20m) / 1024.0, 64.0)

            # High-rate input respects hard LIMIT = 2400.
            guard_hi = capture.RepeatGuard(_StubDecoder())
            for i in range(3000):
                arr[0] = i
                guard_hi.push(arr, i / 200.0)
            self.assertEqual(len(guard_hi.seen), capture.RepeatGuard.LIMIT)
            del guard, guard_hi
            gc.collect()
        finally:
            tracemalloc.stop()

        # Receiver queue strictly caps at 4096 and clears on close() with zero sockets opened.
        recv = Receiver("127.0.0.1")
        for i in range(6000):
            recv._queue.append((1_800_000_000.0 + i, 72.0))
        self.assertEqual(len(recv._queue), 4096)
        self.assertEqual(recv._queue[0][0], 1_800_000_000.0 + (6000 - 4096))
        recv.close()
        self.assertEqual(len(recv._queue), 0)
        self.assertEqual(recv.status, "closed")

    def test_12h_dense_watch_pairing_30hz_paint_parity_and_latency(self):
        """Dense 12-hour 1 Hz Watch pairing + 30 Hz UI paint load: exact parity, O(1) summary, bounded paint/heap."""
        start = 1_800_000_000.0
        clock_now = [start + 43_220.0]
        clock = SimpleNamespace(
            time=lambda: clock_now[0],
            monotonic=lambda: clock_now[0] - start,
        )

        def linear_reference(sess):
            deltas = [p.delta for p in sess.pairs if not p.typed] or [p.delta for p in sess.pairs]
            stats = (len(deltas), math.fsum(map(abs, deltas)) / len(deltas), math.fsum(deltas) / len(deltas)) if deltas else (0, None, None)
            latest = max(sess.pairs, key=lambda w: w.end, default=None)
            typed = sum(w.typed for w in sess.pairs)
            return stats, latest, typed

        with (
            patch.object(app_mod, "time", clock),
            patch.object(charts, "time", clock),
        ):
            ui = self._make_dashboard()
            ui.timer.stop()
            ui.show()
            self.app.processEvents()
            ui.session = Session(CAMERAS[0], include_signal=False)
            sess = ui.session
            # Populate realistic multi-category v4 coverage telemetry so charts.coverage() paints full bars.
            ui.quality.record_start(0.0)
            for idx, (st, rid, bpm_v) in enumerate((
                ("collecting", 0, None),
                ("collecting", 0, None),
                ("accepted", 1, 72.0),
                ("accepted", 1, 72.0),
                ("accepted", 2, 73.0),
                ("motion", 2, None),
                ("accepted", 3, 72.5),
                ("accepted", 3, 72.5),
            )):
                ui.quality.record_decoder_result(0.25 * (idx + 1), {"status": st, "reading_id": rid, "bpm": bpm_v})
            ui.quality.record_stop(2.25)

            gc.collect()
            tracemalloc.start()
            try:
                base_tm, _ = tracemalloc.get_traced_memory()
                for sec in range(1, 43_201):
                    accepted = sec % 5 != 0
                    bpm = round(68.0 + ((sec * 17) % 41) * 0.35, 3) if accepted else None
                    res = {
                        "window_start": sec,
                        "window_end": 20.0 + sec,
                        "bpm": bpm,
                        "status": "accepted" if accepted else "motion",
                        "quality": 0.35 if accepted else 0.08,
                        "reading_id": sec,
                    }
                    sess.append(res, start)
                    stamp = start + 20.0 + sec - 0.4
                    watch_bpm = round(69.2 + ((sec * 13) % 37) * 0.35, 3)
                    if sec % 600 == 1:
                        sess.pair(start + 20.0 + sec - 0.5, round(watch_bpm + 1.5, 3), TYPED)
                        if sec % 1200 == 1:
                            sess.pair(stamp, watch_bpm, "Relay", received=stamp + 0.5)
                    else:
                        sess.pair(stamp, watch_bpm, "Relay", received=stamp + 0.5)
                        if sec % 151 == 0 and accepted:
                            sess.pair(stamp, round(watch_bpm + 22.0, 3), "Relay", received=stamp + 0.9)
                        elif sec % 109 == 0 and accepted:
                            sess.pair(float(int(stamp)), watch_bpm, "CSV", "CSV trunc", received=stamp + 10.0)
                gc.collect()
                tm_12h, _ = tracemalloc.get_traced_memory()
                heap_12h_mb = (tm_12h - base_tm) / (1024 * 1024)
            finally:
                tracemalloc.stop()

            self.assertEqual(len(sess.windows), 43_200)
            self.assertGreater(len(sess.pairs), 34_000)
            self.assertLess(heap_12h_mb, 16.0, f"12h dense session heap too large: {heap_12h_mb:.2f} MiB")
            self.assertGreater(ui.quality_summary().fresh_reading_seconds, 0.0)

            # Exact parity at 12-hour depth (incremental vs linear math.fsum AND Trace JSON).
            ref_stats, ref_latest, ref_typed = linear_reference(sess)
            self.assertEqual(sess.stats(), ref_stats)
            self.assertIs(sess.latest_pair(), ref_latest)
            self.assertEqual(sess.typed_count(), ref_typed)

            trace_payload = json.loads(snapshot(sess))
            self.assertEqual(len(trace_payload["windows"]), 43_200)
            trace_watch_deltas = [
                w["camera_bpm"] - w["watch"]["bpm"]
                for w in trace_payload["windows"]
                if w["watch"] is not None and w["watch"]["source"] != "typed"
            ]
            trace_typed_count = sum(
                1 for w in trace_payload["windows"]
                if w["watch"] is not None and w["watch"]["source"] == "typed"
            )
            self.assertEqual(len(trace_watch_deltas), ref_stats[0])
            self.assertEqual(trace_typed_count, ref_typed)
            self.assertAlmostEqual(
                math.fsum(map(abs, trace_watch_deltas)) / len(trace_watch_deltas),
                ref_stats[1],
                places=5,
            )
            self.assertAlmostEqual(
                math.fsum(trace_watch_deltas) / len(trace_watch_deltas),
                ref_stats[2],
                places=5,
            )
            del trace_payload, trace_watch_deltas
            gc.collect()

            # 30 Hz summary + 1 Hz dense Watch arrivals (10 simulated s = 300 frames): O(1) vs linear scan.
            inc_ms = []
            for frame in range(300):
                if frame % 30 == 0:
                    sec = 43_201 + (frame // 30)
                    sess.append(
                        {"window_start": sec, "window_end": 20.0 + sec, "bpm": 73.25, "status": "accepted"},
                        start,
                    )
                    sess.pair(start + 20.0 + sec - 0.4, 72.15, "Relay")
                t0 = time.perf_counter()
                _ = (sess.stats(), sess.latest_pair(), sess.typed_count())
                inc_ms.append((time.perf_counter() - t0) * 1000.0)
            inc_ms.sort()
            inc_p50, inc_p99 = inc_ms[150], inc_ms[297]

            lin_ms = []
            for _ in range(15):
                t0 = time.perf_counter()
                _ = linear_reference(sess)
                lin_ms.append((time.perf_counter() - t0) * 1000.0)
            lin_ms.sort()
            lin_p50 = lin_ms[7]

            self.assertLess(inc_p99, 1.0, f"Incremental 12h summary p99 too high: {inc_p99:.4f} ms")
            self.assertGreater(lin_p50 / max(inc_p50, 1e-6), 50.0)
            self.assertGreater(lin_p50 / max(inc_p99, 1e-6), 20.0)

            # Post-cadence exact parity + bounded offscreen Dashboard.grab() paint at 12-hour depth.
            ref_stats, ref_latest, ref_typed = linear_reference(sess)
            self.assertEqual(sess.stats(), ref_stats)
            self.assertIs(sess.latest_pair(), ref_latest)
            self.assertEqual(sess.typed_count(), ref_typed)

            ui.result = {
                "window_start": 43_210.0,
                "window_end": 43_230.0,
                "bpm": 73.25,
                "reading_id": 43_210,
                "status": "accepted",
                "progress": 1.0,
                "rois": [[10, 10, 20, 20]],
                "trace": [120.0] * 10,
                "scores": [0.1] * 10,
                "bpm_axis": [60, 73, 90],
            }
            for _ in range(3):
                self.assertFalse(ui.grab().isNull())
            paint_ms = []
            for frame in range(30):
                t0 = time.perf_counter()
                pix = ui.grab()
                paint_ms.append((time.perf_counter() - t0) * 1000.0)
                self.assertFalse(pix.isNull())
            paint_ms.sort()
            self.assertLess(paint_ms[15], 33.3, f"12h offscreen paint p50 exceeded 30 fps budget: {paint_ms[15]:.1f} ms")

            ui.reset()
            self.assertEqual(ui.session.stats(), (0, None, None))
            self.assertIsNone(ui.session.latest_pair())
            self.assertEqual(ui.session.typed_count(), 0)
            self.assertIsNone(ui.session.camera_category)
            self.assertFalse(ui.session.include_signal)
            self.assertEqual(ui.quality_summary(), SessionQualityTracker().summary())
            ui.close()
            self.app.processEvents()


class GuiStallVsStableDeliveryTests(_CameraMockedTestCase):
    """Compare stable 30 fps frame delivery against sub-threshold and over-threshold GUI stalls."""

    def test_synthetic_pipe_stable_vs_subthreshold_and_overthreshold_stalls(self):
        w, h = 640, 480
        frame_bytes = bytes(w * h * 3)

        def run_case(stalls: dict[int, float], total: int = 60) -> dict:
            now = [1_800_000_000.0]
            clock = SimpleNamespace(time=lambda: now[0], monotonic=lambda: now[0] - 1_800_000_000.0)
            accepted = 0
            with (
                patch.object(app_mod, "QProcess", _CleanFakeProcess),
                patch.object(app_mod, "time", clock),
                patch.object(charts, "time", clock),
            ):
                ui = self._make_dashboard()
                ui.timer.stop()
                ui.show()
                self.app.processEvents()
                ui.find()
                ui.toggle()
                proc = ui.proc

                def pkt(idx: int, ts: float) -> bytes:
                    meta = {
                        "time": ts,
                        "w": w,
                        "h": h,
                        "result": {
                            "window_start": max(0.0, ts - 20.0),
                            "window_end": ts if idx == 30 else None,
                            "bpm": 72.0 if idx == 30 else None,
                            "reading_id": 1 if idx >= 30 else 0,
                            "status": "accepted" if idx == 30 else "collecting",
                            "progress": min(1.0, idx / 600.0),
                            "rois": [[100, 80, 120, 40]],
                            "trace": [120.0] * 10,
                            "scores": [0.1] * 139 if idx >= 30 else [],
                            "bpm_axis": list(range(42, 181)) if idx >= 30 else [],
                        },
                    }
                    return json.dumps(meta, separators=(",", ":")).encode() + b"\n" + frame_bytes

                i = 0
                while i < total and ui.proc is not None:
                    if i in stalls:
                        n = max(1, int(round(stalls[i] * 30)))
                        chunk = bytearray()
                        for k in range(n):
                            chunk.extend(pkt(i + k, (i + k) / 30.0))
                        now[0] = 1_800_000_000.0 + (i + n - 1) / 30.0 + 0.01
                        proc.feed(bytes(chunk))
                        del chunk
                        if ui.proc is not None:
                            accepted += n
                            ui.tick()
                        i += n
                    else:
                        ts = i / 30.0
                        now[0] = 1_800_000_000.0 + ts + 0.005
                        proc.feed(pkt(i, ts))
                        if ui.proc is not None:
                            accepted += 1
                            if i % 3 == 0:
                                ui.tick()
                        i += 1

                out = {
                    "accepted": accepted,
                    "stopped": ui.proc is None,
                    "note": ui.note,
                    "image_cleared": ui.image is None,
                    "result_cleared": not bool(ui.result),
                    "windows": len(ui.session.windows),
                }
                ui.close()
                self.app.processEvents()
                return out

        stable = run_case({})
        sub_400ms = run_case({15: 0.40})
        over_650ms = run_case({15: 0.65})

        self.assertFalse(stable["stopped"])
        self.assertEqual(stable["accepted"], 60)
        self.assertEqual(stable["windows"], 1)

        self.assertFalse(sub_400ms["stopped"])
        self.assertEqual(sub_400ms["accepted"], 60)
        self.assertEqual(sub_400ms["windows"], 1)

        self.assertTrue(over_650ms["stopped"])
        self.assertEqual(over_650ms["accepted"], 15)
        self.assertIn("Frame gap", over_650ms["note"])
        self.assertTrue(over_650ms["image_cleared"])
        self.assertTrue(over_650ms["result_cleared"])

    def test_real_qprocess_stable_vs_subthreshold_and_overthreshold_stall(self):
        worker_code = (
            "import json, os, sys, threading, time\n"
            "from mac_app import capture\n"
            "sel = json.loads(sys.stdin.buffer.readline())\n"
            "stop = threading.Event()\n"
            "def watch():\n"
            "    os.read(0, 1); stop.set()\n"
            "threading.Thread(target=watch, daemon=True).start()\n"
            "raw = bytes(640 * 480 * 3)\n"
            "t0 = time.monotonic()\n"
            "i = 0\n"
            "while not stop.is_set() and i < sel['limit']:\n"
            "    res = {'reading_id': 0, 'window_start': None, 'window_end': None, 'status': 'collecting',\n"
            "           'progress': min(1.0, i / 600.0), 'bpm': None, 'rois': [], 'trace': [], 'scores': [], 'bpm_axis': []}\n"
            "    try:\n"
            "        capture.send({'time': time.monotonic(), 'w': 640, 'h': 480, 'result': res}, raw)\n"
            "    except BrokenPipeError:\n"
            "        break\n"
            "    i += 1\n"
            "    rem = t0 + i / 30.0 - time.monotonic()\n"
            "    if rem > 0:\n"
            "        stop.wait(rem)\n"
        )

        def run_qproc(stall_ms: int) -> dict:
            ui = self._make_dashboard()
            ui.show()
            self.app.processEvents()
            ui.find()

            ui.offset = time.time() - time.monotonic()
            ui.started = time.monotonic()
            ui.last_frame = None
            ui.reading_id = 0
            ui.result = {}
            ui.image = ui.header = ui.personal = None

            exit_info = {"status": None, "code": None}
            proc = ui.proc = QProcess(ui)
            proc_ref = weakref.ref(proc)
            proc.readyReadStandardOutput.connect(lambda p=proc: ui.receive(p))
            proc.finished.connect(
                lambda code, st, p=proc: (exit_info.update(status=st, code=code), ui.failed(p))
            )
            proc.errorOccurred.connect(lambda *_a, p=proc: ui.failed(p))
            proc.start(sys.executable, ["-c", worker_code])
            proc.write(json.dumps({"limit": 90}).encode() + b"\n")
            self.assertTrue(proc.waitForStarted(3000))

            frames_seen = 0
            stalled = False
            orig_accept = ui.accept

            def hooked_accept(meta, pixels):
                nonlocal frames_seen, stalled
                frames_seen += 1
                orig_accept(meta, pixels)
                if not stalled and stall_ms > 0 and frames_seen == 8:
                    stalled = True
                    time.sleep(stall_ms / 1000.0)

            ui.accept = hooked_accept
            loop = QEventLoop()
            QTimer.singleShot(1200, loop.quit)
            poll = QTimer(interval=20)
            poll.timeout.connect(lambda: loop.quit() if ui.proc is None else None)
            poll.start()
            loop.exec()
            poll.stop()

            stopped_by_guard = ui.proc is None
            stop_note = ui.note
            if ui.proc is not None:
                ui.stop()
            image_cleared = ui.image is None
            result_cleared = not bool(ui.result)

            # Release hook cycle and verify QProcess is collected after DeferredDelete.
            del ui.accept
            del proc
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            self.app.processEvents()
            gc.collect()
            proc_collected = proc_ref() is None

            ui.close()
            self.app.processEvents()
            return {
                "frames_seen": frames_seen,
                "stopped_by_guard": stopped_by_guard,
                "stop_note": stop_note,
                "exit_status": exit_info["status"],
                "exit_code": exit_info["code"],
                "image_cleared": image_cleared,
                "result_cleared": result_cleared,
                "proc_collected": proc_collected,
            }

        stable = run_qproc(0)
        sub_250 = run_qproc(250)
        over_650 = run_qproc(650)

        self.assertFalse(stable["stopped_by_guard"])
        self.assertGreater(stable["frames_seen"], 12)
        self.assertEqual(stable["exit_status"], QProcess.NormalExit)
        self.assertTrue(stable["proc_collected"])

        self.assertFalse(sub_250["stopped_by_guard"])
        self.assertGreater(sub_250["frames_seen"], 12)
        self.assertEqual(sub_250["exit_status"], QProcess.NormalExit)
        self.assertTrue(sub_250["proc_collected"])

        self.assertTrue(over_650["stopped_by_guard"])
        self.assertTrue(
            "stalled" in over_650["stop_note"].lower() or "frame gap" in over_650["stop_note"].lower(),
            over_650["stop_note"],
        )
        self.assertTrue(over_650["image_cleared"])
        self.assertTrue(over_650["result_cleared"])
        self.assertEqual(over_650["exit_status"], QProcess.NormalExit)
        self.assertTrue(over_650["proc_collected"])


class RealMlxTimingAndMemoryTests(unittest.TestCase):
    """Short real MLX Metal streaming timing, memory flatness, and cleanup runs."""

    def tearDown(self):
        _assert_within_caps(self, self.id())

    def test_short_real_mlx_streaming_timing_memory_and_cleanup_both_formats(self):
        self.assertTrue(mx.metal.is_available())
        with tempfile.TemporaryDirectory() as folder:
            st_path, gguf_path = write_synthetic_model_pair(folder)
            frames_72 = list(synthetic_frames(72))
            per_format_bpms = {}

            for fmt_name, model_path in (("safetensors", st_path), ("gguf", gguf_path)):
                gc.collect()
                _clear_mlx_cache()
                _reset_mlx_peak()

                decoder = PulseDecoder(model_path, weight_loader=load_synthetic_weights)
                decoder.detector = FixedFace()
                guard = capture.RepeatGuard(decoder)

                rank_ms: list[float] = []
                push_non_eval_ms: list[float] = []
                orig_rank = decoder.rank

                def timed_rank(matrix):
                    t0 = time.perf_counter()
                    scores = orig_rank(matrix)
                    rank_ms.append((time.perf_counter() - t0) * 1000.0)
                    return scores

                decoder.rank = timed_rank

                last_rid = 0
                bpms: list[float | None] = []
                mem_eval_1 = None
                mem_eval_last = None

                # 1,800 frames = 60 simulated seconds -> 41 real MLX Metal evaluations.
                for i in range(1800):
                    frame = frames_72[i % 600].copy()
                    # Stamp counter in non-ROI corner pixel so RepeatGuard treats each frame as fresh.
                    frame[0, 0, 0] = i & 0xFF
                    frame[0, 0, 1] = (i >> 8) & 0xFF
                    t0 = time.perf_counter()
                    res = guard.push(frame, i / 30.0)
                    dt_ms = (time.perf_counter() - t0) * 1000.0
                    if res["reading_id"] > last_rid:
                        last_rid = res["reading_id"]
                        bpms.append(res["bpm"])
                        if last_rid == 1:
                            mem_eval_1 = _mlx_mem_bytes()
                        mem_eval_last = _mlx_mem_bytes()
                    else:
                        push_non_eval_ms.append(dt_ms)

                self.assertEqual(last_rid, 41)
                self.assertEqual(bpms[0], 72.0)
                self.assertEqual(len(decoder.batch), 600)
                self.assertEqual(len(decoder.green), 600)
                self.assertLessEqual(len(decoder.activity), 240)
                self.assertEqual(len(guard.seen), 600)

                # MLX Metal memory stays tiny and flat across all 41 evaluations.
                self.assertEqual(mem_eval_1[0], mem_eval_last[0])
                self.assertEqual(mem_eval_1[1], mem_eval_last[1])
                self.assertLess(mem_eval_last[0], 1024 * 1024)
                self.assertLess(mem_eval_last[2], 4 * 1024 * 1024)

                # Timing stays well below real-time 33.3 ms frame budget.
                self.assertLess(float(np.median(rank_ms)), 20.0)
                self.assertLess(float(np.median(push_non_eval_ms)), 10.0)

                # Verify reset() and deletion cleanup.
                decoder.reset()
                self.assertEqual(len(decoder.batch), 0)
                self.assertEqual(len(decoder.green), 0)
                self.assertEqual(len(decoder.activity), 0)
                self.assertIsNone(decoder.prev)
                self.assertIsNone(decoder.box)
                self.assertIsNone(decoder.origin)
                self.assertIsNone(decoder.last)
                self.assertEqual(decoder.reading["scores"], [])
                self.assertEqual(decoder.reading["bpm_axis"], [])

                del orig_rank, timed_rank, guard, decoder
                gc.collect()
                active_after_del, _, _ = _mlx_mem_bytes()
                self.assertLess(active_after_del, 64 * 1024)
                _clear_mlx_cache()
                _, cache_after_clear, _ = _mlx_mem_bytes()
                self.assertEqual(cache_after_clear, 0)

                per_format_bpms[fmt_name] = bpms
                _assert_within_caps(self, f"mlx_{fmt_name}")

            # Both synthetic model formats produce identical outputs across all 41 evaluations.
            self.assertEqual(per_format_bpms["safetensors"], per_format_bpms["gguf"])

            # 5 consecutive create -> eval -> reset -> del cycles stay flat in MLX memory.
            cycle_peaks = []
            for c in range(5):
                dec = PulseDecoder(gguf_path, weight_loader=load_synthetic_weights)
                dec.detector = FixedFace()
                for i, fr in enumerate(frames_72):
                    r = dec.push(fr, i / 30.0)
                self.assertEqual(r["bpm"], 72.0)
                cycle_peaks.append(_mlx_mem_bytes())
                dec.reset()
                del dec
                gc.collect()
            self.assertEqual(cycle_peaks[0][0], cycle_peaks[-1][0])
            self.assertEqual(cycle_peaks[0][2], cycle_peaks[-1][2])


if __name__ == "__main__":
    unittest.main()
