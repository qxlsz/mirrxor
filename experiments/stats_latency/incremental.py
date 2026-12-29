"""Prototype incremental provisional comparison statistics against mac_app.session.Session.

Scope:
- Pure-stdlib isolated prototype importing the unmodified mac_app.session.Session.
- Zero changes to calibration semantics or production mac_app integration.
- Benchmarks four designs on identical synthetic workloads:
  1. BaselineFullSession: unmodified mac_app.session.Session + charts.draw pair scans.
  2. DirtyCacheSession (closest alternative 1): lazy dirty-flag cache over full recomputation.
  3. NaiveFloatIncrementalSession (closest alternative 2): O(1) naive float64 running sums.
  4. ExactIncrementalSession (primary prototype): O(1) memory, Shewchuk exact float expansion
     for Watch and typed buckets, O(1) steady-state stats/latest_pair/typed_count.
  5. IndexedExactIncrementalSession (memory/conflict-storm variant): adds O(1) swap-pop
     conflict removal and lazy max-heap for O(log N) cancel-of-latest.
"""
from __future__ import annotations

from bisect import bisect_right
import heapq
import math

from mac_app.session import MAX_LAG, TYPED, Session, Window


def baseline_paint_summary(session: Session):
    """Execute the exact per-paint pair queries currently performed by charts.draw() + Session.stats()."""
    stats = session.stats()
    latest = max(session.pairs, key=lambda w: w.end, default=None)
    typed = sum(w.typed for w in session.pairs)
    return stats, latest, typed


def exact_reference_stats(session: Session):
    """Reference comparison statistics using math.fsum() for exact IEEE-754 rounding verification."""
    deltas = [p.delta for p in session.pairs if not p.typed] or [p.delta for p in session.pairs]
    if not deltas:
        return (0, None, None)
    n = len(deltas)
    return (n, math.fsum(map(abs, deltas)) / n, math.fsum(deltas) / n)


class ExactSum:
    """Shewchuk adaptive exact floating-point accumulator supporting signed add and sub.

    Maintains a short list of non-overlapping IEEE-754 float64 partials (typically 1-3 floats)
    so additions and cancellations lose zero bits regardless of arrival or cancellation order.
    """

    __slots__ = ("_partials", "_cached", "_dirty")

    def __init__(self) -> None:
        self._partials: list[float] = []
        self._cached: float = 0.0
        self._dirty: bool = False

    def add(self, x: float) -> None:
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

    def sub(self, x: float) -> None:
        self.add(-x)

    def value(self) -> float:
        if self._dirty:
            self._cached = math.fsum(self._partials) if self._partials else 0.0
            self._dirty = False
        return self._cached

    def reset(self) -> None:
        self._partials.clear()
        self._cached = 0.0
        self._dirty = False


class _ExactBucket:
    __slots__ = ("count", "sum_delta", "sum_abs_delta")

    def __init__(self) -> None:
        self.count: int = 0
        self.sum_delta = ExactSum()
        self.sum_abs_delta = ExactSum()

    def add(self, delta: float) -> None:
        self.count += 1
        self.sum_delta.add(delta)
        self.sum_abs_delta.add(abs(delta))

    def remove(self, delta: float) -> None:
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

    def reset(self) -> None:
        self.count = 0
        self.sum_delta.reset()
        self.sum_abs_delta.reset()


class _NaiveFloatBucket:
    """Naive float64 running-sum bucket (closest alternative 2; drifts on cancellation)."""

    __slots__ = ("count", "sum_delta", "sum_abs_delta")

    def __init__(self) -> None:
        self.count: int = 0
        self.sum_delta: float = 0.0
        self.sum_abs_delta: float = 0.0

    def add(self, delta: float) -> None:
        self.count += 1
        self.sum_delta += delta
        self.sum_abs_delta += abs(delta)

    def remove(self, delta: float) -> None:
        self.count -= 1
        if self.count == 0:
            self.sum_delta = 0.0
            self.sum_abs_delta = 0.0
        else:
            self.sum_delta -= delta
            self.sum_abs_delta -= abs(delta)

    def stats(self):
        n = self.count
        return (n, self.sum_abs_delta / n, self.sum_delta / n)

    def reset(self) -> None:
        self.count = 0
        self.sum_delta = 0.0
        self.sum_abs_delta = 0.0


class BaselineFullSession(Session):
    """Unmodified production Session with uniform helper interface for benchmarking."""

    def latest_pair(self) -> Window | None:
        return max(self.pairs, key=lambda w: w.end, default=None)

    def typed_count(self) -> int:
        return sum(w.typed for w in self.pairs)

    def paint_summary(self):
        return baseline_paint_summary(self)

    def reset(self) -> None:
        self.windows = []
        self.pairs = []
        self.disputed = set()
        self.overlap = set()
        self.usable = self.imports = 0


class DirtyCacheSession(Session):
    """Closest alternative 1: lazy dirty-flag cache over existing full recomputation.

    Preserves 100% of baseline Session.pair() and Session.stats() arithmetic, avoids
    recomputing on clean frames, but still pays full O(N) scan on the first read after
    every accepted pair or conflict cancellation.
    """

    def __init__(self) -> None:
        super().__init__()
        self._dirty: bool = False
        self._cached_stats = (0, None, None)
        self._cached_latest: Window | None = None
        self._cached_typed: int = 0

    def pair(self, stamp, bpm, source, delivery=""):
        status = super().pair(stamp, bpm, source, delivery)
        if status in ("Paired", "Conflicting Watch BPM"):
            self._dirty = True
        return status

    def _refresh(self) -> None:
        if self._dirty:
            self._cached_stats = super().stats()
            self._cached_latest = max(self.pairs, key=lambda w: w.end, default=None)
            self._cached_typed = sum(w.typed for w in self.pairs)
            self._dirty = False

    def stats(self):
        self._refresh()
        return self._cached_stats

    def latest_pair(self) -> Window | None:
        self._refresh()
        return self._cached_latest

    def typed_count(self) -> int:
        self._refresh()
        return self._cached_typed

    def paint_summary(self):
        self._refresh()
        return self._cached_stats, self._cached_latest, self._cached_typed

    def reset(self) -> None:
        self.windows = []
        self.pairs = []
        self.disputed = set()
        self.overlap = set()
        self.usable = self.imports = 0
        self._dirty = False
        self._cached_stats = (0, None, None)
        self._cached_latest = None
        self._cached_typed = 0


class _BaseIncrementalSession(Session):
    """Shared O(1)-memory incremental session mechanics parameterized by bucket accumulator."""

    _bucket_cls = _ExactBucket

    def __init__(self) -> None:
        super().__init__()
        self._watch = self._bucket_cls()
        self._typed = self._bucket_cls()
        self._latest_pair: Window | None = None
        self._latest_dirty: bool = False

    def _on_conflict_remove(self, w: Window) -> None:
        self.pairs.remove(w)
        if w is self._latest_pair:
            self._latest_pair = None
            self._latest_dirty = True

    def _on_new_pair(self, w: Window) -> None:
        self.pairs.append(w)
        if not self._latest_dirty and (self._latest_pair is None or w.end > self._latest_pair.end):
            self._latest_pair = w

    def pair(self, stamp, bpm, source, delivery=""):
        """Place one reading for comparison only, maintaining incremental statistics."""
        if not 0 < bpm <= 300:
            raise ValueError("Invalid Watch BPM")
        if stamp in self.disputed:
            return "Conflicting Watch BPM"
        typed, delivery = source == TYPED, delivery or source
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
            old_delta = w.delta
            old_typed = w.typed
            self.disputed.add(stamp)
            self._on_conflict_remove(w)
            w.watch = w.observed = None
            w.source = w.delivery = ""
            if old_typed:
                self._typed.remove(old_delta)
            else:
                self._watch.remove(old_delta)
            return "Conflicting Watch BPM"
        if not typed and any(
            v.watch is not None
            and not v.typed
            and v.delivery != delivery
            and abs(v.observed - stamp) < 1
            for v in self.windows[max(0, i - 2) : i + 3]
        ):
            return "Repeats another source"
        if w.watch is not None and (typed or not w.typed):
            return "Window already paired"
        if w.watch is None:
            w.watch, w.observed, w.source, w.delivery = bpm, stamp, source, delivery
            self._on_new_pair(w)
            if typed:
                self._typed.add(w.delta)
            else:
                self._watch.add(w.delta)
        else:
            # Watch sample replaces an earlier typed reading on the same window.
            old_delta = w.delta
            self._typed.remove(old_delta)
            w.watch, w.observed, w.source, w.delivery = bpm, stamp, source, delivery
            self._watch.add(w.delta)
        return "Paired"

    def stats(self):
        if self._watch.count:
            return self._watch.stats()
        if self._typed.count:
            return self._typed.stats()
        return (0, None, None)

    def typed_count(self) -> int:
        return self._typed.count

    def latest_pair(self) -> Window | None:
        if self._latest_dirty:
            self._latest_pair = max(self.pairs, key=lambda w: w.end, default=None)
            self._latest_dirty = False
        return self._latest_pair

    def paint_summary(self):
        return self.stats(), self.latest_pair(), self._typed.count

    def reset(self) -> None:
        self.windows = []
        self.pairs = []
        self.disputed = set()
        self.overlap = set()
        self.usable = self.imports = 0
        self._watch.reset()
        self._typed.reset()
        self._latest_pair = None
        self._latest_dirty = False


class ExactIncrementalSession(_BaseIncrementalSession):
    """Primary prototype: O(1) memory, Shewchuk exact incremental Watch/typed statistics."""

    _bucket_cls = _ExactBucket


class NaiveFloatIncrementalSession(_BaseIncrementalSession):
    """Closest alternative 2: O(1) memory, naive float64 sums (for drift comparison)."""

    _bucket_cls = _NaiveFloatBucket


class IndexedExactIncrementalSession(ExactIncrementalSession):
    """O(N)-indexed variant: O(1) swap-pop conflict removal + lazy max-heap for latest_pair.

    Trades extra O(N) index/heap memory for O(1) conflict removal and amortized O(log N)
    recovery when a conflict removes the highest-end paired window.
    """

    def __init__(self) -> None:
        super().__init__()
        self._pair_index: dict[float, int] = {}
        self._end_heap: list[tuple[float, int, Window]] = []
        self._heap_seq: int = 0

    def _on_new_pair(self, w: Window) -> None:
        idx = len(self.pairs)
        self.pairs.append(w)
        self._pair_index[w.end] = idx
        self._heap_seq += 1
        heapq.heappush(self._end_heap, (-w.end, self._heap_seq, w))
        if not self._latest_dirty and (self._latest_pair is None or w.end > self._latest_pair.end):
            self._latest_pair = w

    def _on_conflict_remove(self, w: Window) -> None:
        idx = self._pair_index.pop(w.end)
        last = self.pairs.pop()
        if idx < len(self.pairs):
            self.pairs[idx] = last
            self._pair_index[last.end] = idx
        if w is self._latest_pair:
            self._latest_pair = None
            self._latest_dirty = True

    def latest_pair(self) -> Window | None:
        if self._latest_dirty:
            heap = self._end_heap
            while heap:
                _, _, candidate = heap[0]
                if candidate.watch is not None:
                    self._latest_pair = candidate
                    self._latest_dirty = False
                    return candidate
                heapq.heappop(heap)
            self._latest_pair = None
            self._latest_dirty = False
        return self._latest_pair

    def reset(self) -> None:
        super().reset()
        self._pair_index.clear()
        self._end_heap.clear()
        self._heap_seq = 0
