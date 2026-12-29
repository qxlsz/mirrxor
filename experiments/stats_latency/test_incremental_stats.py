"""Equality, adversarial edge-case, and 12-hour decisive tests for incremental stats.

Pure standard library. Uses only synthetic fixtures and a unique temporary directory
for CSV import/export checks. Zero changes to calibration semantics or production code.

Run with:
    python3.13 -m unittest -v experiments.stats_latency.test_incremental_stats
"""
from __future__ import annotations

import gc
from pathlib import Path
import random
import tempfile
import time
import tracemalloc
import unittest

from mac_app.session import MAX_LAG, TYPED, Session, utc

from .incremental import (
    BaselineFullSession,
    DirtyCacheSession,
    ExactIncrementalSession,
    ExactSum,
    IndexedExactIncrementalSession,
    NaiveFloatIncrementalSession,
    baseline_paint_summary,
    exact_reference_stats,
)

START = 1_800_000_000.0  # 2027-01-15 08:00 UTC

EXACT_CANDIDATES = (
    ("dirty_cache", DirtyCacheSession),
    ("exact_incremental", ExactIncrementalSession),
    ("indexed_exact_incremental", IndexedExactIncrementalSession),
)


def _window_result(end_rel: float, bpm: float | None) -> dict:
    return {
        "window_start": end_rel - 20.0,
        "window_end": end_rel,
        "bpm": bpm,
        "status": "accepted" if bpm is not None else "motion",
    }


def _assert_equal_sessions(
    test: unittest.TestCase,
    baseline: Session,
    candidate,
    *,
    label: str = "",
    check_exact_fsum: bool = True,
) -> None:
    base_stats, base_latest, base_typed = baseline_paint_summary(baseline)
    cand_stats, cand_latest, cand_typed = candidate.paint_summary()

    test.assertEqual(cand_stats, base_stats, f"{label}: stats() mismatch")
    test.assertEqual(candidate.stats(), base_stats, f"{label}: direct stats() mismatch")
    if check_exact_fsum:
        test.assertEqual(cand_stats, exact_reference_stats(baseline), f"{label}: math.fsum mismatch")

    test.assertEqual(cand_typed, base_typed, f"{label}: typed_count mismatch")
    test.assertEqual(candidate.typed_count(), base_typed, f"{label}: direct typed_count mismatch")

    if base_latest is None:
        test.assertIsNone(cand_latest, f"{label}: expected None latest_pair")
    else:
        test.assertIsNotNone(cand_latest, f"{label}: missing latest_pair")
        test.assertEqual(
            (cand_latest.start, cand_latest.end, cand_latest.camera, cand_latest.watch, cand_latest.observed, cand_latest.source, cand_latest.delivery),
            (base_latest.start, base_latest.end, base_latest.camera, base_latest.watch, base_latest.observed, base_latest.source, base_latest.delivery),
            f"{label}: latest_pair mismatch",
        )

    test.assertEqual(len(candidate.pairs), len(baseline.pairs), f"{label}: pairs len mismatch")
    test.assertEqual(candidate.usable, baseline.usable, f"{label}: usable mismatch")
    test.assertEqual(candidate.disputed, baseline.disputed, f"{label}: disputed mismatch")
    test.assertEqual(candidate.overlap, baseline.overlap, f"{label}: overlap mismatch")


def _write_csv(directory: Path, name: str, rows: list[tuple[float, float]]) -> Path:
    path = directory / name
    lines = ["timestamp_utc,bpm\n"]
    for stamp, bpm in rows:
        lines.append(f"{utc(stamp)},{bpm}\n")
    path.write_text("".join(lines), encoding="utf-8")
    return path


class ExactSumTests(unittest.TestCase):
    def test_exact_cancellation_under_extreme_scale_differences(self):
        acc = ExactSum()
        tiny = 1e-9
        acc.add(tiny)
        rng = random.Random(123)
        big = [250.0 + rng.random() * 0.1 for _ in range(5_000)]
        for x in big:
            acc.add(x)
        for x in big:
            acc.sub(x)
        self.assertEqual(acc.value(), tiny)
        self.assertLessEqual(len(acc._partials), 4)


class EdgeCaseEqualityTests(unittest.TestCase):
    def _make_pair_set(self):
        return Session(), [(name, cls()) for name, cls in EXACT_CANDIDATES]

    def _append_all(self, base, cands, end_rel: float, bpm: float | None):
        res = _window_result(end_rel, bpm)
        base.append(res, START)
        for _, c in cands:
            c.append(res, START)

    def _pair_all(self, base, cands, stamp: float, bpm: float, source: str, delivery: str = "", label: str = ""):
        expected = base.pair(stamp, bpm, source, delivery)
        for name, c in cands:
            actual = c.pair(stamp, bpm, source, delivery)
            self.assertEqual(actual, expected, f"{label} ({name}): pair() status mismatch")
            _assert_equal_sessions(self, base, c, label=f"{label} ({name})")
        return expected

    def test_delayed_arrivals_out_of_order_and_reverse_csv(self):
        base, cands = self._make_pair_set()
        for sec in range(20, 420):
            bpm = None if sec % 7 == 0 else 68.0 + (sec % 13) * 0.75
            self._append_all(base, cands, float(sec), bpm)

        # Out-of-order delayed relay arrivals spanning hundreds of seconds backwards and forwards.
        delayed = [
            (START + 399.6, 74.2),
            (START + 25.4, 70.1),
            (START + 210.5, 76.8),
            (START + 20.5, 69.3),
            (START + 350.2, 71.7),
            (START + 399.9, 75.0),  # Already paired window -> rejected
            (START + 21.0, 72.0),  # Abstained window (21 % 7 == 0 -> window_end=21 is None, wait 21.0 -> end=22)
        ]
        for idx, (stamp, bpm) in enumerate(delayed):
            self._pair_all(base, cands, stamp, bpm, "Relay", label=f"delayed-{idx}")

        # Delayed CSV batch imported after Stop in unsorted order.
        with tempfile.TemporaryDirectory(prefix="sprint-stats-delayed-") as tmp:
            csv_path = _write_csv(
                Path(tmp),
                "delayed.csv",
                [
                    (START + 100.3, 73.1),
                    (START + 100.8, 73.4),  # Closer to window end 101 -> CSV reverse sort picks 100.8 first
                    (START + 300.5, 78.2),
                    (START + 50.4, 67.9),
                    (START + 25.0, 70.1),  # Whole-second truncation duplicate of Relay 25.4
                ],
            )
            base_res = base.load(csv_path)
            for name, c in cands:
                self.assertEqual(c.load(csv_path), base_res, f"{name}: load() return mismatch")
                _assert_equal_sessions(self, base, c, label=f"delayed-csv ({name})")

    def test_duplicate_cancellation_same_source_and_whole_second_cross_source(self):
        base, cands = self._make_pair_set()
        for sec in range(20, 45):
            self._append_all(base, cands, sec + 0.2, 75.0 + (sec % 5) * 0.3)

        # Relay sample at 30.4 lands in window 31.2.
        self.assertEqual(self._pair_all(base, cands, START + 30.4, 72.5, "Relay", label="initial"), "Paired")
        # Exact duplicate from Relay and from CSV.
        self.assertEqual(
            self._pair_all(base, cands, START + 30.4, 72.5, "Relay", label="exact-dup-relay"),
            "Duplicate Watch timestamp",
        )
        self.assertEqual(
            self._pair_all(base, cands, START + 30.4, 72.5, "CSV", "CSV 1", label="exact-dup-csv"),
            "Duplicate Watch timestamp",
        )
        # Whole-second truncated copy (30.0) lands in adjacent window 30.2, within 1 s of 30.4 -> skipped.
        self.assertEqual(
            self._pair_all(base, cands, START + 30.0, 72.5, "CSV", "CSV 1", label="whole-sec-dup"),
            "Repeats another source",
        )
        # Same window with different timestamp (30.8) -> already paired.
        self.assertEqual(
            self._pair_all(base, cands, START + 30.8, 73.0, "Relay", label="window-paired"),
            "Window already paired",
        )
        # Outside tolerance, pending, and abstained windows.
        self._append_all(base, cands, 50.2, None)
        self.assertEqual(
            self._pair_all(base, cands, START + 47.0, 71.0, "Relay", label="outside-tol"),
            "Outside timing tolerance",
        )
        self.assertEqual(
            self._pair_all(base, cands, START + 49.5, 71.0, "Relay", label="abstained"),
            "Camera abstained",
        )
        self.assertEqual(
            self._pair_all(base, cands, START + 55.0, 71.0, "Relay", label="pending"),
            "Pending",
        )

    def test_conflicts_typed_overwrites_typed_conflicts_and_fallback(self):
        base, cands = self._make_pair_set()
        for sec in range(20, 40):
            self._append_all(base, cands, float(sec), 75.0 + (sec - 20) * 0.25)

        # 1. Start with typed-only readings.
        self.assertEqual(self._pair_all(base, cands, START + 24.5, 70.0, TYPED, label="typed-1"), "Paired")
        self.assertEqual(self._pair_all(base, cands, START + 29.5, 80.0, TYPED, label="typed-2"), "Paired")

        # 2. Watch sample arrives on a different window -> stats() switches from typed to Watch.
        self.assertEqual(self._pair_all(base, cands, START + 34.5, 73.0, "Relay", label="watch-1"), "Paired")

        # 3. Conflict cancels the ONLY Watch sample -> stats() MUST fall back cleanly to the 2 typed pairs!
        self.assertEqual(
            self._pair_all(base, cands, START + 34.5, 95.0, "CSV", "CSV 1", label="watch-1-conflict"),
            "Conflicting Watch BPM",
        )
        # Re-sending either value stays disputed and never mutates stats.
        self.assertEqual(
            self._pair_all(base, cands, START + 34.5, 73.0, "Relay", label="watch-1-disputed-retry"),
            "Conflicting Watch BPM",
        )

        # 4. Re-pair the SAME conflict-cleared window (end=35) with a distinct non-disputed timestamp!
        # Exercises IndexedExactIncrementalSession heap tie-breaking when the same Window re-enters.
        self.assertEqual(
            self._pair_all(base, cands, START + 34.8, 74.0, "Relay", label="watch-1-repaired"),
            "Paired",
        )

        # 5. Watch overwrites an existing typed pair on window 30 (end=30, stamp != 29.5).
        self.assertEqual(
            self._pair_all(base, cands, START + 29.6, 76.5, "Relay", label="watch-overwrites-typed"),
            "Paired",
        )

        # 6. Typed-stamp conflict: conflicting BPM at the EXACT timestamp of a remaining typed pair (24.5)!
        self.assertEqual(
            self._pair_all(base, cands, START + 24.5, 88.0, "Relay", label="typed-stamp-conflict"),
            "Conflicting Watch BPM",
        )

        # 7. Cancel remaining Watch pairs from highest end downwards to test cascading latest_pair recovery.
        self.assertEqual(
            self._pair_all(base, cands, START + 34.8, 99.0, "Relay", label="cancel-latest-1"),
            "Conflicting Watch BPM",
        )
        # Add a new pair while _latest_dirty is still pending (before reading latest_pair) in a fresh check:
        self.assertEqual(
            self._pair_all(base, cands, START + 29.6, 99.0, "Relay", label="cancel-latest-2-to-empty"),
            "Conflicting Watch BPM",
        )
        self.assertEqual(base.stats(), (0, None, None))

    def test_dirty_latest_pair_followed_by_new_insert_before_read(self):
        base = Session()
        cands = [(name, cls()) for name, cls in EXACT_CANDIDATES]
        for sec in range(20, 35):
            res = _window_result(float(sec), 72.0)
            base.append(res, START)
            for _, c in cands:
                c.append(res, START)

        for stamp, bpm in [(START + 25.5, 70.0), (START + 30.5, 71.0)]:
            base.pair(stamp, bpm, "Relay")
            for _, c in cands:
                c.pair(stamp, bpm, "Relay")

        # Cancel the highest-end pair (31.0), then insert a lower-end pair (28.0) BEFORE calling latest_pair().
        base.pair(START + 30.5, 99.0, "Relay")
        base.pair(START + 27.5, 73.0, "Relay")
        for name, c in cands:
            c.pair(START + 30.5, 99.0, "Relay")
            c.pair(START + 27.5, 73.0, "Relay")
            _assert_equal_sessions(self, base, c, label=f"dirty-latest-insert ({name})")

    def test_adversarial_catastrophic_cancellation_exposes_naive_float_drift(self):
        """Decisive numerical test: ExactIncremental matches baseline exactly; naive float64 drifts."""
        base = Session()
        exact = ExactIncrementalSession()
        indexed = IndexedExactIncrementalSession()
        dirty = DirtyCacheSession()
        naive = NaiveFloatIncrementalSession()
        all_sessions = [base, exact, indexed, dirty, naive]

        # Window 0: tiny delta = 1e-6; Windows 1..2000: large deltas (~175 BPM), later all cancelled!
        first_res = _window_result(20.0, 72.000001)
        for s in all_sessions:
            s.append(first_res, START)
            s.pair(START + 19.5, 72.0, "Relay")

        rng = random.Random(2026)
        large_stamps = []
        for idx in range(1, 2_001):
            end_rel = 20.0 + idx
            cam = 180.0 - rng.random() * 0.01
            wat = 5.0 + rng.random() * 0.01
            res = _window_result(end_rel, cam)
            stamp = START + end_rel - 0.5
            large_stamps.append((stamp, wat))
            for s in all_sessions:
                s.append(res, START)
                s.pair(stamp, wat, "Relay")

        # Cancel all 2,000 large pairs via conflicts, leaving ONLY window 0 (delta = 1e-6).
        for stamp, wat in large_stamps:
            conflict_bpm = wat + 10.0
            for s in all_sessions:
                s.pair(stamp, conflict_bpm, "Relay")

        base_stats = base.stats()
        self.assertEqual(exact.stats(), base_stats)
        self.assertEqual(indexed.stats(), base_stats)
        self.assertEqual(dirty.stats(), base_stats)
        self.assertEqual(exact.stats(), exact_reference_stats(base))

        # Naive float64 MUST drift away from exact equality under this cancellation!
        naive_n, naive_mae, naive_bias = naive.stats()
        self.assertEqual(naive_n, 1)
        self.assertNotEqual(naive_bias, base_stats[2], "Expected naive float64 to drift on cancellation")
        self.assertGreater(abs(naive_bias - base_stats[2]), 1e-12)

    def test_resets_stop_resume_and_session_boundaries(self):
        with tempfile.TemporaryDirectory(prefix="sprint-stats-boundaries-") as tmp:
            tmp_dir = Path(tmp)
            # Test both explicit reset() reuse and fresh-instance replacement across 4 sequential sessions.
            base = BaselineFullSession()
            cands = [(name, cls()) for name, cls in EXACT_CANDIDATES]

            for sess_idx in range(4):
                offset = START + sess_idx * 10_000.0
                # Segment 1 (before Stop)
                for sec in range(20, 80):
                    bpm = None if (sec + sess_idx) % 6 == 0 else 65.0 + ((sec * 3 + sess_idx) % 19) * 0.4
                    res = _window_result(float(sec), bpm)
                    base.append(res, offset)
                    for _, c in cands:
                        c.append(res, offset)
                for sec in range(25, 75, 5):
                    src = TYPED if (sec % 10 == 0 and sess_idx % 2 == 1) else "Relay"
                    bpm = 70.0 + (sec % 7) * 0.5
                    base.pair(offset + sec - 0.5, bpm, src)
                    for _, c in cands:
                        c.pair(offset + sec - 0.5, bpm, src)

                # Simulate Stop + post-stop CSV import (including duplicates and conflicts).
                csv_rows = [
                    (offset + 29.5, 71.2),
                    (offset + 34.5, 99.9),  # Conflicts with Relay at 34.5 when sess_idx even
                    (offset + 59.5, 68.4),
                ]
                csv_path = _write_csv(tmp_dir, f"sess_{sess_idx}.csv", csv_rows)
                base_load = base.load(csv_path)
                for name, c in cands:
                    self.assertEqual(c.load(csv_path), base_load)
                    _assert_equal_sessions(self, base, c, label=f"sess-{sess_idx}-post-csv ({name})")

                # Simulate Resume after a 30-second pause gap without reset.
                for sec in range(110, 140):
                    res = _window_result(float(sec), 74.0 + (sec % 5) * 0.2)
                    base.append(res, offset)
                    for _, c in cands:
                        c.append(res, offset)
                base.pair(offset + 120.5, 73.5, "Relay")
                for name, c in cands:
                    c.pair(offset + 120.5, 73.5, "Relay")
                    _assert_equal_sessions(self, base, c, label=f"sess-{sess_idx}-resumed ({name})")

                # Export byte-for-byte parity check across session boundary.
                base_exp = tmp_dir / f"exp_base_{sess_idx}.csv"
                base.export(base_exp)
                base_text = base_exp.read_text(encoding="utf-8")
                for name, c in cands:
                    cand_exp = tmp_dir / f"exp_{name}_{sess_idx}.csv"
                    c.export(cand_exp)
                    self.assertEqual(
                        cand_exp.read_text(encoding="utf-8"),
                        base_text,
                        f"sess-{sess_idx} ({name}): export CSV mismatch",
                    )

                # Reset (alternate in-place reset() and fresh instance creation).
                if sess_idx % 2 == 0:
                    base.reset()
                    for name, c in cands:
                        c.reset()
                        _assert_equal_sessions(self, base, c, label=f"sess-{sess_idx}-reset ({name})")
                else:
                    base = BaselineFullSession()
                    cands = [(name, cls()) for name, cls in EXACT_CANDIDATES]
                    for name, c in cands:
                        _assert_equal_sessions(self, base, c, label=f"sess-{sess_idx}-new ({name})")


class DifferentialFuzzTests(unittest.TestCase):
    def test_50_seed_randomized_differential_fuzz(self):
        """50 seeds x 1,000+ operations asserting exact step-by-step parity with mac_app.session.Session."""
        with tempfile.TemporaryDirectory(prefix="sprint-stats-fuzz-") as tmp:
            tmp_dir = Path(tmp)
            total_ops = 0
            for seed in range(50):
                rng = random.Random(10_000 + seed)
                base = BaselineFullSession()
                cands = [(name, cls()) for name, cls in EXACT_CANDIDATES]
                end_cursor = 20.0
                seen_stamps: list[tuple[float, float]] = []

                for step in range(400):
                    # Append 1-3 windows per step (occasionally skipping time or abstaining).
                    for _ in range(rng.randint(1, 3)):
                        end_cursor += rng.choice([1.0, 1.0, 1.0, 1.2, 2.5])
                        bpm = None if rng.random() < 0.18 else round(rng.uniform(48.0, 155.0), 3)
                        res = _window_result(end_cursor, bpm)
                        base.append(res, START)
                        for _, c in cands:
                            c.append(res, START)
                        total_ops += 1

                    # Perform 1-3 pairing operations (fresh, delayed, typed, duplicate, whole-sec, conflict).
                    for _ in range(rng.randint(1, 3)):
                        roll = rng.random()
                        if seen_stamps and roll < 0.18:
                            # Duplicate or conflict against an earlier timestamp.
                            stamp, prev_bpm = rng.choice(seen_stamps)
                            if rng.random() < 0.5:
                                bpm = prev_bpm  # Exact duplicate
                            else:
                                bpm = round(prev_bpm + rng.choice([-12.3, 15.7]), 3)  # Conflict!
                                bpm = max(30.0, min(240.0, bpm))
                            source = rng.choice(["Relay", "CSV", TYPED])
                            delivery = "CSV 99" if source == "CSV" else ""
                        elif seen_stamps and roll < 0.30:
                            # Whole-second truncated cross-source repeat.
                            stamp, prev_bpm = rng.choice(seen_stamps)
                            stamp = float(int(stamp))
                            bpm = prev_bpm
                            source = "CSV"
                            delivery = "CSV trunc"
                        elif roll < 0.45:
                            # Typed reading near latest or historical window.
                            target_end = rng.choice(base.windows).end
                            stamp = target_end - rng.uniform(0.05, 1.55)
                            bpm = round(rng.uniform(45.0, 160.0), 3)
                            source = TYPED
                            delivery = ""
                        else:
                            # Fresh or delayed Watch relay/CSV reading.
                            target_end = (
                                base.windows[-1].end
                                if rng.random() < 0.6
                                else rng.choice(base.windows).end
                            )
                            stamp = target_end - rng.uniform(-0.2, 2.0)  # Includes pending & outside tolerance
                            bpm = round(rng.uniform(45.0, 160.0), 3)
                            source = rng.choice(["Relay", "CSV"])
                            delivery = f"CSV {rng.randint(1, 3)}" if source == "CSV" else ""

                        seen_stamps.append((stamp, bpm))
                        expected_status = base.pair(stamp, bpm, source, delivery)
                        for name, c in cands:
                            actual_status = c.pair(stamp, bpm, source, delivery)
                            self.assertEqual(actual_status, expected_status, f"seed={seed} step={step} ({name})")
                        total_ops += 1

                    # Check parity every step.
                    for name, c in cands:
                        _assert_equal_sessions(self, base, c, label=f"seed={seed} step={step} ({name})")

                    # Periodic CSV batch import & mid-stream reset.
                    if step == 200 and seen_stamps:
                        sample_rows = rng.sample(seen_stamps, min(25, len(seen_stamps)))
                        csv_path = _write_csv(tmp_dir, f"fuzz_{seed}.csv", sample_rows)
                        expected_load = base.load(csv_path)
                        for name, c in cands:
                            self.assertEqual(c.load(csv_path), expected_load)
                            _assert_equal_sessions(self, base, c, label=f"seed={seed} csv ({name})")
                    elif step == 280 and seed % 5 == 0:
                        base.reset()
                        seen_stamps.clear()
                        end_cursor = 20.0
                        for name, c in cands:
                            c.reset()
                            _assert_equal_sessions(self, base, c, label=f"seed={seed} reset ({name})")

            self.assertGreater(total_ops, 50_000)


class Dense12HourDecisiveGateTests(unittest.TestCase):
    """Decisive 12-hour synthetic load test verifying equality, p99 paint latency, and O(1) memory."""

    def test_12h_dense_load_equality_speedup_and_memory_cap(self):
        windows_n = 43_200  # 12 hours at 1 Hz windows
        base = BaselineFullSession()
        dirty = DirtyCacheSession()
        exact = ExactIncrementalSession()

        gc.collect()
        tracemalloc.start()
        try:
            # Build identical 12-hour dense 1 Hz sessions (measured sequentially for clean heap accounting).
            def populate(sess):
                for sec in range(1, windows_n + 1):
                    accepted = sec % 5 != 0
                    bpm = 72.0 + (sec % 11) * 0.45 if accepted else None
                    sess.append(_window_result(20.0 + sec, bpm), START)
                    if sec % 600 == 1:
                        sess.pair(START + 20.0 + sec - 0.5, 74.0, TYPED)
                    else:
                        stamp = START + 20.0 + sec - 0.4
                        sess.pair(stamp, 73.0 + (sec % 7) * 0.3, "Relay")
                        if sec % 151 == 0 and accepted:
                            sess.pair(stamp, 99.0, "Relay")  # Conflict cancellation
                        elif sec % 97 == 0 and accepted:
                            sess.pair(stamp, 73.0 + (sec % 7) * 0.3, "CSV", "CSV 1")  # Duplicate

            gc.collect()
            t0_mem, _ = tracemalloc.get_traced_memory()
            populate(base)
            gc.collect()
            t1_mem, _ = tracemalloc.get_traced_memory()
            base_heap = t1_mem - t0_mem

            populate(dirty)
            gc.collect()
            t2_mem, _ = tracemalloc.get_traced_memory()

            populate(exact)
            gc.collect()
            t3_mem, _ = tracemalloc.get_traced_memory()
            exact_heap = t3_mem - t2_mem
        finally:
            tracemalloc.stop()

        self.assertEqual(len(base.windows), 43_200)
        self.assertGreater(len(base.pairs), 34_000)
        _assert_equal_sessions(self, base, dirty, label="12h-dirty")
        _assert_equal_sessions(self, base, exact, label="12h-exact")

        # Memory overhead of ExactIncrementalSession over BaselineFullSession must be tiny (< 64 KiB).
        extra_bytes = exact_heap - base_heap
        self.assertLess(
            extra_bytes,
            64 * 1024,
            f"ExactIncrementalSession heap overhead too large: {extra_bytes / 1024:.1f} KiB",
        )

        # Decisive 30 Hz paint + 1 Hz dense Watch arrival cadence (10 simulated seconds = 300 paints).
        def time_30hz_with_1hz_arrivals(sess) -> list[float]:
            times_ms = []
            for frame in range(300):
                if frame % 30 == 0:
                    sec = windows_n + 1 + (frame // 30)
                    sess.append(_window_result(20.0 + sec, 73.5), START)
                    sess.pair(START + 20.0 + sec - 0.4, 72.8, "Relay")
                t0 = time.perf_counter()
                sess.paint_summary()
                times_ms.append((time.perf_counter() - t0) * 1000.0)
            return sorted(times_ms)

        base_ms = time_30hz_with_1hz_arrivals(base)
        dirty_ms = time_30hz_with_1hz_arrivals(dirty)
        exact_ms = time_30hz_with_1hz_arrivals(exact)

        # Final post-cadence equality check!
        _assert_equal_sessions(self, base, dirty, label="12h-post-30hz-dirty")
        _assert_equal_sessions(self, base, exact, label="12h-post-30hz-exact")

        base_p50, base_p99 = base_ms[150], base_ms[297]
        dirty_p50, dirty_p99 = dirty_ms[150], dirty_ms[297]
        exact_p50, exact_p99 = exact_ms[150], exact_ms[297]

        # ExactIncremental eliminates BOTH median and p99 O(N) paint scans (>= 50x faster on p99).
        self.assertGreater(base_p50 / max(exact_p50, 1e-6), 50.0)
        self.assertGreater(base_p99 / max(exact_p99, 1e-6), 50.0)
        # DirtyCache improves p50 on clean frames, but STILL suffers O(N) p99 spikes (> 50x slower than ExactIncremental).
        self.assertGreater(dirty_p99 / max(exact_p99, 1e-6), 50.0)
        self.assertLess(exact_p99, 0.1, f"ExactIncremental p99 unexpectedly high: {exact_p99:.4f} ms")


class ProductionIsolationTests(unittest.TestCase):
    def test_no_production_or_calibration_dependency_on_experiment(self):
        repo = Path(__file__).resolve().parents[2]
        for folder in ("mac_app", "calibration"):
            for py_file in (repo / folder).glob("*.py"):
                text = py_file.read_text(encoding="utf-8")
                self.assertNotIn("stats_latency", text, f"Production file {py_file} imports experiment")
                self.assertNotIn("ExactIncrementalSession", text, f"Production file {py_file} references prototype")


if __name__ == "__main__":
    unittest.main()
