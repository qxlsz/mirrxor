"""Synthetic capture regressions. No camera, real weights, saved profile or network."""
from collections import Counter
from contextlib import closing
from itertools import chain, cycle, islice, repeat
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
import numpy as np
from PySide6.QtWidgets import QApplication

from calibration.personal import PersonalCalibration
from macpulse.decoder import PulseDecoder
from macpulse.fixtures import load_synthetic_weights, write_synthetic_model_pair
from macpulse.verify import FixedFace, synthetic_frames
from . import app as app_mod, capture, charts, native
from .app import Dashboard
from .preflight import PermissionStatus
from .test_app import _SyntheticProcess

# Same amplitude-only stand-in as experiments/mlxtime at 41641f7.
RANKER = np.tile(np.float32([1, 1, 0, 1, 0]) / 21, 7)


class SometimesFace(FixedFace):
    """Finds the face only when the next item says so."""

    def __init__(self, faces):
        self.faces = faces

    def detectMultiScale(self, *args, **kwargs):
        return super().detectMultiScale(*args, **kwargs) if next(self.faces) else ()


def decoder(_=None):
    model = PulseDecoder(None, weight_loader=lambda _: RANKER)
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


class Pipe:
    """The worker's stdout. Each flush reaches the dashboard's process at once."""

    def __init__(self, proc, after):
        self.proc, self.after, self.data = proc, after, b""

    @property
    def buffer(self):
        return self

    def write(self, data):
        self.data += data

    def flush(self):
        data, self.data = self.data, b""
        self.proc.feed(data)
        self.after()


class WorkerToDashboard(unittest.TestCase):
    """The real capture loop drives the real dashboard over its own wire format."""

    def play(self, model, frames, folder, gaps=repeat(1/30), faces=repeat(True)):
        """Answer the first-run prompt. Return what each message left on screen and in the profile.
        Check coverage against how long each of them stayed on screen."""
        now, stop, shown, lasted = [1000.], threading.Event(), [], Counter()
        clock = SimpleNamespace(monotonic=lambda: now[0], time=lambda: now[0] + 1e9)

        class Source:
            code = 1

            def __init__(self):
                capture.send(dict(permission="pending"))  # As capture.main does before macOS asks.

            def read(self):
                frame = next(frames, None)
                if frame is None:
                    stop.set()
                gap = next(gaps)
                lasted[place[shown[-1][0]]] += gap
                now[0] += gap
                self.stamp = now[0]
                return frame is not None, frame

            def release(self):
                pass

        def look():
            row = (ui.status_headline(), ui.result.get("bpm"), ui.image is not None, len(ui.session.windows))
            if not shown or row[0] != shown[-1][0]:
                ui.grab()  # Paint every state once.
            shown.append(row)
            if row[0] == "stale":
                hints.add(ui.guidance())

        def factory(path):
            decoder = PulseDecoder(path, weight_loader=load_synthetic_weights)
            decoder.detector = SometimesFace(faces)
            return decoder

        hints = set()
        place = {"accepted": "Fresh", "collecting": "Warm-up", "face": "Withheld", "stale": "Lost", "frozen": "Lost",
                 "repeated_frame": "Lost", "Permission pending": "Not ready"}
        with patch.object(native, "discover", return_value=[("cam-1", "Synthetic")]), \
             patch.object(native, "auth_status", return_value=native.AUTH_NOT_DETERMINED), \
             patch.object(app_mod, "QProcess", _SyntheticProcess), \
             patch.object(app_mod, "time", clock), patch.object(charts, "time", clock):
            ui = Dashboard()
            self.addCleanup(ui.close)
            ui.profile = PersonalCalibration(folder, "synthetic", opted_in=True)
            ui.find()
            ui.toggle()
            with patch.object(sys, "stdout", Pipe(ui.proc, look)):
                capture.run(model, stop, Source, factory)
            self.assertEqual(ui.camera_status.permission.status, PermissionStatus.AUTHORIZED)
            self.assertLessEqual(hints, {"Waiting for fresh frames. Check the camera."})
            parts, self.causes = charts.capture_time(ui.quality_summary())
            for (name, _), seconds in zip(charts.PARTS, parts):
                self.assertAlmostEqual(seconds, lasted[name], places=6, msg=name)
            # The closest alternative. It finds nothing wrong in any of these sessions.
            self.assertEqual(ui.session.usable, len(ui.session.windows))
            with closing(sqlite3.connect(ui.profile._path)) as db:
                return shown, db.execute("SELECT start,end,raw FROM observations ORDER BY end").fetchall()

    def test_prompt_replay_and_recovery_match_in_both_formats(self):
        app = QApplication.instance() or QApplication([])
        live = list(synthetic_frames(72))
        runs = []
        with tempfile.TemporaryDirectory() as folder:
            for model in write_synthetic_model_pair(folder):
                replay = islice(cycle(live[-20:]), 90)
                (prompt, *shown), stored = self.play(model, chain(live, replay, synthetic_frames(90)),
                                                     Path(folder)/model.suffix)
                self.assertEqual(prompt, ("Permission pending", None, False, 0))
                self.assertEqual(shown[0], ("collecting", None, True, 0))
                self.assertEqual(shown[599], ("accepted", 72, True, 1))
                # Within 0.55 seconds the replay clears the screen, and nothing from it is kept.
                self.assertEqual(set(shown[617:690]), {("stale", None, False, 1)})
                self.assertFalse(any(bpm for _, bpm, *_ in shown[690:-1]))
                self.assertEqual(shown[-1], ("accepted", 90, True, 2))
                self.assertEqual([raw for *_, raw in stored], [72, 90])
                self.assertAlmostEqual(stored[1][0] - stored[0][1], 3, places=3)
                self.assertEqual(self.causes, ["looped frames 0:02"])
                runs.append((shown, stored))
        self.assertEqual(*runs)
        app.processEvents()

    def test_coverage_of_each_way_to_lose_a_reading(self):
        """A second of readings, then two of one fault, through the real decoder."""
        app = QApplication.instance() or QApplication([])
        live = [*synthetic_frames(72), *islice(synthetic_frames(72), 30)]
        fault = list(islice(synthetic_frames(80), 1, 61))  # Every rate starts with the same image.
        thirtieth, found = repeat(1/30), {}
        with tempfile.TemporaryDirectory() as folder:
            model, _ = write_synthetic_model_pair(folder)
            for name, frames, options in [
                ("loop", islice(cycle(live[-20:]), 60), {}),
                ("still picture", repeat(live[-1], 60), {}),
                ("no face", fault, dict(faces=chain(repeat(True, 79), repeat(False)))),
                ("half-second gaps", fault[:4], dict(gaps=chain(repeat(1/30, 630), repeat(.5, 4), thirtieth))),
            ]:
                with self.subTest(name):
                    shown, _ = self.play(model, chain(live, frames), Path(folder)/name.replace(" ", "-"), **options)
                    found[name] = shown[-1][0], self.causes
        self.assertEqual(found, {
            "loop": ("stale", ["looped frames 0:01"]), "no face": ("face", ["no face 0:02"]),
            "still picture": ("frozen", ["frozen frames 0:01", "repeated frames 0:01"]), "half-second gaps": ("accepted", [])})
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
