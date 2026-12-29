"""Freshness guard around a streaming PulseDecoder. Use only with informed consent.

A repeated image carries no new evidence, whatever its timestamp says. Show a
number only while new images arrive, and start the 20-second window again when
the evidence breaks. Every frame reaches the decoder unchanged, so the guard
can withhold or restart but never creates a reading of its own.
"""
from collections import OrderedDict
import math
import zlib

import numpy as np

HOLD = .55   # Seconds. The decoder's longest tolerated gap.
WINDOW = 20  # Seconds. The decoder's evidence window.
JUMP = .35   # Face widths. The decoder's motion limit.


class FreshDecoder:
    """Call push() per captured frame and read(now) to display, on one clock."""

    count = 0  # Evaluations finished before the last restart.

    def __init__(self, decoder):
        self.decoder = decoder
        self.reset()

    def reset(self):
        self._forget()
        self.count = 0
        self.shown = None, dict(self.decoder.reading, progress=0., rois=[], trace=[])

    def _forget(self):
        self.seen = OrderedDict()  # Image digest to the time last seen. No pixels.
        self.last = self.fresh = None
        self._restart()

    def _restart(self):
        # Evaluation numbers keep rising so a consumer never skips a window.
        self.count += self.decoder.reading["reading_id"]
        self.decoder.reset()
        self.box, self.lost = None, False

    def _is_new(self, frame_bgr, t):
        # Remember the whole window, since a looped buffer never repeats twice in a row.
        while self.seen and t - next(iter(self.seen.values())) >= WINDOW - 1e-6:
            self.seen.popitem(last=False)
        digest = zlib.crc32(np.ascontiguousarray(frame_bgr))
        known = self.seen.pop(digest, None) is not None
        self.seen[digest] = t
        return not known

    def push(self, frame_bgr, captured_at):
        """One BGR frame and its capture time in seconds."""
        t = float(captured_at)
        if not math.isfinite(t):
            raise ValueError("Expected a finite capture time")
        if self.last is not None and t <= self.last:
            if self.last - t <= HOLD:
                return  # Late or duplicate delivery.
            self._forget()  # The clock started over.
        self.last = t
        if self._is_new(frame_bgr, t):
            if self.fresh is not None and t - self.fresh > HOLD:
                self._restart()
            self.fresh = t
        result = self.decoder.push(frame_bgr, t)
        box = self.decoder.box
        if box is None:
            self.lost = True
        else:
            # The decoder forgets where the face was after one missed detection.
            if self.lost and self.box is not None and abs(box - self.box).max() > JUMP * self.box[2]:
                self._restart()
                result = self.decoder.push(frame_bgr, t)
            self.box, self.lost = self.decoder.box, False
        # One assignment, so a display thread always sees a matching pair.
        self.shown = self.fresh, dict(result, reading_id=self.count + result["reading_id"])

    def read(self, now):
        """Current display state. A clock mismatch in either direction shows nothing."""
        fresh, result = self.shown
        if fresh is None or abs(now - fresh) <= HOLD:
            return dict(result)
        return dict(result, bpm=None, status="stale", progress=0.,
                    rois=[], trace=[], scores=[], bpm_axis=[])
