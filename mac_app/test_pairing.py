"""Can one Watch measurement be counted twice, or land in the wrong window?

Synthetic measurements on hand-moved clocks. Storage is in memory and fitting is an error.
Times are seconds after START. Run with python -m unittest mac_app.test_pairing.
"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from collections import Counter
from contextlib import closing, contextmanager
import csv
import io
from itertools import product
import math
from pathlib import Path
import random
import sqlite3
import tempfile
from threading import RLock
from unittest import TestCase
from unittest.mock import Mock, mock_open, patch

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from calibration.personal import SCHEMA, PersonalCalibration
from . import app as dashboard, charts, profile_ui
from .session import ExactSum, MAX_LAG, Session, TYPED, utc

START = 1_800_000_000.0  # 2027-01-15 08:00 UTC, far from midnight


class Clock:
    now = START

    def time(self):
        return self.now

    def monotonic(self):
        return self.now - START


class MemoryProfile(PersonalCalibration):
    """The real matching rules with storage in memory."""

    def __init__(self, test):
        self._user, self._enabled, self._lock = "synthetic", True, RLock()
        self._path = Mock()
        self._uri = f"file:pairing{id(self)}?mode=memory&cache=shared"
        self._keep = sqlite3.connect(self._uri, uri=True)  # The database lasts as long as one connection.
        self._keep.executescript(SCHEMA)
        test.addCleanup(self._keep.close)

    @contextmanager
    def _open(self):
        with closing(sqlite3.connect(self._uri, uri=True)) as db, db:
            yield db

    def _model(self, db, cutoff):
        raise AssertionError("These tests never fit")

    def rows(self, query):
        return self._keep.execute(query).fetchall()


class Desk:
    """The real dashboard, with camera, relay, files and clocks replaced."""

    def __init__(self, test, profile=None):
        self.clock = Clock()
        for module in (dashboard, charts):
            patcher = patch.object(module, "time", self.clock)
            patcher.start()
            test.addCleanup(patcher.stop)
        self.ui = dashboard.Dashboard()
        test.addCleanup(self.ui.close)
        self.ui.timer.stop()
        self.ui.profile = profile
        self.session = self.ui.session
        self.start()

    def start(self):
        ui = self.ui
        ui.proc, ui.offset, ui.started = Mock(), START, self.clock.monotonic()
        ui.reading_id, ui.last_frame = 0, None
        ui.receiver = Mock(status="connected")
        ui.receiver.poll.return_value = []

    def run(self, first, last, bpm=75.0):
        """Publish one 20-second window ending each second, as the decoder does."""
        while first <= last:
            self.clock.now, self.ui.last_frame = START + first, None
            self.ui.accept(dict(time=first, w=1, h=1, result=dict(
                window_start=first - 20, window_end=first, bpm=bpm, rois=[],
                reading_id=self.ui.reading_id + 1, status="accepted" if bpm else "motion")), bytes(3))
            self.ui.tick()
            first += 1

    def typed(self, at, bpm):
        self.clock.now = START + at
        self.ui.entry.setText(str(bpm))
        self.ui.edit_time = START + at
        self.ui.submit()

    def relay(self, at, *samples):
        self.clock.now = START + at
        self.ui.last_frame = self.clock.monotonic()
        self.ui.receiver.poll.return_value = [(START + t, float(bpm)) for t, bpm in samples]
        self.ui.tick()
        self.ui.receiver.poll.return_value = []

    def csv(self, *rows, whole_seconds=False):
        cut = int if whole_seconds else float
        text = "timestamp_utc,bpm\n" + "".join(f"{utc(START + cut(t))},{bpm}\n" for t, bpm in rows)
        file = Mock(**{"stat.return_value.st_size": len(text), "open.return_value": io.StringIO(text)})
        with (patch("mac_app.session.Path", return_value=file),
              patch.object(QFileDialog, "getOpenFileName", return_value=("watch.csv", ""))):
            self.ui.import_csv()

    def watch_times(self):
        """Watch timestamps now in the comparison, without typed readings."""
        return sorted(round(w.observed - START, 3) for w in self.session.pairs if not w.typed)


class Pairing(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])


class Reuse(Pairing):
    def test_one_sample_counts_once_whichever_sources_carry_it(self):
        sample = (30.4, 72)
        for name, second in [("exact copy", dict()), ("cut to whole seconds", dict(whole_seconds=True))]:
            with self.subTest(name, first="relay"):
                desk = Desk(self)
                desk.run(20.2, 30.2)
                desk.relay(30.6, sample)
                desk.run(31.2, 33.2)
                desk.ui.stop()
                for _ in range(2):
                    desk.csv(sample, **second)
                    self.assertIn("0 matched   ·   1 skipped", desk.ui.note)
                self.assertEqual(desk.watch_times(), [30.4])
            with self.subTest(name, first="CSV"):
                desk = Desk(self)
                desk.run(20.2, 33.2)
                desk.ui.stop()
                desk.csv(sample, **second)
                desk.start()
                desk.relay(60, sample)
                self.assertEqual(len(desk.watch_times()), 1)

    def test_typed_copies_never_join_the_samples_they_may_repeat(self):
        # One measurement, still on the Watch face 25 s later.
        for order in ("relay first", "typed first", "typed then CSV"):
            with self.subTest(order):
                desk = Desk(self)
                desk.run(20, 30)
                if order == "relay first":
                    desk.relay(30.6, (30.5, 72))
                desk.run(31, 55)
                desk.typed(55.5, 72)
                desk.run(56, 57)
                if order == "typed first":
                    desk.relay(58, (30.5, 72))
                elif order == "typed then CSV":
                    desk.ui.stop()
                    desk.csv((30.5, 72))
                self.assertEqual(len(desk.session.pairs), 2)
                self.assertEqual(desk.session.stats(), (1, 3, 3))

    def test_a_typed_reading_never_blocks_a_watch_sample(self):
        desk = Desk(self)
        desk.run(20, 30)
        desk.typed(30.1, 80)
        desk.run(31, 31)
        self.assertEqual(desk.session.stats(), (1, 5, -5))
        desk.relay(31.5, (30.5, 72))
        self.assertEqual((desk.watch_times(), len(desk.session.pairs)), ([30.5], 1))
        desk.typed(31.6, 81)
        desk.relay(31.7, (31.5, 73))
        desk.run(32, 32)
        self.assertEqual(desk.session.stats()[0], 2)

    def test_conflicting_bpm_keeps_neither_value(self):
        low, high = (30.5, 72), (30.5, 95)
        deliveries = {
            "one file": lambda d, a, b: d.csv(a, b),
            "two files": lambda d, a, b: (d.csv(a), d.csv(b)),
            "one relay poll": lambda d, a, b: (d.start(), d.relay(50, a, b)),
            "relay, then file": lambda d, a, b: (d.start(), d.relay(50, a), d.ui.stop(), d.csv(b)),
            "file, then relay": lambda d, a, b: (d.csv(a), d.start(), d.relay(50, b)),
        }
        for name, deliver in deliveries.items():
            for first, second in [(low, high), (high, low)]:
                with self.subTest(name, first=first[1]):
                    desk = Desk(self)
                    desk.run(20, 40)
                    desk.ui.stop()
                    deliver(desk, first, second)
                    self.assertEqual(desk.session.pairs, [])
                    self.assertRegex(desk.ui.note, "1 with conflicting BPM|Conflicting Watch BPM")
                    desk.csv(first)  # Sending one value again does not settle it.
                    self.assertEqual(desk.session.pairs, [])
                    desk.csv((31.5, 74))
                    self.assertEqual(desk.watch_times(), [31.5])

    def test_random_sessions_pair_one_to_one(self):
        repeated = paired = 0
        for seed in range(30):
            rng, desk = random.Random(seed), Desk(self)
            # Ground truth the app never sees: when each measurement was made.
            measured, t = {}, rng.uniform(15, 25)
            while t < 150:
                measured[round(t, 3)] = rng.randint(60, 90)
                t += rng.uniform(4, 30)
            events = [(t + rng.choice([rng.uniform(.1, 3), rng.uniform(16, 60)]), t)
                      for t in measured if rng.random() < .7]
            events += [(at, None) for at in (rng.uniform(25, 150) for _ in range(8))]
            for second in range(21, 215):
                for at, t in sorted(e for e in events if second - 1 <= e[0] < second):
                    if t is not None:
                        desk.relay(at, (t, measured[t]))
                    elif any(t < at for t in measured):  # The Watch face shows its last measurement.
                        desk.typed(at, measured[max(t for t in measured if t < at)])
                desk.run(second + .25, second + .25, rng.choice([None, 75.0, 75.0, 75.0]))
            desk.ui.stop()
            deliveries = Counter(t for _, t in events if t is not None)
            for whole in rng.sample([True, False], 2):
                rows = [(t, bpm) for t, bpm in measured.items() if rng.random() < .8]
                desk.csv(*rows, whole_seconds=whole)
                deliveries.update(t for t, _ in rows)
            repeated += sum(count > 1 for count in deliveries.values())
            samples = [w for w in desk.session.pairs if not w.typed]
            uses = Counter(min(measured, key=lambda t: abs(START + t - w.observed)) for w in samples)
            with self.subTest(seed=seed):
                self.assertLessEqual(max(uses.values()), 1)
                self.assertEqual(desk.session.stats()[0], len(samples))
                self.assertEqual(len({w.end for w in desk.session.pairs}), len(desk.session.pairs))
                self.assertTrue(all(0 < w.end - w.observed <= MAX_LAG for w in desk.session.pairs))
            paired += len(samples)
        # Enough repeats arrived, and enough pairs were made, for the limit to be tested.
        self.assertGreater(repeated, 100)
        self.assertGreater(paired, 100)

    def test_why_disjoint_windows_are_not_enough(self):
        # The profile's own rules reject a copy in an overlapping window, but accept the same
        # measurement typed 25 s later. Nothing in the reading reveals the repeat.
        profile = MemoryProfile(self)
        for end in range(20, 60):
            profile.observe(START + end - 20, START + end, 75, True)
        self.assertTrue(profile.pair("relay", START + 30.5, 72, "relay"))
        self.assertFalse(profile.pair("typed soon", START + 36.5, 72, "manual"))
        self.assertTrue(profile.pair("typed later", START + 55.5, 72, "manual"))
        self.assertEqual(profile.rows("SELECT count(label) FROM observations"), [(2,)])


class Timing(Pairing):
    def test_why_a_timestamp_is_not_enough(self):
        """Two histories leave the Mac the same record, but belong to different windows."""
        def record(measured, watch_ahead, delay):
            return measured + watch_ahead, measured + delay  # Watch timestamp, arrival

        for name, true, false in [
            ("late delivery, or a Watch clock 30 s slow", (40.5, 0, 31), (70.5, -30, 1)),
            ("fresh delivery, or a Watch clock 10 s fast", (70.5, 0, 1), (60.5, 10, 11)),
        ]:
            self.assertEqual(record(*true), record(*false))
            stamp, arrival = record(*true)
            for source in ("relay", "CSV"):
                with self.subTest(name, source=source):
                    profile = Mock(spec=PersonalCalibration)
                    desk = Desk(self, profile)
                    desk.run(20, int(arrival))
                    if source == "relay":
                        desk.relay(arrival, (stamp, 72))
                    else:
                        desk.ui.stop()
                        desk.csv((stamp, 72))
                    [pair] = desk.session.pairs
                    ends_after = [pair.end - START - measured for measured, _, _ in (true, false)]
                    self.assertTrue(0 < ends_after[0] <= MAX_LAG)
                    self.assertFalse(0 < ends_after[1] <= MAX_LAG)
                    self.assertTrue(pair.doubt)
                    profile.pair.assert_not_called()

    def test_no_current_source_reaches_the_profile(self):
        profile = MemoryProfile(self)
        desk = Desk(self, profile)
        desk.run(20, 60)
        desk.relay(60.6, (60.5, 72))  # Fresh
        desk.run(61, 62)
        desk.relay(62.5, (30.5, 71))  # Late
        desk.typed(62.6, 72)
        desk.run(63, 64)
        desk.ui.stop()
        desk.csv((45.5, 70), (50.5, 71), (50.5, 99))
        self.assertEqual(len(desk.session.pairs), 4)
        desk.ui.reset()
        desk.csv((45.5, 70))  # Only the saved windows remain to match.
        self.assertEqual(profile.rows("SELECT count(*), count(phase), count(label) FROM observations"),
                         [(45, 0, 0)])
        self.assertEqual(profile.rows("SELECT * FROM seen"), [])


class Consent(Pairing):
    def test_profile_sees_only_windows_recorded_while_it_is_on(self):
        profile = Mock(spec=PersonalCalibration)
        desk = Desk(self)
        desk.run(20, 30)
        desk.ui.stop()
        desk.ui.profile = profile
        desk.csv((25.5, 72))  # Belongs to a window from before opting in.
        profile.observe.assert_not_called()
        desk.start()
        desk.run(60, 65)
        desk.relay(65.5, (28.5, 71))
        desk.ui.stop()
        desk.ui.profile = None
        desk.start()
        desk.run(100, 105)
        self.assertEqual([call.args[1] - START for call in profile.observe.call_args_list],
                         [60, 61, 62, 63, 64, 65])
        profile.pair.assert_not_called()

    def test_stop_drops_a_reading_still_waiting_for_its_window(self):
        desk = Desk(self)
        desk.run(20, 30)
        desk.typed(30.5, 72)
        desk.ui.stop()
        desk.start()
        desk.run(31, 32)
        self.assertEqual(desk.session.pairs, [])

    def test_dialog_says_what_is_saved_and_holds_every_correction(self):
        report = dict(train_n=10, test_n=20, test_days=3, attempts=20, yield_rate=1.0, eligible=True,
                      metrics={k: dict(mae=1.0, large_errors=0) for k in ("raw", "corrected")})
        shown = []

        def show(box):
            shown.append((box.informativeText(), {b.text().replace("&", "") for b in box.buttons() if b.isEnabled()}))

        paused = "Personalize is paused", "nothing is saved", "stays on this Mac until you erase it"
        open_again = "No frames or Watch readings", "Training is paused"
        for hold, mode in product((True, False), ("eligible", "active")):
            desk = Desk(self, Mock(spec=PersonalCalibration, **{"report.return_value": dict(report, mode=mode)}))
            desk.ui.stop()
            with patch.object(QMessageBox, "exec", show), patch.object(profile_ui, "PAUSED", hold):
                profile_ui.settings(desk.ui)
            text, enabled = shown.pop()
            for phrase in (*(paused if hold else open_again), "cannot prove which",
                           "comparison and export only", "Erase it before training resumes"):
                self.assertIn(phrase, text)
            if hold:
                self.assertEqual(enabled, {"Turn off", "Erase profile", "Cancel"})
                self.assertFalse(desk.ui.active or desk.ui.profile)
        self.assertTrue(profile_ui.PAUSED)


class Provisional(Pairing):
    def test_every_view_and_export_says_so(self):
        desk = Desk(self)
        desk.run(20, 30)
        desk.relay(30.6, (30.5, 72))
        desk.run(31, 31)
        self.assertIn("Provisional", desk.ui.note)
        desk.typed(31.5, 73)
        desk.run(32, 32)
        desk.ui.stop()
        desk.csv((25.5, 74))
        self.assertIn("1 matched   ·   0 skipped   ·   Provisional", desk.ui.note)
        with patch.object(charts, "label") as label:
            desk.ui.grab()
        drawn = " | ".join(str(call.args[3]) for call in label.call_args_list)
        self.assertIn("2 provisional pairs (not accuracy)", drawn)
        self.assertEqual([text for text in drawn.split(" | ") if "accura" in text], [
            "RESEARCH ONLY   ·   May be inaccurate", "2 provisional pairs (not accuracy)", "Capture coverage (not accuracy)"])
        self.assertIn("1 typed left out", drawn)
        self.assertRegex(drawn, r"History .* Provisional")
        with patch("mac_app.session.open", mock_open(), create=True) as opened:
            desk.session.export("pairs.csv")
        text = "".join(call.args[0] for call in opened().write.call_args_list)
        reasons = {row["source"]: row["provisional_because"] for row in csv.DictReader(io.StringIO(text))}
        self.assertEqual(reasons, {
            "CSV": "Watch clock not checked against this Mac",
            "Relay": "Watch clock not checked against this Mac",
            TYPED: "typing time, may repeat a Watch sample"})


def _reference_linear_summary(session):
    """Reference linear-scan statistics using math.fsum() for bit-exact parity checks."""
    deltas = [p.delta for p in session.pairs if not p.typed] or [p.delta for p in session.pairs]
    if deltas:
        n = len(deltas)
        stats = (n, math.fsum(map(abs, deltas)) / n, math.fsum(deltas) / n)
    else:
        stats = (0, None, None)
    latest = max(session.pairs, key=lambda w: w.end, default=None)
    typed = sum(w.typed for w in session.pairs)
    return stats, latest, typed


def _win_res(end_rel, bpm):
    return {
        "window_start": end_rel - 20.0,
        "window_end": end_rel,
        "bpm": bpm,
        "status": "accepted" if bpm is not None else "motion",
    }


def _write_watch_csv(directory, name, rows):
    path = Path(directory) / name
    lines = ["timestamp_utc,bpm\n"]
    for stamp, bpm in rows:
        lines.append(f"{utc(stamp)},{bpm}\n")
    path.write_text("".join(lines), encoding="utf-8")
    return path


class IncrementalStatsParity(Pairing):
    """Prove exact Shewchuk-expansion parity between Session and a reference linear scan."""

    def _assert_parity(self, session, label=""):
        ref_stats, ref_latest, ref_typed = _reference_linear_summary(session)
        self.assertEqual(session.stats(), ref_stats, f"{label}: stats() mismatch")
        self.assertEqual(session.typed_count(), ref_typed, f"{label}: typed_count() mismatch")
        self.assertIs(session.latest_pair(), ref_latest, f"{label}: latest_pair() mismatch")

    def test_exact_sum_extreme_scale_cancellation(self):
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

    def test_adversarial_catastrophic_cancellation_matches_linear_scan(self):
        # Window 0 has delta = 1e-6; 2,000 large-delta pairs (~175 BPM) are added then cancelled.
        s = Session()
        naive_sum = 0.0
        s.append(_win_res(20.0, 72.000001), START)
        self.assertEqual(s.pair(START + 19.5, 72.0, "Relay"), "Paired")
        naive_sum += 72.000001 - 72.0

        rng = random.Random(2026)
        large = []
        for idx in range(1, 2_001):
            end_rel = 20.0 + idx
            cam = 180.0 - rng.random() * 0.01
            wat = 5.0 + rng.random() * 0.01
            s.append(_win_res(end_rel, cam), START)
            stamp = START + end_rel - 0.5
            self.assertEqual(s.pair(stamp, wat, "Relay"), "Paired")
            naive_sum += cam - wat
            large.append((stamp, wat, cam - wat))

        for stamp, wat, delta in large:
            self.assertEqual(s.pair(stamp, wat + 10.0, "Relay"), "Conflicting Watch BPM")
            naive_sum -= delta

        self._assert_parity(s, "catastrophic-cancel")
        self.assertEqual(s.stats()[0], 1)
        # Confirm this stream genuinely causes naive float64 accumulation to drift (>1e-12).
        self.assertGreater(abs(naive_sum - s.stats()[2]), 1e-12)

    def test_delayed_overwrites_conflicts_fallback_and_dirty_latest_insert(self):
        s = Session()
        for sec in range(20, 60):
            bpm = None if sec % 11 == 0 else 75.0 + (sec - 20) * 0.25
            s.append(_win_res(float(sec), bpm), START)

        # Typed-only baseline
        self.assertEqual(s.pair(START + 24.5, 70.0, TYPED), "Paired")
        self.assertEqual(s.pair(START + 29.5, 80.0, TYPED), "Paired")
        self._assert_parity(s, "typed-only")

        # Watch sample overrides stats bucket; cancelling it must fall back cleanly to typed.
        self.assertEqual(s.pair(START + 34.5, 73.0, "Relay"), "Paired")
        self._assert_parity(s, "watch-added")
        self.assertEqual(s.pair(START + 34.5, 95.0, "CSV", "CSV 1"), "Conflicting Watch BPM")
        self._assert_parity(s, "fallback-to-typed")
        self.assertEqual(s.pair(START + 34.5, 73.0, "Relay"), "Conflicting Watch BPM")
        self._assert_parity(s, "disputed-retry")

        # Re-pair the conflict-cleared window with a new timestamp; Watch overwrites typed window.
        self.assertEqual(s.pair(START + 34.8, 74.0, "Relay"), "Paired")
        self._assert_parity(s, "repaired-window")
        self.assertEqual(s.pair(START + 29.6, 76.5, "Relay"), "Paired")
        self._assert_parity(s, "watch-overwrites-typed")

        # Typed-stamp conflict removes typed bucket entry.
        self.assertEqual(s.pair(START + 24.5, 88.0, "Relay"), "Conflicting Watch BPM")
        self._assert_parity(s, "typed-stamp-conflict")

        # Cancel highest-end pair (35.0), then insert a lower-end pair (26.0) BEFORE calling latest_pair().
        self.assertEqual(s.pair(START + 34.8, 99.0, "Relay"), "Conflicting Watch BPM")
        self.assertEqual(s.pair(START + 25.5, 71.0, "Relay"), "Paired")
        self._assert_parity(s, "dirty-latest-then-insert")

        # Cancel remaining pairs down to empty.
        self.assertEqual(s.pair(START + 29.6, 99.0, "Relay"), "Conflicting Watch BPM")
        self.assertEqual(s.pair(START + 25.5, 99.0, "Relay"), "Conflicting Watch BPM")
        self._assert_parity(s, "empty-after-cancels")
        self.assertEqual(s.stats(), (0, None, None))

    def test_resets_csv_resume_and_charts_label_parity(self):
        with tempfile.TemporaryDirectory(prefix="pulse_stats_parity_") as tmp:
            desk = Desk(self)
            desk.run(20, 45, bpm=75.25)
            desk.typed(24.5, 71.0)
            desk.relay(30.6, (30.5, 72.5))
            desk.relay(35.6, (35.5, 74.0))
            desk.ui.stop()
            csv_path = _write_watch_csv(tmp, "delayed.csv", [
                (START + 29.5, 73.25),
                (START + 35.5, 99.0),  # Conflict cancels highest-end pair!
                (START + 25.5, 76.0),
            ])
            desk.session.load(csv_path)
            self._assert_parity(desk.session, "post-csv-cancel-latest")

            # Verify charts.draw() renders exact latest_pair, stats, and typed_count.
            with patch.object(charts, "label") as label:
                desk.ui.grab()
            drawn = " | ".join(str(call.args[3]) for call in label.call_args_list)
            ref_stats, ref_latest, ref_typed = _reference_linear_summary(desk.session)
            self.assertIn(f"{ref_stats[0]} provisional pairs", drawn)
            self.assertIn(f"MAE   {ref_stats[1]:.1f} BPM", drawn)
            self.assertIn(f"Bias   {ref_stats[2]:+.1f} BPM", drawn)
            self.assertIn(f"{ref_typed} typed left out", drawn)
            self.assertIn(charts.local(ref_latest.observed), drawn)

            # In-place reset() and Dashboard.reset() both clear cleanly and stay in parity.
            desk.session.reset()
            self._assert_parity(desk.session, "after-session-reset")
            self.assertEqual(desk.session.stats(), (0, None, None))
            desk.ui.reset()
            self._assert_parity(desk.ui.session, "after-ui-reset")

    def test_50_seed_randomized_differential_fuzz(self):
        """50 seeds x >1,000 ops asserting exact step-by-step parity against linear scan."""
        with tempfile.TemporaryDirectory(prefix="pulse_stats_fuzz_") as tmp:
            total_ops = 0
            for seed in range(50):
                rng = random.Random(10_000 + seed)
                s = Session()
                end_cursor = 20.0
                seen = []
                for step in range(400):
                    for _ in range(rng.randint(1, 3)):
                        end_cursor += rng.choice([1.0, 1.0, 1.0, 1.2, 2.5])
                        bpm = None if rng.random() < 0.18 else round(rng.uniform(48.0, 155.0), 3)
                        s.append(_win_res(end_cursor, bpm), START)
                        total_ops += 1
                    for _ in range(rng.randint(1, 3)):
                        roll = rng.random()
                        if seen and roll < 0.18:
                            stamp, prev_bpm = rng.choice(seen)
                            bpm = prev_bpm if rng.random() < 0.5 else max(
                                30.0, min(240.0, round(prev_bpm + rng.choice([-12.3, 15.7]), 3))
                            )
                            source = rng.choice(["Relay", "CSV", TYPED])
                            delivery = "CSV 99" if source == "CSV" else ""
                        elif seen and roll < 0.30:
                            stamp, prev_bpm = rng.choice(seen)
                            stamp = float(int(stamp))
                            bpm = prev_bpm
                            source, delivery = "CSV", "CSV trunc"
                        elif roll < 0.45:
                            target_end = rng.choice(s.windows).end
                            stamp = target_end - rng.uniform(0.05, 1.55)
                            bpm = round(rng.uniform(45.0, 160.0), 3)
                            source, delivery = TYPED, ""
                        else:
                            target_end = s.windows[-1].end if rng.random() < 0.6 else rng.choice(s.windows).end
                            stamp = target_end - rng.uniform(-0.2, 2.0)
                            bpm = round(rng.uniform(45.0, 160.0), 3)
                            source = rng.choice(["Relay", "CSV"])
                            delivery = f"CSV {rng.randint(1, 3)}" if source == "CSV" else ""
                        seen.append((stamp, bpm))
                        s.pair(stamp, bpm, source, delivery)
                        total_ops += 1
                    self._assert_parity(s, f"seed={seed} step={step}")

                    if step == 200 and seen:
                        rows = rng.sample(seen, min(25, len(seen)))
                        s.load(_write_watch_csv(tmp, f"fuzz_{seed}.csv", rows))
                        self._assert_parity(s, f"seed={seed} csv")
                    elif step == 280 and seed % 5 == 0:
                        s.reset()
                        seen.clear()
                        end_cursor = 20.0
                        self._assert_parity(s, f"seed={seed} reset")
            self.assertGreater(total_ops, 50_000)
