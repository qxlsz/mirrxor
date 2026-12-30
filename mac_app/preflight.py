"""Offline Mac preflight for MirrXor camera readiness.

Pure injected states only: this module never enumerates devices, never queries
the host OS or hardware, never imports AVFoundation/ctypes/subprocess/os/sys,
and never requests camera access.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Mapping, Sequence


class Readiness(str, Enum):
    READY = "ready"
    NEEDS_ACTION = "needs_action"
    BLOCKED = "blocked"


class Severity(str, Enum):
    OK = "ok"
    INFO = "info"
    WARNING = "warning"
    ACTION = "action"
    BLOCKER = "blocker"


class PermissionStatus(str, Enum):
    NOT_DETERMINED = "not_determined"
    AUTHORIZED = "authorized"
    DENIED = "denied"
    RESTRICTED = "restricted"
    UNKNOWN = "unknown"


class PermissionEvent(str, Enum):
    CONSENT_GRANTED = "consent_granted"
    CONSENT_REVOKED = "consent_revoked"
    REQUEST_GRANTED = "request_granted"
    REQUEST_DENIED = "request_denied"
    SYSTEM_SETTINGS_ALLOWED = "system_settings_allowed"
    SYSTEM_SETTINGS_REVOKED = "system_settings_revoked"
    APP_RELAUNCHED = "app_relaunched"
    RESTRICTION_APPLIED = "restriction_applied"
    RESTRICTION_REMOVED = "restriction_removed"
    STATUS_SYNCED = "status_synced"


class RunMode(str, Enum):
    BUNDLED_APP = "bundled_app"
    SOURCE_RUN = "source_run"


class CameraKind(str, Enum):
    BUILT_IN = "built_in"
    USB = "usb"
    CONTINUITY = "continuity"
    UNKNOWN = "unknown"


class MacFormFactor(str, Enum):
    LAPTOP = "laptop"
    IMAC = "imac"
    DESKTOP_NO_CAMERA = "desktop_no_camera"
    UNKNOWN = "unknown"


class WatchWorkflow(str, Enum):
    NONE = "none"
    MANUAL_OR_CSV = "manual_or_csv"
    LIVE_RELAY_SAME_IPHONE = "live_relay_same_iphone"
    LIVE_RELAY_SEPARATE_IPHONE = "live_relay_separate_iphone"


@dataclass(frozen=True)
class AppleSource:
    source_id: str
    title: str
    url: str
    publisher: str
    scope: str

    def to_dict(self) -> dict[str, str]:
        return {
            "source_id": self.source_id,
            "title": self.title,
            "url": self.url,
            "publisher": self.publisher,
            "scope": self.scope,
        }


APPLE_SOURCES: Mapping[str, AppleSource] = {
    "av_auth_status": AppleSource(
        source_id="av_auth_status",
        title="AVAuthorizationStatus",
        url="https://developer.apple.com/documentation/avfoundation/avauthorizationstatus",
        publisher="Apple Developer Documentation",
        scope="Defines notDetermined, restricted, denied, and authorized states (macOS 10.14+).",
    ),
    "av_auth_for_media": AppleSource(
        source_id="av_auth_for_media",
        title="AVCaptureDevice.authorizationStatus(for:)",
        url="https://developer.apple.com/documentation/avfoundation/avcapturedevice/authorizationstatus(for:)",
        publisher="Apple Developer Documentation",
        scope="Reads current video/audio capture authorization status without prompting.",
    ),
    "av_request_access": AppleSource(
        source_id="av_request_access",
        title="AVCaptureDevice.requestAccess(for:completionHandler:)",
        url="https://developer.apple.com/documentation/avfoundation/avcapturedevice/requestaccess(for:completionhandler:)",
        publisher="Apple Developer Documentation",
        scope="Prompts once when status is notDetermined; calls handler immediately otherwise.",
    ),
    "av_auth_request_macos": AppleSource(
        source_id="av_auth_request_macos",
        title="Requesting authorization for media capture on macOS",
        url="https://developer.apple.com/documentation/avfoundation/requesting-authorization-for-media-capture-on-macos",
        publisher="Apple Developer Documentation",
        scope="macOS camera authorization workflow and Info.plist requirement.",
    ),
    "plist_camera_usage": AppleSource(
        source_id="plist_camera_usage",
        title="NSCameraUsageDescription",
        url="https://developer.apple.com/documentation/bundleresources/information-property-list/nscamerausagedescription",
        publisher="Apple Developer Documentation",
        scope="Required Info.plist privacy message; omission terminates capture apps on macOS.",
    ),
    "av_device_builtin": AppleSource(
        source_id="av_device_builtin",
        title="AVCaptureDevice.DeviceType.builtInWideAngleCamera",
        url="https://developer.apple.com/documentation/avfoundation/avcapturedevice/devicetype/builtinwideanglecamera",
        publisher="Apple Developer Documentation",
        scope="Built-in wide-angle camera discovery type.",
    ),
    "av_device_external": AppleSource(
        source_id="av_device_external",
        title="AVCaptureDevice.DeviceType.external",
        url="https://developer.apple.com/documentation/avfoundation/avcapturedevice/devicetype/external",
        publisher="Apple Developer Documentation",
        scope="External camera discovery type (macOS 14.0+, replacing deprecated externalUnknown).",
    ),
    "av_device_continuity": AppleSource(
        source_id="av_device_continuity",
        title="AVCaptureDevice.DeviceType.continuityCamera",
        url="https://developer.apple.com/documentation/avfoundation/avcapturedevice/devicetype/continuitycamera",
        publisher="Apple Developer Documentation",
        scope="Dedicated Continuity Camera discovery type (macOS 14.0+ / iOS 17.0+) and opt-in plist key.",
    ),
    "av_supporting_continuity": AppleSource(
        source_id="av_supporting_continuity",
        title="Supporting Continuity Camera in your macOS app",
        url="https://developer.apple.com/documentation/avfoundation/supporting-continuity-camera-in-your-macos-app",
        publisher="Apple Developer Documentation",
        scope="Continuity Camera discovery, NSCameraUseContinuityCameraDeviceType, and video effects.",
    ),
    "support_camera_privacy": AppleSource(
        source_id="support_camera_privacy",
        title="Control access to the camera on Mac",
        url="https://support.apple.com/guide/mac-help/mchlf6d108da/mac",
        publisher="Apple Support (macOS User Guide)",
        scope="System Settings -> Privacy & Security -> Camera toggle and quit-and-reopen behavior.",
    ),
    "support_apple_silicon": AppleSource(
        source_id="support_apple_silicon",
        title="Mac computers with Apple silicon",
        url="https://support.apple.com/en-us/116943",
        publisher="Apple Support",
        scope="Identifies Apple silicon (arm64) Macs required by native arm64/Metal builds.",
    ),
    "support_continuity_camera": AppleSource(
        source_id="support_continuity_camera",
        title="Continuity Camera: Use iPhone as a webcam for Mac",
        url="https://support.apple.com/en-us/102546",
        publisher="Apple Support",
        scope="Continuity Camera requirements (macOS 13+, iOS 16+, iPhone XR+, 2FA, Wi-Fi/BT, hotspot, USB trust, mounting, effects).",
    ),
    "support_allow_accessories": AppleSource(
        source_id="support_allow_accessories",
        title="Allow accessories to connect to your Mac",
        url="https://support.apple.com/en-us/102282",
        publisher="Apple Support",
        scope="Apple silicon laptop USB/Thunderbolt accessory approval in Privacy & Security.",
    ),
    "support_legacy_camera": AppleSource(
        source_id="support_legacy_camera",
        title="If you can't use your camera or video output device after updating to macOS Sonoma 14.1",
        url="https://support.apple.com/en-us/108387",
        publisher="Apple Support",
        scope="macOS 14.1+ deprecation of legacy DAL camera plugins in favor of CoreMediaIO Camera Extensions.",
    ),
}

VIDEO_EFFECT_LABELS: Mapping[str, str] = {
    "center_stage": "Center Stage",
    "portrait": "Portrait",
    "studio_light": "Studio Light",
    "reactions": "Reactions",
    "desk_view": "Desk View",
}


@dataclass(frozen=True)
class CheckFinding:
    code: str
    category: str
    severity: Severity
    title: str
    detail: str
    action: str | None = None
    sources: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "category": self.category,
            "severity": self.severity.value,
            "title": self.title,
            "detail": self.detail,
            "action": self.action,
            "sources": list(self.sources),
        }


@dataclass(frozen=True)
class HostEnvironment:
    arch: str = "arm64"
    rosetta_translated: bool = False
    macos_version: str | tuple[int, ...] | None = "15.0"
    metal_available: bool = True
    camera_bridge_present: bool = True
    run_mode: RunMode = RunMode.BUNDLED_APP
    host_app_name: str = "MirrXor"
    has_camera_usage_description: bool = True
    has_continuity_plist_key: bool = True
    mac_form_factor: MacFormFactor = MacFormFactor.UNKNOWN
    minimum_macos: tuple[int, int] = (15, 0)


@dataclass(frozen=True)
class PermissionState:
    status: PermissionStatus = PermissionStatus.NOT_DETERMINED
    user_consented: bool = False
    relaunch_required: bool = False
    prompt_attempted: bool = False
    last_event: PermissionEvent | None = None
    history: tuple[str, ...] = ()


@dataclass(frozen=True)
class TransitionResult:
    previous: PermissionState
    current: PermissionState
    event: PermissionEvent
    accepted: bool
    reason: str
    guidance: str
    sources: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "event": self.event.value,
            "accepted": self.accepted,
            "reason": self.reason,
            "guidance": self.guidance,
            "previous_status": self.previous.status.value,
            "current_status": self.current.status.value,
            "user_consented": self.current.user_consented,
            "relaunch_required": self.current.relaunch_required,
            "sources": list(self.sources),
        }


@dataclass(frozen=True)
class CameraDevice:
    device_id: str
    name: str
    kind: CameraKind
    connected: bool = True
    suspended: bool = False
    continuity_transport: str | None = None
    active_video_effects: tuple[str, ...] = ()
    legacy_dal_plugin: bool = False


@dataclass(frozen=True)
class ContinuitySetupState:
    ios_version: str | tuple[int, ...] | None = None
    iphone_supported_model: bool | None = None
    same_apple_account_2fa: bool | None = None
    continuity_setting_enabled: bool | None = None
    wifi_and_bluetooth_on: bool | None = None
    hotspot_or_internet_sharing_on: bool | None = None
    iphone_locked_and_mounted: bool | None = None
    near_mac: bool | None = None
    usb_connected: bool = False
    usb_trusted: bool | None = None


@dataclass(frozen=True)
class UsbSetupState:
    cable_or_hub_connected: bool | None = None
    accessory_approval_pending: bool = False
    uvc_or_camera_extension: bool | None = None
    legacy_dal_driver_suspected: bool = False


@dataclass(frozen=True)
class CameraChoiceOption:
    kind: CameraKind
    label: str
    avfoundation_device_type: str
    best_for: str
    setup_steps: tuple[str, ...]
    tradeoffs: tuple[str, ...]
    sources: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "label": self.label,
            "avfoundation_device_type": self.avfoundation_device_type,
            "best_for": self.best_for,
            "setup_steps": list(self.setup_steps),
            "tradeoffs": list(self.tradeoffs),
            "sources": list(self.sources),
        }


@dataclass(frozen=True)
class CameraAdvice:
    selected_camera_id: str | None
    recommended_camera_id: str | None
    usable_camera_ids: tuple[str, ...]
    findings: tuple[CheckFinding, ...]
    guide: tuple[CameraChoiceOption, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "selected_camera_id": self.selected_camera_id,
            "recommended_camera_id": self.recommended_camera_id,
            "usable_camera_ids": list(self.usable_camera_ids),
            "findings": [f.to_dict() for f in self.findings],
            "guide": [g.to_dict() for g in self.guide],
        }


@dataclass(frozen=True)
class PreflightInput:
    env: HostEnvironment
    permission: PermissionState
    cameras: tuple[CameraDevice, ...] = ()
    selected_camera_id: str | None = None
    preferred_kind: CameraKind | None = None
    watch_workflow: WatchWorkflow = WatchWorkflow.NONE
    continuity_setup: ContinuitySetupState | None = None
    usb_setup: UsbSetupState | None = None


@dataclass(frozen=True)
class PreflightReport:
    readiness: Readiness
    can_prompt_for_camera: bool
    can_open_camera: bool
    compatibility_findings: tuple[CheckFinding, ...]
    permission_findings: tuple[CheckFinding, ...]
    camera_advice: CameraAdvice
    next_steps: tuple[str, ...]
    sources: tuple[AppleSource, ...]

    @property
    def all_findings(self) -> tuple[CheckFinding, ...]:
        return (
            self.compatibility_findings
            + self.permission_findings
            + self.camera_advice.findings
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "readiness": self.readiness.value,
            "can_prompt_for_camera": self.can_prompt_for_camera,
            "can_open_camera": self.can_open_camera,
            "compatibility_findings": [f.to_dict() for f in self.compatibility_findings],
            "permission_findings": [f.to_dict() for f in self.permission_findings],
            "camera_advice": self.camera_advice.to_dict(),
            "next_steps": list(self.next_steps),
            "sources": [s.to_dict() for s in self.sources],
        }


def parse_version(value: str | Sequence[int] | None) -> tuple[int, int, int] | None:
    """Parse an injected OS version string or integer tuple into (major, minor, patch)."""
    if value is None:
        return None
    parts: list[int] = []
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        tokens = cleaned.split(".")
        if not 1 <= len(tokens) <= 3:
            return None
        for token in tokens:
            if not token.isdigit():
                return None
            parts.append(int(token))
    elif isinstance(value, (tuple, list)):
        if not 1 <= len(value) <= 3:
            return None
        for item in value:
            if isinstance(item, bool) or not isinstance(item, int) or item < 0:
                return None
            parts.append(item)
    else:
        return None
    while len(parts) < 3:
        parts.append(0)
    return (parts[0], parts[1], parts[2])


def _coerce_permission_status(value: Any) -> PermissionStatus:
    if isinstance(value, PermissionStatus):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        mapping = {
            "not_determined": PermissionStatus.NOT_DETERMINED,
            "notdetermined": PermissionStatus.NOT_DETERMINED,
            "authorized": PermissionStatus.AUTHORIZED,
            "denied": PermissionStatus.DENIED,
            "restricted": PermissionStatus.RESTRICTED,
        }
        return mapping.get(normalized, PermissionStatus.UNKNOWN)
    return PermissionStatus.UNKNOWN


def _coerce_camera_kind(value: Any) -> CameraKind:
    if isinstance(value, CameraKind):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        mapping = {
            "built_in": CameraKind.BUILT_IN,
            "builtin": CameraKind.BUILT_IN,
            "builtinwideanglecamera": CameraKind.BUILT_IN,
            "usb": CameraKind.USB,
            "external": CameraKind.USB,
            "continuity": CameraKind.CONTINUITY,
            "continuitycamera": CameraKind.CONTINUITY,
        }
        return mapping.get(normalized, CameraKind.UNKNOWN)
    return CameraKind.UNKNOWN


def _append_history(state: PermissionState, entry: str) -> tuple[str, ...]:
    return state.history + (entry,)


def transition_permission(
    state: PermissionState,
    event: PermissionEvent,
    *,
    synced_status: PermissionStatus | str | None = None,
) -> TransitionResult:
    """Apply a pure state transition to an injected macOS camera PermissionState."""
    status = _coerce_permission_status(state.status)
    normalized_state = replace(state, status=status) if status != state.status else state

    if event == PermissionEvent.CONSENT_GRANTED:
        nxt = replace(
            normalized_state,
            user_consented=True,
            last_event=event,
            history=_append_history(normalized_state, f"{status.value}:consent_granted"),
        )
        if status == PermissionStatus.NOT_DETERMINED:
            guidance = (
                "Consent recorded. The app may now call AVCaptureDevice.requestAccess(for: .video) "
                "to show the one-time macOS camera permission prompt."
            )
            sources = ("av_auth_status", "av_request_access", "av_auth_request_macos")
        elif status == PermissionStatus.AUTHORIZED and not nxt.relaunch_required:
            guidance = "Consent recorded and camera access is authorized."
            sources = ("av_auth_status",)
        elif status == PermissionStatus.AUTHORIZED and nxt.relaunch_required:
            guidance = "Consent recorded, but quit and reopen the app so macOS applies the System Settings change."
            sources = ("support_camera_privacy",)
        elif status == PermissionStatus.DENIED:
            guidance = "Consent recorded, but macOS camera access is denied. Enable it in System Settings and reopen."
            sources = ("av_auth_status", "support_camera_privacy")
        elif status == PermissionStatus.RESTRICTED:
            guidance = "Consent recorded, but camera access is restricted by device policy or parental controls."
            sources = ("av_auth_status",)
        else:
            guidance = "Consent recorded, but authorization status is unrecognized; capture remains blocked."
            sources = ("av_auth_status",)
        return TransitionResult(
            previous=normalized_state,
            current=nxt,
            event=event,
            accepted=True,
            reason="Explicit session consent enabled.",
            guidance=guidance,
            sources=sources,
        )

    if event == PermissionEvent.CONSENT_REVOKED:
        nxt = replace(
            normalized_state,
            user_consented=False,
            last_event=event,
            history=_append_history(normalized_state, f"{status.value}:consent_revoked"),
        )
        return TransitionResult(
            previous=normalized_state,
            current=nxt,
            event=event,
            accepted=True,
            reason="Session consent cleared.",
            guidance="Do not prompt for camera access or open a capture device until consent is granted again.",
            sources=("av_auth_request_macos",),
        )

    if event in (PermissionEvent.REQUEST_GRANTED, PermissionEvent.REQUEST_DENIED):
        if not normalized_state.user_consented:
            return TransitionResult(
                previous=normalized_state,
                current=normalized_state,
                event=event,
                accepted=False,
                reason="Cannot run requestAccess before explicit user consent.",
                guidance="Wait for explicit user consent before requesting macOS camera access.",
                sources=("av_request_access", "av_auth_request_macos"),
            )
        if status != PermissionStatus.NOT_DETERMINED:
            return TransitionResult(
                previous=normalized_state,
                current=normalized_state,
                event=event,
                accepted=False,
                reason=f"requestAccess prompt only transitions from not_determined, not {status.value}.",
                guidance=(
                    "macOS will not re-prompt once a choice has been recorded; "
                    "handle denied in System Settings and restricted as policy-blocked."
                ),
                sources=("av_auth_status", "av_request_access", "support_camera_privacy"),
            )
        target = (
            PermissionStatus.AUTHORIZED
            if event == PermissionEvent.REQUEST_GRANTED
            else PermissionStatus.DENIED
        )
        nxt = replace(
            normalized_state,
            status=target,
            relaunch_required=False,
            prompt_attempted=True,
            last_event=event,
            history=_append_history(normalized_state, f"not_determined->{target.value}:{event.value}"),
        )
        if target == PermissionStatus.AUTHORIZED:
            return TransitionResult(
                previous=normalized_state,
                current=nxt,
                event=event,
                accepted=True,
                reason="User granted camera permission in the macOS prompt.",
                guidance="Camera access is authorized for the active session.",
                sources=("av_auth_status", "av_request_access"),
            )
        return TransitionResult(
            previous=normalized_state,
            current=nxt,
            event=event,
            accepted=True,
            reason="User denied camera permission in the macOS prompt.",
            guidance=(
                "Open System Settings -> Privacy & Security -> Camera, enable the app "
                "(or Terminal/Python for a source run), then quit and reopen."
            ),
            sources=("av_auth_status", "av_request_access", "support_camera_privacy"),
        )

    if event == PermissionEvent.SYSTEM_SETTINGS_ALLOWED:
        if status == PermissionStatus.RESTRICTED:
            return TransitionResult(
                previous=normalized_state,
                current=normalized_state,
                event=event,
                accepted=False,
                reason="Cannot enable camera access in System Settings while restricted by policy.",
                guidance="Camera access is locked by Screen Time or MDM profile; contact the device administrator.",
                sources=("av_auth_status", "support_camera_privacy"),
            )
        if status == PermissionStatus.UNKNOWN:
            return TransitionResult(
                previous=normalized_state,
                current=normalized_state,
                event=event,
                accepted=False,
                reason="Cannot apply System Settings toggle from unknown authorization state.",
                guidance="Sync a recognized AVAuthorizationStatus before continuing.",
                sources=("av_auth_status",),
            )
        if status == PermissionStatus.AUTHORIZED and not normalized_state.relaunch_required:
            return TransitionResult(
                previous=normalized_state,
                current=normalized_state,
                event=event,
                accepted=True,
                reason="Camera access was already authorized.",
                guidance="No relaunch needed; camera permission is already active.",
                sources=("av_auth_status",),
            )
        nxt = replace(
            normalized_state,
            status=PermissionStatus.AUTHORIZED,
            relaunch_required=True,
            last_event=event,
            history=_append_history(normalized_state, f"{status.value}->authorized:settings_allowed"),
        )
        return TransitionResult(
            previous=normalized_state,
            current=nxt,
            event=event,
            accepted=True,
            reason="Camera permission enabled in System Settings while app is running.",
            guidance="Quit and reopen the app (or host Terminal/Python) so macOS applies the updated camera permission.",
            sources=("support_camera_privacy", "av_auth_status"),
        )

    if event == PermissionEvent.SYSTEM_SETTINGS_REVOKED:
        if status == PermissionStatus.RESTRICTED:
            return TransitionResult(
                previous=normalized_state,
                current=normalized_state,
                event=event,
                accepted=False,
                reason="Restricted state is controlled by policy, not a user System Settings toggle.",
                guidance="Camera remains restricted by system policy.",
                sources=("av_auth_status",),
            )
        if status == PermissionStatus.UNKNOWN:
            return TransitionResult(
                previous=normalized_state,
                current=normalized_state,
                event=event,
                accepted=False,
                reason="Cannot revoke from unknown authorization state.",
                guidance="Sync a recognized AVAuthorizationStatus before continuing.",
                sources=("av_auth_status",),
            )
        nxt = replace(
            normalized_state,
            status=PermissionStatus.DENIED,
            relaunch_required=False,
            last_event=event,
            history=_append_history(normalized_state, f"{status.value}->denied:settings_revoked"),
        )
        return TransitionResult(
            previous=normalized_state,
            current=nxt,
            event=event,
            accepted=True,
            reason="Camera permission revoked in System Settings.",
            guidance="Stop any active capture. Re-enable in System Settings -> Privacy & Security -> Camera and reopen.",
            sources=("support_camera_privacy", "av_auth_status"),
        )

    if event == PermissionEvent.APP_RELAUNCHED:
        nxt = replace(
            normalized_state,
            user_consented=False,
            relaunch_required=False,
            last_event=event,
            history=_append_history(normalized_state, f"{status.value}:app_relaunched"),
        )
        if status == PermissionStatus.AUTHORIZED:
            guidance = "Relaunch complete. Camera access is authorized; wait for explicit session consent before starting."
        elif status == PermissionStatus.DENIED:
            guidance = "Relaunch complete, but camera access is still denied in System Settings."
        elif status == PermissionStatus.RESTRICTED:
            guidance = "Relaunch complete, but camera access remains restricted by policy."
        elif status == PermissionStatus.NOT_DETERMINED:
            guidance = "Relaunch complete. Permission is not determined; grant consent to trigger the one-time prompt."
        else:
            guidance = "Relaunch complete, but permission status is unknown; capture remains blocked."
        return TransitionResult(
            previous=normalized_state,
            current=nxt,
            event=event,
            accepted=True,
            reason="Application relaunched; pending relaunch cleared and session consent reset.",
            guidance=guidance,
            sources=("support_camera_privacy", "av_auth_status"),
        )

    if event == PermissionEvent.RESTRICTION_APPLIED:
        nxt = replace(
            normalized_state,
            status=PermissionStatus.RESTRICTED,
            relaunch_required=False,
            last_event=event,
            history=_append_history(normalized_state, f"{status.value}->restricted:restriction_applied"),
        )
        return TransitionResult(
            previous=normalized_state,
            current=nxt,
            event=event,
            accepted=True,
            reason="Device policy or parental control restricted camera access.",
            guidance="Capture is blocked; the user cannot override restricted camera access in System Settings.",
            sources=("av_auth_status",),
        )

    if event == PermissionEvent.RESTRICTION_REMOVED:
        if status != PermissionStatus.RESTRICTED:
            return TransitionResult(
                previous=normalized_state,
                current=normalized_state,
                event=event,
                accepted=False,
                reason=f"Cannot remove restriction from non-restricted status {status.value}.",
                guidance="No restriction was active.",
                sources=("av_auth_status",),
            )
        target = (
            _coerce_permission_status(synced_status)
            if synced_status is not None
            else PermissionStatus.NOT_DETERMINED
        )
        if target == PermissionStatus.RESTRICTED:
            return TransitionResult(
                previous=normalized_state,
                current=normalized_state,
                event=event,
                accepted=False,
                reason="Synced status after restriction removal cannot remain restricted.",
                guidance="Supply the post-restriction OS status (not_determined, denied, or authorized).",
                sources=("av_auth_status",),
            )
        nxt = replace(
            normalized_state,
            status=target,
            relaunch_required=False,
            last_event=event,
            history=_append_history(normalized_state, f"restricted->{target.value}:restriction_removed"),
        )
        return TransitionResult(
            previous=normalized_state,
            current=nxt,
            event=event,
            accepted=True,
            reason=f"Camera restriction lifted; status is now {target.value}.",
            guidance="Re-run preflight checks before opening a camera.",
            sources=("av_auth_status",),
        )

    if event == PermissionEvent.STATUS_SYNCED:
        target = _coerce_permission_status(synced_status)
        needs_relaunch = normalized_state.relaunch_required or (
            status == PermissionStatus.DENIED and target == PermissionStatus.AUTHORIZED
        )
        if target != PermissionStatus.AUTHORIZED:
            needs_relaunch = False
        nxt = replace(
            normalized_state,
            status=target,
            relaunch_required=needs_relaunch,
            last_event=event,
            history=_append_history(normalized_state, f"{status.value}->{target.value}:status_synced"),
        )
        guidance = (
            "Permission changed from denied to authorized while running; quit and reopen before capture."
            if needs_relaunch
            else f"Synchronized injected authorization status: {target.value}."
        )
        return TransitionResult(
            previous=normalized_state,
            current=nxt,
            event=event,
            accepted=True,
            reason=f"Synchronized OS authorization status to {target.value}.",
            guidance=guidance,
            sources=("av_auth_for_media", "av_auth_status"),
        )

    return TransitionResult(
        previous=normalized_state,
        current=normalized_state,
        event=event,
        accepted=False,
        reason=f"Unsupported permission event: {event}.",
        guidance="No state transition applied.",
        sources=("av_auth_status",),
    )


def check_compatibility(env: HostEnvironment) -> tuple[CheckFinding, ...]:
    """Check injected Mac hardware, macOS version, Metal, bridge, and plist compatibility."""
    findings: list[CheckFinding] = []
    arch = (env.arch or "").strip().lower()

    if env.rosetta_translated:
        findings.append(
            CheckFinding(
                code="rosetta_translation",
                category="hardware",
                severity=Severity.BLOCKER,
                title="Running under Rosetta translation instead of native Apple Silicon",
                detail=(
                    f"Injected process architecture '{arch or 'unknown'}' is Rosetta-translated. "
                    "MirrXor requires native arm64 execution for Camera.dylib and MLX Metal."
                ),
                action="Launch the native arm64 MirrXor.app build or native arm64 Python 3.13 without Rosetta.",
                sources=("support_apple_silicon",),
            )
        )
    elif arch != "arm64":
        findings.append(
            CheckFinding(
                code="unsupported_architecture",
                category="hardware",
                severity=Severity.BLOCKER,
                title="Apple Silicon (arm64) Mac required",
                detail=(
                    f"Injected CPU architecture is '{arch or 'unknown'}'. "
                    "MirrXor.app and its MLX Metal ranker target arm64 Apple silicon Macs only."
                ),
                action="Use a Mac with Apple silicon (M-series) rather than an Intel-based Mac.",
                sources=("support_apple_silicon",),
            )
        )
    else:
        findings.append(
            CheckFinding(
                code="apple_silicon_ok",
                category="hardware",
                severity=Severity.OK,
                title="Apple Silicon (arm64) architecture supported",
                detail="Native arm64 matches the MirrXor target architecture.",
                sources=("support_apple_silicon",),
            )
        )

    parsed_os = parse_version(env.macos_version)
    min_major, min_minor = env.minimum_macos
    if parsed_os is None:
        findings.append(
            CheckFinding(
                code="macos_version_unknown",
                category="os",
                severity=Severity.BLOCKER,
                title="macOS version missing or invalid",
                detail=(
                    f"Could not parse injected macOS version {env.macos_version!r}. "
                    "Failing closed because MirrXor targets macOS 15.0 or newer."
                ),
                action=f"Confirm the Mac runs macOS {min_major}.{min_minor} or newer.",
                sources=("av_device_continuity",),
            )
        )
    elif (parsed_os[0], parsed_os[1]) < (min_major, min_minor):
        extra = ""
        if parsed_os[0] < 14:
            extra = (
                " macOS versions prior to 14.0 also lack AVCaptureDevice.DeviceType.external "
                "and .continuityCamera used by Camera.swift."
            )
        findings.append(
            CheckFinding(
                code="macos_too_old",
                category="os",
                severity=Severity.BLOCKER,
                title=f"macOS {min_major}.{min_minor} or newer required",
                detail=(
                    f"Injected macOS version {parsed_os[0]}.{parsed_os[1]}.{parsed_os[2]} is below "
                    f"Bundle LSMinimumSystemVersion {min_major}.{min_minor}.{extra}"
                ),
                action=f"Upgrade to macOS {min_major}.{min_minor} (Sequoia) or newer on an Apple silicon Mac.",
                sources=("av_device_external", "av_device_continuity"),
            )
        )
    else:
        findings.append(
            CheckFinding(
                code="macos_version_ok",
                category="os",
                severity=Severity.OK,
                title=f"macOS {parsed_os[0]}.{parsed_os[1]} meets minimum requirement",
                detail=(
                    f"Meets LSMinimumSystemVersion {min_major}.{min_minor} and supports modern "
                    "AVFoundation .builtInWideAngleCamera, .external, and .continuityCamera discovery."
                ),
                sources=("av_device_builtin", "av_device_external", "av_device_continuity"),
            )
        )

    if not env.metal_available:
        findings.append(
            CheckFinding(
                code="metal_unavailable",
                category="hardware",
                severity=Severity.BLOCKER,
                title="Metal GPU unavailable",
                detail="MLX requires Metal GPU support on Apple silicon to execute the frozen ranker.",
                action="Run directly on an Apple silicon Mac session with Metal enabled (not a headless VM lacking Metal).",
                sources=("support_apple_silicon",),
            )
        )
    else:
        findings.append(
            CheckFinding(
                code="metal_ok",
                category="hardware",
                severity=Severity.OK,
                title="Metal GPU available",
                detail="Injected environment reports Metal support for local MLX inference.",
                sources=("support_apple_silicon",),
            )
        )

    if not env.camera_bridge_present:
        findings.append(
            CheckFinding(
                code="camera_bridge_missing",
                category="bundle",
                severity=Severity.BLOCKER,
                title="Native Camera.dylib bridge missing",
                detail="MirrXor requires the compiled arm64 AVFoundation bridge (Camera.dylib) to list or read cameras.",
                action="Rebuild locally with mac_app/Build.command or restore the private MirrXor.app bundle.",
                sources=("av_auth_request_macos",),
            )
        )

    if env.run_mode == RunMode.BUNDLED_APP:
        if not env.has_camera_usage_description:
            findings.append(
                CheckFinding(
                    code="missing_camera_usage_description",
                    category="bundle",
                    severity=Severity.BLOCKER,
                    title="Missing NSCameraUsageDescription in Info.plist",
                    detail=(
                        "macOS terminates bundled apps that check or request camera access without "
                        "NSCameraUsageDescription in Info.plist."
                    ),
                    action="Ensure the app bundle includes NSCameraUsageDescription and rebuild the bundle.",
                    sources=("plist_camera_usage", "av_auth_request_macos"),
                )
            )
        if not env.has_continuity_plist_key:
            findings.append(
                CheckFinding(
                    code="missing_continuity_plist_key",
                    category="bundle",
                    severity=Severity.WARNING,
                    title="Missing NSCameraUseContinuityCameraDeviceType in Info.plist",
                    detail=(
                        "Without NSCameraUseContinuityCameraDeviceType=True, macOS 14+ Continuity Camera "
                        "discovery via .continuityCamera may warn or omit iPhone cameras."
                    ),
                    action="Include NSCameraUseContinuityCameraDeviceType: True in the app bundle before using Continuity Camera.",
                    sources=("av_device_continuity", "av_supporting_continuity"),
                )
            )
    else:
        host_label = (env.host_app_name or "Terminal or Python").strip()
        findings.append(
            CheckFinding(
                code="source_run_tcc_host",
                category="bundle",
                severity=Severity.INFO,
                title=f"Source run attributes camera permission to {host_label}",
                detail=(
                    f"When launching from source, macOS records camera permission under the launching host "
                    f"({host_label}) rather than MirrXor.app. MirrXor never requests microphone access."
                ),
                action=f"If camera access is denied, check {host_label} in System Settings -> Privacy & Security -> Camera.",
                sources=("support_camera_privacy", "av_auth_request_macos"),
            )
        )

    return tuple(findings)


def check_permission(
    state: PermissionState,
    env: HostEnvironment,
) -> tuple[tuple[CheckFinding, ...], bool, bool]:
    """Evaluate injected permission state. Returns (findings, can_prompt, can_open)."""
    status = _coerce_permission_status(state.status)
    target_app = (
        "MirrXor"
        if env.run_mode == RunMode.BUNDLED_APP
        else (env.host_app_name or "Terminal or Python").strip()
    )

    if status == PermissionStatus.RESTRICTED:
        return (
            (
                CheckFinding(
                    code="permission_restricted",
                    category="permission",
                    severity=Severity.BLOCKER,
                    title="Camera access is restricted by system policy",
                    detail=(
                        "AVAuthorizationStatus.restricted means Screen Time, parental controls, or an "
                        "MDM configuration profile blocks camera access. The user cannot override this via prompt or System Settings."
                    ),
                    action="Use an unrestricted Mac account or ask the device administrator to allow camera access.",
                    sources=("av_auth_status", "support_camera_privacy"),
                ),
            ),
            False,
            False,
        )

    if status == PermissionStatus.UNKNOWN:
        return (
            (
                CheckFinding(
                    code="permission_unknown",
                    category="permission",
                    severity=Severity.BLOCKER,
                    title="Camera authorization status is unrecognized",
                    detail="Injected AVAuthorizationStatus is not one of not_determined, authorized, denied, or restricted. Failing closed.",
                    action="Inspect the injected authorization state before attempting camera access.",
                    sources=("av_auth_status",),
                ),
            ),
            False,
            False,
        )

    if status == PermissionStatus.DENIED:
        return (
            (
                CheckFinding(
                    code="permission_denied",
                    category="permission",
                    severity=Severity.ACTION,
                    title=f"Camera access is denied for {target_app}",
                    detail=(
                        "AVAuthorizationStatus.denied persists across calls; macOS will not display the "
                        "system permission dialog again."
                    ),
                    action=(
                        f"Open System Settings -> Privacy & Security -> Camera, enable {target_app}, "
                        f"then quit and reopen {target_app}."
                    ),
                    sources=("av_auth_status", "av_request_access", "support_camera_privacy"),
                ),
            ),
            False,
            False,
        )

    if status == PermissionStatus.NOT_DETERMINED:
        if not state.user_consented:
            return (
                (
                    CheckFinding(
                        code="permission_awaiting_consent",
                        category="permission",
                        severity=Severity.ACTION,
                        title="Waiting for explicit consent before requesting camera access",
                        detail=(
                            "AVAuthorizationStatus.notDetermined has not been prompted yet. "
                            "MirrXor must never request camera access until the user consents."
                        ),
                        action="Confirm you are alone and give explicit consent (I consent -> Start) to trigger the one-time macOS prompt.",
                        sources=("av_auth_status", "av_request_access", "av_auth_request_macos"),
                    ),
                ),
                False,
                False,
            )
        return (
            (
                CheckFinding(
                    code="permission_ready_to_prompt",
                    category="permission",
                    severity=Severity.ACTION,
                    title="Ready for one-time macOS camera permission prompt",
                    detail=(
                        "Consent is granted and AVAuthorizationStatus is notDetermined. "
                        "Calling AVCaptureDevice.requestAccess(for: .video) will show the system dialog."
                    ),
                    action=f"Allow camera access for {target_app} when macOS prompts. No microphone permission is requested.",
                    sources=("av_auth_status", "av_request_access", "av_auth_request_macos"),
                ),
            ),
            True,
            False,
        )

    # AUTHORIZED
    if state.relaunch_required:
        return (
            (
                CheckFinding(
                    code="permission_relaunch_required",
                    category="permission",
                    severity=Severity.ACTION,
                    title=f"Quit and reopen {target_app} to apply camera permission",
                    detail=(
                        "Camera access was enabled in System Settings while the app was already running. "
                        "macOS commonly requires a quit-and-reopen before capture succeeds."
                    ),
                    action=f"Quit {target_app} completely and reopen it, then consent to start.",
                    sources=("support_camera_privacy", "av_auth_status"),
                ),
            ),
            False,
            False,
        )

    if not state.user_consented:
        return (
            (
                CheckFinding(
                    code="consent_required_before_capture",
                    category="permission",
                    severity=Severity.ACTION,
                    title="OS camera access is authorized; waiting for session consent",
                    detail=(
                        "AVAuthorizationStatus.authorized is active, but capture remains stopped "
                        "until explicit per-session consent is given."
                    ),
                    action="Ensure you are alone in even light and press I consent -> Start.",
                    sources=("av_auth_status",),
                ),
            ),
            False,
            False,
        )

    return (
        (
            CheckFinding(
                code="permission_authorized",
                category="permission",
                severity=Severity.OK,
                title=f"Camera access authorized for {target_app}",
                detail="AVAuthorizationStatus.authorized and explicit session consent are both satisfied.",
                sources=("av_auth_status",),
            ),
        ),
        False,
        True,
    )


def camera_choice_guide(
    form_factor: MacFormFactor = MacFormFactor.UNKNOWN,
    watch_workflow: WatchWorkflow = WatchWorkflow.NONE,
) -> tuple[CameraChoiceOption, ...]:
    """Return structured camera-choice help for built-in, USB, and Continuity cameras."""
    builtin_note = (
        "Not available on Mac Studio, Mac mini, or Mac Pro desktops without an external display camera."
        if form_factor == MacFormFactor.DESKTOP_NO_CAMERA
        else "Zero extra cabling on MacBook Air, MacBook Pro, and iMac; keep the lid open (clamshell mode suspends it)."
    )
    continuity_watch_note = (
        "Conflicts with running Watch Reference live relay on the same iPhone (Continuity requires the iPhone locked; live relay requires it in front). Use manual entry, post-stop CSV, or a separate camera."
        if watch_workflow == WatchWorkflow.LIVE_RELAY_SAME_IPHONE
        else "Continuity requires the iPhone locked, so pair Watch readings via manual entry or post-stop CSV (or run live relay on a separate iPhone)."
    )
    return (
        CameraChoiceOption(
            kind=CameraKind.BUILT_IN,
            label="Built-in Mac camera",
            avfoundation_device_type="AVCaptureDevice.DeviceType.builtInWideAngleCamera",
            best_for="Fastest setup on Apple silicon laptops and iMacs, and compatible with iPhone Watch live relay.",
            setup_steps=(
                "Keep the Mac lid open and lens unobstructed in even frontal light.",
                "Click Refresh and select the built-in camera by name.",
                "Turn off macOS Video Effects (Center Stage, Portrait, Studio Light, Reactions) in the menu bar Video menu during rPPG sessions.",
            ),
            tradeoffs=(
                builtin_note,
                "Fixed angle at screen height; adjust seat or lighting rather than relying on Center Stage cropping.",
                "Actual rPPG accuracy on a given sensor and lighting setup remains unverified until tested against an independent reference.",
            ),
            sources=("av_device_builtin", "support_camera_privacy"),
        ),
        CameraChoiceOption(
            kind=CameraKind.USB,
            label="USB external camera (UVC / Camera Extension)",
            avfoundation_device_type="AVCaptureDevice.DeviceType.external",
            best_for="Mac Studio / Mac mini / Mac Pro desktops, stable wired capture, and concurrent Watch live relay on iPhone.",
            setup_steps=(
                "Connect a standard USB Video Class (UVC) camera or a camera with a modern CoreMediaIO Camera Extension directly to the Mac (avoid unpowered hubs if frames drop).",
                "On Apple silicon Mac laptops, unlock the Mac and click Allow if macOS asks to allow the USB accessory to connect.",
                "Click Refresh, pick the USB camera by name, and turn off macOS Video Effects in the menu bar Video menu.",
            ),
            tradeoffs=(
                "Avoids wireless dropouts and frees your iPhone for Watch Reference live relay.",
                "Legacy DAL camera plugins stopped working in macOS 14.1+; update vendor software to a Camera Extension or use standard UVC hardware.",
                "Camera optics, auto-exposure, and compression vary by model; real accuracy on people is untested.",
            ),
            sources=("av_device_external", "support_allow_accessories", "support_legacy_camera"),
        ),
        CameraChoiceOption(
            kind=CameraKind.CONTINUITY,
            label="Continuity Camera (iPhone wireless or USB)",
            avfoundation_device_type="AVCaptureDevice.DeviceType.continuityCamera",
            best_for="Desktop Macs without a built-in camera (such as Mac Studio or Mac mini) when a dedicated USB webcam is unavailable.",
            setup_steps=(
                "Use an iPhone XR or later (iOS 16+; iOS 17+ recommended for .continuityCamera) signed in to the same Apple Account with two-factor authentication.",
                "On iPhone, enable Settings -> General -> AirPlay & Continuity -> Continuity Camera, keep Wi-Fi and Bluetooth on, and turn off Personal Hotspot and Mac Internet Sharing.",
                "Lock the iPhone and mount it steadily nearby with its rear cameras facing you (landscape recommended). For USB tethering, tap Trust on iPhone and Allow accessory on Mac.",
                "Click Refresh, choose the iPhone camera, and turn off Center Stage, Portrait, Studio Light, and Reactions in the macOS Video menu.",
            ),
            tradeoffs=(
                "USB-tethered Continuity charges the iPhone and avoids wireless interference; wireless can drop if Wi-Fi/Bluetooth or Hotspot settings conflict.",
                continuity_watch_note,
                "Unlocking or moving the iPhone pauses/disconnects the feed, which stops MirrXor capture and discards the current 20-second window.",
            ),
            sources=(
                "support_continuity_camera",
                "av_device_continuity",
                "av_supporting_continuity",
                "support_allow_accessories",
            ),
        ),
    )


def _diagnose_usb_setup(
    setup: UsbSetupState | None,
    env: HostEnvironment,
) -> list[CheckFinding]:
    if setup is None:
        return []
    findings: list[CheckFinding] = []
    if setup.cable_or_hub_connected is False:
        findings.append(
            CheckFinding(
                code="usb_not_connected",
                category="camera_usb",
                severity=Severity.ACTION,
                title="USB camera cable or hub is disconnected",
                detail="The injected USB state reports no active physical USB connection.",
                action="Connect the USB webcam directly to the Mac with a data-capable cable, then click Refresh.",
                sources=("av_device_external",),
            )
        )
    if setup.accessory_approval_pending:
        findings.append(
            CheckFinding(
                code="usb_accessory_approval_pending",
                category="camera_usb",
                severity=Severity.ACTION,
                title="Approve the USB camera accessory on Apple silicon",
                detail=(
                    "On Apple silicon Mac laptops, macOS restricts new USB/Thunderbolt accessories until "
                    "approved; denied accessories may draw power without sending video data."
                ),
                action=(
                    "Unlock the Mac and click Allow on the accessory prompt, or review "
                    "System Settings -> Privacy & Security -> Security -> Allow accessories to connect, then Refresh."
                ),
                sources=("support_allow_accessories",),
            )
        )
    if setup.legacy_dal_driver_suspected or setup.uvc_or_camera_extension is False:
        findings.append(
            CheckFinding(
                code="usb_legacy_dal_plugin",
                category="camera_usb",
                severity=Severity.ACTION,
                title="Legacy camera plugin blocked on macOS 14.1 and newer",
                detail=(
                    "macOS 14.1+ disabled legacy DAL camera plugins in favor of sandboxed CoreMediaIO "
                    "Camera Extensions that preserve the green camera privacy indicator."
                ),
                action=(
                    "Update the camera manufacturer's software to a macOS Camera Extension or switch to a "
                    "standard plug-and-play UVC webcam rather than disabling macOS privacy protections."
                ),
                sources=("support_legacy_camera", "av_device_external"),
            )
        )
    return findings


def _diagnose_continuity_setup(
    setup: ContinuitySetupState | None,
    env: HostEnvironment,
) -> list[CheckFinding]:
    if setup is None:
        return []
    findings: list[CheckFinding] = []
    ios_ver = parse_version(setup.ios_version) if setup.ios_version is not None else None
    if setup.ios_version is not None and ios_ver is None:
        findings.append(
            CheckFinding(
                code="continuity_ios_version_invalid",
                category="camera_continuity",
                severity=Severity.ACTION,
                title="iPhone iOS version could not be verified",
                detail=f"Injected iOS version {setup.ios_version!r} is malformed.",
                action="Confirm the iPhone runs iOS 16 or newer (iOS 17+ recommended for .continuityCamera).",
                sources=("support_continuity_camera", "av_device_continuity"),
            )
        )
    elif ios_ver is not None and ios_ver[0] < 16:
        findings.append(
            CheckFinding(
                code="continuity_ios_too_old",
                category="camera_continuity",
                severity=Severity.ACTION,
                title="Continuity Camera requires iOS 16 or later",
                detail=f"Injected iOS version {ios_ver[0]}.{ios_ver[1]} does not support Continuity Camera.",
                action="Update the iPhone to iOS 16 or later (iOS 17+ recommended), or use a USB or built-in camera.",
                sources=("support_continuity_camera", "av_device_continuity"),
            )
        )
    elif ios_ver is not None and ios_ver[0] == 16:
        findings.append(
            CheckFinding(
                code="continuity_ios16_device_type_note",
                category="camera_continuity",
                severity=Severity.WARNING,
                title="iOS 16 detected; iOS 17+ aligns with AVCaptureDevice.DeviceType.continuityCamera",
                detail="Apple introduced Continuity Camera in iOS 16, and the dedicated .continuityCamera device type API in macOS 14 / iOS 17.",
                action="If the iPhone does not appear in MirrXor, update iOS to 17 or newer or use a USB webcam.",
                sources=("support_continuity_camera", "av_device_continuity"),
            )
        )

    if setup.iphone_supported_model is False:
        findings.append(
            CheckFinding(
                code="continuity_unsupported_iphone",
                category="camera_continuity",
                severity=Severity.ACTION,
                title="iPhone XR or later required for Continuity Camera",
                detail="Injected iPhone model does not meet Apple's Continuity Camera hardware requirement.",
                action="Use an iPhone XR or later, or switch to a built-in or USB camera.",
                sources=("support_continuity_camera",),
            )
        )

    if setup.same_apple_account_2fa is False:
        findings.append(
            CheckFinding(
                code="continuity_apple_account_mismatch",
                category="camera_continuity",
                severity=Severity.ACTION,
                title="Sign both Mac and iPhone into the same Apple Account with 2FA",
                detail="Continuity Camera requires the same Apple Account with two-factor authentication on both devices.",
                action="Verify both devices share one Apple Account with two-factor authentication enabled, then Refresh.",
                sources=("support_continuity_camera",),
            )
        )

    if setup.continuity_setting_enabled is False:
        findings.append(
            CheckFinding(
                code="continuity_setting_disabled",
                category="camera_continuity",
                severity=Severity.ACTION,
                title="Enable Continuity Camera in iPhone Settings",
                detail="Continuity Camera is currently disabled on the iPhone.",
                action="On iPhone, open Settings -> General -> AirPlay & Continuity -> Continuity Camera and turn it on.",
                sources=("support_continuity_camera",),
            )
        )

    if not setup.usb_connected:
        if setup.wifi_and_bluetooth_on is False:
            findings.append(
                CheckFinding(
                    code="continuity_wireless_radios_off",
                    category="camera_continuity",
                    severity=Severity.ACTION,
                    title="Turn on Wi-Fi and Bluetooth on both Mac and iPhone",
                    detail="Wireless Continuity Camera requires both Wi-Fi and Bluetooth active on both devices.",
                    action="Enable Wi-Fi and Bluetooth on Mac and iPhone, or connect the iPhone with a USB cable.",
                    sources=("support_continuity_camera",),
                )
            )
        if setup.hotspot_or_internet_sharing_on is True:
            findings.append(
                CheckFinding(
                    code="continuity_hotspot_conflict",
                    category="camera_continuity",
                    severity=Severity.ACTION,
                    title="Turn off Personal Hotspot and Mac Internet Sharing",
                    detail="Wireless Continuity Camera does not work while the iPhone shares cellular Personal Hotspot or the Mac shares its internet connection.",
                    action="Disable Personal Hotspot on iPhone and Internet Sharing on Mac (or connect via USB), then Refresh.",
                    sources=("support_continuity_camera",),
                )
            )
        if setup.near_mac is False:
            findings.append(
                CheckFinding(
                    code="continuity_out_of_range",
                    category="camera_continuity",
                    severity=Severity.ACTION,
                    title="Move iPhone closer to the Mac",
                    detail="Wireless Continuity Camera requires the iPhone to be nearby (within about 10 meters / 30 feet).",
                    action="Place and mount the iPhone near the Mac, then click Refresh.",
                    sources=("support_continuity_camera",),
                )
            )
    else:
        if setup.usb_trusted is False:
            findings.append(
                CheckFinding(
                    code="continuity_usb_untrusted",
                    category="camera_continuity",
                    severity=Severity.ACTION,
                    title="Trust this Mac on the USB-connected iPhone",
                    detail="USB Continuity Camera requires tapping Trust on the iPhone and approving any Mac accessory prompt.",
                    action="Unlock the iPhone briefly, tap Trust This Computer (and Allow on Mac if prompted), then lock and mount the iPhone and Refresh.",
                    sources=("support_continuity_camera", "support_allow_accessories"),
                )
            )

    if setup.iphone_locked_and_mounted is False:
        findings.append(
            CheckFinding(
                code="continuity_not_locked_mounted",
                category="camera_continuity",
                severity=Severity.ACTION,
                title="Lock and mount the iPhone facing you",
                detail="Continuity Camera expects a locked, stationary iPhone with rear cameras facing you (landscape for automatic selection).",
                action="Lock the iPhone, mount it stably with rear cameras facing you unobstructed, and click Refresh.",
                sources=("support_continuity_camera",),
            )
        )

    if env.run_mode == RunMode.BUNDLED_APP and not env.has_continuity_plist_key:
        findings.append(
            CheckFinding(
                code="continuity_missing_plist_opt_in",
                category="camera_continuity",
                severity=Severity.WARNING,
                title="App bundle lacks NSCameraUseContinuityCameraDeviceType",
                detail="Continuity Camera discovery on macOS 14+ expects NSCameraUseContinuityCameraDeviceType in Info.plist.",
                action="Rebuild with NSCameraUseContinuityCameraDeviceType enabled in the app bundle.",
                sources=("av_device_continuity", "av_supporting_continuity"),
            )
        )
    return findings


def _camera_rank_key(
    cam: CameraDevice,
    preferred_kind: CameraKind | None,
    watch_workflow: WatchWorkflow,
) -> tuple[int, int, int, str]:
    kind = _coerce_camera_kind(cam.kind)
    preferred_penalty = 0 if (preferred_kind is not None and kind == preferred_kind) else 1
    watch_penalty = (
        1
        if (watch_workflow == WatchWorkflow.LIVE_RELAY_SAME_IPHONE and kind == CameraKind.CONTINUITY)
        else 0
    )
    if kind == CameraKind.USB:
        base_rank = 0
    elif kind == CameraKind.BUILT_IN:
        base_rank = 1
    elif kind == CameraKind.CONTINUITY:
        base_rank = 2 if (cam.continuity_transport or "").lower() == "usb" else 3
    else:
        base_rank = 4
    effects_penalty = 1 if cam.active_video_effects else 0
    return (watch_penalty, preferred_penalty, base_rank * 2 + effects_penalty, cam.device_id)


def evaluate_cameras(inp: PreflightInput) -> CameraAdvice:
    """Evaluate injected camera list, selection, Watch conflicts, and setup checklists."""
    findings: list[CheckFinding] = []
    guide = camera_choice_guide(inp.env.mac_form_factor, inp.watch_workflow)

    usable: list[CameraDevice] = []
    by_id: dict[str, CameraDevice] = {}
    for cam in inp.cameras:
        by_id[cam.device_id] = cam
        if cam.connected and not cam.suspended and not cam.legacy_dal_plugin:
            usable.append(cam)

    # Always run explicit setup diagnostics if the caller injected them.
    findings.extend(_diagnose_usb_setup(inp.usb_setup, inp.env))
    findings.extend(_diagnose_continuity_setup(inp.continuity_setup, inp.env))

    recommended: CameraDevice | None = None
    if usable:
        ranked = sorted(
            usable,
            key=lambda c: _camera_rank_key(c, inp.preferred_kind, inp.watch_workflow),
        )
        recommended = ranked[0]

    selected_id = inp.selected_camera_id
    selected_cam = by_id.get(selected_id) if selected_id is not None else None

    if not inp.cameras:
        if inp.env.mac_form_factor == MacFormFactor.DESKTOP_NO_CAMERA:
            detail = (
                "No cameras were reported. Desktop Macs such as Mac Studio, Mac mini, and Mac Pro "
                "have no built-in camera and require a USB webcam, display camera, or Continuity Camera."
            )
            action = "Connect a UVC USB webcam or set up an iPhone via Continuity Camera, then click Refresh."
            sources = ("av_device_external", "support_continuity_camera")
        else:
            detail = "No cameras were reported in the injected device list."
            action = "Connect a USB camera, check your built-in camera (open lid if closed), or lock and mount an iPhone for Continuity Camera, then Refresh."
            sources = ("av_device_builtin", "av_device_external", "support_continuity_camera")
        findings.append(
            CheckFinding(
                code="no_cameras_available",
                category="camera",
                severity=Severity.ACTION,
                title="No usable camera detected",
                detail=detail,
                action=action,
                sources=sources,
            )
        )
    elif not usable:
        findings.append(
            CheckFinding(
                code="all_cameras_unavailable",
                category="camera",
                severity=Severity.ACTION,
                title="Listed cameras are disconnected, suspended, or blocked",
                detail="Every injected camera entry is currently disconnected, suspended, or flagged as a legacy DAL plugin.",
                action="Reconnect the USB camera, open the laptop lid, lock and mount the Continuity iPhone, or replace legacy DAL software, then Refresh.",
                sources=("support_continuity_camera", "support_legacy_camera"),
            )
        )
    elif selected_id is not None and selected_cam is None:
        findings.append(
            CheckFinding(
                code="selected_camera_missing",
                category="camera",
                severity=Severity.ACTION,
                title="Selected camera is no longer in the device list",
                detail=f"Camera ID '{selected_id}' was not found among injected devices.",
                action=(
                    f"Click Refresh and select '{recommended.name}' (or another connected camera)."
                    if recommended
                    else "Click Refresh and choose a connected camera."
                ),
                sources=("av_device_external", "av_device_continuity"),
            )
        )
    elif selected_cam is not None:
        kind = _coerce_camera_kind(selected_cam.kind)
        if selected_cam.legacy_dal_plugin:
            findings.append(
                CheckFinding(
                    code="selected_camera_legacy_dal",
                    category="camera",
                    severity=Severity.ACTION,
                    title=f"Selected camera '{selected_cam.name}' uses a legacy DAL plugin",
                    detail="macOS 14.1+ disables legacy DAL camera plugins.",
                    action="Install a modern Camera Extension update from the vendor or switch to a built-in, UVC USB, or Continuity camera.",
                    sources=("support_legacy_camera",),
                )
            )
        elif not selected_cam.connected:
            findings.append(
                CheckFinding(
                    code="selected_camera_disconnected",
                    category="camera",
                    severity=Severity.ACTION,
                    title=f"Selected camera '{selected_cam.name}' is disconnected",
                    detail="MirrXor stops capture when the active camera disconnects.",
                    action="Reconnect the camera, click Refresh, and re-select it before starting.",
                    sources=("av_device_external", "support_continuity_camera"),
                )
            )
        elif selected_cam.suspended:
            hint = (
                "Lock and mount the iPhone with its rear cameras facing you."
                if kind == CameraKind.CONTINUITY
                else "Open the Mac lid if in clamshell mode or close other apps holding exclusive camera state."
            )
            findings.append(
                CheckFinding(
                    code="selected_camera_suspended",
                    category="camera",
                    severity=Severity.ACTION,
                    title=f"Selected camera '{selected_cam.name}' is currently suspended",
                    detail="A suspended camera cannot deliver continuous 30 fps frames for a 20-second rPPG window.",
                    action=hint,
                    sources=("support_continuity_camera", "av_device_builtin"),
                )
            )
        else:
            findings.append(
                CheckFinding(
                    code="selected_camera_ready",
                    category="camera",
                    severity=Severity.OK,
                    title=f"Selected camera '{selected_cam.name}' ({kind.value}) is connected",
                    detail="Device is present and ready in the injected camera inventory.",
                    sources=(
                        "av_device_builtin"
                        if kind == CameraKind.BUILT_IN
                        else "av_device_external"
                        if kind == CameraKind.USB
                        else "av_device_continuity"
                        if kind == CameraKind.CONTINUITY
                        else "av_device_external",
                    ),
                )
            )
    else:
        # Usable cameras exist, none explicitly selected yet.
        assert recommended is not None
        findings.append(
            CheckFinding(
                code="camera_selection_needed",
                category="camera",
                severity=Severity.ACTION,
                title="Choose a camera before starting",
                detail=(
                    f"{len(usable)} usable camera(s) available. Recommended default for connection/workflow stability: "
                    f"'{recommended.name}' ({_coerce_camera_kind(recommended.kind).value})."
                ),
                action=f"Select '{recommended.name}' (or your preferred camera) in the camera picker.",
                sources=("av_device_builtin", "av_device_external", "av_device_continuity"),
            )
        )

    # Check rPPG-specific Video Effects and Watch-relay interactions on the active/recommended camera.
    active_cam = selected_cam if (selected_cam in usable) else recommended
    if active_cam is not None:
        active_kind = _coerce_camera_kind(active_cam.kind)
        if active_cam.active_video_effects:
            named = ", ".join(
                VIDEO_EFFECT_LABELS.get(eff.lower(), eff) for eff in active_cam.active_video_effects
            )
            findings.append(
                CheckFinding(
                    code="video_effects_active",
                    category="camera",
                    severity=Severity.WARNING,
                    title=f"Turn off macOS Video Effects ({named}) for optical pulse sampling",
                    detail=(
                        "Effects such as Center Stage, Portrait, Studio Light, and Reactions pan, crop, blur, "
                        "or relight the face, which can disturb forehead/cheek RGB stability."
                    ),
                    action="Click the green Video menu icon in the macOS menu bar while active and turn off all video effects.",
                    sources=("support_continuity_camera", "av_supporting_continuity"),
                )
            )
        if (
            inp.watch_workflow == WatchWorkflow.LIVE_RELAY_SAME_IPHONE
            and active_kind == CameraKind.CONTINUITY
        ):
            alt_non_continuity = [
                c for c in usable if _coerce_camera_kind(c.kind) != CameraKind.CONTINUITY
            ]
            if alt_non_continuity:
                action = (
                    f"Switch to '{alt_non_continuity[0].name}' ({_coerce_camera_kind(alt_non_continuity[0].kind).value}) "
                    "for Watch Reference live relay, or use manual entry / post-stop CSV with Continuity Camera."
                )
            else:
                action = (
                    "Connect a USB camera (or use a Mac built-in camera) for Watch live relay, "
                    "or keep Continuity Camera and import Watch readings by manual entry or post-stop CSV."
                )
            findings.append(
                CheckFinding(
                    code="continuity_watch_relay_conflict",
                    category="camera_choice",
                    severity=Severity.WARNING,
                    title="Same iPhone cannot run Continuity Camera and foreground Watch live relay together",
                    detail=(
                        "Continuity Camera requires the iPhone to remain locked and mounted, while Watch Reference "
                        "live relay requires keeping the iPhone app in the foreground."
                    ),
                    action=action,
                    sources=("support_continuity_camera",),
                )
            )

    return CameraAdvice(
        selected_camera_id=selected_id,
        recommended_camera_id=recommended.device_id if recommended else None,
        usable_camera_ids=tuple(c.device_id for c in usable),
        findings=tuple(findings),
        guide=guide,
    )


def evaluate_preflight(inp: PreflightInput) -> PreflightReport:
    """Evaluate complete offline Mac preflight from pure injected state."""
    compat = check_compatibility(inp.env)
    perm_findings, can_prompt, can_open_perm = check_permission(inp.permission, inp.env)
    cam_advice = evaluate_cameras(inp)

    all_findings = compat + perm_findings + cam_advice.findings
    has_blocker = any(f.severity == Severity.BLOCKER for f in all_findings)
    has_action = any(f.severity == Severity.ACTION for f in all_findings)

    if has_blocker:
        readiness = Readiness.BLOCKED
    elif has_action:
        readiness = Readiness.NEEDS_ACTION
    else:
        readiness = Readiness.READY

    # Never permit prompting or opening a camera if compatibility has a hard blocker.
    compat_blocked = any(f.severity == Severity.BLOCKER for f in compat)
    selected_usable = (
        inp.selected_camera_id is not None
        and inp.selected_camera_id in cam_advice.usable_camera_ids
    )
    final_can_prompt = bool(can_prompt and not compat_blocked)
    final_can_open = bool(
        can_open_perm
        and not compat_blocked
        and selected_usable
        and readiness == Readiness.READY
    )

    next_steps: list[str] = []
    for severity in (Severity.BLOCKER, Severity.ACTION, Severity.WARNING):
        for finding in all_findings:
            if finding.severity == severity and finding.action and finding.action not in next_steps:
                next_steps.append(finding.action)

    cited_ids: list[str] = []
    for finding in all_findings:
        for sid in finding.sources:
            if sid in APPLE_SOURCES and sid not in cited_ids:
                cited_ids.append(sid)
    for opt in cam_advice.guide:
        for sid in opt.sources:
            if sid in APPLE_SOURCES and sid not in cited_ids:
                cited_ids.append(sid)

    return PreflightReport(
        readiness=readiness,
        can_prompt_for_camera=final_can_prompt,
        can_open_camera=final_can_open,
        compatibility_findings=compat,
        permission_findings=perm_findings,
        camera_advice=cam_advice,
        next_steps=tuple(next_steps),
        sources=tuple(APPLE_SOURCES[sid] for sid in cited_ids),
    )
