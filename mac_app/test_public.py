"""Weight-free public regressions. No camera, network or model files needed."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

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
            app = root / "Pulse.app"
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
