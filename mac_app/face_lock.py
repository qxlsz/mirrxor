"""Deterministic, pure-stdlib 5-state primary-face lock state machine for MirrXor Mac capture.

Ported from the verified prototype (`origin/qxlsz/sprint-multiface-lock-proto` `9db7b8e`,
6/6 gates passed, 92.5% passerby recovery, 0/100 silent identity swaps).

States:
    UNLOCKED -> ACQUIRING -> LOCKED -> OCCLUDED_COAST -> REACQUIRE_OR_RESET

Strict safety invariants:
    - Zero third-party dependencies (Python stdlib only).
    - Structurally blind to ground-truth person IDs (operates purely on FaceDetection boxes).
    - Monotonically incremented identity_epoch on every reset and every fresh lock so
      downstream 20 s rPPG windows never mix two people's frames.
    - Fail-closed identity-ambiguity refusal on overlapping boxes (IoU > 0.05),
      imminent path crossings, multi-match ambiguity, sustained competing foreground
      bystanders, departing primary trajectories, or coasting beyond T_COAST_MAX (0.50 s).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
import math
from typing import Any, List, Optional, Sequence, Tuple


# Fail-closed REACQUIRE_OR_RESET reasons caused by competing/overlapping foreground faces.
MULTI_FACE_RESET_REASONS: frozenset[str] = frozenset(
    {
        "ambiguous_multi_match",
        "unmatched_foreground_replacement",
        "overlapping_faces",
        "imminent_path_crossing",
        "tier2_occluding_crossover",
        "peer_foreground_intrusion",
        "competing_foreground_close",
        "competing_foreground_face",
        "sustained_borderline_bystander",
        "coast_ambiguous_overlap",
        "coast_foreign_face",
    }
)


def is_multi_face_reset_reason(reason: str) -> bool:
    """Return True when a REACQUIRE_OR_RESET reason represents a foreground multi-face conflict."""
    return reason in MULTI_FACE_RESET_REASONS


# Acquisition refusal reasons caused by competing or overlapping faces.
MULTI_FACE_ACQ_REASONS: frozenset[str] = frozenset(
    {
        "acq_overlapping_faces",
        "acq_insufficient_clearance",
        "acq_competing_foreground_face",
    }
)


def is_multi_face_acquisition_reason(reason: str) -> bool:
    """Return True when UNLOCKED/ACQUIRING refused a primary face due to competing faces."""
    if reason in MULTI_FACE_ACQ_REASONS:
        return True
    if reason.startswith("acq_aborted:"):
        return reason.split(":", 1)[1] in MULTI_FACE_ACQ_REASONS
    return False


def detections_from_boxes(
    boxes: Sequence[Sequence[float]],
    *,
    scale: float = 1.0,
    confidence: float = 0.95,
) -> List["FaceDetection"]:
    """Convert raw detector (x, y, w, h) tuples in scaled coordinates to full-frame FaceDetections.

    Fails closed by dropping malformed, non-finite, or non-positive boxes.
    """
    if not math.isfinite(scale) or scale <= 0.0:
        return []
    if not math.isfinite(confidence):
        return []
    inv = 1.0 / scale
    out: List[FaceDetection] = []
    for raw in boxes:
        if len(raw) < 4:
            continue
        x, y, w, h = float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3])
        if not (
            math.isfinite(x)
            and math.isfinite(y)
            and math.isfinite(w)
            and math.isfinite(h)
            and w > 0.0
            and h > 0.0
        ):
            continue
        out.append(
            FaceDetection(
                box=Box(x=x * inv, y=y * inv, w=w * inv, h=h * inv),
                confidence=float(confidence),
            )
        )
    return out


def box_to_scaled_tuple(box: "Box", scale: float) -> Tuple[float, float, float, float]:
    """Project a full-frame Box into detector-scaled (x, y, w, h) coordinates."""
    s = float(scale)
    return (box.x * s, box.y * s, box.w * s, box.h * s)


def face_lock_summary_payload(
    out: "LockFrameOutput",
    *,
    epoch_reset: bool = False,
) -> dict[str, Any]:
    """Build a privacy-safe, coordinate-free capture metadata dict for IPC."""
    return {
        "lock_state": out.lock_state,
        "identity_epoch": int(out.identity_epoch),
        "epoch_reset": bool(epoch_reset),
        "window_valid": bool(out.window_valid),
        "reason": str(out.reason),
        "ignored_background_faces": int(out.ignored_background_faces),
        "active_distractor_count": int(out.active_distractor_count),
    }


def make_cut_reset_output(
    lock: "PrimaryFaceLock",
    timestamp: float,
) -> "LockFrameOutput":
    """Reset lock after a pixel-level scene cut and return a fail-closed LockFrameOutput."""
    lock.reset()
    return LockFrameOutput(
        timestamp=float(timestamp),
        lock_state=lock.state.value,
        primary_box=None,
        identity_epoch=lock.identity_epoch,
        window_valid=False,
        reason="cut",
        epoch_duration_s=0.0,
        ignored_background_faces=lock.ignored_background_faces,
        active_distractor_count=0,
    )


class LockState(str, Enum):
    UNLOCKED = "UNLOCKED"
    ACQUIRING = "ACQUIRING"
    LOCKED = "LOCKED"
    OCCLUDED_COAST = "OCCLUDED_COAST"
    REACQUIRE_OR_RESET = "REACQUIRE_OR_RESET"


@dataclass(frozen=True)
class Box:
    """Axis-aligned top-left bounding box in pixel coordinates."""

    x: float
    y: float
    w: float
    h: float

    @property
    def x2(self) -> float:
        return self.x + self.w

    @property
    def y2(self) -> float:
        return self.y + self.h

    @property
    def cx(self) -> float:
        return self.x + 0.5 * self.w

    @property
    def cy(self) -> float:
        return self.y + 0.5 * self.h

    @property
    def area(self) -> float:
        return max(0.0, self.w) * max(0.0, self.h)

    @property
    def aspect_ratio(self) -> float:
        return self.w / max(self.h, 1e-6)


@dataclass(frozen=True)
class FaceDetection:
    """Single detector observation (structurally free of any ground-truth identity)."""

    box: Box
    confidence: float = 0.95
    yaw: float = 0.0
    pitch: float = 0.0


@dataclass(frozen=True)
class LockFrameOutput:
    """Per-frame state-machine output contract."""

    timestamp: float
    lock_state: str
    primary_box: Optional[Box]
    identity_epoch: int
    window_valid: bool
    reason: str
    epoch_duration_s: float
    ignored_background_faces: int
    active_distractor_count: int


@dataclass(frozen=True)
class LockConfig:
    """Locked thresholds from experiments/multiface_lock/README.md Section 1.3."""

    frame_width: float = 640.0
    frame_height: float = 480.0
    window_seconds: float = 20.0

    # Detection pre-filters & confidence hysteresis
    acq_min_conf: float = 0.65
    lock_min_conf: float = 0.50
    primary_min_width_px: float = 64.0
    primary_min_width_ratio: float = 0.12
    secondary_min_width_px: float = 32.0
    secondary_min_width_ratio: float = 0.06
    acq_max_yaw_deg: float = 30.0
    acq_max_pitch_deg: float = 25.0

    # Primary scoring & acquisition gates
    center_prior_weight: float = 0.50
    acq_max_secondary_area_ratio: float = 0.45
    acq_confirm_ticks: int = 3
    acq_confirm_min_s: float = 0.48
    acq_min_iou: float = 0.55
    acq_scale_min: float = 0.80
    acq_scale_max: float = 1.25

    # Locked association & ambiguity refusal
    match_min_iou: float = 0.45
    match_max_center_shift_w: float = 0.25
    match_scale_min: float = 0.75
    match_scale_max: float = 1.33
    abrupt_jump_ratio: float = 0.35
    overlap_iou_threshold: float = 0.05
    crossing_lookahead_s: float = 0.18
    crossing_edge_margin_w: float = 0.15

    # Two-tier secondary face classification (with hysteresis band)
    tier1_max_area_ratio: float = 0.42
    tier2_min_area_ratio: float = 0.48
    peer_foreground_area_ratio: float = 0.75
    tier2_persist_ticks: int = 2
    tier2_persist_s: float = 0.40
    borderline_persist_s: float = 1.00
    roi_clearance_w: float = 0.15

    # Velocity-bounded damped Kalman/EMA filter
    vel_clamp_w_per_s: float = 0.80
    vel_decay_tau_s: float = 0.25
    ema_tau_pos_s: float = 0.12
    ema_tau_size_s: float = 0.20

    # Departure & scale-drift guards
    depart_speed_w_per_s: float = 0.65
    edge_margin_ratio: float = 0.04
    depart_memory_s: float = 0.60
    epoch_min_scale_ratio: float = 0.65
    epoch_max_scale_ratio: float = 1.55

    # Coasting & reset
    t_coast_max: float = 0.50
    max_epoch_coast_fraction: float = 0.10
    coast_reattach_min_iou: float = 0.55
    coast_reattach_pred_min_iou: float = 0.50
    coast_reattach_max_center_w: float = 0.18
    coast_reattach_scale_min: float = 0.85
    coast_reattach_scale_max: float = 1.18
    coast_reattach_ar_min: float = 0.88
    coast_reattach_ar_max: float = 1.14
    reset_cooldown_s: float = 0.25


def _clamp(value: float, lo: float, hi: float) -> float:
    return lo if value < lo else (hi if value > hi else value)


def box_iou(a: Box, b: Box) -> float:
    """Compute exact Intersection-over-Union between two bounding boxes."""
    ix1 = max(a.x, b.x)
    iy1 = max(a.y, b.y)
    ix2 = min(a.x2, b.x2)
    iy2 = min(a.y2, b.y2)
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    union = a.area + b.area - inter
    return inter / union if union > 0.0 else 0.0


def box_edge_distance(a: Box, b: Box) -> float:
    """Shortest Euclidean distance between two axis-aligned boxes (0 if overlapping)."""
    dx = max(0.0, max(a.x - b.x2, b.x - a.x2))
    dy = max(0.0, max(a.y - b.y2, b.y - a.y2))
    return math.hypot(dx, dy)


def _clamp_box(cx: float, cy: float, w: float, h: float, fw: float, fh: float) -> Box:
    w = _clamp(w, 1.0, fw)
    h = _clamp(h, 1.0, fh)
    x = _clamp(cx - 0.5 * w, 0.0, max(0.0, fw - w))
    y = _clamp(cy - 0.5 * h, 0.0, max(0.0, fh - h))
    return Box(x=x, y=y, w=w, h=h)


class _VelocityBoundedBoxFilter:
    """Pure-stdlib velocity-bounded exponentially damped Kalman/EMA box predictor."""

    def __init__(self, initial_box: Box, timestamp: float, cfg: LockConfig) -> None:
        self.cfg = cfg
        self.cx = initial_box.cx
        self.cy = initial_box.cy
        self.w = initial_box.w
        self.h = initial_box.h
        self.vx = 0.0
        self.vy = 0.0
        self.vw = 0.0
        self.vh = 0.0
        self.last_t = timestamp

    def current_box(self) -> Box:
        return _clamp_box(
            self.cx, self.cy, self.w, self.h, self.cfg.frame_width, self.cfg.frame_height
        )

    def predict(self, timestamp: float) -> Box:
        dt = max(0.0, timestamp - self.last_t)
        if dt <= 1e-9:
            return self.current_box()
        v_cap = self.cfg.vel_clamp_w_per_s * self.w
        vs_cap = 0.30 * self.w
        vx_c = _clamp(self.vx, -v_cap, v_cap)
        vy_c = _clamp(self.vy, -v_cap, v_cap)
        vw_c = _clamp(self.vw, -vs_cap, vs_cap)
        vh_c = _clamp(self.vh, -vs_cap, vs_cap)

        tau = self.cfg.vel_decay_tau_s
        dt_eff = tau * (1.0 - math.exp(-dt / tau)) if tau > 0.0 else dt

        pred_cx = self.cx + vx_c * dt_eff
        pred_cy = self.cy + vy_c * dt_eff
        pred_w = self.w + vw_c * dt_eff
        pred_h = self.h + vh_c * dt_eff
        return _clamp_box(
            pred_cx, pred_cy, pred_w, pred_h, self.cfg.frame_width, self.cfg.frame_height
        )

    def update(self, timestamp: float, meas: Box) -> Tuple[Box, float, float]:
        """Update filter from an admissible detection; returns (box, speed_w_s, jump_ratio)."""
        dt = max(1e-3, timestamp - self.last_t)
        pred = self.predict(timestamp)

        prev_w = max(self.w, 1e-6)
        raw_vx = (meas.cx - self.cx) / dt
        raw_vy = (meas.cy - self.cy) / dt
        raw_vw = (meas.w - self.w) / dt
        raw_vh = (meas.h - self.h) / dt

        speed_w_s = math.hypot(raw_vx, raw_vy) / prev_w
        jump_ratio = max(
            abs(meas.x - pred.x),
            abs(meas.y - pred.y),
            abs(meas.w - pred.w),
            abs(meas.h - pred.h),
        ) / prev_w

        a_pos = _clamp(1.0 - math.exp(-dt / self.cfg.ema_tau_pos_s), 0.12, 0.55)
        a_size = _clamp(1.0 - math.exp(-dt / self.cfg.ema_tau_size_s), 0.12, 0.55)
        a_vel = _clamp(1.0 - math.exp(-dt / self.cfg.vel_decay_tau_s), 0.12, 0.55)

        v_cap = self.cfg.vel_clamp_w_per_s * prev_w
        vs_cap = 0.30 * prev_w

        self.cx = pred.cx + a_pos * (meas.cx - pred.cx)
        self.cy = pred.cy + a_pos * (meas.cy - pred.cy)
        self.w = pred.w + a_size * (meas.w - pred.w)
        self.h = pred.h + a_size * (meas.h - pred.h)

        self.vx = (1.0 - a_vel) * self.vx + a_vel * _clamp(raw_vx, -v_cap, v_cap)
        self.vy = (1.0 - a_vel) * self.vy + a_vel * _clamp(raw_vy, -v_cap, v_cap)
        self.vw = (1.0 - a_vel) * self.vw + a_vel * _clamp(raw_vw, -vs_cap, vs_cap)
        self.vh = (1.0 - a_vel) * self.vh + a_vel * _clamp(raw_vh, -vs_cap, vs_cap)
        self.last_t = timestamp
        return self.current_box(), speed_w_s, jump_ratio


class PrimaryFaceLock:
    """Deterministic five-state primary-face lock state machine."""

    def __init__(self, config: Optional[LockConfig] = None) -> None:
        self.cfg = config or LockConfig()
        self.state: LockState = LockState.UNLOCKED
        self.identity_epoch: int = 0
        self.ignored_background_faces: int = 0

        self._last_t: Optional[float] = None
        self._filter: Optional[_VelocityBoundedBoxFilter] = None

        # Acquisition state
        self._acq_box: Optional[Box] = None
        self._acq_start_t: Optional[float] = None
        self._acq_ticks: int = 0

        # Lock epoch & safety state
        self._epoch_start_t: Optional[float] = None
        self._epoch_anchor_w: Optional[float] = None
        self._epoch_coasted_s: float = 0.0
        self._tier2_ticks: int = 0
        self._tier2_start_t: Optional[float] = None
        self._prev_tier2_boxes: List[Box] = []
        self._borderline_start_t: Optional[float] = None
        self._last_depart_t: Optional[float] = None
        self._prev_sec_t: Optional[float] = None
        self._prev_sec_boxes: List[Box] = []

        # Coasting & reset state
        self._coast_start_t: Optional[float] = None
        self._coast_anchor_box: Optional[Box] = None
        self._coast_last_t: Optional[float] = None
        self._reset_start_t: Optional[float] = None
        self._last_reason: str = "init"

    def reset(self) -> None:
        """Hard reset back to UNLOCKED with an identity_epoch bump."""
        self.identity_epoch += 1
        self.state = LockState.UNLOCKED
        self._last_t = None
        self._reset_start_t = None
        self._clear_tracking_state()
        self._last_reason = "manual_reset"

    def set_frame_size(self, width: float, height: float) -> bool:
        """Update frame dimensions; resets fail-closed with an identity_epoch bump if active."""
        fw, fh = float(width), float(height)
        if not (math.isfinite(fw) and math.isfinite(fh) and fw > 0.0 and fh > 0.0):
            return False
        if abs(fw - self.cfg.frame_width) <= 1e-6 and abs(fh - self.cfg.frame_height) <= 1e-6:
            return False
        self.cfg = replace(self.cfg, frame_width=fw, frame_height=fh)
        if self.state in (LockState.ACQUIRING, LockState.LOCKED, LockState.OCCLUDED_COAST):
            self.identity_epoch += 1
            self.state = LockState.UNLOCKED
            self._clear_tracking_state()
            self._last_reason = "frame_size_changed"
            return True
        return False

    def _clear_tracking_state(self) -> None:
        self._filter = None
        self._acq_box = None
        self._acq_start_t = None
        self._acq_ticks = 0
        self._epoch_start_t = None
        self._epoch_anchor_w = None
        self._epoch_coasted_s = 0.0
        self._tier2_ticks = 0
        self._tier2_start_t = None
        self._prev_tier2_boxes = []
        self._borderline_start_t = None
        self._last_depart_t = None
        self._prev_sec_t = None
        self._prev_sec_boxes = []
        self._coast_start_t = None
        self._coast_anchor_box = None
        self._coast_last_t = None

    def _enter_reset(self, t: float, reason: str) -> None:
        """Transition into fail-closed REACQUIRE_OR_RESET and bump identity_epoch."""
        self.identity_epoch += 1
        self.state = LockState.REACQUIRE_OR_RESET
        self._clear_tracking_state()
        self._reset_start_t = t
        self._last_reason = reason

    def _primary_min_width(self) -> float:
        return max(
            self.cfg.primary_min_width_px,
            self.cfg.primary_min_width_ratio * min(self.cfg.frame_width, self.cfg.frame_height),
        )

    def _secondary_min_width(self) -> float:
        return max(
            self.cfg.secondary_min_width_px,
            self.cfg.secondary_min_width_ratio * min(self.cfg.frame_width, self.cfg.frame_height),
        )

    def _filter_detections(
        self, detections: Sequence[FaceDetection], min_conf: float
    ) -> List[FaceDetection]:
        min_w = self._secondary_min_width()
        out: List[FaceDetection] = []
        for d in detections:
            if d.confidence >= min_conf and d.box.w >= min_w and d.box.h >= min_w * 0.6:
                out.append(d)
        return out

    def _score_primary_candidate(self, d: FaceDetection) -> float:
        cx_frame = 0.5 * self.cfg.frame_width
        cy_frame = 0.5 * self.cfg.frame_height
        r_max = max(1e-6, 0.5 * math.hypot(self.cfg.frame_width, self.cfg.frame_height))
        dist = math.hypot(d.box.cx - cx_frame, d.box.cy - cy_frame)
        center_factor = max(0.0, 1.0 - self.cfg.center_prior_weight * (dist / r_max))
        return d.box.area * center_factor * d.confidence

    def _select_solo_primary(
        self, detections: Sequence[FaceDetection]
    ) -> Tuple[Optional[FaceDetection], str]:
        min_primary_w = self._primary_min_width()
        eligible = [
            d
            for d in detections
            if d.confidence >= self.cfg.acq_min_conf
            and d.box.w >= min_primary_w
            and abs(d.yaw) <= self.cfg.acq_max_yaw_deg
            and abs(d.pitch) <= self.cfg.acq_max_pitch_deg
        ]
        if not eligible:
            return None, "no_eligible_primary"

        # Deterministic tie-breaking by score, area, confidence, position
        best = max(
            eligible,
            key=lambda d: (
                self._score_primary_candidate(d),
                d.box.area,
                d.confidence,
                -d.box.x,
                -d.box.y,
            ),
        )
        best_area = max(best.box.area, 1e-6)
        for other in detections:
            if other is best:
                continue
            if box_iou(other.box, best.box) > self.cfg.overlap_iou_threshold:
                return None, "acq_overlapping_faces"
            if box_edge_distance(other.box, best.box) < self.cfg.roi_clearance_w * best.box.w:
                return None, "acq_insufficient_clearance"
            if (other.box.area / best_area) >= self.cfg.acq_max_secondary_area_ratio:
                return None, "acq_competing_foreground_face"

        if self._near_frame_edge(best.box):
            return None, "acq_near_frame_edge"
        return best, "acq_candidate_ok"

    def _near_frame_edge(self, box: Box) -> bool:
        mx = self.cfg.edge_margin_ratio * self.cfg.frame_width
        my = self.cfg.edge_margin_ratio * self.cfg.frame_height
        return (
            box.x <= mx
            or box.x2 >= self.cfg.frame_width - mx
            or box.y <= my
            or box.y2 >= self.cfg.frame_height - my
        )

    def _is_admissible_match(self, d: FaceDetection, pred: Box) -> bool:
        if d.confidence < self.cfg.lock_min_conf:
            return False
        if box_iou(d.box, pred) < self.cfg.match_min_iou:
            return False
        shift = math.hypot(d.box.cx - pred.cx, d.box.cy - pred.cy) / max(pred.w, 1e-6)
        if shift > self.cfg.match_max_center_shift_w:
            return False
        w_ratio = d.box.w / max(pred.w, 1e-6)
        h_ratio = d.box.h / max(pred.h, 1e-6)
        if not (self.cfg.match_scale_min <= w_ratio <= self.cfg.match_scale_max):
            return False
        if not (self.cfg.match_scale_min <= h_ratio <= self.cfg.match_scale_max):
            return False
        return True

    def _imminent_crossing(
        self, t: float, primary: Box, sec_boxes: Sequence[Box]
    ) -> bool:
        if not sec_boxes or self._prev_sec_t is None or not self._prev_sec_boxes:
            return False
        dt_sec = t - self._prev_sec_t
        if not (1e-3 <= dt_sec <= 0.45):
            return False

        pvx = self._filter.vx if self._filter is not None else 0.0
        pvy = self._filter.vy if self._filter is not None else 0.0
        lookahead_steps = (
            self.cfg.crossing_lookahead_s / 3.0,
            2.0 * self.cfg.crossing_lookahead_s / 3.0,
            self.cfg.crossing_lookahead_s,
        )

        for sb in sec_boxes:
            # Find nearest previous secondary box to estimate secondary velocity
            nearest_prev = min(
                self._prev_sec_boxes,
                key=lambda pb: math.hypot(sb.cx - pb.cx, sb.cy - pb.cy),
            )
            dist_prev = math.hypot(sb.cx - nearest_prev.cx, sb.cy - nearest_prev.cy)
            if dist_prev > 1.8 * max(primary.w, sb.w):
                continue
            svx = (sb.cx - nearest_prev.cx) / dt_sec
            svy = (sb.cy - nearest_prev.cy) / dt_sec

            # Check swept-midpoint overlap between previous tick and current tick
            # (prevents high-speed foreground crossing from tunneling between 4 Hz ticks)
            for frac in (0.25, 0.50, 0.75):
                mid_s = Box(
                    x=nearest_prev.x + frac * (sb.x - nearest_prev.x),
                    y=nearest_prev.y + frac * (sb.y - nearest_prev.y),
                    w=nearest_prev.w + frac * (sb.w - nearest_prev.w),
                    h=nearest_prev.h + frac * (sb.h - nearest_prev.h),
                )
                if box_iou(mid_s, primary) > self.cfg.overlap_iou_threshold:
                    return True

            # Predictive lookahead when secondary face is close OR foreground-sized and closing in
            area_ratio = sb.area / max(primary.area, 1e-6)
            close_edge = box_edge_distance(sb, primary) < self.cfg.crossing_edge_margin_w * primary.w
            if close_edge or area_ratio >= self.cfg.tier1_max_area_ratio:
                steps = (
                    (0.08, 0.16, 0.26)
                    if area_ratio >= self.cfg.tier1_max_area_ratio
                    else lookahead_steps
                )
                for u in steps:
                    proj_s = Box(sb.x + svx * u, sb.y + svy * u, sb.w, sb.h)
                    proj_p = Box(primary.x + pvx * u, primary.y + pvy * u, primary.w, primary.h)
                    if box_iou(proj_s, proj_p) > self.cfg.overlap_iou_threshold:
                        return True
        return False

    def _is_departing_active(self, t: float) -> bool:
        return (
            self._last_depart_t is not None
            and (t - self._last_depart_t) <= self.cfg.depart_memory_s
        )

    def _compute_window_status(self, t: float) -> Tuple[bool, float]:
        if self.state not in (LockState.LOCKED, LockState.OCCLUDED_COAST):
            return False, 0.0
        if self._epoch_start_t is None:
            return False, 0.0
        dur = max(0.0, t - self._epoch_start_t)
        coast_frac = self._epoch_coasted_s / max(dur, 1e-6)
        valid = (
            dur >= self.cfg.window_seconds - 1e-9
            and coast_frac <= self.cfg.max_epoch_coast_fraction + 1e-9
        )
        return valid, dur

    def step(
        self,
        timestamp: float,
        detections: Sequence[FaceDetection],
        *,
        is_detector_tick: bool = True,
    ) -> LockFrameOutput:
        """Advance the 5-state machine by one frame."""
        t = float(timestamp)
        if self._last_t is not None and t < self._last_t:
            raise ValueError(f"Non-monotonic timestamp: {t} < {self._last_t}")
        if self._last_t is not None and (t - self._last_t) > self.cfg.t_coast_max + 0.05:
            if self.state in (LockState.LOCKED, LockState.OCCLUDED_COAST, LockState.ACQUIRING):
                self._enter_reset(t, "timestamp_gap")
        self._last_t = t

        active_distractors = 0

        # 1. REACQUIRE_OR_RESET cooldown handling
        if self.state == LockState.REACQUIRE_OR_RESET:
            assert self._reset_start_t is not None
            if (t - self._reset_start_t) >= self.cfg.reset_cooldown_s - 1e-9:
                self.state = LockState.UNLOCKED
                self._reset_start_t = None
                self._last_reason = "reset_cooldown_complete"
            else:
                return LockFrameOutput(
                    timestamp=t,
                    lock_state=self.state.value,
                    primary_box=None,
                    identity_epoch=self.identity_epoch,
                    window_valid=False,
                    reason=self._last_reason,
                    epoch_duration_s=0.0,
                    ignored_background_faces=self.ignored_background_faces,
                    active_distractor_count=0,
                )

        # 2. UNLOCKED handling
        if self.state == LockState.UNLOCKED:
            if is_detector_tick:
                filtered = self._filter_detections(detections, self.cfg.lock_min_conf)
                cand, reason = self._select_solo_primary(filtered)
                if cand is not None:
                    self.state = LockState.ACQUIRING
                    self._acq_box = cand.box
                    self._acq_start_t = t
                    self._acq_ticks = 1
                    self._last_reason = "acquiring_started"
                    active_distractors = max(0, len(filtered) - 1)
                else:
                    self._last_reason = reason
            primary_out = self._acq_box if self.state == LockState.ACQUIRING else None
            return LockFrameOutput(
                timestamp=t,
                lock_state=self.state.value,
                primary_box=primary_out,
                identity_epoch=self.identity_epoch,
                window_valid=False,
                reason=self._last_reason,
                epoch_duration_s=0.0,
                ignored_background_faces=self.ignored_background_faces,
                active_distractor_count=active_distractors,
            )

        # 3. ACQUIRING handling
        if self.state == LockState.ACQUIRING:
            assert self._acq_box is not None and self._acq_start_t is not None
            if is_detector_tick:
                filtered = self._filter_detections(detections, self.cfg.lock_min_conf)
                cand, reason = self._select_solo_primary(filtered)
                if cand is None:
                    self.state = LockState.UNLOCKED
                    self._clear_tracking_state()
                    self._last_reason = f"acq_aborted:{reason}"
                else:
                    iou = box_iou(cand.box, self._acq_box)
                    w_ratio = cand.box.w / max(self._acq_box.w, 1e-6)
                    h_ratio = cand.box.h / max(self._acq_box.h, 1e-6)
                    consistent = (
                        iou >= self.cfg.acq_min_iou
                        and self.cfg.acq_scale_min <= w_ratio <= self.cfg.acq_scale_max
                        and self.cfg.acq_scale_min <= h_ratio <= self.cfg.acq_scale_max
                    )
                    if not consistent:
                        self.state = LockState.UNLOCKED
                        self._clear_tracking_state()
                        self._last_reason = "acq_inconsistent_box"
                    else:
                        self._acq_ticks += 1
                        self._acq_box = cand.box
                        active_distractors = max(0, len(filtered) - 1)
                        if (
                            self._acq_ticks >= self.cfg.acq_confirm_ticks
                            and (t - self._acq_start_t) >= self.cfg.acq_confirm_min_s - 1e-9
                        ):
                            self.identity_epoch += 1
                            self.state = LockState.LOCKED
                            self._filter = _VelocityBoundedBoxFilter(cand.box, t, self.cfg)
                            self._epoch_start_t = t
                            self._epoch_anchor_w = cand.box.w
                            self._epoch_coasted_s = 0.0
                            self._tier2_ticks = 0
                            self._tier2_start_t = None
                            self._borderline_start_t = None
                            self._last_depart_t = None
                            self._prev_sec_t = t
                            self._prev_sec_boxes = [
                                d.box for d in filtered if d is not cand
                            ]
                            self._last_reason = "lock_acquired"
                        else:
                            self._last_reason = "acquiring_confirming"
            primary_out = (
                self._filter.current_box()
                if self.state == LockState.LOCKED and self._filter is not None
                else self._acq_box
            )
            window_valid, dur = self._compute_window_status(t)
            return LockFrameOutput(
                timestamp=t,
                lock_state=self.state.value,
                primary_box=primary_out,
                identity_epoch=self.identity_epoch,
                window_valid=window_valid,
                reason=self._last_reason,
                epoch_duration_s=dur,
                ignored_background_faces=self.ignored_background_faces,
                active_distractor_count=active_distractors,
            )

        # 4. LOCKED handling
        if self.state == LockState.LOCKED:
            assert self._filter is not None and self._epoch_anchor_w is not None
            pred_box = self._filter.predict(t)
            if not is_detector_tick:
                window_valid, dur = self._compute_window_status(t)
                return LockFrameOutput(
                    timestamp=t,
                    lock_state=self.state.value,
                    primary_box=pred_box,
                    identity_epoch=self.identity_epoch,
                    window_valid=window_valid,
                    reason="locked_predict",
                    epoch_duration_s=dur,
                    ignored_background_faces=self.ignored_background_faces,
                    active_distractor_count=0,
                )

            filtered = self._filter_detections(detections, self.cfg.lock_min_conf)
            admissible = [d for d in filtered if self._is_admissible_match(d, pred_box)]

            # Refusal #1: Multiple admissible matches -> immediate ambiguity reset
            if len(admissible) > 1:
                self._enter_reset(t, "ambiguous_multi_match")
                return LockFrameOutput(
                    timestamp=t,
                    lock_state=self.state.value,
                    primary_box=None,
                    identity_epoch=self.identity_epoch,
                    window_valid=False,
                    reason=self._last_reason,
                    epoch_duration_s=0.0,
                    ignored_background_faces=self.ignored_background_faces,
                    active_distractor_count=len(filtered),
                )

            # No admissible match -> depart/foreign check or OCCLUDED_COAST
            if len(admissible) == 0:
                last_area = max(pred_box.area, 1e-6)
                foreign_fg = any(
                    (d.box.area / last_area) >= self.cfg.acq_max_secondary_area_ratio
                    or box_iou(d.box, pred_box) > self.cfg.overlap_iou_threshold
                    for d in filtered
                )
                if self._is_departing_active(t) or self._near_frame_edge(pred_box):
                    self._enter_reset(t, "primary_departed")
                elif foreign_fg:
                    self._enter_reset(t, "unmatched_foreground_replacement")
                else:
                    self.state = LockState.OCCLUDED_COAST
                    self._coast_start_t = t
                    self._coast_last_t = t
                    self._coast_anchor_box = self._filter.current_box()
                    self._last_reason = "entered_occluded_coast"
                primary_out = (
                    pred_box if self.state == LockState.OCCLUDED_COAST else None
                )
                window_valid, dur = self._compute_window_status(t)
                return LockFrameOutput(
                    timestamp=t,
                    lock_state=self.state.value,
                    primary_box=primary_out,
                    identity_epoch=self.identity_epoch,
                    window_valid=window_valid,
                    reason=self._last_reason,
                    epoch_duration_s=dur,
                    ignored_background_faces=self.ignored_background_faces,
                    active_distractor_count=len(filtered),
                )

            # Unique admissible match found
            matched = admissible[0]
            secondaries = [d for d in filtered if d is not matched]
            sec_boxes = [d.box for d in secondaries]

            # Refusal #2: Overlap with ANY secondary face -> immediate reset
            for sb in sec_boxes:
                if (
                    box_iou(sb, matched.box) > self.cfg.overlap_iou_threshold
                    or box_iou(sb, pred_box) > self.cfg.overlap_iou_threshold
                ):
                    self._enter_reset(t, "overlapping_faces")
                    return LockFrameOutput(
                        timestamp=t,
                        lock_state=self.state.value,
                        primary_box=None,
                        identity_epoch=self.identity_epoch,
                        window_valid=False,
                        reason=self._last_reason,
                        epoch_duration_s=0.0,
                        ignored_background_faces=self.ignored_background_faces,
                        active_distractor_count=len(sec_boxes),
                    )

            # Refusal #3: Swept or imminent path crossing -> immediate reset
            if self._imminent_crossing(t, matched.box, sec_boxes):
                self._enter_reset(t, "imminent_path_crossing")
                return LockFrameOutput(
                    timestamp=t,
                    lock_state=self.state.value,
                    primary_box=None,
                    identity_epoch=self.identity_epoch,
                    window_valid=False,
                    reason=self._last_reason,
                    epoch_duration_s=0.0,
                    ignored_background_faces=self.ignored_background_faces,
                    active_distractor_count=len(sec_boxes),
                )

            # Update velocity-bounded box filter & check abrupt jump / scale drift
            updated_box, speed_w_s, jump_ratio = self._filter.update(t, matched.box)
            scale_vs_epoch = matched.box.w / max(self._epoch_anchor_w, 1e-6)
            if jump_ratio > self.cfg.abrupt_jump_ratio:
                self._enter_reset(t, "abrupt_box_jump")
                return LockFrameOutput(
                    timestamp=t,
                    lock_state=self.state.value,
                    primary_box=None,
                    identity_epoch=self.identity_epoch,
                    window_valid=False,
                    reason=self._last_reason,
                    epoch_duration_s=0.0,
                    ignored_background_faces=self.ignored_background_faces,
                    active_distractor_count=len(sec_boxes),
                )
            if (
                matched.box.w < self._primary_min_width()
                or not (
                    self.cfg.epoch_min_scale_ratio
                    <= scale_vs_epoch
                    <= self.cfg.epoch_max_scale_ratio
                )
            ):
                self._enter_reset(t, "primary_scale_drift")
                return LockFrameOutput(
                    timestamp=t,
                    lock_state=self.state.value,
                    primary_box=None,
                    identity_epoch=self.identity_epoch,
                    window_valid=False,
                    reason=self._last_reason,
                    epoch_duration_s=0.0,
                    ignored_background_faces=self.ignored_background_faces,
                    active_distractor_count=len(sec_boxes),
                )

            # Track departing trajectory (fast motion or touching frame boundary)
            if speed_w_s >= self.cfg.depart_speed_w_per_s or self._near_frame_edge(matched.box):
                self._last_depart_t = t

            # Two-tier secondary face classification
            prim_area = max(matched.box.area, 1e-6)
            has_tier2 = False
            has_borderline = False
            immediate_close_fg = False
            immediate_peer_fg = False
            cur_tier2_boxes: List[Box] = []
            for sb in sec_boxes:
                area_ratio = sb.area / prim_area
                edge_d = box_edge_distance(sb, matched.box)
                close_clearance = edge_d < self.cfg.roi_clearance_w * matched.box.w
                if area_ratio >= self.cfg.peer_foreground_area_ratio:
                    immediate_peer_fg = True
                    break
                if area_ratio >= self.cfg.tier2_min_area_ratio and close_clearance:
                    immediate_close_fg = True
                    break
                if area_ratio >= self.cfg.tier2_min_area_ratio or (
                    close_clearance and area_ratio >= 0.30
                ):
                    has_tier2 = True
                    cur_tier2_boxes.append(sb)
                elif area_ratio > self.cfg.tier1_max_area_ratio or close_clearance:
                    has_borderline = True

            # Guard against a foreground bystander stepping directly in front of the
            # primary user between detector ticks (collapsing 2 detections into 1).
            if not has_tier2 and not immediate_peer_fg and self._prev_tier2_boxes:
                near_prev_tier2 = any(
                    box_edge_distance(pb, matched.box) < 1.2 * matched.box.w
                    for pb in self._prev_tier2_boxes
                )
                if near_prev_tier2:
                    self._enter_reset(t, "tier2_occluding_crossover")
                    return LockFrameOutput(
                        timestamp=t,
                        lock_state=self.state.value,
                        primary_box=None,
                        identity_epoch=self.identity_epoch,
                        window_valid=False,
                        reason=self._last_reason,
                        epoch_duration_s=0.0,
                        ignored_background_faces=self.ignored_background_faces,
                        active_distractor_count=len(sec_boxes),
                    )

            self._prev_sec_t = t
            self._prev_sec_boxes = sec_boxes
            self._prev_tier2_boxes = cur_tier2_boxes

            if immediate_peer_fg or immediate_close_fg:
                reason_fg = (
                    "peer_foreground_intrusion"
                    if immediate_peer_fg
                    else "competing_foreground_close"
                )
                self._enter_reset(t, reason_fg)
                return LockFrameOutput(
                    timestamp=t,
                    lock_state=self.state.value,
                    primary_box=None,
                    identity_epoch=self.identity_epoch,
                    window_valid=False,
                    reason=self._last_reason,
                    epoch_duration_s=0.0,
                    ignored_background_faces=self.ignored_background_faces,
                    active_distractor_count=len(sec_boxes),
                )

            if has_tier2:
                if self._tier2_start_t is None:
                    self._tier2_start_t = t
                self._tier2_ticks += 1
                if (
                    self._tier2_ticks >= self.cfg.tier2_persist_ticks
                    and (t - self._tier2_start_t) >= self.cfg.tier2_persist_s - 1e-9
                ):
                    self._enter_reset(t, "competing_foreground_face")
                    return LockFrameOutput(
                        timestamp=t,
                        lock_state=self.state.value,
                        primary_box=None,
                        identity_epoch=self.identity_epoch,
                        window_valid=False,
                        reason=self._last_reason,
                        epoch_duration_s=0.0,
                        ignored_background_faces=self.ignored_background_faces,
                        active_distractor_count=len(sec_boxes),
                    )
                self._last_reason = "tier2_warning"
            elif has_borderline:
                if self._borderline_start_t is None:
                    self._borderline_start_t = t
                if (t - self._borderline_start_t) >= self.cfg.borderline_persist_s - 1e-9:
                    self._enter_reset(t, "sustained_borderline_bystander")
                    return LockFrameOutput(
                        timestamp=t,
                        lock_state=self.state.value,
                        primary_box=None,
                        identity_epoch=self.identity_epoch,
                        window_valid=False,
                        reason=self._last_reason,
                        epoch_duration_s=0.0,
                        ignored_background_faces=self.ignored_background_faces,
                        active_distractor_count=len(sec_boxes),
                    )
                self._last_reason = "borderline_hysteresis"
            else:
                self._tier2_ticks = 0
                self._tier2_start_t = None
                self._borderline_start_t = None
                if sec_boxes:
                    self.ignored_background_faces += len(sec_boxes)
                    self._last_reason = "locked_ignoring_tier1_distractor"
                else:
                    self._last_reason = "locked_clean"

            window_valid, dur = self._compute_window_status(t)
            return LockFrameOutput(
                timestamp=t,
                lock_state=self.state.value,
                primary_box=updated_box,
                identity_epoch=self.identity_epoch,
                window_valid=window_valid,
                reason=self._last_reason,
                epoch_duration_s=dur,
                ignored_background_faces=self.ignored_background_faces,
                active_distractor_count=len(sec_boxes),
            )

        # 5. OCCLUDED_COAST handling
        assert (
            self.state == LockState.OCCLUDED_COAST
            and self._filter is not None
            and self._coast_start_t is not None
            and self._coast_anchor_box is not None
            and self._coast_last_t is not None
        )
        dt_coast_step = max(0.0, t - self._coast_last_t)
        self._epoch_coasted_s += dt_coast_step
        self._coast_last_t = t

        coast_elapsed = t - self._coast_start_t
        if coast_elapsed > self.cfg.t_coast_max + 1e-9:
            self._enter_reset(t, "coast_timeout")
            return LockFrameOutput(
                timestamp=t,
                lock_state=self.state.value,
                primary_box=None,
                identity_epoch=self.identity_epoch,
                window_valid=False,
                reason=self._last_reason,
                epoch_duration_s=0.0,
                ignored_background_faces=self.ignored_background_faces,
                active_distractor_count=0,
            )

        pred_box = self._filter.predict(t)
        anchor = self._coast_anchor_box

        if not is_detector_tick:
            window_valid, dur = self._compute_window_status(t)
            return LockFrameOutput(
                timestamp=t,
                lock_state=self.state.value,
                primary_box=pred_box,
                identity_epoch=self.identity_epoch,
                window_valid=window_valid,
                reason="coasting_predict",
                epoch_duration_s=dur,
                ignored_background_faces=self.ignored_background_faces,
                active_distractor_count=0,
            )

        filtered = self._filter_detections(detections, self.cfg.lock_min_conf)
        anchor_area = max(anchor.area, 1e-6)
        overlapping_anchor = [
            d for d in filtered if box_iou(d.box, anchor) > self.cfg.overlap_iou_threshold
        ]

        # Multiple detections overlapping anchor -> immediate reset
        if len(overlapping_anchor) > 1:
            self._enter_reset(t, "coast_ambiguous_overlap")
            return LockFrameOutput(
                timestamp=t,
                lock_state=self.state.value,
                primary_box=None,
                identity_epoch=self.identity_epoch,
                window_valid=False,
                reason=self._last_reason,
                epoch_duration_s=0.0,
                ignored_background_faces=self.ignored_background_faces,
                active_distractor_count=len(filtered),
            )

        # No overlap with anchor yet: ensure no foreign foreground face appeared during coast
        if len(overlapping_anchor) == 0:
            foreign_fg = any(
                (d.box.area / anchor_area) >= self.cfg.acq_max_secondary_area_ratio
                for d in filtered
            )
            if foreign_fg:
                self._enter_reset(t, "coast_foreign_face")
                return LockFrameOutput(
                    timestamp=t,
                    lock_state=self.state.value,
                    primary_box=None,
                    identity_epoch=self.identity_epoch,
                    window_valid=False,
                    reason=self._last_reason,
                    epoch_duration_s=0.0,
                    ignored_background_faces=self.ignored_background_faces,
                    active_distractor_count=len(filtered),
                )
            if filtered:
                self.ignored_background_faces += len(filtered)
            window_valid, dur = self._compute_window_status(t)
            return LockFrameOutput(
                timestamp=t,
                lock_state=self.state.value,
                primary_box=pred_box,
                identity_epoch=self.identity_epoch,
                window_valid=window_valid,
                reason="coasting_waiting",
                epoch_duration_s=dur,
                ignored_background_faces=self.ignored_background_faces,
                active_distractor_count=len(filtered),
            )

        # Exactly one candidate overlaps anchor -> apply strict re-attachment gate
        cand = overlapping_anchor[0]
        secondaries = [d for d in filtered if d is not cand]
        center_shift = math.hypot(cand.box.cx - anchor.cx, cand.box.cy - anchor.cy) / max(
            anchor.w, 1e-6
        )
        w_ratio = cand.box.w / max(anchor.w, 1e-6)
        h_ratio = cand.box.h / max(anchor.h, 1e-6)
        ar_ratio = cand.box.aspect_ratio / max(anchor.aspect_ratio, 1e-6)
        secondaries_safe = all(
            box_iou(s.box, cand.box) <= self.cfg.overlap_iou_threshold
            and (s.box.area / max(cand.box.area, 1e-6)) <= self.cfg.tier1_max_area_ratio
            and box_edge_distance(s.box, cand.box) >= self.cfg.roi_clearance_w * cand.box.w
            for s in secondaries
        )

        strict_ok = (
            box_iou(cand.box, anchor) >= self.cfg.coast_reattach_min_iou
            and box_iou(cand.box, pred_box) >= self.cfg.coast_reattach_pred_min_iou
            and center_shift <= self.cfg.coast_reattach_max_center_w
            and self.cfg.coast_reattach_scale_min <= w_ratio <= self.cfg.coast_reattach_scale_max
            and self.cfg.coast_reattach_scale_min <= h_ratio <= self.cfg.coast_reattach_scale_max
            and self.cfg.coast_reattach_ar_min <= ar_ratio <= self.cfg.coast_reattach_ar_max
            and secondaries_safe
        )
        if not strict_ok:
            self._enter_reset(t, "coast_reattach_rejected")
            return LockFrameOutput(
                timestamp=t,
                lock_state=self.state.value,
                primary_box=None,
                identity_epoch=self.identity_epoch,
                window_valid=False,
                reason=self._last_reason,
                epoch_duration_s=0.0,
                ignored_background_faces=self.ignored_background_faces,
                active_distractor_count=len(filtered),
            )

        # Clean seamless coast recovery in the SAME identity_epoch!
        updated_box, _, _ = self._filter.update(t, cand.box)
        self.state = LockState.LOCKED
        self._coast_start_t = None
        self._coast_anchor_box = None
        self._coast_last_t = None
        self._prev_sec_t = t
        self._prev_sec_boxes = [s.box for s in secondaries]
        if secondaries:
            self.ignored_background_faces += len(secondaries)
        self._last_reason = "coast_reattached"
        window_valid, dur = self._compute_window_status(t)
        return LockFrameOutput(
            timestamp=t,
            lock_state=self.state.value,
            primary_box=updated_box,
            identity_epoch=self.identity_epoch,
            window_valid=window_valid,
            reason=self._last_reason,
            epoch_duration_s=dur,
            ignored_background_faces=self.ignored_background_faces,
            active_distractor_count=len(secondaries),
        )
