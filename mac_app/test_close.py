"""Closing the dashboard must end everything it started and release it.

These checks give the same answer on any Mac, so the build runs them in the main unit suite.
Long-session, stall, and MLX timing checks live in test_soak.py and run in Build.command under offline.sb.
"""
import gc
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
import warnings
import weakref

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtCore import QCoreApplication, QEvent, QProcess, Qt
from PySide6.QtWidgets import QApplication

from calibration.personal import PersonalCalibration
from . import app as app_mod, native, profile_ui
from .app import Dashboard
from .session import Window
from .test_app import _SyntheticProcess


def child(*command):
    """A real child process in place of the one the app asks for."""
    class Child(QProcess):
        def start(self, *_):
            super().start(*command)
    return Child


WAITING = child(sys.executable, ["-I", "-c", "import sys; sys.stdin.read()"])  # Ends when its input closes.
DONE, MISSING = child(sys.executable, ["-I", "-c", "pass"]), child("/nonexistent/tool", [])


class Close(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        _SyntheticProcess.instances.clear()
        self.discover = Mock(return_value=[("cam-1", "Synthetic 1"), ("cam-2", "Synthetic 2")])
        for target, name, value in ((native, "discover", self.discover),
                                    (native, "auth_status", Mock(return_value=native.AUTH_AUTHORIZED)),
                                    (native, "bridge", Mock(side_effect=AssertionError("no camera bridge here"))),
                                    (app_mod, "QProcess", _SyntheticProcess)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_closed_dashboard_is_released(self):
        def started(ui):
            ui.find()
            ui.toggle()
            self.assertIsNotNone(ui.proc)

        def changed(ui):
            ui.find()
            ui.devices.setCurrentIndex(1)

        def reopened(ui):
            ui.close()
            ui.show()

        def opted_in(ui):
            profile_ui.exclude_from_backups(ui, Path("unused"))
            helper, = ui.findChildren(QProcess)
            helper.waitForFinished(10_000)

        cases = [("only opened", QProcess, lambda ui: None), ("camera changed", QProcess, changed),
                 ("closed, shown and closed again", QProcess, reopened),
                 ("during a capture", _SyntheticProcess, started), ("during a capture in a real process", WAITING, started),
                 ("after opting in", DONE, opted_in), ("after opting in without tmutil", MISSING, opted_in)]
        for name, process, use in cases:
            with (self.subTest(name), patch.object(app_mod, "QProcess", process),
                  patch.object(profile_ui, "QProcess", process), warnings.catch_warnings(record=True) as warned):
                warnings.simplefilter("always")
                closed = []
                for _ in range(3):
                    ui = Dashboard()
                    ui.show()
                    use(ui)
                    ui.close()
                    self.assertFalse(ui.timer.isActive() or ui.proc)
                    closed.append(weakref.ref(ui))
                    del ui
                _SyntheticProcess.instances.clear()
                for _ in range(3):
                    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
                    self.app.processEvents()
                    gc.collect()
                self.assertEqual([ref() for ref in closed], [None] * 3)
                self.assertEqual([str(w.message) for w in warned if w.category is RuntimeWarning], [])

    def test_callbacks_after_close_change_nothing(self):
        def reading(number):
            now = time.monotonic()
            result = dict(status="accepted", bpm=74, reading_id=number, window_start=now-20, window_end=now,
                          progress=1., trace=[1, 2], scores=[1], bpm_axis=[74], rois=[])
            return dict(time=now, w=1, h=1, result=result)

        def files():
            return [(f.name, f.read_bytes(), f.stat().st_mtime_ns) for f in Path(folder).iterdir()]

        with tempfile.TemporaryDirectory() as folder:
            ui = Dashboard()
            ui.show()
            ui.find()
            ui.profile = PersonalCalibration(folder, "synthetic", opted_in=True)
            ui.toggle()
            worker, receiver = ui.proc, Mock(status="connected", **{"poll.return_value": [(time.time(), 72.)]})
            ui.receiver = receiver
            worker.feed(json.dumps(reading(1)).encode() + b"\n" + bytes(3))
            self.assertEqual((ui.result["bpm"], len(ui.session.windows)), (74, 1))
            stored, looked = files(), self.discover.call_count
            ui.close()
            receiver.close.assert_called_once()
            self.assertTrue(worker.closed)

            worker.feed(json.dumps(reading(2)).encode() + b"\n" + bytes(3))
            for message in ({"permission": "pending"}, {"error": "Camera disconnected.", "clock_discontinuity": True}):
                worker.feed(json.dumps(message).encode() + b"\n")
            worker.errorOccurred.emit()
            worker.finished.emit()
            ui.accept(reading(3), bytes(3))
            ui.tick()
            ui.session.windows.append(Window(0, 20, 72))  # Reacting to being hidden would clear this.
            for state in (Qt.ApplicationActive, Qt.ApplicationInactive, Qt.ApplicationHidden, Qt.ApplicationSuspended):
                self.app.applicationStateChanged.emit(state)
            self.assertEqual(len(ui.session.windows), 1)
            ui.session.windows.clear()
            for button in (ui.refresh, ui.action):  # A click that was still waiting when the window closed.
                self.assertTrue(button.isEnabled())
                button.click()
            self.app.processEvents()

            self.assertEqual((ui.proc, ui.receiver, ui.profile, ui.image, ui.result), (None, None, None, None, {}))
            self.assertFalse(ui.session.windows or ui.pending or ui.timer.isActive())
            self.assertEqual((len(_SyntheticProcess.instances), self.discover.call_count), (1, looked))
            self.assertEqual(files(), stored)


if __name__ == "__main__":
    unittest.main()
