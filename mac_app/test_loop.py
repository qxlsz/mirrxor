"""Synthetic capture regressions. No camera, weights, profile or network."""
from itertools import chain, cycle, islice
import os
import threading
import time
import unittest
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
import numpy as np
from PySide6.QtWidgets import QApplication

from macpulse.decoder import PulseDecoder
from macpulse.verify import FixedFace, synthetic_frames
from . import capture
from .app import Dashboard

# Same amplitude-only stand-in as experiments/mlxtime at 41641f7.
RANKER = np.tile(np.float32([1, 1, 0, 1, 0]) / 21, 7)


def decoder(_=None):
    with patch("macpulse.decoder.load_weights", return_value=RANKER):
        model = PulseDecoder(None)
    model.detector = FixedFace()
    return model


def capture_rows(frames, factory=decoder):
    stop = threading.Event()
    sent = []

    class Source:
        code = 1
        stamp = 0.

        def read(self):
            frame = next(frames, None)
            self.stamp += 1/30
            if frame is None:
                stop.set()
            return frame is not None, frame

        def release(self):
            pass

    with patch.object(capture, "send", lambda meta, pixels=b"": sent.append(meta["result"])):
        capture.run(None, stop, Source, factory)
    return sent


class Loop(unittest.TestCase):
    def test_capture_blocks_loop_and_recovers(self):
        live = list(synthetic_frames(72))
        replay = islice(cycle(live[-20:]), 660)
        rows = capture_rows(chain(live, replay, synthetic_frames(90)))
        self.assertEqual(rows[599]["bpm"], 72)
        self.assertTrue(all(r["reading_id"] == 1 for r in rows[600:1260]))
        for row in rows[617:1260]:
            self.assertEqual(row["status"], "stale")
            self.assertFalse(row["bpm"] or row["trace"] or row["scores"] or row["rois"])
            self.assertIsNone(row["window_end"])
        self.assertFalse(any(r["bpm"] for r in rows[1260:-1]))
        self.assertEqual((rows[-1]["reading_id"], rows[-1]["bpm"]), (2, 90))

    def test_still_and_clock_reset(self):
        frame = next(synthetic_frames())
        guard = capture.RepeatGuard(decoder())
        for i in range(60):
            row = guard.push(frame, i/30)
        self.assertEqual(row["status"], "frozen")
        self.assertEqual(guard.push(frame, 0)["status"], "gap")
        self.assertFalse(guard.seen)
        self.assertEqual(guard.push(frame, .1)["status"], "collecting")
        self.assertEqual(guard.push(frame, 2)["status"], "gap")

    def test_history_bound_and_expiry(self):
        fake = Mock()
        fake.push.return_value = dict(reading_id=0, status="collecting")
        guard = capture.RepeatGuard(fake)
        for i in range(3000):
            guard.push(np.array([i], dtype=np.int32), i/200)
        self.assertEqual(len(guard.seen), guard.LIMIT)
        guard = capture.RepeatGuard(fake)
        for i in range(1200):
            row = guard.push(np.array([i % 600], dtype=np.int32), i/30)
            self.assertEqual(row["status"], "collecting")
        self.assertEqual(len(guard.seen), 600)

    def test_stale_cannot_feed_watch_or_calibration(self):
        app = QApplication.instance() or QApplication([])
        ui = Dashboard()
        ui.proc = Mock()
        ui.profile = Mock()
        ui.personal = 80
        ui.started = time.monotonic()
        ui.last_frame = None
        ui.offset = time.time() - ui.started
        ui.reading_id = 0
        # A stale flag wins even if a future worker includes cached values.
        row = dict(status="stale", bpm=80, trace=[1], scores=[1], reading_id=1,
                   window_start=ui.started-20, window_end=ui.started)
        ui.accept(dict(time=ui.started, w=1, h=1, result=row), bytes(3))
        ui.pending.append((ui.started+ui.offset-.2, 80, "Relay"))
        ui.tick()
        self.assertEqual(ui.result, {"status": "stale"})
        self.assertFalse(ui.image or ui.personal or ui.session.windows or ui.session.pairs)
        ui.profile.observe.assert_not_called()
        ui.profile.pair.assert_not_called()
        ui.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
