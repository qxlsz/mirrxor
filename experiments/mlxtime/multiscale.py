"""Bounded multi-scale fingerprint loop guard for streaming video. Synthetic research prototype.

Addresses the two predeclared structural limits of near.py (a0e532b):
  1. Long loops beyond 60 frames (up to 600 frames / 20.0 s, matching PulseDecoder's window).
  2. Drop bursts (< 0.55 s), random drops, and variable frame rates (VFR) that warp integer
     frame-index lag and break 3-frame second-difference residuals (hp[t] - 2*hp[t-1] + hp[t-2]).

Mechanism:
  1. Downsample BGR frame to 64x48 (INTER_AREA), apply a 5x5 spatial high-pass, and subtract
     a time-aware causal background EMA (tau = 0.65 s). Unlike second temporal differences,
     (hp - hp_ema) depends only on the current frame and slow background, so dropped frames,
     drop bursts, and VFR transitions do not corrupt adjacent residuals.
  2. Downweight both static and moving high-gradient edges via
       w = 1 / (1 + 0.25 * max(|grad(ema)|^2, |grad(small)|^2))
     so neither static border jitter nor periodic head motion dominates the residual.
  3. Compress the 9216-D residual into a compact 512-D unit fingerprint using a deterministic
     balanced orthogonal CountSketch (18 disjoint inputs per bucket with Rademacher +/-1 signs).
     Store a single bounded ring of 602 x 512 float32 fingerprints (~1.23 MB; ~1.9 MB total
     including rolling accumulators, smaller than near.py's ~2.35 MB) with capture timestamps.
  4. One BLAS matrix-vector product (602 x 512) per frame feeds three temporal scales:
     - Scale 1 (Frame-index, lags 11..600): fast (W=24) and slow (W=54) local lag-sharpness
       S(L) = R(L) - max(0, R(L-1), R(L+1)) for steady, jittered, and frame-locked VFR loops.
     - Scale 2 (Fine 30 Hz time-lag, 0.37..20.0 s): fast (W=24) and slow (W=54) neighbor-gated
       z-scaled sharpness (mean sharpness computed BEFORE sqrt(n/W) scaling, requiring both
       immediate neighbors to meet min_active) for drop bursts, random drops, and time-locked VFR.
     - Scale 3 (Coarse 2-slot / 66.7 ms overlapping time-lag mean, W=75, neighbor-gated at +/-2):
       zero-bias 2-slot pooling for non-30-Hz clocks (e.g. 25 fps) and jitter + drop bursts.

Never edits or creates BPM readings of its own; retains no raw frames.
"""
import math

import cv2
import numpy as np

# Predeclared constants locked before any 51000+ comparator or 61000+ prospective seed.
HOLD = 0.55            # Seconds. Matches PulseDecoder / RepeatGuard gap limit.
SIZE = (64, 48)        # (width, height); exact divisor of 320x240 and 640x480.
HP_KSIZE = (5, 5)      # Spatial box high-pass kernel.
EMA_ALPHA = 0.05       # Causal gradient-reference EMA rate.
HP_EMA_TAU = 0.65      # Seconds. Time constant for time-aware hp_ema adaptation.
HP_ALPHA_MIN = 0.02    # Lower clamp on per-frame hp_ema decay.
HP_ALPHA_MAX = 0.35    # Upper clamp on per-frame hp_ema decay.
GRAD_SCALE = 0.25      # Dual static+moving edge downweight scale.
SKETCH_DIM = 512       # Compact fingerprint dimension (9216 / 512 = 18 inputs/bucket).
SKETCH_SEED = 20261229 # Fixed deterministic seed for balanced orthogonal CountSketch.
MIN_LAG = 11           # Shortest direct lag (shorter loops hit k*L in [11, 600]).
MAX_LAG = 600          # Longest direct lag (20.0 s at 30 fps; full PulseDecoder window).
DT_FINE = 1.0 / 30.0   # Fine time-lag grid spacing (33.3 ms).
CLIP = 0.18            # Per-frame cosine clip to resist single-frame outliers/hiccups.
W_FAST = 24            # Fast rolling window (frames, 0.80 s at 30 fps).
W_SLOW = 54            # Slow rolling window (frames, 1.80 s at 30 fps).
W_COARSE = 75          # Coarse rolling window (frames, 2.50 s at 30 fps).
MIN_ACT_FAST = 16      # Minimum active matched samples in Scale 2 fast window.
MIN_ACT_SLOW = 20      # Minimum active matched samples in Scale 2 slow window.
MIN_ACT_COARSE = 24    # Minimum active matched samples in Scale 3 coarse window.
THRESH_FRAME_FAST = 0.066  # Scale 1 fast threshold (frame-index, W=24).
THRESH_FRAME_SLOW = 0.048  # Scale 1 slow threshold (frame-index, W=54).
THRESH_TIME_FAST = 0.066   # Scale 2 fast threshold (fine 30 Hz time-lag, W=24).
THRESH_TIME_SLOW = 0.048   # Scale 2 slow threshold (fine 30 Hz time-lag, W=54).
THRESH_COARSE = 0.038      # Scale 3 coarse threshold (2-slot overlapping time-lag, W=75).
NORM_EPS = 1e-6        # Minimum fingerprint L2 norm treated as active.


def _grad2(img):
    """Mean squared central finite-difference gradient per pixel."""
    gx = img[:, 2:, :] - img[:, :-2, :]
    gy = img[2:, :, :] - img[:-2, :, :]
    g2 = np.zeros(img.shape[:2], np.float32)
    g2[:, 1:-1] += (gx * gx).mean(axis=2) * 0.25
    g2[1:-1, :] += (gy * gy).mean(axis=2) * 0.25
    return g2


class MultiScaleFingerprintDetector:
    """Bounded single-ring multi-scale fingerprint detector for 11..600 frame loops and drop bursts."""

    def __init__(
        self,
        size=SIZE,
        sketch_dim=SKETCH_DIM,
        min_lag=MIN_LAG,
        max_lag=MAX_LAG,
        dt_fine=DT_FINE,
        clip=CLIP,
        w_fast=W_FAST,
        w_slow=W_SLOW,
        w_coarse=W_COARSE,
        min_act_fast=MIN_ACT_FAST,
        min_act_slow=MIN_ACT_SLOW,
        min_act_coarse=MIN_ACT_COARSE,
        thresh_frame_fast=THRESH_FRAME_FAST,
        thresh_frame_slow=THRESH_FRAME_SLOW,
        thresh_time_fast=THRESH_TIME_FAST,
        thresh_time_slow=THRESH_TIME_SLOW,
        thresh_coarse=THRESH_COARSE,
    ):
        if min_lag < 2 or max_lag < min_lag:
            raise ValueError("Expected 2 <= min_lag <= max_lag")
        self.size = tuple(size)
        self.in_dim = self.size[0] * self.size[1] * 3
        if sketch_dim <= 0 or self.in_dim % sketch_dim != 0:
            raise ValueError(f"sketch_dim ({sketch_dim}) must evenly divide {self.in_dim}")
        self.dim = int(sketch_dim)
        self.group = self.in_dim // self.dim
        rng = np.random.default_rng(SKETCH_SEED)
        self.perm = rng.permutation(self.in_dim).astype(np.int32)
        self.signs = rng.choice(np.array([-1.0, 1.0], np.float32), size=self.in_dim)

        self.min_lag, self.max_lag = int(min_lag), int(max_lag)
        self.dt_fine = float(dt_fine)
        self.clip = float(clip)
        self.w_fast, self.w_slow, self.w_coarse = int(w_fast), int(w_slow), int(w_coarse)
        self.min_act_fast = int(min_act_fast)
        self.min_act_slow = int(min_act_slow)
        self.min_act_coarse = int(min_act_coarse)
        self.thresh_frame_fast = float(thresh_frame_fast)
        self.thresh_frame_slow = float(thresh_frame_slow)
        self.thresh_time_fast = float(thresh_time_fast)
        self.thresh_time_slow = float(thresh_time_slow)
        self.thresh_coarse = float(thresh_coarse)

        self.cap = self.max_lag + 2
        self.lags = np.arange(self.min_lag - 1, self.max_lag + 2, dtype=np.int32)
        self.n_lags = len(self.lags)
        self.n_coarse = self.n_lags - 1
        self.reset()

    def reset(self):
        self.ema = None
        self.hp_ema = None
        self.last_t = None

        # Single bounded shared fingerprint ring + capture timestamps.
        self.ring = np.zeros((self.cap, self.dim), np.float32)
        self.ring_t = np.full(self.cap, -1e9, np.float64)
        self.ring_pos = 0
        self.count = 0

        # Scale 1: Frame-index rolling lag accumulators (fast & slow).
        self.f_bf = np.zeros((self.w_fast, self.n_lags), np.float32)
        self.f_bs = np.zeros((self.w_slow, self.n_lags), np.float32)
        self.f_sf = np.zeros(self.n_lags, np.float32)
        self.f_ss = np.zeros(self.n_lags, np.float32)
        self.f_pf = self.f_ps = 0

        # Scale 2: Fine 30 Hz time-lag rolling accumulators (fast & slow).
        self.tf_bc = np.zeros((self.w_fast, self.n_lags), np.float32)
        self.tf_ba = np.zeros((self.w_fast, self.n_lags), np.uint8)
        self.tf_sc = np.zeros(self.n_lags, np.float32)
        self.tf_sa = np.zeros(self.n_lags, np.int32)
        self.tf_p = 0

        self.ts_bc = np.zeros((self.w_slow, self.n_lags), np.float32)
        self.ts_ba = np.zeros((self.w_slow, self.n_lags), np.uint8)
        self.ts_sc = np.zeros(self.n_lags, np.float32)
        self.ts_sa = np.zeros(self.n_lags, np.int32)
        self.ts_p = 0

        # Scale 3: Coarse 2-slot (66.7 ms) overlapping time-lag mean accumulator.
        self.c_bc = np.zeros((self.w_coarse, self.n_coarse), np.float32)
        self.c_ba = np.zeros((self.w_coarse, self.n_coarse), np.uint8)
        self.c_sc = np.zeros(self.n_coarse, np.float32)
        self.c_sa = np.zeros(self.n_coarse, np.int32)
        self.c_p = 0

        self.last_scores = (0.0, 0.0, 0.0, 0.0, 0.0)
        self.last_lag = 0
        self.last_scale = ""

    def memory_bytes(self):
        """Exact fixed NumPy buffer footprint in bytes (excludes transient frame resize)."""
        return sum(v.nbytes for v in self.__dict__.values() if isinstance(v, np.ndarray))

    def _fingerprint(self, frame_bgr, dt):
        small = cv2.resize(frame_bgr, self.size, interpolation=cv2.INTER_AREA).astype(np.float32)
        if self.ema is None:
            self.ema = small.copy()
        else:
            self.ema *= 1.0 - EMA_ALPHA
            self.ema += EMA_ALPHA * small
        hp = small - cv2.boxFilter(small, -1, HP_KSIZE)
        if self.hp_ema is None:
            self.hp_ema = hp.copy()
            return np.zeros(self.dim, np.float32), False
        alpha = 1.0 - math.exp(-dt / HP_EMA_TAU) if (dt is not None and dt > 0.0) else EMA_ALPHA
        alpha = min(max(alpha, HP_ALPHA_MIN), HP_ALPHA_MAX)
        self.hp_ema *= 1.0 - alpha
        self.hp_ema += alpha * hp

        g2 = np.maximum(_grad2(self.ema), _grad2(small))
        weight = 1.0 / (1.0 + GRAD_SCALE * g2)
        res = hp - self.hp_ema
        res -= res.mean(axis=(0, 1), keepdims=True)
        flat = (res * weight[..., None]).ravel()
        proj = (flat[self.perm] * self.signs).reshape(self.dim, self.group).sum(axis=1)
        norm = float(np.linalg.norm(proj))
        if norm <= NORM_EPS:
            return np.zeros(self.dim, np.float32), False
        proj /= norm
        return proj, True

    @staticmethod
    def _sharp_dense(mean_corr):
        interior = mean_corr[1:-1]
        nbr = np.maximum(0.0, np.maximum(mean_corr[:-2], mean_corr[2:]))
        sharp = interior - nbr
        i = int(np.argmax(sharp))
        return max(0.0, float(sharp[i])), i + 1

    @staticmethod
    def _sharp_z(sums, counts, w_ref, min_act, off=1):
        """Neighbor-gated mean sharpness scaled by sqrt(count / w_ref) AFTER baseline removal."""
        valid = counts >= min_act
        mean = np.where(valid, sums / np.maximum(counts, 1).astype(np.float32), 0.0)
        ok = valid[off:-off] & valid[:-2 * off] & valid[2 * off:]
        if not np.any(ok):
            return 0.0, 0
        nbr = np.maximum(0.0, np.maximum(mean[:-2 * off], mean[2 * off:]))
        raw_sharp = mean[off:-off] - nbr
        z_sharp = np.where(ok, raw_sharp * np.sqrt(counts[off:-off].astype(np.float32) / float(w_ref)), -1.0)
        i = int(np.argmax(z_sharp))
        return max(0.0, float(z_sharp[i])), i + off

    def step(self, frame_bgr, captured_at=None):
        """Advance by one BGR frame and monotonic timestamp (seconds).

        If captured_at is None, advances by DT_FINE (30 fps synthetic default).
        Returns (detected, scores_5tuple, lag_slots, winning_scale).
        """
        if captured_at is None:
            t = 0.0 if self.last_t is None else self.last_t + self.dt_fine
        else:
            t = float(captured_at)
        dt = None if self.last_t is None else (t - self.last_t)
        self.last_t = t

        vec, active = self._fingerprint(frame_bgr, dt)

        if active and self.count > 0:
            dots = self.ring @ vec
            # Scale 1: Frame-index lags 10..601.
            idx = (self.ring_pos - self.lags) % self.cap
            cf = np.clip(dots[idx], -self.clip, self.clip)
            if self.count < self.max_lag + 1:
                cf[self.lags > self.count] = 0.0

            # Scale 2: Fine 30 Hz time-lag bins from the exact same dot products.
            ages = t - self.ring_t
            lo = (self.min_lag - 1.5) * self.dt_fine
            hi = (self.max_lag + 1.5) * self.dt_fine
            mask = (ages >= lo) & (ages <= hi)
            if np.any(mask):
                bins = np.rint(ages[mask] / self.dt_fine).astype(np.int32) - (self.min_lag - 1)
                inb = (bins >= 0) & (bins < self.n_lags)
                if np.any(inb):
                    b1 = bins[inb]
                    v1 = np.clip(dots[mask][inb], -self.clip, self.clip)
                    cnt = np.bincount(b1, minlength=self.n_lags)
                    sm = np.bincount(b1, weights=v1, minlength=self.n_lags).astype(np.float32)
                    at = (cnt > 0).astype(np.uint8)
                    ct = np.where(cnt > 0, sm / np.maximum(cnt, 1), 0.0).astype(np.float32)
                else:
                    ct = np.zeros(self.n_lags, np.float32)
                    at = np.zeros(self.n_lags, np.uint8)
            else:
                ct = np.zeros(self.n_lags, np.float32)
                at = np.zeros(self.n_lags, np.uint8)

            # Scale 3: Coarse 2-slot (66.7 ms) overlapping mean (zero order-statistic bias).
            s2_a = at[:-1] + at[1:]
            ac = (s2_a > 0).astype(np.uint8)
            cc = np.where(
                s2_a > 0,
                (ct[:-1] + ct[1:]) / np.maximum(s2_a, 1).astype(np.float32),
                0.0,
            ).astype(np.float32)
        else:
            cf = np.zeros(self.n_lags, np.float32)
            ct = np.zeros(self.n_lags, np.float32)
            at = np.zeros(self.n_lags, np.uint8)
            cc = np.zeros(self.n_coarse, np.float32)
            ac = np.zeros(self.n_coarse, np.uint8)

        # Store current fingerprint in single shared ring.
        self.ring[self.ring_pos] = vec
        self.ring_t[self.ring_pos] = t
        self.ring_pos = (self.ring_pos + 1) % self.cap
        self.count += 1

        # Update Scale 1 rolling windows.
        self.f_sf -= self.f_bf[self.f_pf]
        self.f_bf[self.f_pf] = cf
        self.f_sf += cf
        self.f_pf = (self.f_pf + 1) % self.w_fast

        self.f_ss -= self.f_bs[self.f_ps]
        self.f_bs[self.f_ps] = cf
        self.f_ss += cf
        self.f_ps = (self.f_ps + 1) % self.w_slow

        # Update Scale 2 rolling windows.
        self.tf_sc -= self.tf_bc[self.tf_p]
        self.tf_bc[self.tf_p] = ct
        self.tf_sc += ct
        self.tf_sa -= self.tf_ba[self.tf_p]
        self.tf_ba[self.tf_p] = at
        self.tf_sa += at
        self.tf_p = (self.tf_p + 1) % self.w_fast

        self.ts_sc -= self.ts_bc[self.ts_p]
        self.ts_bc[self.ts_p] = ct
        self.ts_sc += ct
        self.ts_sa -= self.ts_ba[self.ts_p]
        self.ts_ba[self.ts_p] = at
        self.ts_sa += at
        self.ts_p = (self.ts_p + 1) % self.w_slow

        # Update Scale 3 rolling window.
        self.c_sc -= self.c_bc[self.c_p]
        self.c_bc[self.c_p] = cc
        self.c_sc += cc
        self.c_sa -= self.c_ba[self.c_p]
        self.c_ba[self.c_p] = ac
        self.c_sa += ac
        self.c_p = (self.c_p + 1) % self.w_coarse

        ff = fs = tff = tfs = tc = 0.0
        l_ff = l_fs = l_tff = l_tfs = l_tc = 0
        if self.count >= self.w_fast + self.min_lag:
            ff, idx_ff = self._sharp_dense(self.f_sf / self.w_fast)
            l_ff = int(self.lags[idx_ff])
        if self.count >= self.w_slow + self.min_lag:
            fs, idx_fs = self._sharp_dense(self.f_ss / self.w_slow)
            l_fs = int(self.lags[idx_fs])
        if self.count >= self.min_act_fast + self.min_lag:
            tff, idx_tff = self._sharp_z(self.tf_sc, self.tf_sa, self.w_fast, self.min_act_fast, off=1)
            l_tff = int(self.lags[idx_tff])
        if self.count >= self.min_act_slow + self.min_lag:
            tfs, idx_tfs = self._sharp_z(self.ts_sc, self.ts_sa, self.w_slow, self.min_act_slow, off=1)
            l_tfs = int(self.lags[idx_tfs])
        if self.count >= self.min_act_coarse + self.min_lag:
            tc, idx_tc = self._sharp_z(self.c_sc, self.c_sa, self.w_coarse, self.min_act_coarse, off=2)
            l_tc = int(self.lags[idx_tc])

        scores = (ff, fs, tff, tfs, tc)
        checks = (
            (ff >= self.thresh_frame_fast, "frame_fast", l_ff),
            (fs >= self.thresh_frame_slow, "frame_slow", l_fs),
            (tff >= self.thresh_time_fast, "time_fast", l_tff),
            (tfs >= self.thresh_time_slow, "time_slow", l_tfs),
            (tc >= self.thresh_coarse, "time_coarse", l_tc),
        )
        hit = False
        scale = ""
        lag = 0
        for ok, name, lg in checks:
            if ok:
                hit = True
                scale = name
                lag = lg
                break

        self.last_scores = scores
        self.last_lag = lag
        self.last_scale = scale
        return hit, scores, lag, scale


class MultiScaleRepeatGuard:
    """Wrap an exact RepeatGuard or PulseDecoder with bounded multi-scale repeat blocking.

    Never creates or alters a BPM reading of its own: it only blocks, resets the wrapped
    decoder on sustained multi-scale loop detection, and preserves monotonically
    non-decreasing reading_id across restarts.
    """

    def __init__(self, inner, detector=None):
        self.inner = inner
        self.detector = detector or MultiScaleFingerprintDetector()
        self.last = None
        self.blocked = False
        self.offset = 0
        self.sequence = 0
        self.triggers = 0
        self.blocked_frames = 0
        self.scale_hits = {}

    def _blank(self, status):
        return dict(
            reading_id=self.sequence,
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

    def _reset_inner(self):
        if hasattr(self.inner, "_block"):
            self.inner._block("multi_scale_repeat")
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
        if not math.isfinite(t) or (self.last is not None and not 0.0 < t - self.last <= HOLD):
            self.detector.reset()
            self.last = None
            self.blocked = False
            res = self.inner.push(frame_bgr, t)
            self.sequence = max(self.sequence, self.offset + res["reading_id"])
            return dict(res, reading_id=self.sequence)
        self.last = t
        hit, _, _, scale = self.detector.step(frame_bgr, t)
        if hit:
            if not self.blocked:
                self._reset_inner()
                self.blocked = True
                self.triggers += 1
                self.scale_hits[scale] = self.scale_hits.get(scale, 0) + 1
            self.blocked_frames += 1
            return self._blank("multi_scale_repeat")
        self.blocked = False
        res = self.inner.push(frame_bgr, t)
        self.sequence = max(self.sequence, self.offset + res["reading_id"])
        return dict(res, reading_id=self.sequence)
