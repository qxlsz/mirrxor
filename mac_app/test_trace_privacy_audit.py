"""Privacy, consent and provenance audit of the Mac comparison trace. Synthetic input only.

The criteria, A1 to D4, are in "Trace privacy audit" in docs/mac-camera-preflight.md. They were
committed before any of this ran. A test marked @finding says what must hold but does not yet, and
unittest counts it as an expected failure. A fix deletes the marker and leaves the test as it is.

Run python -m unittest mac_app.test_trace_privacy_audit under offline.sb, like the other suites.
Then run the class OwnSandbox once outside it, because a sandbox cannot start a stricter one.
"""
import ast
from contextlib import contextmanager
import ctypes
from functools import wraps
import gc
import getpass
import io
from itertools import chain, cycle, islice, repeat
import json
import math
import os
from pathlib import Path
import pwd
import random
import resource
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import weakref

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog,
                               QPlainTextEdit, QPushButton, QWidget)

# Import the decoder only where it is used. The dashboard process never loads it, and B6 watches that process.
from calibration.personal import PersonalCalibration
from . import app as app_mod, charts, native, profile_ui
from .comparison import CAMERAS, snapshot
from .session import TYPED, Session, utc

ROOT = Path(__file__).resolve().parents[1]
REAL_PANEL = QFileDialog.getSaveFileName
MARK = "Marker7f3a"  # Planted in every input that could carry a name.
LAN = "10.77.66.55"
PLANTED = dict(uid=MARK, path=MARK, host=MARK, user=MARK, audio=MARK, frame=MARK,
               rois=[[4201, 4202, 4203, 4204]], trace=[4301.5, 4302.5], scores=[4401.25], bpm_axis=[4501])
SIGNAL = [round(math.sin(i/3), 4) for i in range(200)]

# What the README and the opt-in text promise, written out here instead of imported from the code under test.
# A fix for D3 or D4 adds fields to the file, and has to add them here on purpose.
KEYS = {"schema_version", "decoder", "purpose", "camera_category", "max_lag_s", "windows"}
ROW = {"start_s", "end_s", "status", "reasons", "quality", "camera_bpm", "watch"}
WATCH = {"bpm", "source", "observed_s", "end_minus_observed_s", "age_at_receipt_s", "provisional", "uncertainty"}
REASONS = set("short low_fps face gap color_jump flat outside_band stale_chroma edge temporal_noise "
              "spatial_correlation unstable pos_disagreement weak_consensus weak_peak competing_peak".split())
DOUBT = {"relay": "unknown Watch clock offset and measurement interval",
         "csv": "unknown Watch clock offset and measurement interval", "typed": "typing time, possible repeat"}
WORDS = {"Pulse v0.4", "local only", "research handback", "Mac webcam", "iPhone Continuity Camera",
         "Other / unknown", "accepted", "withheld", "other", *REASONS, *DOUBT, *DOUBT.values()}


def finding(name, reason):
    """Mark a test that a known defect breaks, for the stated reason and no other.

    unittest takes any exception as the expected failure, so a typo would pass for proof. Another
    reason therefore returns normally here, which unittest reports as an unexpected success."""
    def mark(test):
        @wraps(test)
        def run(self):
            try:
                test(self)
            except Exception as error:
                if isinstance(error, AssertionError) and reason in str(error):
                    raise
                traceback.print_exc()
        run.finding = name
        return unittest.expectedFailure(run)
    return mark


def settle():
    """Let Qt delete what has been released."""
    for _ in range(3):
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        QApplication.processEvents()


def press(parent, text):
    button, = [b for b in parent.findChildren(QPushButton) if b.text() == text]
    button.click()


def save_button(dialog):
    button, = [b for b in dialog.findChildren(QPushButton) if b.text().startswith("Save")]
    return button


class Signal(list):
    connect = list.append

    def emit(self):
        for slot in self:
            slot()


class Worker:
    """Stands in for the capture process. What `feed` gets is its standard output."""

    def __init__(self, *_):
        self.readyReadStandardOutput, self.finished, self.errorOccurred = Signal(), Signal(), Signal()
        self.asked, self.output = b"", b""

    start = closeWriteChannel = kill = deleteLater = lambda self, *_: None

    def write(self, data):
        self.asked += data

    def feed(self, data):
        self.output += data
        self.readyReadStandardOutput.emit()

    def canReadLine(self):
        return b"\n" in self.output

    def readLine(self):
        return self.read(self.output.index(b"\n") + 1)

    def bytesAvailable(self):
        return len(self.output)

    def read(self, size):
        data, self.output = self.output[:size], self.output[size:]
        return data

    def waitForFinished(self, _):
        return True


class Mac:
    """The real dashboard and its dialogs. The worker process, camera list, Watch link and clocks are stand-ins."""

    def __init__(self, wall=1.8e9, up=5000.):
        self.wall, self.up = wall, up

    def __enter__(self):
        clock = SimpleNamespace(time=lambda: self.wall, monotonic=lambda: self.up)
        self.panel = Mock(return_value=("", ""))  # The save panel. Cancelled unless a test chooses a file.
        self.patches = [patch.object(*p) for p in (
            (QFileDialog, "getSaveFileName", self.panel),
            (native, "bridge", Mock(side_effect=AssertionError("no camera here"))),
            (native, "discover", lambda: [(f"{MARK}-id", f"{MARK} camera")]),
            (native, "auth_status", lambda: native.AUTH_AUTHORIZED),
            (app_mod, "QProcess", Worker), (app_mod, "time", clock), (charts, "time", clock))]
        for p in self.patches:
            p.start()
        self.ui = app_mod.Dashboard()
        self.ui.timer.stop()  # Tests call tick themselves.
        self.ui.show()
        return self

    def __exit__(self, *_):
        self.ui.close()
        for p in reversed(self.patches):
            p.stop()
        settle()

    def wait(self, seconds):
        self.wall += seconds
        self.up += seconds

    def sleep(self, seconds):
        """The Mac sleeps, or its clock is set. Uptime stands still."""
        self.wall += seconds

    def start(self):
        """Press Start. Return what the worker was asked to do."""
        self.ui.find()
        self.ui.toggle()
        self.number, self.window = 0, (None, None)
        return json.loads(self.ui.proc.asked)

    def send(self, status, bpm=None, *, done=False, **extra):
        """One message from the worker, half a second after the last. `done` finishes a 20-second window.
        Like the decoder, later messages repeat that window until time is lost."""
        self.wait(.5)
        self.number += done
        if done:
            self.window = self.up-20, self.up
        elif status not in ("accepted", *REASONS) or status == "face":
            self.window = None, None
        result = dict(status=status, bpm=bpm, reading_id=self.number, progress=1., quality=.25, green_ac=SIGNAL,
                      window_start=self.window[0], window_end=self.window[1], **(PLANTED | extra))
        if self.ui.proc:
            self.ui.proc.feed(json.dumps(dict(time=self.up, w=2, h=2, result=result)).encode() + b"\n" + bytes(12))
            self.ui.tick()

    def record(self, seconds, status="accepted", bpm=72.):
        """Finish one window each second."""
        for _ in range(seconds):
            for done in (True, False):
                self.send(status, bpm if status == "accepted" else None, done=done)

    def lose(self, seconds, status):
        """Frames arrive, but no window can be finished."""
        for _ in range(2*seconds):
            self.send(status)

    def link(self):
        """A connected Watch relay. The real one is tested in test_receiver."""
        relay = SimpleNamespace(status="connected", host=LAN, token=MARK, samples=[], close=lambda: None)
        relay.poll = lambda: [relay.samples.pop() for _ in list(relay.samples)]
        self.ui.receiver = relay
        return relay

    def type_bpm(self, text):
        QTest.keyClicks(self.ui.entry, text)
        QTest.keyClick(self.ui.entry, Qt.Key_Return)

    def import_csv(self, path, *rows):
        path.parent.mkdir(exist_ok=True)
        path.write_text("timestamp_utc,bpm\n" + "".join(f"{utc(t)},{bpm}\n" for t, bpm in rows))
        with patch.object(QFileDialog, "getOpenFileName", lambda *_: (str(path), "")):
            self.ui.load.click()
        path.unlink()

    def trace(self, act):
        """Press the Trace button and run `act` on the real dialog. Return whether there was one."""
        seen, errors = [], []

        def look():
            dialog = QApplication.activeModalWidget()
            if dialog is None:
                return
            if seen:
                errors.append(AssertionError("another dialog opened"))
                dialog.reject()
                return
            seen.append(True)
            try:
                act(dialog)
            except Exception as error:
                errors.append(error)
            finally:
                if dialog.isVisible():
                    dialog.reject()  # Nobody is here to close it.

        timer = QTimer(interval=0)
        timer.timeout.connect(look)
        timer.start()
        self.ui.trace.click()
        timer.stop()
        if errors:
            raise errors[0]
        return bool(seen)

    def opt_in(self, signal=True):
        def choose(dialog):
            dialog.findChild(QComboBox).setCurrentIndex(0)
            dialog.findChild(QCheckBox).setChecked(signal)
            press(dialog, "Collect locally this session")

        self.trace(choose)

    def recorded(self, seconds=2, **options):
        """Opt in, record and stop."""
        self.opt_in(**options)
        self.start()
        self.record(seconds)
        self.ui.stop()
        return self

    def export(self, path, act=lambda dialog: None, during=lambda: None):
        """Preview, `act`, press Save and choose `path`. `during` runs while the save panel is open.
        Return the text that was on screen."""
        shown = []

        def review(dialog):
            act(dialog)
            shown.append(dialog.findChild(QPlainTextEdit).toPlainText())
            save_button(dialog).click()

        def panel(*_):
            during()
            return str(path), ""

        self.panel.side_effect = panel
        self.trace(review)
        self.panel.side_effect = None
        return shown[0] if shown else None


def research(dialog):
    dialog.findChild(QCheckBox).setChecked(True)


def withdrawals(ui, folder):
    """Every way to end a session, as the person or macOS would do it."""
    state = QApplication.instance().applicationStateChanged.emit

    def minimize():  # Only the change of state. Offscreen Qt sends a hide event too, which could mask a fault.
        with patch.object(ui, "isMinimized", lambda: True):
            ui.changeEvent(QEvent(QEvent.WindowStateChange))

    return {"Reset": lambda: press(ui, "Reset"), "hide": ui.hide, "minimize": minimize, "close": ui.close,
            "Erase": lambda: profile_ui.erase_profile(ui, PersonalCalibration(folder, "synthetic")),
            "failed Erase": lambda: profile_ui.erase_profile(ui, Mock(**{"erase.side_effect": OSError})),
            "app hidden": lambda: state(Qt.ApplicationHidden), "suspension": lambda: state(Qt.ApplicationSuspended)}


STAGES = "opt-in", "preview", "save panel"


def interrupt(mac, stage, withdraw, path):
    """`withdraw` while the dialog of that stage is open. Return whether the app put the dialog away itself."""
    closed = []

    def act(dialog=None):
        withdraw()
        closed.append(not (dialog and dialog.isVisible()))

    if stage == "opt-in":
        mac.trace(act)
    else:
        mac.recorded()
        if stage == "preview":
            mac.trace(act)
        else:
            mac.export(path, research, during=act)
    return closed == [True]


def synthetic_frames(rate):
    from macpulse.verify import synthetic_frames
    return synthetic_frames(rate)


def synthetic_model(folder):
    """A model file with made-up weights, written on first use."""
    from macpulse.fixtures import write_synthetic_model_pair
    models = folder/"models"
    if not models.exists():
        models.mkdir()
        write_synthetic_model_pair(models)
    return next(models.glob("*.safetensors"))


def sandboxed():
    return bool(ctypes.CDLL(None).sandbox_check(os.getpid(), None, 0))


def parts(value):
    """Every key and every leaf value in parsed JSON."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield "key", key
            yield from parts(item)
    elif isinstance(value, list):
        for item in value:
            yield from parts(item)
    else:
        yield type(value).__name__, value


@contextmanager
def room_for(size):
    """The kernel stops any file at `size` bytes. Really full disks were tried by hand. See C3 in the record."""
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (size, hard))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))


def files(folder):
    """Every entry below `folder`, with what a careless save would change."""
    found = {}
    for path in sorted(folder.rglob("*")):
        s = path.lstat()
        content = (os.readlink(path) if path.is_symlink() else path.read_bytes() if path.is_file() else None)
        found[str(path.relative_to(folder))] = (s.st_mode, s.st_ino, s.st_mtime_ns, content)
    return found


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.folder = self.base/"copies"  # Only exported copies may appear here.
        self.folder.mkdir()

    def child(self, job, *args, rules=None, **parameters):
        """Run a function of this module in a fresh Python with an empty home and temporary folder."""
        for name in ("home", "tmp"):
            (self.base/name).mkdir(exist_ok=True)
        env = dict(PATH="/usr/bin:/bin", HOME=str(self.base/"home"), CFFIXED_USER_HOME=str(self.base/"home"),
                   TMPDIR=str(self.base/"tmp"), QT_QPA_PLATFORM="offscreen")
        box = [] if rules is None else ["sandbox-exec", *chain.from_iterable(
            ("-D", f"{name}={value}") for name, value in parameters.items()), "-p", rules]
        code = f"from mac_app import test_trace_privacy_audit as audit; audit.{job}(*{args!r})"
        return subprocess.run([*box, sys.executable, "-B", "-c", code], cwd=ROOT, env=env, capture_output=True,
                              text=True, timeout=60)


class Contents(Audit):
    """A. What gets into the file."""

    def test_a1_only_known_keys_and_words_whatever_the_inputs_say(self):
        with Mac() as mac:
            mac.opt_in()
            mac.start()
            relay = mac.link()
            mac.record(2)
            relay.samples.append((mac.wall-.75, 71.))
            mac.record(1, f"{MARK}+weak_peak")
            mac.type_bpm("70")
            mac.record(3)
            mac.ui.stop()
            mac.import_csv(self.folder/f"{MARK} folder"/f"{MARK}.csv", (mac.wall-.75, 73.))
            shutil.rmtree(self.folder/f"{MARK} folder")
            sources = set()
            for name, act in (("local", lambda dialog: None), ("research", research)):
                mac.export(self.folder/name, act)
                text = (self.folder/name).read_text()
                data = json.loads(text)
                self.assertEqual({value for kind, value in parts(data) if kind == "key"},
                                 KEYS | ROW | WATCH | {"green_ac_10hz"})
                self.assertLessEqual({value for kind, value in parts(data) if kind == "str"}, WORDS)
                for private in (MARK, LAN, getpass.getuser(), str(Path.home()), socket.gethostname(), str(ROOT),
                                str(self.base)):
                    self.assertNotIn(private, text)
                sources |= {row["watch"]["source"] for row in data["windows"] if row["watch"]}
        self.assertEqual(sources, {"relay", "typed", "csv"})  # Every source was there to leak something.

    def test_a2_only_documented_numbers_and_the_signal_only_if_ticked(self):
        planted = {float(n) for kind, n in parts(list(PLANTED.values())) if kind != "str"}
        for signal in (False, True):
            with self.subTest(signal=signal), Mac() as mac:
                mac.opt_in(signal)
                self.assertIs(mac.start()["include_signal"], signal)
                mac.record(2)  # The stand-in sends the signal either way.
                mac.record(1, "weak_peak")
                mac.ui.stop()
                data = json.loads(mac.export(self.folder/f"{signal}.json"))
                self.assertEqual(set(data), KEYS)
                for row in data["windows"]:
                    self.assertEqual(set(row), ROW | ({"green_ac_10hz"} if signal else set()))
                    self.assertEqual(row.get("green_ac_10hz", SIGNAL), SIGNAL)
                numbers = {float(n) for kind, n in parts(data) if kind in ("int", "float")}
                self.assertFalse(numbers & planted)

    def test_a2_the_real_worker_sends_the_signal_only_when_asked(self):
        for signal in (False, True):
            with self.subTest(signal=signal), Mac() as mac:
                mac.opt_in(signal)
                sent = film(mac, self.base, synthetic_frames(72))
                mac.ui.stop()
                self.assertEqual({"green_ac" in result for result in sent if result["window_end"]}, {signal})
                row, = json.loads(mac.export(self.folder/f"{signal}.json"))["windows"]
                self.assertEqual(row["camera_bpm"], 72)
                if signal:
                    trace, kept = sent[-1]["trace"], row["green_ac_10hz"]
                    self.assertEqual((len(trace), len(kept)), (600, 200))
                    self.assertFalse(set(trace) & set(kept))
                    self.assertAlmostEqual(sum(kept)/200, 0, places=3)

    def test_a3_another_date_and_uptime_give_the_same_bytes(self):
        copies = []
        for wall, up in ((1.8e9, 5000.), (1.9e9 + 86400*200 + 12345, 77.)):
            with Mac(wall, up) as mac:
                mac.opt_in()
                mac.start()
                relay = mac.link()
                mac.record(3)
                relay.samples.append((mac.wall-1.25, 71.))
                mac.type_bpm("70")
                mac.record(2, "weak_peak")
                mac.record(2)
                mac.ui.stop()
                mac.wait(90)
                mac.import_csv(self.base/"watch.csv", (mac.wall-90.75, 73.))
                mac.start()
                mac.record(2)
                mac.ui.stop()
                path = self.folder/str(wall)
                mac.export(path, research)
                copies.append(path.read_bytes())
        self.assertEqual(*copies)
        self.assertIn(b'"source": "csv"', copies[0])


class Consent(Audit):
    """B. What the person agreed to."""

    def assertOff(self, mac):
        self.assertFalse(mac.ui.session.camera_category or mac.ui.session.include_signal or mac.ui.session.windows)
        self.assertIsNone(mac.ui.trace_dialog)

    def test_b1_off_at_launch_and_after_every_way_to_end_a_session(self):
        for name in ("launch", *withdrawals(Mock(), self.base)):
            with self.subTest(name), Mac() as mac:
                if name != "launch":
                    mac.recorded()
                    withdrawals(mac.ui, self.base)[name]()
                self.assertOff(mac)
                offered = []
                mac.trace(lambda dialog: offered.append(dialog.findChild(QPlainTextEdit) is None))
                self.assertEqual(offered, [] if name == "close" else [True])  # The opt-in, not a preview.
                self.assertOff(mac)
                if name != "close":
                    self.assertIs(mac.start()["include_signal"], False)
                    mac.record(2)
                    mac.ui.stop()
                    self.assertFalse(mac.ui.trace.isEnabled())
                    self.assertFalse(any(w.signal or w.status or w.quality for w in mac.ui.session.windows))
                    with self.assertRaises(ValueError):
                        snapshot(mac.ui.session, research=True)

    def test_b2_sleep_during_capture_ends_the_opt_in(self):
        with Mac() as mac:
            mac.opt_in()
            mac.start()
            mac.record(2)
            mac.sleep(8*3600)
            mac.ui.tick()
            self.assertIsNone(mac.ui.proc)
            self.assertEqual(len(json.loads(mac.export(self.folder/"before.json"))["windows"]), 2)
            self.assertIs(mac.start()["include_signal"], False)
            self.assertOff(mac)

    @finding("B2", "the opt-in from before the sleep is still on")
    def test_b2_sleep_while_paused_ends_the_opt_in(self):
        with Mac() as mac:
            mac.recorded(2)
            mac.sleep(8*3600)
            mac.ui.tick()
            asked = mac.start()
            mac.record(2)
            mac.ui.stop()
            self.assertEqual((asked["include_signal"], mac.ui.session.camera_category), (False, None),
                             "the opt-in from before the sleep is still on")

    @finding("B2", "readings on the screen are missing from the file")
    def test_b2_a_clock_set_back_while_paused_loses_nothing_silently(self):
        """Not predicted. Windows that seem older than the last one are dropped without a word."""
        with Mac() as mac:
            mac.recorded(2)
            mac.sleep(-3600)
            mac.start()
            mac.record(60)
            self.assertEqual((mac.ui.result["bpm"], mac.ui.status_headline()), (72, "accepted"))  # On screen.
            mac.ui.stop()
            if mac.ui.session.camera_category:  # A new session with Trace off would be fine too.
                rows = json.loads(mac.export(self.folder/"after.json"))["windows"]
                self.assertEqual(len(rows), 62, "readings on the screen are missing from the file")

    @finding("B3", "Trace was announced but not collected")
    def test_b3_an_announced_opt_in_is_collected(self):
        with Mac() as mac:
            mac.start()
            mac.lose(5, "collecting")
            mac.sleep(3600)  # Asleep before the first window was finished.
            mac.ui.tick()
            self.assertIsNone(mac.ui.proc)
            mac.opt_in()
            self.assertIn("Trace on for this session", mac.ui.note)
            asked = mac.start()
            self.assertTrue(asked["include_signal"], "Trace was announced but not collected")

    def test_b4_a_research_copy_needs_a_tick_every_time_and_is_what_was_shown(self):
        def undo(dialog):
            research(dialog)
            self.assertEqual(save_button(dialog).text(), "Save research copy locally")
            dialog.findChild(QCheckBox).setChecked(False)
            self.assertEqual(save_button(dialog).text(), "Save local copy")

        def untouched(dialog):
            self.assertFalse(dialog.findChild(QCheckBox).isChecked())

        with Mac() as mac:
            mac.recorded(3)
            for i, (act, purpose) in enumerate([(untouched, "local only"), (research, "research handback"),
                                                (untouched, "local only"), (undo, "local only"),
                                                (research, "research handback"), (untouched, "local only")]):
                path = self.folder/f"{i}.json"
                shown = mac.export(path, act)
                self.assertEqual(path.read_text(), shown)
                self.assertEqual(shown, snapshot(mac.ui.session, research=purpose != "local only"))
                self.assertEqual(json.loads(shown)["purpose"], purpose)

    def test_b4_only_the_buttons_agree(self):
        """Return, Enter, Escape and the close button never opt in and never save, wherever the focus is."""
        def keys(dialog):
            for widget in (dialog, *dialog.findChildren(QWidget)):
                if widget is dialog or widget.focusPolicy() != Qt.NoFocus:
                    widget.setFocus()
                    for key in (Qt.Key_Return, Qt.Key_Enter):
                        QTest.keyClick(widget, key)
            self.assertTrue(dialog.isVisible())
            self.assertFalse(dialog.findChild(QCheckBox).isChecked())
            tried.append(dialog)

        def escape(dialog):
            QTest.keyClick(dialog, Qt.Key_Escape)
            self.assertFalse(dialog.isVisible())
            tried.append(dialog)

        def closed(dialog):
            dialog.close()
            tried.append(dialog)

        tried = []
        with Mac() as mac:
            for act in (keys, escape, closed):
                mac.trace(act)
                self.assertOff(mac)
            mac.recorded()
            for act in (keys, escape, closed):
                mac.trace(act)
                self.assertEqual(len(mac.ui.session.windows), 2)
            mac.panel.assert_not_called()
        self.assertEqual(len(tried), 6)

    def test_b5_withdrawing_while_a_dialog_is_open_writes_nothing(self):
        for name in withdrawals(Mock(), self.base):
            for stage in STAGES:
                with self.subTest(name, during=stage), Mac() as mac:
                    withdraw = withdrawals(mac.ui, self.base)[name]
                    self.assertTrue(interrupt(mac, stage, withdraw, self.folder/"trace.json"))
                    self.assertOff(mac)
                    self.assertEqual(files(self.folder), {})

    @finding("B5", "a file was written after Reset")
    def test_b5_pairs_utc_writes_nothing_after_reset(self):
        """Next to Trace, not part of it. The file has a header and no measurements."""
        with Mac() as mac:
            mac.start()
            relay = mac.link()
            mac.record(2)
            relay.samples.append((mac.wall-.75, 71.))
            mac.record(1)
            mac.ui.stop()
            self.assertEqual(len(mac.ui.session.pairs), 1)

            def panel(*_):
                press(mac.ui, "Reset")
                return str(self.folder/"pairs.csv"), ""

            mac.panel.side_effect = panel
            mac.ui.save.click()
            self.assertEqual(files(self.folder), {}, "a file was written after Reset")

    def test_b6_opt_in_to_save_opens_only_the_chosen_files(self):
        """What Python was asked to open, start or connect to, also when the person withdraws halfway.
        OwnSandbox asks the kernel."""
        done = self.child("whole_flow", str(self.folder))
        self.assertEqual(done.returncode, 0, done.stderr)
        report = json.loads(done.stdout)
        # Python reports a file twice when `open` is given its own opener.
        self.assertEqual({tuple(step) for step in report["touched"]},
                         {("open", str(self.folder/name)) for name in ("local.json", "research.json")})
        self.assertEqual(set(files(self.folder)), {"local.json", "research.json"})
        self.assertEqual((files(self.base/"home"), files(self.base/"tmp")), ({}, {}))
        self.assertEqual(report["network modules"], [])
        for breach in ("connect", "launch", "write"):  # The recorder does see these.
            self.assertTrue(json.loads(self.child("whole_flow", str(self.folder), breach).stdout)["touched"], breach)

    def test_b7_the_session_and_preview_are_released_at_once(self):
        for name in withdrawals(Mock(), self.base):
            with self.subTest(name), Mac() as mac:
                mac.recorded(3)
                held, gone = [weakref.ref(mac.ui.session), weakref.ref(mac.ui.session.windows[0])], []

                def act(dialog):
                    text = dialog.findChild(QPlainTextEdit)
                    held.extend(map(weakref.ref, (dialog, text)))
                    text.document().destroyed.connect(lambda: gone.append("text"))
                    withdrawals(mac.ui, self.base)[name]()

                gc.collect()
                gc.disable()  # Nothing may have to wait for the garbage collector.
                try:
                    mac.trace(act)
                    settle()
                    self.assertEqual([ref() is None for ref in held], [True]*4)
                    self.assertEqual(gone, ["text"])
                finally:
                    gc.enable()

    def test_b8_a_long_trace_can_be_reviewed(self):
        """The criterion is an hour with signal, five seconds each to open and to react. Opening grew in
        proportion up to an hour when measured by itself, so a quarter hour gets a quarter of the time."""
        with Mac() as mac:
            mac.opt_in()
            for i in range(900):
                mac.ui.session.append(dict(window_start=i, window_end=i+20, status="accepted", bpm=72, quality=.2,
                                           green_ac=SIGNAL), mac.wall)
            mac.ui.controls()
            spent = []

            def act(dialog):
                spent.append(time.process_time()-began)
                self.assertGreater(dialog.findChild(QPlainTextEdit).blockCount(), 180_000)
                again = time.process_time()
                research(dialog)
                QApplication.processEvents()
                spent.append(time.process_time()-again)

            began = time.process_time()
            mac.trace(act)
            self.assertLess(max(spent), 1.25)


class OnDisk(Audit):
    """C. The file and the folder it lands in."""

    def test_c1_existing_names_are_refused_and_left_alone(self):
        outside, sub = self.base/"outside.json", self.folder/"sub"
        cases = {"a link to a file": lambda p: p.symlink_to(outside),
                 "a link to nothing": lambda p: p.symlink_to("nowhere"),
                 "a link to a folder": lambda p: p.symlink_to(sub), "a file": lambda p: p.write_text("keep"),
                 "a hard link": lambda p: os.link(outside, p), "a pipe": os.mkfifo, "a folder": lambda p: p.mkdir(),
                 "another case": lambda p: p.with_name(p.name.upper()).write_text("keep")}
        (self.base/"probe").touch()
        if not (self.base/"PROBE").exists():
            del cases["another case"]  # A case-sensitive disk keeps both.
        outside.write_text("keep")
        sub.mkdir()
        with Mac() as mac:
            mac.recorded()
            for i, (name, make) in enumerate(cases.items()):
                with self.subTest(name):
                    path = self.folder/f"trace{i}.json"
                    make(path)
                    if name == "a pipe":  # With a reader, a careless save fails this test instead of waiting for one.
                        self.addCleanup(os.close, os.open(path, os.O_RDONLY | os.O_NONBLOCK))
                    before = files(self.base)
                    self.assertTrue(mac.export(path, research))
                    self.assertEqual(files(self.base), before)
                    self.assertIn("Save failed", mac.ui.note)

    def test_c2_only_the_owner_can_read_it_whatever_the_umask(self):
        with Mac() as mac:
            mac.recorded()
            for mask in (0, 0o022, 0o077):
                old = os.umask(mask)
                try:
                    mac.export(self.folder/f"{mask}.json", research)
                finally:
                    os.umask(old)
                self.assertEqual((self.folder/f"{mask}.json").stat().st_mode & 0o777, 0o600)

    @finding("C2", "the folder let every account read the file")
    def test_c2_a_folder_that_passes_on_its_access_list(self):
        """macOS copies such entries to new files and checks them before the mode."""
        rule = subprocess.run(["/bin/chmod", "+a", "everyone allow read,file_inherit", str(self.folder)])
        self.assertEqual(rule.returncode, 0)
        path = self.folder/"trace.json"
        with Mac() as mac:
            mac.recorded()
            mac.export(path)
        listed = subprocess.run(["/bin/ls", "-le", str(path)], capture_output=True, text=True).stdout
        self.assertTrue(listed.startswith("-rw-------"), listed)
        self.assertNotIn("everyone", listed, "the folder let every account read the file")

    def test_c3_a_refused_save_leaves_nothing_and_says_so(self):
        locked, file = self.folder/"locked", self.folder/"file"
        locked.mkdir(mode=0o500)
        file.touch()
        with Mac() as mac:
            mac.recorded()
            before = files(self.folder)
            for path in (self.folder/"missing"/"t.json", locked/"t.json", file/"t.json", self.folder/("n"*300)):
                with self.subTest(path.name[:9], folder=path.parent.name):
                    self.assertTrue(mac.export(path))
                    self.assertIn("Save failed", mac.ui.note)
                    self.assertEqual(files(self.folder), before)
            self.assertEqual(len(mac.ui.session.windows), 2)  # Still there to try again.

    @finding("C3", "a file is still there and blocks its name")
    def test_c3_a_save_without_room_leaves_nothing(self):
        """With no room at all, an empty file stays, as on a really full disk. With some room, the write is cut
        short. No full disk did that to a trace. It stands for a drive that goes away, which was not tried."""
        path, left = self.folder/"trace.json", []
        with Mac() as mac:
            mac.recorded(3)
            for room in (0, 4096):
                with room_for(room):
                    text = mac.export(path)
                self.assertIn("Save failed", mac.ui.note)
                self.assertGreater(len(text), 4096)
                size = path.stat().st_size if path.exists() else None
                mac.export(path)  # Now there is room, so the same name has to work.
                if path.read_text() != text:
                    left.append(f"{size} bytes")
                path.unlink()
        self.assertEqual(left, [], "a file is still there and blocks its name")

    @finding("C3", "rows with absolute dates are still on disk")
    def test_c3_pairs_utc_that_runs_out_of_space_leaves_nothing(self):
        """Next to Trace, not part of it. It writes in pieces, so a really full disk also kept the first ones."""
        path = self.folder/"pairs.csv"
        with Mac() as mac:
            mac.start()
            relay = mac.link()
            for _ in range(5):
                mac.record(1)
                relay.samples.append((mac.wall-.75, 71.))
            mac.record(1)
            mac.ui.stop()
            mac.panel.return_value = str(path), ""
            with room_for(512):
                mac.ui.save.click()
            self.assertIn("Choose a new writable filename", mac.ui.note)
            left = [p.read_text() for p in self.folder.iterdir()]
            self.assertFalse(left and "T08:00" not in left[0])
            self.assertEqual(len(left), 0, "rows with absolute dates are still on disk")

    @finding("C4", "it starts in the public repository, and Git would take the file")
    def test_c4_the_save_dialog_starts_somewhere_private(self):
        done = self.child("suggested_place")
        self.assertEqual(done.returncode, 0, done.stderr)
        path = Path(json.loads(done.stdout))
        ignored = subprocess.run(["git", "check-ignore", "-q", str(path)], cwd=ROOT).returncode == 0
        self.assertTrue(ignored or not path.is_relative_to(ROOT),
                        "it starts in the public repository, and Git would take the file")


class Meaning(Audit):
    """D. What a reader can conclude from the file."""

    def rows_of(self, *steps):
        """The file for a session of (seconds, status) steps, as text. Only a finished window can be exported."""
        with Mac() as mac:
            mac.opt_in(signal=False)
            mac.start()
            for seconds, status in steps:
                if status in ("accepted", "weak_peak"):
                    mac.record(seconds, status)
                elif status == "asleep":
                    mac.sleep(seconds)
                    mac.ui.tick()
                    self.assertTrue(mac.ui._clock_discontinuity)
                else:
                    mac.lose(seconds, status)
            mac.ui.stop()
            path = self.folder/f"{len(files(self.folder))}.json"
            mac.export(path)
            return path.read_text()

    def test_d1_a_withheld_window_gives_its_reason_and_no_bpm(self):
        source = ast.parse((ROOT/"macpulse/features.py").read_text())
        functions = [f for f in source.body
                     if isinstance(f, ast.FunctionDef) and f.name in ("resample", "_decide", "decide")]
        named = {n.value for f in functions for n in ast.walk(f)
                 if isinstance(n, ast.Constant) and isinstance(n.value, str)} - {"bpm", "reflect", "valid"}
        self.assertEqual((len(functions), named), (3, REASONS))
        with Mac() as mac:
            mac.opt_in()
            mac.start()
            given = [f"low_fps+{r}" if r == "gap" else r for r in sorted(named)]  # A gap alone ends the capture.
            for status in given:
                mac.send(status, 72., done=True)  # Even if the worker sends a number with it.
            mac.record(1)
            mac.ui.stop()
            *withheld, accepted = json.loads(mac.export(self.folder/"trace.json"))["windows"]
        self.assertEqual([row["reasons"] for row in withheld], [status.split("+") for status in given])
        self.assertEqual({(row["status"], row["camera_bpm"]) for row in withheld}, {("withheld", None)})
        self.assertEqual((accepted["status"], accepted["camera_bpm"], accepted["reasons"]), ("accepted", 72, []))

    def test_d2_lost_time_is_in_no_window(self):
        """Real capture loop, replay guard and decoder: a loop, a still picture, then a second face."""
        first, second = list(synthetic_frames(72)), list(synthetic_frames(90))
        with Mac() as mac:
            mac.opt_in()
            began = mac.wall
            film(mac, self.base, chain(first, islice(cycle(first[-20:]), 90), second, repeat(second[-1], 60),
                                       synthetic_frames(80)))
            mac.ui.stop()
            began, lost = mac.wall, [(began+20, began+23), (began+43, began+45)]
            # Faces are looked for every eighth frame. The second one appears just after a window has finished.
            film(mac, self.base, chain(first, second[1:60]), faces=chain([1]*76, repeat(2)))
            self.assertIn("Multiple faces", mac.ui.note)
            lost.append((began+8*76/30, mac.wall+5))
            mac.wait(5)
            film(mac, self.base, synthetic_frames(90))
            mac.ui.stop()
            origin = mac.ui.session.windows[0].start
            rows = json.loads(mac.export(self.folder/"trace.json"))["windows"]
        self.assertEqual([row["camera_bpm"] for row in rows], [72, 90, 80, 72, 90])
        for row in rows:
            for start, end in lost:
                shared = min(row["end_s"]+origin, end) - max(row["start_s"]+origin, start)
                self.assertLessEqual(shared, .55)

    def test_d3_time_lost_between_windows_leaves_a_gap(self):
        rows = json.loads(self.rows_of((2, "accepted"), (10, "stale"), (20, "collecting"), (2, "accepted")))["windows"]
        self.assertEqual(len(rows), 4)
        self.assertGreater(rows[2]["start_s"] - rows[1]["end_s"], 10)

    @finding("D3", "five lost minutes leave no sign")
    def test_d3_time_lost_at_either_end_shows(self):
        good, lost = self.rows_of((2, "accepted")), (300, "face")
        hidden = [name for name, steps in {
            "before the first window": (lost, (2, "accepted")), "after the last": ((2, "accepted"), lost),
            "ended by sleep": ((2, "accepted"), (300, "asleep"))}.items() if self.rows_of(*steps) == good]
        self.assertEqual(hidden, [], "five lost minutes leave no sign")

    @finding("D3", "the file does not say why time was lost")
    def test_d3_the_cause_of_a_gap_shows(self):
        causes = ("stale", "frozen", "face", "motion")
        copies = {self.rows_of((2, "accepted"), (10, cause), (20, "collecting"), (2, "accepted")) for cause in causes}
        self.assertEqual(len(copies), len(causes), "the file does not say why time was lost")

    REJECTED = "future", "camera abstained", "no window", "two values"

    def deliveries(self, name=None):
        """One rejected Watch sample of each kind. Return the file."""
        with Mac() as mac:
            mac.opt_in(signal=False)
            mac.start()
            relay = mac.link()
            mac.record(2)
            mac.record(1, "weak_peak")
            now = mac.wall
            samples = {"future": (now+.75, 70.), "camera abstained": (now-.75, 70.), "no window": (now-60, 70.),
                       "two values": (now-1.75, 70.)}
            if name:
                relay.samples.append(samples[name])
            mac.record(2)
            mac.ui.stop()
            if name == "two values":
                mac.import_csv(self.base/"watch.csv", (now-1.75, 95.))
            path = self.folder/f"{name}.json"
            mac.export(path)
            return path.read_text()

    def test_d4_rejected_samples_are_never_pairs(self):
        for name in self.REJECTED:
            with self.subTest(name):
                rows = json.loads(self.deliveries(name))["windows"]
                self.assertEqual([row["watch"] for row in rows], [None]*5)

    @finding("D4", "a rejected sample looks like none")
    def test_d4_a_rejected_sample_leaves_a_sign(self):
        none = self.deliveries()
        hidden = [name for name in self.REJECTED if self.deliveries(name) == none]
        self.assertEqual(hidden, [], "a rejected sample looks like none")

    def test_d4_every_pair_is_provisional_and_was_really_sent(self):
        """Random deliveries, checked against the README's matching rules instead of the code's."""
        checked = 0
        for seed in range(400):
            rng, session, sent = random.Random(seed), Session(CAMERAS[0]), []
            accepted = [rng.random() < .8 for _ in range(rng.randint(3, 7))]
            for i, ok in enumerate(accepted):
                session.append(dict(window_start=i, window_end=i+20, bpm=72, quality=.2,
                                    status="accepted" if ok else "weak_peak"), 1.8e9)
            for _ in range(rng.randint(2, 9)):
                source, file = rng.choice([("Relay", ""), ("CSV", "CSV 1"), ("CSV", "CSV 2"), (TYPED, "")])
                sample = round(rng.uniform(18, 21+len(accepted)), 1), float(rng.randint(60, 90))
                session.pair(1.8e9+sample[0], sample[1], source, file, received=1.8e9+40)
                sent.append(({"Relay": "relay", "CSV": "csv", TYPED: "typed"}[source], *sample))
            for i, row in enumerate(json.loads(snapshot(session, research=True))["windows"]):
                pair = row["watch"]
                if pair is None:
                    continue
                checked += 1
                self.assertTrue(accepted[i])
                self.assertEqual(set(pair), WATCH)
                self.assertIn((pair["source"], round(pair["observed_s"], 1), pair["bpm"]), sent)
                self.assertTrue(0 < 20+i-pair["observed_s"] <= 1.6+1e-6)
                self.assertIs(pair["provisional"], True)
                self.assertEqual(pair["uncertainty"], DOUBT[pair["source"]])
                self.assertEqual(pair["age_at_receipt_s"] is None, pair["source"] == "typed")
        self.assertGreater(checked, 400)

    @finding("D4", "one of two conflicting values was exported")
    def test_d4_two_values_for_one_time_cancel_in_any_order(self):
        """Not predicted. Found by random search. The first value was skipped as a copy, so its
        conflict with the second went unseen. The README says that such values cancel."""
        session = Session(CAMERAS[0])
        for i in range(3):
            session.append(dict(window_start=i, window_end=i+20, bpm=72, quality=.2, status="accepted"), 1.8e9)
        self.assertEqual(session.pair(1.8e9+20.6, 70., "Relay"), "Paired")
        self.assertEqual(session.pair(1.8e9+19.7, 70., "CSV", "CSV 1"), "Repeats another source")
        session.pair(1.8e9+19.7, 95., "Relay")
        times = [row["watch"] and row["watch"]["observed_s"] for row in json.loads(snapshot(session))["windows"]]
        self.assertEqual(times, [None, 20.6, None], "one of two conflicting values was exported")


# The rules below end the process at the first forbidden step, including steps taken inside Qt.
KILL = """(version 1)
(allow default)
(deny device-camera device-microphone (with send-signal SIGKILL))
(deny network* (with send-signal SIGKILL))
(deny mach-lookup (global-name "com.apple.dnssd.service") (with send-signal SIGKILL))
(deny process-fork process-exec* (with send-signal SIGKILL))
(allow process-exec* (literal (param "PYTHON")) (literal (param "LINK")))
(deny file-write* (with send-signal SIGKILL))
(allow file-write* (literal (param "LOCAL")) (literal (param "RESEARCH")) (subpath "/dev"))
(deny user-preference-write)  ; Another process writes these, so the rule above cannot see them. C5 does.
"""
# A real save dialog stores settings when it closes. Keep them away from the account that runs this test.
KEEP_OUT = Path(__file__).with_name("offline.sb").read_text() + """
(deny user-preference-write)
(deny mach-lookup (global-name "com.apple.cfprefsd.daemon") (global-name "com.apple.cfprefsd.agent"))
(deny file-write* (subpath (param "ACCOUNT")))
"""


@unittest.skipUnless(sys.platform == "darwin", "needs macOS")
class OwnSandbox(Audit):
    """Checks that need stricter rules than offline.sb."""

    def setUp(self):
        if sandboxed():
            self.skipTest("already in a sandbox, which cannot start another")
        super().setUp()

    def test_b6_the_kernel_sees_no_other_write_launch_or_connection(self):
        rules = dict(rules=KILL, PYTHON=os.path.realpath(sys.executable), LINK=sys.executable,
                     LOCAL=self.folder/"local.json", RESEARCH=self.folder/"research.json")
        done = self.child("whole_flow", str(self.folder), **rules)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(set(files(self.folder)), {"local.json", "research.json"})
        for breach in ("connect", "launch", "write"):  # The rules do bite.
            self.assertEqual(self.child("whole_flow", str(self.folder), breach, **rules).returncode, -9, breach)

    def test_b6_the_real_worker_connects_to_nothing_and_leaves_nothing(self):
        """Two things are allowed besides the copy. Loading MLX asks whether the folder of the program is writable,
        which the rules count as a write, and Metal keeps a cache of compiled GPU programs."""
        synthetic_model(self.base)  # Beforehand, so that the worker has nothing to write.
        rules = KILL + """(allow file-write-data (literal (param "BESIDE")))
(allow file-write* (subpath (param "METAL")))"""
        done = self.child("worker_flow", str(self.folder), rules=rules, PYTHON=os.path.realpath(sys.executable),
                          LINK=sys.executable, LOCAL=self.folder/"local.json", RESEARCH="/dev/null",
                          BESIDE=Path(sys.executable).parent.resolve(),
                          METAL=Path(os.confstr(65538)).resolve()/"com.apple.metal")  # _CS_DARWIN_USER_CACHE_DIR
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [72, 200])
        self.assertEqual(set(files(self.folder)), {"local.json"})
        self.assertEqual((files(self.base/"home"), files(self.base/"tmp")), ({}, {}))

    @finding("C5", "Qt keeps the folder")
    def test_c5_nothing_remembers_where_the_copy_went(self):
        done = self.child("remembered_places", str(self.folder), rules=KEEP_OUT, PRIVATE=ROOT/".private",
                          ACCOUNT=pwd.getpwuid(os.getuid()).pw_dir)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(files(self.folder)), 1)
        kept = [name for name, value in json.loads(done.stdout).items() if str(self.folder) in value]
        self.assertEqual(kept, [], "Qt keeps the folder")


def film(mac, folder, frames, faces=repeat(1)):
    """Start, then run the real capture loop, replay guard and decoder over synthetic frames. Return its results."""
    from macpulse.decoder import PulseDecoder
    from macpulse.fixtures import load_synthetic_weights
    from macpulse.verify import FixedFace
    from . import capture

    model = synthetic_model(folder)
    asked, frames, faces, stop, sent = mac.start(), iter(frames), iter(faces), threading.Event(), []

    class Faces(FixedFace):
        def detectMultiScale(self, *args, **kwargs):
            return list(super().detectMultiScale())*next(faces)

    class Source:
        code = 1

        def read(self):
            frame = next(frames, None)
            if frame is None:
                stop.set()
            else:
                mac.wait(1/30)
            self.stamp = mac.up
            return frame is not None, frame

        def release(self):
            pass

    def decoder(path):
        made = PulseDecoder(path, weight_loader=load_synthetic_weights, include_signal=asked["include_signal"])
        made.detector = Faces()
        return made

    worker, send, pipe = mac.ui.proc, capture.send, io.BytesIO()
    pipe.flush = lambda: (worker.feed(pipe.getvalue()), pipe.seek(0), pipe.truncate())
    with patch.object(sys, "stdout", SimpleNamespace(buffer=pipe)), patch.object(
            capture, "send", lambda meta, pixels=b"": (sent.append(meta["result"]), send(meta, pixels))):
        capture.run(model, stop, Source, decoder, wall_clock=lambda: mac.wall, mono_clock=lambda: mac.up)
    return sent


def whole_flow(folder, breach=None):
    """Child: opt in, record with a Watch, save both copies and cancel. Then withdraw in every way at every
    stage, with a file chosen that must not appear. Report what was touched."""
    touched, folder = [], Path(folder)
    watched = {"os", "socket", "subprocess", "sqlite3", "shutil", "tempfile", "urllib", "http", "webbrowser"}

    def note(event, args):
        if event == "open":  # A number is a file that is open already.
            stray = isinstance(args[0], (str, bytes)) and (args[2] or 0) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)
        else:
            stray = event.split(".")[0] in watched and event not in ("os.listdir", "os.scandir")
        if stray and not (event == "os.remove" and "webcam-v04-" in str(args[0])):  # Erase removes the profile.
            touched.append([event, str(args[0]) if args else ""])

    if breach:
        sys.addaudithook(note)
        try:
            dict(connect=lambda: socket.create_connection(("127.0.0.1", 9), 1),
                 launch=lambda: subprocess.run(["/usr/bin/true"]),
                 write=lambda: (Path(os.environ["HOME"])/"stray").write_text("x"))[breach]()
        except OSError:
            pass  # Nothing listens on that port. Asking is the breach.
    else:
        app = QApplication([])
        with Mac() as mac:
            sys.addaudithook(note)
            mac.opt_in()
            mac.start()
            relay = mac.link()
            mac.record(2)
            relay.samples.append((mac.wall-.75, 71.))
            mac.record(2)
            mac.ui.grab()
            mac.ui.stop()
            mac.export(folder/"local.json")
            mac.export(folder/"research.json", research)
            mac.trace(lambda dialog: press(dialog, "Cancel"))
            mac.export("")  # Cancel in the save panel.
            press(mac.ui, "Reset")
        for name in withdrawals(Mock(), folder):
            for stage in STAGES:
                with Mac() as mac:
                    if not interrupt(mac, stage, withdrawals(mac.ui, folder)[name], folder/"unwanted.json"):
                        raise RuntimeError(f"{name} left the {stage} dialog open")
        app.processEvents()
    print(json.dumps({"touched": touched, "network modules": sorted(
        {"PySide6.QtNetwork", "urllib.request", "http.client", "requests", "mac_app.watch_relay"} & set(sys.modules))}))


def worker_flow(folder):
    """Child: one real window through the capture loop, replay guard and decoder, then a local copy."""
    app, folder = QApplication([]), Path(folder)
    with Mac() as mac:
        mac.opt_in()
        film(mac, folder.parent, synthetic_frames(72))
        mac.ui.stop()
        mac.export(folder/"local.json")
    app.processEvents()
    row, = json.loads((folder/"local.json").read_text())["windows"]
    print(json.dumps([row["camera_bpm"], len(row["green_ac_10hz"])]))


def in_real_save_dialog(act):
    """Child: record, then press Save in the preview and run `act` on the real save dialog."""
    app = QApplication([])
    with Mac() as mac, patch.object(QFileDialog, "getSaveFileName", REAL_PANEL):
        mac.recorded()

        def look():
            dialog = QApplication.activeModalWidget()
            if isinstance(dialog, QFileDialog):
                act(dialog)
            elif isinstance(dialog, QDialog):
                save_button(dialog).click()

        timer = QTimer(interval=5)
        timer.timeout.connect(look)
        timer.start()
        mac.ui.trace.click()
        timer.stop()
        press(mac.ui, "Reset")
    app.processEvents()


def suggested_place():
    """Child: what the real save dialog offers. Leave without closing it, so that Qt stores nothing."""
    def act(dialog):
        print(json.dumps(dialog.selectedFiles()[0]), flush=True)
        os._exit(0)

    in_real_save_dialog(act)


def remembered_places(folder):
    """Child: save through the real dialog, reset, close, and read Qt's own settings back."""
    def act(dialog):
        dialog.setDirectory(folder)
        dialog.accept()

    in_real_save_dialog(act)
    kept = QSettings(QSettings.UserScope, "QtProject")
    print(json.dumps({key: str(kept.value(key)) for key in kept.allKeys() if key.startswith("FileDialog/")}))


if __name__ == "__main__":
    unittest.main()
