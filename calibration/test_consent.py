"""Consent, reset, isolation and restart. Synthetic temporary databases only."""

from contextlib import closing
import os
from pathlib import Path
import signal
import sqlite3
import stat
import struct
import subprocess
import sys
import tempfile
import unittest

from calibration.personal import DAY, PersonalCalibration


# A file size limit makes the kernel kill the child inside its own commit.
CRASH = """
import resource, signal, sys
from calibration.personal import PersonalCalibration
signal.signal(signal.SIGXFSZ, signal.SIG_DFL)
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
resource.setrlimit(resource.RLIMIT_FSIZE, (int(sys.argv[2]),) * 2)
PersonalCalibration(sys.argv[1], "a", opted_in=True).observe(9e6, 9e6 + 20, 99.5, True)
"""


class ConsentTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name).resolve()
        self.path = self.root / "profiles"

    def profile(self, name="a", consent=True):
        return PersonalCalibration(self.path, name, opted_in=consent)

    def add(self, p, i, label=91.5):
        end = DAY + 100 + 21 * i
        p.observe(end - 20, end, 77.5, True)
        return p.pair(str(end), end - .5, label, "watch")

    def sql(self, p, query, rows=None):
        with closing(sqlite3.connect(p._path)) as db, db:
            return (db.executemany(query, rows) if rows else db.execute(query)).fetchall()

    def files(self):
        return {f.name: f.read_bytes() for f in self.path.iterdir()}

    def grow_and_crash(self):
        """Leave a half-written database beside the hot journal that repairs it."""
        p = self.profile()
        self.sql(p, "INSERT OR IGNORE INTO observations(end,start,raw) VALUES(?,?,77.5)",
                 [(i + .5, i - 19.5) for i in range(3000)])
        self.add(p, 0)
        self.crash(65536)
        journal = Path(str(p._path) + "-journal")
        self.assertEqual(journal.read_bytes()[:8].hex(), "d9d505f920a163d7")
        self.assertEqual(journal.stat().st_mode & 0o777, 0o600)

    def crash(self, limit):
        child = subprocess.run([sys.executable, "-c", CRASH, str(self.path), str(limit)],
                               cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(child.returncode, -signal.SIGXFSZ)

    def test_paused_report_survives_a_torn_commit(self):
        self.grow_and_crash()
        off = self.profile(consent=False)
        self.assertEqual((off.report()["mode"], off.report()["train_n"]), ("off", 1))
        self.assertEqual(self.sql(off, "SELECT count(*) FROM observations"), [(3001,)])

    def test_opted_in_restart_continues_from_the_last_commit(self):
        self.grow_and_crash()
        p = self.profile()
        self.assertEqual(self.sql(p, "PRAGMA integrity_check"), [("ok",)])
        self.assertEqual(self.sql(p, "SELECT count(*) FROM observations"), [(3001,)])
        self.assertTrue(self.add(p, 1))
        self.assertEqual(p.report()["train_n"], 2)

    def test_erase_after_a_crash_leaves_no_file(self):
        self.grow_and_crash()
        self.assertEqual(len(self.files()), 2)
        self.profile(consent=False).erase()
        self.assertEqual(self.files(), {})

    def test_interrupted_opt_in_reads_as_empty(self):
        self.path.mkdir()
        off = self.profile(consent=False)
        for name, build in (("killed", lambda: self.crash(8192)),
                            ("empty", lambda: off._path.touch())):
            with self.subTest(name):
                build()
                self.assertEqual(off.report()["mode"], "off")
                off.rollback()
                p = self.profile()
                self.assertTrue(self.add(p, 0))
                p.erase()

    def test_erase_takes_wal_sidecars_and_spares_other_profiles(self):
        for name in "ab":
            p = self.profile(name)
            self.add(p, 0)
            db = sqlite3.connect(p._path)
            self.addCleanup(db.close)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("UPDATE observations SET raw=66.5")
            db.commit()
        self.assertEqual({f.stat().st_mode & 0o777 for f in self.path.iterdir()}, {0o600})
        other = {k: v for k, v in self.files().items() if k.startswith(p._path.name)}
        self.assertEqual((len(self.files()), len(other)), (6, 3))
        self.profile("a", False).erase()
        self.assertEqual(self.files(), other)
        self.assertEqual(self.profile("b", False).report()["train_n"], 1)

    def test_handle_from_before_an_erase_cannot_use_the_new_profile(self):
        calls = dict(observe=lambda p: self.add(p, 1),
                     pair=lambda p: p.pair("x", DAY, 80, "watch"),
                     activate=PersonalCalibration.activate,
                     rollback=PersonalCalibration.rollback,
                     report=PersonalCalibration.report)
        for name, call in calls.items():
            with self.subTest(name):
                self.path = self.root / name
                old = self.profile()
                self.add(old, 0)
                self.profile(consent=False).erase()
                with self.assertRaises(sqlite3.OperationalError):
                    self.add(old, 1)
                self.assertEqual(self.files(), {})
                new = self.profile()
                before = self.files()
                with self.assertRaises(RuntimeError):
                    call(old)
                # It raises once, then behaves as paused.
                self.assertEqual(old.observe(0, 20, 88, True), 88)
                self.assertFalse(old.pair("y", 19.5, 88, "watch"))
                self.assertEqual(self.files(), before)
                self.assertTrue(self.add(new, 2))

    def test_reset_starts_from_nothing(self):
        p = self.profile()
        for i in range(10):
            self.add(p, i)
        p.rollback()
        p.erase()
        self.assertEqual(p.observe(0, 20, 88, True), 88)
        self.assertFalse(p.pair("x", 19.5, 88, "watch"))
        self.assertFalse(p.activate())
        self.assertEqual(self.files(), {})
        self.assertEqual(p.report(), self.profile("never used", False).report())
        p = self.profile()
        self.assertEqual(p.report()["mode"], "collecting")
        # Nothing survives to recognize a replay. Callers must drop old windows.
        self.assertTrue(self.add(p, 0))

    def test_readings_from_before_the_first_window_leave_no_trace(self):
        p = self.profile()
        self.assertFalse(p.pair("no window yet", DAY, 80, "csv"))
        self.add(p, 0)
        self.assertFalse(p.pair("old export", 5, 80, "csv"))
        self.assertEqual(self.sql(p, "SELECT stamp FROM seen"), [(DAY + 99.5,)])
        # Later misses are still consumed, which blocks retries.
        self.assertFalse(p.pair("later", DAY + 300, 80, "csv"))
        self.assertEqual(self.sql(p, "SELECT count(*) FROM seen"), [(2,)])

    def test_paused_profile_is_read_only(self):
        self.add(self.profile(), 0)
        state = lambda: [(f.name, f.read_bytes(), f.stat().st_mtime_ns)
                         for f in self.path.iterdir()]
        before, off = state(), self.profile(consent=False)
        self.assertEqual(off.observe(2 * DAY, 2 * DAY + 20, 66.5, True), 66.5)
        self.assertFalse(off.pair("x", 2 * DAY + 19.5, 70, "watch"))
        self.assertFalse(off.activate())
        self.assertEqual(off.report()["train_n"], 1)
        self.assertEqual(state(), before)

    def test_similar_ids_never_share_a_profile(self):
        self.add(self.profile("a"), 0)
        for name in ("a ", "\ta", "a\n"):
            with self.assertRaises(ValueError):
                self.profile(name)
        for name in ("A", "a.", "\u0430"):
            self.assertEqual(self.profile(name).report()["train_n"], 0)

    def test_erase_reaches_the_real_file(self):
        p = self.profile()
        self.add(p, 0)
        moved = self.root / "moved.sqlite3"
        p._path.rename(moved)
        p._path.symlink_to(moved)
        self.profile(consent=False).erase()
        self.assertFalse(moved.exists())
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        p = PersonalCalibration("relative", "a", opted_in=True)
        os.chdir(self.path)
        p.erase()
        self.assertEqual(list((self.root / "relative").iterdir()), [])

    @unittest.skipUnless(hasattr(os, "chflags"), "needs the macOS Locked flag")
    def test_unfinished_erase_raises_and_keeps_the_main_file(self):
        self.grow_and_crash()
        p = self.profile(consent=False)
        for suffix in ("-journal", ""):
            with self.subTest(locked=suffix):
                locked = Path(str(p._path) + suffix)
                os.chflags(locked, stat.UF_IMMUTABLE)
                self.addCleanup(lambda f=locked: f.exists() and os.chflags(f, 0))
                with self.assertRaises(PermissionError):
                    p.erase()
                self.assertTrue(p._path.exists())
                os.chflags(locked, 0)
        p.erase()
        self.assertEqual(self.files(), {})

    def test_erase_is_logical_deletion(self):
        """Any other copy keeps the values. calibration.residue checks the disk itself."""
        p, label = self.profile(), 91.987654321
        self.add(p, 0, label)
        copy = self.root / "backup"
        os.link(p._path, copy)
        p.erase()
        self.assertEqual(self.files(), {})
        self.assertIn(struct.pack(">d", label), copy.read_bytes())

    def test_profile_from_the_previous_version_keeps_its_data(self):
        p = self.profile()
        self.add(p, 0)
        self.sql(p, "DROP TABLE consent")
        self.assertEqual(self.profile(consent=False).report()["train_n"], 1)
        p = self.profile()
        self.assertTrue(self.add(p, 1))
        self.assertEqual(p.report()["train_n"], 2)
