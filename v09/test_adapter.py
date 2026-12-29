import unittest
from unittest.mock import patch

import numpy as np

import adapter as a


class TestAdapter(unittest.TestCase):
    def setUp(self):
        self.x = a.run.patches(np.ones((600, 12, 3)))
        self.rows = [(1, 'avi', 0, 90, self.x, None),
                     (1, '28', 0, 90, self.x, None),
                     (2, '28', 0, 90, self.x, None),
                     (1, '43', 1, 90, self.x, None)]

    @patch.object(a.run, 'predict')
    @patch.object(a.prior, 'estimate')
    def test_mask_and_alignment(self, estimate, predict):
        wave = np.sin(np.arange(200)*.3*np.pi)
        predict.return_value = (3+2*wave)[:, None]
        for bpm in (None, 96, 84):
            estimate.return_value = bpm
            self.assertEqual(len(list(a.targets(self.rows, None))), 1)
        estimate.return_value = 95
        (_, clean), (_, target) = a.targets(self.rows, None)
        np.testing.assert_allclose(target, .5*(clean+wave), atol=1e-6)
        with self.assertRaises(ValueError):
            list(a.targets(self.rows+[(1, '43', 0, 91, self.x, None)], None))

    def test_negatives(self):
        rows = [(1, 'avi', j, 90, self.x, None) for j in range(48)]
        x, y = a.batch(rows, a.run.initial())
        self.assertEqual(x.shape, (8192, 217))
        self.assertEqual(y.shape, (8192, 1))
        np.testing.assert_array_equal(y[7168:], 0)
        self.assertGreater(x[7168:, :-1].std(), .4)

    @patch.object(a.v08.v04, 'estimate', return_value={'bpm': 80})
    def test_single_video(self, _):
        model = (None, dict(v08=a.run.initial(), v09=a.run.initial()),
                 dict(v08=.4, v09=.25))
        data = self.rows + [(1, '43', 0, 90, None, None)]
        rows = a.v08.paired(data, dict(fold1=model, fold2=model), [])['windows']
        self.assertEqual(rows[1]['v09'], a.prior.estimate(self.x, model[1]['v09'], .25))
        for key in ('v04', 'v08', 'v09'):
            self.assertIsNone(rows[-1][key])


if __name__ == '__main__':
    unittest.main()
