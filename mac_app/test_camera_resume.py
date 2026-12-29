"""Offline synthetic resume, sleep/wake, disconnect, clock, and reselection tests.

Run with offscreen Qt and cached dependencies:
    QT_QPA_PLATFORM=offscreen <venv>/bin/python -m unittest mac_app.test_camera_resume

Mocks camera discovery, authorization, native bridge, and capture subprocesses
before Dashboard initialization. Never touches hardware, real cameras, system
power settings, private model weights, or participant files.
"""
from __future__ import annotations

import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from contextlib import closing
import json
import sqlite3
from pathlib import Path
import tempfile
import threading
import time
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from calibration.personal import PersonalCalibration
from macpulse.decoder import PulseDecoder
from macpulse.fixtures import load_synthetic_weights, write_synthetic_model_pair
from macpulse.verify import FixedFace, synthetic_frames
from . import app as app_mod, capture, native
from .app import Dashboard
from .camera_status import (
    BRIDGE_READ_DISCONTINUITY,
    BRIDGE_READ_INTERRUPTED,
    CameraStatusController,
    make_host_environment,
    read_error_message,
)
from .session import utc


class _SyntheticSignal:
    def __init__(self):
        self._callbacks = []

    def connect(self, fn):
        self._callbacks.append(fn)

    def emit(self, *args):
        for fn in list(self._callbacks):
            fn(*args)


class _SyntheticProcess:
    instances: list["_SyntheticProcess"] = []

    def __init__(self, *_a):
        self.readyReadStandardOutput = _SyntheticSignal()
        self.finished = _SyntheticSignal()
        self.errorOccurred = _SyntheticSignal()
        self.started_args = None
        self.written: list[bytes] = []
        self._buf = bytearray()
        self.closed = False
        self.killed = False
        _SyntheticProcess.instances.append(self)

    def start(self, exe, args):
        self.started_args = (exe, list(args))

    def write(self, data):
        self.written.append(data)

    def feed(self, data):
        self._buf.extend(data)
        self.readyReadStandardOutput.emit()

    def canReadLine(self):
        return b"\n" in self._buf

    def readLine(self):
        idx = self._buf.index(b"\n") + 1
        line = bytes(self._buf[:idx])
        del self._buf[:idx]
        return line

    def bytesAvailable(self):
        return len(self._buf)

    def read(self, n):
        chunk = bytes(self._buf[:n])
        del self._buf[:n]
        return chunk

    def closeWriteChannel(self):
        self.closed = True

    def waitForFinished(self, _ms):
        return True

    def kill(self):
        self.killed = True

    def deleteLater(self):
        pass


def _accepted_meta(now, *, reading_id=1, bpm=74, window_end=None, status="accepted"):
    end = now if window_end is None else window_end
    return {
        "time": now,
        "w": 2,
        "h": 2,
        "result": {
            "window_start": end - 20.0,
            "window_end": end,
            "bpm": bpm if status == "accepted" else None,
            "reading_id": reading_id,
            "status": status,
            "progress": 1.0 if status == "accepted" else 0.0,
            "trace": [0.2, 0.4, 0.6] if status == "accepted" else [],
            "bpm_axis": [60, 74, 90] if status == "accepted" else [],
            "scores": [0.1, 0.9, 0.2] if status == "accepted" else [],
            "rois": [[0, 0, 1, 1]],
        },
    }


def _observation_count(profile_dir: Path) -> int:
    dbs = list(profile_dir.glob("*.sqlite3"))
    if not dbs:
        return 0
    with closing(sqlite3.connect(dbs[0])) as conn:
        return conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0]


class NativeAndCaptureResumeTests(TestCase):
    def test_native_camera_read_preserves_codes_and_rejects_stale_or_invalid_frames(self):
        for err_code in (native.OPEN_UNAVAILABLE, native.READ_DISCONTINUITY, native.READ_INTERRUPTED):
            lib = Mock()
            lib.pulse_open.return_value = 1
            lib.pulse_read.return_value = err_code
            with patch.object(native, "bridge", return_value=lib):
                cam = native.Camera("cam-1", threading.Event())
                ok, frame = cam.read()
                self.assertFalse(ok)
                self.assertIsNone(frame)
                self.assertEqual(cam.code, err_code)
                cam.release()
                lib.pulse_close.assert_called_once()

        # Stale buffered frame age (>0.55s, negative, NaN, Inf) rejected as discontinuity.
        for bad_age in (0.56, 5.0, -0.01, float("nan"), float("inf")):
            lib = Mock()
            lib.pulse_open.return_value = 1

            def _stale_read(_buf, _sz, details, age=bad_age):
                details[0], details[1], details[2] = 4.0, 4.0, age
                return 1

            lib.pulse_read.side_effect = _stale_read
            with patch.object(native, "bridge", return_value=lib):
                cam = native.Camera("cam-1", threading.Event())
                ok, frame = cam.read()
                self.assertFalse(ok)
                self.assertIsNone(frame)
                self.assertEqual(cam.code, native.READ_DISCONTINUITY)

        # Invalid frame dimensions fail closed without slicing invalid memory.
        for bad_w, bad_h in ((0, 4), (4, -2), (10000, 10000), (float("nan"), 4)):
            lib = Mock()
            lib.pulse_open.return_value = 1

            def _bad_dim(_buf, _sz, details, w=bad_w, h=bad_h):
                details[0], details[1], details[2] = w, h, 0.01
                return 1

            lib.pulse_read.side_effect = _bad_dim
            with patch.object(native, "bridge", return_value=lib):
                cam = native.Camera("cam-1", threading.Event())
                ok, frame = cam.read()
                self.assertFalse(ok)
                self.assertIsNone(frame)
                self.assertEqual(cam.code, native.OPEN_UNAVAILABLE)

    def test_capture_sleep_wake_wall_clock_jump_stops_without_post_gap_reading(self):
        with tempfile.TemporaryDirectory() as directory:
            _, gguf_path = write_synthetic_model_pair(directory)
            frames = list(synthetic_frames(90))
            wall_now = [1_700_000_000.0]
            mono_now = [100.0]
            sent = []

            class SleepWakeCamera:
                code = 1

                def __init__(self):
                    self.index = 0
                    self.stamp = 0.0
                    self.released = False

                def read(self):
                    # 600 pre-sleep frames, then Mac sleeps 1800 s while monotonic pauses.
                    if self.index == 600:
                        wall_now[0] += 1800.0
                        mono_now[0] += 1 / 30
                    else:
                        wall_now[0] += 1 / 30
                        mono_now[0] += 1 / 30
                    self.stamp = mono_now[0]
                    frame = frames[self.index % len(frames)]
                    self.index += 1
                    return True, frame

                def release(self):
                    self.released = True

            cam = SleepWakeCamera()
            decoder_holder = []

            def factory(path):
                dec = PulseDecoder(path, weight_loader=load_synthetic_weights)
                dec.detector = FixedFace()
                decoder_holder.append(dec)
                return dec

            with patch.object(capture, "send", side_effect=lambda m, p=b"": sent.append(m)):
                capture.run(
                    gguf_path,
                    threading.Event(),
                    lambda: cam,
                    factory,
                    wall_clock=lambda: wall_now[0],
                    mono_clock=lambda: mono_now[0],
                )

            self.assertTrue(cam.released)
            self.assertEqual(len(decoder_holder), 1)
            self.assertFalse(decoder_holder[0].batch)
            # Stops on frame 601 (index 600) — never silently restarts post-wake.
            self.assertEqual(cam.index, 601)
            self.assertTrue(sent[-1].get("clock_discontinuity"))
            self.assertIn("Clock changed", sent[-1]["error"])
            # Pre-sleep frame 600 produced the 90 BPM window; zero post-sleep frames sent.
            frame_msgs = [m for m in sent if "result" in m]
            self.assertEqual(len(frame_msgs), 600)
            self.assertEqual(frame_msgs[-1]["result"]["bpm"], 90)

    def test_capture_interrupted_and_disconnect_stop_cleanly_and_reset_decoder(self):
        for err_code, expected_snippet in [
            (BRIDGE_READ_INTERRUPTED, "woke from sleep"),
            (-1, "Camera disconnected"),
            (BRIDGE_READ_DISCONTINUITY, "Camera time jumped"),
        ]:
            sent = []
            reads = [0]

            class FailingCam:
                code = 1
                stamp = 10.0
                released = False

                def read(self):
                    reads[0] += 1
                    if reads[0] == 1:
                        return True, np.zeros((16, 16, 3), np.uint8)
                    self.code = err_code
                    return False, None

                def release(self):
                    self.released = True

            cam = FailingCam()
            decoder = Mock()
            decoder.push.return_value = {
                "status": "collecting",
                "bpm": None,
                "reading_id": 0,
                "window_start": None,
                "window_end": None,
                "rois": [],
            }
            with patch.object(capture, "send", side_effect=lambda m, p=b"": sent.append(m)):
                capture.run("fixture", threading.Event(), lambda: cam, lambda _: decoder)
            self.assertTrue(cam.released)
            decoder.reset.assert_called_once()
            self.assertEqual(reads[0], 2)
            self.assertIn(expected_snippet, sent[-1]["error"])
            self.assertEqual(read_error_message(err_code), sent[-1]["error"])

    def test_capture_timestamp_gap_and_backward_step_stop_no_silent_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            _, gguf_path = write_synthetic_model_pair(directory)
            base_frame = next(synthetic_frames(90))
            for bad_stamp in (10.6, 10.033, 9.5, float("nan")):
                sent = []

                class DiscontinuousCam:
                    code = 1
                    released = False

                    def __init__(self):
                        self.stamps = [10.0, 10.033, bad_stamp, 11.0, 11.033, 11.066]
                        self.idx = 0
                        self.stamp = 10.0

                    def read(self):
                        self.stamp = self.stamps[self.idx]
                        self.idx += 1
                        return True, base_frame

                    def release(self):
                        self.released = True

                cam = DiscontinuousCam()
                decoders = []

                def factory(path):
                    dec = PulseDecoder(path, weight_loader=load_synthetic_weights)
                    dec.detector = FixedFace()
                    decoders.append(dec)
                    return dec

                with patch.object(capture, "send", side_effect=lambda m, p=b"": sent.append(m)):
                    capture.run(gguf_path, threading.Event(), lambda: cam, factory)

                self.assertTrue(cam.released)
                self.assertFalse(decoders[0].batch)
                # Must stop immediately at bad_stamp (idx == 3), never continuing to idx 4..6.
                self.assertEqual(cam.idx, 3)
                self.assertIn("Camera time jumped", sent[-1]["error"])
                self.assertEqual(len([m for m in sent if "result" in m]), 2)

    def test_decoder_gap_requires_full_fresh_20s_with_zero_pre_gap_readings(self):
        with tempfile.TemporaryDirectory() as directory:
            st_path, gguf_path = write_synthetic_model_pair(directory)
            for path in (gguf_path, st_path):
                dec = PulseDecoder(path, weight_loader=load_synthetic_weights)
                dec.detector = FixedFace()
                for i, frame in enumerate(synthetic_frames(90)):
                    r = dec.push(frame, i / 30)
                self.assertEqual(r["bpm"], 90)
                self.assertEqual(r["reading_id"], 1)

                # 5-second sleep/disconnect gap invalidates everything immediately.
                gap_frame = next(synthetic_frames(90))
                gap_res = dec.push(gap_frame, 25.0)
                self.assertEqual(gap_res["status"], "gap")
                self.assertIsNone(gap_res["bpm"])
                self.assertIsNone(gap_res["window_start"])
                self.assertIsNone(gap_res["window_end"])
                self.assertFalse(gap_res["trace"] or gap_res["scores"] or dec.batch)

                # Fresh post-gap frames must produce ZERO readings for the first 19.9 s.
                for i, frame in enumerate(synthetic_frames(90)):
                    t = 25.0 + (i + 1) / 30
                    r = dec.push(frame, t)
                    if i < 599:
                        self.assertIsNone(r["bpm"])
                        self.assertIsNone(r["window_start"])
                        self.assertIsNone(r["window_end"])
                        self.assertEqual(r["reading_id"], 1)
                self.assertEqual(r["bpm"], 90)
                self.assertEqual(r["reading_id"], 2)
                self.assertGreaterEqual(r["window_start"], 25.0)


class DashboardResumeAndLifecycleUI(TestCase):
    """Real offscreen Qt tests with all hardware/camera mocks installed before init."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        _SyntheticProcess.instances.clear()
        self.bridge_mock = Mock(side_effect=AssertionError("native.bridge must not run"))
        self.discover_mock = Mock(
            return_value=[("cam-1", "Built-in Cam"), ("cam-2", "USB External Cam")]
        )
        self.auth_mock = Mock(return_value=native.AUTH_AUTHORIZED)
        self.camera_mock = Mock(side_effect=AssertionError("native.Camera must not run"))
        self._patches = [
            patch.object(native, "bridge", self.bridge_mock),
            patch.object(native, "discover", self.discover_mock),
            patch.object(native, "auth_status", self.auth_mock),
            patch.object(native, "Camera", self.camera_mock),
            patch.object(app_mod, "QProcess", _SyntheticProcess),
        ]
        for p in self._patches:
            p.start()
        self.win = Dashboard()
        self.win.camera_status = CameraStatusController(
            env=make_host_environment(frozen=True)
        )
        self.win.show()
        self.app.processEvents()
        # No discovery, auth probe, native bridge load, or capture spawn during init.
        self.discover_mock.assert_not_called()
        self.auth_mock.assert_not_called()
        self.bridge_mock.assert_not_called()
        self.assertEqual(len(_SyntheticProcess.instances), 0)

    def tearDown(self):
        self.win.close()
        self.app.processEvents()
        for p in reversed(self._patches):
            p.stop()

    def _render(self):
        self.app.processEvents()
        pixmap = self.win.grab()
        self.assertFalse(pixmap.isNull())

    def test_sleep_wake_application_suspended_clears_session_pauses_profile_no_silent_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            ui = self.win
            ui.find()
            ui.profile = PersonalCalibration(directory, "owner", opted_in=True)
            ui.toggle()
            self.assertEqual(len(_SyntheticProcess.instances), 1)
            proc1 = ui.proc

            now = time.monotonic()
            ui.offset = time.time() - now
            proc1.feed(json.dumps(_accepted_meta(now, reading_id=1)).encode() + b"\n" + bytes(12))
            self.assertEqual(len(ui.session.windows), 1)
            self.assertEqual(ui.result.get("bpm"), 74)
            self.assertIsNotNone(ui.image)
            self.assertEqual(_observation_count(Path(directory)), 1)

            receiver = ui.receiver = Mock(status="connected")
            ui.pending.append((time.time() - 0.2, 72.0, "Manual ≈"))
            self._render()

            # Synthetic macOS sleep/suspend -> wake.
            ui.state_changed(Qt.ApplicationSuspended)
            receiver.close.assert_called_once()
            self.assertIsNone(ui.proc)
            self.assertTrue(proc1.closed)
            self.assertIsNone(ui.image)
            self.assertIsNone(ui.personal)
            self.assertEqual(ui.result, {})
            self.assertFalse(ui.session.windows)
            self.assertFalse(ui.pending)
            self.assertIsNone(ui.profile)
            self.assertFalse(ui.active)
            self.assertFalse(ui.camera_status.permission.user_consented)
            self._render()

            # Wake returns application to active — must NEVER silently restart capture.
            ui.state_changed(Qt.ApplicationActive)
            self.assertIsNone(ui.proc)
            self.assertEqual(len(_SyntheticProcess.instances), 1)
            self.assertIsNone(ui.profile)
            self.assertEqual(ui.result, {})
            self._render()

    def test_delayed_old_callbacks_after_suspend_stop_and_restart_are_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            ui = self.win
            ui.find()
            profile = ui.profile = PersonalCalibration(directory, "owner", opted_in=True)
            ui.toggle()
            proc1 = ui.proc
            now = time.monotonic()
            ui.offset = time.time() - now
            proc1.feed(json.dumps(_accepted_meta(now, reading_id=1)).encode() + b"\n" + bytes(12))
            self.assertEqual(len(ui.session.windows), 1)
            self.assertEqual(_observation_count(Path(directory)), 1)

            # Suspend stops proc1 and clears session + profile.
            ui.state_changed(Qt.ApplicationSuspended)
            self.assertIsNone(ui.proc)

            # Delayed direct accept() while stopped must be ignored completely.
            ui.accept(_accepted_meta(now + 1.0, reading_id=2), bytes(12))
            self.assertIsNone(ui.image)
            self.assertEqual(ui.result, {})
            self.assertFalse(ui.session.windows)
            self.assertEqual(_observation_count(Path(directory)), 1)

            # User explicitly starts a fresh session (proc2).
            ui.toggle()
            proc2 = ui.proc
            self.assertIsNot(proc2, proc1)
            self.assertEqual(len(_SyntheticProcess.instances), 2)

            # Delayed stdout frame, finished, and errorOccurred from old proc1 are ignored.
            now2 = time.monotonic()
            ui.offset = time.time() - now2
            proc1.feed(json.dumps(_accepted_meta(now2, reading_id=99, bpm=120)).encode() + b"\n" + bytes(12))
            proc1.finished.emit()
            proc1.errorOccurred.emit()
            self.assertIs(ui.proc, proc2)
            self.assertIsNone(ui.image)
            self.assertEqual(ui.result, {})
            self.assertFalse(ui.session.windows)

            # Pre-start frame on proc2 (timestamped before toggle()) is rejected as Frame gap.
            pre_start_t = ui.started - 0.15
            proc2.feed(json.dumps(_accepted_meta(pre_start_t, reading_id=1)).encode() + b"\n" + bytes(12))
            self.assertIsNone(ui.proc)
            self.assertIsNone(ui.image)
            self.assertEqual(ui.result, {})
            self.assertFalse(ui.session.windows)
            self.assertIn("Frame gap", ui.note)

            # Truncated / corrupted JSON line from a crashing worker stops cleanly.
            ui.toggle()
            proc3 = ui.proc
            proc3.feed(b'{"time": 123, truncated\n')
            self.assertIsNone(ui.proc)
            self.assertIn("interrupted", ui.note.lower())

            # Delayed QTimer.singleShot consume_labels callback across reset/new import is ignored.
            ui.reset()
            ui.profile = Mock()
            scheduled = []
            with patch.object(app_mod.QTimer, "singleShot", side_effect=lambda _ms, fn: scheduled.append(fn)):
                ui._label_generation += 1
                old_gen = ui._label_generation
                ui.labels.extend([(100.0 + i, 70.0, "csv") for i in range(20)])
                ui.summary = "session-1-summary"
                ui.consume_labels(old_gen)
                self.assertEqual(ui.profile.pair.call_count, 16)
                self.assertEqual(len(scheduled), 1)

                # Suspend/reset cancels Session 1's label queue.
                ui.reset()
                self.assertFalse(ui.labels)

                # Session 2 queues fresh labels.
                ui._label_generation += 1
                ui.labels.append((500.0, 82.0, "csv"))
                ui.summary = "session-2-summary"

                # Stale Session 1 singleShot timer fires now — must NOT consume Session 2's labels!
                scheduled[0]()
                self.assertEqual(ui.profile.pair.call_count, 16)
                self.assertEqual(len(ui.labels), 1)
                self.assertNotEqual(ui.note, "session-1-summary")

            # Verify close() stops timer and disconnects applicationStateChanged cleanly.
            self.assertTrue(ui.timer.isActive())
            ui.close()
            self.assertFalse(ui.timer.isActive())
            # Post-close suspend callback must be a safe no-op.
            ui.state_changed(Qt.ApplicationSuspended)
            self.assertIsNone(ui.proc)

    def test_camera_disconnect_reconnect_no_silent_restart_and_fresh_window_only(self):
        ui = self.win
        ui.find()
        ui.toggle()
        proc1 = ui.proc
        receiver = ui.receiver = Mock(status="connected")
        now = time.monotonic()
        ui.offset = time.time() - now
        proc1.feed(json.dumps(_accepted_meta(now, reading_id=1)).encode() + b"\n" + bytes(12))
        self.assertEqual(ui.result.get("bpm"), 74)
        self.assertIsNotNone(ui.image)

        # Mid-capture disconnect stops capture and clears live state.
        proc1.feed(json.dumps({"error": "Camera disconnected. Reconnect and start again."}).encode() + b"\n")
        self.assertIsNone(ui.proc)
        self.assertIsNone(ui.image)
        self.assertIsNone(ui.personal)
        self.assertEqual(ui.result, {})
        self.assertIsNone(ui.watch_stamp)
        receiver.close.assert_called_once()
        self.assertFalse(ui.camera_status.permission.user_consented)
        self.assertIn("disconnected", ui.note.lower())

        # Refresh while unplugged (0 cameras) -> Refresh after same camera reconnects.
        self.discover_mock.return_value = []
        ui.find()
        self.assertIsNone(ui.devices.currentData())
        self.assertIsNone(ui.proc)
        self.assertEqual(len(_SyntheticProcess.instances), 1)

        self.discover_mock.return_value = [("cam-2", "USB External Cam"), ("cam-1", "Built-in Cam")]
        ui.find()
        # Same session camera cam-1 restored (even though it moved to index 1), NO silent restart!
        self.assertEqual(ui.devices.currentData(), "cam-1")
        self.assertIsNone(ui.proc)
        self.assertEqual(len(_SyntheticProcess.instances), 1)
        self._render()

        # Explicit user consent + Start opens fresh worker; worker interrupted -> stops again.
        ui.toggle()
        self.assertIsNotNone(ui.proc)
        self.assertEqual(len(_SyntheticProcess.instances), 2)
        ui.proc.feed(json.dumps({"error": read_error_message(BRIDGE_READ_INTERRUPTED)}).encode() + b"\n")
        self.assertIsNone(ui.proc)
        self.assertIn("woke from sleep", ui.note)
        self.assertFalse(ui.camera_status.permission.user_consented)

        # Unexpected worker exit stops cleanly without silent restart.
        ui.toggle()
        proc3 = ui.proc
        self.assertEqual(len(_SyntheticProcess.instances), 3)
        proc3.finished.emit()
        self.assertIsNone(ui.proc)
        self.assertIn("Capture failed", ui.note)
        self.assertEqual(len(_SyntheticProcess.instances), 3)

    def test_clock_discontinuities_forward_and_backward_prevent_pre_gap_and_mixed_training(self):
        with tempfile.TemporaryDirectory() as directory:
            ui = self.win
            ui.find()
            ui.profile = PersonalCalibration(directory, "owner", opted_in=True)

            wall = [1_700_000_100.0]
            mono = [500.0]

            with patch("mac_app.app.time.time", side_effect=lambda: wall[0]), \
                 patch("mac_app.app.time.monotonic", side_effect=lambda: mono[0]):
                ui.toggle()
                ui.proc.feed(
                    json.dumps(_accepted_meta(mono[0], reading_id=1, bpm=72)).encode()
                    + b"\n" + bytes(12)
                )
                self.assertEqual(len(ui.session.windows), 1)
                self.assertEqual(_observation_count(Path(directory)), 1)

                # 1. Forward wall-clock jump (+600 s sleep/NTP step) caught in tick().
                wall[0] += 600.0
                mono[0] += 0.1
                ui.tick()
                self.assertIsNone(ui.proc)
                self.assertIsNone(ui.image)
                self.assertEqual(ui.result, {})
                self.assertIsNone(ui.profile)
                self.assertIn("Clock changed", ui.note)

                # Restarting after wall-clock jump starts a fresh Session (no mixed UTC epochs).
                ui.toggle()
                self.assertIsNotNone(ui.proc)
                self.assertFalse(ui.session.windows)

                # 2. Backward wall-clock jump (-120 s) caught in accept() with profile re-enabled.
                ui.profile = PersonalCalibration(directory, "owner", opted_in=True)
                mono[0] += 0.1
                wall[0] += 0.1
                ui.proc.feed(
                    json.dumps(_accepted_meta(mono[0], reading_id=1, bpm=75)).encode()
                    + b"\n" + bytes(12)
                )
                self.assertEqual(len(ui.session.windows), 1)
                self.assertEqual(_observation_count(Path(directory)), 2)

                wall[0] -= 120.0
                mono[0] += 0.1
                ui.proc.feed(
                    json.dumps(_accepted_meta(mono[0], reading_id=2, bpm=78)).encode()
                    + b"\n" + bytes(12)
                )
                self.assertIsNone(ui.proc)
                self.assertIsNone(ui.profile)
                self.assertEqual(len(ui.session.windows), 1)
                self.assertEqual(_observation_count(Path(directory)), 2)
                self.assertIn("Clock changed", ui.note)

                # 3. Worker-reported clock_discontinuity stops capture and pauses profile.
                ui.profile = PersonalCalibration(directory, "owner", opted_in=True)
                ui.toggle()
                ui.proc.feed(
                    json.dumps({
                        "error": "Clock changed. Check time synchronization and restart.",
                        "clock_discontinuity": True,
                    }).encode() + b"\n"
                )
                self.assertIsNone(ui.proc)
                self.assertIsNone(ui.profile)
                self.assertTrue(ui._clock_discontinuity)

                # 4. Non-monotonic Session.append() never re-feeds old window to profile.observe().
                ui.reset()
                mock_profile = ui.profile = Mock()
                ui.toggle()
                ui.proc.feed(
                    json.dumps(_accepted_meta(mono[0], reading_id=1, window_end=mono[0])).encode()
                    + b"\n" + bytes(12)
                )
                self.assertEqual(mock_profile.observe.call_count, 1)
                mono[0] += 0.1
                wall[0] += 0.1
                # Duplicate / earlier window_end rejected by Session.append() -> no duplicate observe!
                ui.proc.feed(
                    json.dumps(_accepted_meta(mono[0], reading_id=2, window_end=mono[0] - 5.0)).encode()
                    + b"\n" + bytes(12)
                )
                self.assertEqual(mock_profile.observe.call_count, 1)
                self.assertIs(ui.profile, mock_profile)

                # 5. status == "gap" frame stops capture cleanly (no silent restart).
                mono[0] += 0.1
                wall[0] += 0.1
                ui.proc.feed(
                    json.dumps(_accepted_meta(mono[0], reading_id=3, status="gap")).encode()
                    + b"\n" + bytes(12)
                )
                self.assertIsNone(ui.proc)
                self.assertIsNone(ui.image)
                self.assertEqual(ui.result, {})
                self.assertIn("Frame gap", ui.note)

    def test_device_reselection_blocks_mixed_session_and_pauses_profile_training(self):
        with tempfile.TemporaryDirectory() as directory:
            ui = self.win
            ui.find()
            # Selecting cam-2 and Refreshing while both present preserves cam-2.
            ui.devices.setCurrentIndex(1)
            self.assertEqual(ui.devices.currentData(), "cam-2")
            ui.find()
            self.assertEqual(ui.devices.currentData(), "cam-2")

            # Switch back to cam-1, opt in to PersonalCalibration, record 1 window.
            ui.devices.setCurrentIndex(0)
            self.assertEqual(ui.devices.currentData(), "cam-1")
            ui.profile = PersonalCalibration(directory, "owner", opted_in=True)
            ui.toggle()
            proc1 = ui.proc
            self.assertEqual(json.loads(proc1.written[0])["uid"], "cam-1")

            # find() while live is ignored and does not disturb devices or proc.
            ui.find()
            self.assertIs(ui.proc, proc1)
            self.assertEqual(ui.devices.currentData(), "cam-1")

            now = time.monotonic()
            ui.offset = time.time() - now
            proc1.feed(json.dumps(_accepted_meta(now, reading_id=1)).encode() + b"\n" + bytes(12))
            self.assertEqual(len(ui.session.windows), 1)
            self.assertEqual(_observation_count(Path(directory)), 1)

            # cam-1 disconnects.
            proc1.feed(json.dumps({"error": "Camera disconnected. Reconnect and start again."}).encode() + b"\n")
            self.assertIsNone(ui.proc)

            # Two-step disconnect: Refresh #1 returns [], Refresh #2 returns ONLY cam-2.
            self.discover_mock.return_value = []
            ui.find()
            self.assertIsNone(ui.devices.currentData())

            self.discover_mock.return_value = [("cam-2", "USB External Cam")]
            ui.find()
            # Must NOT silently select cam-2! Index 0 must be "Select camera" (None).
            self.assertIsNone(ui.devices.currentData())
            self.assertEqual(ui.devices.itemText(0), "Select camera")
            self.assertIn("Previous camera disconnected", ui.note)

            # Clicking Start while "Select camera" is selected still does NOT select cam-2 or start.
            ui.toggle()
            self.assertIsNone(ui.proc)
            self.assertIsNone(ui.devices.currentData())
            self.assertEqual(len(_SyntheticProcess.instances), 1)

            # User explicitly picks cam-2 in dropdown -> pauses profile and blocks mixed-device Start!
            ui.devices.setCurrentIndex(1)
            self.assertEqual(ui.devices.currentData(), "cam-2")
            self.assertIsNone(ui.profile)
            self.assertIn("Camera changed", ui.note)

            # Even if user clicks Start without Reset, mixed-device session is blocked.
            ui.toggle()
            self.assertIsNone(ui.proc)
            self.assertEqual(len(_SyntheticProcess.instances), 1)
            # cam-1's window remains intact for CSV export until Reset.
            self.assertEqual(len(ui.session.windows), 1)
            self._render()

            # Reset clears cam-1 session; now user can explicitly start a fresh session on cam-2.
            ui.reset()
            self.assertFalse(ui.session.windows)
            self.assertIsNone(ui.profile)
            ui.find()
            self.assertEqual(ui.devices.currentData(), "cam-2")
            ui.toggle()
            self.assertIsNotNone(ui.proc)
            self.assertEqual(len(_SyntheticProcess.instances), 2)
            self.assertEqual(json.loads(ui.proc.written[0])["uid"], "cam-2")

            now2 = time.monotonic()
            ui.offset = time.time() - now2
            ui.proc.feed(json.dumps(_accepted_meta(now2, reading_id=1, bpm=68)).encode() + b"\n" + bytes(12))
            self.assertEqual(len(ui.session.windows), 1)
            self.assertEqual(ui.session.windows[0].camera, 68)
            # PersonalCalibration still contains ONLY cam-1's 1 observation — ZERO mixed-session training!
            self.assertEqual(_observation_count(Path(directory)), 1)

            # Also verify post-Reset switch with profile still active pauses profile immediately.
            ui.stop()
            ui.reset()
            self.discover_mock.return_value = [("cam-1", "Built-in Cam"), ("cam-2", "USB External Cam")]
            ui.find()
            # Previous selection cam-2 is preserved on Refresh!
            self.assertEqual(ui.devices.currentData(), "cam-2")
            ui.devices.setCurrentIndex(0)
            self.assertEqual(ui.devices.currentData(), "cam-1")
            ui.profile = PersonalCalibration(directory, "owner2", opted_in=True)
            ui.toggle()
            now3 = time.monotonic()
            ui.offset = time.time() - now3
            ui.proc.feed(json.dumps(_accepted_meta(now3, reading_id=1, bpm=71)).encode() + b"\n" + bytes(12))
            self.assertEqual(ui._profile_device_uid, "cam-1")
            ui.reset()
            # Profile stays opted-in after explicit Reset for same-setup delayed imports,
            # but switching to cam-2 pauses it immediately!
            self.assertIsNotNone(ui.profile)
            ui.devices.setCurrentIndex(1)
            self.assertIsNone(ui.profile)
            self.assertIsNone(ui._profile_device_uid)


if __name__ == "__main__":
    import unittest

    unittest.main()
