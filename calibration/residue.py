"""Can erased values still be read from a disk? macOS only, synthetic values only.

Run python3 -m calibration.residue. It fills throwaway disk images through the normal
APIs, then searches each raw image for the stored labels, in clear and in encrypted
records that any key found on the image opens. It never reads a real disk. The rows
about a profile's own key need cryptography and are left out without it.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import random
import re
import sqlite3
import struct
import subprocess
import tempfile
import time

from .personal import DAY, PersonalCalibration
try:
    from .encrypted import EncryptedRecords, FakeKeys, Unreadable
except ImportError:
    EncryptedRecords = None


N = 100
# Name, options, and whether all labels must be readable before the deletion. If those
# are not, the scan itself is broken.
ARMS = (
    ("erase()", {}, True),
    ("overwrite, then erase()", dict(wipe=True), True),
    ("encrypted image, then erase()", dict(encrypted=True), False),
    ("own key elsewhere, then withdraw()", dict(keys="elsewhere"), False),
    ("the same, but a copy of the key survives", dict(keys="elsewhere", saved=True), True),
    ("own key on this disk, then withdraw()", dict(keys="here"), True),
)
# An encrypted record as SQLite stores it: size, row number, header, 60 bytes of data.
ROW = re.compile(rb"\x40([\x81-\xff]*[\x00-\x7f])\x04\x00\x81\x04(.{60})", re.DOTALL)


def overwrite(profile):
    """The strongest SQLite wipe we found. A journal on disk would write another copy."""
    with closing(sqlite3.connect(profile._path, isolation_level=None)) as db:
        db.execute("PRAGMA journal_mode=MEMORY")
        db.execute("PRAGMA secure_delete=ON")
        for table in ("observations", "seen", "state", "consent"):
            db.execute("DELETE FROM " + table)
        db.execute("VACUUM")


def fill(directory, labels):
    profile = PersonalCalibration(directory, "synthetic", opted_in=True)
    for i, label in enumerate(labels):
        end = (1 if i < 10 else 2 + i // 20) * DAY + 100 + 21 * i
        profile.observe(end - 20, end, 77.5, True)
        if not profile.pair(str(i), end - .5, label, "watch"):
            raise RuntimeError("fixture label was not stored")
    return profile


def fill_encrypted(directory, labels, keys):
    profile = EncryptedRecords(directory, "synthetic", keys, opted_in=True)
    for label in labels:
        profile.append(0, 20, 77.5, label)
    return profile


def revealed(raw, labels, saved_key=None):
    """Count labels in clear, or in encrypted records that a key in reach opens."""
    found = {label for label in labels if struct.pack(">d", label) in raw}
    records = []
    for number, data in ROW.findall(raw):
        seq = 0
        for byte in number:
            seq = seq << 7 | byte & 127
        records.append((seq, data))
    if not records:
        return len(found)
    reader = EncryptedRecords(".", "synthetic", None)

    def label(key, record):
        try:
            return reader._decrypt(key, *record)[3]
        except Unreadable:
            return None

    # A small file starts on a block, so a leftover key is the first 32 bytes of one.
    keys = {raw[i:i + 32] for i in range(0, len(raw), 512)}
    if saved_key:
        keys.add(saved_key)
    probes = random.sample(records, min(8, len(records)))
    for key in keys:
        if any(label(key, record) is not None for record in probes):
            found.update(label(key, record) for record in records)
    return len(found & set(labels))


def check(wipe=False, encrypted=False, keys=None, saved=False):
    """Return how many labels the raw image reveals before and after the deletion."""
    labels = [random.uniform(50, 170) for _ in range(N)]
    secret = ["-stdinpass"] if encrypted else []
    saved_key = None

    def hdiutil(*args):
        subprocess.run(["hdiutil", *map(str, args)], input=b"synthetic", check=True,
                       capture_output=True)

    def readable():
        subprocess.run(["sync"], check=True)
        return revealed(image.read_bytes(), labels, saved_key)

    with tempfile.TemporaryDirectory() as root:
        image, mount = Path(root) / "disk.dmg", Path(root) / "mount"
        mount.mkdir()
        hdiutil("create", "-size", "24m", "-fs", "APFS", "-volname", "synthetic",
                *(["-encryption", "AES-256"] if encrypted else []), *secret, image)
        hdiutil("attach", "-nobrowse", "-mountpoint", mount, *secret, image)
        try:
            folder = mount / "profiles"
            if keys:
                store = FakeKeys((mount if keys == "here" else Path(root)) / "keys")
                profile = fill_encrypted(folder, labels, store)
                delete = profile.withdraw
                saved_key = store.get(profile._name) if saved else None
            else:
                profile = fill(folder, labels)
                delete = profile.erase
            before = readable()
            if wipe:
                overwrite(profile)
            delete()
            if list(folder.iterdir()):
                raise RuntimeError("a profile file is left")
        finally:
            for attempt in range(5):
                try:
                    hdiutil("detach", mount)
                    break
                except subprocess.CalledProcessError:
                    if attempt == 4:
                        raise
                    time.sleep(.5)
        return before, readable()


def main():
    arms = [arm for arm in ARMS if EncryptedRecords or "keys" not in arm[1]]
    print(f"{'Labels readable in the raw image':42}{'before':>8}{'after':>8}")
    with ThreadPoolExecutor() as pool:
        results = pool.map(lambda arm: check(**arm[1]), arms)
        for (name, _, exposed), (before, after) in zip(arms, results):
            if exposed and before != N:
                raise SystemExit("control failed, the scan missed stored labels")
            print(f"{name:42}{before:>5}/{N}{after:>5}/{N}")


if __name__ == "__main__":
    main()
