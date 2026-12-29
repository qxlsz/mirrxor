"""Prototype, not used by the app: encrypted records with one key per profile.

The key lives in a separate key store. Destroying it is meant to leave only unreadable
copies of the records behind. That fails if any copy of the key survives. The limits
are in docs/webcam-learning.md.

A key store is passed in and needs three methods. Each must raise if the store is locked
or refuses, because this module treats a missing key as permanent.

    get(name)       return the key, or None only if there certainly is none
    add(name, key)  save it durably, and refuse to replace an existing key
    delete(name)    succeed if the key is already gone
"""

from contextlib import closing, contextmanager
from hashlib import sha256
import os
from pathlib import Path
import sqlite3
import struct

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .personal import _key


RECORD = struct.Struct(">4d")


class Unreadable(Exception):
    """The records cannot be decrypted. Only withdraw() clears this state."""


class EncryptedRecords:
    """Records of four floats. Use NaN for a missing one, so that all have the same size."""

    def __init__(self, directory, user_id, keys, *, opted_in=False):
        self._name = "encrypted-" + _key(user_id)
        if user_id != user_id.strip():
            raise ValueError("profile IDs must not have surrounding whitespace")
        self._path = (Path(directory) / (self._name + ".sqlite3")).resolve()
        self._keys = keys
        self._consent = None
        if opted_in is True:
            if not self._stored():
                self._create()
            with self._open() as (_, key):
                self._consent = sha256(key).digest()

    def _connect(self):
        # mode=rw never creates a file, and it can repair one after a crash.
        return closing(sqlite3.connect(self._path.as_uri() + "?mode=rw", uri=True,
                                       isolation_level=None))

    def _stored(self):
        """Whether an opt-in finished. A crash before that can leave an empty file."""
        if not self._path.exists():
            return False
        with self._connect() as db:
            return db.execute("SELECT 1 FROM sqlite_master WHERE name='records'").fetchone() is not None

    def _create(self):
        # The key comes first. If a crash follows, the next opt-in finds it and continues.
        key = self._keys.get(self._name)
        if key is None:
            key = AESGCM.generate_key(256)
            self._keys.add(self._name, key)
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._path.touch(mode=0o600, exist_ok=True)
        with self._connect() as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE records (seq INTEGER PRIMARY KEY, data BLOB NOT NULL)")
            # Record 0 holds no data. It shows later whether a key fits this file.
            db.execute("INSERT INTO records VALUES (0,?)", (self._encrypt(key, 0, (0,) * 4),))

    @contextmanager
    def _open(self):
        """Yield one transaction and the key, once the key is known to fit this file."""
        key = self._keys.get(self._name)
        if self._consent and (key is None or sha256(key).digest() != self._consent):
            self._consent = None
            raise Unreadable("this profile was withdrawn elsewhere")
        if key is None:
            raise Unreadable("this profile has no key")
        with self._connect() as db, db:
            db.execute("BEGIN IMMEDIATE")
            check = db.execute("SELECT data FROM records WHERE seq=0").fetchone()
            self._decrypt(key, 0, check[0] if check else b"")
            yield db, key

    def _encrypt(self, key, seq, values):
        # A counter would repeat after a restore, and a repeated nonce breaks AES-GCM.
        # NIST SP 800-38D, Sec. 8.3 allows 2**32 random ones per key.
        nonce = os.urandom(12)
        return nonce + AESGCM(key).encrypt(nonce, RECORD.pack(*values), self._place(seq))

    def _decrypt(self, key, seq, data):
        try:
            return RECORD.unpack(AESGCM(key).decrypt(data[:12], data[12:], self._place(seq)))
        except (InvalidTag, ValueError):
            raise Unreadable("a record does not fit this key, profile or position") from None

    def _place(self, seq):
        """Bind a record to its profile and position. This part is not secret."""
        return self._name.encode() + seq.to_bytes(8, "big")

    def append(self, *values):
        """Store one record and return True. A paused instance stores nothing."""
        if not self._consent:
            return False
        with self._open() as (db, key):
            seq = db.execute("SELECT max(seq) FROM records").fetchone()[0] + 1
            db.execute("INSERT INTO records VALUES (?,?)", (seq, self._encrypt(key, seq, values)))
        return True

    def read(self):
        """Return all records in order. A missing tail goes unnoticed, other changes raise."""
        if not self._stored():
            return []
        with self._open() as (db, key):
            rows = db.execute("SELECT data FROM records ORDER BY seq").fetchall()
        return [self._decrypt(key, seq, data) for seq, (data,) in enumerate(rows)][1:]

    def withdraw(self):
        """Destroy the key, then delete the files. Repeat this if it raises or is cut short."""
        self._consent = None
        self._keys.delete(self._name)
        if self._keys.get(self._name) is not None:
            raise RuntimeError("the key store still has this key")
        # The main file goes last, so an unfinished withdrawal never looks complete.
        for suffix in ("-journal", "-wal", "-shm", ""):
            Path(str(self._path) + suffix).unlink(missing_ok=True)


class FakeKeys:
    """Key store for tests. It writes keys to plain files, so never give it real data."""

    def __init__(self, directory):
        self.directory, self.locked = Path(directory), False

    def _file(self, name):
        if self.locked:
            raise PermissionError("the key store is locked")
        return self.directory / name

    def get(self, name):
        try:
            return self._file(name).read_bytes()
        except FileNotFoundError:
            return None

    def add(self, name, key):
        self.directory.mkdir(parents=True, exist_ok=True)
        with open(self._file(name), "xb") as f:
            f.write(key)

    def delete(self, name):
        self._file(name).unlink(missing_ok=True)
