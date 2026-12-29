"""Generated unit fixtures only. Never read FIT or score locked controls."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import adapter as a


class Checks(unittest.TestCase):
    def test_direction(self):
        for offset in (-1.5, 0, 1.5):
            x = np.tile(np.cos(2*np.pi*(90+offset)*np.arange(200)/600)[:, None], (1, 217))
            np.testing.assert_allclose(a.phase(x, 90), offset/2, atol=.001)
            power = 100-(np.arange(200)-90-offset)**2
            self.assertEqual(a.interpolate(power, 90), a.shift(90, offset))
        self.assertEqual(a.interpolate(np.ones(200), 90), 90)

    def test_bounds(self):
        for p in range(55, 166):
            for d in (-100, -2, -1.5, 0, 1.5, 2, 100):
                q = a.shift(p, d)
                self.assertLessEqual(abs(q-p), 2)
                self.assertIn(q, range(55, 166))
        model = None, None
        self.assertEqual(a.predictions(model, None, None), (None,)*3)
        with patch.object(a.v04, 'estimate', return_value={'bpm': None}):
            self.assertEqual(a.predictions(model, object(), object()), (None,)*3)

    def test_exclusions(self):
        for outer in range(5):
            ranks = {r for r in a.FIT if r % 4 != outer}
            records = [(r, c, 0, 95, r, r) for r in sorted(ranks) for c in a.train.CODECS]

            def estimate(r, fitted):
                self.assertEqual(fitted, {i for i in ranks if i % 4 != r % 4})
                return {'bpm': 90}

            with patch.object(a, 'refit', lambda rows: {row[0] for row in rows}), \
                    patch.object(a.v04, 'estimate', estimate), \
                    patch.object(a, 'features', lambda x, b, p: x):
                rows = list(a.crossfit(records))
            self.assertEqual(sorted(rows), sorted((r[0], 1.) for r in records))

    def test_native_reload(self):
        rng = np.random.default_rng(10010)
        vals = rng.uniform(-.5, .5, (80, 7))
        records = list(zip(vals, vals[:, 0]))
        with patch.object(a, 'crossfit', return_value=records):
            x, y = a.batch([])
        np.testing.assert_array_equal(x[4096:, :-1], -x[:4096, :-1])
        np.testing.assert_array_equal(x[:, -1], 1)
        np.testing.assert_array_equal(y[4096:], -y[:4096])
        binary = a.ROOT/'v07'
        self.assertEqual(a.develop.digest(binary), a.BINARY)
        with TemporaryDirectory() as folder:
            stats = a.run.train(binary, x, y, a.run.initial(), Path(folder)/'test.npz')
        self.assertTrue(stats['reload'])


if __name__ == '__main__':
    unittest.main()
