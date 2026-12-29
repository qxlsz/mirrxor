"""Ephemeral window ledger. Watch samples never enter the capture process or the profile."""
import csv
import math
import os
from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

MAX_LAG = 1.6  # One decoder stride plus scheduling tolerance.
TYPED = "Manual ≈"


def utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass
class Window:
    start: float
    end: float
    camera: float | None
    watch: float | None = None
    observed: float | None = None
    source: str = ""
    delivery: str = ""  # The relay, or one imported file.

    quality: float | None = None
    status: str = ""
    signal: tuple | None = None
    received: float | None = None

    @property
    def delta(self):
        return self.camera - self.watch

    @property
    def typed(self):
        return self.source == TYPED

    @property
    def doubt(self):
        """Why a pair is provisional. Every current source leaves one of these open."""
        return ("typing time, may repeat a Watch sample" if self.typed
                else "Watch clock not checked against this Mac")


class Session:
    def __init__(self, camera_category=None, include_signal=False):
        self.camera_category = camera_category
        self.include_signal = bool(camera_category and include_signal)
        self.windows = []
        self.pairs = []
        self.disputed = set()
        self.overlap = set()
        self.usable = self.imports = 0

    def append(self, result, offset):
        start, end = result.get("window_start"), result.get("window_end")
        if start is None or end is None:
            return None
        start += offset
        end += offset
        if not (math.isfinite(start) and math.isfinite(end)) or end <= start:
            return None
        if self.windows and end <= self.windows[-1].end:
            return None
        bpm = result["bpm"] if result["status"] == "accepted" else None
        self.usable += int(bpm is not None)
        row = Window(start, end, bpm)
        if self.camera_category:
            row.quality = result.get("quality")
            row.status = result["status"]
            if self.include_signal and result.get("green_ac"):
                row.signal = tuple(result["green_ac"])
        self.windows.append(row)
        return row

    def pair(self, stamp, bpm, source, delivery="", *, received=None):
        """Place one reading for comparison only.

        A Watch sample is used once, whichever link or file carries it. A typed reading
        may copy one, so stats() keeps them apart. Neither shows that the time is right.
        """
        if not 0 < bpm <= 300:
            raise ValueError("Invalid Watch BPM")
        if stamp in self.disputed:
            return "Conflicting Watch BPM"
        typed, delivery = source == TYPED, delivery or source
        # Half-open interval. Never search past a rejection or occupied window.
        i = bisect_right(self.windows, stamp, key=lambda w: w.end)
        if i == len(self.windows):
            return "Pending"
        w = self.windows[i]
        if stamp < w.start or w.end - stamp > MAX_LAG:
            return "Outside timing tolerance"
        self.overlap.add(w.end)
        if w.camera is None:
            return "Camera abstained"
        if w.observed == stamp:
            if w.watch == bpm:
                return "Duplicate Watch timestamp"
            # One sample, two values. Keep neither, whichever arrived first.
            self.disputed.add(stamp)
            self.pairs.remove(w)
            w.watch = w.observed = w.received = None
            w.source = w.delivery = ""
            return "Conflicting Watch BPM"
        # An export can cut times to whole seconds, which may move a copy one window over.
        if not typed and any(v.watch is not None and not v.typed and v.delivery != delivery
                             and abs(v.observed - stamp) < 1
                             for v in self.windows[max(0, i-2):i+3]):
            return "Repeats another source"
        if w.watch is not None and (typed or not w.typed):
            return "Window already paired"
        if w.watch is None:
            self.pairs.append(w)
        w.watch, w.observed, w.source, w.delivery = bpm, stamp, source, delivery
        if self.camera_category:
            w.received = received
        return "Paired"

    def stats(self):
        # A typed reading may copy a Watch sample at another time, so never pool the two.
        d = [p.delta for p in self.pairs if not p.typed] or [p.delta for p in self.pairs]
        return (len(d), sum(map(abs, d)) / len(d), sum(d) / len(d)) if d else (0, None, None)

    def load(self, filename, *, received=None):
        path = Path(filename)
        if not path.is_file() or path.stat().st_size > 4_000_000:
            raise ValueError("Expected a small local CSV")
        rows = []
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, strict=True)
            if next(reader, None) != ["timestamp_utc", "bpm"]:
                raise ValueError("Unexpected columns")
            for text, value in reader:
                stamp = datetime.fromisoformat(text)
                bpm = float(value)
                if stamp.tzinfo != timezone.utc or not 0 < bpm <= 300:
                    raise ValueError("Expected UTC time and valid BPM")
                rows.append((stamp.timestamp(), bpm))
        # Validate the entire file first. Prefer the sample closest to window end.
        self.imports += 1
        name = f"CSV {self.imports}"
        for t, b in sorted(rows, reverse=True):
            self.pair(t, b, "CSV", name, received=received)
        n = sum(w.delivery == name for w in self.pairs)
        return n, len(rows) - n

    def export(self, filename):
        def private_file(path, flags):
            return os.open(path, flags, 0o600)
        with open(filename, "x", encoding="utf-8", newline="", opener=private_file) as f:
            writer = csv.writer(f)
            writer.writerow(["window_start_utc", "window_end_utc", "timestamp_utc",
                             "camera_bpm", "watch_bpm", "camera_minus_watch_bpm", "source",
                             "provisional_because"])
            for w in sorted(self.pairs, key=lambda p: p.end):
                writer.writerow([utc(w.start), utc(w.end), utc(w.observed),
                                 w.camera, w.watch, w.delta, w.source, w.doubt])
