"""Ephemeral window ledger. Watch samples never enter the capture process."""
import csv
import math
import os
from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

MAX_LAG = 1.6  # One decoder stride plus scheduling tolerance.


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

    @property
    def delta(self):
        return self.camera - self.watch


class Session:
    def __init__(self):
        self.windows = []
        self.pairs = []
        self.seen = set()
        self.overlap = set()
        self.usable = 0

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
        self.windows.append(row)
        return row

    def pair(self, stamp, bpm, source):
        if not 0 < bpm <= 300:
            raise ValueError("Invalid Watch BPM")
        if stamp in self.seen:
            return "Duplicate Watch timestamp"
        # Half-open interval. Never search past a rejection or occupied window.
        i = bisect_right(self.windows, stamp, key=lambda w: w.end)
        if i == len(self.windows):
            return "Pending"
        w = self.windows[i]
        if stamp < w.start or w.end - stamp > MAX_LAG:
            return "Outside timing tolerance"
        self.overlap.add(w.end)
        if w.camera is None:
            self.seen.add(stamp)
            return "Camera abstained"
        if w.watch is not None:
            return "Window already paired"
        w.watch, w.observed, w.source = bpm, stamp, source
        self.seen.add(stamp)
        self.pairs.append(w)
        return "Paired"

    def stats(self):
        d = [p.delta for p in self.pairs]
        return (len(d), sum(map(abs, d)) / len(d), sum(d) / len(d)) if d else (0, None, None)

    def load(self, filename, callback=None):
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
        n = 0
        labels = []
        for t, b in sorted(rows, reverse=True):
            result = self.pair(t, b, "CSV")
            n += int(result == "Paired")
            if result in ("Paired", "Camera abstained", "Pending", "Outside timing tolerance"):
                labels.append((t, b, "csv"))
        if callback:
            for row in reversed(labels):
                callback(*row)
        return n, len(rows) - n

    def export(self, filename):
        def private_file(path, flags):
            return os.open(path, flags, 0o600)
        with open(filename, "x", encoding="utf-8", newline="", opener=private_file) as f:
            writer = csv.writer(f)
            writer.writerow(["window_start_utc", "window_end_utc", "timestamp_utc",
                             "camera_bpm", "watch_bpm", "camera_minus_watch_bpm", "source"])
            for w in sorted(self.pairs, key=lambda p: p.end):
                writer.writerow([utc(w.start), utc(w.end), utc(w.observed),
                                 w.camera, w.watch, w.delta, w.source])
