"""Per-frame transient discontinuity reset around 77ecb4a PulseDecoder. Isolated prototype.

Strictly additive on top of 77ecb4a hard resets: never weakens or bridges any miss,
gap, cut, motion, freeze, or loop reset. Never recognizes faces, never stores visual
templates, and retains no pixels or imagery—only up to 16 transient scalar floats from
the immediately preceding valid frame (3x3 ROI RGB means, 3 non-face background RGB
means, and 4 unsmoothed Haar box floats), overwritten every frame and cleared on every
reset.
"""
import cv2
import numpy as np

# Predeclared thresholds locked in SWAP-PLAN.md before fresh seeds (63000+).
RAW_ROI_DELTA = 6.0   # Closest alternative: raw per-frame ROI jump from recovery.py.
REL_DELTA = 8.0       # Max per-ROI, per-channel background-compensated RGB step (0-255).
CHROMA_DELTA = 0.045  # Max per-ROI, per-channel mean-normalized chromatic/regional step.
BOX_STEP = 0.16       # Max unsmoothed per-Haar-check box shift (fraction of face width).
BG_FLOOR = 10.0       # Minimum background channel mean required for ratio scaling.
RATIO_BOUNDS = (0.5, 2.0)
HAAR_EMA_ALPHA = 0.12  # Matches 77ecb4a PulseDecoder._sample() box smoothing.


def _bg_mean_rgb(frame_bgr, box):
    """Mean RGB of all pixels outside box using sum subtraction. Retains no pixels."""
    h, w = frame_bgr.shape[:2]
    x, y, bw, bh = box
    x0, y0 = max(0, int(x)), max(0, int(y))
    x1, y1 = min(w, int(x + bw)), min(h, int(y + bh))
    total_px = h * w
    box_px = max(0, x1 - x0) * max(0, y1 - y0)
    bg_px = total_px - box_px
    if bg_px <= 0:
        return None
    total = np.array(cv2.sumElems(frame_bgr)[:3], dtype=np.float64)
    if box_px > 0:
        inside = np.array(cv2.sumElems(frame_bgr[y0:y1, x0:x1])[:3], dtype=np.float64)
    else:
        inside = np.zeros(3, dtype=np.float64)
    return ((total - inside) / bg_px)[::-1]


class RawRoiReset:
    """Closest per-frame alternative: raw |colors[t] - colors[t-1]| reset, no miss bridging."""

    def __init__(self, decoder, roi_delta=RAW_ROI_DELTA):
        self.decoder = decoder
        self.roi_delta = float(roi_delta)
        self.prev_colors = None

    def reset(self):
        self.prev_colors = None
        self.decoder.reset()

    @property
    def box(self):
        return self.decoder.box

    @property
    def reading(self):
        return self.decoder.reading

    def push(self, frame_bgr, timestamp_seconds):
        res = self.decoder.push(frame_bgr, timestamp_seconds)
        d = self.decoder
        if d.box is None or d.origin is None or not d.batch or d.batch[-1][1] is None:
            self.prev_colors = None
            return res
        colors = d.batch[-1][1]
        if (self.prev_colors is not None and
                float(np.abs(colors - self.prev_colors).max()) > self.roi_delta):
            self.prev_colors = None
            d.activity.clear()
            return d._invalidate("discontinuity")
        self.prev_colors = colors.copy()
        return res


class DiscontinuityReset:
    """Wrap unmodified 77ecb4a PulseDecoder with transient per-frame discontinuity resets."""

    def __init__(self, decoder, rel_delta=REL_DELTA, chroma_delta=CHROMA_DELTA,
                 box_step=BOX_STEP):
        self.decoder = decoder
        self.rel_delta = float(rel_delta)
        self.chroma_delta = float(chroma_delta)
        self.box_step = float(box_step)
        self._clear()

    def _clear(self):
        self.prev_colors = None
        self.prev_bg = None
        self.prev_raw_box = None

    def reset(self):
        self._clear()
        self.decoder.reset()

    @property
    def box(self):
        return self.decoder.box

    @property
    def reading(self):
        return self.decoder.reading

    def push(self, frame_bgr, timestamp_seconds):
        """One monotonic capture timestamp per BGR frame. Never weakens base resets."""
        d = self.decoder
        old_box = None if d.box is None else d.box.copy()
        res = d.push(frame_bgr, timestamp_seconds)

        # Preserve every base invalidation untouched and drop transient continuity state.
        if d.box is None or d.origin is None or not d.batch or d.batch[-1][1] is None:
            self._clear()
            return res

        colors = d.batch[-1][1]
        bg = _bg_mean_rgb(frame_bgr, d.box)
        tripped = False

        if self.prev_colors is not None:
            if (bg is not None and self.prev_bg is not None and
                    float(self.prev_bg.min()) >= BG_FLOOR):
                ratio = np.clip(bg / self.prev_bg, RATIO_BOUNDS[0], RATIO_BOUNDS[1])
            else:
                ratio = np.ones(3, dtype=np.float64)
            rel_delta = float(np.abs(colors - self.prev_colors * ratio).max())
            cn = colors / max(float(colors.mean()), 1.0)
            pn = self.prev_colors / max(float(self.prev_colors.mean()), 1.0)
            chroma_delta = float(np.abs(cn - pn).max())
            if rel_delta > self.rel_delta or chroma_delta > self.chroma_delta:
                tripped = True

        raw_box = self.prev_raw_box
        if old_box is None:
            raw_box = d.box.copy()
        elif not np.array_equal(d.box, old_box):
            raw_box = old_box + (d.box - old_box) / HAAR_EMA_ALPHA
            if self.prev_raw_box is not None:
                step = float(np.max(np.abs(raw_box - self.prev_raw_box)) /
                             max(float(self.prev_raw_box[2]), 1.0))
                if step > self.box_step:
                    tripped = True

        if tripped:
            self._clear()
            d.activity.clear()
            return d._invalidate("discontinuity")

        self.prev_colors = colors.copy()
        self.prev_bg = None if bg is None else bg.copy()
        self.prev_raw_box = None if raw_box is None else raw_box.copy()
        return res
