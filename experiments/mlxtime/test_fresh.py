"""python -m unittest experiments.mlxtime.test_fresh

Synthetic only. Codec checks need ffmpeg with libx264. Decoder checks need Metal.
"""
import shutil
import sys
from types import ModuleType
import unittest

import cv2
import numpy as np

from .fresh import FreshDecoder, HOLD
from .synthetic import OVAL_BOX, Scene, frozen_oval, through
from .trial import BEFORE, LANDED, load


class Box:
    def __init__(self, *box):
        self.box = box

    def detectMultiScale(self, *args, **kwargs):
        return np.array([self.box])


class Fake:
    """Reports one evaluation per push. The box comes from the test."""

    def __init__(self):
        self.box, self.pushed = None, []
        self.face = np.array([0., 0, 100, 100])
        self.reset()

    def reset(self):
        self.times = []
        self.reading = dict(reading_id=0, bpm=None, status="collecting", scores=[], bpm_axis=[])

    def push(self, frame, t):
        assert not self.times or t > self.times[-1]
        self.times.append(t)
        self.pushed.append(t)
        self.box = self.face
        self.reading = dict(self.reading, reading_id=self.reading["reading_id"]+1, bpm=70, status="accepted")
        return dict(self.reading, progress=1., rois=[1], trace=[1])


def image(i):
    return np.full((4, 4, 3), i, np.uint8)


class Guard(unittest.TestCase):
    def setUp(self):
        self.fake = Fake()
        self.guard = FreshDecoder(self.fake)

    def feed(self, images, start=0., fps=30):
        for k, i in enumerate(images):
            self.guard.push(image(i), start + k/fps)
        return start + (len(images)-1)/fps

    def test_expires_without_frames(self):
        self.assertIsNone(self.guard.read(0)["bpm"])
        t = self.feed(range(10))
        self.assertEqual(self.guard.read(t+HOLD-.01)["bpm"], 70)
        for now in (t+HOLD+.01, t+3600, t-HOLD-.01):  # Stall, backlog, clocks that disagree.
            row = self.guard.read(now)
            self.assertEqual((row["bpm"], row["status"], row["progress"]), (None, "stale", 0))
            self.assertFalse(row["trace"] or row["rois"] or row["scores"])

    def test_repeats_do_not_count_as_new(self):
        t = self.feed([*range(10)] + [9]*30)
        self.assertIsNone(self.guard.read(t)["bpm"])
        self.assertEqual(len(self.fake.times), 40)  # The decoder still saw every frame.
        self.guard.push(image(50), t+1/30)
        self.assertEqual(self.fake.times, [t+1/30])  # New evidence starts a new window.

    def test_short_repeats_change_nothing(self):
        t = self.feed([*range(10)] + [9]*15 + [*range(20, 30)])
        self.assertEqual(self.guard.read(t)["bpm"], 70)
        self.assertEqual(len(self.fake.times), 35)

    def test_loop_longer_than_the_window(self):
        for length in (2, 12, 45, 240):
            self.setUp()
            t = self.feed([*range(length)] * (1350//length))
            self.assertIsNone(self.guard.read(t)["bpm"], length)
            self.assertEqual(len(self.fake.times), len(self.fake.pushed), length)

    def test_same_clip_one_window_later_is_new(self):
        # The Mac fixture plays 600 images twice. That loop is as long as the evidence.
        frames = [np.full((1, 1, 3), (i % 600 % 256, i % 600 // 256, 0), np.uint8) for i in range(1200)]
        for i, frame in enumerate(frames):
            self.guard.push(frame, 100 + i/30)
            self.assertEqual(self.guard.read(100 + i/30)["bpm"], 70)

    def test_face_found_elsewhere_after_a_miss(self):
        for shift, restarts in ((30., 0), (40., 1)):
            self.setUp()
            self.feed(range(5))
            home, self.fake.face = self.fake.face, None
            self.guard.push(image(5), 5/30)
            self.fake.face = home + [shift, 0, 0, 0]
            self.guard.push(image(6), 6/30)
            self.assertEqual(len(self.fake.times), 1 if restarts else 7)

    def test_numbers_rise_and_clock_restarts(self):
        self.feed(range(10))
        self.guard.push(image(99), 9/30)          # Duplicate time.
        self.guard.push(image(99), 9/30-HOLD+.1)  # Late frame.
        self.assertEqual(len(self.fake.times), 10)
        before = self.guard.read(9/30)["reading_id"]
        self.guard.push(image(98), 500)
        self.guard.push(image(97), 1)
        self.assertEqual(self.fake.times, [1])
        self.assertEqual(self.guard.read(1)["reading_id"], before+2)
        with self.assertRaises(ValueError):
            self.guard.push(image(96), float("nan"))


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class Frozen42(unittest.TestCase):
    """Commit 66bd73d. A still image at CRF 28 read 42 BPM in the v0.1 estimator."""

    def test_old_estimator_only(self):
        # ffmpeg converts rgb24 and bgr24 differently, so keep the original layout.
        clip = through([frozen_oval()[..., ::-1]]*600, *"-c:v libx264 -preset fast -crf 28".split(),
                       layout="rgb24")[..., ::-1]
        changed = [i for i in range(1, 600) if not np.array_equal(clip[i], clip[i-1])]
        self.assertEqual(changed, [1, 2, 3, 4, 250, 254, 500, 504])
        sys.modules.setdefault("av", ModuleType("av"))  # mirror.py opens files with it.
        import mirror
        x, y, a, b = OVAL_BOX
        batch = [(i/30, np.array([cv2.mean(f[int(y+j*b):int(y+l*b), int(x+i0*a):int(x+k*a)])[2::-1]
                                  for i0, j, k, l in mirror.REGIONS]), set()) for i, f in enumerate(clip)]
        spectra, quality, reasons = mirror.analyze(0, 20, batch)
        self.assertEqual((int(mirror.BPM[spectra[:, 0].argmax()]), round(quality, 4), reasons), (42, .1852, []))
        for commit in (BEFORE, LANDED):
            for guarded in (False, True):
                decoder = load(commit, Box(*OVAL_BOX))
                guard = FreshDecoder(decoder) if guarded else None
                for i, frame in enumerate(clip):
                    if guarded:
                        guard.push(frame, i/30)
                    row = guard.read(i/30) if guarded else decoder.push(frame, i/30)
                    self.assertIsNone(row["bpm"])


class Replay(unittest.TestCase):
    """One seed of the trial's central case on the real decoders."""

    def shown(self, commit, tail, guarded):
        scene = Scene(7)
        a = scene.person(72, 90)
        live = [scene.frame(i/30, a) for i in range(630)]
        frames = live + [live[-tail + i % tail] for i in range(660)]
        decoder = load(commit)
        guard, rows = FreshDecoder(decoder), []
        for i, frame in enumerate(frames):
            if guarded:
                guard.push(frame, i/30)
            rows.append((guard.read(i/30) if guarded else decoder.push(frame, i/30))["bpm"])
        self.assertEqual(set(rows[610:630]), {72})
        return {v for v in rows[630+17:] if v is not None}

    def test_loop_reads_its_own_length(self):
        for commit in (BEFORE, LANDED):
            self.assertIn(90, self.shown(commit, 20, False))
            self.assertEqual(self.shown(commit, 20, True), set())


if __name__ == "__main__":
    unittest.main()
