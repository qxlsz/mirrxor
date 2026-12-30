"""Pure camera status controller bridging preflight.py into v2 Mac camera UX.

Pure stdlib only (no PySide6, AVFoundation, ctypes, os, sys, or subprocess).
Every OS authorization status, device list, and lifecycle transition can be
injected synthetically without touching cameras or triggering permission prompts.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping, Sequence

from .preflight import (
    CameraDevice,
    CameraKind,
    ContinuitySetupState,
    HostEnvironment,
    PermissionEvent,
    PermissionState,
    PermissionStatus,
    PreflightInput,
    PreflightReport,
    Readiness,
    RunMode,
    Severity,
    TransitionResult,
    UsbSetupState,
    WatchWorkflow,
    check_compatibility,
    check_permission,
    evaluate_preflight,
    transition_permission,
)

# C-ABI return codes shared with mac_app/Camera.swift and mac_app/native.py.
BRIDGE_AUTH_NOT_DETERMINED = 0
BRIDGE_AUTH_AUTHORIZED = 1
BRIDGE_OPEN_OK = 1
BRIDGE_OPEN_UNAVAILABLE = -1
BRIDGE_AUTH_DENIED = -2
BRIDGE_AUTH_RESTRICTED = -3
BRIDGE_AUTH_PENDING = -4
BRIDGE_AUTH_UNKNOWN = -5
BRIDGE_READ_DISCONTINUITY = -2
BRIDGE_READ_INTERRUPTED = -3

DEFAULT_IDLE_NOTE = "Refresh to list cameras. Start only when alone and with consent."
DEFAULT_READY_NOTE = "Check the selected camera. Start only when alone."
DEFAULT_EMPTY_NOTE = "No camera. Connect USB or lock and mount your iPhone, then Refresh."
DEFAULT_LIVE_NOTE = "Type current Watch BPM. Timed from your first key, so pairs stay provisional."
DEFAULT_BRIDGE_MISSING_NOTE = "Camera bridge missing. Rebuild or reinstall the app."
# A sleeping Mac and a changed clock look the same: the time of day moved without the uptime.
CLOCK_CHANGED_NOTE = "Clock changed or the Mac slept. Export pairs before Start, which clears this session."
CAMERA_CHANGED_NOTE = "Camera changed. Export any pairs, then Reset to use this camera."


def make_host_environment(
    *,
    frozen: bool,
    host_app_name: str | None = None,
    camera_bridge_present: bool = True,
) -> HostEnvironment:
    """Create an explicit HostEnvironment without querying host hardware or OS."""
    if frozen:
        return HostEnvironment(
            run_mode=RunMode.BUNDLED_APP,
            host_app_name="MirrXor",
            camera_bridge_present=camera_bridge_present,
        )
    return HostEnvironment(
        run_mode=RunMode.SOURCE_RUN,
        host_app_name=(host_app_name or "Terminal or Python").strip() or "Terminal or Python",
        camera_bridge_present=camera_bridge_present,
    )


def target_app_name(env: HostEnvironment) -> str:
    """Return the app name macOS TCC attributes camera access to."""
    if env.run_mode == RunMode.BUNDLED_APP:
        return "MirrXor"
    return (env.host_app_name or "Terminal or Python").strip() or "Terminal or Python"


def status_from_bridge_code(code: int | None) -> PermissionStatus:
    """Map a Swift bridge authorization or open error code to PermissionStatus."""
    if code in (BRIDGE_AUTH_NOT_DETERMINED, BRIDGE_AUTH_PENDING):
        return PermissionStatus.NOT_DETERMINED
    if code == BRIDGE_AUTH_AUTHORIZED:
        return PermissionStatus.AUTHORIZED
    if code == BRIDGE_AUTH_DENIED:
        return PermissionStatus.DENIED
    if code == BRIDGE_AUTH_RESTRICTED:
        return PermissionStatus.RESTRICTED
    return PermissionStatus.UNKNOWN


def open_error_payload(
    code: int,
    *,
    env: HostEnvironment | None = None,
) -> dict[str, Any]:
    """Build the capture-worker error payload for a non-1 pulse_open return code."""
    host = env or HostEnvironment()
    target = target_app_name(host)
    if code == BRIDGE_AUTH_DENIED:
        findings, _, _ = check_permission(PermissionState(status=PermissionStatus.DENIED), host)
        return {
            "error": (
                f"Camera denied. Enable {target} in System Settings → Privacy & Security → Camera, "
                f"then quit and reopen {target}."
            ),
            "camera_code": code,
            "permission_status": PermissionStatus.DENIED.value,
            "finding_code": findings[0].code,
        }
    if code == BRIDGE_AUTH_RESTRICTED:
        findings, _, _ = check_permission(PermissionState(status=PermissionStatus.RESTRICTED), host)
        return {
            "error": (
                "Camera restricted by Screen Time, parental controls, or MDM policy. "
                "Cannot toggle in System Settings; use an unrestricted account or ask an administrator."
            ),
            "camera_code": code,
            "permission_status": PermissionStatus.RESTRICTED.value,
            "finding_code": findings[0].code,
        }
    if code == BRIDGE_AUTH_PENDING:
        return {
            "error": (
                f"Camera permission still pending. Respond to the macOS prompt for {target}, "
                "then press I consent · Start again."
            ),
            "camera_code": code,
            "permission_status": PermissionStatus.NOT_DETERMINED.value,
            "finding_code": "permission_ready_to_prompt",
        }
    if code == BRIDGE_AUTH_UNKNOWN:
        findings, _, _ = check_permission(PermissionState(status=PermissionStatus.UNKNOWN), host)
        return {
            "error": (
                f"Camera permission status unrecognized; capture blocked. "
                f"Check System Settings → Privacy & Security → Camera and restart {target}."
            ),
            "camera_code": code,
            "permission_status": PermissionStatus.UNKNOWN.value,
            "finding_code": findings[0].code,
        }
    return {
        "error": "Camera unavailable. Refresh and choose a connected device.",
        "camera_code": code,
    }


def read_error_message(code: int) -> str:
    """Return the read-loop failure reason, preserving freeze/discontinuity copy."""
    if code == BRIDGE_READ_DISCONTINUITY:
        return "Camera time jumped. Restart for a fresh window."
    if code == BRIDGE_READ_INTERRUPTED:
        return "Camera interrupted or Mac woke from sleep. Restart for a fresh window."
    return "Camera disconnected. Reconnect and start again."


@dataclass(frozen=True)
class CameraUxSnapshot:
    readiness: Readiness
    permission_status: PermissionStatus
    status_label: str
    guidance: str
    note: str
    can_start: bool
    should_prompt: bool
    permission_pending: bool
    relaunch_required: bool
    finding_code: str | None
    sources: tuple[str, ...]
    report: PreflightReport


class CameraStatusController:
    """Pure state coordinator integrating preflight.py into the v2 Mac dashboard."""

    def __init__(
        self,
        env: HostEnvironment | None = None,
        permission: PermissionState | None = None,
        *,
        cameras: Sequence[CameraDevice] = (),
        selected_camera_id: str | None = None,
        watch_workflow: WatchWorkflow = WatchWorkflow.NONE,
        continuity_setup: ContinuitySetupState | None = None,
        usb_setup: UsbSetupState | None = None,
    ) -> None:
        self.env: HostEnvironment = env or HostEnvironment()
        self.permission: PermissionState = permission or PermissionState()
        self.permission_pending: bool = False
        self.cameras: tuple[CameraDevice, ...] = tuple(cameras)
        self.selected_camera_id: str | None = selected_camera_id
        self.refreshed: bool = bool(cameras)
        self.watch_workflow: WatchWorkflow = watch_workflow
        self.continuity_setup: ContinuitySetupState | None = continuity_setup
        self.usb_setup: UsbSetupState | None = usb_setup
        self.last_transition: TransitionResult | None = None

    def report(self) -> PreflightReport:
        return evaluate_preflight(
            PreflightInput(
                env=self.env,
                permission=self.permission,
                cameras=self.cameras,
                selected_camera_id=self.selected_camera_id,
                watch_workflow=self.watch_workflow,
                continuity_setup=self.continuity_setup,
                usb_setup=self.usb_setup,
            )
        )

    def _compat_blocker(self, report: PreflightReport):
        for finding in report.compatibility_findings:
            if finding.severity == Severity.BLOCKER:
                return finding
        return None

    def _sync_status(self, target_status: PermissionStatus) -> TransitionResult:
        if (
            self.permission.status == PermissionStatus.RESTRICTED
            and target_status not in (PermissionStatus.RESTRICTED, PermissionStatus.UNKNOWN)
        ):
            res = transition_permission(
                self.permission,
                PermissionEvent.RESTRICTION_REMOVED,
                synced_status=target_status,
            )
        else:
            res = transition_permission(
                self.permission,
                PermissionEvent.STATUS_SYNCED,
                synced_status=target_status,
            )
        self.permission = res.current
        self.last_transition = res
        return res

    def _revoke_consent(self) -> None:
        if self.permission.user_consented:
            res = transition_permission(self.permission, PermissionEvent.CONSENT_REVOKED)
            self.permission = res.current
            self.last_transition = res

    def can_start(self) -> bool:
        """Whether the idle Start button should allow initiating consent/capture."""
        compat = check_compatibility(self.env)
        if any(f.severity == Severity.BLOCKER for f in compat):
            return False
        if self.permission.relaunch_required:
            return False
        if self.permission.status in (
            PermissionStatus.DENIED,
            PermissionStatus.RESTRICTED,
            PermissionStatus.UNKNOWN,
        ):
            return False
        return True

    def snapshot(self, *, note_override: str | None = None) -> CameraUxSnapshot:
        rep = self.report()
        target = target_app_name(self.env)
        sources = tuple(s.source_id for s in rep.sources)
        perm_finding = rep.permission_findings[0] if rep.permission_findings else None
        finding_code = perm_finding.code if perm_finding else None

        blocker = self._compat_blocker(rep)
        if blocker is not None:
            status_label = (
                "Bridge missing" if blocker.code == "camera_bridge_missing" else "Compatibility blocked"
            )
            default_note = (
                DEFAULT_BRIDGE_MISSING_NOTE
                if blocker.code == "camera_bridge_missing"
                else (blocker.action or blocker.detail)
            )
            return CameraUxSnapshot(
                readiness=rep.readiness,
                permission_status=self.permission.status,
                status_label=status_label,
                guidance=blocker.title,
                note=note_override or default_note,
                can_start=False,
                should_prompt=False,
                permission_pending=False,
                relaunch_required=self.permission.relaunch_required,
                finding_code=blocker.code,
                sources=sources,
                report=rep,
            )

        if self.permission_pending:
            return CameraUxSnapshot(
                readiness=Readiness.NEEDS_ACTION,
                permission_status=self.permission.status,
                status_label="Permission pending",
                guidance=f"Allow camera access for {target} in the macOS prompt.",
                note=note_override or f"Permission pending. Allow {target} in the macOS prompt (no microphone access).",
                can_start=False,
                should_prompt=True,
                permission_pending=True,
                relaunch_required=False,
                finding_code="permission_ready_to_prompt",
                sources=sources,
                report=rep,
            )

        if self.permission.status == PermissionStatus.RESTRICTED:
            return CameraUxSnapshot(
                readiness=rep.readiness,
                permission_status=self.permission.status,
                status_label="Camera restricted",
                guidance="Restricted by Screen Time, parental controls, or MDM.",
                note=note_override or "Camera restricted by Screen Time, parental controls, or MDM (cannot toggle).",
                can_start=False,
                should_prompt=False,
                permission_pending=False,
                relaunch_required=False,
                finding_code=finding_code,
                sources=sources,
                report=rep,
            )

        if self.permission.status == PermissionStatus.UNKNOWN:
            return CameraUxSnapshot(
                readiness=rep.readiness,
                permission_status=self.permission.status,
                status_label="Permission unknown",
                guidance="Unrecognized camera permission; capture blocked.",
                note=note_override or "Camera permission unknown; capture blocked. Check Privacy settings & restart.",
                can_start=False,
                should_prompt=False,
                permission_pending=False,
                relaunch_required=False,
                finding_code=finding_code,
                sources=sources,
                report=rep,
            )

        if self.permission.status == PermissionStatus.DENIED:
            return CameraUxSnapshot(
                readiness=rep.readiness,
                permission_status=self.permission.status,
                status_label="Permission denied",
                guidance=f"Allow {target} in System Settings, then quit and reopen.",
                note=note_override or f"Camera denied. Enable {target} in System Settings → Camera, then quit & reopen.",
                can_start=False,
                should_prompt=False,
                permission_pending=False,
                relaunch_required=False,
                finding_code=finding_code,
                sources=sources,
                report=rep,
            )

        if self.permission.relaunch_required:
            return CameraUxSnapshot(
                readiness=rep.readiness,
                permission_status=self.permission.status,
                status_label="Restart required",
                guidance=f"Quit and reopen {target} to apply camera permission.",
                note=note_override or f"Permission changed. Quit and reopen {target}, then press I consent · Start.",
                can_start=False,
                should_prompt=False,
                permission_pending=False,
                relaunch_required=True,
                finding_code=finding_code,
                sources=sources,
                report=rep,
            )

        if self.permission.status == PermissionStatus.NOT_DETERMINED and self.permission.user_consented:
            return CameraUxSnapshot(
                readiness=rep.readiness,
                permission_status=self.permission.status,
                status_label="Permission pending",
                guidance=f"Allow camera access for {target} in the macOS prompt.",
                note=note_override or f"Permission pending. Allow {target} in the macOS prompt (no microphone access).",
                can_start=rep.can_prompt_for_camera,
                should_prompt=rep.can_prompt_for_camera,
                permission_pending=False,
                relaunch_required=False,
                finding_code=finding_code,
                sources=sources,
                report=rep,
            )

        if self.cameras:
            idle_guidance = "Press I consent · Start when alone."
            idle_note = DEFAULT_READY_NOTE
        else:
            idle_guidance = "Refresh to choose a camera."
            idle_note = DEFAULT_EMPTY_NOTE if self.refreshed else DEFAULT_IDLE_NOTE

        return CameraUxSnapshot(
            readiness=rep.readiness,
            permission_status=self.permission.status,
            status_label="Camera off",
            guidance=idle_guidance,
            note=note_override or idle_note,
            can_start=self.can_start(),
            should_prompt=False,
            permission_pending=False,
            relaunch_required=False,
            finding_code=finding_code,
            sources=sources,
            report=rep,
        )

    def apply_bridge_missing(self) -> CameraUxSnapshot:
        """Record that Camera.dylib failed to load."""
        self.permission_pending = False
        self._revoke_consent()
        self.env = replace(self.env, camera_bridge_present=False)
        return self.snapshot()

    def apply_refresh(
        self,
        devices: Sequence[tuple[str, str]],
        *,
        auth_code: int | None = None,
        cameras: Sequence[CameraDevice] | None = None,
    ) -> CameraUxSnapshot:
        """Apply discovered devices and optional non-prompting auth status code."""
        self.refreshed = True
        if not self.env.camera_bridge_present:
            self.env = replace(self.env, camera_bridge_present=True)
        if cameras is not None:
            self.cameras = tuple(cameras)
        else:
            self.cameras = tuple(
                CameraDevice(device_id=uid, name=name, kind=CameraKind.UNKNOWN)
                for uid, name in devices
            )
        valid_ids = {c.device_id for c in self.cameras}
        if self.selected_camera_id not in valid_ids:
            self.selected_camera_id = self.cameras[0].device_id if self.cameras else None
        if auth_code is not None:
            self._sync_status(status_from_bridge_code(auth_code))
        return self.snapshot()

    def select_camera(self, device_id: str | None) -> None:
        self.selected_camera_id = device_id

    def begin_start(
        self,
        selected_uid: str,
        *,
        auth_code: int | None = None,
    ) -> tuple[bool, CameraUxSnapshot]:
        """Evaluate consent + preflight when the user clicks I consent · Start."""
        if auth_code is not None:
            self._sync_status(status_from_bridge_code(auth_code))
        if not self.can_start():
            self.permission_pending = False
            return False, self.snapshot()
        self.selected_camera_id = selected_uid
        if not any(c.device_id == selected_uid for c in self.cameras):
            self.cameras = self.cameras + (
                CameraDevice(device_id=selected_uid, name=selected_uid, kind=CameraKind.UNKNOWN),
            )
        res = transition_permission(self.permission, PermissionEvent.CONSENT_GRANTED)
        self.permission = res.current
        self.last_transition = res
        rep = self.report()
        if rep.can_open_camera:
            self.permission_pending = False
            return True, self.snapshot(note_override=DEFAULT_LIVE_NOTE)
        if rep.can_prompt_for_camera:
            self.permission_pending = True
            return True, self.snapshot()
        self._revoke_consent()
        self.permission_pending = False
        return False, self.snapshot()

    def on_permission_pending(self) -> CameraUxSnapshot:
        """Record that capture is waiting on the one-time macOS camera prompt."""
        if self.permission.status != PermissionStatus.NOT_DETERMINED:
            self._sync_status(PermissionStatus.NOT_DETERMINED)
        self.permission_pending = True
        return self.snapshot()

    def on_first_frame(self) -> CameraUxSnapshot:
        """Record that the first camera frame arrived, completing any pending prompt."""
        if self.permission_pending or self.permission.status == PermissionStatus.NOT_DETERMINED:
            if not self.permission.user_consented:
                consent = transition_permission(self.permission, PermissionEvent.CONSENT_GRANTED)
                self.permission = consent.current
            if self.permission.status == PermissionStatus.NOT_DETERMINED:
                res = transition_permission(self.permission, PermissionEvent.REQUEST_GRANTED)
                self.permission = res.current
                self.last_transition = res
            self.permission_pending = False
        return self.snapshot(note_override=DEFAULT_LIVE_NOTE)

    def on_open_error(
        self,
        code: int | None,
        *,
        permission_status: str | None = None,
    ) -> CameraUxSnapshot:
        """Apply a capture open failure code (-1..-5) and return updated UX state."""
        self.permission_pending = False
        mapped: PermissionStatus | None = None
        if code in (
            BRIDGE_AUTH_DENIED,
            BRIDGE_AUTH_RESTRICTED,
            BRIDGE_AUTH_PENDING,
            BRIDGE_AUTH_UNKNOWN,
        ):
            mapped = status_from_bridge_code(code)
        elif permission_status is not None:
            try:
                mapped = PermissionStatus(permission_status)
            except ValueError:
                mapped = PermissionStatus.UNKNOWN

        if mapped == PermissionStatus.DENIED:
            if (
                self.permission.status == PermissionStatus.NOT_DETERMINED
                and self.permission.user_consented
            ):
                res = transition_permission(self.permission, PermissionEvent.REQUEST_DENIED)
            elif self.permission.status == PermissionStatus.AUTHORIZED:
                res = transition_permission(self.permission, PermissionEvent.SYSTEM_SETTINGS_REVOKED)
            else:
                res = transition_permission(
                    self.permission,
                    PermissionEvent.STATUS_SYNCED,
                    synced_status=PermissionStatus.DENIED,
                )
            self.permission = res.current
            self.last_transition = res
            self._revoke_consent()
            return self.snapshot()

        if mapped == PermissionStatus.RESTRICTED:
            res = transition_permission(self.permission, PermissionEvent.RESTRICTION_APPLIED)
            self.permission = res.current
            self.last_transition = res
            self._revoke_consent()
            return self.snapshot()

        if code == BRIDGE_AUTH_PENDING or mapped == PermissionStatus.NOT_DETERMINED:
            if self.permission.status != PermissionStatus.NOT_DETERMINED:
                self._sync_status(PermissionStatus.NOT_DETERMINED)
            self._revoke_consent()
            target = target_app_name(self.env)
            return self.snapshot(
                note_override=(
                    f"Permission still pending. Respond to the macOS prompt for {target}, "
                    "then press Start again."
                )
            )

        if mapped == PermissionStatus.UNKNOWN:
            self._sync_status(PermissionStatus.UNKNOWN)
            self._revoke_consent()
            return self.snapshot()

        self._revoke_consent()
        return self.snapshot(note_override="Camera unavailable. Refresh and choose a connected device.")

    def on_timeout(self) -> CameraUxSnapshot:
        """Handle startup timeout before first frame, distinguishing pending prompts."""
        was_pending = self.permission_pending
        self.permission_pending = False
        self._revoke_consent()
        if was_pending:
            target = target_app_name(self.env)
            return self.snapshot(
                note_override=(
                    f"Permission still pending. Respond to prompt or enable {target} "
                    "in System Settings & restart."
                )
            )
        return self.snapshot(note_override="Camera timed out. Reconnect and refresh.")

    def on_stop(self) -> CameraUxSnapshot:
        """Clear pending prompt and per-session consent while preserving OS state."""
        self.permission_pending = False
        self._revoke_consent()
        return self.snapshot()

    def on_reset(self) -> CameraUxSnapshot:
        """Reset session consent while preserving OS permission and restart state."""
        self.permission_pending = False
        self._revoke_consent()
        return self.snapshot()

    def apply_event(
        self,
        event: PermissionEvent,
        *,
        synced_status: PermissionStatus | str | None = None,
    ) -> tuple[TransitionResult, CameraUxSnapshot]:
        """Apply an injected pure PermissionEvent directly (for synthetic tests/hooks)."""
        res = transition_permission(self.permission, event, synced_status=synced_status)
        self.permission = res.current
        self.last_transition = res
        if event in (
            PermissionEvent.REQUEST_GRANTED,
            PermissionEvent.REQUEST_DENIED,
            PermissionEvent.SYSTEM_SETTINGS_ALLOWED,
            PermissionEvent.SYSTEM_SETTINGS_REVOKED,
            PermissionEvent.APP_RELAUNCHED,
            PermissionEvent.RESTRICTION_APPLIED,
            PermissionEvent.RESTRICTION_REMOVED,
            PermissionEvent.CONSENT_REVOKED,
        ):
            self.permission_pending = False
        return res, self.snapshot()

    def status_headline(self, *, live: bool, result: Mapping[str, Any]) -> str:
        """Return the Live Camera card status headline, preserving live/freeze labels."""
        if live:
            status = result.get("status")
            if status == "accepted" and result.get("bpm") is not None:
                raw_ws = result.get("window_seconds")
                short_win = (
                    isinstance(raw_ws, (int, float))
                    and not isinstance(raw_ws, bool)
                    and 0 < raw_ws < 20
                )
                if bool(result.get("early")) or short_win:
                    return "Early · provisional"
                if bool(result.get("masked")) or bool(result.get("provisional")):
                    return "Bridged · provisional"
            if status == "move_to_center":
                return "Center face"
            if status:
                return str(status)
            if self.permission_pending:
                return "Permission pending"
            return "Starting"
        return self.snapshot().status_label

    def guidance(
        self,
        *,
        live: bool,
        result: Mapping[str, Any],
        window_text: str | None = None,
    ) -> str:
        """Return concise Live Camera card guidance, preserving freeze protections."""
        if not live:
            snap = self.snapshot()
            if snap.status_label == "Camera off":
                return "Refresh to choose a camera."
            return snap.guidance
        status = result.get("status", "")
        if not status and self.permission_pending:
            return self.snapshot().guidance
        if status in ("stale", "frozen", "repeated_frame"):
            return "Waiting for fresh frames. Check the camera."
        if status == "accepted" and window_text is not None:
            return window_text
        if "multiple_faces" in status:
            return "Pause until you are alone."
        if status == "move_to_center":
            return "Move to the center of the frame."
        if "face" in status:
            return "Waiting for a face."
        if "gap" in status or "fps" in status:
            return "Check camera connection and frame rate."
        return "Waiting for clear frames."
