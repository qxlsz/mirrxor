"""Fail-closed bounded recovery around 77ecb4a PulseDecoder. Isolated prototype only.

Bridges transient missed face detections (<= 0.55 s) without identity recognition
or retained imagery. Retains only scalar continuity state: the last confirmed
4-float face box, its 3x3 ROI RGB means (9 floats) and its capture timestamp.
Any explicit capture flag, gap > 0.55 s, excessive missing-sample fraction, ROI
excursion or freeze during the miss, or geometric/photometric jump on
re-acquisition triggers a hard reset of the 20-second window.
"""
import cv2
import numpy as np

WINDOW = 20
MAX_GAP = .55       # Seconds. Matches signal.resample and FreshDecoder.HOLD.
MAX_MISSING = .15   # Missing-sample cap. Matches signal.resample valid >= 0.85.
BOX_JUMP = .12      # Fraction of face width. Stricter than the 0.35 motion flag.
ROI_DELTA = 6.0     # Max per-region, per-channel RGB shift (0-255 scale).
REGIONS = [(0.28, .13, .72, .30), (.15, .55, .41, .72), (.59, .55, .85, .72)]


def _extract_rois(frame_bgr, box):
    """Mean RGB for the three facial regions inside box. Retains no pixels."""
    h, w = frame_bgr.shape[:2]
    x, y, a, b = box
    rois = []
    for i, j, k, l in REGIONS:
        left, top = int(x + i * a), int(y + j * b)
        right, bottom = min(w, int(x + k * a)), min(h, int(y + l * b))
        if right <= left or bottom <= top:
            return None, []
        rois.append((left, top, right - left, bottom - top))
    colors = np.array([cv2.mean(frame_bgr[ry:ry + rh, rx:rx + rw])[2::-1]
                       for rx, ry, rw, rh in rois])
    return colors, rois


class BoundedRecovery:
    """Wrap an unmodified 77ecb4a PulseDecoder with fail-closed miss recovery."""

    def __init__(self, decoder, max_gap=MAX_GAP, max_missing=MAX_MISSING,
                 box_jump=BOX_JUMP, roi_delta=ROI_DELTA):
        self.decoder = decoder
        self.max_gap = float(max_gap)
        self.max_missing = float(max_missing)
        self.box_jump = float(box_jump)
        self.roi_delta = float(roi_delta)
        self._clear_gap()

    def _clear_gap(self):
        self.saved_box = None
        self.saved_colors = None
        self.last_valid = None
        self.in_gap = False

    def reset(self):
        self._clear_gap()
        self.decoder.reset()

    @property
    def box(self):
        return self.decoder.box

    @property
    def reading(self):
        return self.decoder.reading

    def _hard_reset(self, reason):
        self._clear_gap()
        self.decoder.activity.clear()
        return self.decoder._invalidate(reason)

    def push(self, frame_bgr, timestamp_seconds):
        """One monotonic capture timestamp per BGR frame. Retains only statistics."""
        d = self.decoder
        t = float(timestamp_seconds)
        if not np.isfinite(t) or (d.last is not None and not 0 < t - d.last <= self.max_gap):
            return self._hard_reset("gap")
        if d.origin is None:
            d.origin = t
        colors, flags, rois = d._sample(frame_bgr, t - d.origin)
        if flags:
            return self._hard_reset("+".join(sorted(flags)))

        if colors is None:
            if self.saved_box is None or self.saved_colors is None or self.last_valid is None:
                return self._hard_reset("face")
            if t - self.last_valid > self.max_gap - 1e-9:
                return self._hard_reset("face")
            probe, _ = _extract_rois(frame_bgr, self.saved_box)
            if probe is None or float(np.abs(probe - self.saved_colors).max()) > self.roi_delta:
                return self._hard_reset("face")
            if d._static(t, probe):
                return self._hard_reset("frozen")
            d.last = t
            d.batch.append((t, None, set()))
            end = t + 1 / 30
            start = max(d.origin, end - WINDOW)
            while d.batch[0][0] < start - 1e-8:
                if d.batch.popleft()[1] is not None:
                    d.green.popleft()
            valid = sum(c is not None for _, c, _ in d.batch)
            if (len(d.batch) - valid) > self.max_missing * max(len(d.batch), 300):
                return self._hard_reset("face")
            self.in_gap = True
            progress = min(1., (end - d.origin) / WINDOW)
            # Fail closed on display: never show a cached BPM while the face is missing.
            d.reading.update(bpm=None, status="face", scores=[], bpm_axis=[])
            return dict(d.reading, progress=progress, rois=[], trace=[])

        if self.in_gap:
            box_shift = float(np.max(np.abs(d.box - self.saved_box)) / self.saved_box[2])
            color_shift = float(np.abs(colors - self.saved_colors).max())
            if (t - self.last_valid > self.max_gap + 1e-9 or
                    box_shift > self.box_jump or
                    color_shift > self.roi_delta):
                self._hard_reset("continuity")
                return self.push(frame_bgr, t)
            # Match PulseDecoder's EMA smoothing so re-acquisition avoids an ROI step jump.
            d.box = .88 * self.saved_box + .12 * d.box
            colors, rois = _extract_rois(frame_bgr, d.box)
            if colors is None or float(np.abs(colors - self.saved_colors).max()) > self.roi_delta:
                self._hard_reset("continuity")
                return self.push(frame_bgr, t)
            self.in_gap = False
        elif self.saved_colors is not None:
            # Fail closed on abrupt ROI discontinuity even between 0.24 s Haar checks
            # (e.g., a < 0.24 s empty-frame gap or abrupt different-skin switch).
            if float(np.abs(colors - self.saved_colors).max()) > self.roi_delta:
                self._hard_reset("continuity")
                return self.push(frame_bgr, t)

        duplicate = bool(d.activity and np.array_equal(colors[:, 1], d.activity[-1][1]))
        if d._static(t, colors):
            return self._hard_reset("frozen")
        self.saved_box = d.box.copy()
        self.saved_colors = colors.copy()
        self.last_valid = t
        d.last = t
        d.batch.append((t, colors, flags))
        d.green.append(float(colors[:, 1].mean()))
        end = t + 1 / 30
        start = max(d.origin, end - WINDOW)
        while d.batch[0][0] < start - 1e-8:
            if d.batch.popleft()[1] is not None:
                d.green.popleft()
        progress = min(1., (end - d.origin) / WINDOW)
        last_end = d.reading["window_end"]
        quiet_tail = len(d.green) >= 6 and np.ptp(list(d.green)[-6:]) < .08
        if duplicate or quiet_tail:
            return dict(d.reading, bpm=None, status="repeated_frame", scores=[],
                        bpm_axis=[], progress=progress, rois=rois, trace=[])
        if progress >= 1. - 1e-9 and (last_end is None or end - last_end >= 1. - 1e-8):
            d._evaluate(start)
        elif last_end is None:
            d.reading["status"] = "collecting"
        return dict(d.reading, progress=progress, rois=rois, trace=list(d.green))
