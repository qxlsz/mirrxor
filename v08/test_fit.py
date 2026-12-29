"""Synthetic checks only."""
import unittest

import numpy as np

import fit
import run


class Training(unittest.TestCase):
    def test_batch(self):
        x = run.patches(np.ones((600, 12, 3)))
        records = [(1, c, i, 90, x, None) for c in fit.train.CODECS for i in range(16)]
        a, b = fit.robust_batch(records)
        self.assertEqual(a.shape, (8192, 217))
        self.assertTrue(.079 < a[:7168, :-1].std() < .081)
        np.testing.assert_array_equal(a[:, -1], 1)
        np.testing.assert_array_equal(b[7168:], 0)
        self.assertGreater(a[7168:, :-1].std(), .4)
        np.testing.assert_array_equal(x[:, :-1], 0)
        for actual, repeat in zip((a, b), fit.robust_batch(records)):
            np.testing.assert_array_equal(actual, repeat)

    def test_export(self):
        blank = fit.predictions(None, None, None)
        self.assertEqual(blank, dict(v04=None, clean=None, robust=None, v08=None))
        row = dict(v04=61, clean=62, robust=63, v08=64)
        for key in fit.NAMES:
            trial = fit.trial(dict(windows=[row], controls=[row]), {}, key, 'a'*40)
            for table in ('windows', 'controls'):
                self.assertEqual(trial[table], [dict(v04=61, v07=row[key])])


if __name__ == '__main__':
    unittest.main()
