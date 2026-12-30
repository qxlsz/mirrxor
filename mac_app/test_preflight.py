"""Pure synthetic tests for offline Mac camera preflight.

Run with: python3 -m unittest mac_app.test_preflight
"""
from __future__ import annotations

import ast
import json
from pathlib import Path
from unittest import TestCase

from mac_app.preflight import (
    APPLE_SOURCES,
    CameraDevice,
    CameraKind,
    ContinuitySetupState,
    HostEnvironment,
    MacFormFactor,
    PermissionEvent,
    PermissionState,
    PermissionStatus,
    PreflightInput,
    Readiness,
    RunMode,
    Severity,
    UsbSetupState,
    WatchWorkflow,
    camera_choice_guide,
    check_compatibility,
    evaluate_preflight,
    parse_version,
    transition_permission,
)


def _healthy_env(**overrides) -> HostEnvironment:
    return HostEnvironment(**overrides)


def _ready_camera(
    device_id: str = "cam-builtin",
    name: str = "FaceTime HD Camera",
    kind: CameraKind = CameraKind.BUILT_IN,
    **overrides,
) -> CameraDevice:
    return CameraDevice(device_id=device_id, name=name, kind=kind, **overrides)


class PurityAndSourcesTests(TestCase):
    def test_module_imports_only_pure_stdlib(self):
        source = (Path(__file__).resolve().parent / "preflight.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        allowed = {"__future__", "dataclasses", "enum", "typing"}
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertTrue(imported.issubset(allowed), f"Unexpected imports: {imported - allowed}")

    def test_apple_primary_sources_are_official_urls(self):
        self.assertGreaterEqual(len(APPLE_SOURCES), 12)
        for sid, src in APPLE_SOURCES.items():
            self.assertEqual(sid, src.source_id)
            self.assertTrue(
                src.url.startswith("https://developer.apple.com/")
                or src.url.startswith("https://support.apple.com/"),
                f"Non-Apple primary URL: {src.url}",
            )
            self.assertTrue(src.title and src.scope and src.publisher)

    def test_parse_version_edge_cases(self):
        self.assertEqual(parse_version("15"), (15, 0, 0))
        self.assertEqual(parse_version("15.4"), (15, 4, 0))
        self.assertEqual(parse_version("15.4.1"), (15, 4, 1))
        self.assertEqual(parse_version("26.0"), (26, 0, 0))
        self.assertEqual(parse_version((15, 2)), (15, 2, 0))
        for bad in (None, "", "   ", "15.x", "15.0.0.1", "-1.0", (-1, 0), (True, 0), (15, 0, 0, 1)):
            self.assertIsNone(parse_version(bad), f"Expected None for {bad!r}")


class PermissionTransitionTests(TestCase):
    def test_first_run_consent_and_grant_lifecycle(self):
        s0 = PermissionState()
        # Reject OS request before explicit user consent.
        rejected = transition_permission(s0, PermissionEvent.REQUEST_GRANTED)
        self.assertFalse(rejected.accepted)
        self.assertEqual(rejected.current, s0)

        # Grant explicit session consent -> now promptable, still not openable.
        r1 = transition_permission(s0, PermissionEvent.CONSENT_GRANTED)
        self.assertTrue(r1.accepted)
        self.assertTrue(r1.current.user_consented)
        self.assertEqual(r1.current.status, PermissionStatus.NOT_DETERMINED)

        rep1 = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=r1.current,
                cameras=(_ready_camera(),),
                selected_camera_id="cam-builtin",
            )
        )
        self.assertEqual(rep1.readiness, Readiness.NEEDS_ACTION)
        self.assertTrue(rep1.can_prompt_for_camera)
        self.assertFalse(rep1.can_open_camera)

        # User allows in macOS dialog -> ready and openable.
        r2 = transition_permission(r1.current, PermissionEvent.REQUEST_GRANTED)
        self.assertTrue(r2.accepted)
        self.assertEqual(r2.current.status, PermissionStatus.AUTHORIZED)
        self.assertTrue(r2.current.prompt_attempted)
        self.assertFalse(r2.current.relaunch_required)

        rep2 = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=r2.current,
                cameras=(_ready_camera(),),
                selected_camera_id="cam-builtin",
            )
        )
        self.assertEqual(rep2.readiness, Readiness.READY)
        self.assertFalse(rep2.can_prompt_for_camera)
        self.assertTrue(rep2.can_open_camera)

        # Revoking in-app consent stops opening without changing OS grant.
        r3 = transition_permission(r2.current, PermissionEvent.CONSENT_REVOKED)
        self.assertTrue(r3.accepted)
        self.assertEqual(r3.current.status, PermissionStatus.AUTHORIZED)
        self.assertFalse(r3.current.user_consented)
        rep3 = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=r3.current,
                cameras=(_ready_camera(),),
                selected_camera_id="cam-builtin",
            )
        )
        self.assertEqual(rep3.readiness, Readiness.NEEDS_ACTION)
        self.assertFalse(rep3.can_open_camera)
        self.assertFalse(rep3.can_prompt_for_camera)

    def test_denied_to_settings_to_relaunch_to_ready_lifecycle(self):
        s0 = transition_permission(PermissionState(), PermissionEvent.CONSENT_GRANTED).current
        denied = transition_permission(s0, PermissionEvent.REQUEST_DENIED)
        self.assertTrue(denied.accepted)
        self.assertEqual(denied.current.status, PermissionStatus.DENIED)

        # macOS will not re-prompt from denied.
        reprompt = transition_permission(denied.current, PermissionEvent.REQUEST_GRANTED)
        self.assertFalse(reprompt.accepted)
        self.assertEqual(reprompt.current.status, PermissionStatus.DENIED)

        # Toggling ON in System Settings while running sets relaunch_required.
        enabled = transition_permission(denied.current, PermissionEvent.SYSTEM_SETTINGS_ALLOWED)
        self.assertTrue(enabled.accepted)
        self.assertEqual(enabled.current.status, PermissionStatus.AUTHORIZED)
        self.assertTrue(enabled.current.relaunch_required)

        rep_relaunch = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=enabled.current,
                cameras=(_ready_camera(),),
                selected_camera_id="cam-builtin",
            )
        )
        self.assertEqual(rep_relaunch.readiness, Readiness.NEEDS_ACTION)
        self.assertFalse(rep_relaunch.can_open_camera)
        self.assertIn("permission_relaunch_required", [f.code for f in rep_relaunch.permission_findings])

        # Relaunch clears relaunch_required and resets per-session consent.
        relaunched = transition_permission(enabled.current, PermissionEvent.APP_RELAUNCHED)
        self.assertTrue(relaunched.accepted)
        self.assertFalse(relaunched.current.relaunch_required)
        self.assertFalse(relaunched.current.user_consented)
        self.assertEqual(relaunched.current.status, PermissionStatus.AUTHORIZED)

        # Fresh consent after relaunch enables capture.
        consented = transition_permission(relaunched.current, PermissionEvent.CONSENT_GRANTED)
        rep_ready = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=consented.current,
                cameras=(_ready_camera(),),
                selected_camera_id="cam-builtin",
            )
        )
        self.assertEqual(rep_ready.readiness, Readiness.READY)
        self.assertTrue(rep_ready.can_open_camera)
        self.assertEqual(len(consented.current.history), 5)

    def test_settings_revocation_and_restriction_transitions(self):
        authorized = PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True)
        revoked = transition_permission(authorized, PermissionEvent.SYSTEM_SETTINGS_REVOKED)
        self.assertTrue(revoked.accepted)
        self.assertEqual(revoked.current.status, PermissionStatus.DENIED)

        # Policy restriction blocks all user prompts and System Settings toggles.
        restricted = transition_permission(revoked.current, PermissionEvent.RESTRICTION_APPLIED)
        self.assertTrue(restricted.accepted)
        self.assertEqual(restricted.current.status, PermissionStatus.RESTRICTED)
        for ev in (
            PermissionEvent.REQUEST_GRANTED,
            PermissionEvent.REQUEST_DENIED,
            PermissionEvent.SYSTEM_SETTINGS_ALLOWED,
            PermissionEvent.SYSTEM_SETTINGS_REVOKED,
        ):
            res = transition_permission(restricted.current, ev)
            self.assertFalse(res.accepted, f"Event {ev} must be rejected while restricted")
            self.assertEqual(res.current.status, PermissionStatus.RESTRICTED)

        rep_blocked = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=restricted.current,
                cameras=(_ready_camera(),),
                selected_camera_id="cam-builtin",
            )
        )
        self.assertEqual(rep_blocked.readiness, Readiness.BLOCKED)
        self.assertFalse(rep_blocked.can_open_camera)
        self.assertFalse(rep_blocked.can_prompt_for_camera)

        # Restriction removed without synced status falls back conservatively to not_determined.
        lifted_default = transition_permission(restricted.current, PermissionEvent.RESTRICTION_REMOVED)
        self.assertTrue(lifted_default.accepted)
        self.assertEqual(lifted_default.current.status, PermissionStatus.NOT_DETERMINED)

        # Restriction removed with explicit synced status transitions cleanly.
        lifted_denied = transition_permission(
            restricted.current,
            PermissionEvent.RESTRICTION_REMOVED,
            synced_status=PermissionStatus.DENIED,
        )
        self.assertTrue(lifted_denied.accepted)
        self.assertEqual(lifted_denied.current.status, PermissionStatus.DENIED)

        # Idempotent System Settings allow when already authorized without pending relaunch.
        already_ok = transition_permission(authorized, PermissionEvent.SYSTEM_SETTINGS_ALLOWED)
        self.assertTrue(already_ok.accepted)
        self.assertFalse(already_ok.current.relaunch_required)

        # Reject removing restriction when synced status stays restricted or when not restricted.
        self.assertFalse(
            transition_permission(
                restricted.current,
                PermissionEvent.RESTRICTION_REMOVED,
                synced_status=PermissionStatus.RESTRICTED,
            ).accepted
        )
        self.assertFalse(
            transition_permission(authorized, PermissionEvent.RESTRICTION_REMOVED).accepted
        )

    def test_swift_camelcase_status_and_relaunch_across_states(self):
        # Verify Swift-style camelCase status strings coerce cleanly.
        raw = PermissionState(status="notDetermined", user_consented=True)  # type: ignore[arg-type]
        granted = transition_permission(raw, PermissionEvent.REQUEST_GRANTED)
        self.assertTrue(granted.accepted)
        self.assertEqual(granted.current.status, PermissionStatus.AUTHORIZED)
        self.assertEqual(granted.to_dict()["current_status"], "authorized")

        # Relaunch resets consent while preserving underlying OS status.
        for status in (
            PermissionStatus.NOT_DETERMINED,
            PermissionStatus.DENIED,
            PermissionStatus.RESTRICTED,
            PermissionStatus.UNKNOWN,
        ):
            st = PermissionState(status=status, user_consented=True, relaunch_required=True)
            rel = transition_permission(st, PermissionEvent.APP_RELAUNCHED)
            self.assertTrue(rel.accepted)
            self.assertEqual(rel.current.status, status)
            self.assertFalse(rel.current.user_consented)
            self.assertFalse(rel.current.relaunch_required)

    def test_status_sync_and_unknown_status_fail_closed(self):
        denied = PermissionState(status=PermissionStatus.DENIED, user_consented=True)
        synced = transition_permission(
            denied, PermissionEvent.STATUS_SYNCED, synced_status="authorized"
        )
        self.assertTrue(synced.accepted)
        self.assertEqual(synced.current.status, PermissionStatus.AUTHORIZED)
        self.assertTrue(synced.current.relaunch_required)

        unknown = transition_permission(
            denied, PermissionEvent.STATUS_SYNCED, synced_status="future_os_status"
        )
        self.assertEqual(unknown.current.status, PermissionStatus.UNKNOWN)
        rep = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=unknown.current,
                cameras=(_ready_camera(),),
                selected_camera_id="cam-builtin",
            )
        )
        self.assertEqual(rep.readiness, Readiness.BLOCKED)
        self.assertFalse(rep.can_open_camera)
        self.assertFalse(rep.can_prompt_for_camera)

    def test_source_run_names_host_app_on_denial(self):
        rep = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(run_mode=RunMode.SOURCE_RUN, host_app_name="Terminal"),
                permission=PermissionState(status=PermissionStatus.DENIED, user_consented=True),
                cameras=(_ready_camera(),),
                selected_camera_id="cam-builtin",
            )
        )
        self.assertEqual(rep.readiness, Readiness.NEEDS_ACTION)
        perm = rep.permission_findings[0]
        self.assertEqual(perm.code, "permission_denied")
        self.assertIn("Terminal", perm.title)
        self.assertIn("Terminal", perm.action or "")
        self.assertIn("source_run_tcc_host", [f.code for f in rep.compatibility_findings])


class HardwareAndOSCompatibilityTests(TestCase):
    def test_intel_and_rosetta_are_blocked_with_distinct_guidance(self):
        intel = check_compatibility(_healthy_env(arch="x86_64", rosetta_translated=False))
        self.assertIn("unsupported_architecture", [f.code for f in intel])

        rosetta = check_compatibility(_healthy_env(arch="x86_64", rosetta_translated=True))
        rosetta_finding = next(f for f in rosetta if f.code == "rosetta_translation")
        self.assertEqual(rosetta_finding.severity, Severity.BLOCKER)
        self.assertIn("arm64", rosetta_finding.action or "")

    def test_macos_version_boundaries(self):
        for old_ver in ("13.6", "14.7.2"):
            findings = check_compatibility(_healthy_env(macos_version=old_ver))
            f = next(x for x in findings if x.code == "macos_too_old")
            self.assertEqual(f.severity, Severity.BLOCKER)
            if old_ver.startswith("13"):
                self.assertIn(".continuityCamera", f.detail)

        for ok_ver in ("15.0", "15.4.1", (15, 2), "26.0"):
            findings = check_compatibility(_healthy_env(macos_version=ok_ver))
            self.assertIn("macos_version_ok", [f.code for f in findings])

        malformed = check_compatibility(_healthy_env(macos_version="sequoia"))
        self.assertIn("macos_version_unknown", [f.code for f in malformed])

    def test_metal_bridge_and_plist_blockers_prevent_prompting(self):
        for overrides, expected_code in (
            ({"metal_available": False}, "metal_unavailable"),
            ({"camera_bridge_present": False}, "camera_bridge_missing"),
            ({"has_camera_usage_description": False}, "missing_camera_usage_description"),
        ):
            rep = evaluate_preflight(
                PreflightInput(
                    env=_healthy_env(**overrides),
                    permission=PermissionState(
                        status=PermissionStatus.NOT_DETERMINED, user_consented=True
                    ),
                    cameras=(_ready_camera(),),
                    selected_camera_id="cam-builtin",
                )
            )
            self.assertEqual(rep.readiness, Readiness.BLOCKED)
            self.assertFalse(rep.can_prompt_for_camera)
            self.assertFalse(rep.can_open_camera)
            self.assertIn(expected_code, [f.code for f in rep.compatibility_findings])

    def test_missing_continuity_plist_key_warns_without_blocking_usb(self):
        rep = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(has_continuity_plist_key=False),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=(_ready_camera("usb-1", "UVC Webcam", CameraKind.USB),),
                selected_camera_id="usb-1",
            )
        )
        self.assertEqual(rep.readiness, Readiness.READY)
        self.assertTrue(rep.can_open_camera)
        warn = next(f for f in rep.compatibility_findings if f.code == "missing_continuity_plist_key")
        self.assertEqual(warn.severity, Severity.WARNING)


class CameraChoiceAndSetupTests(TestCase):
    def test_desktop_without_builtin_gives_usb_and_continuity_guidance(self):
        rep = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(mac_form_factor=MacFormFactor.DESKTOP_NO_CAMERA),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=(),
            )
        )
        self.assertEqual(rep.readiness, Readiness.NEEDS_ACTION)
        self.assertFalse(rep.can_open_camera)
        no_cam = next(f for f in rep.camera_advice.findings if f.code == "no_cameras_available")
        self.assertIn("Mac Studio", no_cam.detail)
        guide_kinds = [g.kind for g in rep.camera_advice.guide]
        self.assertEqual(guide_kinds, [CameraKind.BUILT_IN, CameraKind.USB, CameraKind.CONTINUITY])

    def test_ranking_prefers_usb_over_builtin_and_continuity_and_respects_watch_relay(self):
        cams = (
            _ready_camera("cont-wifi", "iPhone Camera", CameraKind.CONTINUITY, continuity_transport="wireless"),
            _ready_camera("cont-usb", "iPhone Camera (USB)", CameraKind.CONTINUITY, continuity_transport="usb"),
            _ready_camera("builtin", "FaceTime HD", CameraKind.BUILT_IN),
            _ready_camera("usb", "Logitech UVC", CameraKind.USB),
        )
        # Default ranking picks wired USB first.
        rep = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=cams,
            )
        )
        self.assertEqual(rep.camera_advice.recommended_camera_id, "usb")

        # When only Continuity cameras exist, USB-tethered Continuity beats wireless.
        rep_cont = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=cams[:2],
            )
        )
        self.assertEqual(rep_cont.camera_advice.recommended_camera_id, "cont-usb")

        # Same-iPhone Watch live relay overrides Continuity preference to avoid lock/foreground conflict.
        rep_relay = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=(cams[0], cams[2]),
                preferred_kind=CameraKind.CONTINUITY,
                watch_workflow=WatchWorkflow.LIVE_RELAY_SAME_IPHONE,
            )
        )
        self.assertEqual(rep_relay.camera_advice.recommended_camera_id, "builtin")

        # Selecting Continuity with same-iPhone Watch live relay emits explicit conflict warning.
        rep_conflict = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=(cams[0],),
                selected_camera_id="cont-wifi",
                watch_workflow=WatchWorkflow.LIVE_RELAY_SAME_IPHONE,
            )
        )
        self.assertIn(
            "continuity_watch_relay_conflict",
            [f.code for f in rep_conflict.camera_advice.findings],
        )

        # Post-stop CSV Watch workflow has no conflict with locked Continuity iPhone.
        rep_csv = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=(cams[0],),
                selected_camera_id="cont-wifi",
                watch_workflow=WatchWorkflow.MANUAL_OR_CSV,
            )
        )
        self.assertNotIn(
            "continuity_watch_relay_conflict",
            [f.code for f in rep_csv.camera_advice.findings],
        )

    def test_video_effects_warning_and_device_failure_states(self):
        cam_fx = _ready_camera(
            "cam-1",
            "iPhone Camera",
            CameraKind.CONTINUITY,
            active_video_effects=("center_stage", "studio_light"),
        )
        rep_fx = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=(cam_fx,),
                selected_camera_id="cam-1",
            )
        )
        self.assertEqual(rep_fx.readiness, Readiness.READY)
        self.assertTrue(rep_fx.can_open_camera)
        fx = next(f for f in rep_fx.camera_advice.findings if f.code == "video_effects_active")
        self.assertEqual(fx.severity, Severity.WARNING)
        self.assertIn("Center Stage", fx.title)
        self.assertIn("Studio Light", fx.title)

        # Disconnected, suspended, legacy DAL, and stale selection all prevent opening.
        for bad_cam, expected in (
            (CameraDevice("c1", "USB", CameraKind.USB, connected=False), "all_cameras_unavailable"),
            (CameraDevice("c1", "iPhone", CameraKind.CONTINUITY, suspended=True), "all_cameras_unavailable"),
            (CameraDevice("c1", "OldCam", CameraKind.USB, legacy_dal_plugin=True), "all_cameras_unavailable"),
        ):
            rep_bad = evaluate_preflight(
                PreflightInput(
                    env=_healthy_env(),
                    permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                    cameras=(bad_cam,),
                    selected_camera_id="c1",
                )
            )
            self.assertEqual(rep_bad.readiness, Readiness.NEEDS_ACTION)
            self.assertFalse(rep_bad.can_open_camera)
            self.assertIn(expected, [f.code for f in rep_bad.camera_advice.findings])

        # When another camera is usable, a disconnected/suspended/DAL selected camera gets a specific finding.
        backup = _ready_camera("backup", "Built-in", CameraKind.BUILT_IN)
        for bad_cam, expected in (
            (CameraDevice("c1", "USB", CameraKind.USB, connected=False), "selected_camera_disconnected"),
            (CameraDevice("c1", "iPhone", CameraKind.CONTINUITY, suspended=True), "selected_camera_suspended"),
            (CameraDevice("c1", "OldCam", CameraKind.USB, legacy_dal_plugin=True), "selected_camera_legacy_dal"),
        ):
            rep_sel = evaluate_preflight(
                PreflightInput(
                    env=_healthy_env(),
                    permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                    cameras=(bad_cam, backup),
                    selected_camera_id="c1",
                )
            )
            self.assertEqual(rep_sel.readiness, Readiness.NEEDS_ACTION)
            self.assertFalse(rep_sel.can_open_camera)
            self.assertEqual(rep_sel.camera_advice.recommended_camera_id, "backup")
            self.assertIn(expected, [f.code for f in rep_sel.camera_advice.findings])

        # Selected ID absent from refreshed list.
        rep_missing = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=(backup,),
                selected_camera_id="gone-id",
            )
        )
        self.assertIn("selected_camera_missing", [f.code for f in rep_missing.camera_advice.findings])
        self.assertFalse(rep_missing.can_open_camera)

    def test_usb_and_continuity_setup_checklists(self):
        rep_usb = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(mac_form_factor=MacFormFactor.LAPTOP),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=(),
                usb_setup=UsbSetupState(
                    cable_or_hub_connected=False,
                    accessory_approval_pending=True,
                    uvc_or_camera_extension=False,
                ),
            )
        )
        usb_codes = {f.code for f in rep_usb.camera_advice.findings}
        self.assertTrue(
            {
                "usb_not_connected",
                "usb_accessory_approval_pending",
                "usb_legacy_dal_plugin",
            }.issubset(usb_codes)
        )

        # Wireless Continuity failures.
        rep_wifi = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(has_continuity_plist_key=False),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=(),
                continuity_setup=ContinuitySetupState(
                    ios_version="15.8",
                    iphone_supported_model=False,
                    same_apple_account_2fa=False,
                    continuity_setting_enabled=False,
                    wifi_and_bluetooth_on=False,
                    hotspot_or_internet_sharing_on=True,
                    iphone_locked_and_mounted=False,
                    near_mac=False,
                    usb_connected=False,
                ),
            )
        )
        wifi_codes = {f.code for f in rep_wifi.camera_advice.findings}
        self.assertTrue(
            {
                "continuity_ios_too_old",
                "continuity_unsupported_iphone",
                "continuity_apple_account_mismatch",
                "continuity_setting_disabled",
                "continuity_wireless_radios_off",
                "continuity_hotspot_conflict",
                "continuity_out_of_range",
                "continuity_not_locked_mounted",
                "continuity_missing_plist_opt_in",
            }.issubset(wifi_codes)
        )

        # USB Continuity ignores wireless-only checks and flags untrusted USB + iOS 16 note.
        rep_usb_cont = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=(),
                continuity_setup=ContinuitySetupState(
                    ios_version="16.7",
                    iphone_supported_model=True,
                    same_apple_account_2fa=True,
                    continuity_setting_enabled=True,
                    wifi_and_bluetooth_on=False,
                    hotspot_or_internet_sharing_on=True,
                    iphone_locked_and_mounted=True,
                    usb_connected=True,
                    usb_trusted=False,
                ),
            )
        )
        usb_cont_codes = {f.code for f in rep_usb_cont.camera_advice.findings}
        self.assertIn("continuity_usb_untrusted", usb_cont_codes)
        self.assertIn("continuity_ios16_device_type_note", usb_cont_codes)
        self.assertNotIn("continuity_wireless_radios_off", usb_cont_codes)
        self.assertNotIn("continuity_hotspot_conflict", usb_cont_codes)

    def test_json_serialization_and_guide_consistency(self):
        rep = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(mac_form_factor=MacFormFactor.LAPTOP),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=(_ready_camera(),),
                selected_camera_id="cam-builtin",
            )
        )
        payload = rep.to_dict()
        encoded = json.dumps(payload, allow_nan=False)
        decoded = json.loads(encoded)
        self.assertEqual(decoded["readiness"], "ready")
        self.assertTrue(decoded["can_open_camera"])
        self.assertEqual(len(decoded["camera_advice"]["guide"]), 3)
        self.assertTrue(all(s["source_id"] in APPLE_SOURCES for s in decoded["sources"]))

        # Verify source run does not fail on bundled Info.plist flags and accepts uppercase ARM64.
        rep_src = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(
                    arch="ARM64",
                    run_mode=RunMode.SOURCE_RUN,
                    host_app_name="Python",
                    has_camera_usage_description=False,
                    has_continuity_plist_key=False,
                ),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=(_ready_camera(),),
                selected_camera_id="cam-builtin",
            )
        )
        self.assertEqual(rep_src.readiness, Readiness.READY)
        self.assertTrue(rep_src.can_open_camera)
        self.assertNotIn(
            "missing_camera_usage_description",
            [f.code for f in rep_src.compatibility_findings],
        )

        # Verify malformed iOS version in Continuity setup checklist fails cleanly with action.
        rep_bad_ios = evaluate_preflight(
            PreflightInput(
                env=_healthy_env(),
                permission=PermissionState(status=PermissionStatus.AUTHORIZED, user_consented=True),
                cameras=(),
                continuity_setup=ContinuitySetupState(ios_version="ios-latest"),
            )
        )
        self.assertIn(
            "continuity_ios_version_invalid",
            [f.code for f in rep_bad_ios.camera_advice.findings],
        )

        # Verify camera_choice_guide directly as well.
        guide = camera_choice_guide(MacFormFactor.DESKTOP_NO_CAMERA, WatchWorkflow.LIVE_RELAY_SAME_IPHONE)
        self.assertIn("Mac Studio", guide[0].tradeoffs[0])
        self.assertIn("Conflicts", guide[2].tradeoffs[1])
