"""Standalone in-memory session quality summary for Mac camera capture.

Pure Python standard library plus constants/types from ``mac_app.camera_status``
and ``mac_app.preflight``. Never imports hardware, camera, GUI, clock, network,
or persistence modules, and never writes to disk.

Privacy and non-persistence contract:
- Processes existing Mac capture events (``PulseDecoder.push`` results,
  ``capture.py`` IPC payloads, ``app.py`` lifecycle/stop reasons, and
  ``CameraUxSnapshot`` / ``PreflightReport`` states) strictly in memory.
- Never stores, returns, or persists frames, pixel buffers, ROIs, optical
  traces, model scores, device IDs, device names, host names, user IDs, BPM
  values, reading IDs, or wall/monotonic timestamps in any summary.
- Active-run time is partitioned exactly across seven mutually exclusive
  categories: ``fresh_reading``, ``warmup``, ``camera_loss``,
  ``missed_detection``, ``lost_frames``, ``quality_abstention``, and
  ``unavailable``.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from typing import Any, Iterable, Mapping

from .camera_status import (
    BRIDGE_AUTH_DENIED,
    BRIDGE_AUTH_NOT_DETERMINED,
    BRIDGE_AUTH_PENDING,
    BRIDGE_AUTH_RESTRICTED,
    BRIDGE_AUTH_UNKNOWN,
    BRIDGE_OPEN_UNAVAILABLE,
    CameraUxSnapshot,
)
from .preflight import PermissionStatus, PreflightReport, Readiness, Severity

# Timing thresholds aligned with Camera.swift, macpulse/decoder.py,
# mac_app/app.py, and mac_app/session.py.
MAX_FRAME_GAP_SECONDS: float = 0.55
MAX_FRESH_AGE_SECONDS: float = 1.6
NOMINAL_FPS: float = 30.0
DROP_INTERVAL_FACTOR: float = 1.5


class QualityCategory(str, Enum):
    FRESH_READING = "fresh_reading"
    WARMUP = "warmup"
    CAMERA_LOSS = "camera_loss"
    MISSED_DETECTION = "missed_detection"
    LOST_FRAMES = "lost_frames"
    QUALITY_ABSTENTION = "quality_abstention"
    UNAVAILABLE = "unavailable"


# Canonical closed cause vocabularies (never echo raw free text or device IDs).
CAMERA_LOSS_CAUSES: frozenset[str] = frozenset(
    {
        "frozen",
        "loop",
        "camera_disconnected",
        "camera_stalled",
        "camera_time_jumped",
        "clock_changed",
        "capture_failed",
        "camera_permission_revoked",
    }
)

MISSED_DETECTION_CAUSES: frozenset[str] = frozenset(
    {
        "multiple_faces",
        "face",
    }
)

LOST_FRAME_CAUSES: frozenset[str] = frozenset(
    {
        "gap",
        "repeated_frame",
        "low_fps",
        "short",
        "non_monotonic_timestamp",
    }
)

QUALITY_ABSTENTION_CAUSES: frozenset[str] = frozenset(
    {
        "cut",
        "motion",
        "compression_or_low_resolution",
        "color_jump",
        "awb_step",
        "flat",
        "outside_band",
        "stale_chroma",
        "edge",
        "temporal_noise",
        "spatial_correlation",
        "unstable",
        "pos_disagreement",
        "weak_consensus",
        "weak_peak",
        "competing_peak",
        "non_finite_input",
        "non_finite_score",
        "stale_reading",
        "unknown_abstention",
    }
)

COMPATIBILITY_BLOCKER_CAUSES: frozenset[str] = frozenset(
    {
        "rosetta_translation",
        "unsupported_architecture",
        "macos_version_unknown",
        "macos_too_old",
        "metal_unavailable",
        "camera_bridge_missing",
        "missing_camera_usage_description",
    }
)

NO_CAMERA_FINDING_CODES: frozenset[str] = frozenset(
    {
        "no_cameras_available",
        "all_cameras_unavailable",
        "selected_camera_missing",
        "selected_camera_legacy_dal",
        "selected_camera_disconnected",
        "selected_camera_suspended",
        "usb_not_connected",
        "usb_accessory_approval_pending",
        "usb_legacy_dal_plugin",
        "continuity_ios_version_invalid",
        "continuity_ios_too_old",
        "continuity_unsupported_iphone",
        "continuity_apple_account_mismatch",
        "continuity_setting_disabled",
        "continuity_wireless_radios_off",
        "continuity_hotspot_conflict",
        "continuity_out_of_range",
        "continuity_usb_untrusted",
        "continuity_not_locked_mounted",
    }
)

UNAVAILABLE_CAUSES: frozenset[str] = frozenset(
    {
        "permission_pending",
        "permission_denied",
        "permission_restricted",
        "permission_unknown",
        "permission_timeout",
        "relaunch_required",
        "camera_bridge_missing",
        "rosetta_translation",
        "unsupported_architecture",
        "macos_version_unknown",
        "macos_too_old",
        "metal_unavailable",
        "missing_camera_usage_description",
        "compatibility_blocked",
        "no_camera",
        "camera_unavailable",
        "model_unavailable",
        "startup_timeout",
        "capture_failed",
        "unknown_unavailable",
    }
)

# Deterministic precedence for compound "+"-joined decoder/feature statuses.
_DECODER_PRIORITY: tuple[tuple[str, QualityCategory, str], ...] = (
    ("frozen", QualityCategory.CAMERA_LOSS, "frozen"),
    ("stale", QualityCategory.CAMERA_LOSS, "loop"),  # capture.RepeatGuard, on images it has seen before.
    ("gap", QualityCategory.LOST_FRAMES, "gap"),
    ("repeated_frame", QualityCategory.LOST_FRAMES, "repeated_frame"),
    ("low_fps", QualityCategory.LOST_FRAMES, "low_fps"),
    ("short", QualityCategory.LOST_FRAMES, "short"),
    ("multiple_faces", QualityCategory.MISSED_DETECTION, "multiple_faces"),
    ("move_to_center", QualityCategory.MISSED_DETECTION, "face"),
    ("face", QualityCategory.MISSED_DETECTION, "face"),
    ("cut", QualityCategory.QUALITY_ABSTENTION, "cut"),
    ("motion", QualityCategory.QUALITY_ABSTENTION, "motion"),
    (
        "compression_or_low_resolution",
        QualityCategory.QUALITY_ABSTENTION,
        "compression_or_low_resolution",
    ),
    ("color_jump", QualityCategory.QUALITY_ABSTENTION, "color_jump"),
    ("awb_step", QualityCategory.QUALITY_ABSTENTION, "awb_step"),
    ("flat", QualityCategory.QUALITY_ABSTENTION, "flat"),
    ("outside_band", QualityCategory.QUALITY_ABSTENTION, "outside_band"),
    ("stale_chroma", QualityCategory.QUALITY_ABSTENTION, "stale_chroma"),
    ("edge", QualityCategory.QUALITY_ABSTENTION, "edge"),
    ("temporal_noise", QualityCategory.QUALITY_ABSTENTION, "temporal_noise"),
    ("spatial_correlation", QualityCategory.QUALITY_ABSTENTION, "spatial_correlation"),
    ("unstable", QualityCategory.QUALITY_ABSTENTION, "unstable"),
    ("pos_disagreement", QualityCategory.QUALITY_ABSTENTION, "pos_disagreement"),
    ("weak_consensus", QualityCategory.QUALITY_ABSTENTION, "weak_consensus"),
    ("weak_peak", QualityCategory.QUALITY_ABSTENTION, "weak_peak"),
    ("competing_peak", QualityCategory.QUALITY_ABSTENTION, "competing_peak"),
    ("non_finite_input", QualityCategory.QUALITY_ABSTENTION, "non_finite_input"),
    ("non_finite_score", QualityCategory.QUALITY_ABSTENTION, "non_finite_score"),
    ("stale_reading", QualityCategory.QUALITY_ABSTENTION, "stale_reading"),
    ("collecting", QualityCategory.WARMUP, "collecting"),
    ("accepted", QualityCategory.FRESH_READING, "accepted"),
)

_CLEAN_STOP_PREFIXES: tuple[str, ...] = (
    "paused",
    "refresh to list cameras",
    "check the selected camera",
    "stopped",
    "user stop",
)


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def classify_decoder_status(status: str | None) -> tuple[QualityCategory, str]:
    """Map an existing ``PulseDecoder.push`` / ``features.py`` status string.

    Supports both single tokens and ``"+"``-joined compound statuses using a
    deterministic severity order. Unknown or empty values fail closed into
    ``(QualityCategory.QUALITY_ABSTENTION, "unknown_abstention")`` without
    echoing raw input text.
    """
    if not isinstance(status, str):
        return QualityCategory.QUALITY_ABSTENTION, "unknown_abstention"
    tokens = {part.strip().lower() for part in status.split("+") if part.strip()}
    if not tokens:
        return QualityCategory.QUALITY_ABSTENTION, "unknown_abstention"
    for token, category, cause in _DECODER_PRIORITY:
        if token in tokens:
            return category, cause
    return QualityCategory.QUALITY_ABSTENTION, "unknown_abstention"


def classify_capture_error(
    error: str | None = None,
    *,
    camera_code: int | None = None,
    permission_status: str | None = None,
    finding_code: str | None = None,
    had_frame: bool = False,
    permission_pending: bool = False,
) -> tuple[QualityCategory, str] | None:
    """Classify an existing capture error payload or ``Dashboard.stop`` reason.

    Returns ``None`` for a clean voluntary user pause/stop (no error metadata).
    Otherwise returns a canonical ``(QualityCategory, cause)`` tuple without
    retaining arbitrary error text.
    """
    norm_finding = finding_code.strip().lower() if isinstance(finding_code, str) else ""
    norm_perm = permission_status.strip().lower() if isinstance(permission_status, str) else ""
    text = error.strip().lower() if isinstance(error, str) else ""

    # 1. Explicit preflight / bridge finding codes.
    if norm_finding in COMPATIBILITY_BLOCKER_CAUSES:
        return QualityCategory.UNAVAILABLE, norm_finding
    if norm_finding == "permission_relaunch_required":
        return QualityCategory.UNAVAILABLE, "relaunch_required"
    if norm_finding == "permission_denied":
        if had_frame:
            return QualityCategory.CAMERA_LOSS, "camera_permission_revoked"
        return QualityCategory.UNAVAILABLE, "permission_denied"
    if norm_finding == "permission_restricted":
        if had_frame:
            return QualityCategory.CAMERA_LOSS, "camera_permission_revoked"
        return QualityCategory.UNAVAILABLE, "permission_restricted"
    if norm_finding == "permission_unknown":
        return QualityCategory.UNAVAILABLE, "permission_unknown"
    if norm_finding == "permission_ready_to_prompt":
        return QualityCategory.UNAVAILABLE, "permission_pending"
    if norm_finding in NO_CAMERA_FINDING_CODES:
        return QualityCategory.UNAVAILABLE, "no_camera"

    # 2. Explicit Swift bridge error codes (-1..-5) and permission statuses.
    if camera_code == BRIDGE_AUTH_DENIED or norm_perm == PermissionStatus.DENIED.value:
        if had_frame:
            return QualityCategory.CAMERA_LOSS, "camera_permission_revoked"
        return QualityCategory.UNAVAILABLE, "permission_denied"
    if camera_code == BRIDGE_AUTH_RESTRICTED or norm_perm == PermissionStatus.RESTRICTED.value:
        if had_frame:
            return QualityCategory.CAMERA_LOSS, "camera_permission_revoked"
        return QualityCategory.UNAVAILABLE, "permission_restricted"
    if camera_code == BRIDGE_AUTH_PENDING or norm_perm == PermissionStatus.NOT_DETERMINED.value:
        if "respond to prompt" in text or "timed out" in text or "timeout" in text:
            return QualityCategory.UNAVAILABLE, "permission_timeout"
        return QualityCategory.UNAVAILABLE, "permission_pending"
    if camera_code == BRIDGE_AUTH_UNKNOWN or norm_perm == PermissionStatus.UNKNOWN.value:
        return QualityCategory.UNAVAILABLE, "permission_unknown"
    if camera_code == BRIDGE_OPEN_UNAVAILABLE:
        return QualityCategory.UNAVAILABLE, "camera_unavailable"

    # 3. Clean voluntary stop with no error text.
    if not text:
        return None
    if any(text.startswith(prefix) for prefix in _CLEAN_STOP_PREFIXES):
        return None

    # 4. Existing app.py / capture.py / camera_status.py messages.
    if "multiple faces" in text:
        return QualityCategory.MISSED_DETECTION, "multiple_faces"
    if "frame gap" in text:
        return QualityCategory.LOST_FRAMES, "gap"
    if "camera stalled" in text:
        return QualityCategory.CAMERA_LOSS, "camera_stalled"
    if "camera disconnected" in text:
        return QualityCategory.CAMERA_LOSS, "camera_disconnected"
    if "camera interrupted" in text:
        return QualityCategory.CAMERA_LOSS, "camera_interrupted"
    if "capture stream interrupted" in text:
        return QualityCategory.CAMERA_LOSS, "capture_stream_interrupted"
    if "camera time jumped" in text:
        return QualityCategory.CAMERA_LOSS, "camera_time_jumped"
    if "clock changed" in text:
        return QualityCategory.CAMERA_LOSS, "clock_changed"
    if "model unavailable" in text:
        return QualityCategory.UNAVAILABLE, "model_unavailable"
    if "camera bridge missing" in text:
        return QualityCategory.UNAVAILABLE, "camera_bridge_missing"
    if "camera denied" in text or "permission denied" in text:
        if had_frame:
            return QualityCategory.CAMERA_LOSS, "camera_permission_revoked"
        return QualityCategory.UNAVAILABLE, "permission_denied"
    if "camera restricted" in text or "restricted by screen time" in text:
        if had_frame:
            return QualityCategory.CAMERA_LOSS, "camera_permission_revoked"
        return QualityCategory.UNAVAILABLE, "permission_restricted"
    if "permission changed" in text or ("quit and reopen" in text and "denied" not in text):
        return QualityCategory.UNAVAILABLE, "relaunch_required"
    if "permission still pending" in text:
        if permission_pending or "respond to prompt" in text or "restart" in text:
            return QualityCategory.UNAVAILABLE, "permission_timeout"
        return QualityCategory.UNAVAILABLE, "permission_pending"
    if "permission pending" in text:
        return QualityCategory.UNAVAILABLE, "permission_pending"
    if "permission status unrecognized" in text or "permission unknown" in text:
        return QualityCategory.UNAVAILABLE, "permission_unknown"
    if "camera timed out" in text:
        if permission_pending:
            return QualityCategory.UNAVAILABLE, "permission_timeout"
        return QualityCategory.UNAVAILABLE, "startup_timeout"
    if "camera unavailable" in text:
        return QualityCategory.UNAVAILABLE, "camera_unavailable"
    if "no camera" in text:
        return QualityCategory.UNAVAILABLE, "no_camera"
    if "capture failed" in text:
        if had_frame:
            return QualityCategory.CAMERA_LOSS, "capture_failed"
        return QualityCategory.UNAVAILABLE, "capture_failed"

    if had_frame:
        return QualityCategory.CAMERA_LOSS, "capture_failed"
    return QualityCategory.UNAVAILABLE, "unknown_unavailable"


def classify_camera_status(
    status_obj: CameraUxSnapshot | PreflightReport,
) -> str | None:
    """Extract a canonical unavailable cause from ``CameraUxSnapshot`` or ``PreflightReport``.

    Returns ``None`` when the device/permission/host state does not report an
    unavailable blocker. Never inspects device IDs, device names, or host names.
    """
    if isinstance(status_obj, CameraUxSnapshot):
        report = status_obj.report
        if status_obj.finding_code in COMPATIBILITY_BLOCKER_CAUSES:
            return status_obj.finding_code
        for finding in report.compatibility_findings:
            if finding.severity == Severity.BLOCKER:
                return (
                    finding.code
                    if finding.code in COMPATIBILITY_BLOCKER_CAUSES
                    else "compatibility_blocked"
                )
        if status_obj.permission_pending:
            return "permission_pending"
        if status_obj.permission_status == PermissionStatus.RESTRICTED:
            return "permission_restricted"
        if status_obj.permission_status == PermissionStatus.UNKNOWN:
            return "permission_unknown"
        if status_obj.permission_status == PermissionStatus.DENIED:
            return "permission_denied"
        if status_obj.relaunch_required:
            return "relaunch_required"
        for finding in report.camera_advice.findings:
            if finding.code in NO_CAMERA_FINDING_CODES:
                return "no_camera"
        if not status_obj.can_start:
            return "unknown_unavailable"
        return None

    if isinstance(status_obj, PreflightReport):
        for finding in status_obj.compatibility_findings:
            if finding.severity == Severity.BLOCKER:
                return (
                    finding.code
                    if finding.code in COMPATIBILITY_BLOCKER_CAUSES
                    else "compatibility_blocked"
                )
        for finding in status_obj.permission_findings:
            if finding.code == "permission_restricted":
                return "permission_restricted"
            if finding.code == "permission_unknown":
                return "permission_unknown"
            if finding.code == "permission_denied":
                return "permission_denied"
            if finding.code == "permission_relaunch_required":
                return "relaunch_required"
            if finding.code == "permission_ready_to_prompt":
                return "permission_pending"
        for finding in status_obj.camera_advice.findings:
            if finding.code in NO_CAMERA_FINDING_CODES:
                return "no_camera"
        if status_obj.readiness == Readiness.BLOCKED:
            return "compatibility_blocked"
        return None

    raise TypeError("Expected CameraUxSnapshot or PreflightReport")


@dataclass(frozen=True)
class SessionQualitySummary:
    """Immutable privacy-safe in-memory summary of Mac capture session quality.

    Contains only aggregate durations, fractions, counts, and canonical cause
    tallies—zero frames, IDs, BPM values, or timestamps.
    """

    active_seconds: float
    fresh_reading_seconds: float
    warmup_seconds: float
    camera_loss_seconds: float
    missed_detection_seconds: float
    lost_frame_seconds: float
    quality_abstention_seconds: float
    unavailable_seconds: float

    fresh_reading_fraction: float
    post_warmup_fresh_fraction: float
    warmup_fraction: float
    camera_loss_fraction: float
    missed_detection_fraction: float
    lost_frame_fraction: float
    quality_abstention_fraction: float
    unavailable_fraction: float

    paused_between_runs_seconds: float
    outage_between_runs_seconds: float

    run_count: int
    frame_count: int
    fresh_reading_frames: int
    warmup_frames: int
    camera_loss_frames: int
    missed_detection_frames: int
    lost_frame_frames: int
    quality_abstention_frames: int

    fresh_reading_updates: int
    abstained_window_updates: int
    warmup_episodes: int
    camera_loss_events: int
    missed_detection_events: int
    lost_frame_events: int
    repeated_frame_count: int
    estimated_dropped_frames: int
    quality_abstention_events: int
    unavailable_events: int
    non_monotonic_events: int

    camera_loss_cause_seconds: dict[str, float]
    camera_loss_cause_counts: dict[str, int]
    missed_detection_cause_seconds: dict[str, float]
    missed_detection_cause_counts: dict[str, int]
    lost_frame_cause_seconds: dict[str, float]
    lost_frame_cause_counts: dict[str, int]
    quality_abstention_cause_seconds: dict[str, float]
    quality_abstention_cause_counts: dict[str, int]
    unavailable_cause_seconds: dict[str, float]
    unavailable_cause_counts: dict[str, int]

    max_frame_gap_seconds: float
    max_fresh_age_seconds: float
    nominal_fps: float

    early_provisional_seconds: float = 0.0
    early_provisional_fraction: float = 0.0
    full_fresh_reading_seconds: float = 0.0
    early_provisional_frames: int = 0
    early_provisional_updates: int = 0
    masked_reading_seconds: float = 0.0
    masked_reading_updates: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Return a fresh plain-dict copy with zero sensitive or raw fields."""
        return {
            "active_seconds": self.active_seconds,
            "fresh_reading_seconds": self.fresh_reading_seconds,
            "warmup_seconds": self.warmup_seconds,
            "camera_loss_seconds": self.camera_loss_seconds,
            "missed_detection_seconds": self.missed_detection_seconds,
            "lost_frame_seconds": self.lost_frame_seconds,
            "quality_abstention_seconds": self.quality_abstention_seconds,
            "unavailable_seconds": self.unavailable_seconds,
            "fresh_reading_fraction": self.fresh_reading_fraction,
            "post_warmup_fresh_fraction": self.post_warmup_fresh_fraction,
            "warmup_fraction": self.warmup_fraction,
            "camera_loss_fraction": self.camera_loss_fraction,
            "missed_detection_fraction": self.missed_detection_fraction,
            "lost_frame_fraction": self.lost_frame_fraction,
            "quality_abstention_fraction": self.quality_abstention_fraction,
            "unavailable_fraction": self.unavailable_fraction,
            "paused_between_runs_seconds": self.paused_between_runs_seconds,
            "outage_between_runs_seconds": self.outage_between_runs_seconds,
            "run_count": self.run_count,
            "frame_count": self.frame_count,
            "fresh_reading_frames": self.fresh_reading_frames,
            "warmup_frames": self.warmup_frames,
            "camera_loss_frames": self.camera_loss_frames,
            "missed_detection_frames": self.missed_detection_frames,
            "lost_frame_frames": self.lost_frame_frames,
            "quality_abstention_frames": self.quality_abstention_frames,
            "fresh_reading_updates": self.fresh_reading_updates,
            "abstained_window_updates": self.abstained_window_updates,
            "warmup_episodes": self.warmup_episodes,
            "camera_loss_events": self.camera_loss_events,
            "missed_detection_events": self.missed_detection_events,
            "lost_frame_events": self.lost_frame_events,
            "repeated_frame_count": self.repeated_frame_count,
            "estimated_dropped_frames": self.estimated_dropped_frames,
            "quality_abstention_events": self.quality_abstention_events,
            "unavailable_events": self.unavailable_events,
            "non_monotonic_events": self.non_monotonic_events,
            "camera_loss_cause_seconds": dict(self.camera_loss_cause_seconds),
            "camera_loss_cause_counts": dict(self.camera_loss_cause_counts),
            "missed_detection_cause_seconds": dict(self.missed_detection_cause_seconds),
            "missed_detection_cause_counts": dict(self.missed_detection_cause_counts),
            "lost_frame_cause_seconds": dict(self.lost_frame_cause_seconds),
            "lost_frame_cause_counts": dict(self.lost_frame_cause_counts),
            "quality_abstention_cause_seconds": dict(self.quality_abstention_cause_seconds),
            "quality_abstention_cause_counts": dict(self.quality_abstention_cause_counts),
            "unavailable_cause_seconds": dict(self.unavailable_cause_seconds),
            "unavailable_cause_counts": dict(self.unavailable_cause_counts),
            "max_frame_gap_seconds": self.max_frame_gap_seconds,
            "max_fresh_age_seconds": self.max_fresh_age_seconds,
            "nominal_fps": self.nominal_fps,
            "early_provisional_seconds": self.early_provisional_seconds,
            "early_provisional_fraction": self.early_provisional_fraction,
            "full_fresh_reading_seconds": self.full_fresh_reading_seconds,
            "early_provisional_frames": self.early_provisional_frames,
            "early_provisional_updates": self.early_provisional_updates,
            "masked_reading_seconds": self.masked_reading_seconds,
            "masked_reading_updates": self.masked_reading_updates,
        }


def _estimate_dropped_frames(dt: float, nominal_fps: float) -> int:
    if dt <= 0.0 or nominal_fps <= 0.0:
        return 0
    if dt <= DROP_INTERVAL_FACTOR / nominal_fps:
        return 0
    return max(0, int(math.floor(dt * nominal_fps + 1e-9)) - 1)


def _add_map_float(target: dict[str, float], key: str, delta: float) -> None:
    if delta > 0.0:
        target[key] = target.get(key, 0.0) + delta


def _add_map_int(target: dict[str, int], key: str, delta: int = 1) -> None:
    if delta > 0:
        target[key] = target.get(key, 0) + delta


class SessionQualityTracker:
    """In-memory streaming tracker for Mac capture session quality.

    All timestamps are injected monotonically by the caller (e.g., from
    existing ``capture.py`` / ``app.py`` events); the tracker never reads wall
    clocks, never writes files, and clears all session totals on ``reset()``.
    """

    def __init__(
        self,
        *,
        max_frame_gap: float = MAX_FRAME_GAP_SECONDS,
        max_fresh_age: float = MAX_FRESH_AGE_SECONDS,
        nominal_fps: float = NOMINAL_FPS,
    ) -> None:
        if not (_is_finite_number(max_frame_gap) and max_frame_gap > 0.0):
            raise ValueError("max_frame_gap must be a positive finite number")
        if not (_is_finite_number(max_fresh_age) and max_fresh_age > 0.0):
            raise ValueError("max_fresh_age must be a positive finite number")
        if not (_is_finite_number(nominal_fps) and nominal_fps > 0.0):
            raise ValueError("nominal_fps must be a positive finite number")
        self.max_frame_gap = float(max_frame_gap)
        self.max_fresh_age = float(max_fresh_age)
        self.nominal_fps = float(nominal_fps)
        self.reset()

    def reset(self) -> None:
        """Clear all in-memory session metrics, cause tallies, and run state."""
        self._seconds: dict[QualityCategory, float] = {cat: 0.0 for cat in QualityCategory}
        self._frames: dict[QualityCategory, int] = {cat: 0 for cat in QualityCategory}
        self._events: dict[QualityCategory, int] = {cat: 0 for cat in QualityCategory}
        self._cause_seconds: dict[QualityCategory, dict[str, float]] = {
            QualityCategory.CAMERA_LOSS: {},
            QualityCategory.MISSED_DETECTION: {},
            QualityCategory.LOST_FRAMES: {},
            QualityCategory.QUALITY_ABSTENTION: {},
            QualityCategory.UNAVAILABLE: {},
        }
        self._cause_counts: dict[QualityCategory, dict[str, int]] = {
            QualityCategory.CAMERA_LOSS: {},
            QualityCategory.MISSED_DETECTION: {},
            QualityCategory.LOST_FRAMES: {},
            QualityCategory.QUALITY_ABSTENTION: {},
            QualityCategory.UNAVAILABLE: {},
        }

        self._paused_between_runs_seconds: float = 0.0
        self._outage_between_runs_seconds: float = 0.0
        self._run_count: int = 0
        self._frame_count: int = 0
        self._fresh_reading_updates: int = 0
        self._abstained_window_updates: int = 0
        self._warmup_episodes: int = 0
        self._repeated_frame_count: int = 0
        self._estimated_dropped_frames: int = 0
        self._non_monotonic_events: int = 0
        self._early_provisional_seconds: float = 0.0
        self._masked_reading_seconds: float = 0.0
        self._early_provisional_frames: int = 0
        self._early_provisional_updates: int = 0
        self._masked_reading_updates: int = 0

        self._last_stop_t: float | None = None
        self._last_stop_involuntary: bool = False
        self._last_identity_epoch: int | None = None
        self._clear_run_state()

    def record_identity_epoch_reset(self, t: float | None = None) -> None:
        """End the active reading's freshness state on a PrimaryFaceLock epoch bump.

        Preserves cumulative session coverage totals and event counts so the
        Session card and exported trace JSON always add up to the full session
        timer across lock acquisitions, resets, and multi-face stops.
        """
        del t
        self._fresh_age = None
        self._stale_counted_for_reading = False
        self._active_is_early_provisional = False
        self._active_is_masked = False

    def _clear_run_state(self) -> None:
        self._active: bool = False
        self._awaiting_first_frame: bool = False
        self._had_frame: bool = False
        self._permission_pending: bool = False
        self._state_cat: QualityCategory | None = None
        self._state_cause: str | None = None
        self._cursor_t: float | None = None
        self._last_reading_seq: int | None = None
        self._fresh_age: float | None = None
        self._stale_counted_for_reading: bool = False
        self._last_frame_was_multiple_faces: bool = False
        self._last_frame_t: float | None = None
        self._active_is_early_provisional: bool = False
        self._active_is_masked: bool = False

    def _credit_duration(self, category: QualityCategory, cause: str | None, delta: float) -> None:
        if delta <= 0.0:
            return
        self._seconds[category] += delta
        if category in self._cause_seconds and cause:
            _add_map_float(self._cause_seconds[category], cause, delta)

    def _record_event_count(self, category: QualityCategory, cause: str) -> None:
        self._events[category] += 1
        if category in self._cause_counts:
            _add_map_int(self._cause_counts[category], cause, 1)

    def _credit_active_state(self, dt: float) -> None:
        if dt <= 0.0:
            return
        if self._awaiting_first_frame:
            if self._permission_pending:
                self._credit_duration(QualityCategory.UNAVAILABLE, "permission_pending", dt)
            else:
                self._credit_duration(QualityCategory.WARMUP, "startup", dt)
            return
        if self._state_cat is None:
            return
        if self._state_cat == QualityCategory.FRESH_READING:
            age = 0.0 if self._fresh_age is None else self._fresh_age
            remaining = max(0.0, self.max_fresh_age - age)
            fresh_dt = min(dt, remaining)
            stale_dt = dt - fresh_dt
            self._credit_duration(QualityCategory.FRESH_READING, "accepted", fresh_dt)
            if fresh_dt > 0.0:
                if self._active_is_early_provisional:
                    self._early_provisional_seconds += fresh_dt
                if self._active_is_masked:
                    self._masked_reading_seconds += fresh_dt
            if stale_dt > 0.0:
                if not self._stale_counted_for_reading:
                    self._record_event_count(QualityCategory.QUALITY_ABSTENTION, "stale_reading")
                    self._stale_counted_for_reading = True
                self._credit_duration(
                    QualityCategory.QUALITY_ABSTENTION, "stale_reading", stale_dt
                )
            self._fresh_age = age + dt
            if self._fresh_age >= self.max_fresh_age:
                self._state_cat = QualityCategory.QUALITY_ABSTENTION
                self._state_cause = "stale_reading"
                self._active_is_early_provisional = False
                self._active_is_masked = False
            return
        self._credit_duration(self._state_cat, self._state_cause, dt)
        if (
            self._state_cat == QualityCategory.LOST_FRAMES
            and self._state_cause == "repeated_frame"
            and self._fresh_age is not None
        ):
            self._fresh_age += dt

    def _enter_state(self, category: QualityCategory, cause: str, *, force_event: bool = False) -> None:
        prev_cat, prev_cause = self._state_cat, self._state_cause
        if category == QualityCategory.WARMUP and prev_cat != QualityCategory.WARMUP:
            self._warmup_episodes += 1
        elif category in self._cause_counts:
            if force_event or prev_cat != category or prev_cause != cause:
                self._record_event_count(category, cause)
        self._state_cat = category
        self._state_cause = cause

    def record_start(self, t: float, *, permission_pending: bool = False) -> None:
        """Record the start of a capture attempt (``Dashboard.toggle``)."""
        if not _is_finite_number(t):
            raise ValueError("Start timestamp must be finite")
        now = float(t)
        if self._active:
            self.record_stop(now)
        if self._last_stop_t is not None and now > self._last_stop_t:
            gap = now - self._last_stop_t
            if self._last_stop_involuntary:
                self._outage_between_runs_seconds += gap
            else:
                self._paused_between_runs_seconds += gap
        self._last_stop_t = None
        self._last_stop_involuntary = False
        self._clear_run_state()
        self._run_count += 1
        self._active = True
        self._awaiting_first_frame = True
        self._cursor_t = now
        self._permission_pending = bool(permission_pending)
        if self._permission_pending:
            self._state_cat = QualityCategory.UNAVAILABLE
            self._state_cause = "permission_pending"
            self._record_event_count(QualityCategory.UNAVAILABLE, "permission_pending")

    def record_permission_pending(self, t: float) -> None:
        """Record ``{"permission": "pending"}`` emitted before macOS prompt."""
        if not _is_finite_number(t):
            raise ValueError("Timestamp must be finite")
        now = float(t)
        if not self._active:
            self.record_start(now, permission_pending=True)
            return
        if self._cursor_t is not None and now > self._cursor_t:
            dt = now - self._cursor_t
            if self._awaiting_first_frame:
                self._credit_duration(QualityCategory.UNAVAILABLE, "permission_pending", dt)
            else:
                self._credit_active_state(dt)
            self._cursor_t = now
        if not self._permission_pending:
            self._permission_pending = True
            self._state_cat = QualityCategory.UNAVAILABLE
            self._state_cause = "permission_pending"
            self._record_event_count(QualityCategory.UNAVAILABLE, "permission_pending")

    def record_camera_status(
        self,
        status_obj: CameraUxSnapshot | PreflightReport,
        *,
        at_t: float | None = None,
    ) -> str | None:
        """Record an unavailable state from ``CameraUxSnapshot`` or ``PreflightReport``.

        Returns the canonical unavailable cause recorded, or ``None`` if no
        unavailable condition is present.
        """
        cause = classify_camera_status(status_obj)
        if cause is None:
            return None
        if cause == "permission_pending":
            if at_t is not None and _is_finite_number(at_t):
                self.record_permission_pending(float(at_t))
            elif not self._permission_pending:
                self._record_event_count(QualityCategory.UNAVAILABLE, "permission_pending")
            return cause
        if self._active:
            stop_t = float(at_t) if at_t is not None and _is_finite_number(at_t) else self._cursor_t
            if stop_t is None:
                stop_t = 0.0
            if self._had_frame and cause in (
                "permission_denied",
                "permission_restricted",
                "permission_unknown",
                "relaunch_required",
            ):
                self._close_run_with_failure(
                    stop_t, QualityCategory.CAMERA_LOSS, "camera_permission_revoked"
                )
            else:
                self._close_run_with_failure(stop_t, QualityCategory.UNAVAILABLE, cause)
            return cause
        self._record_event_count(QualityCategory.UNAVAILABLE, cause)
        return cause

    def record_decoder_result(self, t: float, result: Mapping[str, Any]) -> None:
        """Record one frame event using an existing ``PulseDecoder.push`` result dict.

        Only ``status``, optional ``reading_id`` (transient sequence advance
        check), and presence of ``bpm`` (boolean only, never its value) are
        inspected. Frames, pixels, ROIs, traces, scores, BPM, and timestamps
        are never stored in summaries.
        """
        if not _is_finite_number(t):
            self._non_monotonic_events += 1
            self._record_event_count(QualityCategory.LOST_FRAMES, "gap")
            self._fresh_age = None
            if self._active:
                self._state_cat = QualityCategory.LOST_FRAMES
                self._state_cause = "gap"
            return

        now = float(t)
        raw_status = result.get("status")
        category, cause = classify_decoder_status(raw_status)
        if category == QualityCategory.FRESH_READING and "bpm" in result and result["bpm"] is None:
            category = QualityCategory.QUALITY_ABSTENTION
            cause = "unknown_abstention"

        raw_seq = result.get("reading_id")
        seq: int | None = (
            int(raw_seq)
            if isinstance(raw_seq, int) and not isinstance(raw_seq, bool) and raw_seq >= 0
            else None
        )
        raw_ws = result.get("window_seconds")
        short_win = (
            _is_finite_number(raw_ws)
            and 0.0 < float(raw_ws) < 20.0
        )
        is_early = bool(result.get("early")) or short_win
        is_masked = bool(result.get("masked"))
        is_early_provisional = is_early or is_masked or bool(result.get("provisional"))

        # Implicitly open a run if caller feeds raw PulseDecoder events directly.
        if not self._active:
            if self._last_stop_t is not None and now > self._last_stop_t:
                gap = now - self._last_stop_t
                if self._last_stop_involuntary:
                    self._outage_between_runs_seconds += gap
                else:
                    self._paused_between_runs_seconds += gap
            self._last_stop_t = None
            self._last_stop_involuntary = False
            self._clear_run_state()
            self._run_count += 1
            self._active = True
            self._awaiting_first_frame = False
            self._had_frame = True
            self._cursor_t = now
            self._frame_count += 1
            self._apply_incoming_frame_state(
                category,
                cause,
                seq,
                now,
                implicit_gap=False,
                is_early_provisional=is_early_provisional,
                is_masked=is_masked,
            )
            return

        if self._awaiting_first_frame:
            if self._cursor_t is not None and now > self._cursor_t:
                dt = now - self._cursor_t
                if self._permission_pending:
                    self._credit_duration(QualityCategory.UNAVAILABLE, "permission_pending", dt)
                else:
                    self._credit_duration(QualityCategory.WARMUP, "startup", dt)
                    self._warmup_episodes += 1
                    self._state_cat = QualityCategory.WARMUP
                    self._state_cause = "startup"
            self._awaiting_first_frame = False
            self._permission_pending = False
            self._had_frame = True
            # A busy UI can handle the permission message after this frame was captured.
            # That time is already counted, so never move back over it.
            self._cursor_t = now if self._cursor_t is None else max(self._cursor_t, now)
            self._frame_count += 1
            self._apply_incoming_frame_state(
                category,
                cause,
                seq,
                now,
                implicit_gap=False,
                is_early_provisional=is_early_provisional,
                is_masked=is_masked,
            )
            return

        self._frame_count += 1
        assert self._cursor_t is not None and self._last_frame_t is not None
        dt = now - self._last_frame_t  # Order and gaps are judged between frames.
        uncounted = max(0.0, now - self._cursor_t)

        if dt <= 0.0:
            self._non_monotonic_events += 1
            self._frames[QualityCategory.LOST_FRAMES] += 1
            self._fresh_age = None
            self._stale_counted_for_reading = False
            self._active_is_early_provisional = False
            self._active_is_masked = False
            self._enter_state(
                QualityCategory.LOST_FRAMES, "non_monotonic_timestamp", force_event=True
            )
            self._last_frame_was_multiple_faces = False
            return

        self._estimated_dropped_frames += _estimate_dropped_frames(dt, self.nominal_fps)

        if dt > self.max_frame_gap + 1e-12:
            self._credit_duration(QualityCategory.LOST_FRAMES, "gap", uncounted)
            self._record_event_count(QualityCategory.LOST_FRAMES, "gap")
            self._fresh_age = None
            self._stale_counted_for_reading = False
            self._active_is_early_provisional = False
            self._active_is_masked = False
            self._cursor_t = max(self._cursor_t, now)
            self._state_cat = QualityCategory.LOST_FRAMES
            self._state_cause = "gap"
            self._apply_incoming_frame_state(
                category,
                cause,
                seq,
                now,
                implicit_gap=True,
                is_early_provisional=is_early_provisional,
                is_masked=is_masked,
            )
            return

        self._credit_active_state(uncounted)
        self._cursor_t = max(self._cursor_t, now)
        self._apply_incoming_frame_state(
            category,
            cause,
            seq,
            now,
            implicit_gap=False,
            is_early_provisional=is_early_provisional,
            is_masked=is_masked,
        )

    def _apply_incoming_frame_state(
        self,
        category: QualityCategory,
        cause: str,
        seq: int | None,
        now: float,
        *,
        implicit_gap: bool,
        is_early_provisional: bool = False,
        is_masked: bool = False,
    ) -> None:
        self._last_frame_t = now
        self._last_frame_was_multiple_faces = (
            category == QualityCategory.MISSED_DETECTION and cause == "multiple_faces"
        )

        if category == QualityCategory.FRESH_READING:
            is_new_reading = False
            if seq is not None:
                if self._last_reading_seq is None or seq > self._last_reading_seq:
                    is_new_reading = True
                    self._last_reading_seq = seq
            elif self._fresh_age is None:
                is_new_reading = True

            if is_new_reading:
                self._fresh_reading_updates += 1
                self._fresh_age = 0.0
                self._stale_counted_for_reading = False
                self._active_is_early_provisional = is_early_provisional
                self._active_is_masked = is_masked
                if is_early_provisional:
                    self._early_provisional_updates += 1
                    self._early_provisional_frames += 1
                if is_masked:
                    self._masked_reading_updates += 1
                self._frames[QualityCategory.FRESH_READING] += 1
                self._enter_state(QualityCategory.FRESH_READING, "accepted")
            elif self._fresh_age is not None and self._fresh_age < self.max_fresh_age:
                self._frames[QualityCategory.FRESH_READING] += 1
                if self._active_is_early_provisional:
                    self._early_provisional_frames += 1
                self._enter_state(QualityCategory.FRESH_READING, "accepted")
            else:
                self._frames[QualityCategory.QUALITY_ABSTENTION] += 1
                already_counted = self._stale_counted_for_reading
                self._stale_counted_for_reading = True
                self._active_is_early_provisional = False
                self._active_is_masked = False
                self._enter_state(
                    QualityCategory.QUALITY_ABSTENTION,
                    "stale_reading",
                    force_event=not already_counted and self._state_cause != "stale_reading",
                )
            return

        if category == QualityCategory.LOST_FRAMES and cause == "repeated_frame":
            self._repeated_frame_count += 1
            self._frames[QualityCategory.LOST_FRAMES] += 1
            self._enter_state(QualityCategory.LOST_FRAMES, "repeated_frame")
            return

        # Any other status invalidates any active fresh reading.
        self._fresh_age = None
        self._stale_counted_for_reading = False
        self._active_is_early_provisional = False
        self._active_is_masked = False

        if category == QualityCategory.WARMUP:
            if seq == 0:
                self._last_reading_seq = 0
            self._frames[QualityCategory.WARMUP] += 1
            self._enter_state(QualityCategory.WARMUP, "collecting")
            return

        if category == QualityCategory.QUALITY_ABSTENTION:
            if seq is not None and (self._last_reading_seq is None or seq > self._last_reading_seq):
                self._last_reading_seq = seq
                self._abstained_window_updates += 1
            self._frames[QualityCategory.QUALITY_ABSTENTION] += 1
            self._enter_state(QualityCategory.QUALITY_ABSTENTION, cause)
            return

        if category == QualityCategory.LOST_FRAMES:
            self._frames[QualityCategory.LOST_FRAMES] += 1
            if implicit_gap and cause == "gap":
                # Already counted and entered during the > max_frame_gap guard.
                self._state_cat = QualityCategory.LOST_FRAMES
                self._state_cause = "gap"
            else:
                self._enter_state(QualityCategory.LOST_FRAMES, cause)
            return

        self._frames[category] += 1
        self._enter_state(category, cause)

    def record_capture_message(
        self,
        meta: Mapping[str, Any],
        *,
        at_t: float | None = None,
    ) -> None:
        """Record one existing ``capture.py`` stdout JSON header message.

        Handles ``{"permission": "pending"}``, ``{"error": ...}`` payloads, and
        frame headers ``{"time": ..., "result": ...}`` while ignoring pixel
        dimensions, frames, BPM, ROIs, traces, and scores.
        """
        if meta.get("permission") == "pending":
            t = at_t if at_t is not None else meta.get("time")
            if t is None:
                if not self._permission_pending:
                    self._record_event_count(QualityCategory.UNAVAILABLE, "permission_pending")
                    self._permission_pending = True
                    if self._active:
                        self._state_cat = QualityCategory.UNAVAILABLE
                        self._state_cause = "permission_pending"
            else:
                self.record_permission_pending(float(t))
            return

        if "error" in meta:
            t = at_t if at_t is not None else meta.get("time")
            if t is None and self._active:
                t = self._cursor_t
            self.record_stop(
                float(t) if t is not None else None,
                reason=meta.get("error"),
                camera_code=meta.get("camera_code"),
                permission_status=meta.get("permission_status"),
                finding_code=meta.get("finding_code"),
            )
            return

        if "result" in meta and isinstance(meta["result"], Mapping):
            t = at_t if at_t is not None else meta.get("time")
            if t is None:
                raise ValueError("Capture frame message requires 'time' or at_t")
            now = float(t)
            face_lock = meta.get("face_lock")
            if isinstance(face_lock, Mapping):
                raw_epoch = face_lock.get("identity_epoch")
                epoch = (
                    int(raw_epoch)
                    if isinstance(raw_epoch, int) and not isinstance(raw_epoch, bool)
                    else None
                )
                epoch_bumped = bool(face_lock.get("epoch_reset")) or (
                    epoch is not None
                    and self._last_identity_epoch is not None
                    and epoch > self._last_identity_epoch
                )
                if epoch_bumped:
                    self.record_identity_epoch_reset(now if _is_finite_number(now) else None)
                if epoch is not None:
                    self._last_identity_epoch = epoch
            self.record_decoder_result(now, meta["result"])
            return

    def _close_run_with_failure(
        self,
        now: float,
        category: QualityCategory,
        cause: str,
    ) -> None:
        if self._cursor_t is not None and now > self._cursor_t:
            dt = now - self._cursor_t
            if self._awaiting_first_frame and self._permission_pending:
                self._credit_duration(QualityCategory.UNAVAILABLE, "permission_pending", dt)
            else:
                self._credit_duration(category, cause, dt)
        # Avoid double-counting if the immediately preceding frame at the exact
        # same timestamp already logged multiple_faces.
        already_logged_same_t = (
            category == QualityCategory.MISSED_DETECTION
            and cause == "multiple_faces"
            and self._last_frame_was_multiple_faces
            and self._last_frame_t is not None
            and abs(now - self._last_frame_t) <= 1e-12
        )
        if not already_logged_same_t:
            self._record_event_count(category, cause)
        self._last_stop_t = now
        self._last_stop_involuntary = category in (
            QualityCategory.CAMERA_LOSS,
            QualityCategory.UNAVAILABLE,
            QualityCategory.LOST_FRAMES,
        )
        self._clear_run_state()

    def record_stop(
        self,
        t: float | None = None,
        reason: str | None = None,
        *,
        camera_code: int | None = None,
        permission_status: str | None = None,
        finding_code: str | None = None,
    ) -> None:
        """Record capture stop (clean user pause or failure stop)."""
        now: float | None = float(t) if t is not None and _is_finite_number(t) else self._cursor_t
        failure = classify_capture_error(
            reason,
            camera_code=camera_code,
            permission_status=permission_status,
            finding_code=finding_code,
            had_frame=self._had_frame,
            permission_pending=self._permission_pending,
        )

        if not self._active:
            if failure is not None:
                # Only suppress a duplicate stop call if an explicit timestamp
                # matches the run that was just closed.
                same_stop_t = (
                    t is not None
                    and _is_finite_number(t)
                    and self._last_stop_t is not None
                    and abs(float(t) - self._last_stop_t) <= 1e-12
                )
                if not same_stop_t:
                    cat, cause = failure
                    self._record_event_count(cat, cause)
            return

        stop_t = now if now is not None else (self._cursor_t or 0.0)

        if failure is not None:
            cat, cause = failure
            self._close_run_with_failure(stop_t, cat, cause)
            return

        # Clean voluntary stop.
        if self._cursor_t is not None and stop_t > self._cursor_t:
            dt = stop_t - self._cursor_t
            if self._awaiting_first_frame:
                if self._permission_pending:
                    self._credit_duration(QualityCategory.UNAVAILABLE, "permission_pending", dt)
                else:
                    self._credit_duration(QualityCategory.WARMUP, "startup", dt)
                    if self._state_cat != QualityCategory.WARMUP:
                        self._warmup_episodes += 1
            elif dt > self.max_frame_gap + 1e-12:
                self._credit_duration(QualityCategory.LOST_FRAMES, "gap", dt)
                self._record_event_count(QualityCategory.LOST_FRAMES, "gap")
                self._estimated_dropped_frames += _estimate_dropped_frames(dt, self.nominal_fps)
            else:
                self._credit_active_state(dt)
        self._last_stop_t = stop_t
        self._last_stop_involuntary = False
        self._clear_run_state()

    def summary(self, *, at_t: float | None = None) -> SessionQualitySummary:
        """Return an immutable privacy-safe snapshot of current session quality.

        If ``at_t`` is provided while a run is active, projects accrued time up
        to ``at_t`` without mutating the tracker.
        """
        seconds = dict(self._seconds)
        events = dict(self._events)
        cause_seconds = {k: dict(v) for k, v in self._cause_seconds.items()}
        cause_counts = {k: dict(v) for k, v in self._cause_counts.items()}
        warmup_episodes = self._warmup_episodes
        estimated_dropped = self._estimated_dropped_frames
        early_provisional_s = self._early_provisional_seconds
        masked_s = self._masked_reading_seconds

        if (
            at_t is not None
            and _is_finite_number(at_t)
            and self._active
            and self._cursor_t is not None
            and float(at_t) > self._cursor_t
        ):
            dt = float(at_t) - self._cursor_t
            if self._awaiting_first_frame:
                if self._permission_pending:
                    seconds[QualityCategory.UNAVAILABLE] += dt
                    _add_map_float(
                        cause_seconds[QualityCategory.UNAVAILABLE], "permission_pending", dt
                    )
                else:
                    seconds[QualityCategory.WARMUP] += dt
                    if self._state_cat != QualityCategory.WARMUP:
                        warmup_episodes += 1
            elif dt > self.max_frame_gap + 1e-12:
                seconds[QualityCategory.LOST_FRAMES] += dt
                _add_map_float(cause_seconds[QualityCategory.LOST_FRAMES], "gap", dt)
                events[QualityCategory.LOST_FRAMES] += 1
                _add_map_int(cause_counts[QualityCategory.LOST_FRAMES], "gap", 1)
                estimated_dropped += _estimate_dropped_frames(dt, self.nominal_fps)
            elif self._state_cat == QualityCategory.FRESH_READING:
                age = 0.0 if self._fresh_age is None else self._fresh_age
                remaining = max(0.0, self.max_fresh_age - age)
                fresh_dt = min(dt, remaining)
                stale_dt = dt - fresh_dt
                seconds[QualityCategory.FRESH_READING] += fresh_dt
                if fresh_dt > 0.0:
                    if self._active_is_early_provisional:
                        early_provisional_s += fresh_dt
                    if self._active_is_masked:
                        masked_s += fresh_dt
                if stale_dt > 0.0:
                    seconds[QualityCategory.QUALITY_ABSTENTION] += stale_dt
                    _add_map_float(
                        cause_seconds[QualityCategory.QUALITY_ABSTENTION],
                        "stale_reading",
                        stale_dt,
                    )
                    if not self._stale_counted_for_reading:
                        events[QualityCategory.QUALITY_ABSTENTION] += 1
                        _add_map_int(
                            cause_counts[QualityCategory.QUALITY_ABSTENTION],
                            "stale_reading",
                            1,
                        )
            elif self._state_cat is not None:
                seconds[self._state_cat] += dt
                if self._state_cat in cause_seconds and self._state_cause:
                    _add_map_float(cause_seconds[self._state_cat], self._state_cause, dt)

        fresh_s = seconds[QualityCategory.FRESH_READING]
        full_fresh_s = max(0.0, fresh_s - early_provisional_s)
        warmup_s = seconds[QualityCategory.WARMUP]
        cam_loss_s = seconds[QualityCategory.CAMERA_LOSS]
        missed_s = seconds[QualityCategory.MISSED_DETECTION]
        lost_s = seconds[QualityCategory.LOST_FRAMES]
        abstain_s = seconds[QualityCategory.QUALITY_ABSTENTION]
        unavail_s = seconds[QualityCategory.UNAVAILABLE]
        active_s = fresh_s + warmup_s + cam_loss_s + missed_s + lost_s + abstain_s + unavail_s
        post_warmup_s = fresh_s + cam_loss_s + missed_s + lost_s + abstain_s

        def ratio(num: float, den: float) -> float:
            return (num / den) if den > 0.0 else 0.0

        return SessionQualitySummary(
            active_seconds=active_s,
            fresh_reading_seconds=fresh_s,
            warmup_seconds=warmup_s,
            camera_loss_seconds=cam_loss_s,
            missed_detection_seconds=missed_s,
            lost_frame_seconds=lost_s,
            quality_abstention_seconds=abstain_s,
            unavailable_seconds=unavail_s,
            fresh_reading_fraction=ratio(fresh_s, active_s),
            post_warmup_fresh_fraction=ratio(fresh_s, post_warmup_s),
            warmup_fraction=ratio(warmup_s, active_s),
            camera_loss_fraction=ratio(cam_loss_s, active_s),
            missed_detection_fraction=ratio(missed_s, active_s),
            lost_frame_fraction=ratio(lost_s, active_s),
            quality_abstention_fraction=ratio(abstain_s, active_s),
            unavailable_fraction=ratio(unavail_s, active_s),
            paused_between_runs_seconds=self._paused_between_runs_seconds,
            outage_between_runs_seconds=self._outage_between_runs_seconds,
            run_count=self._run_count,
            frame_count=self._frame_count,
            fresh_reading_frames=self._frames[QualityCategory.FRESH_READING],
            warmup_frames=self._frames[QualityCategory.WARMUP],
            camera_loss_frames=self._frames[QualityCategory.CAMERA_LOSS],
            missed_detection_frames=self._frames[QualityCategory.MISSED_DETECTION],
            lost_frame_frames=self._frames[QualityCategory.LOST_FRAMES],
            quality_abstention_frames=self._frames[QualityCategory.QUALITY_ABSTENTION],
            fresh_reading_updates=self._fresh_reading_updates,
            abstained_window_updates=self._abstained_window_updates,
            warmup_episodes=warmup_episodes,
            camera_loss_events=events[QualityCategory.CAMERA_LOSS],
            missed_detection_events=events[QualityCategory.MISSED_DETECTION],
            lost_frame_events=events[QualityCategory.LOST_FRAMES],
            repeated_frame_count=self._repeated_frame_count,
            estimated_dropped_frames=estimated_dropped,
            quality_abstention_events=events[QualityCategory.QUALITY_ABSTENTION],
            unavailable_events=events[QualityCategory.UNAVAILABLE],
            non_monotonic_events=self._non_monotonic_events,
            camera_loss_cause_seconds=cause_seconds[QualityCategory.CAMERA_LOSS],
            camera_loss_cause_counts=cause_counts[QualityCategory.CAMERA_LOSS],
            missed_detection_cause_seconds=cause_seconds[QualityCategory.MISSED_DETECTION],
            missed_detection_cause_counts=cause_counts[QualityCategory.MISSED_DETECTION],
            lost_frame_cause_seconds=cause_seconds[QualityCategory.LOST_FRAMES],
            lost_frame_cause_counts=cause_counts[QualityCategory.LOST_FRAMES],
            quality_abstention_cause_seconds=cause_seconds[QualityCategory.QUALITY_ABSTENTION],
            quality_abstention_cause_counts=cause_counts[QualityCategory.QUALITY_ABSTENTION],
            unavailable_cause_seconds=cause_seconds[QualityCategory.UNAVAILABLE],
            unavailable_cause_counts=cause_counts[QualityCategory.UNAVAILABLE],
            max_frame_gap_seconds=self.max_frame_gap,
            max_fresh_age_seconds=self.max_fresh_age,
            nominal_fps=self.nominal_fps,
            early_provisional_seconds=early_provisional_s,
            early_provisional_fraction=ratio(early_provisional_s, active_s),
            full_fresh_reading_seconds=full_fresh_s,
            early_provisional_frames=self._early_provisional_frames,
            early_provisional_updates=self._early_provisional_updates,
            masked_reading_seconds=masked_s,
            masked_reading_updates=self._masked_reading_updates,
        )


def summarize_events(
    events: Iterable[Mapping[str, Any]],
    *,
    max_frame_gap: float = MAX_FRAME_GAP_SECONDS,
    max_fresh_age: float = MAX_FRESH_AGE_SECONDS,
    nominal_fps: float = NOMINAL_FPS,
    at_t: float | None = None,
) -> SessionQualitySummary:
    """Replay a sequence of existing Mac capture event records into a summary.

    Supported event records (each a mapping with ``kind`` or a raw ``capture.py``
    message dict):
    - ``{"kind": "start", "t": ..., "permission_pending": False}``
    - ``{"kind": "permission_pending", "t": ...}``
    - ``{"kind": "frame", "t": ..., "result": {...}}``
    - ``{"kind": "capture_message", "meta": {...}, "t": ...}``
    - ``{"kind": "camera_status", "status": CameraUxSnapshot | PreflightReport, "t": ...}``
    - ``{"kind": "stop", "t": ..., "reason": ..., "camera_code": ..., ...}``
    - ``{"kind": "reset"}``
    - Or a raw ``capture.py`` header dict (``{"time": ..., "result": ...}``,
      ``{"permission": "pending"}``, or ``{"error": ...}``).
    """
    tracker = SessionQualityTracker(
        max_frame_gap=max_frame_gap,
        max_fresh_age=max_fresh_age,
        nominal_fps=nominal_fps,
    )
    for event in events:
        kind = event.get("kind")
        if kind == "start":
            tracker.record_start(
                event["t"],
                permission_pending=bool(event.get("permission_pending", False)),
            )
        elif kind == "permission_pending":
            tracker.record_permission_pending(event["t"])
        elif kind == "frame":
            tracker.record_decoder_result(event["t"], event["result"])
        elif kind == "capture_message":
            tracker.record_capture_message(event["meta"], at_t=event.get("t"))
        elif kind == "camera_status":
            tracker.record_camera_status(event["status"], at_t=event.get("t"))
        elif kind == "stop":
            tracker.record_stop(
                event.get("t"),
                event.get("reason"),
                camera_code=event.get("camera_code"),
                permission_status=event.get("permission_status"),
                finding_code=event.get("finding_code"),
            )
        elif kind == "reset":
            tracker.reset()
        elif "result" in event or "error" in event or "permission" in event:
            tracker.record_capture_message(event, at_t=event.get("t"))
        else:
            raise ValueError(f"Unsupported event record kind: {kind!r}")
    return tracker.summary(at_t=at_t)
