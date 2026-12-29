import unittest

import numpy as np

import candidate
from controls import fixture
from diagnose_peaks import PACKAGE
from fit_pairs import differences, fit
import pair_rank
import v04


class Pairs(unittest.TestCase):
    def test_labels_only_create_training_pairs(self):
        matrix = np.arange(6*32).reshape(-1, 32)
        rates = np.array([90, 93, 100, 101, 78, 85])
        result = list(differences(90, rates, matrix))
        np.testing.assert_array_equal(result, matrix[0]-matrix[[3, 4]])
        self.assertFalse(list(differences(140, rates, matrix)))
        self.assertFalse(list(differences(140, np.array([]), [])))

    def test_margin(self):
        rates = np.array([90, 110])
        features = np.array([[0., 0.], [1., 0.]])
        self.assertEqual(pair_rank.decide(rates, features, [.2, 0], .2), 90)
        self.assertEqual(pair_rank.decide(rates, features, [.21, 0], .2), 110)
        self.assertEqual(pair_rank.decide(rates, features, [-1, 0], 0.), 90)

    def test_base_parity(self):
        base = v04.load_model(PACKAGE/'checkpoint')
        for k in (60, 90, 120, 'smooth', 'white', 36, 186):
            rgb = fixture(4, k)
            inputs = candidate.features(rgb)
            expected = v04.estimate(inputs, base)['bpm']
            self.assertEqual(pair_rank.estimate(rgb, base, np.zeros(32), 0.), expected)
            rates, features = pair_rank.descriptors(inputs, pair_rank.analyze(rgb), base)
            self.assertTrue(np.isfinite(features).all())
            self.assertEqual(features.shape, (len(rates), 32))
            self.assertLessEqual(len(rates), 5)
            self.assertTrue(all(55 <= r <= 165 for r in rates))
            if expected is not None:
                self.assertEqual(rates[0], expected)

    def test_phase(self):
        rgb = fixture(123, 90)
        phase, short, _ = pair_rank.analyze(rgb)
        units = phase[:, 90-42, 0]
        self.assertGreater(abs((units/abs(units)).mean()), .95)
        self.assertTrue(np.all(abs(42+short[:, :, 0].argmax(1)-90) <= 3))

    def test_signed_solver(self):
        rng = np.random.default_rng(2)
        x = rng.normal(size=(200, 32))
        np.testing.assert_allclose(fit(x), -fit(-x), atol=1e-7)
        with self.assertRaises(ValueError):
            fit([])


if __name__ == '__main__':
    unittest.main()
