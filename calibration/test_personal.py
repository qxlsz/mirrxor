"""Synthetic only. No device, network or personal data."""

import tempfile
import unittest
from pathlib import Path

from calibration.personal import DAY, PersonalCalibration


class PersonalTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / "profiles"
        self.p = self.profile()

    def profile(self, name="a", consent=True):
        return PersonalCalibration(self.path, name, opted_in=consent)

    def add(self, day, i, raw, label):
        end = day * DAY + 100 + 21 * i
        shown = self.p.observe(end - 20, end, raw, raw is not None)
        self.assertTrue(self.p.pair(str(end), end - .5, label, "watch"))
        return shown

    def train(self):
        for i in range(10):
            self.add(1, i, *[(60, 68), (100, 92)][i % 2])
        self.assertEqual(self.p.report()["mode"], "shadow")

    def validate(self, shift=0):
        for i in range(20):
            raw, label = [(60, 68), (100, 92)][i % 2]
            shown = self.add(2 + i // 7, i, raw, label + shift)
            self.assertEqual(shown, raw)

    def test_delay_timing_and_replay(self):
        for end in (100, 101, 120, 140, 160):
            self.p.observe(end - 20, end, 80, end != 100)
        p = self.profile()
        self.assertFalse(p.pair("late", 98.39, 90, "CSV"))
        self.assertTrue(p.pair("no-signal", 99.5, 90, "manual"))
        self.assertFalse(p.pair("overlap", 100, 90, "relay"))
        self.assertFalse(p.pair("no-signal", 119, 90, "relay"))
        self.assertTrue(p.pair("exact", 118.4, 90, "CSV"))
        self.assertFalse(p.pair("copy", 118.4, 90, "manual"))
        self.assertFalse(p.pair("future", 180, 90, "manual"))
        p.observe(161, 181, 88, True)
        self.assertFalse(p.pair("changed-id", 180, 90, "manual"))
        self.assertEqual(p.report()["train_n"], 1)
        with self.assertRaises(ValueError):
            p.observe(100, 120, 77, True)
        with self.assertRaises(ValueError):
            p.observe(180, 199, 77, True)
        with self.assertRaises(ValueError):
            p.pair("cam", 140, 75, "webcam")

    def test_off_identity_erase(self):
        off = self.profile("../someone", "yes")
        self.assertEqual(off.observe(0, 20, 77, True), 77)
        self.assertFalse(off.pair("x", 20, 76, "manual"))
        self.assertEqual(len(list(self.path.iterdir())), 1)
        self.train()
        self.assertEqual(self.profile("b").report()["train_n"], 0)
        off = self.profile(consent=False)
        self.assertEqual(off.report()["train_n"], 10)
        self.assertEqual(off.report()["mode"], "off")
        self.assertFalse(off.activate())
        self.assertEqual(next(self.path.iterdir()).stat().st_mode & 0o777, 0o600)
        off.erase()
        self.assertEqual(self.profile().report()["train_n"], 0)
        self.assertEqual(len(list(self.path.iterdir())), 2)

    def test_freeze_excludes_preexisting_and_same_day(self):
        for i in range(10):
            self.p.observe(80+i*20, 100+i*20, 70, True)
        self.p.observe(DAY+80, DAY+100, 70, True)
        for i in range(10):
            self.assertTrue(self.p.pair(str(i), 99+i*20, 75, "relay"))
        self.assertFalse(self.p.pair("old", DAY+99, 75, "manual"))
        self.p.observe(DAY+100, DAY+120, 70, True)
        self.assertFalse(self.p.pair("same", DAY+119, 75, "manual"))
        self.p.observe(2*DAY-10, 2*DAY+10, 70, True)
        self.assertFalse(self.p.pair("midnight", 2*DAY+9, 75, "manual"))
        self.assertEqual(self.p.report()["attempts"], 0)

    def test_missing_and_error_metrics(self):
        self.assertIsNone(self.add(0, 0, None, 70))
        self.assertIsNone(self.p.observe(100, 120, float("nan"), True))
        self.assertFalse(self.p.pair("missing", 120, None, "watch"))
        self.assertFalse(self.p.pair("bad", 120, float("inf"), "watch"))
        self.train()
        self.assertIsNone(self.add(2, 0, None, 70))
        self.add(2, 1, 60, 70)
        r = self.p.report()
        self.assertEqual((r["attempts"], r["test_n"], r["yield_rate"]), (2, 1, .5))
        self.assertEqual(r["metrics"]["raw"], dict(mae=10, large_errors=1))
        self.assertEqual(r["metrics"]["bias"]["mae"], 10)
        self.assertEqual(r["metrics"]["median"]["mae"], 10)
        self.assertAlmostEqual(r["metrics"]["corrected"]["mae"], 10 - 8/1.1)
        self.assertFalse(self.p.activate())

    def test_shadow_activation_limits_and_drift(self):
        self.train()
        self.validate()
        r = self.p.report()
        self.assertEqual((r["mode"], r["test_n"], r["test_days"]), ("eligible", 20, 3))
        self.assertTrue(self.p.activate())
        self.p = self.profile()
        self.assertIsNone(self.add(5, 0, None, 70))
        self.assertEqual(self.add(5, 1, 150, 150), 140)
        for i in range(2, 12):
            self.add(5, i, 60, 60)
        self.assertEqual(self.p.report()["mode"], "rollback")
        self.assertEqual(self.add(5, 12, 60, 60), 60)
        self.assertFalse(self.p.activate())

    def test_no_retry_after_failure(self):
        self.train()
        self.validate(20)
        self.assertEqual(self.p.report()["mode"], "rollback")
        for i in range(30):
            self.add(6, i, 60, 68)
        self.assertFalse(self.p.activate())

    def test_tie_with_bias_does_not_qualify(self):
        for i in range(10):
            self.add(1, i, 70, 76)
        for i in range(20):
            self.add(2 + i // 7, i, 80, 86)
        scores = self.p.report()["metrics"]
        self.assertEqual(scores["corrected"]["mae"], 0)
        self.assertEqual(scores["bias"]["mae"], 0)
        self.assertFalse(self.p.activate())

    def test_manual_rollback(self):
        self.train()
        self.validate()
        self.assertTrue(self.p.activate())
        self.p.rollback()
        self.assertEqual(self.profile().report()["mode"], "rollback")
        self.assertFalse(self.p.activate())

    def test_low_yield_fails_even_with_good_pairs(self):
        self.train()
        for i in range(6):
            self.add(2, i, None, 75)
        for i in range(20):
            self.add(2 + i // 7, i + 6, 60, 68)
        self.assertEqual(self.p.report()["mode"], "rollback")
        self.assertFalse(self.p.activate())

    def test_sparse_days_and_day_regression(self):
        self.train()
        for i in range(20):
            self.add(2, i, 60, 68)
        for day in (3, 4):
            for i in range(4):
                self.add(day, i, 60, 60)
        self.assertEqual(self.p.report()["mode"], "shadow")
        self.add(4, 4, 60, 60)
        for i in range(5):
            self.add(5, i, 60, 68)
        self.assertEqual(self.p.report()["mode"], "rollback")
