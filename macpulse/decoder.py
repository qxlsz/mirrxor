"""Streaming Pulse v0.4. Use only with informed consent."""
from collections import deque

import cv2
import mlx.core as mx
import numpy as np

from . import features as signal
from .weights import load_weights

WINDOW = 20
REGIONS = [(0.28, .13, .72, .30), (.15, .55, .41, .72), (.59, .55, .85, .72)]


def blockiness(gray):
    # Excess discontinuity at 8-pixel codec boundaries.
    def excess(a):
        d = np.abs(np.diff(a.astype(np.float32), axis=1))
        return d[:, 7::8].mean() - d.mean()
    return max(excess(gray), excess(gray.T))


class PulseDecoder:
    def _sample(self, frame_bgr, t):
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape
        tiny = cv2.resize(gray, (64, 48), interpolation=cv2.INTER_AREA)
        flags = set()
        if self.prev is not None and cv2.absdiff(tiny, self.prev).mean() > 26:
            flags.add("cut")
            self.box = None
            self.detect_at = t
        self.prev = tiny
        if t >= self.detect_at:
            self.detect_at = t + .24
            scale = min(1., 360 / max(w, h))
            small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            faces = self.detector.detectMultiScale(small, 1.15, 5, minSize=(30, 30))
            if len(faces) != 1:
                if len(faces) > 1:
                    flags.add("multiple_faces")
                self.box = None
            else:
                new = faces[0].astype(float) / scale
                if self.box is not None:
                    if np.max(abs(new - self.box)) > self.box[2] * .35:
                        flags.add("motion")
                    new = .88 * self.box + .12 * new
                self.box = new
            if min(h, w) < 120 or blockiness(gray) > 6:
                flags.add("compression_or_low_resolution")
        colors = None
        rois = []
        if self.box is not None:
            x, y, a, b = self.box
            if a < 64:
                flags.add("compression_or_low_resolution")
            for i, j, k, l in REGIONS:
                left, top = int(x+i*a), int(y+j*b)
                rois.append((left, top, min(w, int(x+k*a))-left, min(h, int(y+l*b))-top))
            colors = np.array([cv2.mean(frame_bgr[y:y+h, x:x+w])[2::-1]
                               for x, y, w, h in rois])
        return colors, flags, rois

    def __init__(self, model_path, *, weight_loader=load_weights, include_signal=False):
        self.include_signal = include_signal
        weights = weight_loader(model_path)
        if not mx.metal.is_available():
            raise RuntimeError("PulseDecoder requires MLX Metal")
        self.weights = mx.array(weights)
        self.tilt = mx.array(np.clip(signal.BPM / 90., .4, 1.5), dtype=mx.float32)
        self.detector = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        if self.detector.empty():
            raise RuntimeError("Missing OpenCV face cascade")
        self.reset()

    def reset(self):
        self.activity = deque(maxlen=240)
        self.sequence = 0
        self._clear()

    def _clear(self):
        self.prev = self.box = self.origin = self.last = None
        self.detect_at = 0
        self.batch = deque()
        self.green = deque()
        self.reading = dict(reading_id=self.sequence, bpm=None, status="collecting",
                            window_start=None, window_end=None, bpm_axis=[], scores=[])

    def rank(self, matrix):
        """Return synchronized Metal F32 scores for 139 candidate rates."""
        with mx.stream(mx.gpu):
            scores = (mx.array(matrix, dtype=mx.float32) @ self.weights) * self.tilt
            mx.eval(scores)
        return np.asarray(scores)

    def estimate(self, rgb):
        data = signal.transform(signal.features(rgb))
        scores = self.rank(data[0])
        values = signal.measurements(data, scores)
        peak = float(scores.max())
        margin = peak - float(scores[abs(signal.BPM - values[0]) > 10].max())
        return signal.decide((values, peak, margin), signal.GATES), scores

    def _evaluate(self, start):
        times = np.array([t-start for t, _, _ in self.batch])
        colors = np.stack([c if c is not None else np.full((3, 3), np.nan)
                           for _, c, _ in self.batch])
        flags = set().union(*(f for _, _, f in self.batch))
        rgb = signal.resample(times, colors, flags)
        bpm, axis, scores = None, [], []
        if rgb is None:
            reasons = sorted(flags)
        else:
            row, raw = self.estimate(rgb)
            reasons = row["reasons"]
            bpm = float(row["bpm"]) if row["bpm"] is not None else None
            axis, scores = signal.BPM.tolist(), raw.tolist()
        self.sequence += 1
        self.reading = dict(reading_id=self.sequence,
                            window_start=start, window_end=start+WINDOW,
                            bpm=bpm, status="+".join(reasons) or "accepted",
                            bpm_axis=axis, scores=scores,
                            quality=None if rgb is None else float(row["quality"]))
        if rgb is not None and self.include_signal:
            # Pool regions and average each 100 ms bin. Discard the DC level.
            green = rgb[:, :, 1].reshape(200, 9).mean(axis=1)
            self.reading["green_ac"] = np.round(green - green.mean(), 4).tolist()

    def _invalidate(self, reason):
        self._clear()
        self.reading["status"] = reason
        return dict(self.reading, progress=0., rois=[], trace=[])

    def _static(self, t, colors):
        # Use the signal regions, so a moving background or an advancing codec
        # timestamp cannot keep a stationary patch alive. No image retention.
        self.activity.append((t, colors[:, 1].copy()))
        while len(self.activity) > 2 and self.activity[1][0] <= t - .6:
            self.activity.popleft()
        if len(self.activity) < 5 or t - self.activity[0][0] < .55:
            return False
        green = np.stack([g for _, g in self.activity])
        delta = np.abs(np.diff(green, axis=0))
        # Repeated GOPs with occasional keyframe jumps, or quantization noise
        # without appreciable optical change. Ignore isolated outliers.
        active = np.any(delta > 1e-4, axis=1)
        # Count activity in any region. A compressed but changing stationary
        # face may have long runs of identical samples in one cheek.
        sparse = active.mean() < .10
        quiet = np.std(green.mean(axis=1)) < .04 and np.ptp(green, axis=0).max() < .15
        return sparse or (quiet and (active.mean() > .8 or np.ptp(green, axis=0).max() < .08))

    def push(self, frame_bgr, timestamp_seconds):
        """One monotonic capture timestamp per BGR frame. Retains only statistics."""
        t = float(timestamp_seconds)
        if not np.isfinite(t) or (self.last is not None and not 0 < t-self.last <= .55):
            self.activity.clear()
            return self._invalidate("gap")
        if self.origin is None:
            self.origin = t
        colors, flags, rois = self._sample(frame_bgr, t-self.origin)
        if flags or colors is None:
            self.activity.clear()
            return self._invalidate("+".join(sorted(flags)) or "face")
        duplicate = bool(self.activity and np.array_equal(colors[:, 1], self.activity[-1][1]))
        if self._static(t, colors):
            return self._invalidate("frozen")
        self.last = t
        self.batch.append((t, colors, flags))
        self.green.append(float(colors[:, 1].mean()))
        # Use the frozen video convention for the final sample's duration.
        end = t + 1/30
        start = max(self.origin, end-WINDOW)
        while self.batch[0][0] < start - 1e-8:
            if self.batch.popleft()[1] is not None:
                self.green.popleft()
        progress = min(1., (end-self.origin)/WINDOW)
        last_end = self.reading["window_end"]
        quiet_tail = len(self.green) >= 6 and np.ptp(list(self.green)[-6:]) < .08
        if duplicate or quiet_tail:
            # Do not publish or train on an unchanged frame even before the
            # longer freeze detector has enough samples to discard the window.
            return dict(self.reading, bpm=None, status="repeated_frame", scores=[],
                        bpm_axis=[], progress=progress, rois=rois, trace=[])
        if progress >= 1.-1e-9 and (last_end is None or end-last_end >= 1.-1e-8):
            self._evaluate(start)
        elif last_end is None:
            self.reading["status"] = "collecting"
        return dict(self.reading, progress=progress, rois=rois, trace=list(self.green))
