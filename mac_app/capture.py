"""Short-lived camera owner. Only the UI launches this after consent."""
from collections import OrderedDict
import json
import math
import os
import sys
import threading
import time
import zlib

import cv2
import numpy as np

from .camera_status import (
    BRIDGE_READ_DISCONTINUITY,
    CLOCK_CHANGED_NOTE,
    make_host_environment,
    open_error_payload,
    read_error_message,
)
from .face_lock import (
    Box,
    FaceDetection,
    LockConfig,
    LockState,
    PrimaryFaceLock,
    box_iou,
    box_to_scaled_tuple,
    detections_from_boxes,
    face_lock_summary_payload,
    is_multi_face_acquisition_reason,
    is_multi_face_reset_reason,
    make_cut_reset_output,
)
from .short_window_pos import ShortWindowPOSGuard
from .vision_roi_bridge import (
    LiveVisionROIProvider,
    is_vision_roi_enabled,
    make_vision_error_output,
    to_primary_face_lock_detections,
    vision_roi_telemetry_payload,
)


def _sample_bg_strip_rgb(frame, strip):
    if not isinstance(strip, dict) or strip.get("valid") is not True:
        return None
    box = strip.get("box")
    if not isinstance(box, dict):
        return None
    try:
        x = float(box["x"])
        y = float(box["y"])
        w = float(box["width"])
        h = float(box["height"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (
        math.isfinite(x)
        and math.isfinite(y)
        and math.isfinite(w)
        and math.isfinite(h)
        and w > 0.0
        and h > 0.0
    ):
        return None
    fh, fw = frame.shape[:2]
    x1 = max(0, min(fw, int(math.floor(x))))
    y1 = max(0, min(fh, int(math.floor(y))))
    x2 = max(x1, min(fw, int(math.ceil(x + w))))
    y2 = max(y1, min(fh, int(math.ceil(y + h))))
    if x2 <= x1 or y2 <= y1:
        return None
    patch = frame[y1:y2, x1:x2]
    if patch.size == 0:
        return None
    means = patch.mean(axis=(0, 1))
    if len(means) < 3:
        return None
    b_mean, g_mean, r_mean = float(means[0]), float(means[1]), float(means[2])
    if not (math.isfinite(r_mean) and math.isfinite(g_mean) and math.isfinite(b_mean)):
        return None
    return (round(r_mean, 4), round(g_mean, 4), round(b_mean, 4))


def _vision_candidates_to_face_detections(frame_output):
    detections = []
    for cand in to_primary_face_lock_detections(frame_output):
        x, y, w, h = cand["box"]
        # Apple Vision's face box starts ~17% lower and is ~85% as large as OpenCV Haar's;
        # rescale to Haar forehead-to-chin proportions so forehead ROIs stay above eyebrows.
        detections.append(
            FaceDetection(
                box=Box(
                    x=x - 0.075 * w / 0.85,
                    y=y - 0.17 * h / 0.85,
                    w=w / 0.85,
                    h=h / 0.85,
                ),
                confidence=float(cand["confidence"]),
                yaw=float(cand["yaw"]),
                pitch=float(cand["pitch"]),
            )
        )
    return detections


def _has_overlapping_candidates(detections, overlap_iou_threshold):
    n = len(detections)
    for i in range(n):
        for j in range(i + 1, n):
            if box_iou(detections[i].box, detections[j].box) > overlap_iou_threshold:
                return True
    return False


class _LockedBoxDetector:
    """Thin detector proxy supplying only the locked primary box to StreamingDecoder."""

    def __init__(self, guard):
        self._guard = guard

    def detectMultiScale(self, *args, **kwargs):
        box = self._guard._pending_box_scaled
        if box is None:
            return ()
        return np.array([box], dtype=float)


class FaceLockGuard:
    """Wraps a StreamingDecoder with the 5-state PrimaryFaceLock state machine.

    Background Tier-1 passersby and persistent smaller background faces are filtered
    out while LOCKED so they never wipe out a seated user's 20 s recording. Any
    identity_epoch bump immediately resets the underlying decoder's optical buffer
    while preserving strictly monotonic reading_id values.
    """

    DETECT_INTERVAL_S = 0.24
    SECOND_FACE_MEMORY_S = 10.0

    def __init__(self, decoder, lock=None, *, vision_roi_provider=None):
        self.decoder = decoder
        if isinstance(lock, PrimaryFaceLock):
            self.lock = lock
        elif isinstance(lock, LockConfig):
            self.lock = PrimaryFaceLock(lock)
        else:
            self.lock = PrimaryFaceLock()
        self._raw_detector = decoder.detector
        self._pending_box_scaled = None
        self.decoder.detector = _LockedBoxDetector(self)
        self.vision_roi_provider = vision_roi_provider
        self._offset = 0
        self._sequence = 0
        self._next_detect_t = None
        self._last_t = None
        self._last_epoch = self.lock.identity_epoch
        self.last_output = None
        self.last_epoch_reset = False
        self.last_vision_telemetry = None
        self._last_detect_count = 0
        self._second_face_t = None

    def _blank(self, status):
        return dict(
            reading_id=self._sequence,
            window_start=None,
            window_end=None,
            status=status,
            progress=0.0,
            bpm=None,
            rois=[],
            trace=[],
            scores=[],
            bpm_axis=[],
        )

    def _reset_vision_provider(self):
        self.last_vision_telemetry = None
        provider = self.vision_roi_provider
        if provider is None:
            return
        reset_fn = getattr(provider, "reset", None)
        if callable(reset_fn):
            try:
                reset_fn()
            except Exception:
                pass

    def _reset_decoder_internal(self):
        self._offset = self._sequence
        self._pending_box_scaled = None
        self.decoder.reset()

    def reset(self):
        self._offset = 0
        self._sequence = 0
        self._next_detect_t = None
        self._last_t = None
        self._pending_box_scaled = None
        self.lock.reset()
        self._last_epoch = self.lock.identity_epoch
        self.last_output = None
        self.last_epoch_reset = False
        self._last_detect_count = 0
        # Preserve _second_face_t across freeze/replay resets so a brief stall during user
        # departure cannot clear recent bystander memory (B7).
        self._reset_vision_provider()
        self.decoder.reset()

    def status_payload(self):
        if self.last_output is None:
            return None
        return face_lock_summary_payload(
            self.last_output,
            epoch_reset=self.last_epoch_reset,
        )

    def vision_roi_payload(self):
        if self.vision_roi_provider is None:
            return None
        return self.last_vision_telemetry

    def _step_vision_roi(self, frame, t, w, h):
        provider = self.vision_roi_provider
        try:
            process_frame = getattr(provider, "process_frame", None)
            process_bgra = getattr(provider, "process_bgra", None)
            if callable(process_frame):
                raw_out = process_frame(frame, t)
            elif callable(process_bgra):
                bgra = np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGR2BGRA))
                raw_out = process_bgra(bgra.tobytes(), w, h, w * 4, t)
            elif callable(provider):
                raw_out = provider(frame, t)
            else:
                raw_out = make_vision_error_output(t, w, h, "vision_unavailable")
        except Exception:
            raw_out = make_vision_error_output(t, w, h, "vision_error")

        if not isinstance(raw_out, dict):
            raw_out = make_vision_error_output(t, w, h, "vision_error")

        left_rgb = _sample_bg_strip_rgb(frame, raw_out.get("left_background")) if raw_out.get("valid") is True else None
        right_rgb = _sample_bg_strip_rgb(frame, raw_out.get("right_background")) if raw_out.get("valid") is True else None
        telemetry = vision_roi_telemetry_payload(
            raw_out,
            left_bg_rgb=left_rgb,
            right_bg_rgb=right_rgb,
        )
        self.last_vision_telemetry = telemetry

        vision_detections = _vision_candidates_to_face_detections(raw_out)
        if telemetry["valid"]:
            if telemetry["mode"] == "tracked":
                return False, ()
            return True, vision_detections

        # Fail closed on empty/invalid landmarks: never allow acquiring or extending lock,
        # while still triggering immediate overlap refusal if already LOCKED with overlapping faces.
        if (
            self.lock.state == LockState.LOCKED
            and len(vision_detections) >= 2
            and _has_overlapping_candidates(vision_detections, self.lock.cfg.overlap_iou_threshold)
        ):
            return True, vision_detections
        return True, ()

    def push(self, frame, t):
        if not math.isfinite(t) or (
            self._last_t is not None and not 0 < t - self._last_t <= 0.55
        ):
            self._last_t = None
            self._next_detect_t = None
            self.lock.reset()
            self._last_epoch = self.lock.identity_epoch
            self.last_output = None
            self.last_epoch_reset = True
            self._last_detect_count = 0
            self._second_face_t = None
            self._reset_vision_provider()
            self._reset_decoder_internal()
            return self._blank("gap")
        self._last_t = t

        h, w = frame.shape[:2]
        size_reset = self.lock.set_frame_size(w, h)
        scale = min(1.0, 360.0 / max(w, h))

        if self.vision_roi_provider is not None:
            is_tick, detections = self._step_vision_roi(frame, t, w, h)
        else:
            is_tick = self._next_detect_t is None or t >= self._next_detect_t - 1e-9
            if is_tick:
                self._next_detect_t = t + self.DETECT_INTERVAL_S
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                small = cv2.resize(
                    gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA
                )
                raw_faces = self._raw_detector.detectMultiScale(
                    small, 1.15, 5, minSize=(30, 30)
                )
                detections = detections_from_boxes(raw_faces, scale=scale)
            else:
                detections = ()

        if is_tick:
            self._last_detect_count = max(
                len(detections),
                int((self.last_vision_telemetry or {}).get("candidate_count", 0)),
            )
            if self._last_detect_count > 1:
                self._second_face_t = t

        out = self.lock.step(t, detections, is_detector_tick=is_tick)
        epoch_bumped = size_reset or (out.identity_epoch != self._last_epoch)
        self._last_epoch = out.identity_epoch
        self.last_output = out
        self.last_epoch_reset = epoch_bumped

        if (
            out.lock_state in (LockState.LOCKED.value, LockState.OCCLUDED_COAST.value)
            and out.primary_box is not None
        ):
            if epoch_bumped:
                self._reset_decoder_internal()
            sync_fn = getattr(self.decoder, "sync_identity_epoch", None)
            if callable(sync_fn):
                sync_fn(out.identity_epoch, epoch_reset=epoch_bumped)
            self._pending_box_scaled = box_to_scaled_tuple(out.primary_box, scale)
            result = self.decoder.push(frame, t)
            if "cut" in result.get("status", "").split("+"):
                self.last_output = make_cut_reset_output(self.lock, t)
                self._last_epoch = self.lock.identity_epoch
                self.last_epoch_reset = True
                self._next_detect_t = None
                self._reset_vision_provider()
                self._reset_decoder_internal()
                if callable(sync_fn):
                    sync_fn(self.lock.identity_epoch, epoch_reset=True)
            self._sequence = self._offset + result["reading_id"]
            return dict(result, reading_id=self._sequence)

        self._pending_box_scaled = None
        if epoch_bumped or getattr(self.decoder, "batch", None) or getattr(self.decoder, "box", None) is not None:
            self._reset_decoder_internal()
        sync_fn = getattr(self.decoder, "sync_identity_epoch", None)
        if callable(sync_fn):
            sync_fn(out.identity_epoch, epoch_reset=epoch_bumped)

        multi_acq = (
            self._last_detect_count > 1
            and out.lock_state == LockState.UNLOCKED.value
            and (
                is_multi_face_acquisition_reason(out.reason)
                or out.reason == "no_eligible_primary"
                or out.reason.endswith(":no_eligible_primary")
            )
        )
        bystander_risk = (
            self._second_face_t is not None
            and 0.0 <= t - self._second_face_t <= self.SECOND_FACE_MEMORY_S
            and self._last_detect_count > 0
            and self.lock.identity_epoch > 0
        )
        if multi_acq or bystander_risk:
            return self._blank("multiple_faces")
        if out.lock_state == LockState.ACQUIRING.value:
            return self._blank("collecting")
        if out.lock_state == LockState.REACQUIRE_OR_RESET.value and is_multi_face_reset_reason(out.reason):
            return self._blank("multiple_faces" if self._last_detect_count > 1 else "motion")
        if out.lock_state == LockState.UNLOCKED.value and (
            out.reason == "acq_near_frame_edge" or out.reason.endswith(":acq_near_frame_edge")
        ):
            return self._blank("move_to_center")
        return self._blank("face")


def _is_fixed_face_fixture(detector):
    mod = sys.modules.get("macpulse.verify")
    fixed_cls = getattr(mod, "FixedFace", None) if mod is not None else None
    return fixed_cls is not None and isinstance(detector, fixed_cls)


def _should_enable_face_lock(decoder, face_lock):
    if face_lock is False:
        return False
    if isinstance(face_lock, (PrimaryFaceLock, LockConfig)):
        return True
    inner = getattr(decoder, "decoder", decoder)
    if not callable(getattr(type(inner), "_sample", None)):
        return False
    detector = getattr(inner, "detector", None)
    if detector is None or not callable(getattr(detector, "detectMultiScale", None)):
        return False
    return not _is_fixed_face_fixture(detector)


def _should_enable_short_window_pos(decoder, short_window_pos):
    """Enable A10C short-window POS strictly on the local POSDecoder path (never PulseDecoder)."""
    if short_window_pos is False:
        return False
    if isinstance(decoder, ShortWindowPOSGuard):
        return False
    return type(decoder).__name__ == "POSDecoder"


class RepeatGuard:
    """Exact-image replay check adapted from experiments/mlxtime at 41641f7."""

    LIMIT = 2400  # One 20-second window up to 120 distinct images/s.

    def __init__(self, decoder):
        self.decoder = decoder
        self.seen = OrderedDict()
        self.last = self.previous = self.fresh = None
        self.offset = self.sequence = 0
        self.blocked = False

    def _blank(self, status):
        return dict(reading_id=self.sequence, window_start=None, window_end=None,
                    status=status, progress=0., bpm=None, rois=[], trace=[], scores=[], bpm_axis=[])

    def _block(self, status):
        if not self.blocked:
            self.decoder.reset()
            self.offset = self.sequence
            self.blocked = True
        return self._blank(status)

    def push(self, frame, t):
        if not math.isfinite(t) or (self.last is not None and not 0 < t-self.last <= .55):
            self.seen.clear()
            self.last = self.previous = self.fresh = None
            return self._block("gap")
        self.last = t
        while self.seen and t - next(iter(self.seen.values())) >= 20 - 1e-6:
            self.seen.popitem(last=False)
        key = (frame.shape, zlib.crc32(np.ascontiguousarray(frame)))
        known = self.seen.pop(key, None) is not None
        self.seen[key] = t  # Refresh on every replay, including while blocked.
        if len(self.seen) > self.LIMIT:
            self.seen.popitem(last=False)
        adjacent = key == self.previous
        self.previous = key
        if not known:
            if self.fresh is not None and t-self.fresh > .55:
                self._block("stale")
            self.fresh = t
            self.blocked = False
        elif self.blocked or t-self.fresh > .55:
            # Keep recognizing the loop until an unseen image starts recovery.
            return self._block("frozen" if adjacent else "stale")
        result = self.decoder.push(frame, t)
        # A single repeat can be valid. Preserve the decoder's cadence, but
        # never forward a new evaluation until the next fresh image.
        if known and self.offset + result["reading_id"] > self.sequence:
            return self._blank("stale")
        self.sequence = self.offset + result["reading_id"]
        return dict(result, reading_id=self.sequence)


def send(meta, pixels=b""):
    header = json.dumps(meta, allow_nan=False, separators=(",", ":")).encode()
    stream = sys.stdout.buffer
    stream.write(header + b"\n")
    stream.write(pixels)
    stream.flush()


def _read_isp_status(cap):
    fn = getattr(cap, "isp_status", None)
    if not callable(fn):
        return None
    try:
        data = fn()
    except Exception:
        return None
    return data if isinstance(data, dict) and data else None


def _build_default_vision_provider():
    env_override = os.environ.get("VISION_ROI_DYLIB", "").strip()
    if env_override:
        return LiveVisionROIProvider(env_override)
    from .native import ROOT
    return LiveVisionROIProvider(ROOT / "Camera.dylib")


def run(path, stop, source, factory=None, env=None, *,
        wall_clock=time.time, mono_clock=time.monotonic, face_lock=True,
        short_window_pos=True, vision_roi=None, vision_roi_provider=None):
    try:
        if factory is None:
            from macpulse.decoder import PulseDecoder as factory
        decoder = factory(path)
        if _should_enable_short_window_pos(decoder, short_window_pos):
            decoder = ShortWindowPOSGuard(decoder)
        use_vision = (
            True
            if vision_roi_provider is not None
            else (is_vision_roi_enabled() if vision_roi is None else bool(vision_roi))
        )
        active_vision_provider = (
            vision_roi_provider
            if vision_roi_provider is not None
            else (_build_default_vision_provider() if use_vision else None)
        )
        lock_guard = (
            FaceLockGuard(
                decoder,
                lock=face_lock,
                vision_roi_provider=active_vision_provider,
            )
            if _should_enable_face_lock(decoder, face_lock)
            else None
        )
        guard = RepeatGuard(lock_guard if lock_guard is not None else decoder)
    except Exception:
        send(dict(error="Model unavailable. Check the local weights and config."))
        return
    if stop.is_set():
        return
    cap = None
    try:
        cap = source()
        if cap.code != 1:
            host_env = env or make_host_environment(frozen=getattr(sys, "frozen", False))
            send(open_error_payload(cap.code, env=host_env))
            return
        wall_offset = wall_clock() - mono_clock()
        last_stamp = None
        last_isp_sent = None
        last_isp_poll = None
        last_face_lock_sent = None
        while not stop.is_set():
            ok, frame = cap.read()
            if stop.is_set():
                break
            if abs((wall_clock() - mono_clock()) - wall_offset) > 1.0:
                send(dict(
                    error=CLOCK_CHANGED_NOTE,
                    clock_discontinuity=True,
                ))
                break
            if not ok:
                send(dict(error=read_error_message(cap.code)))
                break
            now = cap.stamp
            if (
                now is None
                or not math.isfinite(now)
                or (last_stamp is not None and (now <= last_stamp or now - last_stamp > 0.55))
            ):
                send(dict(error=read_error_message(BRIDGE_READ_DISCONTINUITY)))
                break
            last_stamp = now
            h, w = frame.shape[:2]
            if max(h, w) > 800:
                scale = 800 / max(h, w)
                frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                h, w = frame.shape[:2]
            result = guard.push(frame, now)
            if result.get("status") == "gap":
                send(dict(error=read_error_message(BRIDGE_READ_DISCONTINUITY)))
                break
            meta = dict(time=now, w=w, h=h, result=result)
            if lock_guard is not None:
                fl_data = lock_guard.status_payload()
                if fl_data is not None and (
                    fl_data.get("epoch_reset") or fl_data != last_face_lock_sent
                ):
                    meta["face_lock"] = fl_data
                    last_face_lock_sent = fl_data
                vr_data = lock_guard.vision_roi_payload()
                if vr_data is not None:
                    meta["vision_roi"] = vr_data
            if last_isp_poll is None or now - last_isp_poll >= 2.0:
                last_isp_poll = now
                isp_data = _read_isp_status(cap)
                if isp_data is not None and isp_data != last_isp_sent:
                    meta["isp_guard"] = isp_data
                    last_isp_sent = isp_data
            send(meta, frame.tobytes())
    finally:
        if cap is not None:
            cap.release()
        if lock_guard is not None:
            lock_guard.reset()
        else:
            decoder.reset()


def main(*, public=False):
    from .native import AUTH_NOT_DETERMINED, Camera, ROOT, auth_status
    selection = json.loads(sys.stdin.buffer.readline())
    stop = threading.Event()

    def watch_parent():
        os.read(0, 1)
        stop.set()

    threading.Thread(target=watch_parent, daemon=True).start()

    def open_camera():
        if auth_status() == AUTH_NOT_DETERMINED:
            send(dict(permission="pending"))
        return Camera(selection["uid"], stop)

    if public:
        from macpulse.pos_decoder import POSDecoder
        if selection["model"] != "pos":
            raise ValueError("Only experimental POS is available")
        return run(None, stop, open_camera, lambda _: POSDecoder(
            include_signal=selection.get("include_signal") is True))

    from macpulse.decoder import PulseDecoder

    def decoder(path):
        return PulseDecoder(path, include_signal=selection.get("include_signal") is True)

    run(ROOT / "macpulse" / selection["model"], stop, open_camera, decoder)


if __name__ == "__main__":
    main()
