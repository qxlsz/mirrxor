"""python -m unittest experiments.mlxtime.test_near

Synthetic only. Codec checks need ffmpeg with libx264. Decoder checks need Metal.
"""
import shutil
import unittest

import cv2
import numpy as np

from .near import HOLD, NearRepeatDetector, NearRepeatGuard
from .synthetic import Scene, through
from .trial import CBR, LANDED, load
from .trial_near import exact_guard_cls


class FakeDecoder:
    def __init__(self):
        self.reset()
        self.total_pushes = 0

    def reset(self):
        self.times = []
        self.reading = dict(reading_id=0, window_start=None, window_end=None,
                            bpm=None, status="collecting", progress=0.,
                            rois=[], trace=[], scores=[], bpm_axis=[])

    def push(self, frame, t):
        self.total_pushes += 1
        self.times.append(t)
        self.reading = dict(self.reading, reading_id=self.reading["reading_id"] + 1,
                            bpm=72.0, status="accepted", progress=1.)
        return dict(self.reading)


def synth_loop(seed, tail_len, total_frames=900, onset=300):
    sc = Scene(seed)
    a = sc.person(72, 20)
    live = [sc.frame(i / 30, a) for i in range(onset)]
    tail = live[-tail_len:]
    after = [tail[i % len(tail)] for i in range(total_frames - onset)]
    return live + after


class NearDetectorUnit(unittest.TestCase):
    def test_validates_lags(self):
        with self.assertRaises(ValueError):
            NearRepeatDetector(min_lag=1, max_lag=60)
        with self.assertRaises(ValueError):
            NearRepeatDetector(min_lag=30, max_lag=20)

    def test_live_periodic_low_noise_does_not_trigger(self):
        # Exact 20-frame heartbeat period (90 BPM) with very low noise.
        sc = Scene(1020, gain=1.0, region_noise=0.0)
        sc.grain *= 0.2
        a = sc.person(90, 20)
        det = NearRepeatDetector()
        hits = 0
        for i in range(600):
            hit, _, _, _ = det.step(sc.frame(i / 30, a))
            hits += int(hit)
        self.assertEqual(hits, 0)

    def test_resized_and_jittered_loop_triggers_fast(self):
        frames = synth_loop(1021, tail_len=23, total_frames=420, onset=300)
        jr = np.random.default_rng(1021)
        transformed = []
        for f in frames:
            f2 = cv2.resize(cv2.resize(f, (240, 180), interpolation=cv2.INTER_AREA),
                            (320, 240), interpolation=cv2.INTER_LINEAR)
            dx, dy = jr.uniform(-0.35, 0.35, 2)
            m = np.float32([[1, 0, dx], [0, 1, dy]])
            f3 = cv2.warpAffine(f2, m, (320, 240), borderMode=cv2.BORDER_REFLECT)
            f3 = np.clip(f3.astype(np.float32) + jr.uniform(-0.8, 0.8), 0, 255).astype(np.uint8)
            transformed.append(f3)
        det = NearRepeatDetector()
        pre_hits, first_post = 0, None
        for i, f in enumerate(transformed):
            hit, _, _, lag = det.step(f)
            if i < 300:
                pre_hits += int(hit)
            elif hit and first_post is None:
                first_post = i - 300
                self.assertEqual(lag, 23)
        self.assertEqual(pre_hits, 0)
        self.assertIsNotNone(first_post)
        self.assertLessEqual(first_post, 25)

    def test_guard_preserves_monotonic_reading_id_and_handles_gaps(self):
        fake = FakeDecoder()
        guard = NearRepeatGuard(fake)
        frames = synth_loop(1022, tail_len=19, total_frames=420, onset=300)
        prev_id = 0
        saw_block = False
        for i, f in enumerate(frames):
            r = guard.push(f, 100.0 + i / 30)
            self.assertGreaterEqual(r["reading_id"], prev_id)
            prev_id = r["reading_id"]
            if i >= 330 and r["status"] == "near_repeat":
                saw_block = True
                self.assertIsNone(r["bpm"])
                self.assertFalse(r["trace"] or r["scores"] or r["rois"])
        self.assertTrue(saw_block)
        # Gap resets detector cleanly without dropping reading_id.
        r_gap = guard.push(frames[0], 200.0)
        self.assertGreaterEqual(r_gap["reading_id"], prev_id)
        self.assertEqual(guard.detector.count, 0)
        # Non-finite timestamp delegates and resets detector.
        r_nan = guard.push(frames[0], float("nan"))
        self.assertGreaterEqual(r_nan["reading_id"], r_gap["reading_id"])

    def test_flat_zero_diff_frames_do_not_divide_by_zero(self):
        det = NearRepeatDetector()
        blank = np.full((240, 320, 3), 128, np.uint8)
        for _ in range(80):
            hit, sf, ss, _ = det.step(blank)
            self.assertFalse(hit)
            self.assertEqual((sf, ss), (0.0, 0.0))


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class ReencodedLoopComparator(unittest.TestCase):
    def test_reencoded_loop_evades_78abd65_but_caught_by_near_guard(self):
        # Development seed 1025 (outside reserved 9000-12099 and final 41000+/51000+ ranges).
        sc = Scene(1025)
        a = sc.person(72, 15)
        live = [sc.frame(i / 30, a) for i in range(660)]
        after = [live[-20 + i % 20] for i in range(600)]
        clip = through(live + after, *CBR)

        RepeatGuard = exact_guard_cls()
        exact = RepeatGuard(load(LANDED))
        near = NearRepeatGuard(RepeatGuard(load(LANDED)))

        exact_late, near_late = [], []
        prev_near_id = 0
        for i, frame in enumerate(clip):
            t = 100.0 + i / 30
            re = exact.push(frame, t)
            rn = near.push(frame, t)
            self.assertGreaterEqual(rn["reading_id"], prev_near_id)
            prev_near_id = rn["reading_id"]
            if i == 659:
                self.assertEqual(re["bpm"], 72.0)
                self.assertEqual(rn["bpm"], 72.0)
            if i >= 660 + 60:  # Past 2.0 s into the re-encoded loop.
                if re["bpm"] is not None:
                    exact_late.append(re["bpm"])
                if rn["bpm"] is not None:
                    near_late.append(rn["bpm"])
        # Exact RepeatGuard (78abd65) fails on the re-encoded loop.
        self.assertGreater(len(exact_late), 100)
        # NearRepeatGuard blocks all readings past 2.0 s with zero fabricated windows.
        self.assertEqual(near_late, [])
        self.assertGreaterEqual(near.triggers, 1)


if __name__ == "__main__":
    unittest.main()
