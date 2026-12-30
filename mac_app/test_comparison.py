"""Synthetic comparison tests. No camera, weights, network or participant input."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog,
                               QFileDialog, QPlainTextEdit)

from .comparison import CAMERAS, save_new, snapshot
from .session import Session, TYPED
from .test_pairing import Desk, START


def reading(i=0, status="accepted"):
    return dict(window_start=i, window_end=i+20, status=status, bpm=72,
                quality=.22, green_ac=[-1., 1.] * 100, trace=[101], rois=["secret"],
                uid="secret", token="secret", path="secret", audio="secret")


class Comparison(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_disallowed_and_optional_fields(self):
        session = Session()
        row = session.append(reading(), START)
        self.assertIsNone(row.quality)
        self.assertIsNone(row.signal)
        with self.assertRaises(ValueError):
            snapshot(session)
        session = Session(CAMERAS[0])
        row = session.append(reading(0, "secret"), START)
        self.assertIsNone(row.signal)
        data = json.loads(snapshot(session))
        self.assertNotIn("green_ac_10hz", data["windows"][0])
        self.assertEqual(data["windows"][0]["reasons"], ["other"])
        self.assertIsNone(data["windows"][0]["camera_bpm"])
        row.quality = float("nan")
        with self.assertRaises(ValueError):
            snapshot(session)

    def test_analyze_export(self):
        session = Session(CAMERAS[1], True)
        for i, status in enumerate(("accepted", "weak_peak", "accepted", "accepted", "accepted")):
            session.append(reading(i, status), START)
        session.pair(START+19.5, 70, "CSV", "secret", received=START+99)
        session.pair(START+20.5, 66, "CSV")
        session.pair(START+21.5, 76, "Relay", received=START+22)
        session.pair(START+22.5, 60, TYPED)
        preview = snapshot(session, research=True)
        with TemporaryDirectory() as folder:
            path = Path(folder, "test.json")
            save_new(path, preview)
            with self.assertRaises(FileExistsError):
                save_new(path, "replace")
            self.assertFalse(path.stat().st_mode & 0o077)
            self.assertEqual(path.read_text(), preview)
            data = json.loads(path.read_text())
        for private in ("secret", str(int(START)), "2027-", "uid", "audio", "rois"):
            self.assertNotIn(private, preview)
        rows = data["windows"]
        self.assertEqual([r["start_s"] for r in rows], list(range(5)))
        self.assertEqual(rows[1]["reasons"], ["weak_peak"])
        self.assertEqual(rows[0]["quality"], .22)
        self.assertEqual(rows[0]["green_ac_10hz"], [-1., 1.] * 100)
        self.assertEqual(rows[0]["watch"]["age_at_receipt_s"], 79.5)
        self.assertIsNone(rows[3]["watch"]["age_at_receipt_s"])
        self.assertEqual(sum(r["watch"] is None for r in rows), 2)
        errors = [r["camera_bpm"]-r["watch"]["bpm"] for r in rows
                  if r["watch"] and r["watch"]["source"] != "typed"]
        self.assertEqual(sum(map(abs, errors))/len(errors), 3)
        self.assertEqual(sum(errors)/len(errors), -1)

    def test_offscreen_preview_reset_and_separate_consent(self):
        desk = Desk(self)
        ui = desk.ui
        ui.stop()

        def opt_in(dialog):
            dialog.findChild(QComboBox).setCurrentIndex(0)
            dialog.findChild(QCheckBox).setChecked(True)
            return 1

        with patch.object(QDialog, "exec", opt_in):
            ui.trace.click()
        self.assertTrue(ui.session.include_signal)
        desk.start()
        desk.relay(19.75, (19.5, 71))
        desk.run(20, 21)
        ui.stop()
        self.assertTrue(ui.trace.isEnabled())
        desk.clock.now = START+80
        desk.csv((20.75, 77))
        rows = json.loads(snapshot(ui.session))["windows"]
        self.assertEqual(rows[0]["watch"]["age_at_receipt_s"], .25)
        self.assertEqual(rows[1]["watch"]["age_at_receipt_s"], 59.25)
        self.assertTrue(all(r["watch"]["provisional"] for r in rows))
        previews = []

        def inspect(dialog):
            consent = dialog.findChild(QCheckBox)
            self.assertFalse(consent.isChecked())
            if not previews:
                consent.setChecked(True)
            previews.append(dialog.findChild(QPlainTextEdit).toPlainText())
            return 1

        with TemporaryDirectory() as folder, patch.object(QDialog, "exec", inspect):
            for purpose in ("research handback", "local only"):
                path = Path(folder, purpose)
                with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                    ui.trace.click()
                self.assertEqual(path.read_text(), previews[-1])
                self.assertEqual(json.loads(previews[-1])["purpose"], purpose)
        with patch.object(QDialog, "exec", lambda d: ui.reset() or 1), \
                patch.object(QFileDialog, "getSaveFileName") as choose:
            ui.trace.click()
            choose.assert_not_called()
        self.assertFalse(ui.session.windows or ui.session.camera_category or ui.session.include_signal)

    def test_camera_only_preview_cancel_and_no_retroactive_collection(self):
        desk = Desk(self)
        ui = desk.ui
        desk.run(20, 20)
        ui.stop()
        self.assertFalse(ui.trace.isEnabled())
        with patch.object(QDialog, "exec") as dialog:
            ui.comparison()
            dialog.assert_not_called()
        ui.reset()
        with patch.object(QDialog, "exec", return_value=0):
            ui.trace.click()
        self.assertIsNone(ui.session.camera_category)
        with patch.object(QDialog, "exec", return_value=1):
            ui.trace.click()
        self.assertFalse(ui.session.include_signal)
        desk.start()
        desk.run(40, 40, bpm=None)
        ui.stop()
        self.assertTrue(ui.trace.isEnabled())
        self.assertFalse(ui.save.isEnabled())
        with patch.object(QDialog, "exec", return_value=0), \
                patch.object(QFileDialog, "getSaveFileName") as choose:
            ui.trace.click()
            choose.assert_not_called()

    def test_delayed_conflict_removes_previous_pair(self):
        session = Session(CAMERAS[2])
        session.append(reading(), START)
        session.pair(START+19, 70, "Relay", received=START+21)
        session.pair(START+19, 73, "CSV", received=START+40)
        self.assertIsNone(json.loads(snapshot(session))["windows"][0]["watch"])

    def test_decoder_signal(self):
        import numpy as np
        from macpulse.decoder import PulseDecoder

        decoder = PulseDecoder.__new__(PulseDecoder)
        decoder.reset()
        decoder.estimate = Mock(return_value=(
            dict(bpm=None, reasons=["weak_peak"], quality=.18), np.zeros(139)))
        decoder.batch.extend((i/30, np.full((3, 3), 120 + np.sin(i/3)), set())
                             for i in range(600))
        for enabled in (False, True):
            decoder.include_signal = enabled
            decoder._evaluate(0)
            self.assertEqual(decoder.reading["quality"], .18)
            self.assertEqual("green_ac" in decoder.reading, enabled)
        signal = decoder.reading["green_ac"]
        self.assertEqual(len(signal), 200)
        self.assertAlmostEqual(np.mean(signal), 0, places=4)
        self.assertGreater(np.std(signal), .5)
