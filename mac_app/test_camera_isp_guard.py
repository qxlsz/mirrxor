"""Offline tests for CameraISPGuard integration in mac_app.

Covers pure-stdlib bridge evaluation, quiet Portrait/Studio Light hints,
Swift<->Python JSON contract parity, compiled Camera.swift + CameraISPGuard.swift
lifecycle (Center Stage disable/restore, CFR lock/fallback/restore, auto-VFR
safety, mid-session Video Effects changes), and Dashboard rendering without
touching any physical camera or network.
"""
from __future__ import annotations

import ast
import ctypes as c
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import Mock, patch

from . import native
from .isp_guard_bridge import (
    SUPPORTED_SCHEMA_VERSION,
    VIDEO_EFFECTS_UI_ACTION,
    evaluate_isp_guard_event,
    quiet_effects_hint,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
MAC_APP = REPO_ROOT / "mac_app"
ISP_BRIDGE_PATH = MAC_APP / "isp_guard_bridge.py"
ISP_SWIFT_PATH = MAC_APP / "CameraISPGuard.swift"
CAMERA_SWIFT_PATH = MAC_APP / "Camera.swift"

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import numpy as np
    from PySide6.QtWidgets import QApplication
    HAS_GUI_DEPS = True
except ImportError:
    HAS_GUI_DEPS = False


def _sample_event(**overrides):
    base = {
        "schema_version": SUPPORTED_SCHEMA_VERSION,
        "device_id": "builtin-facetime-hd",
        "device_name": "MacBook Pro Camera",
        "device_class": "built_in",
        "severity": "ok",
        "active_distorting_effects": [],
        "should_prompt_video_effects_ui": False,
        "system_ui_action": None,
        "user_guidance": "Camera hygiene ready.",
        "info_plist_hint": None,
        "effects": {
            "center_stage_control_mode": "app",
            "center_stage_enabled": False,
            "center_stage_active": False,
            "center_stage_disabled_programmatically": True,
            "studio_light_enabled": False,
            "studio_light_active": False,
            "portrait_effect_enabled": False,
            "portrait_effect_active": False,
            "background_replacement_enabled": False,
            "background_replacement_active": False,
            "reaction_effects_enabled": False,
            "reaction_effect_gestures_enabled": False,
            "reaction_effects_in_progress_count": 0,
        },
        "cfr": {
            "requested_fps": 30.0,
            "applied_fps": 30.0,
            "strategy": "min_max_frame_duration",
            "auto_video_frame_rate_cleared": True,
            "is_locked": True,
            "reason": "Locked activeVideoMin/MaxFrameDuration at 30 fps.",
        },
        "uvc_contract": {
            "device_class": "built_in",
            "model_id": "AppleH13CamIn",
            "vendor_id_hex": None,
            "product_id_hex": None,
            "known_profile_name": None,
            "uvc_control_eligible": False,
            "hardware_awb_lock_guaranteed": False,
            "downstream_awb_step_guard_required": True,
            "requires_non_exclusive_iokit_control": False,
            "app_sandbox_compatible": True,
            "restore_auto_on_close": False,
            "settle_warmup_ms": 1500,
            "mains_frequency_hz": 60,
            "lock_sequence": [],
            "reason": "Built-in camera is non-UVC.",
        },
        "avfoundation_lock": {
            "wb_lock_supported": False,
            "wb_lock_applied": False,
            "ae_lock_supported": False,
            "ae_lock_applied": False,
            "is_adjusting_white_balance": False,
            "is_adjusting_exposure": False,
            "deferred_until_settled": False,
            "downstream_awb_step_guard_required": True,
        },
    }
    base.update(overrides)
    return base


class PurityAndPackagingContractTests(unittest.TestCase):
    def test_isp_guard_bridge_imports_pure_stdlib_only(self):
        tree = ast.parse(ISP_BRIDGE_PATH.read_text(encoding="utf-8"))
        allowed = {"__future__", "dataclasses", "json", "typing"}
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertTrue(
            imported.issubset(allowed),
            f"Unexpected imports in isp_guard_bridge.py: {sorted(imported - allowed)}",
        )

    def test_swift_guard_uses_no_ios_only_or_audio_apis(self):
        swift = ISP_SWIFT_PATH.read_text(encoding="utf-8")
        forbidden = (
            "setExposureModeCustom",
            "setWhiteBalanceModeLocked",
            "deviceWhiteBalanceGains",
            "exposureTargetBias",
            "automaticallyAdjustsVideoHDREnabled",
            "automaticallyEnablesLowLightBoostWhenAvailable",
            "AVCaptureMovieFileOutput",
            ".audio",
        )
        for token in forbidden:
            self.assertNotIn(token, swift, f"Forbidden token {token!r} in CameraISPGuard.swift")
        camera_swift = CAMERA_SWIFT_PATH.read_text(encoding="utf-8")
        self.assertIn('@_cdecl("pulse_isp_status")', camera_swift)
        self.assertIn("ispGuard.applySessionGuards", camera_swift)
        self.assertIn("ispGuard.restoreOnTeardown()", camera_swift)
        # X15: Center Stage & CFR restore must run before session.stopRunning() in teardown().
        teardown_body = camera_swift.split("func teardown()", 1)[1].split("func start(", 1)[0]
        self.assertLess(
            teardown_body.index("ispGuard.restoreOnTeardown()"),
            teardown_body.index("session.stopRunning()"),
        )
        # X16: evaluateStatus() must compare live durations against appliedDuration, not merely .isValid.
        self.assertIn("private var appliedDuration = CMTime.invalid", swift)
        self.assertIn("CMTimeCompare(device.activeVideoMinFrameDuration, appliedDuration) == 0", swift)
        self.assertIn("CMTimeCompare(device.activeVideoMaxFrameDuration, appliedDuration) == 0", swift)

    def test_specs_and_build_scripts_wire_isp_guard_and_preserve_041(self):
        for spec_name in ("Public.spec", "Pulse.spec"):
            text = (MAC_APP / spec_name).read_text(encoding="utf-8")
            self.assertIn('"NSCameraReactionEffectGesturesEnabledDefault": False', text)
        public_spec = (MAC_APP / "Public.spec").read_text(encoding="utf-8")
        self.assertIn('"CFBundleShortVersionString": "0.4.1"', public_spec)
        self.assertIn('"CFBundleVersion": "0.4.1"', public_spec)
        for script_name in ("Build.command", "Build-Public-DMG.command"):
            text = (MAC_APP / script_name).read_text(encoding="utf-8")
            self.assertIn("mac_app/Camera.swift mac_app/CameraISPGuard.swift", text)


class ISPGuardBridgeUnitTests(unittest.TestCase):
    def test_nominal_builtin_is_quiet_and_keeps_awb_guard_active(self):
        state = evaluate_isp_guard_event(_sample_event())
        self.assertTrue(state.valid)
        self.assertTrue(state.center_stage_disabled)
        self.assertTrue(state.cfr_locked)
        self.assertEqual(state.cfr_applied_fps, 30.0)
        self.assertFalse(state.hardware_awb_lock_claimed)
        self.assertTrue(state.downstream_awb_step_guard_required)
        self.assertIsNone(quiet_effects_hint(state))

    def test_quiet_hint_surfaces_only_for_portrait_or_studio_light(self):
        studio = evaluate_isp_guard_event(_sample_event(
            severity="degraded",
            active_distorting_effects=["studio_light"],
            should_prompt_video_effects_ui=True,
            system_ui_action=VIDEO_EFFECTS_UI_ACTION,
        ))
        studio_hint = quiet_effects_hint(studio)
        self.assertIsNotNone(studio_hint)
        self.assertIn("Studio Light", studio_hint)
        self.assertIn("Video Effects", studio_hint)

        portrait = evaluate_isp_guard_event(_sample_event(
            severity="degraded",
            active_distorting_effects=["portrait_effect"],
            should_prompt_video_effects_ui=True,
            system_ui_action=VIDEO_EFFECTS_UI_ACTION,
        ))
        portrait_hint = quiet_effects_hint(portrait)
        self.assertIsNotNone(portrait_hint)
        self.assertIn("Portrait Effect", portrait_hint)
        self.assertIn("Video Effects", portrait_hint)

        both = evaluate_isp_guard_event(_sample_event(
            severity="degraded",
            active_distorting_effects=["studio_light", "portrait_effect"],
            should_prompt_video_effects_ui=True,
            system_ui_action=VIDEO_EFFECTS_UI_ACTION,
        ))
        both_hint = quiet_effects_hint(both)
        self.assertIsNotNone(both_hint)
        self.assertIn("Portrait & Studio Light", both_hint)

        bg_only = evaluate_isp_guard_event(_sample_event(
            severity="warning",
            active_distorting_effects=["background_replacement"],
            should_prompt_video_effects_ui=True,
            system_ui_action=VIDEO_EFFECTS_UI_ACTION,
        ))
        self.assertIsNone(quiet_effects_hint(bg_only))

    def test_malformed_events_fail_closed_and_stay_quiet_in_ui(self):
        for bad in ("{bad json", {}, {"schema_version": "9.9"}, _sample_event(severity="bogus"), None):
            state = evaluate_isp_guard_event(bad)
            self.assertFalse(state.valid)
            self.assertFalse(state.hardware_awb_lock_claimed)
            self.assertTrue(state.downstream_awb_step_guard_required)
            self.assertIsNone(quiet_effects_hint(state))
        self.assertIsNone(quiet_effects_hint(None))

    def test_native_isp_status_wrapper_handles_present_and_legacy_bridge(self):
        sample = json.dumps(_sample_event()).encode("utf-8")

        def fake_isp_status(buf, cap):
            c.memmove(buf, sample, len(sample))
            return len(sample)

        lib_with = types.SimpleNamespace(pulse_isp_status=fake_isp_status)
        parsed = native.isp_status(lib_with)
        self.assertIsInstance(parsed, dict)
        self.assertEqual(parsed["schema_version"], SUPPORTED_SCHEMA_VERSION)

        lib_legacy = types.SimpleNamespace()
        self.assertIsNone(native.isp_status(lib_legacy))


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "needs macOS and swiftc")
class CompiledSwiftISPGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(prefix="mirrxor_isp_swift_")
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        subprocess.run(
            [
                "swiftc",
                "-j", "1", "-num-threads", "1",
                "-emit-library",
                "-target", "arm64-apple-macos15.0",
                "-o", str(cls.root / "Camera.dylib"),
                str(CAMERA_SWIFT_PATH),
                str(ISP_SWIFT_PATH),
                str(MAC_APP / "test_camera_bridge.swift"),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        lib = cls.lib = c.CDLL(str(cls.root / "Camera.dylib"))
        lib.pulse_open.argtypes = [c.c_char_p]
        lib.pulse_open.restype = c.c_int32
        lib.pulse_close.restype = None
        lib.pulse_isp_status.argtypes = [c.c_void_p, c.c_size_t]
        lib.pulse_isp_status.restype = c.c_size_t
        lib.isp_guard_evaluate_synthetic_json.argtypes = [c.c_char_p, c.c_void_p, c.c_size_t]
        lib.isp_guard_evaluate_synthetic_json.restype = c.c_size_t
        lib.fake_event.argtypes = [c.c_int32, c.c_long]
        lib.fake_isp_reset.argtypes = []
        lib.fake_isp_set_center_stage.argtypes = [c.c_int32, c.c_bool]
        lib.fake_isp_set_effects.argtypes = [c.c_long, c.c_bool, c.c_bool, c.c_bool, c.c_int32]
        lib.fake_isp_set_fps_config.argtypes = [c.c_long, c.c_double, c.c_double, c.c_bool, c.c_bool, c.c_bool]
        lib.fake_isp_set_discrete_fps_duration.argtypes = [c.c_long, c.c_int64, c.c_int32]
        lib.fake_isp_read_device_state.argtypes = [c.c_long, c.c_void_p, c.c_size_t]
        lib.fake_isp_read_device_state.restype = c.c_size_t

    def setUp(self):
        self.lib.pulse_close()
        self.lib.fake_isp_reset()
        for cam in range(2):
            self.lib.fake_event(6, cam)  # READY
        self.addCleanup(self.lib.pulse_close)

    def _device_state(self, cam=0):
        buf = c.create_string_buffer(8192)
        n = int(self.lib.fake_isp_read_device_state(cam, buf, len(buf)))
        self.assertGreater(n, 0)
        return json.loads(buf.raw[:n])

    def _isp_status(self):
        return native.isp_status(self.lib)

    def test_swift_synthetic_scenarios_roundtrip_into_python_bridge(self):
        expected = {
            "builtin_clean": ("ok", False, False, True, True, None),
            "builtin_studio_light": ("degraded", True, True, True, True, "Studio Light"),
            "builtin_portrait_and_bg": ("degraded", True, True, True, True, "Portrait Effect"),
            "builtin_reactions_active": ("warning", True, False, True, True, None),
            "external_logitech_brio": ("ok", False, False, True, True, None),
            "continuity_iphone": ("ok", False, False, True, True, None),
        }
        buf = c.create_string_buffer(65536)
        for scenario, (sev, banner, withhold, cs_off, cfr_ok, hint_substr) in expected.items():
            with self.subTest(scenario=scenario):
                n = int(self.lib.isp_guard_evaluate_synthetic_json(scenario.encode(), buf, len(buf)))
                self.assertGreater(n, 0)
                state = evaluate_isp_guard_event(buf.raw[:n])
                self.assertTrue(state.valid)
                self.assertEqual(state.severity, sev)
                self.assertEqual(state.banner_visible, banner)
                self.assertEqual(state.withhold_recommended, withhold)
                self.assertEqual(state.center_stage_disabled, cs_off)
                self.assertEqual(state.cfr_locked, cfr_ok)
                self.assertFalse(state.hardware_awb_lock_claimed)
                self.assertTrue(state.downstream_awb_step_guard_required)
                hint = quiet_effects_hint(state)
                if hint_substr is None:
                    self.assertIsNone(hint)
                else:
                    self.assertIsNotNone(hint)
                    self.assertIn(hint_substr, hint)

    def test_open_disables_center_stage_locks_cfr_and_close_restores_both(self):
        before = self._device_state(0)
        self.assertEqual(before["center_stage_mode"], "user")
        self.assertTrue(before["center_stage_enabled"])
        self.assertTrue(before["auto_vfr_enabled"])
        self.assertFalse(before["min_dur_valid"])
        self.assertIsNone(self._isp_status())

        self.assertEqual(self.lib.pulse_open(b"cam-1"), 1)
        during = self._device_state(0)
        self.assertEqual(during["center_stage_mode"], "app")
        self.assertFalse(during["center_stage_enabled"])
        self.assertFalse(during["auto_vfr_enabled"])
        self.assertTrue(during["min_dur_valid"])
        self.assertTrue(during["max_dur_valid"])
        self.assertAlmostEqual(during["min_dur_fps"], 30.0, places=3)
        self.assertAlmostEqual(during["max_dur_fps"], 30.0, places=3)
        self.assertEqual(during["video_effects_prompt_count"], 0)

        status = evaluate_isp_guard_event(self._isp_status())
        self.assertTrue(status.valid)
        self.assertEqual(status.severity, "ok")
        self.assertTrue(status.center_stage_disabled)
        self.assertTrue(status.cfr_locked)
        self.assertEqual(status.cfr_applied_fps, 30.0)
        self.assertEqual(status.cfr_strategy, "min_max_frame_duration")
        self.assertIsNone(quiet_effects_hint(status))

        self.lib.pulse_close()
        after = self._device_state(0)
        self.assertEqual(after["center_stage_mode"], "user")
        self.assertTrue(after["center_stage_enabled"])
        self.assertFalse(after["illegal_center_stage_write"])
        self.assertFalse(after["min_dur_valid"])
        self.assertFalse(after["max_dur_valid"])
        self.assertIsNone(self._isp_status())

        # Cooperative mode restores both control mode and enabled flag cleanly.
        self.lib.fake_isp_set_center_stage(2, True)  # cooperative = 2
        self.assertEqual(self.lib.pulse_open(b"cam-1"), 1)
        during_coop = self._device_state(0)
        self.assertEqual(during_coop["center_stage_mode"], "app")
        self.assertFalse(during_coop["center_stage_enabled"])
        self.lib.pulse_close()
        after_coop = self._device_state(0)
        self.assertEqual(after_coop["center_stage_mode"], "cooperative")
        self.assertTrue(after_coop["center_stage_enabled"])
        self.assertFalse(after_coop["illegal_center_stage_write"])

    def test_auto_vfr_unsupported_not_written_and_24fps_fallback_locks_cleanly(self):
        self.lib.fake_isp_set_fps_config(0, 15.0, 24.0, False, True, False)
        self.assertEqual(self.lib.pulse_open(b"cam-1"), 1)
        during = self._device_state(0)
        # Critical macOS 15+ guard: auto VFR must NOT be written when unsupported.
        self.assertTrue(during["auto_vfr_enabled"])
        self.assertAlmostEqual(during["min_dur_fps"], 24.0, places=3)
        self.assertAlmostEqual(during["max_dur_fps"], 24.0, places=3)

        raw = self._isp_status()
        self.assertFalse(raw["cfr"]["auto_video_frame_rate_cleared"])
        state = evaluate_isp_guard_event(raw)
        self.assertTrue(state.cfr_locked)
        self.assertEqual(state.cfr_strategy, "fallback_supported_fps")
        self.assertEqual(state.cfr_applied_fps, 24.0)

    def test_discrete_usb_frame_rate_30_000030_locks_without_exception(self):
        # Logitech C920 / USB UVC cameras list discrete 333333/10_000_000 s (30.000030 fps).
        self.lib.fake_isp_set_discrete_fps_duration(0, 333333, 10_000_000)
        self.assertEqual(self.lib.pulse_open(b"cam-1"), 1)
        during = self._device_state(0)
        self.assertTrue(during["min_dur_valid"])
        self.assertTrue(during["max_dur_valid"])
        self.assertAlmostEqual(during["min_dur_fps"], 30.000030, places=4)
        self.assertAlmostEqual(during["max_dur_fps"], 30.000030, places=4)
        state = evaluate_isp_guard_event(self._isp_status())
        self.assertTrue(state.valid)
        self.assertTrue(state.cfr_locked)

    def test_lock_failure_is_non_fatal_and_preserves_capture(self):
        self.lib.fake_isp_set_fps_config(0, 15.0, 30.0, True, True, True)
        self.assertEqual(self.lib.pulse_open(b"cam-1"), 1)
        state = evaluate_isp_guard_event(self._isp_status())
        self.assertTrue(state.valid)
        self.assertTrue(state.center_stage_disabled)
        self.assertFalse(state.cfr_locked)
        self.assertEqual(state.cfr_strategy, "lock_failed")
        self.assertIsNone(quiet_effects_hint(state))

    def test_mid_session_portrait_and_studio_light_toggle_reflected_quietly(self):
        self.assertEqual(self.lib.pulse_open(b"cam-1"), 1)
        self.assertIsNone(quiet_effects_hint(evaluate_isp_guard_event(self._isp_status())))

        self.lib.fake_isp_set_effects(0, True, False, False, 0)
        portrait = evaluate_isp_guard_event(self._isp_status())
        self.assertIn("Portrait Effect", quiet_effects_hint(portrait))
        self.assertEqual(self._device_state(0)["video_effects_prompt_count"], 0)

        self.lib.fake_isp_set_effects(0, True, True, False, 0)
        both = evaluate_isp_guard_event(self._isp_status())
        self.assertIn("Portrait & Studio Light", quiet_effects_hint(both))
        self.assertEqual(self._device_state(0)["video_effects_prompt_count"], 0)

        self.lib.fake_isp_set_effects(0, False, False, False, 0)
        cleared = evaluate_isp_guard_event(self._isp_status())
        self.assertEqual(cleared.severity, "ok")
        self.assertIsNone(quiet_effects_hint(cleared))


@unittest.skipUnless(HAS_GUI_DEPS, "needs PySide6 and numpy")
class CaptureAndDashboardISPIntegrationTests(unittest.TestCase):
    def test_capture_attaches_isp_guard_without_extra_messages_and_updates_on_change(self):
        from . import capture

        frame = np.zeros((16, 16, 3), np.uint8)
        clean_ev = _sample_event()
        studio_ev = _sample_event(
            severity="degraded",
            active_distorting_effects=["studio_light"],
            should_prompt_video_effects_ui=True,
            system_ui_action=VIDEO_EFFECTS_UI_ACTION,
        )
        # Timestamps step cleanly within 0.55s; status changes after >2.0s.
        times = [100.0 + i * 0.4 for i in range(8)]
        events_by_step = [clean_ev] * 5 + [studio_ev] * 3

        class FakeCap:
            code = 1

            def __init__(self):
                self.i = 0
                self.stamp = None

            def read(self):
                if self.i >= len(times):
                    return False, None
                self.stamp = times[self.i]
                self.i += 1
                return True, frame.copy()

            def isp_status(self):
                return events_by_step[min(self.i - 1, len(events_by_step) - 1)]

            def release(self):
                pass

        stop = threading.Event()
        sent = []
        decoder = Mock(**{"push.return_value": dict(status="collecting", bpm=None, reading_id=0)})
        with patch.object(capture, "send", lambda meta, pixels=b"": sent.append(meta)):
            capture.run(
                None,
                stop,
                FakeCap,
                lambda _: decoder,
                wall_clock=lambda: 1_800_000_000.0,
                mono_clock=lambda: 100.0,
            )

        frame_msgs = [m for m in sent if "result" in m]
        self.assertEqual(len(frame_msgs), len(times))
        # First frame carries initial ISP guard payload; unchanged intermediate frames omit it.
        self.assertEqual(frame_msgs[0].get("isp_guard"), clean_ev)
        self.assertNotIn("isp_guard", frame_msgs[1])
        # After >=2s elapsed and effect toggled, updated payload is emitted once.
        updated = [m.get("isp_guard") for m in frame_msgs[1:] if "isp_guard" in m]
        self.assertEqual(updated, [studio_ev])

    def test_dashboard_surfaces_quiet_hint_without_disturbing_session_or_public_features(self):
        from .app import Dashboard

        app = QApplication.instance() or QApplication([])
        _ = app
        for public in (True, False):
            with self.subTest(public=public):
                ui = Dashboard(public=public)
                self.addCleanup(ui.close)
                ui.proc = Mock()
                ui.started = 100.0
                ui.offset = 0.0
                ui.quality.record_start(100.0)
                ui.controls()
                original_note = ui.note

                with patch("mac_app.app.time.monotonic", return_value=100.2), \
                     patch("mac_app.app.time.time", return_value=100.2):
                    res = dict(reading_id=1, window_start=80.2, window_end=100.2,
                               bpm=72, status="accepted", rois=[], progress=1.0)
                    ui.accept(
                        dict(time=100.2, w=1, h=1, result=res, isp_guard=_sample_event()),
                        bytes(3),
                    )
                    self.assertIsNone(ui.isp_hint())
                    self.assertEqual(ui.note, original_note)
                    self.assertEqual(ui.status_headline(), "accepted")
                    self.assertEqual(ui.session.usable, 1)

                    studio_ev = _sample_event(
                        severity="degraded",
                        active_distorting_effects=["studio_light"],
                        should_prompt_video_effects_ui=True,
                        system_ui_action=VIDEO_EFFECTS_UI_ACTION,
                    )
                    res2 = dict(reading_id=2, window_start=80.5, window_end=100.5,
                                bpm=73, status="accepted", rois=[], progress=1.0)
                with patch("mac_app.app.time.monotonic", return_value=100.5), \
                     patch("mac_app.app.time.time", return_value=100.5):
                    ui.accept(
                        dict(time=100.5, w=1, h=1, result=res2, isp_guard=studio_ev),
                        bytes(3),
                    )
                    hint = ui.isp_hint()
                    self.assertIsNotNone(hint)
                    self.assertIn("Studio Light", hint)
                    # Quiet & non-nagging: never alters note, headline, or accepted windows.
                    self.assertEqual(ui.note, original_note)
                    self.assertEqual(ui.status_headline(), "accepted")
                    self.assertEqual(ui.session.usable, 2)
                    self.assertFalse(ui.grab().isNull())

                ui.stop()
                self.assertIsNone(ui.isp_guard)
                self.assertIsNone(ui.isp_hint())


if __name__ == "__main__":
    unittest.main()
