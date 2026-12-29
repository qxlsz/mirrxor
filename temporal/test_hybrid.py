import unittest
from unittest.mock import patch

import numpy as np

import hybrid as h
import nested


class HybridTest(unittest.TestCase):
    def test_threshold(self):
        items = [(90, 90, 110, 32), (90, 120, 90, 50)]
        self.assertEqual(min(nested.LEVELS, key=lambda t: nested.objective(items, t)), 45)
        self.assertIsNone(nested.apply(None, 90, 70, 45))
        self.assertEqual(nested.apply(90, None, 0, 45), 90)
        self.assertEqual(nested.apply(90, 110, 45, 45), 110)
        self.assertEqual(nested.apply(90, 110, 100, 100), 90)

    def test_nested(self):
        for outer in range(5):
            data = [(r, 'avi', 0, 90, True, True) for r in h.FIT if r % 4 != outer]
            def fake_fit(rows, excluded, start, path):
                self.assertIn(outer, excluded)
                self.assertEqual(len(excluded), 2)
                return (None, None), [r for r in h.FIT if r % 4 not in excluded]
            with patch.object(h, 'fit', side_effect=fake_fit) as fit, \
                    patch.object(h, 'predict', return_value=(90, None)) as predict:
                self.assertTrue(nested.select(data, outer, None)[0].endswith('-100'))
                self.assertEqual(fit.call_count, 4 if outer == 4 else 3)
                self.assertEqual(predict.call_count, len(data))

    def test_mask(self):
        for a in (None, 90):
            for t in (None, 80, 110):
                result = h.choose(a, t)
                self.assertEqual(result is None, a is None)
                if a:
                    self.assertEqual(result, t or a)

    def test_transitions(self):
        rows = [dict(label=90, v04=a, temporal=b, hybrid=h.choose(a, b),
                     structural=a is b is None)
                for a, b in [(79, 95), (80, 101), (85, 79), (None, None), (90, None)]]
        result = h.counts(rows)
        self.assertEqual(result['hybrid']['yield5'], 2/5)
        self.assertEqual(result['vs_single']['corrected'], 1)
        self.assertEqual(result['vs_single']['new'], 2)
        self.assertEqual(result['vs_single']['new_from_accurate'], 1)
        rows[-1]['hybrid'] = None
        with self.assertRaises(AssertionError):
            h.counts(rows)

    def test_folds(self):
        data = [(r, 'avi', 0, 90, True, True) for r in h.FIT]
        for k in range(5):
            with patch.object(h.train, 'fit') as base, patch.object(h.run, 'train'), \
                    patch.object(h.develop, 'batch', return_value=()) as batch, \
                    patch.object(h.run, 'load'), patch.object(h.v04, 'transform'):
                _, people = h.fit(data, {k}, None, None)
                for call in (base, batch):
                    self.assertEqual([r[0] for r in call.call_args[0][0]], people)
                self.assertEqual(people, [r for r in h.FIT if r % 4 != k])
        with self.assertRaises(ValueError):
            h.fit([(57,)], {0}, None, None)

    def test_digest(self):
        w = np.ones(1)
        digest = lambda code, a: h.provenance((a, (w, w)), [], code)['checkpoint_sha256']
        self.assertNotEqual(digest('a', w), digest('a', -w))
        self.assertNotEqual(digest('a', w), digest('b', w))
