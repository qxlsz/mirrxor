"""Offline synthetic tests for v2 camera status integration.

Run with standard-library Python 3.9+ from the repository root:
    python3 -m unittest mac_app.test_camera_status

Uses pure injected states and mocks only. Never accesses cameras, never
enumerates devices, and never triggers macOS permission prompts.
"""
from __future__ import annotations

import ast
from collections import deque
from contextlib import contextmanager
import importlib
import json
import os
from pathlib import Path
import sys
import threading
import time
import types
from unittest import TestCase, skipIf
from unittest.mock import Mock, patch

from mac_app import camera_status, native
from mac_app.camera_status import (
    BRIDGE_AUTH_AUTHORIZED,
    BRIDGE_AUTH_DENIED,
    BRIDGE_AUTH_NOT_DETERMINED,
    BRIDGE_AUTH_PENDING,
    BRIDGE_AUTH_RESTRICTED,
    BRIDGE_AUTH_UNKNOWN,
    BRIDGE_OPEN_UNAVAILABLE,
    BRIDGE_READ_DISCONTINUITY,
    BRIDGE_READ_INTERRUPTED,
    CameraStatusController,
    make_host_environment,
    open_error_payload,
    read_error_message,
    status_from_bridge_code,
)
from mac_app.preflight import (
    CameraDevice,
    CameraKind,
    HostEnvironment,
    PermissionEvent,
    PermissionState,
    PermissionStatus,
    Readiness,
    RunMode,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CAMERA_STATUS_PATH = REPO_ROOT / "mac_app" / "camera_status.py"
CAMERA_SWIFT_PATH = REPO_ROOT / "mac_app" / "Camera.swift"


class PurityAndSwiftContractTests(TestCase):
    def test_camera_status_imports_only_pure_stdlib_and_preflight(self) -> None:
        tree = ast.parse(CAMERA_STATUS_PATH.read_text(encoding="utf-8"))
        allowed_roots = {"__future__", "dataclasses", "typing", "preflight"}
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.add(node.module.split(".")[0])
        self.assertTrue(
            imported.issubset(allowed_roots),
            f"Unexpected imports in camera_status.py: {sorted(imported - allowed_roots)}",
        )

    def test_swift_bridge_distinguishes_denied_restricted_and_preserves_freeze_guard(self) -> None:
        swift = CAMERA_SWIFT_PATH.read_text(encoding="utf-8")
        # Distinct exported C-ABI symbols and authorization mappings.
        self.assertIn('@_cdecl("pulse_auth_status")', swift)
        self.assertIn('@_cdecl("pulse_devices")', swift)
        self.assertIn('@_cdecl("pulse_open")', swift)
        self.assertIn('@_cdecl("pulse_read")', swift)
        self.assertIn('@_cdecl("pulse_close")', swift)
        self.assertIn("case .denied:\n        return -2", swift)
        self.assertIn("case .restricted:\n        return -3", swift)
        self.assertIn("case .notDetermined:\n        return -4", swift)
        self.assertIn("@unknown default:\n        return -5", swift)
        # Video-only: never touch audio capture or file outputs.
        self.assertNotIn(".audio", swift)
        self.assertNotIn("AVCaptureMovieFileOutput", swift)
        # Freeze / timestamp discontinuity protection preserved.
        self.assertIn("var presentationTime: Double?", swift)
        self.assertIn("var discontinuity = false", swift)
        self.assertIn("pts <= previous || pts - previous > 0.55", swift)
        self.assertIn("if !pts.isFinite { discontinuity = true }", swift)
        self.assertIn("if camera.discontinuity {", swift)
        # Sleep/wake, interruption, disconnect, wall-clock drift, and stale callback guards.
        self.assertIn("AVCaptureSession.wasInterruptedNotification", swift)
        self.assertIn("AVCaptureSession.runtimeErrorNotification", swift)
        self.assertIn("AVCaptureDevice.wasDisconnectedNotification", swift)
        self.assertIn("isSuspended", swift)
        self.assertIn("var wallOffset: Double?", swift)
        self.assertIn("var generation: UInt64 = 0", swift)
        self.assertIn("activeOutput === output", swift)
        self.assertIn("return -3", swift)

    def test_native_constants_match_camera_status_codes(self) -> None:
        self.assertEqual(native.AUTH_NOT_DETERMINED, BRIDGE_AUTH_NOT_DETERMINED)
        self.assertEqual(native.AUTH_AUTHORIZED, BRIDGE_AUTH_AUTHORIZED)
        self.assertEqual(native.AUTH_DENIED, BRIDGE_AUTH_DENIED)
        self.assertEqual(native.AUTH_RESTRICTED, BRIDGE_AUTH_RESTRICTED)
        self.assertEqual(native.AUTH_PENDING, BRIDGE_AUTH_PENDING)
        self.assertEqual(native.AUTH_UNKNOWN, BRIDGE_AUTH_UNKNOWN)
        self.assertEqual(native.OPEN_UNAVAILABLE, BRIDGE_OPEN_UNAVAILABLE)
        self.assertEqual(native.READ_DISCONTINUITY, BRIDGE_READ_DISCONTINUITY)
        self.assertEqual(native.READ_INTERRUPTED, BRIDGE_READ_INTERRUPTED)

    def test_bridge_code_mapping_fails_closed(self) -> None:
        self.assertEqual(status_from_bridge_code(0), PermissionStatus.NOT_DETERMINED)
        self.assertEqual(status_from_bridge_code(-4), PermissionStatus.NOT_DETERMINED)
        self.assertEqual(status_from_bridge_code(1), PermissionStatus.AUTHORIZED)
        self.assertEqual(status_from_bridge_code(-2), PermissionStatus.DENIED)
        self.assertEqual(status_from_bridge_code(-3), PermissionStatus.RESTRICTED)
        self.assertEqual(status_from_bridge_code(-5), PermissionStatus.UNKNOWN)
        self.assertEqual(status_from_bridge_code(None), PermissionStatus.UNKNOWN)
        self.assertEqual(status_from_bridge_code(99), PermissionStatus.UNKNOWN)

    def test_native_auth_status_wrapper_handles_present_and_legacy_bridge(self) -> None:
        lib_with = types.SimpleNamespace(pulse_auth_status=lambda: native.AUTH_RESTRICTED)
        with patch.object(native, "bridge", return_value=lib_with):
            self.assertEqual(native.auth_status(), native.AUTH_RESTRICTED)
        lib_legacy = types.SimpleNamespace()
        with patch.object(native, "bridge", return_value=lib_legacy):
            self.assertIsNone(native.auth_status())


class CameraStatusControllerTransitionTests(TestCase):
    def test_first_run_pending_to_granted_and_stop(self) -> None:
        ctrl = CameraStatusController(env=make_host_environment(frozen=True))
        idle = ctrl.snapshot()
        self.assertEqual(idle.status_label, "Camera off")
        self.assertTrue(idle.can_start)
        self.assertFalse(idle.permission_pending)

        refreshed = ctrl.apply_refresh([("cam-1", "FaceTime HD")], auth_code=BRIDGE_AUTH_NOT_DETERMINED)
        self.assertTrue(refreshed.can_start)
        self.assertEqual(refreshed.permission_status, PermissionStatus.NOT_DETERMINED)

        allowed, pending = ctrl.begin_start("cam-1")
        self.assertTrue(allowed)
        self.assertTrue(pending.permission_pending)
        self.assertEqual(pending.status_label, "Permission pending")
        self.assertIn("macOS prompt", pending.guidance)
        self.assertIn("no microphone", pending.note.lower())
        self.assertEqual(ctrl.status_headline(live=True, result={}), "Permission pending")
        self.assertIn("Allow camera access for MirrXor", ctrl.guidance(live=True, result={}))

        live = ctrl.on_first_frame()
        self.assertFalse(live.permission_pending)
        self.assertIn("pairs stay provisional", live.note)
        self.assertEqual(live.permission_status, PermissionStatus.AUTHORIZED)
        self.assertEqual(ctrl.status_headline(live=True, result={}), "Starting")

        stopped = ctrl.on_stop()
        self.assertFalse(ctrl.permission.user_consented)
        self.assertEqual(stopped.permission_status, PermissionStatus.AUTHORIZED)
        self.assertTrue(stopped.can_start)

    def test_denied_versus_restricted_distinct_guidance_and_recovery(self) -> None:
        # Denied path: System Settings + quit & reopen -> relaunch_required -> APP_RELAUNCHED -> ready.
        ctrl = CameraStatusController(env=make_host_environment(frozen=True))
        ctrl.apply_refresh([("cam-1", "USB Cam")], auth_code=BRIDGE_AUTH_NOT_DETERMINED)
        allowed, _ = ctrl.begin_start("cam-1")
        self.assertTrue(allowed)

        denied = ctrl.on_open_error(BRIDGE_AUTH_DENIED)
        self.assertEqual(denied.permission_status, PermissionStatus.DENIED)
        self.assertEqual(denied.status_label, "Permission denied")
        self.assertFalse(denied.can_start)
        self.assertIn("System Settings", denied.note)
        self.assertIn("quit & reopen", denied.note)
        self.assertEqual(denied.finding_code, "permission_denied")

        # Cannot start while denied.
        allowed_while_denied, snap_denied = ctrl.begin_start("cam-1")
        self.assertFalse(allowed_while_denied)
        self.assertEqual(snap_denied.status_label, "Permission denied")

        # User enables in System Settings and clicks Refresh (syncs authorized while running).
        restart = ctrl.apply_refresh([("cam-1", "USB Cam")], auth_code=BRIDGE_AUTH_AUTHORIZED)
        self.assertEqual(restart.permission_status, PermissionStatus.AUTHORIZED)
        self.assertTrue(restart.relaunch_required)
        self.assertEqual(restart.status_label, "Restart required")
        self.assertIn("Quit and reopen MirrXor", restart.guidance)
        self.assertIn("Quit and reopen MirrXor", restart.note)
        self.assertFalse(restart.can_start)

        # Start remains blocked until relaunch completes.
        allowed_before_relaunch, _ = ctrl.begin_start("cam-1")
        self.assertFalse(allowed_before_relaunch)

        # Relaunch clears relaunch_required and resets consent.
        res, relaunched = ctrl.apply_event(PermissionEvent.APP_RELAUNCHED)
        self.assertTrue(res.accepted)
        self.assertFalse(relaunched.relaunch_required)
        self.assertFalse(ctrl.permission.user_consented)
        self.assertTrue(relaunched.can_start)

        allowed_after_relaunch, ready_snap = ctrl.begin_start("cam-1")
        self.assertTrue(allowed_after_relaunch)
        self.assertFalse(ready_snap.permission_pending)
        self.assertEqual(ready_snap.permission_status, PermissionStatus.AUTHORIZED)

        # Restricted path: policy-blocked, distinct from denied, rejects System Settings toggle.
        ctrl_r = CameraStatusController(env=make_host_environment(frozen=True))
        ctrl_r.apply_refresh([("cam-1", "USB Cam")], auth_code=BRIDGE_AUTH_NOT_DETERMINED)
        ctrl_r.begin_start("cam-1")
        restricted = ctrl_r.on_open_error(BRIDGE_AUTH_RESTRICTED)
        self.assertEqual(restricted.permission_status, PermissionStatus.RESTRICTED)
        self.assertEqual(restricted.status_label, "Camera restricted")
        self.assertEqual(restricted.readiness, Readiness.BLOCKED)
        self.assertFalse(restricted.can_start)
        self.assertIn("Screen Time", restricted.note)
        self.assertIn("MDM", restricted.note)
        self.assertNotIn("System Settings → Camera", restricted.note)
        self.assertEqual(restricted.finding_code, "permission_restricted")

        toggle_res, still_restricted = ctrl_r.apply_event(PermissionEvent.SYSTEM_SETTINGS_ALLOWED)
        self.assertFalse(toggle_res.accepted)
        self.assertEqual(still_restricted.permission_status, PermissionStatus.RESTRICTED)
        allowed_r, _ = ctrl_r.begin_start("cam-1")
        self.assertFalse(allowed_r)

        # Refresh syncing not_determined after administrator lifts restriction recovers cleanly.
        recovered = ctrl_r.apply_refresh([("cam-1", "USB Cam")], auth_code=BRIDGE_AUTH_NOT_DETERMINED)
        self.assertEqual(recovered.permission_status, PermissionStatus.NOT_DETERMINED)
        self.assertTrue(recovered.can_start)

    def test_pending_timeout_open_retry_unknown_and_source_run_host_name(self) -> None:
        source_env = make_host_environment(frozen=False, host_app_name="Terminal")
        ctrl = CameraStatusController(env=source_env)
        ctrl.apply_refresh([("cam-1", "Built-in")], auth_code=BRIDGE_AUTH_NOT_DETERMINED)
        allowed, pending = ctrl.begin_start("cam-1")
        self.assertTrue(allowed)
        self.assertTrue(pending.permission_pending)
        self.assertIn("Terminal", pending.guidance)

        # Timeout while prompt is pending gives permission-pending guidance.
        timed_out = ctrl.on_timeout()
        self.assertFalse(timed_out.permission_pending)
        self.assertIn("Permission still pending", timed_out.note)
        self.assertIn("Terminal", timed_out.note)
        self.assertIn("restart", timed_out.note.lower())

        # Open error -4 (still notDetermined) keeps status not_determined with retry copy.
        ctrl.begin_start("cam-1")
        retry = ctrl.on_open_error(BRIDGE_AUTH_PENDING)
        self.assertEqual(retry.permission_status, PermissionStatus.NOT_DETERMINED)
        self.assertIn("Permission still pending", retry.note)
        self.assertTrue(retry.can_start)

        # Unknown status (-5) fails closed.
        unknown = ctrl.on_open_error(BRIDGE_AUTH_UNKNOWN)
        self.assertEqual(unknown.permission_status, PermissionStatus.UNKNOWN)
        self.assertEqual(unknown.status_label, "Permission unknown")
        self.assertFalse(unknown.can_start)

        # Normal timeout after authorization keeps original timeout copy.
        ctrl_auth = CameraStatusController(
            env=source_env,
            permission=PermissionState(status=PermissionStatus.AUTHORIZED),
        )
        ctrl_auth.apply_refresh([("cam-1", "Built-in")])
        ctrl_auth.begin_start("cam-1")
        self.assertEqual(ctrl_auth.on_timeout().note, "Camera timed out. Reconnect and refresh.")

    def test_compatibility_blockers_prevent_prompting_and_start(self) -> None:
        rosetta_env = HostEnvironment(arch="x86_64", rosetta_translated=True, macos_version="15.1")
        ctrl = CameraStatusController(env=rosetta_env)
        ctrl.apply_refresh([("cam-1", "Built-in")], auth_code=BRIDGE_AUTH_NOT_DETERMINED)
        allowed, snap = ctrl.begin_start("cam-1")
        self.assertFalse(allowed)
        self.assertFalse(snap.should_prompt)
        self.assertEqual(snap.status_label, "Compatibility blocked")
        self.assertEqual(snap.finding_code, "rosetta_translation")

        bridge_ctrl = CameraStatusController(env=make_host_environment(frozen=True))
        missing = bridge_ctrl.apply_bridge_missing()
        self.assertFalse(missing.can_start)
        self.assertEqual(missing.status_label, "Bridge missing")
        self.assertIn("Camera bridge missing", missing.note)

    def test_freeze_protection_guidance_and_read_errors_preserved(self) -> None:
        ctrl = CameraStatusController(
            env=make_host_environment(frozen=True),
            permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
            cameras=(CameraDevice("cam-1", "USB Cam", CameraKind.USB),),
            selected_camera_id="cam-1",
        )
        self.assertEqual(ctrl.status_headline(live=True, result={"status": "frozen"}), "frozen")
        self.assertEqual(
            ctrl.guidance(live=True, result={"status": "frozen"}),
            "Waiting for fresh frames. Check the camera.",
        )
        self.assertEqual(
            ctrl.guidance(live=True, result={"status": "repeated_frame"}),
            "Waiting for fresh frames. Check the camera.",
        )
        self.assertEqual(
            ctrl.guidance(live=True, result={"status": "stale"}),
            "Waiting for fresh frames. Check the camera.",
        )
        self.assertEqual(
            ctrl.guidance(live=True, result={"status": "gap"}),
            "Check camera connection and frame rate.",
        )
        self.assertEqual(
            ctrl.guidance(live=True, result={"status": "multiple_faces"}),
            "Pause until you are alone.",
        )
        self.assertEqual(
            ctrl.guidance(live=True, result={"status": "accepted"}, window_text="Window  12:00:00 – 12:00:20"),
            "Window  12:00:00 – 12:00:20",
        )
        self.assertEqual(
            read_error_message(BRIDGE_READ_DISCONTINUITY),
            "Camera time jumped. Restart for a fresh window.",
        )
        self.assertEqual(
            read_error_message(BRIDGE_READ_INTERRUPTED),
            "Camera interrupted or Mac woke from sleep. Restart for a fresh window.",
        )
        self.assertEqual(
            read_error_message(-1),
            "Camera disconnected. Reconnect and start again.",
        )


@contextmanager
def _capture_module():
    """Import mac_app.capture with lightweight stubs when cv2/macpulse/numpy are absent."""
    injected: dict[str, types.ModuleType] = {}
    if "cv2" not in sys.modules:
        try:
            importlib.import_module("cv2")
        except ImportError:
            cv2_stub = types.ModuleType("cv2")
            cv2_stub.INTER_AREA = 3
            cv2_stub.resize = lambda frame, *a, **kw: frame
            sys.modules["cv2"] = injected["cv2"] = cv2_stub
    if "macpulse.decoder" not in sys.modules:
        try:
            importlib.import_module("macpulse.decoder")
        except ImportError:
            pkg = sys.modules.get("macpulse") or types.ModuleType("macpulse")
            dec = types.ModuleType("macpulse.decoder")
            dec.PulseDecoder = Mock
            pkg.decoder = dec
            if "macpulse" not in sys.modules:
                sys.modules["macpulse"] = injected["macpulse"] = pkg
            sys.modules["macpulse.decoder"] = injected["macpulse.decoder"] = dec
    if "numpy" not in sys.modules:
        try:
            importlib.import_module("numpy")
        except ImportError:
            # Only the repeat guard uses numpy, and these tests never deliver a frame.
            sys.modules["numpy"] = injected["numpy"] = types.ModuleType("numpy")
    try:
        mod = importlib.import_module("mac_app.capture")
        yield mod
    finally:
        for name in list(injected):
            sys.modules.pop(name, None)
        if injected:
            sys.modules.pop("mac_app.capture", None)


class CaptureWorkerBridgeTests(TestCase):
    def test_open_error_codes_distinguish_denied_restricted_pending_unknown(self) -> None:
        env = make_host_environment(frozen=True)
        with _capture_module() as capture:
            for code, expected_status, snippet in [
                (BRIDGE_AUTH_DENIED, "denied", "System Settings"),
                (BRIDGE_AUTH_RESTRICTED, "restricted", "MDM"),
                (BRIDGE_AUTH_PENDING, "not_determined", "still pending"),
                (BRIDGE_AUTH_UNKNOWN, "unknown", "unrecognized"),
                (BRIDGE_OPEN_UNAVAILABLE, None, "unavailable"),
            ]:
                cap, decoder = Mock(code=code), Mock()
                with patch.object(capture, "send") as send:
                    capture.run("fixture", threading.Event(), lambda c=cap: c, lambda _: decoder, env=env)
                payload = send.call_args.args[0]
                self.assertIn(snippet, payload["error"])
                self.assertEqual(payload["camera_code"], code)
                self.assertEqual(payload.get("permission_status"), expected_status)
                cap.release.assert_called_once()
                decoder.reset.assert_called_once()

    def test_read_discontinuity_and_disconnect_messages_preserved(self) -> None:
        with _capture_module() as capture:
            for final_code, expected in [
                (BRIDGE_READ_DISCONTINUITY, "Camera time jumped"),
                (BRIDGE_READ_INTERRUPTED, "woke from sleep"),
                (-1, "Camera disconnected"),
            ]:
                cap = Mock(code=1)

                def _read(c=cap, fc=final_code):
                    c.code = fc
                    return False, None

                cap.read.side_effect = _read
                decoder = Mock()
                with patch.object(capture, "send") as send:
                    capture.run("fixture", threading.Event(), lambda c=cap: c, lambda _: decoder)
                payload = send.call_args.args[0]
                self.assertIn(expected, payload["error"])
                self.assertNotIn("camera_code", payload)
                cap.release.assert_called_once()
                decoder.reset.assert_called_once()


class _FakeSignal:
    def __init__(self) -> None:
        self._callbacks: list = []

    def connect(self, fn) -> None:
        self._callbacks.append(fn)

    def emit(self, *args) -> None:
        for fn in list(self._callbacks):
            fn(*args)


class _FakeWidget:
    def __init__(self, *args, **kwargs) -> None:
        self.enabled = True
        self.text_value = args[0] if args and isinstance(args[0], str) else ""
        self.obj_name = ""
        self.updated = 0
        self.clicked = _FakeSignal()
        self.textEdited = _FakeSignal()
        self.returnPressed = _FakeSignal()
        self.currentIndexChanged = _FakeSignal()
        self._items: list[tuple[str, object]] = []
        self._index = -1

    def setWindowTitle(self, *_a) -> None:
        pass

    def setMinimumSize(self, *_a) -> None:
        pass

    def resize(self, *_a) -> None:
        pass

    def setStyleSheet(self, *_a) -> None:
        pass

    def setGeometry(self, *_a) -> None:
        pass

    def setEnabled(self, value: bool) -> None:
        self.enabled = bool(value)

    def isEnabled(self) -> bool:
        return self.enabled

    def setText(self, text: str) -> None:
        self.text_value = text

    def text(self) -> str:
        return self.text_value

    def setObjectName(self, name: str) -> None:
        self.obj_name = name

    def style(self):
        return types.SimpleNamespace(polish=lambda *_a: None)

    def update(self) -> None:
        self.updated += 1

    def addItem(self, label: str, data=None) -> None:
        self._items.append((label, data))
        if self._index < 0:
            self._index = 0
            self.currentIndexChanged.emit(0)

    def clear(self) -> None:
        self._items.clear()
        self._index = -1
        self.text_value = ""

    def count(self) -> int:
        return len(self._items)

    def currentData(self):
        if 0 <= self._index < len(self._items):
            return self._items[self._index][1]
        return None

    def setMaxLength(self, *_a) -> None:
        pass

    def setPlaceholderText(self, *_a) -> None:
        pass

    def setToolTip(self, *_a) -> None:
        pass

    def isMinimized(self) -> bool:
        return False


class _FakeProcess:
    instances: list["_FakeProcess"] = []

    def __init__(self, *_a) -> None:
        self.readyReadStandardOutput = _FakeSignal()
        self.finished = _FakeSignal()
        self.errorOccurred = _FakeSignal()
        self.started_args = None
        self.written: list[bytes] = []
        self._buf = bytearray()
        self.closed = False
        _FakeProcess.instances.append(self)

    def start(self, exe, args) -> None:
        self.started_args = (exe, list(args))

    def write(self, data: bytes) -> None:
        self.written.append(data)

    def feed(self, data: bytes) -> None:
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

    def closeWriteChannel(self) -> None:
        self.closed = True

    def waitForFinished(self, _ms: int) -> bool:
        return True

    def kill(self) -> None:
        pass

    def deleteLater(self) -> None:
        pass


class _FakeImage:
    Format_BGR888 = 1

    def __init__(self, *_a) -> None:
        pass

    def copy(self):
        return self


class _FakeTimer:
    def __init__(self, *_a, **_kw) -> None:
        self.timeout = _FakeSignal()

    def start(self) -> None:
        pass

    @staticmethod
    def singleShot(_ms, fn) -> None:
        fn()


@contextmanager
def _dashboard_module():
    """Import mac_app.app using Qt stubs when PySide6 is not installed."""
    _FakeProcess.instances.clear()
    injected: list[str] = []
    fake_app = types.SimpleNamespace(applicationStateChanged=_FakeSignal())
    if "PySide6" in sys.modules:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
    else:
        pyside = types.ModuleType("PySide6")
        qtcore = types.ModuleType("PySide6.QtCore")
        qtcore.QEvent = types.SimpleNamespace(WindowStateChange=1)
        qtcore.QProcess = _FakeProcess
        qtcore.QTimer = _FakeTimer
        qtcore.QPointF = lambda *a: a
        qtcore.QRectF = lambda *a: a
        qtcore.Qt = types.SimpleNamespace(
            ApplicationHidden=1,
            ApplicationSuspended=2,
            NoPen=0,
            NoBrush=0,
            DashLine=1,
            ElideRight=1,
            TextSelectableByMouse=1,
        )
        qtgui = types.ModuleType("PySide6.QtGui")
        qtgui.QImage = _FakeImage
        qtgui.QColor = lambda *a: a
        qtgui.QFont = lambda *a: types.SimpleNamespace(
            setPixelSize=lambda *_: None, setWeight=lambda *_: None, DemiBold=1, Normal=0
        )
        qtgui.QPainter = object
        qtgui.QPainterPath = object
        qtgui.QPen = lambda *a: a
        qtwidgets = types.ModuleType("PySide6.QtWidgets")
        qtwidgets.QApplication = types.SimpleNamespace(instance=lambda: fake_app)
        qtwidgets.QComboBox = _FakeWidget
        qtwidgets.QFileDialog = types.SimpleNamespace(getOpenFileName=lambda *a: ("", ""), getSaveFileName=lambda *a: ("", ""))
        qtwidgets.QLineEdit = _FakeWidget
        qtwidgets.QMessageBox = types.SimpleNamespace(Yes=1, No=0, question=lambda *a: 0)
        qtwidgets.QPushButton = _FakeWidget
        qtwidgets.QWidget = _FakeWidget

        for name, mod in [
            ("PySide6", pyside),
            ("PySide6.QtCore", qtcore),
            ("PySide6.QtGui", qtgui),
            ("PySide6.QtWidgets", qtwidgets),
        ]:
            sys.modules[name] = mod
            injected.append(name)
        for mod_name in ("mac_app.charts", "mac_app.app"):
            sys.modules.pop(mod_name, None)
    try:
        mod = importlib.import_module("mac_app.app")
        yield mod
    finally:
        if injected:
            for mod_name in ("mac_app.app", "mac_app.charts"):
                sys.modules.pop(mod_name, None)
            for name in injected:
                sys.modules.pop(name, None)


@skipIf(sys.version_info < (3, 10), "mac_app.session uses Python 3.10+ type union syntax")
class DashboardSyntheticUxTests(TestCase):
    def test_dashboard_pending_denied_restart_restricted_and_freeze(self) -> None:
        with _dashboard_module() as app_mod:
            with patch.object(app_mod.native, "bridge", side_effect=AssertionError("bridge called during init")), \
                 patch.object(app_mod.native, "discover", side_effect=AssertionError("discover called during init")), \
                 patch.object(app_mod.native, "auth_status", side_effect=AssertionError("auth_status called during init")):
                win = app_mod.Dashboard()
            try:
                # Force bundled host env for deterministic MirrXor naming.
                win.camera_status = CameraStatusController(env=make_host_environment(frozen=True))

                # 1. Refresh discovers a camera with not_determined auth status (no prompt).
                with patch.object(app_mod.native, "discover", return_value=[("cam-1", "USB Cam")]), \
                     patch.object(app_mod.native, "auth_status", return_value=BRIDGE_AUTH_NOT_DETERMINED):
                    win.find()
                self.assertEqual(win.status_headline(), "Camera off")
                self.assertTrue(win.action.isEnabled())

                # 2. Start enters permission_pending and launches --capture.
                with patch.object(app_mod, "QProcess", _FakeProcess):
                    _FakeProcess.instances.clear()
                    win.toggle()
                self.assertIsNotNone(win.proc)
                self.assertTrue(win.camera_status.permission_pending)
                self.assertEqual(win.status_headline(), "Permission pending")
                self.assertIn("macOS prompt", win.guidance())

                # 3. Worker sends denied (-2) open error -> stops capture, shows Settings + restart copy.
                payload = open_error_payload(BRIDGE_AUTH_DENIED, env=make_host_environment(frozen=True))
                win.proc.feed(json.dumps(payload).encode() + b"\n")
                self.assertIsNone(win.proc)
                self.assertEqual(win.status_headline(), "Permission denied")
                self.assertFalse(win.action.isEnabled())
                self.assertIn("System Settings", win.note)
                self.assertIn("quit & reopen", win.note)

                # 4. Toggle while denied does NOT launch a capture process.
                with patch.object(app_mod, "QProcess", _FakeProcess):
                    count_before = len(_FakeProcess.instances)
                    win.toggle()
                    self.assertIsNone(win.proc)
                    self.assertEqual(len(_FakeProcess.instances), count_before)

                # 5. Refresh after Settings toggle syncs authorized -> Restart required!
                with patch.object(app_mod.native, "discover", return_value=[("cam-1", "USB Cam")]), \
                     patch.object(app_mod.native, "auth_status", return_value=BRIDGE_AUTH_AUTHORIZED):
                    win.find()
                self.assertEqual(win.status_headline(), "Restart required")
                self.assertIn("Quit and reopen MirrXor", win.guidance())
                self.assertFalse(win.action.isEnabled())

                # 6. Injected APP_RELAUNCHED clears relaunch_required -> Start succeeds.
                win.apply_camera_event(PermissionEvent.APP_RELAUNCHED)
                self.assertTrue(win.action.isEnabled())
                with patch.object(app_mod, "QProcess", _FakeProcess):
                    win.toggle()
                self.assertIsNotNone(win.proc)
                self.assertFalse(win.camera_status.permission_pending)

                # 7. Freeze frame invalidation still drops image/personal and preserves frozen guidance.
                now = time.monotonic()
                win.offset = time.time() - now
                win.last_frame = now
                frozen_meta = {
                    "time": now,
                    "w": 1,
                    "h": 1,
                    "result": {
                        "window_start": now - 20,
                        "window_end": now,
                        "bpm": None,
                        "reading_id": 1,
                        "status": "frozen",
                        "rois": [],
                    },
                }
                win.accept(frozen_meta, bytes(3))
                self.assertIsNone(win.image)
                self.assertEqual(win.status_headline(), "frozen")
                self.assertEqual(win.guidance(), "Waiting for fresh frames. Check the camera.")
                self.assertEqual(len(win.session.windows), 0)

                # 8. Read-loop discontinuity error stops capture without falsely marking denied.
                win.proc.feed(json.dumps({"error": "Camera time jumped. Restart for a fresh window."}).encode() + b"\n")
                self.assertIsNone(win.proc)
                self.assertIn("Camera time jumped", win.note)
                self.assertEqual(win.camera_status.permission.status, PermissionStatus.AUTHORIZED)
                self.assertTrue(win.action.isEnabled())

                # 9. Restricted (-3) blocks start with distinct policy guidance.
                with patch.object(app_mod.native, "discover", return_value=[("cam-1", "USB Cam")]), \
                     patch.object(app_mod.native, "auth_status", return_value=BRIDGE_AUTH_RESTRICTED):
                    win.find()
                self.assertEqual(win.status_headline(), "Camera restricted")
                self.assertIn("Screen Time", win.guidance())
                self.assertFalse(win.action.isEnabled())

                # 10. Permission-pending timeout produces distinct prompt-timeout note.
                win.apply_camera_event(
                    PermissionEvent.RESTRICTION_REMOVED,
                    synced_status=PermissionStatus.NOT_DETERMINED,
                )
                with patch.object(app_mod, "QProcess", _FakeProcess):
                    win.toggle()
                self.assertTrue(win.camera_status.permission_pending)
                win.started = time.monotonic() - 46
                win.last_frame = None
                win.tick()
                self.assertIsNone(win.proc)
                self.assertIn("Permission still pending", win.note)

                # 11. Worker {"permission": "pending"} signal updates live UX, and first frame grants.
                with patch.object(app_mod, "QProcess", _FakeProcess):
                    win.toggle()
                win.camera_status.permission_pending = False
                win.proc.feed(json.dumps({"permission": "pending"}).encode() + b"\n")
                self.assertTrue(win.camera_status.permission_pending)
                self.assertEqual(win.status_headline(), "Permission pending")
                now = time.monotonic()
                win.offset = time.time() - now
                ok_meta = {
                    "time": now,
                    "w": 1,
                    "h": 1,
                    "result": {
                        "window_start": now - 20,
                        "window_end": now,
                        "bpm": 72,
                        "reading_id": 1,
                        "status": "accepted",
                        "rois": [],
                    },
                }
                win.accept(ok_meta, bytes(3))
                self.assertFalse(win.camera_status.permission_pending)
                self.assertEqual(win.camera_status.permission.status, PermissionStatus.AUTHORIZED)
                self.assertEqual(len(win.session.windows), 1)
                win.stop()

                # 12. Reset preserves denied/restart OS status while clearing session consent.
                win.apply_camera_event(PermissionEvent.SYSTEM_SETTINGS_REVOKED)
                self.assertEqual(win.status_headline(), "Permission denied")
                win.reset()
                self.assertEqual(win.status_headline(), "Permission denied")
                self.assertFalse(win.action.isEnabled())
                self.assertIn("System Settings", win.note)
            finally:
                if hasattr(win, "close"):
                    win.close()


if __name__ == "__main__":
    import unittest

    unittest.main()
