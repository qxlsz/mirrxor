"""Offline unit tests for isp_guard_bridge.py and Swift<->Python JSON contract parity.

Zero physical camera access, single-threaded, pure stdlib only (T-P1 .. T-P8).
"""
from __future__ import annotations

import ctypes as c
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from isp_guard_bridge import (  # noqa: E402
    VIDEO_EFFECTS_UI_ACTION,
    evaluate_isp_guard_event,
)


def _sample_event(**overrides):
    base = {
        "schema_version": "1.0",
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


class ISPGuardBridgeTests(unittest.TestCase):
    def test_tp1_nominal_builtin_event(self):
        state = evaluate_isp_guard_event(_sample_event())
        self.assertTrue(state.valid)
        self.assertFalse(state.banner_visible)
        self.assertFalse(state.withhold_recommended)
        self.assertFalse(state.show_video_effects_button)
        self.assertTrue(state.center_stage_disabled)
        self.assertTrue(state.cfr_locked)
        self.assertEqual(state.cfr_applied_fps, 30.0)
        self.assertFalse(state.uvc_control_eligible)
        self.assertFalse(state.hardware_awb_lock_claimed)
        self.assertTrue(state.downstream_awb_step_guard_required)

    def test_tp2_studio_light_degraded_event(self):
        ev = _sample_event(
            severity="degraded",
            active_distorting_effects=["studio_light"],
            should_prompt_video_effects_ui=True,
            system_ui_action=VIDEO_EFFECTS_UI_ACTION,
            user_guidance="Studio Light is active and distorts facial luminance. Open Video Effects.",
        )
        state = evaluate_isp_guard_event(json.dumps(ev))
        self.assertTrue(state.valid)
        self.assertTrue(state.banner_visible)
        self.assertTrue(state.withhold_recommended)
        self.assertTrue(state.show_video_effects_button)
        self.assertEqual(state.system_ui_action, VIDEO_EFFECTS_UI_ACTION)
        self.assertIn("Studio Light", state.headline)
        self.assertIn("Video Effects", state.guidance)

    def test_tp3_portrait_and_background_replacement(self):
        ev = _sample_event(
            severity="degraded",
            active_distorting_effects=["portrait_effect", "background_replacement"],
            should_prompt_video_effects_ui=True,
            system_ui_action=VIDEO_EFFECTS_UI_ACTION,
            user_guidance="Portrait / Background is active.",
        )
        state = evaluate_isp_guard_event(ev)
        self.assertTrue(state.valid)
        self.assertTrue(state.banner_visible)
        self.assertTrue(state.withhold_recommended)
        self.assertTrue(state.show_video_effects_button)
        self.assertEqual(
            state.active_distorting_effects,
            ("portrait_effect", "background_replacement"),
        )

    def test_tp4_reactions_active_vs_gesture_advisory(self):
        advisory = evaluate_isp_guard_event(
            _sample_event(
                severity="advisory",
                active_distorting_effects=[],
                should_prompt_video_effects_ui=False,
                system_ui_action=None,
                info_plist_hint="NSCameraReactionEffectGesturesEnabledDefault = false",
            )
        )
        self.assertTrue(advisory.valid)
        self.assertTrue(advisory.banner_visible)
        self.assertFalse(advisory.withhold_recommended)
        self.assertFalse(advisory.show_video_effects_button)
        self.assertEqual(
            advisory.info_plist_hint,
            "NSCameraReactionEffectGesturesEnabledDefault = false",
        )

        active = evaluate_isp_guard_event(
            _sample_event(
                severity="warning",
                active_distorting_effects=["reaction_in_progress"],
                should_prompt_video_effects_ui=True,
                system_ui_action=VIDEO_EFFECTS_UI_ACTION,
            )
        )
        self.assertTrue(active.valid)
        self.assertTrue(active.banner_visible)
        self.assertFalse(active.withhold_recommended)
        self.assertTrue(active.show_video_effects_button)

    def test_tp5_external_uvc_logitech_brio_contract(self):
        ev = _sample_event(
            device_id="usb-brio-1",
            device_name="Logitech BRIO",
            device_class="external_uvc",
            uvc_contract={
                "device_class": "external_uvc",
                "model_id": "UVC Camera VendorID_1133 ProductID_2142",
                "vendor_id_hex": "0x046d",
                "product_id_hex": "0x085e",
                "known_profile_name": "Logitech Brio",
                "uvc_control_eligible": True,
                "hardware_awb_lock_guaranteed": False,
                "downstream_awb_step_guard_required": True,
                "requires_non_exclusive_iokit_control": True,
                "app_sandbox_compatible": False,
                "restore_auto_on_close": True,
                "settle_warmup_ms": 1500,
                "mains_frequency_hz": 60,
                "lock_sequence": [{"order": i + 1, "control": f"step{i+1}", "action": "write", "value_hint": "x"} for i in range(7)],
                "reason": "Eligible for non-exclusive IOKit UVC control.",
            },
        )
        state = evaluate_isp_guard_event(ev)
        self.assertTrue(state.valid)
        self.assertTrue(state.uvc_control_eligible)
        self.assertEqual(state.uvc_profile_name, "Logitech Brio")
        self.assertEqual(state.uvc_step_count, 7)
        self.assertFalse(state.hardware_awb_lock_claimed)
        self.assertTrue(state.downstream_awb_step_guard_required)

    def test_tp6_malformed_or_unsupported_schema_fails_closed(self):
        bad_json = evaluate_isp_guard_event("{not-valid-json")
        self.assertFalse(bad_json.valid)
        self.assertTrue(bad_json.downstream_awb_step_guard_required)
        self.assertFalse(bad_json.hardware_awb_lock_claimed)

        bad_version = evaluate_isp_guard_event(_sample_event(schema_version="9.9"))
        self.assertFalse(bad_version.valid)
        self.assertIn("unsupported_schema_version", bad_version.parse_error or "")
        self.assertTrue(bad_version.downstream_awb_step_guard_required)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "needs macOS and swiftc")
    def test_tp7_swift_python_end_to_end_json_and_c_abi_parity(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            prebuilt_runner = os.environ.get("ISP_GUARD_RUNNER_BIN")
            prebuilt_dylib = os.environ.get("ISP_GUARD_DYLIB_PATH")
            runner_bin = Path(prebuilt_runner) if prebuilt_runner else (tmp_path / "isp_guard_tests")
            dylib_path = Path(prebuilt_dylib) if prebuilt_dylib else (tmp_path / "libCameraISPGuard.dylib")

            # 1) Compile standalone offline test binary (unless pre-built) and emit synthetic Swift scenarios.
            if not prebuilt_runner:
                subprocess.run(
                    [
                        "swiftc",
                        "-target",
                        "arm64-apple-macos15.0",
                        "-o",
                        str(runner_bin),
                        str(HERE / "CameraISPGuard.swift"),
                        str(HERE / "test_camera_isp_guard.swift"),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
            proc = subprocess.run(
                [str(runner_bin), "--emit-scenarios"],
                check=True,
                capture_output=True,
                text=True,
            )
            scenarios = json.loads(proc.stdout)
            self.assertEqual(
                set(scenarios.keys()),
                {
                    "builtin_nominal",
                    "builtin_studio_light",
                    "builtin_portrait_and_bg",
                    "builtin_reactions_active",
                    "external_logitech_brio",
                    "continuity_iphone",
                },
            )

            nominal = evaluate_isp_guard_event(scenarios["builtin_nominal"])
            self.assertTrue(nominal.valid)
            self.assertFalse(nominal.banner_visible)
            self.assertTrue(nominal.center_stage_disabled)
            self.assertTrue(nominal.cfr_locked)

            studio = evaluate_isp_guard_event(scenarios["builtin_studio_light"])
            self.assertTrue(studio.valid)
            self.assertTrue(studio.withhold_recommended)
            self.assertTrue(studio.show_video_effects_button)

            brio = evaluate_isp_guard_event(scenarios["external_logitech_brio"])
            self.assertTrue(brio.valid)
            self.assertTrue(brio.uvc_control_eligible)
            self.assertEqual(brio.uvc_profile_name, "Logitech Brio")
            self.assertEqual(brio.uvc_step_count, 7)

            cont = evaluate_isp_guard_event(scenarios["continuity_iphone"])
            self.assertTrue(cont.valid)
            self.assertFalse(cont.uvc_control_eligible)
            self.assertFalse(cont.hardware_awb_lock_claimed)

            # 2) Compile CameraISPGuard.swift as a dylib (unless pre-built) and verify @_cdecl C-ABI JSON bridge via ctypes.
            if not prebuilt_dylib:
                subprocess.run(
                    [
                        "swiftc",
                        "-emit-library",
                        "-target",
                        "arm64-apple-macos15.0",
                        "-o",
                        str(dylib_path),
                        str(HERE / "CameraISPGuard.swift"),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
            lib = c.CDLL(str(dylib_path))
            lib.isp_guard_evaluate_synthetic_json.argtypes = [c.c_char_p, c.c_void_p, c.c_size_t]
            lib.isp_guard_evaluate_synthetic_json.restype = c.c_size_t
            buf = c.create_string_buffer(65536)
            n = lib.isp_guard_evaluate_synthetic_json(b"builtin_studio_light", buf, len(buf))
            self.assertGreater(n, 0)
            cabi_state = evaluate_isp_guard_event(buf.raw[:n].decode("utf-8"))
            self.assertEqual(cabi_state, studio)

    def test_tp8_single_threaded_and_rss_budget_under_150mb(self):
        for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
            val = os.environ.get(var)
            if val is not None:
                self.assertEqual(val, "1", f"{var} must be 1 when exported")
        # On macOS, ru_maxrss is in bytes.
        max_rss_bytes = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        max_rss_mb = max_rss_bytes / (1024.0 * 1024.0) if sys.platform == "darwin" else max_rss_bytes / 1024.0
        self.assertLess(max_rss_mb, 150.0, f"Peak RSS {max_rss_mb:.2f} MB exceeded 150 MB cap")


if __name__ == "__main__":
    unittest.main()
