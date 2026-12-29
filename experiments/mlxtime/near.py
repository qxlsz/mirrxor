"""Near-repeat loop guard for re-encoded video streams. Synthetic research prototype.

Detects short repeating image loops (11 to 60 frames) even after lossy compression,
resizing and small spatial/brightness/timestamp jitter, while rejecting smooth
temporally periodic live pulses and low-motion stationary faces.

Mechanism:
  1. Downsample BGR frame to 64x48 (INTER_AREA) and apply a 5x5 spatial high-pass
     to remove spatially smooth blood-volume pulse and global illumination ramps.
  2. Apply a causal temporal second difference (hp[t] - 2*hp[t-1] + hp[t-2]) and
     remove per-channel spatial means to suppress 0.7-3.0 Hz cardiac sinusoids
     and per-frame brightness jitter.
  3. Downweight static high-gradient edges estimated from a causal EMA image
     (w = 1 / (1 + 0.25 * |grad|^2)) so subpixel spatial jitter at sharp borders
     does not dominate the residual.
  4. L2-normalize each residual vector, correlate against buffered lags 10..61
     with per-frame cosine clipping (+/-0.15) so isolated outlier matches or short
     hiccups cannot spike a rolling window, and compute local lag sharpness:
       S(L) = R(L) - max(0, R(L-1), R(L+1))
     over a fast (24-frame) and slow (45-frame) rolling window.

Broadband frame-specific loop residuals produce a sharp positive peak at exact
integer lag L with near-zero or negative immediate neighbors L+/-1, whereas a
smooth periodic live pulse produces a broad cosine lobe where max(R(L-1), R(L+1))
cancels R(L). Retains only tiny normalized high-pass residual vectors in RAM
(62 x 9216 float32, ~2.2 MB), never raw frames.
"""
import math

import cv2
import numpy as np

# Predeclared constants locked before prospective fresh seeds.
HOLD = .55            # Seconds. Matches PulseDecoder / RepeatGuard gap limit.
SIZE = (64, 48)       # (width, height); exact integer divisor of 320x240 and 640x480.
HP_KSIZE = (5, 5)     # Spatial box high-pass kernel.
EMA_ALPHA = .05       # Causal background-gradient EMA rate.
GRAD_SCALE = .25      # Static-edge downweighting scale: 1 / (1 + GRAD_SCALE * g2).
MIN_LAG = 11          # Shortest loop lag tested directly (shorter loops hit k*L).
MAX_LAG = 60          # Longest loop lag tested (2.0 s at 30 fps).
CLIP = .15            # Per-frame cosine clip to resist single-frame outliers/hiccups.
W_FAST = 24           # Fast rolling window (frames, 0.80 s at 30 fps).
W_SLOW = 45           # Slow rolling window (frames, 1.50 s at 30 fps).
THRESH_FAST = .056    # Predeclared fast lag-sharpness threshold.
THRESH_SLOW = .042    # Predeclared slow lag-sharpness threshold.
NORM_EPS = 1e-6       # Minimum residual L2 norm treated as active.


class NearRepeatDetector:
    """Streaming lag-sharpness detector for near-duplicate 11-60 frame loops."""

    def __init__(self, size=SIZE, min_lag=MIN_LAG, max_lag=MAX_LAG,
                 w_fast=W_FAST, w_slow=W_SLOW, clip=CLIP,
                 thresh_fast=THRESH_FAST, thresh_slow=THRESH_SLOW):
        if min_lag < 2 or max_lag < min_lag:
            raise ValueError("Expected 2 <= min_lag <= max_lag")
        self.size = tuple(size)
        self.min_lag, self.max_lag = int(min_lag), int(max_lag)
        self.lags = np.arange(self.min_lag - 1, self.max_lag + 2, dtype=np.int32)
        self.cap = self.max_lag + 2
        self.n_lags = len(self.lags)
        self.w_fast, self.w_slow = int(w_fast), int(w_slow)
        self.clip = float(clip)
        self.thresh_fast, self.thresh_slow = float(thresh_fast), float(thresh_slow)
        self.dim = self.size[0] * self.size[1] * 3
        self.reset()

    def reset(self):
        self.ema = None
        self.hp1 = self.hp2 = None
        self.ring = np.zeros((self.cap, self.dim), np.float32)
        self.ring_pos = 0
        self.count = 0
        self.buf_fast = np.zeros((self.w_fast, self.n_lags), np.float32)
        self.buf_slow = np.zeros((self.w_slow, self.n_lags), np.float32)
        self.pos_fast = self.pos_slow = 0
        self.sum_fast = np.zeros(self.n_lags, np.float32)
        self.sum_slow = np.zeros(self.n_lags, np.float32)
        self.last_score = (0.0, 0.0, 0)

    def _sharp(self, mean_corr):
        interior = mean_corr[1:-1]
        nbr = np.maximum(0.0, np.maximum(mean_corr[:-2], mean_corr[2:]))
        sharp = interior - nbr
        i = int(np.argmax(sharp))
        return float(sharp[i]), int(self.lags[i + 1])

    def _residual(self, frame_bgr):
        small = cv2.resize(frame_bgr, self.size, interpolation=cv2.INTER_AREA).astype(np.float32)
        if self.ema is None:
            self.ema = small.copy()
        else:
            self.ema *= 1.0 - EMA_ALPHA
            self.ema += EMA_ALPHA * small
        hp = small - cv2.boxFilter(small, -1, HP_KSIZE)
        if self.hp2 is None:
            self.hp2, self.hp1 = self.hp1, hp
            return None
        d2 = hp - 2.0 * self.hp1 + self.hp2
        self.hp2, self.hp1 = self.hp1, hp
        d2 -= d2.mean(axis=(0, 1), keepdims=True)
        ema = self.ema
        gx = ema[:, 2:, :] - ema[:, :-2, :]
        gy = ema[2:, :, :] - ema[:-2, :, :]
        g2 = np.zeros(ema.shape[:2], np.float32)
        g2[:, 1:-1] += (gx * gx).mean(axis=2) * 0.25
        g2[1:-1, :] += (gy * gy).mean(axis=2) * 0.25
        weight = 1.0 / (1.0 + GRAD_SCALE * g2)
        vec = (d2 * weight[..., None]).ravel()
        norm = float(np.linalg.norm(vec))
        if norm <= NORM_EPS:
            return np.zeros(self.dim, np.float32), False
        vec /= norm
        return vec, True

    def step(self, frame_bgr):
        """Advance by one BGR frame. Returns (detected, score_fast, score_slow, lag)."""
        res = self._residual(frame_bgr)
        if res is None:
            self.last_score = (0.0, 0.0, 0)
            return False, 0.0, 0.0, 0
        vec, active = res
        if active:
            dots = self.ring @ vec
            idx = (self.ring_pos - self.lags) % self.cap
            c = np.clip(dots[idx], -self.clip, self.clip)
            if self.count < self.max_lag + 1:
                c[self.lags > self.count] = 0.0
        else:
            c = np.zeros(self.n_lags, np.float32)

        self.ring[self.ring_pos] = vec
        self.ring_pos = (self.ring_pos + 1) % self.cap
        self.count += 1

        self.sum_fast -= self.buf_fast[self.pos_fast]
        self.buf_fast[self.pos_fast] = c
        self.sum_fast += c
        self.pos_fast = (self.pos_fast + 1) % self.w_fast

        self.sum_slow -= self.buf_slow[self.pos_slow]
        self.buf_slow[self.pos_slow] = c
        self.sum_slow += c
        self.pos_slow = (self.pos_slow + 1) % self.w_slow

        sf = ss = 0.0
        lf = ls = 0
        if self.count >= self.w_fast + self.min_lag:
            sf, lf = self._sharp(self.sum_fast / self.w_fast)
        if self.count >= self.w_slow + self.min_lag:
            ss, ls = self._sharp(self.sum_slow / self.w_slow)
        hit = (sf >= self.thresh_fast) or (ss >= self.thresh_slow)
        lag = lf if sf >= self.thresh_fast else ls
        self.last_score = (sf, ss, lag)
        return hit, sf, ss, lag


class NearRepeatGuard:
    """Wrap an exact RepeatGuard or PulseDecoder with streaming near-repeat blocking.

    Never creates or alters a BPM reading of its own: it only blocks, resets the
    wrapped decoder on sustained near-repeat detection, and preserves monotonically
    non-decreasing reading_id across restarts.
    """

    def __init__(self, inner, detector=None):
        self.inner = inner
        self.detector = detector or NearRepeatDetector()
        self.last = None
        self.blocked = False
        self.offset = 0
        self.sequence = 0
        self.triggers = 0
        self.blocked_frames = 0

    def _blank(self, status):
        return dict(reading_id=self.sequence, window_start=None, window_end=None,
                    status=status, progress=0., bpm=None, rois=[], trace=[],
                    scores=[], bpm_axis=[])

    def _reset_inner(self):
        if hasattr(self.inner, "_block"):
            # RepeatGuard (78abd65) keeps its own monotonic sequence and offset.
            self.inner._block("near_repeat")
        else:
            self.offset = self.sequence
            self.inner.reset()

    def reset(self):
        self.detector.reset()
        self.last = None
        self.blocked = False
        self._reset_inner()

    def push(self, frame_bgr, captured_at):
        """One BGR frame and monotonic capture time in seconds."""
        t = float(captured_at)
        if not math.isfinite(t) or (self.last is not None and not 0 < t - self.last <= HOLD):
            self.detector.reset()
            self.last = None
            self.blocked = False
            res = self.inner.push(frame_bgr, t)
            self.sequence = max(self.sequence, self.offset + res["reading_id"])
            return dict(res, reading_id=self.sequence)
        self.last = t
        hit, _, _, _ = self.detector.step(frame_bgr)
        if hit:
            if not self.blocked:
                self._reset_inner()
                self.blocked = True
                self.triggers += 1
            self.blocked_frames += 1
            return self._blank("near_repeat")
        self.blocked = False
        res = self.inner.push(frame_bgr, t)
        self.sequence = max(self.sequence, self.offset + res["reading_id"])
        return dict(res, reading_id=self.sequence)
