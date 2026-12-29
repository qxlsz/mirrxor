"""Synthetic tests only. Use PYTHONPATH=pulse from the repository root."""
import unittest

import numpy as np

import develop
import run


class TestPatches(unittest.TestCase):
    def test_order(self):
        rgb = np.full((600, 3, 2, 2, 3), 120.)
        rgb[:, 1, 0, 1, 1] += np.sin(np.arange(600)*2*np.pi/30)
        x = run.patches(rgb)
        self.assertEqual(x.shape, (200, 217))
        np.testing.assert_array_equal(x[:, -1], 1)
        active = np.flatnonzero(x[:, :-1].any(axis=0))
        np.testing.assert_array_equal(active, np.arange(90, 108))
        np.testing.assert_array_equal(x[:-1, 95], x[1:, 94])
        output = run.predict(x, run.initial())
        moved = run.patches(rgb[:, :, :, ::-1])
        self.assertFalse(np.allclose(output, run.predict(moved, run.initial())))

    def test_deterministic(self):
        for x, y in zip(run.synthetic(), run.synthetic()):
            np.testing.assert_array_equal(x, y)

    def test_participant_splits(self):
        held = []
        for k in range(5):
            outer, inner, validation = map(set, develop.split(k))
            self.assertTrue(inner and validation and inner.isdisjoint(validation))
            self.assertEqual(inner | validation, outer)
            held.extend(set(develop.FIT) - outer)
            self.assertTrue(all(r % 4 != k for r in outer))
        self.assertEqual(sorted(held), develop.FIT)

    def test_abstain(self):
        self.assertEqual(develop.predictions((None, None, .25), None, None),
                         dict(v04=None, v07=None))
        flat = run.patches(np.ones((600, 12, 3)))
        self.assertIsNone(develop.estimate(flat, run.initial(), .25))


if __name__ == '__main__':
    unittest.main()
