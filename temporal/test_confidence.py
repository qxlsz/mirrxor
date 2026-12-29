import hashlib
import unittest
from unittest.mock import patch

import numpy as np

import confidence as c


class ConfidenceTest(unittest.TestCase):
    def test_threshold(self):
        self.assertEqual(c.select([]), np.inf)
        self.assertEqual(c.select([(.99, 11), (.99, 0)]), np.inf)
        self.assertEqual(c.select([(.99, 5), (.98, 10)]), .99)
        self.assertEqual(c.select([(.94, 11), (.96, 5), (.99, 2)]), .95)

    def test_logistic(self):
        predict = c.logistic([(np.array([j, 1]), j > 0) for j in range(-5, 6) if j])
        self.assertLess(predict([-1, 1]), .5)
        self.assertGreater(predict([1, 1]), .5)

    def test_hard_exclusions(self):
        self.assertEqual(c.observe(None, None), (None, False, None))
        values = [90, 89, .02, .1, .6, .8, .2, .4, .2, .3, 90, .2, .6]

        def observe(idx, value):
            data = values.copy()
            data[idx] = value
            with patch.object(c.v04, 'diagnostics', return_value=(data, .4, .2)):
                return c.observe(1, None)

        for idx, value in [(2, 0), (10, 36), (3, 0), (0, 54), (12, .2), (4, .91)]:
            _, accepted, e = observe(idx, value)
            self.assertFalse(accepted)
            self.assertIsNone(e)
        self.assertTrue(observe(0, 90)[1])
        self.assertIsNotNone(observe(7, .05)[2])

    def test_nested_exclusion(self):
        rows = [(r, codec, 0, 90, r, []) for r in range(8) for codec in c.CODECS]
        calls = []

        def ranker(subset, binary):
            groups = frozenset(r % 4 for r, *_ in subset)
            self.assertEqual(subset, [row for row in rows if row[0] % 4 in groups])
            calls.append(groups)
            return groups

        def observe(rank, groups):
            self.assertNotIn(rank % 4, groups)
            return 90, False, (rank % 4, groups)

        def logistic(samples):
            training = frozenset(g for (g, _), _ in samples)
            for (g, groups), _ in samples:
                self.assertEqual(groups, training-{g})

            def score(e):
                self.assertEqual(e[1], training)
                self.assertNotIn(e[0], training)
                return .99
            return score

        with patch.object(c, 'transformed', list), patch.object(c, 'blood_fit', ranker), \
                patch.object(c, 'observe', observe), patch.object(c, 'logistic', logistic), \
                patch.object(c, 'save', return_value=b''), \
                patch.object(c, 'BASE', hashlib.sha256(b'').hexdigest()):
            results, models = c.pipeline(rows, None)
        self.assertEqual(len(set(calls)), 15)
        self.assertEqual(len(models), 5)
        self.assertEqual(c.counts(results)['additions']['within5'], 24)

    def test_paired_counts(self):
        rows = [('28', None, False, False, False), ('28', 2, True, True, False),
                ('28', 5, False, False, False), ('28', 11, False, True, True)]
        stats = c.counts(rows)
        self.assertEqual(stats['structural'], 1)
        self.assertEqual(stats['withheld_hits'], 1)
        self.assertEqual(stats['eligible_hits'], 0)
        self.assertEqual(stats['candidate'], dict(accepted=2, within5=1, over10=1))

    def test_published_stop(self):
        import json
        from pathlib import Path

        data = json.loads(Path(__file__).with_name('confidence-counts.json').read_text())
        self.assertFalse(data['passed'])
        self.assertEqual(data['disabled_outer'], 4)
        self.assertTrue(data['disabled_full'])
        self.assertEqual(set(data['encodes']), set(c.CODECS))
        for group in [data['pooled'], *data['encodes'].values()]:
            self.assertEqual(group['candidate'], group['baseline'])
            self.assertEqual(group['additions']['accepted'], 0)
            self.assertEqual(group['scheduled'], group['structural'] +
                             group['usable_withheld'] + group['baseline']['accepted'])
        self.assertEqual(set(data['controls']), set(map(str, c.KINDS)))
        for kind in c.KINDS:
            for name, n in [('outer', 400), ('full', 100)]:
                hits = n if kind in (60, 90, 120) else 0
                self.assertEqual(data['controls'][str(kind)][name],
                                 dict(attempts=n, baseline=hits, candidate=hits,
                                      baseline_failures=0, failures=0))
