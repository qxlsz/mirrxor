"""Short-lived camera owner. Only the UI launches this after consent."""
from collections import OrderedDict
import json
import math
import os
import sys
import threading
import zlib

import cv2
import numpy as np

from macpulse.decoder import PulseDecoder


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


def run(path, stop, source, factory=PulseDecoder):
    try:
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
            send(dict(error="Allow Camera in System Settings → Privacy & Security → Camera." if cap.code == -2 else "Camera unavailable. Refresh and choose a connected device."))
            return
        while not stop.is_set():
            ok, frame = cap.read()
            if stop.is_set():
                break
            if not ok:
                reason = ("Camera time jumped. Restart for a fresh window." if cap.code == -2
                          else "Camera disconnected. Reconnect and start again.")
                send(dict(error=reason))
                break
            now = cap.stamp
            h, w = frame.shape[:2]
            if max(h, w) > 800:
                scale = 800 / max(h, w)
                frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                h, w = frame.shape[:2]
            result = guard.push(frame, now)
            send(dict(time=now, w=w, h=h, result=result), frame.tobytes())
    finally:
        if cap is not None:
            cap.release()
        decoder.reset()


def main():
    from .native import Camera, ROOT
    selection = json.loads(sys.stdin.buffer.readline())
    stop = threading.Event()

    def watch_parent():
        os.read(0, 1)
        stop.set()

    threading.Thread(target=watch_parent, daemon=True).start()
    run(ROOT / "macpulse" / selection["model"], stop,
        lambda: Camera(selection["uid"], stop))


if __name__ == "__main__":
    main()
