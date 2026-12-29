import hashlib
import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import temporal as t
import spatial


class Safety(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_payload(self):
        for name in (*t.names, "private"):
            (self.folder / name).write_bytes(b"test")
        with patch.object(
            t, "pins", dict.fromkeys(t.names, hashlib.sha256(b"test").hexdigest())
        ):
            with tarfile.open(fileobj=io.BytesIO(t.payload(self.folder))) as tar:
                self.assertEqual(tar.getnames(), list(t.names))
            (self.folder / "run.py").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                t.payload(self.folder)

    def test_cleanup(self):
        row = {"label": self.folder.name, "id": 123, "machine_id": 7}
        with (
            patch.object(t.time, "sleep"),
            patch.object(t.sp, "run") as run,
            patch.object(
                t,
                "instances",
                side_effect=[[dict(row, machine_id=8)], [row]] + [[]] * 16,
            ),
        ):
            t.cleanup(self.folder, 7)
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0][1:4], ["destroy", "instance", "123"])
            self.assertTrue((self.folder / "empty").exists())

    def test_deadline_and_disconnect(self):
        with (
            patch.object(t, "cleanup") as cleanup,
            patch.object(t.os, "kill", side_effect=ProcessLookupError),
        ):
            t.guard(self.folder, 7, 0, 101)
            cleanup.assert_called_once_with(self.folder, 7)
            cleanup.reset_mock()
            t.guard(self.folder, 7, t.time.time() + 600, 101)
            cleanup.assert_called_once_with(self.folder, 7)

    def test_no_duplicate_submission(self):
        previous = self.folder / "temporal-abc"
        previous.mkdir()
        (previous / "empty").touch()
        (previous / "submitted").touch()
        with (
            patch.object(t, "base", self.folder),
            patch.object(t, "payload"),
            patch.object(t, "select"),
            patch.object(t.sys, "argv", ["temporal.py", "--once"]),
            patch.object(t.sp, "Popen") as start,
            patch("builtins.print"),
        ):
            with self.assertRaisesRegex(RuntimeError, "attempt or cleanup gate"):
                t.supervise()
            start.assert_not_called()

    def test_checkpoint(self):
        with self.assertRaises(ValueError):
            t.checkpoint(self.folder, b"SHA256=" + b"0" * 64 + b"\nCHECKPOINT=YQ==")
        self.assertFalse((self.folder / "checkpoint.npz").exists())

    def test_spatial_guard_isolation(self):
        label = "v07-" + "a" * 20
        with (
            patch.dict(vars(t)),
            patch.object(t, "guard") as guard,
            patch.object(t, "payload") as payload,
            patch.object(t.signal, "signal"),
            patch.object(t.sys, "argv", ["spatial.py", "--guard", label, "7", "100", "2"]),
        ):
            spatial.main()
            guard.assert_called_once_with(
                t.here.parents[1] / ".private" / "v07-vast" / label, 7, 100, 2
            )
            self.assertEqual(t.entrypoint, t.here / "spatial.py")
            self.assertEqual(t.names, tuple(spatial.pins))
            payload.assert_not_called()
            t.sys.argv[2] = "temporal-" + "a" * 20
            with self.assertRaises(AssertionError):
                spatial.main()
            guard.assert_called_once()


if __name__ == "__main__":
    unittest.main()
