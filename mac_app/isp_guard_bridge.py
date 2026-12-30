"""Pure stdlib Python consumer bridge for CameraISPGuard.swift JSON status events.

Mirrors mac_app/camera_status.py conventions (pure stdlib, zero hardware,
AVFoundation, ctypes, or PySide6 dependencies) so MirrXor can parse ISP guard
telemetry fail-closed and surface a quiet status hint when Portrait Effect or
Studio Light is active.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any, Mapping


SUPPORTED_SCHEMA_VERSION = "1.0"
VALID_SEVERITIES = frozenset({"ok", "advisory", "warning", "degraded"})
VALID_DEVICE_CLASSES = frozenset({"built_in", "continuity", "external_uvc", "unknown"})
VIDEO_EFFECTS_UI_ACTION = "showSystemUserInterface(.videoEffects)"


@dataclass(frozen=True)
class ISPGuardBannerState:
    """UI-ready status projection for MirrXor preflight and live capture."""

    valid: bool
    schema_version: str
    device_id: str
    device_name: str
    device_class: str
    severity: str
    banner_visible: bool
    withhold_recommended: bool
    show_video_effects_button: bool
    system_ui_action: str | None
    headline: str
    guidance: str
    active_distorting_effects: tuple[str, ...]
    center_stage_disabled: bool
    cfr_locked: bool
    cfr_applied_fps: float | None
    cfr_strategy: str
    uvc_control_eligible: bool
    uvc_profile_name: str | None
    uvc_step_count: int
    hardware_awb_lock_claimed: bool
    downstream_awb_step_guard_required: bool
    info_plist_hint: str | None
    parse_error: str | None = None


def _fail_closed_state(error: str) -> ISPGuardBannerState:
    return ISPGuardBannerState(
        valid=False,
        schema_version="unknown",
        device_id="",
        device_name="",
        device_class="unknown",
        severity="warning",
        banner_visible=True,
        withhold_recommended=False,
        show_video_effects_button=False,
        system_ui_action=None,
        headline="Camera ISP status unavailable",
        guidance=f"Could not parse camera ISP status ({error}); keeping downstream AWB step guard active.",
        active_distorting_effects=(),
        center_stage_disabled=False,
        cfr_locked=False,
        cfr_applied_fps=None,
        cfr_strategy="unknown",
        uvc_control_eligible=False,
        uvc_profile_name=None,
        uvc_step_count=0,
        hardware_awb_lock_claimed=False,
        downstream_awb_step_guard_required=True,
        info_plist_hint=None,
        parse_error=error,
    )


def evaluate_isp_guard_event(payload: Mapping[str, Any] | str | bytes) -> ISPGuardBannerState:
    """Validate and project a CameraISPGuard.swift JSON event into MirrXor UI state."""
    if isinstance(payload, (str, bytes)):
        try:
            data = json.loads(payload)
        except Exception as exc:
            return _fail_closed_state(f"invalid_json: {exc}")
    elif isinstance(payload, Mapping):
        data = dict(payload)
    else:
        return _fail_closed_state("unsupported_payload_type")

    if not isinstance(data, dict):
        return _fail_closed_state("root_not_object")

    schema_version = data.get("schema_version")
    if schema_version != SUPPORTED_SCHEMA_VERSION:
        return _fail_closed_state(f"unsupported_schema_version:{schema_version}")

    severity = data.get("severity")
    device_class = data.get("device_class")
    if not isinstance(severity, str) or severity not in VALID_SEVERITIES:
        return _fail_closed_state(f"invalid_severity:{severity}")
    if not isinstance(device_class, str) or device_class not in VALID_DEVICE_CLASSES:
        return _fail_closed_state(f"invalid_device_class:{device_class}")

    effects = data.get("effects")
    cfr = data.get("cfr")
    uvc = data.get("uvc_contract")
    av_lock = data.get("avfoundation_lock")
    if not all(isinstance(section, Mapping) for section in (effects, cfr, uvc, av_lock)):
        return _fail_closed_state("missing_required_sections")

    raw_distorting = data.get("active_distorting_effects", [])
    if not isinstance(raw_distorting, list) or not all(isinstance(x, str) for x in raw_distorting):
        return _fail_closed_state("invalid_active_distorting_effects")
    distorting = tuple(raw_distorting)

    # Hard safety invariant: built-in Apple Silicon MacBooks and Continuity Camera
    # never claim guaranteed hardware AWB lock, and downstream AWB step guard stays on.
    downstream_required = True
    hardware_awb_lock_claimed = False
    if device_class == "external_uvc" and bool(uvc.get("hardware_awb_lock_guaranteed")):
        hardware_awb_lock_claimed = True

    studio_or_portrait = "studio_light" in distorting or "portrait_effect" in distorting
    withhold_recommended = severity == "degraded" or studio_or_portrait
    should_prompt_ui = bool(data.get("should_prompt_video_effects_ui"))
    system_ui_action = data.get("system_ui_action") if should_prompt_ui else None
    banner_visible = severity in ("advisory", "warning", "degraded") or should_prompt_ui

    if studio_or_portrait:
        headline = "Turn off Studio Light / Portrait in Video Effects"
    elif distorting:
        headline = "Turn off active macOS Video Effects"
    elif severity == "warning":
        headline = "Camera capture hygiene warning"
    elif severity == "advisory":
        headline = "Camera capture advisory"
    else:
        headline = "Camera hygiene ready"

    applied_fps_raw = cfr.get("applied_fps")
    applied_fps = (
        float(applied_fps_raw)
        if isinstance(applied_fps_raw, (int, float))
        and not isinstance(applied_fps_raw, bool)
        and applied_fps_raw == applied_fps_raw
        and abs(applied_fps_raw) != float("inf")
        else None
    )
    lock_seq = uvc.get("lock_sequence")
    uvc_step_count = len(lock_seq) if isinstance(lock_seq, list) else 0

    return ISPGuardBannerState(
        valid=True,
        schema_version=schema_version,
        device_id=str(data.get("device_id", "")),
        device_name=str(data.get("device_name", "")),
        device_class=device_class,
        severity=severity,
        banner_visible=banner_visible,
        withhold_recommended=withhold_recommended,
        show_video_effects_button=should_prompt_ui and system_ui_action == VIDEO_EFFECTS_UI_ACTION,
        system_ui_action=str(system_ui_action) if system_ui_action else None,
        headline=headline,
        guidance=str(data.get("user_guidance", "")),
        active_distorting_effects=distorting,
        center_stage_disabled=bool(effects.get("center_stage_disabled_programmatically")),
        cfr_locked=bool(cfr.get("is_locked")),
        cfr_applied_fps=applied_fps,
        cfr_strategy=str(cfr.get("strategy", "unknown")),
        uvc_control_eligible=bool(uvc.get("uvc_control_eligible")),
        uvc_profile_name=(
            str(uvc.get("known_profile_name"))
            if uvc.get("known_profile_name") is not None
            else None
        ),
        uvc_step_count=uvc_step_count,
        hardware_awb_lock_claimed=hardware_awb_lock_claimed,
        downstream_awb_step_guard_required=downstream_required,
        info_plist_hint=(
            str(data.get("info_plist_hint"))
            if data.get("info_plist_hint") is not None
            else None
        ),
        parse_error=None,
    )


def quiet_effects_hint(state: ISPGuardBannerState | None) -> str | None:
    """Return a quiet, single-line status hint only when Portrait or Studio Light is active."""
    if state is None or not state.valid:
        return None
    has_portrait = "portrait_effect" in state.active_distorting_effects
    has_studio = "studio_light" in state.active_distorting_effects
    if has_portrait and has_studio:
        return "Portrait & Studio Light active · turn off in Control Center → Video Effects for steadier color"
    if has_studio:
        return "Studio Light active · turn off in Control Center → Video Effects for steadier color"
    if has_portrait:
        return "Portrait Effect active · turn off in Control Center → Video Effects for steadier color"
    return None
