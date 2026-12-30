"""Run the real Swift bridge, worker and dashboard as one. Only AVFoundation and the clock are replaced.

Camera.swift is compiled unchanged next to test_camera_bridge.swift, whose stand-ins hide the camera
classes. The result does not refer to the real ones, so it cannot find or open a camera.
"""
import ctypes as c
from itertools import islice
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
import cv2
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from macpulse.decoder import PulseDecoder
from macpulse.fixtures import load_synthetic_weights, write_synthetic_model_pair
from macpulse.verify import FixedFace, synthetic_frames
from . import app as app_mod, capture, charts, native
from .app import Dashboard
from .camera_status import read_error_message
from .test_app import _SyntheticProcess
from .test_loop import Pipe

INTERRUPTED, ERROR, UNPLUGGED, SUSPENDED, GONE, NOTICE, READY = range(7)  # As in test_camera_bridge.swift.
BLANK = np.zeros((16, 16, 3), np.uint8)


class Clock:
    """One clock for Swift and Python. While a Mac sleeps, only the time of day moves on."""

    def __init__(self, lib):
        self.lib, self.wall, self.up = lib, 1.8e9, 1000.
        self.step(0)

    def step(self, seconds, asleep=False):
        self.wall += seconds
        self.up += 0 if asleep else seconds
        self.lib.fake_clock(self.wall, self.up)

    def time(self):
        return self.wall

    def monotonic(self):
        return self.up


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "needs macOS and swiftc")
class CameraBridge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root, here = Path(folder.name), Path(__file__).parent
        subprocess.run(["swiftc", "-emit-library", "-target", "arm64-apple-macos15.0", "-o", cls.root/"Camera.dylib",
                        here/"Camera.swift", here/"CameraISPGuard.swift", here/"test_camera_bridge.swift"], check=True, capture_output=True)

    def setUp(self):
        _SyntheticProcess.instances.clear()
        self.replace(native, "ROOT", self.root)
        lib = self.lib = native.bridge()
        lib.fake_clock.argtypes = c.c_double, c.c_double
        lib.fake_frame.argtypes = c.c_void_p, c.c_long, c.c_long, c.c_double, c.c_long
        lib.fake_late_frame.argtypes = c.c_void_p, c.c_long, c.c_long, c.c_double, c.c_void_p, c.c_size_t, c.c_void_p
        lib.fake_event.argtypes = c.c_int32, c.c_long
        lib.fake_running.restype = c.c_bool
        self.clock = Clock(lib)
        for module in (native, app_mod, charts):
            self.replace(module, "time", self.clock)
        self.replace(app_mod, "QProcess", _SyntheticProcess)
        for camera in range(2):
            lib.fake_event(READY, camera)
        self.addCleanup(lib.pulse_close)

    def replace(self, *args):
        patcher = patch.object(*args)
        patcher.start()
        self.addCleanup(patcher.stop)

    def frame(self, image=BLANK, late=0, back=0):
        """The camera delivers a frame. Its own timestamp can run late, or it can belong to an older session."""
        bgra = cv2.cvtColor(image, cv2.COLOR_BGR2BGRA)
        self.lib.fake_frame(bgra.ctypes.data, *image.shape[1::-1], self.clock.up + late, back)

    def work(self, uid, steps, factory, model=None):
        """Run one worker over frames and events until they end or it stops by itself. Return its reads."""
        test, stop, reads = self, threading.Event(), []
        limit = threading.Timer(20, stop.set)  # A frame that never arrives must not hang the tests.
        limit.start()
        self.addCleanup(limit.cancel)

        class Camera(native.Camera):
            def read(self):
                step = next(steps, None)
                if step is None:
                    stop.set()
                elif callable(step):
                    step()
                else:
                    test.clock.step(1/30)
                    test.frame(step)
                ok, image = super().read()
                reads.append(1 if ok else self.code)
                return ok, image

        capture.run(model, stop, lambda: Camera(uid, stop), factory,
                    wall_clock=self.clock.time, mono_clock=self.clock.monotonic)
        limit.cancel()
        return reads

    def play(self, ui, model, *steps):
        """Run a dashboard's worker with a synthetic model. Return what each message left on screen."""
        def factory(path):
            decoder = PulseDecoder(path, weight_loader=load_synthetic_weights)
            decoder.detector = FixedFace()
            return decoder

        shown, uid = [], json.loads(ui.proc.written[0])["uid"]
        look = lambda: shown.append((ui.status_headline(), ui.result.get("bpm"), len(ui.session.windows)))
        with patch.object(sys, "stdout", Pipe(ui.proc, look)):
            self.work(uid, iter(steps), factory, model)
        return shown

    def test_swift_and_python_agree_on_every_interruption(self):
        event, step = self.lib.fake_event, self.clock.step
        cases = {
            "session interrupted": (lambda: event(INTERRUPTED, 0), -3),
            "session error": (lambda: event(ERROR, 0), -3),
            "lid closed over the camera": (lambda: event(SUSPENDED, 0), -3),
            "unplugged": (lambda: event(UNPLUGGED, 0), -1),
            "unplugged without notice": (lambda: event(GONE, 0), -1),
            "gap in the camera's own time": (lambda: self.frame(late=1), -2),
            "frame held back too long": (lambda: (step(1/30), self.frame(), step(.6)), -2),
            "Mac slept": (lambda: step(1800, asleep=True), "clock"),
            "clock set back": (lambda: step(-120, asleep=True), "clock"),
        }
        for name, (interrupt, expected) in cases.items():
            with self.subTest(name):
                decoder = Mock(**{"push.return_value": dict(status="collecting", bpm=None, reading_id=0)})
                sent = []
                with patch.object(capture, "send", lambda meta, pixels=b"": sent.append(meta)):
                    reads = self.work("cam-1", iter([BLANK, BLANK, interrupt, lambda: event(READY, 0), BLANK]),
                                      lambda _: decoder)
                # Swift sees the cause itself, and the worker makes no further read once it does.
                self.assertEqual(reads, [1, 1, -2 if expected == "clock" else expected])
                self.assertEqual([m["result"]["status"] for m in sent[:-1]], ["collecting"] * 2)
                self.assertEqual(sent[-1].get("clock_discontinuity", False), expected == "clock")
                self.assertEqual(sent[-1]["error"], capture.CLOCK_CHANGED_NOTE if expected == "clock"
                                 else read_error_message(expected))
                self.assertFalse(self.lib.fake_running())
                event(READY, 0)

    def test_delays_within_the_limits_do_not_stop_the_camera(self):
        """Half a second between frames, and a clock corrected by most of a second."""
        decoder = Mock(**{"push.return_value": dict(status="collecting", bpm=None, reading_id=0)})
        with patch.object(capture, "send") as send:
            reads = self.work("cam-1", iter([BLANK, lambda: (self.clock.step(.5), self.frame()),
                                             lambda: (self.clock.step(.9, asleep=True), self.clock.step(1/30), self.frame()),
                                             BLANK]), lambda _: decoder)
        self.assertEqual(reads[:4], [1] * 4)
        self.assertTrue(all("result" in call.args[0] for call in send.call_args_list))

    def test_a_frame_that_arrives_during_a_read_is_not_a_time_jump(self):
        camera = native.Camera("cam-1", threading.Event())
        self.assertEqual(camera.code, 1)
        info, image = (c.c_double * 3)(), np.zeros((16, 16, 4), np.uint8)
        code = self.lib.fake_late_frame(image.ctypes.data, 16, 16, self.clock.up, camera.buffer.ctypes.data,
                                        camera.buffer.size, info)
        self.assertEqual((code, info[2] >= 0), (1, True))

    def test_nothing_from_the_previous_camera_reaches_the_next(self):
        first = native.Camera("cam-1", threading.Event())
        self.frame()
        self.assertTrue(first.read()[0])
        first.release()
        second = native.Camera("cam-2", threading.Event())
        self.frame(back=1)  # Still queued from the first session.
        for event in (NOTICE, UNPLUGGED):
            self.lib.fake_event(event, 0)
        self.assertEqual(self.lib.pulse_read(second.buffer.ctypes.data, second.buffer.size, (c.c_double * 3)()), 0)
        self.clock.step(1/30)
        self.frame()
        self.assertTrue(second.read()[0])

    def test_only_an_explicit_start_resumes_and_with_a_fresh_window(self):
        with tempfile.TemporaryDirectory() as folder:
            interruptions = [
                (lambda: self.lib.fake_event(INTERRUPTED, 0), read_error_message(-3), 2),
                (lambda: self.clock.step(1800, asleep=True), capture.CLOCK_CHANGED_NOTE, 1),  # Clears the session.
            ]
            for model, (interrupt, reason, windows) in zip(write_synthetic_model_pair(folder), interruptions):
                with self.subTest(model.suffix, reason=reason):
                    _SyntheticProcess.instances.clear()
                    ui = Dashboard()
                    self.addCleanup(ui.close)
                    ui.find()
                    ui.toggle()
                    shown = self.play(ui, model, *synthetic_frames(72), interrupt, *[BLANK] * 3)
                    self.assertEqual(shown[599], ("accepted", 72, 1))
                    self.assertEqual((len(shown), ui.proc, ui.note, ui.result, ui.image), (601, None, reason, {}, None))
                    # Pairs can still be exported, whatever Start does to the session later.
                    ui.session.pair(ui.session.windows[0].end - .5, 70, "CSV")
                    ui.controls()
                    self.assertTrue(ui.save.isEnabled())
                    # Nothing brings the camera back except pressing Start.
                    self.lib.fake_event(READY, 0)
                    ui.tick()
                    ui.state_changed(Qt.ApplicationActive)
                    ui.find()
                    self.app.processEvents()
                    self.assertEqual((ui.proc, len(_SyntheticProcess.instances)), (None, 1))
                    self.assertFalse(self.lib.fake_running())
                    restarted = self.clock.time()
                    ui.toggle()
                    shown = self.play(ui, model, *synthetic_frames(90))
                    self.assertFalse(any(bpm for _, bpm, _ in shown[:-1]))
                    self.assertEqual(shown[-1], ("accepted", 90, windows))
                    self.assertGreater(ui.session.windows[-1].start, restarted)

    def test_a_window_closed_during_a_capture_ignores_what_still_arrives(self):
        """The worker goes on for a moment, until it sees that its input was closed."""
        frames = list(islice(synthetic_frames(72), 60))
        with tempfile.TemporaryDirectory() as folder:
            for model in write_synthetic_model_pair(folder):
                with self.subTest(model.suffix):
                    _SyntheticProcess.instances.clear()
                    ui = Dashboard()
                    ui.show()
                    ui.find()
                    ui.toggle()
                    worker = ui.proc
                    close = lambda: (ui.close(), self.clock.step(1/30), self.frame(frames[30]))
                    shown = self.play(ui, model, *frames[:30], close, *frames[31:])
                    self.assertEqual(shown[29], ("collecting", None, 0))
                    self.assertEqual((len(shown), set(shown[30:])), (60, {("Camera off", None, 0)}))
                    self.assertTrue(worker.closed)
                    self.assertEqual((ui.proc, ui.image, len(_SyntheticProcess.instances)), (None, None, 1))
                    self.assertFalse(self.lib.fake_running())


if __name__ == "__main__":
    unittest.main()
