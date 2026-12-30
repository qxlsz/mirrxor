"""Reference baseline trackers for apples-to-apples comparison on the 200-scenario suite.

1. CurrentStrictVetoTracker: Models MirrXor's current macpulse/stream.py & pulse/video.py
   behavior — immediately invalidates the 20 s window on any detector tick with
   len(faces) != 1, box jump > 0.35 * w, or width < 64 px.
2. NaiveLargestFaceTracker: Models the unsafe relaxation ("just pick the largest face
   every tick") without a fail-closed multi-face state machine, overlap refusal, or
   identity_epoch invalidation.
"""

from __future__ import annotations

from typing import Optional, Sequence

from .lock import Box, FaceDetection, LockConfig, LockFrameOutput, LockState


class CurrentStrictVetoTracker:
    """Models current macpulse/stream.py single-tick len(faces) != 1 invalidation."""

    def __init__(self, config: Optional[LockConfig] = None) -> None:
        self.cfg = config or LockConfig()
        self.identity_epoch = 0
        self._box: Optional[Box] = None
        self._epoch_start_t: Optional[float] = None
        self._last_reason = "init"

    def step(
        self,
        timestamp: float,
        detections: Sequence[FaceDetection],
        *,
        is_detector_tick: bool = True,
    ) -> LockFrameOutput:
        t = float(timestamp)
        if is_detector_tick:
            valid = [d for d in detections if d.confidence >= self.cfg.lock_min_conf]
            if len(valid) != 1:
                if self._box is not None:
                    self.identity_epoch += 1
                self._box = None
                self._epoch_start_t = None
                self._last_reason = "multiple_faces" if len(valid) > 1 else "no_face"
            else:
                new_box = valid[0].box
                if new_box.w < self.cfg.primary_min_width_px:
                    if self._box is not None:
                        self.identity_epoch += 1
                    self._box = None
                    self._epoch_start_t = None
                    self._last_reason = "low_resolution"
                elif self._box is not None:
                    jump = max(
                        abs(new_box.x - self._box.x),
                        abs(new_box.y - self._box.y),
                        abs(new_box.w - self._box.w),
                        abs(new_box.h - self._box.h),
                    )
                    if jump > self._box.w * self.cfg.abrupt_jump_ratio:
                        self.identity_epoch += 1
                        self._box = None
                        self._epoch_start_t = None
                        self._last_reason = "motion"
                    else:
                        # Mirrors macpulse/stream.py: new = 0.88 * box + 0.12 * new
                        self._box = Box(
                            0.88 * self._box.x + 0.12 * new_box.x,
                            0.88 * self._box.y + 0.12 * new_box.y,
                            0.88 * self._box.w + 0.12 * new_box.w,
                            0.88 * self._box.h + 0.12 * new_box.h,
                        )
                        self._last_reason = "locked_strict"
                else:
                    self.identity_epoch += 1
                    self._box = new_box
                    self._epoch_start_t = t
                    self._last_reason = "locked_strict_start"

        if self._box is None or self._epoch_start_t is None:
            return LockFrameOutput(
                timestamp=t,
                lock_state=LockState.UNLOCKED.value,
                primary_box=None,
                identity_epoch=self.identity_epoch,
                window_valid=False,
                reason=self._last_reason,
                epoch_duration_s=0.0,
                ignored_background_faces=0,
                active_distractor_count=max(0, len(detections) - 1),
            )

        dur = max(0.0, t - self._epoch_start_t)
        return LockFrameOutput(
            timestamp=t,
            lock_state=LockState.LOCKED.value,
            primary_box=self._box,
            identity_epoch=self.identity_epoch,
            window_valid=dur >= self.cfg.window_seconds - 1e-9,
            reason=self._last_reason,
            epoch_duration_s=dur,
            ignored_background_faces=0,
            active_distractor_count=0,
        )


class NaiveLargestFaceTracker:
    """Unsafe baseline: always tracks the largest face without overlap/swap refusal."""

    def __init__(self, config: Optional[LockConfig] = None) -> None:
        self.cfg = config or LockConfig()
        self.identity_epoch = 0
        self._box: Optional[Box] = None
        self._epoch_start_t: Optional[float] = None
        self._last_seen_t: Optional[float] = None
        self._last_reason = "init"
        self.ignored_background_faces = 0

    def step(
        self,
        timestamp: float,
        detections: Sequence[FaceDetection],
        *,
        is_detector_tick: bool = True,
    ) -> LockFrameOutput:
        t = float(timestamp)
        active_sec = 0
        if is_detector_tick:
            valid = [
                d
                for d in detections
                if d.confidence >= self.cfg.lock_min_conf and d.box.w >= self.cfg.primary_min_width_px
            ]
            if valid:
                best = max(valid, key=lambda d: (d.box.area, d.confidence))
                active_sec = len(valid) - 1
                self.ignored_background_faces += active_sec
                if self._box is None:
                    self.identity_epoch += 1
                    self._epoch_start_t = t
                self._box = best.box
                self._last_seen_t = t
                self._last_reason = "naive_largest"
            elif self._last_seen_t is not None and (t - self._last_seen_t) > 2.5:
                # Only resets after a long total disappearance (>2.5 s)
                self.identity_epoch += 1
                self._box = None
                self._epoch_start_t = None
                self._last_seen_t = None
                self._last_reason = "naive_timeout"

        if self._box is None or self._epoch_start_t is None:
            return LockFrameOutput(
                timestamp=t,
                lock_state=LockState.UNLOCKED.value,
                primary_box=None,
                identity_epoch=self.identity_epoch,
                window_valid=False,
                reason=self._last_reason,
                epoch_duration_s=0.0,
                ignored_background_faces=self.ignored_background_faces,
                active_distractor_count=0,
            )

        dur = max(0.0, t - self._epoch_start_t)
        return LockFrameOutput(
            timestamp=t,
            lock_state=LockState.LOCKED.value,
            primary_box=self._box,
            identity_epoch=self.identity_epoch,
            window_valid=dur >= self.cfg.window_seconds - 1e-9,
            reason=self._last_reason,
            epoch_duration_s=dur,
            ignored_background_faces=self.ignored_background_faces,
            active_distractor_count=active_sec,
        )
