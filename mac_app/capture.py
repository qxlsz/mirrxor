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


def run(path, stop, source, factory=None, env=None, *,
        wall_clock=time.time, mono_clock=time.monotonic):
    try:
        if factory is None:
            from macpulse.decoder import PulseDecoder as factory
        decoder = factory(path)
        guard = RepeatGuard(decoder)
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
