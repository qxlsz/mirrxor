"""Hardware-free checks. Run with python -m unittest mac_app.test_app."""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from contextlib import closing
import csv
from dataclasses import replace
import json
from pathlib import Path
import random
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

import numpy as np
from PySide6.QtCore import QEvent, QRectF, Qt, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from calibration.personal import DAY, PersonalCalibration
from calibration.test_consent import CRASH
from macpulse.decoder import PulseDecoder
from macpulse.fixtures import load_synthetic_weights, write_synthetic_model_pair
from macpulse.verify import FixedFace, synthetic_frames
from macpulse.weights import load_weights
from . import app as app_mod, capture, charts, native, profile_ui
from .app import Dashboard
from .camera_status import CameraStatusController, make_host_environment, open_error_payload, read_error_message
from .preflight import PermissionEvent, PermissionStatus
from .session import TYPED, Session, utc
from .session_quality import SessionQualityTracker


def result(end, bpm=90, index=1):
    return dict(window_start=end-20, window_end=end, bpm=bpm, reading_id=index,
                status="accepted" if bpm else "motion", rois=[])


class Pairing(TestCase):
    def test_boundaries(self):
        s = Session()
        for i, value in enumerate([90, None, 91]):
            s.append(result(100+i, value), 0)
        self.assertEqual(s.pair(98, 90, "csv"), "Outside timing tolerance")
        self.assertEqual(s.pair(100, 90, "csv"), "Camera abstained")
        self.assertEqual(s.pair(102, 90, "csv"), "Pending")
        self.assertEqual(s.pair(99, 92, "csv"), "Paired")
        self.assertEqual(s.pair(99, 92, "csv"), "Duplicate Watch timestamp")
        self.assertEqual(s.pair(99.5, 92, "csv"), "Window already paired")
        self.assertEqual(s.stats(), (1, 2, -2))

    def test_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)/"watch.csv"
            out = Path(directory)/"pairs.csv"
            source.write_text("timestamp_utc,bpm\n" + "".join(
                f"{utc(t)},{v}\n" for t, v in [(99.125, 88.5), (99.125, 88.5),
                                             (100.3, 91), (102, 90)]))
            s = Session()
            s.append(result(100), 0)
            s.append(result(101, None), 0)
            self.assertEqual(s.load(source), (1, 3))
            self.assertEqual(s.load(source), (0, 4))
            s.export(out)
            with out.open() as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 1)
            self.assertEqual(float(rows[0]["camera_minus_watch_bpm"]), 1.5)
            source.write_text("timestamp_utc,bpm\n2026-01-01T00:00:00,80")
            with self.assertRaises(ValueError):
                s.load(source)

    def test_decoder_invalidations(self):
        with tempfile.TemporaryDirectory() as directory:
            _, gguf_path = write_synthetic_model_pair(directory)
            decoder = PulseDecoder(gguf_path, weight_loader=load_synthetic_weights)
            decoder.detector = FixedFace()
            for i, frame in enumerate(synthetic_frames()):
                r = decoder.push(frame, i/30)
            self.assertEqual(r["bpm"], 90)
            self.assertIsNone(decoder.push(frame, 20.6)["bpm"])
            for faces, reason in [([], "face"), ([[0, 0, 80, 80]]*2, "multiple_faces"),
                                  ([[80, 80, 80, 80]], "motion")]:
                decoder.reset()
                decoder.detector = FixedFace()
                decoder.push(frame, 0)
                decoder.detector = Mock()
                decoder.detector.detectMultiScale.return_value = np.array(faces)
                r = decoder.push(frame, .3)
                self.assertEqual(r["status"], reason)
                self.assertIsNone(r["bpm"])
            decoder.reset()
            self.assertFalse(decoder.batch)

    def test_freeze_noise_recovery_and_clock(self):
        with tempfile.TemporaryDirectory() as directory:
            safetensors_path, gguf_path = write_synthetic_model_pair(directory)
            for path in (gguf_path, safetensors_path):
                decoder = PulseDecoder(path, weight_loader=load_synthetic_weights)
                decoder.detector = FixedFace()
                for i, frame in enumerate(synthetic_frames()):
                    r = decoder.push(frame, i/30)
                self.assertEqual(r["bpm"], 90)
                rng = np.random.default_rng(2026)
                for i in range(90):
                    noisy = frame if i < 30 else (frame + rng.integers(-1, 2, frame.shape)).astype(np.uint8)
                    r = decoder.push(noisy, 20+i/30)
                    self.assertIsNone(r["bpm"])
                    self.assertFalse(r["scores"] or r["trace"])
                    self.assertEqual(r["reading_id"], 1)
                self.assertEqual(r["status"], "frozen")
                for i, frame in enumerate(synthetic_frames()):
                    r = decoder.push(frame, 23+i/30)
                    if i < 599:
                        self.assertIsNone(r["bpm"])
                if not r["bpm"]:
                    r = decoder.push(next(synthetic_frames()), 43)
                self.assertEqual(r["bpm"], 90)
                self.assertGreaterEqual(r["window_start"], 23)
                for t in (41, 42, 44, float("nan")):
                    decoder.reset()
                    decoder.push(frame, 42)
                    r = decoder.push(frame, t)
                    self.assertEqual(r["status"], "gap")
                    self.assertFalse(r["bpm"] or r["trace"] or r["scores"] or decoder.batch)

    def test_production_loaders_reject_synthetic_fixtures(self):
        with tempfile.TemporaryDirectory() as directory:
            st_path, gguf_path = write_synthetic_model_pair(directory)
            for path in (gguf_path, st_path):
                with self.assertRaises(ValueError):
                    load_weights(path)
                with self.assertRaises(ValueError):
                    PulseDecoder(path)
                source = Mock(side_effect=AssertionError("camera source must not open"))
                with patch.object(capture, "send") as send:
                    capture.run(path, threading.Event(), source)
                source.assert_not_called()
                self.assertIn("Model unavailable", send.call_args.args[0]["error"])

    def test_disconnect(self):
        cap, decoder = Mock(code=1), Mock()
        cap.read.return_value = False, None
        with patch.object(capture, "send") as send:
            capture.run("fixture", threading.Event(), lambda: cap, lambda _: decoder)
            self.assertIn("disconnected", send.call_args.args[0]["error"])
        cap.release.assert_called_once()
        decoder.reset.assert_called_once()


class UI(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.win = Dashboard()
        self.win.show()
        self.app.processEvents()
        self.win.proc = Mock()
        self.win.started = time.monotonic()
        self.win.offset = time.time() - self.win.started
        self.win.reading_id = 0
        self.win.last_frame = self.win.started

    def tearDown(self):
        self.win.close()

    def test_manual_and_stale(self):
        ui = self.win
        ui.entry.setText("91")
        ui.edit_time = time.time()-9
        ui.submit()
        self.assertIn("expired", ui.note)
        ui.entry.setText("89")
        ui.edit_time = time.time()-.4
        ui.submit()
        meta = dict(time=ui.started, w=1, h=1, result=result(ui.started))
        ui.accept(meta, bytes(3))
        ui.accept(meta, bytes(3))
        ui.tick()
        self.assertEqual(len(ui.session.windows), 1)
        self.assertEqual(ui.session.stats(), (1, 1, 1))
        ui.last_frame -= .7
        ui.tick()
        self.assertIsNone(ui.image)
        self.assertIsNone(ui.result.get("bpm"))
        receiver = ui.receiver = Mock()
        ui.hide()
        receiver.close.assert_called_once()
        self.assertFalse(ui.session.windows)
        self.assertIsNone(ui.proc)

    def test_multiple_faces_pause(self):
        ui = self.win
        r = result(ui.started, None)
        r["status"] = "multiple_faces"
        ui.accept(dict(time=ui.started, w=1, h=1, result=r), bytes(3))
        self.assertIsNone(ui.proc)
        self.assertIsNone(ui.image)
        self.assertIn("Multiple faces", ui.note)

    def test_late_relay(self):
        ui = self.win
        ui.receiver = Mock(status="connected")
        ui.receiver.poll.return_value = [(time.time()-16, 90)]
        ui.tick()
        self.assertFalse(ui.pending)
        self.assertIn("skipped", ui.note)

    def test_delayed_reference_and_stale_window(self):
        ui = self.win
        ui.profile = Mock()
        ui.receiver = Mock(status="connected")
        ui.receiver.poll.return_value = []
        ui.tick()
        self.assertIn("Waiting", ui.watch_status())
        old = time.time()-80
        ui.session.append(result(old+.2), 0)
        ui.receiver.poll.return_value = [(old, 88)]
        ui.tick()
        self.assertIn("Stale", ui.watch_status())
        self.assertIn("Historical", ui.note)
        self.assertEqual(ui.session.stats(), (1, 2, 2))
        ui.receiver.poll.return_value = [(time.time() + 20, 88)]
        ui.tick()
        self.assertIn("Future", ui.note)
        ui.accept(dict(time=ui.started, w=1, h=1,
                       result=dict(result(ui.started), status="frozen")), bytes(3))
        self.assertEqual(len(ui.session.windows), 1)
        ui.profile.observe.assert_not_called()
        self.assertFalse(ui.image)

    def test_post_stop_import_and_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            ui = self.win
            profile = ui.profile = PersonalCalibration(directory, "test", opted_in=True)
            source = Path(directory)/"watch.csv"
            rows = []
            for i in range(11):
                t = ui.started - 25*(10-i)
                ui.accept(dict(time=ui.started, w=1, h=1,
                               result=result(t, 90 if i else None, i+1)), bytes(3))
                rows.append(f"{utc(t+ui.offset-.5)},92")
            ui.stop()
            self.assertIsNone(ui.image)
            self.assertFalse(ui.result)
            self.assertEqual(profile.report()["train_n"], 0)
            source.write_text("timestamp_utc,bpm\n" + "\n".join(rows))
            with patch("mac_app.app.QFileDialog.getOpenFileName", return_value=(source, "")):
                ui.import_csv()
            self.assertEqual(len(ui.session.pairs), 10)
            self.assertEqual(profile.report()["train_n"], 0)  # Provisional. See test_pairing.
            self.assertEqual(len(ui.session.overlap), 11)
            profile.erase()
            self.assertFalse(list(Path(directory).glob("*.sqlite3")))

    def test_camera_permission_states_and_restart_guidance(self):
        ui = self.win
        ui.stop()
        ui.camera_status = CameraStatusController(env=make_host_environment(frozen=True))
        with patch.object(native, "discover", return_value=[("cam-1", "USB Cam")]), \
             patch.object(native, "auth_status", return_value=native.AUTH_DENIED):
            ui.find()
        self.assertEqual(ui.status_headline(), "Permission denied")
        self.assertFalse(ui.action.isEnabled())
        self.assertIn("System Settings", ui.note)
        with patch.object(native, "discover", return_value=[("cam-1", "USB Cam")]), \
             patch.object(native, "auth_status", return_value=native.AUTH_AUTHORIZED):
            ui.find()
        self.assertEqual(ui.status_headline(), "Restart required")
        self.assertIn("Quit and reopen", ui.guidance())
        self.assertFalse(ui.action.isEnabled())
        ui.apply_camera_event(PermissionEvent.APP_RELAUNCHED)
        self.assertTrue(ui.action.isEnabled())
        with patch.object(native, "discover", return_value=[("cam-1", "USB Cam")]), \
             patch.object(native, "auth_status", return_value=native.AUTH_RESTRICTED):
            ui.find()
        self.assertEqual(ui.status_headline(), "Camera restricted")
        self.assertIn("Screen Time", ui.guidance())
        self.assertFalse(ui.action.isEnabled())
        ui.apply_camera_event(PermissionEvent.RESTRICTION_REMOVED,
                              synced_status=PermissionStatus.NOT_DETERMINED)
        self.assertTrue(ui.action.isEnabled())


class _SyntheticSignal:
    def __init__(self):
        self._callbacks = []

    def connect(self, fn):
        self._callbacks.append(fn)

    def emit(self, *args):
        for fn in list(self._callbacks):
            fn(*args)


class _SyntheticProcess:
    instances = []

    def __init__(self, *_a):
        self.readyReadStandardOutput = _SyntheticSignal()
        self.finished = _SyntheticSignal()
        self.errorOccurred = _SyntheticSignal()
        self.started_args = None
        self.written = []
        self._buf = bytearray()
        self.closed = False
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
        pass

    def deleteLater(self):
        pass


class CameraStatusUI(TestCase):
    """Real-Qt offscreen regression tests mocking camera and permissions before init."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        _SyntheticProcess.instances.clear()
        self.bridge_mock = Mock(side_effect=AssertionError("native.bridge must not run"))
        self.discover_mock = Mock(return_value=[("cam-1", "Synthetic USB Cam")])
        self.auth_mock = Mock(return_value=native.AUTH_NOT_DETERMINED)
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
        # Initialization must never enumerate cameras or probe/prompt permissions.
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

    def test_denial_and_restart_guidance_blocks_until_relaunch(self):
        ui = self.win
        self.auth_mock.return_value = native.AUTH_NOT_DETERMINED
        ui.find()
        self.discover_mock.assert_called_once()
        self.auth_mock.assert_called_once()
        self.assertTrue(ui.action.isEnabled())

        ui.toggle()
        self.assertEqual(len(_SyntheticProcess.instances), 1)
        self.assertTrue(ui.camera_status.permission_pending)
        self.assertEqual(ui.status_headline(), "Permission pending")
        self._render()

        denied_payload = open_error_payload(
            native.AUTH_DENIED, env=make_host_environment(frozen=True)
        )
        ui.proc.feed(json.dumps(denied_payload).encode() + b"\n")
        self.assertIsNone(ui.proc)
        self.assertEqual(ui.status_headline(), "Permission denied")
        self.assertFalse(ui.action.isEnabled())
        self.assertIn("System Settings", ui.note)
        self.assertIn("quit & reopen", ui.note)
        self._render()

        # Starting while denied refuses to spawn a worker.
        ui.toggle()
        self.assertIsNone(ui.proc)
        self.assertEqual(len(_SyntheticProcess.instances), 1)

        # Reset preserves denied state while clearing session.
        ui.reset()
        self.assertEqual(ui.status_headline(), "Permission denied")
        self.assertFalse(ui.action.isEnabled())

        # Refresh after enabling in System Settings triggers restart guidance.
        self.auth_mock.return_value = native.AUTH_AUTHORIZED
        ui.find()
        self.assertEqual(ui.status_headline(), "Restart required")
        self.assertIn("Quit and reopen MirrXor", ui.guidance())
        self.assertIn("Quit and reopen MirrXor", ui.note)
        self.assertFalse(ui.action.isEnabled())
        self._render()

        # Starting before relaunch refuses to spawn a worker.
        ui.toggle()
        self.assertIsNone(ui.proc)
        self.assertEqual(len(_SyntheticProcess.instances), 1)

        # Relaunch clears relaunch_required, requires fresh consent, then starts cleanly.
        res, _ = ui.apply_camera_event(PermissionEvent.APP_RELAUNCHED)
        self.assertTrue(res.accepted)
        self.assertFalse(ui.camera_status.permission.user_consented)
        self.assertTrue(ui.action.isEnabled())
        ui.toggle()
        self.assertIsNotNone(ui.proc)
        self.assertFalse(ui.camera_status.permission_pending)
        self.assertEqual(len(_SyntheticProcess.instances), 2)
        self._render()

    def test_restricted_policy_is_distinct_from_denial_and_rejects_toggle(self):
        ui = self.win
        self.auth_mock.return_value = native.AUTH_NOT_DETERMINED
        ui.find()
        ui.toggle()
        self.assertEqual(len(_SyntheticProcess.instances), 1)

        restricted_payload = open_error_payload(
            native.AUTH_RESTRICTED, env=make_host_environment(frozen=True)
        )
        ui.proc.feed(json.dumps(restricted_payload).encode() + b"\n")
        self.assertIsNone(ui.proc)
        self.assertEqual(ui.status_headline(), "Camera restricted")
        self.assertFalse(ui.action.isEnabled())
        self.assertIn("Screen Time", ui.guidance())
        self.assertIn("MDM", ui.note)
        self.assertNotIn("System Settings → Camera", ui.note)
        self._render()

        # System Settings toggle is rejected while policy-restricted.
        res, snap = ui.apply_camera_event(PermissionEvent.SYSTEM_SETTINGS_ALLOWED)
        self.assertFalse(res.accepted)
        self.assertEqual(snap.permission_status, PermissionStatus.RESTRICTED)
        ui.toggle()
        self.assertIsNone(ui.proc)
        self.assertEqual(len(_SyntheticProcess.instances), 1)

        # Lifting restriction via Refresh restores Start availability.
        self.auth_mock.return_value = native.AUTH_NOT_DETERMINED
        ui.find()
        self.assertEqual(ui.camera_status.permission.status, PermissionStatus.NOT_DETERMINED)
        self.assertTrue(ui.action.isEnabled())

    def test_pending_to_ready_and_pending_timeout(self):
        ui = self.win
        self.auth_mock.return_value = native.AUTH_NOT_DETERMINED
        ui.find()

        # Worker timeout while prompt is pending reports distinct pending-timeout guidance.
        ui.toggle()
        self.assertTrue(ui.camera_status.permission_pending)
        self.assertEqual(ui.status_headline(), "Permission pending")
        self.assertIn("macOS prompt", ui.guidance())
        self._render()
        ui.started = time.monotonic() - 46
        ui.last_frame = None
        ui.tick()
        self.assertIsNone(ui.proc)
        self.assertFalse(ui.camera_status.permission_pending)
        self.assertIn("Permission still pending", ui.note)

        # Restart and transition pending -> ready via worker signal and first valid frame.
        ui.toggle()
        ui.camera_status.permission_pending = False
        ui.proc.feed(json.dumps({"permission": "pending"}).encode() + b"\n")
        self.assertTrue(ui.camera_status.permission_pending)
        self.assertEqual(ui.status_headline(), "Permission pending")
        self.assertEqual(ui.result, {})
        self.assertIsNone(ui.image)

        now = time.monotonic()
        ui.offset = time.time() - now
        frame_meta = {
            "time": now,
            "w": 2,
            "h": 2,
            "result": {
                "window_start": now - 20,
                "window_end": now,
                "bpm": 74,
                "reading_id": 1,
                "status": "accepted",
                "progress": 1.0,
                "trace": [0.1, 0.2, 0.3],
                "bpm_axis": [60, 74, 90],
                "scores": [0.1, 0.9, 0.2],
                "rois": [[0, 0, 1, 1]],
            },
        }
        ui.proc.feed(json.dumps(frame_meta).encode() + b"\n" + bytes(2 * 2 * 3))
        self.assertFalse(ui.camera_status.permission_pending)
        self.assertEqual(ui.camera_status.permission.status, PermissionStatus.AUTHORIZED)
        self.assertEqual(ui.status_headline(), "accepted")
        self.assertEqual(ui.result.get("bpm"), 74)
        self.assertIsNotNone(ui.image)
        self.assertEqual(len(ui.session.windows), 1)
        self._render()

    def test_stale_output_cleared_on_freeze_revocation_discontinuity_and_stall(self):
        ui = self.win
        self.auth_mock.return_value = native.AUTH_AUTHORIZED
        ui.find()
        ui.profile = Mock()
        ui.profile.observe.return_value = 73.5

        def feed_accepted(reading_id):
            now = time.monotonic()
            ui.offset = time.time() - now
            meta = {
                "time": now,
                "w": 2,
                "h": 2,
                "result": {
                    "window_start": now - 20,
                    "window_end": now,
                    "bpm": 74,
                    "reading_id": reading_id,
                    "status": "accepted",
                    "progress": 1.0,
                    "trace": [0.2, 0.4, 0.6],
                    "bpm_axis": [60, 74, 90],
                    "scores": [0.1, 0.9, 0.2],
                    "rois": [[0, 0, 1, 1]],
                },
            }
            ui.proc.feed(json.dumps(meta).encode() + b"\n" + bytes(2 * 2 * 3))
            self.assertEqual(ui.result.get("bpm"), 74)
            self.assertIsNotNone(ui.image)
            self.assertEqual(ui.personal, 73.5)

        # 1. Freeze and repeated_frame clear stale preview, BPM, trace, scores, and personal output.
        ui.toggle()
        feed_accepted(1)
        for bad_status in ("frozen", "repeated_frame"):
            now = time.monotonic()
            ui.offset = time.time() - now
            bad_meta = {
                "time": now,
                "w": 2,
                "h": 2,
                "result": {
                    "window_start": now - 20,
                    "window_end": now,
                    "bpm": 74,
                    "reading_id": 2,
                    "status": bad_status,
                    "trace": [0.2, 0.4],
                    "scores": [0.1, 0.9],
                    "rois": [[0, 0, 1, 1]],
                },
            }
            ui.proc.feed(json.dumps(bad_meta).encode() + b"\n" + bytes(2 * 2 * 3))
            self.assertIsNone(ui.image)
            self.assertIsNone(ui.personal)
            self.assertIsNone(ui.result.get("bpm"))
            self.assertFalse(ui.result.get("trace"))
            self.assertFalse(ui.result.get("scores"))
            self.assertEqual(ui.status_headline(), bad_status)
            self.assertEqual(ui.guidance(), "Waiting for fresh frames. Check the camera.")
            self._render()
        self.assertEqual(len(ui.session.windows), 1)
        self.assertEqual(ui.profile.observe.call_count, 1)

        # 2. Discontinuity read error clears stale live outputs while keeping AUTHORIZED.
        feed_accepted(2)
        ui.watch_stamp = time.time()
        ui.proc.feed(json.dumps({"error": "Camera time jumped. Restart for a fresh window."}).encode() + b"\n")
        self.assertIsNone(ui.proc)
        self.assertIsNone(ui.image)
        self.assertIsNone(ui.personal)
        self.assertEqual(ui.result, {})
        self.assertIsNone(ui.watch_stamp)
        self.assertIn("Camera time jumped", ui.note)
        self.assertTrue(ui.action.isEnabled())

        # 3. Stall watchdog (>0.55 s) clears stale live outputs.
        ui.toggle()
        feed_accepted(3)
        ui.last_frame = time.monotonic() - 0.7
        ui.tick()
        self.assertIsNone(ui.proc)
        self.assertIsNone(ui.image)
        self.assertIsNone(ui.personal)
        self.assertEqual(ui.result, {})
        self.assertIn("stalled", ui.note)

        # 4. Live permission revocation stops capture, clears stale outputs, and disables Start.
        ui.toggle()
        feed_accepted(4)
        ui.apply_camera_event(PermissionEvent.SYSTEM_SETTINGS_REVOKED)
        self.assertIsNone(ui.proc)
        self.assertIsNone(ui.image)
        self.assertIsNone(ui.personal)
        self.assertEqual(ui.result, {})
        self.assertEqual(ui.status_headline(), "Permission denied")
        self.assertFalse(ui.action.isEnabled())
        self._render()

        # 5. Live policy restriction stops capture, clears stale outputs, and blocks Start.
        ui.apply_camera_event(PermissionEvent.SYSTEM_SETTINGS_ALLOWED)
        ui.apply_camera_event(PermissionEvent.APP_RELAUNCHED)
        ui.toggle()
        feed_accepted(5)
        ui.apply_camera_event(PermissionEvent.RESTRICTION_APPLIED)
        self.assertIsNone(ui.proc)
        self.assertIsNone(ui.image)
        self.assertIsNone(ui.personal)
        self.assertEqual(ui.result, {})
        self.assertEqual(ui.status_headline(), "Camera restricted")
        self.assertFalse(ui.action.isEnabled())
        self._render()


class ProfileUI(TestCase):
    """Real dialogs over synthetic profiles. HOME is a temporary folder."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        for p in (patch.dict(os.environ, HOME=root.name),
                  patch.object(profile_ui, "QProcess", _SyntheticProcess)):
            p.start()
            self.addCleanup(p.stop)
        _SyntheticProcess.instances.clear()
        self.folder = Path(root.name)/"Library/Application Support/MirrXor Pulse"
        self.ui = Dashboard()
        self.addCleanup(self.ui.close)
        self.ui.show()

    def personalize(self, *answers):
        """Press Personalize, answer each dialog in turn and return what they said."""
        shown, clicked = [], []

        def answer():
            box = QApplication.activeModalWidget()
            if box:
                name = answers[len(clicked)] if len(clicked) < len(answers) else None
                button = {b.text().replace("&", ""): b for b in box.buttons() if b.isEnabled()}.get(name)
                shown.append(box.text() + "\n" + box.informativeText())
                clicked.append(name if button else None)
                button.click() if button else box.done(0)

        timer = QTimer(interval=0)
        timer.timeout.connect(answer)
        timer.start()
        self.ui.train.click()
        timer.stop()
        self.assertEqual(clicked, list(answers), shown)
        return shown

    def enroll(self):
        """Opt in as if Personalize were not paused."""
        with patch.object(profile_ui, "PAUSED", False):
            self.personalize("Opt in and save")

    def force(self, name):
        """Close the dialog with this button, whether or not it is enabled."""
        def pick(box):
            box.picked = next(b for b in box.buttons() if b.text() == name)
            self.enabled = {b.text() for b in box.buttons() if b.isEnabled()}

        with patch.object(QMessageBox, "exec", pick), \
             patch.object(QMessageBox, "clickedButton", lambda box: box.picked):
            self.ui.train.click()

    def capture(self, *ends):
        """Accept one 20-second window for each end, given in seconds from now."""
        ui = self.ui
        ui.proc = Mock()
        ui.started = ui.last_frame = time.monotonic()
        ui.offset = time.time() - ui.started
        ui.reading_id = 0
        ui.controls()
        for i, end in enumerate(ends, 1):
            ui.accept(dict(time=ui.started, w=1, h=1, result=result(ui.started+end, 90, i)), bytes(3))

    def files(self):
        return {f.name: f.read_bytes() for f in self.folder.iterdir()}

    def sql(self, query, rows=()):
        path, = self.folder.glob("*.sqlite3")
        with closing(sqlite3.connect(path)) as db, db:
            return (db.executemany(query, rows) if rows else db.execute(query)).fetchall()

    def test_erase_is_reachable_after_a_torn_commit(self):
        PersonalCalibration(self.folder, "local-owner", opted_in=True)
        self.sql("INSERT INTO observations(end,start,raw) VALUES(?,?,77.5)",
                 [(i+.5, i-19.5) for i in range(3000)])
        child = subprocess.run([sys.executable, "-c", CRASH.replace('"a"', '"local-owner"'),
                                str(self.folder), "65536"], cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(child.returncode, -signal.SIGXFSZ)
        self.assertEqual(sorted(name.split("-")[-1] for name in self.files())[-1], "journal")
        self.ui.session.append(result(100), 0)
        self.personalize("Erase profile", "Yes")
        self.assertEqual(self.files(), {})
        self.assertFalse(self.ui.session.windows)
        self.assertIn("Backups, snapshots and exports are separate", self.ui.note)

    def test_unreadable_profile_can_be_kept_or_erased(self):
        def scramble():
            path, = self.folder.iterdir()
            path.write_bytes(b"not a database" * 99)
        # A lost row raises TypeError instead of a database error.
        for damage in (scramble, lambda: self.sql("DELETE FROM state")):
            self.enroll()
            damage()
            before = self.files()
            text, = self.personalize("No")
            self.assertIn("unreadable", text)
            self.assertEqual(self.files(), before)
            self.assertIsNone(self.ui.profile)
            self.personalize("Yes")
            self.assertEqual(self.files(), {})

    def test_withdrawal_stops_capture_and_every_later_write(self):
        self.enroll()
        ui, old = self.ui, self.ui.profile
        self.capture(-60, -30)
        self.assertEqual(self.sql("SELECT count(*) FROM observations"), [(2,)])
        self.assertFalse(ui.train.isEnabled())
        ui.pending.append((time.time()-30.5, 92, "Relay"))
        self.assertEqual(ui.quality_summary().frame_count, 2)
        profile_ui.erase_profile(ui, old)
        self.assertIsNone(ui.proc)
        self.assertFalse(ui.pending or ui.session.windows or ui.active)
        self.assertEqual(ui.quality_summary(), SessionQualityTracker().summary())  # Coverage goes too.
        self.capture(-10)
        ui.tick()
        self.assertEqual(old.observe(0, 20, 88, True), 88)
        self.assertFalse(old.pair("late", 19.5, 88, "watch"))
        self.assertEqual(self.files(), {})

    @skipUnless(hasattr(os, "chflags"), "needs the macOS Locked flag")
    def test_locked_file_is_reported_and_erase_can_be_repeated(self):
        self.enroll()
        path, = self.folder.iterdir()
        os.chflags(path, stat.UF_IMMUTABLE)
        self.addCleanup(lambda: path.exists() and os.chflags(path, 0))
        self.personalize("Erase profile", "Yes")
        self.assertIn("Unlock them in Finder", self.ui.note)
        self.assertIsNone(self.ui.profile)
        os.chflags(path, 0)
        self.personalize("Erase profile", "Yes")
        self.assertEqual(self.files(), {})

    def test_window_from_before_consent_is_never_stored(self):
        self.capture(0)
        self.ui.stop()
        self.enroll()
        self.capture(-600)  # The clock was set back, so the session skips this window.
        self.assertEqual(self.sql("SELECT count(*) FROM observations"), [(0,)])
        self.capture(30)
        self.assertEqual(self.sql("SELECT count(*) FROM observations"), [(1,)])

    def test_profile_replaced_by_another_copy_is_not_offered_for_deletion(self):
        self.enroll()
        PersonalCalibration(self.folder, "local-owner").erase()
        PersonalCalibration(self.folder, "local-owner", opted_in=True)
        self.enroll()
        self.assertEqual(self.ui.profile.report()["mode"], "collecting")

    def test_opt_in_excludes_the_folder_from_time_machine(self):
        self.enroll()
        proc, = _SyntheticProcess.instances
        self.assertEqual(proc.started_args, ("/usr/bin/tmutil", ["addexclusion", str(self.folder)]))
        proc.finished.emit(0, None)
        self.assertEqual(self.ui.note, "Profile enabled for future windows.")
        for signal_, args in ((proc.finished, (162, None)), (proc.errorOccurred, (None,))):
            self.ui.note = ""
            signal_.emit(*args)
            self.assertIn("may still back up", self.ui.note)
        self.personalize("Turn off")
        self.assertIsNone(self.ui.profile)
        self.assertEqual(len(_SyntheticProcess.instances), 1)

    def test_dialogs_do_not_promise_permanent_deletion(self):
        settings, question = self.personalize("Erase profile", "No")
        self.assertIn("traces can remain on the disk and in backups", settings)
        self.assertIn("Delete the local profile files", question)
        for word in ("permanent", "secure", "wipe", "unrecoverable"):
            self.assertNotIn(word, (settings + question).lower())

    def test_pause_leaves_a_saved_profile_alone(self):
        saved = PersonalCalibration(self.folder, "local-owner", opted_in=True)
        for i in range(30):  # Ten labels train it, then twenty over three later days let it qualify.
            day, (raw, label) = 1 if i < 10 else 2 + (i-10)//7, [(60, 68), (100, 92)][i % 2]
            end = day*DAY + 100 + 21*i
            saved.observe(end-20, end, raw, True)
            self.assertTrue(saved.pair(str(i), end-.5, label, "watch"))
        self.assertTrue(saved.activate())
        # The control: in use, this correction changes a reading.
        copy = self.folder.with_name("copy")
        shutil.copytree(self.folder, copy)
        used = PersonalCalibration(copy, "local-owner", opted_in=True)
        self.assertNotEqual(used.observe(9*DAY, 9*DAY+20, 90, True), 90)

        def state():
            return [(f.name, f.read_bytes(), f.stat().st_mtime_ns) for f in sorted(self.folder.iterdir())]

        before, ui = state(), self.ui
        for name in ("Opt in and save", "Enable correction", "Rollback", "Cancel"):
            self.force(name)
            self.assertEqual(self.enabled, {"Erase profile", "Cancel"})
            self.assertFalse(ui.profile or ui.active)
        self.capture(-60, -30)
        now = time.time()
        ui.pending += [(now-60.5, 91, "Relay"), (now-30.5, 92, TYPED)]
        ui.tick()
        self.assertEqual(ui.result["bpm"], 90)
        self.assertIsNone(ui.personal)
        ui.stop()
        source = Path(self.folder.parent)/"watch.csv"
        source.write_text(f"timestamp_utc,bpm\n{utc(now-30.4)},93\n")
        with patch("mac_app.app.QFileDialog.getOpenFileName", return_value=(source, "")):
            ui.import_csv()
        self.assertEqual(sorted(w.watch for w in ui.session.pairs), [91, 93])  # Provisional comparisons remain.
        ui.reset()
        ui.close()
        self.assertEqual(state(), before)
        ui.show()
        self.personalize("Erase profile", "No")
        self.assertEqual(state(), before)
        self.personalize("Erase profile", "Yes")
        self.assertEqual(state(), [])

    def test_pause_creates_nothing_on_a_new_mac(self):
        self.force("Opt in and save")
        self.capture(-30)
        self.assertEqual(self.ui.quality_summary().frame_count, 1)  # Coverage works, in memory only.
        self.ui.reset()
        self.assertEqual(list(Path.home().rglob("*")), [])
        self.assertFalse(_SyntheticProcess.instances)  # No Time Machine request either.


class _MockLanSocket:
    def __init__(self, port=54444, bind_error=None):
        self.bound = None
        self.closed = False
        self._port = port
        self._bind_error = bind_error
        self._stop = threading.Event()

    def bind(self, addr):
        if self._bind_error is not None:
            raise self._bind_error
        self.bound = addr

    def listen(self, _backlog):
        pass

    def settimeout(self, _timeout):
        pass

    def getsockname(self):
        return (self.bound[0], self._port)

    def accept(self):
        self._stop.wait(0.05)
        raise TimeoutError()

    def close(self):
        self.closed = True
        self._stop.set()


class LanChoiceUI(TestCase):
    """Offscreen PySide6 tests for USB Ethernet, multi-LAN explicit choice, privacy, and secret hygiene."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from .lan import InterfaceRecord, evaluate_inventory
        from .watch_relay import Receiver

        self.InterfaceRecord = InterfaceRecord
        self.evaluate_inventory = evaluate_inventory
        self.Receiver = Receiver
        _SyntheticProcess.instances.clear()
        self.provider_calls = 0
        self.sockets = []
        self.bind_error = None
        self.current_inventory = evaluate_inventory([])

        self._patches = [
            patch.object(native, "bridge", side_effect=AssertionError("native.bridge forbidden")),
            patch.object(native, "discover", return_value=[("cam-1", "Synthetic USB Cam")]),
            patch.object(native, "auth_status", return_value=native.AUTH_AUTHORIZED),
            patch.object(native, "Camera", side_effect=AssertionError("native.Camera forbidden")),
            patch.object(app_mod, "QProcess", _SyntheticProcess),
            patch("mac_app.lan.subprocess.run", side_effect=AssertionError("live LAN discovery forbidden")),
        ]
        for p in self._patches:
            p.start()

        self.win = Dashboard()
        self.win.camera_status = CameraStatusController(
            env=make_host_environment(frozen=True)
        )
        self.win.lan_inventory_provider = self._provide_inventory
        self.win.receiver_factory = self._make_receiver
        self.win.show()
        self.app.processEvents()

    def tearDown(self):
        self.win.close()
        self.app.processEvents()
        for p in reversed(self._patches):
            p.stop()

    def _provide_inventory(self):
        self.provider_calls += 1
        return self.current_inventory

    def _make_receiver(self, candidate, inventory):
        def sock_factory():
            s = _MockLanSocket(port=54444 + len(self.sockets), bind_error=self.bind_error)
            self.sockets.append(s)
            return s

        return self.Receiver(
            host=candidate.address,
            interface=candidate.interface,
            inventory=inventory,
            socket_factory=sock_factory,
            tls_context_factory=lambda: (object(), "c" * 64),
        )

    def _start_live_session(self):
        self.win.find()
        self.win.toggle()
        self.assertIsNotNone(self.win.proc)
        self.assertTrue(self.win.relay.isEnabled())

    def _assert_no_secrets_leaked(self, url):
        import urllib.parse

        _, pin, token = urllib.parse.urlsplit(url).path.split("/")
        rec_dump = ""
        if self.win.receiver is not None:
            rec_dump = f"{repr(self.win.receiver)} {self.win.receiver.diagnostics()} {self.win.receiver.__dict__}"
        diagnostics = " | ".join([
            self.win.note,
            self.win.watch_status(),
            self.win.guidance(),
            self.win.status_headline(),
            rec_dump,
            str(self.current_inventory.diagnostic_summary()),
        ])
        self.assertNotIn("watchref://", diagnostics)
        self.assertNotIn(url, diagnostics)
        self.assertNotIn(pin, diagnostics)
        self.assertNotIn(token, diagnostics)

    def test_default_privacy_no_discovery_or_listener_until_explicit_link(self):
        # Launch, Refresh, Start, Tick, Stop, and Reset must never inspect LANs or open listeners.
        self.assertEqual(self.provider_calls, 0)
        self.assertEqual(self.sockets, [])
        self.assertFalse(self.win.relay.isEnabled())
        self.win.link()  # Calling while stopped must do nothing.
        self.assertEqual(self.provider_calls, 0)

        self._start_live_session()
        self.win.tick()
        self.assertEqual(self.provider_calls, 0)
        self.assertEqual(self.sockets, [])
        self.assertIsNone(self.win.receiver)

        self.win.stop()
        self.win.reset()
        self.assertEqual(self.provider_calls, 0)
        self.assertEqual(self.sockets, [])

    def test_usb_ethernet_en5_single_lan_cancel_then_confirm_and_clear_secret(self):
        from .lan_ui import LanChoiceDialog

        self.current_inventory = self.evaluate_inventory([
            self.InterfaceRecord("en0", (), hardware_port="Wi-Fi", status="inactive"),
            self.InterfaceRecord("en5", ("10.0.20.15/24",), hardware_port="USB 10/100/1000 LAN"),
            self.InterfaceRecord("utun0", ("10.8.0.2",), is_point_to_point=True),
            self.InterfaceRecord("bridge100", ("192.168.2.1",)),
        ])
        self._start_live_session()

        # First click: cancel -> zero sockets opened.
        seen_choice = {}

        def cancel_dialog():
            box = QApplication.activeModalWidget()
            if isinstance(box, LanChoiceDialog):
                seen_choice["default_cancel"] = box.cancel_button.isDefault()
                seen_choice["open_enabled"] = box.open_button.isEnabled()
                seen_choice["excluded_text"] = box.excluded_label.text() if box.excluded_label else ""
                seen_choice["rendered"] = not box.grab().isNull()
                box.cancel_button.click()

        timer = QTimer(interval=0)
        timer.timeout.connect(cancel_dialog)
        timer.start()
        self.win.relay.click()
        timer.stop()

        self.assertTrue(seen_choice["default_cancel"])
        self.assertTrue(seen_choice["open_enabled"])
        self.assertTrue(seen_choice["rendered"])
        self.assertIn("Excluded", seen_choice["excluded_text"])
        self.assertEqual(self.sockets, [])
        self.assertIsNone(self.win.receiver)
        self.assertIn("No listener opened", self.win.note)

        # Second click: explicitly confirm USB Ethernet en5 -> binds 10.0.20.15 and clears link on close.
        captured = {}

        def confirm_and_close_link():
            box = QApplication.activeModalWidget()
            if isinstance(box, LanChoiceDialog):
                box.open_button.click()
            elif isinstance(box, QMessageBox):
                captured["text"] = box.text()
                captured["url"] = box.informativeText()
                captured["box"] = box
                box.done(0)

        timer = QTimer(interval=0)
        timer.timeout.connect(confirm_and_close_link)
        timer.start()
        self.win.relay.click()
        timer.stop()

        self.assertEqual(len(self.sockets), 1)
        self.assertEqual(self.sockets[0].bound, ("10.0.20.15", 0))
        self.assertIn("USB 10/100/1000 LAN (en5)", captured["text"])
        self.assertTrue(captured["url"].startswith("watchref://10.0.20.15:54444/"))
        self.assertEqual(captured["box"].informativeText(), "")
        self.assertEqual(self.win.relay.text(), "End link")
        self.assertIn("USB 10/100/1000 LAN (en5)", self.win.note)
        self._assert_no_secrets_leaked(captured["url"])

        # Clicking End link closes the listener.
        self.win.relay.click()
        self.assertIsNone(self.win.receiver)
        self.assertTrue(self.sockets[0].closed)
        self.assertEqual(self.win.relay.text(), "Link iPhone")

    def test_multiple_lans_require_explicit_selection_before_open_enabled(self):
        from .lan_ui import LanChoiceDialog

        self.current_inventory = self.evaluate_inventory([
            self.InterfaceRecord("en0", ("192.168.1.20/24",), hardware_port="Wi-Fi"),
            self.InterfaceRecord("en5", ("10.0.20.15/24",), hardware_port="USB 10/100/1000 LAN"),
            self.InterfaceRecord("utun3", ("10.8.0.2",), is_point_to_point=True),
            self.InterfaceRecord("en9", ("172.20.10.2",), hardware_port="iPhone USB"),
        ])
        self._start_live_session()

        observed = {}

        def pick_usb_ethernet():
            box = QApplication.activeModalWidget()
            if isinstance(box, LanChoiceDialog):
                observed["items"] = [box.selector.itemText(i) for i in range(box.selector.count())]
                observed["initially_enabled"] = box.open_button.isEnabled()
                # Attempting accept() while placeholder is active must NOT close/accept.
                box.accept()
                observed["still_visible_after_unselected_accept"] = box.isVisible()
                usb_idx = next(i for i, t in enumerate(observed["items"]) if "(en5)" in t)
                box.selector.setCurrentIndex(usb_idx)
                observed["enabled_after_pick"] = box.open_button.isEnabled()
                observed["rendered"] = not box.grab().isNull()
                box.open_button.click()
            elif isinstance(box, QMessageBox):
                observed["url"] = box.informativeText()
                box.done(0)

        timer = QTimer(interval=0)
        timer.timeout.connect(pick_usb_ethernet)
        timer.start()
        self.win.relay.click()
        timer.stop()

        self.assertFalse(observed["initially_enabled"])
        self.assertTrue(observed["still_visible_after_unselected_accept"])
        self.assertTrue(observed["enabled_after_pick"])
        self.assertTrue(observed["rendered"])
        # Excluded VPN and iPhone USB interfaces never appear in selector.
        joined = " | ".join(observed["items"])
        self.assertIn("Wi-Fi (en0) · 192.168.1.20", joined)
        self.assertIn("USB 10/100/1000 LAN (en5) · 10.0.20.15", joined)
        self.assertNotIn("utun3", joined)
        self.assertNotIn("10.8.0.2", joined)
        self.assertNotIn("iPhone USB", joined)
        self.assertNotIn("172.20.10.2", joined)

        self.assertEqual(len(self.sockets), 1)
        self.assertEqual(self.sockets[0].bound, ("10.0.20.15", 0))
        self.assertTrue(observed["url"].startswith("watchref://10.0.20.15:"))
        self._assert_no_secrets_leaked(observed["url"])

        # Hide closes the listener cleanly.
        self.win.hide()
        self.assertIsNone(self.win.receiver)
        self.assertTrue(self.sockets[0].closed)

    def test_no_private_lan_and_bind_failure_and_stop_during_dialog(self):
        from .lan_ui import LanChoiceDialog

        # 1. No eligible private LAN -> safe note, zero dialogs, zero sockets.
        self.current_inventory = self.evaluate_inventory([
            self.InterfaceRecord("lo0", ("127.0.0.1",), is_loopback=True),
            self.InterfaceRecord("en0", ("169.254.5.5",), hardware_port="Wi-Fi"),
            self.InterfaceRecord("utun0", ("10.8.0.2",), is_point_to_point=True),
        ])
        self._start_live_session()
        self.win.relay.click()
        self.assertEqual(self.win.note, "No private LAN available. Use manual entry or CSV.")
        self.assertEqual(self.sockets, [])
        self.assertIsNone(self.win.receiver)

        # 2. Bind failure cleans up without leaking secrets.
        self.current_inventory = self.evaluate_inventory([
            self.InterfaceRecord("en5", ("10.0.20.15",), hardware_port="USB 10/100/1000 LAN"),
        ])
        self.bind_error = OSError("Address already in use")

        def click_open():
            box = QApplication.activeModalWidget()
            if isinstance(box, LanChoiceDialog):
                box.open_button.click()

        timer = QTimer(interval=0)
        timer.timeout.connect(click_open)
        timer.start()
        self.win.relay.click()
        timer.stop()

        self.assertIsNone(self.win.receiver)
        self.assertEqual(self.win.relay.text(), "Link iPhone")
        self.assertIn("Could not open listener", self.win.note)
        self.assertNotIn("watchref://", self.win.note)

        # 3. Stopping the session while LanChoiceDialog is open rejects it without binding.
        self.bind_error = None
        sockets_before = len(self.sockets)

        def stop_while_open():
            box = QApplication.activeModalWidget()
            if isinstance(box, LanChoiceDialog):
                self.win.stop()

        timer = QTimer(interval=0)
        timer.timeout.connect(stop_while_open)
        timer.start()
        self.win.relay.click()
        timer.stop()

        self.assertEqual(len(self.sockets), sockets_before)
        self.assertIsNone(self.win.receiver)
        self.assertIsNone(self.win.lan_choice_dialog)

        # 4. Stop while the Watch Reference link dialog is open wipes the pairing URI and closes listener.
        self._start_live_session()
        wiped = {}

        def stop_during_link_dialog():
            box = QApplication.activeModalWidget()
            if isinstance(box, LanChoiceDialog):
                box.open_button.click()
            elif isinstance(box, QMessageBox):
                wiped["before"] = box.informativeText()
                self.win.stop("Stopped during link dialog.")
                wiped["after"] = box.informativeText()

        timer = QTimer(interval=0)
        timer.timeout.connect(stop_during_link_dialog)
        timer.start()
        self.win.relay.click()
        timer.stop()

        self.assertTrue(wiped["before"].startswith("watchref://10.0.20.15:"))
        self.assertEqual(wiped["after"], "")
        self.assertIsNone(self.win.receiver)
        self.assertIsNone(self.win.link_dialog)
        self.assertTrue(self.sockets[-1].closed)
        self._assert_no_secrets_leaked(wiped["before"])


class SessionQualityUI(TestCase):
    """Offscreen Qt regressions for read-only SessionQualityTracker UI wiring."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        _SyntheticProcess.instances.clear()
        self.clock, self.wall = [1000.0], [1700000000.0]
        self.bridge_mock = Mock(side_effect=AssertionError("native.bridge must not run"))
        self.discover_mock = Mock(return_value=[("cam-1", "Synthetic USB Cam")])
        self.auth_mock = Mock(return_value=native.AUTH_NOT_DETERMINED)
        self.camera_mock = Mock(side_effect=AssertionError("native.Camera must not run"))
        self._patches = [
            patch.object(native, "bridge", self.bridge_mock),
            patch.object(native, "discover", self.discover_mock),
            patch.object(native, "auth_status", self.auth_mock),
            patch.object(native, "Camera", self.camera_mock),
            patch.object(app_mod, "QProcess", _SyntheticProcess),
            patch.object(app_mod.time, "monotonic", side_effect=lambda: self.clock[0]),
            patch.object(app_mod.time, "time", side_effect=lambda: self.wall[0] + self.clock[0]),
            patch.object(charts.time, "monotonic", side_effect=lambda: self.clock[0]),
        ]
        for p in self._patches:
            p.start()
        self.win = Dashboard()
        self.win.camera_status = CameraStatusController(
            env=make_host_environment(frozen=True)
        )
        self.win.show()
        self.app.processEvents()
        self.discover_mock.assert_not_called()
        self.auth_mock.assert_not_called()
        self.bridge_mock.assert_not_called()
        self.assertEqual(len(_SyntheticProcess.instances), 0)

    def tearDown(self):
        self.win.close()
        self.app.processEvents()
        for p in reversed(self._patches):
            p.stop()

    def _feed_frame(self, t, status, *, reading_id=0, bpm=None, window_end=None, late=0):
        self.clock[0] = max(self.clock[0], t + late)
        if status == "accepted" and bpm is None:
            bpm = 74.0
        if window_end is None and reading_id > 0:
            window_end = t
        meta = {
            "time": t,
            "w": 2,
            "h": 2,
            "result": {
                "window_start": (window_end - 20.0) if window_end is not None else None,
                "window_end": window_end,
                "bpm": bpm,
                "reading_id": reading_id,
                "status": status,
                "progress": 1.0 if status != "collecting" else 0.5,
                "trace": [0.2, 0.4, 0.6] if status == "accepted" else [],
                "bpm_axis": [60, 74, 90] if status == "accepted" else [],
                "scores": [0.1, 0.9, 0.2] if status == "accepted" else [],
                "rois": [[0, 0, 1, 1]],
            },
        }
        self.win.proc.feed(json.dumps(meta).encode() + b"\n" + bytes(2 * 2 * 3))

    def _render(self):
        self.app.processEvents()
        pixmap = self.win.grab()
        self.assertFalse(pixmap.isNull())
        return pixmap

    def test_timing_coverage_buckets_accuracy_separation_and_unknown_explicit(self):
        ui = self.win
        self.auth_mock.return_value = native.AUTH_NOT_DETERMINED
        ui.find()

        # Start at t=1000.0 with macOS permission prompt pending for 2.0 s.
        self.clock[0] = 1000.0
        ui.toggle()
        self.assertTrue(ui.camera_status.permission_pending)

        # Warmup: 1002.0 -> 1004.0 (2.0 s irregular steps).
        self._feed_frame(1002.0, "collecting", reading_id=0)
        self._feed_frame(1002.3, "collecting", reading_id=0)
        self._feed_frame(1002.7, "collecting", reading_id=0)
        self._feed_frame(1003.2, "collecting", reading_id=0)
        self._feed_frame(1003.5, "collecting", reading_id=0)

        # Fresh readings: 1004.0 -> 1005.5 (1.5 s across reading_id 1 and 2).
        self._feed_frame(1004.0, "accepted", reading_id=1, bpm=74.0)
        self._feed_frame(1004.4, "accepted", reading_id=1, bpm=74.0)
        self._feed_frame(1004.9, "accepted", reading_id=2, bpm=75.0)
        self._feed_frame(1005.2, "accepted", reading_id=2, bpm=75.0)

        # Capture loss: repeated_frame (0.3 s) + frozen (0.3 s) = 0.6 s.
        self._feed_frame(1005.5, "repeated_frame", reading_id=2)
        self._feed_frame(1005.8, "frozen", reading_id=2)

        # Known withheld: face (0.4 s) + weak_peak (0.4 s) = 0.8 s.
        self._feed_frame(1006.1, "face", reading_id=2)
        self._feed_frame(1006.5, "weak_peak", reading_id=3)

        # Unknown cause: unrecognized status (0.4 s) must surface explicitly, never echo raw token.
        self._feed_frame(1006.9, "mystery_vendor_flag", reading_id=4)

        # Clean Pause/Stop at 1007.3 preserves summary in memory without advancing further.
        self.clock[0] = 1007.3
        ui.stop()
        self.clock[0] = 1020.0  # Advancing clock while stopped must not change stopped totals.

        q = ui.quality_summary()
        self.assertAlmostEqual(q.active_seconds, 7.3, places=6)
        self.assertAlmostEqual(q.unavailable_seconds, 2.0, places=6)
        self.assertAlmostEqual(q.warmup_seconds, 2.0, places=6)
        self.assertAlmostEqual(q.fresh_reading_seconds, 1.5, places=6)
        self.assertAlmostEqual(q.camera_loss_seconds + q.lost_frame_seconds, 0.6, places=6)
        self.assertAlmostEqual(q.missed_detection_seconds, 0.4, places=6)
        self.assertAlmostEqual(q.quality_abstention_seconds, 0.8, places=6)
        self.assertAlmostEqual(q.quality_abstention_cause_seconds["weak_peak"], 0.4, places=6)
        self.assertAlmostEqual(q.quality_abstention_cause_seconds["unknown_abstention"], 0.4, places=6)

        parts, causes = charts.capture_time(q)
        self.assertEqual([name for name, _ in charts.PARTS],
                         ["Fresh", "Warm-up", "Withheld", "Lost", "Not ready", "Unknown"])
        for (name, _), seconds, expected in zip(charts.PARTS, parts, (1.5, 2.0, 0.8, 0.6, 2.0, 0.4)):
            self.assertAlmostEqual(seconds, expected, places=6, msg=name)
        self.assertEqual(causes, ["permission pending 0:02"])  # Nothing else lasted half a second.
        drawn = [text for text, _ in self._drawn()]
        for text in ("Fresh 0:02", "Warm-up 0:02", "Withheld 0:01", "Lost 0:01", "Not ready 0:02", "Unknown <0:01"):
            self.assertIn(text, drawn)

        # Privacy: no raw unknown token, BPM, device ID, or timestamp leaks into summary or UI view.
        leaked_surface = repr(q.to_dict()) + "\n" + repr((parts, causes))
        for canary in ("mystery_vendor_flag", "cam-1", "Synthetic USB Cam", "74.0", "1700000000"):
            self.assertNotIn(canary, leaked_surface)

        # Read-only guarantee: session windows and Watch stats remain untouched by coverage tracking.
        self.assertEqual(len(ui.session.windows), 4)  # ids 1, 2, 3, 4
        self.assertEqual(ui.session.usable, 2)
        self.assertEqual(ui.session.pair(1700001003.8, 72.0, "CSV"), "Paired")
        self.assertEqual(ui.session.stats(), (1, 2.0, 2.0))

        # Offscreen Qt paint succeeds cleanly at default and minimum window sizes.
        self._render()
        ui.resize(960, 644)
        self._render()

    def test_reset_hide_minimize_suspend_and_close_clear_quality_summary(self):
        ui = self.win
        self.auth_mock.return_value = native.AUTH_AUTHORIZED
        ui.find()

        def populate_active():
            self.clock[0] += 10.0
            t0 = self.clock[0]
            ui.toggle()
            self._feed_frame(t0, "collecting", reading_id=0)
            self._feed_frame(t0 + 0.4, "accepted", reading_id=1)
            self._feed_frame(t0 + 0.8, "accepted", reading_id=1)
            q = ui.quality_summary()
            self.assertGreater(q.active_seconds, 0.7)
            self.assertGreater(q.fresh_reading_seconds, 0.3)

        def assert_cleared():
            q = ui.quality_summary()
            self.assertEqual(q.active_seconds, 0.0)
            self.assertEqual(q.fresh_reading_seconds, 0.0)
            self.assertEqual(q.warmup_seconds, 0.0)
            self.assertEqual(q.camera_loss_seconds, 0.0)
            self.assertEqual(q.missed_detection_seconds, 0.0)
            self.assertEqual(q.lost_frame_seconds, 0.0)
            self.assertEqual(q.quality_abstention_seconds, 0.0)
            self.assertEqual(q.unavailable_seconds, 0.0)
            self.assertEqual(q.run_count, 0)
            self.assertEqual(q.frame_count, 0)
            self.assertEqual(q.unavailable_events, 0)
            self.assertEqual(q.unavailable_cause_counts, {})
            self.assertEqual(len(ui.session.windows), 0)

        # 1. Pause/Stop preserves summary in memory; Reset clears it completely.
        populate_active()
        ui.stop()
        self.assertGreater(ui.quality_summary().fresh_reading_seconds, 0.3)
        ui.reset()
        assert_cleared()

        # 2. Reset while permission is DENIED must still leave summary completely zeroed.
        self.auth_mock.return_value = native.AUTH_DENIED
        ui.find()
        assert_cleared()  # Being blocked before Start takes no capture time.
        ui.reset()
        assert_cleared()
        self.assertEqual(ui.status_headline(), "Permission denied")

        # Restore authorized state for hide / minimize / suspend / close checks.
        ui.apply_camera_event(PermissionEvent.SYSTEM_SETTINGS_ALLOWED)
        ui.apply_camera_event(PermissionEvent.APP_RELAUNCHED)
        ui.reset()

        # 3. hide() clears quality summary.
        populate_active()
        ui.hide()
        assert_cleared()
        ui.show()

        # 4. ApplicationHidden and ApplicationSuspended clear quality summary.
        for state in (Qt.ApplicationHidden, Qt.ApplicationSuspended):
            populate_active()
            ui.state_changed(state)
            assert_cleared()

        # 5. Minimize clears quality summary.
        populate_active()
        with patch.object(ui, "isMinimized", return_value=True):
            ui.changeEvent(QEvent(QEvent.WindowStateChange))
        assert_cleared()

        # 6. close() clears quality summary.
        populate_active()
        ui.close()
        assert_cleared()

    def _drawn(self):
        """Every text drawn, with the space it fills at 1080 x 724."""
        texts, real = [], charts.label

        def spy(p, x, y, text, size=14, color=charts.INK, bold=False, width=0):
            real(p, x, y, text, size, color, bold, width)
            metrics = p.fontMetrics()
            if width:
                text = metrics.elidedText(text, Qt.ElideRight, width)
            texts.append((text, QRectF(x, y - .72*size, metrics.horizontalAdvance(text), .92*size)))

        with patch.object(charts, "label", spy):
            self.win.grab()
        return texts

    def test_layout_bounds_no_widget_overlap_and_distinct_coverage_accuracy_labels(self):
        ui = self.win
        # Verify zero overlap between interactive widgets and Session/BPM coverage card.
        for width, height in ((charts.WIDTH, charts.HEIGHT), (960, 644)):
            ui.resize(width, height)
            self.app.processEvents()
            sx, sy = ui.width() / charts.WIDTH, ui.height() / charts.HEIGHT
            card = QRectF(506*sx, 424*sy, 550*sx, 215*sy).toRect()
            rects = [w.geometry() for w, _ in ui.items]
            for i, r1 in enumerate(rects):
                self.assertFalse(r1.intersects(card), f"Widget {i} overlaps Session/BPM card at {width}x{height}")
                for j in range(i + 1, len(rects)):
                    self.assertFalse(r1.intersects(rects[j]), f"Widgets {i} and {j} overlap at {width}x{height}")

        # The longest content: hours in all six parts, long causes, many pairs with large errors.
        ui.resize(charts.WIDTH, charts.HEIGHT)
        for i in range(1000):
            ui.session.append(result(i*20, 60, i), 0)
            ui.session.pair(i*20 - .5, 188.5, TYPED if i % 2 else "CSV")
        crowded = replace(
            ui.quality_summary(), active_seconds=43194.0, fresh_reading_seconds=7199.0, warmup_seconds=7199.0,
            camera_loss_seconds=7199.0, quality_abstention_seconds=14398.0, unavailable_seconds=7199.0,
            camera_loss_cause_seconds={"camera_permission_revoked": 7199.0},
            quality_abstention_cause_seconds={"spatial_correlation": 7199.0, "unknown_abstention": 7199.0},
            unavailable_cause_seconds={"permission_restricted": 7199.0})
        with patch.object(ui, "quality_summary", return_value=crowded):
            texts = [(text, area) for text, area in self._drawn() if area.left() > 506 and 424 < area.top() < 640]
        words = [text for text, _ in texts]
        for name, _ in charts.PARTS:
            self.assertIn(f"{name} 119:59", words)
        for i, (text, area) in enumerate(texts):
            self.assertTrue(QRectF(506, 424, 550, 215).contains(area), text)
            for other, space in texts[:i]:
                self.assertFalse(area.intersects(space), f"{text!r} runs into {other!r}")

        # Neither row may read as accuracy.
        self.assertIn("500 provisional pairs (not accuracy)", words)  # The other 500 were typed.
        self.assertIn("Capture coverage (not accuracy)", words)

    def _start(self, auth=native.AUTH_AUTHORIZED):
        """Refresh and press Start, as on a Mac with this camera permission."""
        self.auth_mock.return_value = auth
        self.win.camera_status = CameraStatusController(env=make_host_environment(frozen=True))
        self.win.find()
        self.win.toggle()
        return self.win.proc

    def _parts(self):
        """Seconds by the name on screen, checked against the dashboard's own timer."""
        ui = self.win
        parts, causes = charts.capture_time(ui.quality_summary())
        self.assertAlmostEqual(sum(parts), ui.elapsed + (self.clock[0] - ui.started if ui.proc else 0), places=6)
        return {name: round(seconds, 6) for (name, _), seconds in zip(charts.PARTS, parts)}, causes

    def test_lost_time_is_never_fresh_or_counted_twice(self):
        """Every way capture can end, in one session. The wall clock jumps by hours along the way."""
        ui, clock, wall = self.win, self.clock, self.wall

        def wait(seconds):
            clock[0] += seconds
            ui.tick()

        def jump(seconds):
            wall[0] += seconds

        def frame(after):
            self._feed_frame(clock[0] + after, "accepted", reading_id=2)

        def fail(code):
            clock[0] += .2
            ui.proc.feed(json.dumps(dict(error=read_error_message(code))).encode() + b"\n")

        def capture():
            """1.1 s of warm-up, then 0.9 s of readings. Half a second of frames goes missing within it."""
            start, proc = clock[0], self._start()
            before = self._parts()[0]
            for i in [*range(1, 14), 18, 19, 20]:
                self._feed_frame(start + i/10, "accepted" if i > 10 else "collecting", reading_id=int(i > 10))
            return proc, before

        def lost():
            q = ui.quality_summary()
            return {**q.camera_loss_cause_seconds, **q.lost_frame_cause_seconds}

        for cause, seconds, end in [
            ("camera_stalled", .6, lambda: wait(.6)),
            ("gap", .7, lambda: frame(.7)),
            ("clock_changed", .1, lambda: (jump(3600), wait(.1))),
            ("clock_changed", .1, lambda: (jump(-7200), frame(.1))),
            ("camera_disconnected", .2, lambda: fail(-1)),
            ("camera_time_jumped", .2, lambda: fail(-2)),
            ("capture_failed", .3, lambda: (wait(.3), ui.proc.finished.emit())),
        ]:
            with self.subTest(cause, wall=wall[0]):
                (_, before), named = capture(), lost().get(cause, 0)
                end()
                self.assertIsNone(ui.proc, ui.note)
                clock[0] += 40  # Off. This must not count.
                added = {name: round(total - before[name], 6) for name, total in self._parts()[0].items()}
                self.assertEqual(added, {"Fresh": .9, "Warm-up": 1.1, "Withheld": 0, "Lost": seconds, "Not ready": 0,
                                         "Unknown": 0})
                self.assertAlmostEqual(lost()[cause] - named, seconds)

        # A reset in the middle of a run. The old worker's last message arrives after it.
        proc, _ = capture()
        ui.reset()
        proc.feed(b'{"permission":"pending"}\n')
        self.assertEqual(set(self._parts()[0].values()), {0})
        capture()
        ui.stop()
        self.assertEqual(self._parts()[0], {"Fresh": .9, "Warm-up": 1.1, "Withheld": 0, "Lost": 0, "Not ready": 0, "Unknown": 0})

    def test_a_start_that_fails_is_not_ready_rather_than_lost(self):
        env = make_host_environment(frozen=True)
        errors = [(open_error_payload(code, env=env), cause) for code, cause in [
            (native.OPEN_UNAVAILABLE, "camera unavailable"), (native.AUTH_DENIED, "permission denied"),
            (native.AUTH_RESTRICTED, "permission restricted"), (native.AUTH_UNKNOWN, "permission unknown")]]
        errors.append((dict(error="Model unavailable. Check the local weights and config."), "model unavailable"))
        for error, cause in errors:
            with self.subTest(cause):
                self.win.reset()
                proc = self._start()
                self.clock[0] += 2
                proc.feed(json.dumps(error).encode() + b"\n")
                self.assertIsNone(self.win.proc)
                self.assertEqual(self._parts(), ({"Fresh": 0, "Warm-up": 0, "Withheld": 0, "Lost": 0, "Not ready": 2,
                                                  "Unknown": 0}, [f"{cause} 0:02"]))
        with self.subTest("macOS asks although the app expected access"):
            self.win.reset()
            proc = self._start()
            self.clock[0] += 1
            proc.feed(b'{"permission":"pending"}\n')
            self._feed_frame(self.clock[0] + 3, "collecting")
            parts, causes = self._parts()
            self.assertEqual((parts["Not ready"], parts["Warm-up"], causes), (4, 0, ["permission pending 0:04"]))
        for auth, cause in [(native.AUTH_AUTHORIZED, "startup timeout"), (native.AUTH_NOT_DETERMINED, "permission pending")]:
            with self.subTest(cause):
                self.win.reset()
                self._start(auth)
                self.clock[0] += 46
                self.win.tick()
                self.assertIsNone(self.win.proc)
                parts, causes = self._parts()
                self.assertEqual((parts["Not ready"], causes), (46, [f"{cause} 0:46"]))

    def test_random_sessions_match_the_timer_and_the_screen(self):
        """Fresh time against what the screen showed, and the total against the dashboard's own timer."""
        ui, clock = self.win, self.clock
        shown_states = ["accepted"]*6 + ["collecting", "stale", "frozen", "repeated_frame", "face", "weak_peak", "new_flag"]
        overlaps = 0
        for seed in range(40):
            rng, screen = random.Random(seed), 0.0
            ui.reset()
            for _ in range(4):
                clock[0] += rng.uniform(0, 30)
                proc = self._start(rng.choice([native.AUTH_NOT_DETERMINED, native.AUTH_AUTHORIZED]))
                screen *= ui.elapsed > 0  # A new session starts both from zero.
                clock[0] += rng.uniform(.6, 5)
                t = first = clock[0]
                if ui.camera_status.permission_pending:
                    proc.feed(b'{"permission":"pending"}\n')
                    t = first = clock[0] - rng.choice([0, rng.uniform(0, .5)])  # Handled after the frame was captured.
                    overlaps += t < clock[0]
                status, on, reading, made = "collecting", False, 0, 0.0
                for _ in range(rng.randint(5, 90)):
                    if t - first >= 1 and rng.random() < .2:  # Every run begins with warm-up.
                        status = rng.choice(shown_states)
                    if status == "accepted" and (not on or t - made >= 1):
                        reading, made = reading + 1, t  # The decoder renews a reading about once a second.
                    self._feed_frame(t, status, reading_id=reading, late=rng.choice([0, .02, .2]))
                    self.assertIsNotNone(ui.proc, ui.note)
                    on, since = ui.result.get("bpm") is not None, t
                    self._parts()
                    t += rng.choice([1/30, 1/30, 1/15, .3, .54])
                    if on:
                        screen += t - since
                if on:
                    screen -= t - since  # The next frame never came.
                clock[0] = max(clock[0], since)
                end = rng.choice(["pause", "stall", "jump", "crash", "hide"])
                if end == "pause":
                    screen += (clock[0] - since)*on
                    ui.stop()
                elif end == "stall":
                    clock[0] += .6
                    ui.tick()
                elif end == "jump":
                    self.wall[0] += rng.choice([-3600, 3600])
                    ui.tick()
                elif end == "crash":
                    proc.finished.emit()
                else:
                    ui.hide()
                    ui.show()
                    screen = 0.0
                self.assertIsNone(ui.proc, end)
                self.assertAlmostEqual(self._parts()[0]["Fresh"], screen, places=5, msg=(seed, end))
        self.assertGreater(overlaps, 20)

    def test_coverage_only_watches(self):
        """Replay one session with the tracker blinded. Nothing else on the dashboard may change."""
        class Blind(SessionQualityTracker):
            record_start = record_stop = record_permission_pending = record_decoder_result = lambda *_, **__: None

        ui, seen = self.win, []
        for tracker in (SessionQualityTracker(), Blind()):
            ui.reset()
            self.clock[0], self.wall[0] = 5000.0, 1700000000.0
            ui.quality, states = tracker, []
            profile = ui.profile = Mock(**{"observe.return_value": 73.5})

            def note():
                states.append(repr((ui.note, ui.result, ui.elapsed, ui.personal, ui.image is None, ui.status_headline(),
                                    ui.guidance(), ui.action.text(), vars(ui.session), ui.session.stats())))

            for run in range(3):
                proc = self._start(native.AUTH_NOT_DETERMINED if run == 1 else native.AUTH_AUTHORIZED)
                proc.feed(b'{"permission":"pending"}\n' if run == 1 else b"")
                note()
                start = self.clock[0]
                for i, status in enumerate(["collecting", "accepted", "accepted", "stale", "frozen", "collecting",
                                            "face", "accepted", "repeated_frame", "weak_peak", "new_flag", "accepted"]):
                    self._feed_frame(start + 1 + i/2, status, reading_id=i, late=.1)
                    if status == "accepted":
                        ui.pending.append((self.wall[0] + start + 1 + i/2 - .2, 70 + i, "Relay"))
                    ui.tick()
                    note()
                if run == 0:
                    ui.stop()
                elif run == 1:
                    self.wall[0] += 3600
                    ui.tick()
                else:
                    proc.feed(json.dumps(dict(error=read_error_message(-1))).encode() + b"\n")
                note()
                self.clock[0] += 60
            seen.append((states, profile.mock_calls))
            fresh = ui.quality_summary().fresh_reading_seconds
            self.assertEqual(fresh > 0, not isinstance(tracker, Blind))
        self.assertTrue(ui.session.pairs)
        self.assertEqual(*seen)
