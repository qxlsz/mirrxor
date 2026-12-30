"""Weight-free public regressions. No camera, network or model files needed."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np

from mac_app.public_audit import audit
from macpulse.pos_decoder import POSDecoder


class PublicTests(unittest.TestCase):
    def test_offscreen_smoke(self):
        from PySide6.QtWidgets import QApplication
        from mac_app.app import Dashboard
        app = QApplication.instance() or QApplication([])
        window = Dashboard(public=True)
        window.show()
        self.assertFalse(window.grab().isNull())
        self.assertEqual(window.model.count(), 1)
        self.assertEqual(window.model.currentData(), "pos")
        self.assertFalse(window.train.isEnabled())
        self.assertFalse(window.relay.isEnabled())
        self.assertFalse(window.session.camera_category)
        window.link()
        window.personalize()
        self.assertIsNone(window.receiver)
        self.assertIsNone(window.profile)
        self.assertIsNone(window.proc)
        window.close()

    def live(self):
        from PySide6.QtWidgets import QApplication
        from mac_app.app import Dashboard
        self.app = QApplication.instance() or QApplication([])
        window = Dashboard(public=True)
        self.addCleanup(window.close)
        window.proc = Mock()
        window.started = 100.
        window.offset = 0.
        window.quality.record_start(100.)
        window.controls()
        return window

    def test_link_iphone_during_capture(self):
        from mac_app.lan import InterfaceRecord, evaluate_inventory
        window = self.live()
        inventory = evaluate_inventory([
            InterfaceRecord("en0", ("192.168.1.40/24",), hardware_port="Wi-Fi"),
            InterfaceRecord("en5", ("10.0.20.15/24",), hardware_port="USB Ethernet"),
        ])
        window.lan_inventory_provider = Mock(return_value=inventory)
        listener = Mock(status="waiting")
        listener.start.return_value = "synthetic"
        window.receiver_factory = Mock(return_value=listener)
        self.assertEqual(window.relay.text(), "Link iPhone")
        self.assertTrue(window.relay.isEnabled())
        self.assertFalse(window.train.isEnabled())
        self.assertIsNone(window.receiver)
        self.assertEqual(len(inventory.candidates), 2)
        selected = inventory.candidates[1]
        with patch("mac_app.lan_ui.choose_lan", side_effect=[None, selected]), \
                patch("mac_app.app.QMessageBox.exec", return_value=0):
            window.relay.click()
            window.receiver_factory.assert_not_called()
            window.relay.click()
        window.receiver_factory.assert_called_once_with(selected, inventory)
        listener.start.assert_called_once()
        self.assertEqual(window.relay.text(), "End link")
        window.relay.click()
        listener.close.assert_called_once()
        self.assertEqual(window.relay.text(), "Link iPhone")

    def test_last_display_is_never_measurement_data(self):
        import json
        from mac_app.comparison import CAMERAS, snapshot
        from mac_app.session import Session
        window = self.live()
        window.session = Session(CAMERAS[0])
        with patch("mac_app.app.time.monotonic") as mono, patch("mac_app.app.time.time") as wall:
            def feed(i, status):
                t = 120 + i / 2
                mono.return_value = wall.return_value = t
                result = dict(reading_id=i+1, window_start=t-20, window_end=t,
                              bpm=75 if status == "accepted" else None, status=status, rois=[])
                window.accept(dict(time=t, w=1, h=1, result=result), bytes(3))

            feed(0, "accepted")
            feed(1, "awb_step")
            fresh = window.quality_summary().fresh_reading_seconds
            for i in range(2, 25):
                feed(i, "weak_consensus")
            self.assertEqual(window.previous_estimate(), (75, 12))
            self.assertFalse(window.grab().isNull())
            self.assertIsNone(window.result["bpm"])
            self.assertEqual(window.quality_summary().fresh_reading_seconds, fresh)
            self.assertEqual(window.session.usable, 1)
            self.assertNotEqual(window.session.pair(132., 75, "Relay"), "Paired")
            trace = json.loads(snapshot(window.session, public=True))
            self.assertIsNone(trace["windows"][-1]["camera_bpm"])
            for i in range(25, 41):
                feed(i, "awb_step")
            self.assertIsNone(window.previous_estimate())
            for i, reason in enumerate(("face", "motion", "cut", "frozen", "stale", "repeated_frame")):
                feed(41 + 3*i, "accepted")
                feed(42 + 3*i, reason)
                feed(43 + 3*i, "awb_step")
                self.assertIsNone(window.previous_estimate())
            feed(59, "accepted")
            feed(60, "awb_step")
            window.reset()
            self.assertIsNone(window._last_display)

    def test_stream(self):
        from macpulse.verify import FixedFace, synthetic_frames
        decoder = POSDecoder()
        decoder.detector = FixedFace()
        for i, frame in enumerate(synthetic_frames(90)):
            row = decoder.push(frame, i/30)
        self.assertEqual(row["bpm"], 90)
        self.assertNotIn("green_ac", row)
        decoder.reset()
        self.assertIsNone(decoder.reading["bpm"])

    def test_bad_signal(self):
        for value in (np.nan, np.inf, 100.):
            self.assertIsNone(POSDecoder().estimate(np.full((600, 3, 3), value))[0]["bpm"])

    @patch("mac_app.public_audit.audit_python")
    def test_distribution(self, inspect_archive):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / "MirrXor.app"
            app.mkdir()
            (root / "Applications").symlink_to("/Applications")
            (root / "README-First-Run.txt").touch()
            audit(root)
            inspect_archive.assert_called_once()
            for path in (app / "model.gguf", root / "MODEL.SAFETENSORS", app / ".private"):
                path.touch()
                with self.assertRaises(ValueError):
                    audit(root)
                path.unlink()
            bad = app / "hidden"
            bad.write_bytes(b"GGUF" + bytes(24))
            with self.assertRaises(ValueError):
                audit(root)
            bad.write_bytes(os.fsencode(Path.cwd()))
            with self.assertRaises(ValueError):
                audit(root)
            bad.unlink()
            bad.symlink_to("/Applications")
            with self.assertRaises(ValueError):
                audit(root)
