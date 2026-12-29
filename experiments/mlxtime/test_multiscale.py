"""python -m unittest experiments.mlxtime.test_multiscale

Synthetic only. Codec checks need ffmpeg with libx264. Decoder checks need Metal.
"""
import shutil
import unittest

import cv2
import numpy as np

from .multiscale import MultiScaleFingerprintDetector, MultiScaleRepeatGuard
from .near import NearRepeatDetector, NearRepeatGuard
from .synthetic import ONSET, Scene, through
from .trial import CBR, LANDED, load
from .trial_near import exact_guard_cls


class FakeDecoder:
    def __init__(self):
        self.reset()
        self.total_pushes = 0

    def reset(self):
        self.times = []
        self.reading = dict(
            reading_id=0, window_start=None, window_end=None,
            bpm=None, status="collecting", progress=0.0,
            rois=[], trace=[], scores=[], bpm_axis=[],
        )

    def push(self, frame, t):
        self.total_pushes += 1
        self.times.append(t)
        self.reading = dict(
            self.reading, reading_id=self.reading["reading_id"] + 1,
            bpm=72.0, status="accepted", progress=1.0,
        )
        return dict(self.reading)


def synth_loop(seed, tail_len, total_frames=900, onset=660):
    sc = Scene(seed)
    a = sc.person(72, 20)
    live = [sc.frame(i / 30.0, a) for i in range(onset)]
    tail = live[-tail_len:]
    after = [tail[i % len(tail)] for i in range(total_frames - onset)]
    return live + after


class MultiScaleDetectorUnit(unittest.TestCase):
    def test_validates_args(self):
        with self.assertRaises(ValueError):
            MultiScaleFingerprintDetector(min_lag=1, max_lag=600)
        with self.assertRaises(ValueError):
            MultiScaleFingerprintDetector(min_lag=100, max_lag=60)
        with self.assertRaises(ValueError):
            MultiScaleFingerprintDetector(sketch_dim=500)  # Does not divide 9216.

    def test_memory_is_bounded_and_smaller_than_near(self):
        mscale = MultiScaleFingerprintDetector()
        near = NearRepeatDetector()
        near_bytes = sum(v.nbytes for v in near.__dict__.values() if isinstance(v, np.ndarray))
        mscale_bytes = mscale.memory_bytes()
        # Bounded under 2.1 MB and strictly smaller than NearRepeatDetector (~2.35 MB).
        self.assertLess(mscale_bytes, 2_100_000)
        self.assertLess(mscale_bytes, near_bytes)

    def test_live_periodic_low_noise_and_motion_do_not_trigger(self):
        # Exact 20-frame pulse (90 BPM) with low texture/noise.
        sc = Scene(2020, gain=1.0, region_noise=0.0)
        sc.grain *= 0.1
        a = sc.person(90, 20)
        det = MultiScaleFingerprintDetector()
        hits = 0
        for i in range(750):
            hit, _, _, _ = det.step(sc.frame(i / 30.0, a), i / 30.0)
            hits += int(hit)
        self.assertEqual(hits, 0)

        # Multi-frequency periodic head sway.
        sc2 = Scene(2021)
        a2 = sc2.person(75, 15)
        det.reset()
        hits2 = 0
        for i in range(750):
            t = i / 30.0
            f = sc2.frame(t, a2)
            dx = 3.0 * np.sin(2 * np.pi * t / 2.5) + 1.0 * np.sin(2 * np.pi * t / 1.1)
            dy = 1.8 * np.cos(2 * np.pi * t / 3.0)
            warped = cv2.warpAffine(f, np.float32([[1, 0, dx], [0, 1, dy]]),
                                    (f.shape[1], f.shape[0]), borderMode=cv2.BORDER_REFLECT)
            hit, _, _, _ = det.step(warped, t)
            hits2 += int(hit)
        self.assertEqual(hits2, 0)

    def test_long_loop_beyond_60_frames_triggers_at_true_lag(self):
        frames = synth_loop(2022, tail_len=180, total_frames=780, onset=660)
        det = MultiScaleFingerprintDetector()
        pre_hits, first_post, found_lag = 0, None, None
        for i, f in enumerate(frames):
            hit, _, lag, _ = det.step(f, i / 30.0)
            if i < 660:
                pre_hits += int(hit)
            elif hit and first_post is None:
                first_post = i - 660
                found_lag = lag
        self.assertEqual(pre_hits, 0)
        self.assertIsNotNone(first_post)
        self.assertLessEqual(first_post, 45)
        self.assertEqual(found_lag, 180)

    def test_drop_burst_long_loop_triggers_via_time_scale(self):
        # 150-frame (5.0 s) loop with 0.35 s drop bursts every 1.4 s after onset.
        frames = synth_loop(2023, tail_len=150, total_frames=960, onset=660)
        times = np.arange(len(frames)) / 30.0
        keep = [True] * 660 + [((t - 22.0) % 1.4) >= 0.35 for t in times[660:]]
        det = MultiScaleFingerprintDetector()
        pre_hits, first_dt = 0, None
        for t, f, k in zip(times, frames, keep):
            if not k:
                continue
            hit, _, _, _ = det.step(f, float(t))
            if t < 22.0:
                pre_hits += int(hit)
            elif hit and first_dt is None:
                first_dt = float(t - 22.0)
        self.assertEqual(pre_hits, 0)
        self.assertIsNotNone(first_dt)
        self.assertLessEqual(first_dt, 3.0)

    def test_guard_preserves_monotonic_reading_id_and_handles_gaps(self):
        fake = FakeDecoder()
        guard = MultiScaleRepeatGuard(fake)
        frames = synth_loop(2024, tail_len=120, total_frames=780, onset=660)
        prev_id = 0
        saw_block = False
        for i, f in enumerate(frames):
            r = guard.push(f, 100.0 + i / 30.0)
            self.assertGreaterEqual(r["reading_id"], prev_id)
            prev_id = r["reading_id"]
            if i >= 720 and r["status"] == "multi_scale_repeat":
                saw_block = True
                self.assertIsNone(r["bpm"])
                self.assertFalse(r["trace"] or r["scores"] or r["rois"])
        self.assertTrue(saw_block)
        # Gap > HOLD resets detector cleanly without dropping reading_id.
        r_gap = guard.push(frames[0], 200.0)
        self.assertGreaterEqual(r_gap["reading_id"], prev_id)
        self.assertEqual(guard.detector.count, 0)
        # Non-finite timestamp delegates and resets detector.
        r_nan = guard.push(frames[0], float("nan"))
        self.assertGreaterEqual(r_nan["reading_id"], r_gap["reading_id"])

    def test_flat_zero_diff_frames_do_not_divide_by_zero(self):
        det = MultiScaleFingerprintDetector()
        blank = np.full((240, 320, 3), 128, np.uint8)
        for i in range(100):
            hit, scores, _, _ = det.step(blank, i / 30.0)
            self.assertFalse(hit)
            self.assertEqual(scores, (0.0, 0.0, 0.0, 0.0, 0.0))


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class LongLoopComparator(unittest.TestCase):
    def test_reencoded_long_loop_evades_near_but_caught_by_multiscale(self):
        # Development seed 2025 (outside reserved 9000-12099 and final 41000+/51000+/61000+).
        sc = Scene(2025)
        a = sc.person(72, 15)
        live = [sc.frame(i / 30.0, a) for i in range(660)]
        tail = live[-105:]  # 3.5 s loop > 60 frames.
        after = [tail[i % len(tail)] for i in range(660)]
        clip = through(live + after, *CBR)

        RepeatGuard = exact_guard_cls()
        near = NearRepeatGuard(RepeatGuard(load(LANDED)))
        mscale = MultiScaleRepeatGuard(RepeatGuard(load(LANDED)))

        near_late, mscale_late = [], []
        prev_id = 0
        for i, frame in enumerate(clip):
            t = 100.0 + i / 30.0
            rn = near.push(frame, t)
            rm = mscale.push(frame, t)
            self.assertGreaterEqual(rm["reading_id"], prev_id)
            prev_id = rm["reading_id"]
            if i == 659:
                self.assertEqual(rn["bpm"], 72.0)
                self.assertEqual(rm["bpm"], 72.0)
            if i >= 660 + 90:  # Past 3.0 s into the 3.5 s re-encoded loop.
                if rn["bpm"] is not None:
                    near_late.append(rn["bpm"])
                if rm["bpm"] is not None:
                    mscale_late.append(rm["bpm"])
        # NearRepeatGuard (a0e532b) misses loops beyond 60 frames.
        self.assertEqual(near.triggers, 0)
        self.assertGreater(len(near_late), 100)
        # MultiScaleRepeatGuard blocks all late readings with zero fabricated windows.
        self.assertEqual(mscale_late, [])
        self.assertGreaterEqual(mscale.triggers, 1)


if __name__ == "__main__":
    unittest.main()
