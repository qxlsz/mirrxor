"""Synthetic checks. Run python3 -m unittest calibration.test_baseline."""

import unittest

from calibration.baseline import Window, fit


def history(n):
    return [Window("p", i // 20 + 1, i % 20, 70, 70 + i) for i in range(n)]


def model(rows, minutes):
    return fit(rows, participant="p", first_test_day=4, minutes=minutes)


class BaselineTests(unittest.TestCase):
    def test_zero_needs_no_labels(self):
        raw = model([], 0)
        self.assertEqual(raw.predict("p", 4, 83), 83)
        self.assertIsNone(raw.constant)
        self.assertEqual(raw, model(history(60), 0))

    def test_chronological_prefixes_and_short_budgets(self):
        for minutes, count in [(1, 2), (5, 10), (30, 60)]:
            with self.subTest(minutes=minutes):
                fitted = model(reversed(history(60)), minutes)
                self.assertEqual(fitted, model(history(count), minutes))
                self.assertEqual(fitted.constant, 70 + (count - 1) / 2)
                self.assertEqual(fitted.predict("p", 10, 80), 80 + (count - 1) / 2)
                with self.assertRaisesRegex(ValueError, "insufficient"):
                    model(history(count - 1), minutes)

    def test_median_resists_outlier(self):
        rows = history(9) + [Window("p", 1, 9, 70, 170)]
        self.assertEqual(model(rows, 5).constant, 74.5)

    def test_ridge_and_abstentions(self):
        rows = [Window("p", 1, 0, None, 120), Window("p", 1, 1, 90, None),
                Window("p", 1, 2, 60, 60), Window("p", 1, 3, 80, 100)]
        fitted = model(rows, 1)
        self.assertAlmostEqual(fitted.slope_adjustment, 200 / 600)
        self.assertAlmostEqual(fitted.predict("p", 4, 85), 100)
        self.assertIsNone(fitted.predict("p", 4, None))
        self.assertEqual(fitted.constant, 80)

    def test_future_day_boundary_for_every_budget(self):
        for minutes in (0, 1, 5, 30):
            with self.subTest(minutes=minutes):
                fitted = model(history(60), minutes)
                with self.assertRaises(ValueError):
                    fitted.predict("p", 3, 80)
                for day in (4, 10):
                    with self.assertRaises(ValueError):
                        model(history(60) + [Window("p", day, 0, 80, 90)], minutes)
                    self.assertIsNotNone(fitted.predict("p", day, 80))

    def test_identity_and_slot_checks(self):
        rows = history(2)
        with self.assertRaises(ValueError):
            model(rows + [Window("q", 2, 0, 80, 90)], 1)
        with self.assertRaises(ValueError):
            model(rows, 1).predict("q", 4, 80)
        with self.assertRaises(ValueError):
            model(rows + rows, 1)
        with self.assertRaises(ValueError):
            model(rows, 2)
