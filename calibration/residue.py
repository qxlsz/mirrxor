"""Can erased values still be read from a disk? macOS only, synthetic values only.

Run python3 -m calibration.residue. It fills throwaway disk images through the normal
API, then searches each raw image for the stored labels. It never reads a real disk.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import random
import sqlite3
import struct
import subprocess
import tempfile
import time

from .personal import DAY, PersonalCalibration


N = 100
ARMS = (("erase()", False, False), ("overwrite, then erase()", True, False),
        ("encrypted image, then erase()", False, True))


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


def check(arm):
    """Return how many labels the raw image holds before and after the erase."""
    _, wipe, encrypted = arm
    labels = [random.uniform(50, 170) for _ in range(N)]
    secret = ["-stdinpass"] if encrypted else []

    def hdiutil(*args):
        subprocess.run(["hdiutil", *map(str, args)], input=b"synthetic", check=True,
                       capture_output=True)

    def readable():
        subprocess.run(["sync"], check=True)
        raw = image.read_bytes()
        return sum(struct.pack(">d", label) in raw for label in labels)

    with tempfile.TemporaryDirectory() as root:
        image, mount = Path(root) / "disk.dmg", Path(root) / "mount"
        mount.mkdir()
        hdiutil("create", "-size", "24m", "-fs", "APFS", "-volname", "synthetic",
                *(["-encryption", "AES-256"] if encrypted else []), *secret, image)
        hdiutil("attach", "-nobrowse", "-mountpoint", mount, *secret, image)
        try:
            profile = fill(mount / "profiles", labels)
            before = readable()
            if wipe:
                overwrite(profile)
            profile.erase()
            if list((mount / "profiles").iterdir()):
                raise RuntimeError("erase() left a file")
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
    print(f"{'Labels readable in the raw image':34}{'before':>8}{'after':>8}")
    with ThreadPoolExecutor() as pool:
        for (name, _, encrypted), (before, after) in zip(ARMS, pool.map(check, ARMS)):
            if not encrypted and before != N:
                raise SystemExit("control failed, the scan missed stored labels")
            print(f"{name:34}{before:>5}/{N}{after:>5}/{N}")


if __name__ == "__main__":
    main()
