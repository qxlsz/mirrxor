import unittest
from unittest.mock import patch

import empd_batch2 as batch


class SecondBatch(unittest.TestCase):
    def test_prior_lock_and_stop(self):
        people = list(range(15)) + list(range(13)) + [15]
        people += [1, 4, 15] + list(range(16, 40))
        records = [(p+1, i) for i, p in enumerate(people)]
        expected = batch.digest(list(range(4, 15)) + [28])

        def stream():
            yield from records
            self.fail('Read past the batch')

        with patch.object(batch.first, 'LOCK', expected):
            self.assertEqual(batch.select(stream()), list(range(32, 56)))
            with self.assertRaisesRegex(ValueError, 'Incomplete'):
                batch.select(records[:-1])
        with self.assertRaisesRegex(ValueError, 'First batch'):
            batch.select(records)

    def test_lock_before_scoring(self):
        with self.assertRaisesRegex(ValueError, 'Second batch'):
            batch.evaluate(list(range(24)), None)

    def test_wilson(self):
        self.assertEqual(batch.wilson(0, 24), [0, .13798])
        self.assertEqual(batch.wilson(24, 24), [.86202, 1])
        self.assertEqual(batch.wilson(12, 24), [.31427, .68573])
        self.assertIsNone(batch.wilson(0, 0))

    def test_rejections_and_pairing(self):
        both = ((0, 11), ([], []))
        reject = ((None, 5), (['face', 'gap', 'face'], []))
        rare = ((None, None), (['motion'], ['cut']))
        rows = [(both, reject)]*3 + [(rare, both)]
        result = batch.summarize(rows)
        self.assertEqual(result['source']['paired']['mae'], dict(single=0, pos=11))
        self.assertEqual(result['source']['pos']['over10'], 3)
        self.assertIsNone(result['crf28']['paired']['mae']['single'])
        self.assertEqual(result['crf28']['single']['reasons_n_ge_3'], dict(face=3, gap=3))
        self.assertEqual(result['source']['single']['reasons_n_ge_3'], {})
        self.assertEqual(result['crf28']['pos']['within5_ci95'], batch.wilson(3, 4))
        with self.assertRaises(ValueError):
            batch.summarize([(both, ((None, 1), ([], [])))])
