"""No real network requests, camera, update installation or preference writes."""
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request

from . import updater
from .comparison import save_new, snapshot
from .session import Session


class UpdateTests(unittest.TestCase):
    url = "https://github.com/example/release.dmg"
    digest = hashlib.sha256(b"image").hexdigest()

    def test_allowlist_including_redirects(self):
        handler = updater.Redirects()
        for host in updater.HOSTS:
            updater.validate_url(f"https://{host}/image.dmg")
        for url in ("http://github.com/x", "https://github.com.evil.org/x", "https://evil.org",
                    "https://user@github.com/x", "file:///tmp/x", "https://mirrxor.com:81/"):
            with self.assertRaises(ValueError):
                updater.validate_url(url)
            with self.assertRaises(ValueError):
                handler.redirect_request(Request(self.url), None, 302, "", {}, url)
        with self.assertRaises(ValueError):
            handler.redirect_request(Request(updater.MANIFEST), None, 302, "", {}, self.url)

    def test_gate(self):
        with patch.object(updater, "fetch") as fetch:
            with patch.object(updater, "offline", return_value=False):
                updater.check()
            with patch.dict(os.environ, MIRRXOR_OFFLINE="1"):
                updater.check(automatic=True)
                updater.check(manual=True)
                with self.assertRaises(OSError):
                    updater.download(updater.Release("1.0.0", self.url, self.digest))
            fetch.assert_not_called()

    @patch.object(updater, "offline", return_value=False)
    def test_manifest(self, offline):
        for version in ("0.4.0", "0.4.1", "0.4.10", "0.10.0", "1.0.0"):
            data = dict(version=version, url=self.url, sha256=self.digest)
            with patch.object(updater, "fetch", return_value=io.BytesIO(json.dumps(data).encode())) as fetch:
                result = updater.check(manual=True)
                fetch.assert_called_once_with(updater.MANIFEST)
                self.assertEqual(bool(result), version not in ("0.4.0", "0.4.1"))
        for digest in (None, "", "a"*63, "g"*64):
            data = dict(version="0.5.0", url=self.url, sha256=digest)
            with patch.object(updater, "fetch", return_value=io.BytesIO(json.dumps(data).encode())):
                with self.assertRaises(ValueError):
                    updater.check(automatic=True)
        for version in ("v4", "1.2", "01.2.3", "1.2.3-beta"):
            with self.assertRaises(ValueError):
                updater.version(version)

    @patch.object(updater, "offline", return_value=False)
    def test_verify_on_disk_and_cleanup(self, offline):
        release = updater.Release("1.0.0", self.url, self.digest)
        with tempfile.TemporaryDirectory() as folder, patch.object(tempfile, "tempdir", folder):
            with patch.object(updater, "fetch", return_value=io.BytesIO(b"corrupt")):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    updater.download(release)
            self.assertFalse(list(Path(folder).iterdir()))
            with patch.object(updater, "fetch", side_effect=lambda url: io.BytesIO(b"image")):
                first, second = updater.download(release), updater.download(release)
                self.assertNotEqual(first, second)
                self.assertEqual(first.read_bytes(), b"image")


class PrivacyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    @patch("mac_app.settings_ui.QSettings")
    @patch.object(updater, "offline", return_value=False)
    def test_consent_and_update_handoff(self, offline, preferences):
        from PySide6.QtWidgets import QCheckBox, QDialog
        from .app import Dashboard
        from .settings_ui import consent
        preferences.return_value.value.return_value = False
        ui = Dashboard(public=True)
        self.addCleanup(ui.close)
        self.assertEqual(ui.windowTitle(), "MirrXor")

        def inspect(dialog):
            trace, link = dialog.findChildren(QCheckBox)
            self.assertFalse(trace.isChecked() or link.isChecked())
            self.assertFalse(link.isEnabled())
            self.assertTrue(trace.isEnabled())

        with patch.object(QDialog, "exec", inspect):
            consent(ui)
        updates = ui.updates
        with patch.object(updates, "run") as run:
            updates.startup()
            run.assert_not_called()
            updates.auto.click()
            updates.startup()
            run.assert_called_once_with(False, automatic=True)
        with patch("mac_app.settings_ui.subprocess.run") as launch:
            updates.complete(False)
            launch.assert_not_called()
            updates.complete(Path("/tmp/example.dmg"))
            launch.assert_called_once_with(["/usr/bin/open", "/tmp/example.dmg"], check=True)

    def test_b2_paused_clock_jump(self):
        from .test_pairing import Desk
        desk = Desk(self)
        ui = desk.ui
        ui.synthetic = True
        ui.devices.addItem("Synthetic", "id")
        ui.devices.setCurrentIndex(1)
        for jump in (-3600, 28800):
            ui.stop()
            ui.arm_trace("Mac webcam", True)
            desk.start()
            desk.run(20, 21)
            ui.stop()
            with patch.object(desk.clock, "time", return_value=desk.clock.now + jump), \
                    patch("mac_app.app.QProcess", return_value=Mock()):
                ui.toggle()
                self.assertFalse(ui.session.camera_category or ui.session.windows)
                self.assertFalse(json.loads(ui.proc.write.call_args.args[0])["include_signal"])

    def test_d3_leading_trailing_and_causes(self):
        from .test_pairing import Desk, START
        desk = Desk(self)
        ui = desk.ui
        ui.arm_trace("Mac webcam", False)
        ui.quality.record_start(0)
        ui.quality.record_decoder_result(0, {"status": "face"})
        desk.run(320, 321)
        desk.clock.now = START + 350
        ui.stop()
        capture = json.loads(snapshot(ui.session, research=True))["capture"]
        self.assertEqual((capture["start_s"], capture["end_s"]), (-300, 50))
        self.assertEqual(capture["active_seconds"], 350)
        self.assertTrue(any("face" in v for k, v in capture.items() if k.endswith("_cause_counts")))

    def test_c3_fsync_failure_preserves_directory_and_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            for save in (Session().export, lambda path: save_new(path, "sensitive")):
                path = Path(folder, "export")
                with patch("os.fsync", side_effect=OSError("disk full")), self.assertRaises(OSError):
                    save(path)
                self.assertFalse(list(path.parent.iterdir()))
                save(path)
                self.assertGreater(path.stat().st_size, 0)
                path.unlink()
