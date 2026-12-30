"""Ephemeral window ledger. Watch samples never enter the capture process or the profile."""
import csv
import math
from .atomic_export import new_export
from .lag_align_v3 import normalize_mac_ref_source
from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

MAX_LAG = 1.6  # One decoder stride plus scheduling tolerance.
TYPED = "Manual ≈"
ALLOWED_DISTORTING_EFFECTS = frozenset({
    "studio_light",
    "portrait_effect",
    "background_replacement",
    "reaction_in_progress",
    "center_stage",
})


def utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass(slots=True)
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
    early: bool = False
    masked: bool = False
    provisional: bool = False
    window_seconds: int | None = None
    identity_epoch: int | None = None
    active_distorting_effects: tuple[str, ...] = ()

    @property
    def is_early_or_masked(self):
        return bool(self.early or self.masked or self.provisional)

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


class ExactSum:
    """Shewchuk adaptive exact floating-point accumulator supporting signed add and sub.

    Maintains non-overlapping IEEE-754 float64 partials (typically 1-3 floats) so
    additions and cancellations lose zero bits regardless of arrival or conflict order.
    """

    __slots__ = ("_partials", "_cached", "_dirty")

    def __init__(self):
        self._partials = []
        self._cached = 0.0
        self._dirty = False

    def add(self, x):
        if x == 0.0:
            return
        partials = self._partials
        i = 0
        for y in partials:
            if abs(x) < abs(y):
                x, y = y, x
            hi = x + y
            lo = y - (hi - x)
            if lo:
                partials[i] = lo
                i += 1
            x = hi
        if x:
            partials[i:] = [x]
        else:
            del partials[i:]
        self._dirty = True

    def sub(self, x):
        self.add(-x)

    def value(self):
        if self._dirty:
            self._cached = math.fsum(self._partials) if self._partials else 0.0
            self._dirty = False
        return self._cached

    def reset(self):
        self._partials.clear()
        self._cached = 0.0
        self._dirty = False

    def __repr__(self):
        return f"ExactSum(partials={self._partials!r}, cached={self._cached!r}, dirty={self._dirty!r})"


class _ExactBucket:
    __slots__ = ("count", "sum_delta", "sum_abs_delta")

    def __init__(self):
        self.count = 0
        self.sum_delta = ExactSum()
        self.sum_abs_delta = ExactSum()

    def add(self, delta):
        self.count += 1
        self.sum_delta.add(delta)
        self.sum_abs_delta.add(abs(delta))

    def remove(self, delta):
        self.count -= 1
        if self.count == 0:
            self.sum_delta.reset()
            self.sum_abs_delta.reset()
        else:
            self.sum_delta.sub(delta)
            self.sum_abs_delta.sub(abs(delta))

    def stats(self):
        n = self.count
        return (n, self.sum_abs_delta.value() / n, self.sum_delta.value() / n)

    def reset(self):
        self.count = 0
        self.sum_delta.reset()
        self.sum_abs_delta.reset()

    def __repr__(self):
        return f"_ExactBucket(count={self.count!r}, sum_delta={self.sum_delta!r}, sum_abs_delta={self.sum_abs_delta!r})"


class Session:
    """Ephemeral comparison ledger with O(1) incremental exact statistics.

    Pair mutations must go through pair(), load(), or reset() so incremental Watch/typed
    buckets and latest_pair() stay synchronized with pairs.
    """

    def __init__(self, camera_category=None, include_signal=False, *, ref_source=None):
        self.reset()
        self.camera_category = camera_category
        self.include_signal = bool(camera_category and include_signal)
        if ref_source is not None:
            self.ref_source = normalize_mac_ref_source(ref_source)[0]

    def reset(self):
        self.capture_start = self.capture_end = self.capture_summary = None
        self.camera_category = None
        self.include_signal = False
        self.ref_source = None
        self.windows = []
        self.pairs = []
        self.disputed = set()
        self.overlap = set()
        self.usable = self.early_usable = self.imports = 0
        self._watch = _ExactBucket()
        self._typed = _ExactBucket()
        self._latest_pair = None
        self._latest_dirty = False

    def append(self, result, offset, *, identity_epoch=None, active_distorting_effects=()):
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
        if bpm is not None and (isinstance(bpm, bool) or not math.isfinite(bpm)):
            bpm = None
        raw_ws = result.get("window_seconds")
        window_seconds = (
            int(raw_ws)
            if isinstance(raw_ws, (int, float)) and not isinstance(raw_ws, bool) and math.isfinite(raw_ws) and raw_ws > 0
            else None
        )
        short_win = (window_seconds is not None and window_seconds < 20) or ((end - start) < 19.95)
        early = bool(result.get("early", False)) or short_win
        masked = bool(result.get("masked", False))
        provisional = bool(result.get("provisional", False)) or early or masked
        clean_epoch = (
            int(identity_epoch)
            if isinstance(identity_epoch, int) and not isinstance(identity_epoch, bool) and identity_epoch >= 0
            else None
        )
        clean_effects = tuple(
            e for e in active_distorting_effects
            if isinstance(e, str) and e in ALLOWED_DISTORTING_EFFECTS
        )
        if bpm is not None:
            if early or masked or provisional:
                self.early_usable += 1
            else:
                self.usable += 1
        row = Window(
            start,
            end,
            bpm,
            early=early,
            masked=masked,
            provisional=provisional,
            window_seconds=window_seconds,
            identity_epoch=clean_epoch,
            active_distorting_effects=clean_effects,
        )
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
        if w.is_early_or_masked:
            return "Early provisional window"
        if w.observed == stamp:
            if w.watch == bpm:
                return "Duplicate Watch timestamp"
            # One sample, two values. Keep neither, whichever arrived first.
            old_delta = w.delta
            old_typed = w.typed
            self.disputed.add(stamp)
            self.pairs.remove(w)
            if w is self._latest_pair:
                self._latest_pair = None
                self._latest_dirty = True
            w.watch = w.observed = w.received = None
            w.source = w.delivery = ""
            (self._typed if old_typed else self._watch).remove(old_delta)
            return "Conflicting Watch BPM"
        # An export can cut times to whole seconds, which may move a copy one window over.
        if not typed and any(v.watch is not None and not v.typed and v.delivery != delivery
                             and abs(v.observed - stamp) < 1
                             for v in self.windows[max(0, i-2):i+3]):
            return "Repeats another source"
        if w.watch is not None and (typed or not w.typed):
            return "Window already paired"
        if w.watch is None:
            w.watch, w.observed, w.source, w.delivery = bpm, stamp, source, delivery
            self.pairs.append(w)
            if not self._latest_dirty and (self._latest_pair is None or w.end > self._latest_pair.end):
                self._latest_pair = w
            (self._typed if typed else self._watch).add(w.delta)
        else:
            # Watch sample replaces an earlier typed reading on the same window.
            self._typed.remove(w.delta)
            w.watch, w.observed, w.source, w.delivery = bpm, stamp, source, delivery
            self._watch.add(w.delta)
        if self.camera_category:
            w.received = received
        return "Paired"

    def stats(self):
        # A typed reading may copy a Watch sample at another time, so never pool the two.
        if self._watch.count:
            return self._watch.stats()
        if self._typed.count:
            return self._typed.stats()
        return (0, None, None)

    def typed_count(self):
        return self._typed.count

    def latest_pair(self):
        if self._latest_dirty:
            self._latest_pair = max(self.pairs, key=lambda w: w.end, default=None)
            self._latest_dirty = False
        return self._latest_pair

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
        with new_export(filename) as f:
            writer = csv.writer(f)
            writer.writerow(["window_start_utc", "window_end_utc", "timestamp_utc",
                             "camera_bpm", "watch_bpm", "camera_minus_watch_bpm", "source",
                             "provisional_because"])
            for w in sorted(self.pairs, key=lambda p: p.end):
                writer.writerow([utc(w.start), utc(w.end), utc(w.observed),
                                 w.camera, w.watch, w.delta, w.source, w.doubt])
