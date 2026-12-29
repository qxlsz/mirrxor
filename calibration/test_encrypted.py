"""Crash, missing key, isolation, withdrawal and restore. Synthetic values and fake keys only."""

from contextlib import closing
import math
from pathlib import Path
import shutil
import signal
import sqlite3
import struct
import subprocess
import sys
import tempfile
import unittest

try:
    import cryptography
except ImportError:
    raise unittest.SkipTest("the encrypted prototype needs cryptography==51.0.1")

from calibration.encrypted import EncryptedRecords, FakeKeys, Unreadable
from calibration.personal import PersonalCalibration
from calibration.residue import fill, revealed


LABELS = [91.987654321 + i / 7 for i in range(20)]

# Opt in, store and withdraw, but die at one chosen point. A number is the file offset
# at which the kernel kills the process inside its own commit.
CHILD = """
import os, resource, signal, sys
from calibration.encrypted import EncryptedRecords, FakeKeys
directory, keys, point = sys.argv[1:]
keys = FakeKeys(keys)
if point.isdigit():
    signal.signal(signal.SIGXFSZ, signal.SIG_DFL)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (int(point),) * 2)
else:
    when, method = point.split()
    real = getattr(keys, method)
    def die(*args):
        if when == "after":
            real(*args)
        os.kill(os.getpid(), signal.SIGKILL)
    setattr(keys, method, die)
profile = EncryptedRecords(directory, "a", keys, opted_in=True)
profile.append(1, 2, 3, 99.5)
profile.withdraw()
"""


class EncryptedTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name).resolve()
        self.path = self.root / "profiles"
        self.keys = FakeKeys(self.root / "keys")

    def profile(self, name="a", consent=True):
        return EncryptedRecords(self.path, name, self.keys, opted_in=consent)

    def filled(self, name="a", labels=LABELS):
        p = self.profile(name)
        for label in labels:
            self.assertTrue(p.append(0, 20, 77.5, label))
        return p

    def labels(self, p):
        return [record[3] for record in p.read()]

    def files(self, *folders):
        return {f: (f.read_bytes(), f.stat().st_mtime_ns)
                for folder in folders or (self.path, self.keys.directory)
                if folder.exists() for f in folder.iterdir()}

    def visible(self, folder):
        """How many labels can be read straight from the bytes of these files."""
        raw = b"".join(f.read_bytes() for f in folder.iterdir())
        return sum(struct.pack(order, label) in raw for label in LABELS for order in (">d", "<d"))

    def sql(self, p, query, args=()):
        with closing(sqlite3.connect(p._path)) as db, db:
            return db.execute(query, args).fetchall()

    def die(self, point, by=signal.SIGKILL):
        child = subprocess.run([sys.executable, "-W", "ignore", "-c", CHILD, str(self.path),
                                str(self.keys.directory), point],
                               cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(child.returncode, -by)

    # Crash

    def test_kill_inside_a_commit_loses_only_that_record(self):
        p = self.filled()
        many = [(seq, p._encrypt(self.keys.get(p._name), seq, (0, 20, 77.5, seq)))
                for seq in range(21, 3001)]
        with closing(sqlite3.connect(p._path)) as db, db:
            db.executemany("INSERT INTO records VALUES (?,?)", many)
        self.die("65536", signal.SIGXFSZ)
        journal = Path(str(p._path) + "-journal")
        self.assertEqual(journal.read_bytes()[:8].hex(), "d9d505f920a163d7")
        self.assertEqual(self.visible(self.path), 0)
        self.assertNotIn(struct.pack(">d", 99.5), p._path.read_bytes() + journal.read_bytes())
        self.assertEqual(self.labels(self.profile(consent=False)), LABELS + list(range(21, 3001)))
        self.assertTrue(self.profile().append(0, 20, 77.5, 80))
        self.assertEqual(self.labels(p)[2999:], [3000, 80])
        self.die("65536", signal.SIGXFSZ)
        self.assertTrue(journal.exists())
        self.profile(consent=False).withdraw()
        self.assertEqual(self.files(), {})

    def test_kill_between_the_key_and_the_file(self):
        # Point of death, whether a key and a file remain, and whether records can be read.
        cases = (("before add", False, False, True), ("after add", True, False, True),
                 ("4096", True, True, True),
                 ("before delete", True, True, True), ("after delete", False, True, False))
        for point, key, file, readable in cases:
            with self.subTest(point):
                self.path = self.root / point / "profiles"
                self.keys = FakeKeys(self.root / point / "keys")
                self.die(point, signal.SIGXFSZ if point.isdigit() else signal.SIGKILL)
                p = self.profile(consent=False)
                self.assertEqual((self.keys.get(p._name) is not None, p._path.exists()), (key, file))
                if readable:
                    self.assertEqual(self.labels(p), [99.5] if point == "before delete" else [])
                    self.filled(labels=[80])
                else:
                    for attempt in (p.read, self.profile):
                        self.assertRaises(Unreadable, attempt)
                p.withdraw()
                self.assertEqual(self.files(), {})
                self.assertEqual(self.labels(self.filled()), LABELS)

    # Missing key

    def test_missing_key_is_reported_and_never_replaced(self):
        p = self.filled()
        self.keys.delete(p._name)
        before = self.files()
        off = self.profile(consent=False)
        for attempt in (lambda: p.append(0, 20, 77.5, 80), off.read, self.profile):
            with self.assertRaises(Unreadable):
                attempt()
        self.assertEqual(self.files(), before)
        off.withdraw()
        self.assertEqual(self.files(), {})
        self.assertEqual(self.labels(self.filled()), LABELS)

    def test_locked_key_store_is_not_a_missing_key(self):
        p = self.filled()
        before = self.files()
        off = self.profile(consent=False)
        self.keys.locked = True
        for attempt in (lambda: p.append(0, 20, 77.5, 80), off.read, self.profile, off.withdraw):
            with self.assertRaises(PermissionError):
                attempt()
        self.keys.locked = False
        self.assertEqual(self.files(), before)
        self.assertTrue(p.append(0, 20, 77.5, 80))
        self.assertEqual(self.labels(off), LABELS + [80])

    # Profile isolation

    def test_profiles_stay_apart(self):
        a, b = self.filled("a"), self.filled("b", LABELS[:3])
        self.assertNotEqual(self.keys.get(a._name), self.keys.get(b._name))
        other = {f: v for f, v in self.files().items() if f.name.startswith(b._name)}
        a.withdraw()
        self.assertEqual(self.files(), other)
        self.assertEqual(self.labels(b), LABELS[:3])
        self.assertEqual({f.stat().st_mode & 0o777 for f in self.path.iterdir()}, {0o600})
        for name in ("a ", "\ta", "a\n"):
            with self.assertRaises(ValueError):
                self.profile(name)

    def test_file_copied_to_another_profile_is_refused(self):
        plain = PersonalCalibration(self.path, "a")
        shutil.copy(fill(self.path, LABELS[:10])._path, plain._path)
        self.assertEqual(plain.report()["train_n"], 10)  # The plain store accepts it.
        for same_key in (False, True):
            with self.subTest(same_key=same_key):
                a, b = self.filled("a"), self.profile("b", False)
                if same_key:  # A faulty key store must not be enough to mix profiles.
                    self.keys.add(b._name, self.keys.get(a._name))
                shutil.copy(self.filled("b")._path, a._path)
                self.assertRaises(Unreadable, self.profile, "a")
                self.assertRaises(Unreadable, a.read)
                a.withdraw()
                b.withdraw()

    def test_changed_records_are_refused(self):
        other = self.sql(self.filled("b"), "SELECT data FROM records WHERE seq=5")[0]
        changes = {
            "swapped": ("UPDATE records SET data=(SELECT data FROM records r"
                        " WHERE r.seq=11-records.seq) WHERE seq IN (5,6)", ()),
            "removed": ("DELETE FROM records WHERE seq=5", ()),
            "from another profile": ("UPDATE records SET data=? WHERE seq=5", other),
            "shortened": ("UPDATE records SET data=substr(data,1,7) WHERE seq=5", ()),
            "one bit": ("UPDATE records SET data=? WHERE seq=5", None),
            "key check removed": ("DELETE FROM records WHERE seq=0", ()),
        }
        for name, (query, args) in changes.items():
            with self.subTest(name):
                p = self.filled()
                if args is None:
                    data = bytearray(self.sql(p, "SELECT data FROM records WHERE seq=5")[0][0])
                    data[30] ^= 1
                    args = (bytes(data),)
                self.sql(p, query, args)
                self.assertRaises(Unreadable, p.read)
                p.withdraw()

    # Withdrawal

    def test_withdrawal_reaches_instances_opened_earlier(self):
        for renewed in (False, True):
            with self.subTest(renewed=renewed):
                old = self.filled()
                self.profile(consent=False).withdraw()
                new = self.filled(labels=[80]) if renewed else None
                before = self.files()
                with self.assertRaises(Unreadable):
                    old.append(0, 20, 77.5, 99)
                self.assertFalse(old.append(0, 20, 77.5, 99))
                self.assertEqual(self.files(), before)
                if renewed:
                    self.assertEqual(self.labels(new), [80])

    def test_withdrawal_destroys_the_key_even_without_the_file(self):
        p = self.filled()
        p._path.unlink()
        self.profile(consent=False).withdraw()
        self.assertIsNone(self.keys.get(p._name))

    def test_unfinished_withdrawal_never_looks_complete(self):
        p = self.filled()
        delete, self.keys.delete = self.keys.delete, lambda name: None
        self.assertRaises(RuntimeError, p.withdraw)
        self.assertEqual(self.labels(p), LABELS)
        self.keys.delete = delete
        blocked = Path(str(p._path) + "-journal")
        blocked.mkdir()  # Something that cannot be unlinked.
        self.assertRaises(OSError, p.withdraw)
        self.assertEqual((self.keys.get(p._name), p._path.exists()), (None, True))
        blocked.rmdir()
        p.withdraw()
        self.assertEqual(self.files(), {})

    # Backup and restore

    def test_restored_backup_is_readable_only_with_its_key(self):
        plain, p = fill(self.root / "plain", LABELS), self.filled()
        for folder in ("plain", "profiles", "keys"):
            shutil.copytree(self.root / folder, self.root / "backup" / folder)
        restore = lambda folder: shutil.copytree(self.root / "backup" / folder, self.root / folder,
                                                 dirs_exist_ok=True)
        plain.erase()
        p.withdraw()
        self.assertEqual(self.files(self.path, self.root / "plain", self.keys.directory), {})
        restore("plain")
        restore("profiles")
        self.assertEqual((self.visible(self.root / "plain"), self.visible(self.path)), (20, 0))
        self.assertEqual(PersonalCalibration(self.root / "plain", "synthetic").report()["train_n"], 10)
        self.assertRaises(Unreadable, self.profile(consent=False).read)
        # Opting in again makes a new key, which does not fit the old copy either.
        self.profile(consent=False).withdraw()
        self.filled(labels=[80])
        restore("profiles")
        self.assertRaises(Unreadable, self.profile)
        # The limit of this design. A backup that also holds the key brings everything back.
        self.profile(consent=False).withdraw()
        restore("profiles")
        restore("keys")
        self.assertEqual(self.labels(self.profile(consent=False)), LABELS)

    def test_older_copy_is_accepted_but_never_repeats_a_nonce(self):
        p = self.filled()
        shutil.copy(p._path, self.root / "older")
        nonces = []
        for label in (80, 90):
            shutil.copy(self.root / "older", p._path)
            self.assertEqual(self.labels(p), LABELS)  # Nothing reveals that this copy is old.
            p.append(0, 20, 77.5, label)
            nonces.append(self.sql(p, "SELECT substr(data,1,12) FROM records WHERE seq=21"))
        self.assertNotEqual(*nonces)
        self.sql(p, "DELETE FROM records WHERE seq>18")
        self.assertEqual(self.labels(p), LABELS[:18])  # Nor that the newest records are gone.

    def test_disk_scan_opens_records_only_with_a_key(self):
        p = self.filled("synthetic")
        raw, key = p._path.read_bytes(), self.keys.get(p._name)
        self.assertEqual(revealed(raw, LABELS), 0)
        self.assertEqual(revealed(raw, LABELS, saved_key=key), 20)
        self.assertEqual(revealed(raw + key, LABELS), 20)

    # Use

    def test_paused_instance_changes_nothing(self):
        self.assertEqual(self.profile("never used", False).read(), [])
        self.assertFalse(self.path.exists())
        self.filled()
        before, off = self.files(), self.profile(consent="yes")
        self.assertFalse(off.append(0, 20, 77.5, 80))
        self.assertEqual(self.labels(off), LABELS)
        self.assertEqual(self.files(), before)

    def test_records_have_one_size_and_keep_missing_values(self):
        p = self.profile()
        p.append(0, 20, math.nan, math.nan)
        p.append(1e9, 1e9 + 20, 77.5, 80)
        self.assertEqual(self.sql(p, "SELECT DISTINCT length(data) FROM records"), [(60,)])
        first, second = p.read()
        self.assertTrue(math.isnan(first[2]) and math.isnan(first[3]))
        self.assertEqual(second, (1e9, 1e9 + 20, 77.5, 80))
        for bad in ((1, 2, 3), (1, 2, 3, None)):
            self.assertRaises(struct.error, p.append, *bad)
        self.assertEqual(len(p.read()), 2)
