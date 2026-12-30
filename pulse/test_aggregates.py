"""Public regression checks independent of private checkpoints or MCD."""
import json
from pathlib import Path
import unittest

DATA = json.loads(Path(__file__).with_name('expanded-results.json').read_text())


class AggregateTests(unittest.TestCase):
    def test_denominators(self):
        for group, n in [('fresh', 64), ('replay', 80)]:
            for result in DATA[group].values():
                for model in ('prior', 'candidate'):
                    row = result[model]
                    self.assertEqual(row['total'], n)
                    self.assertEqual(row['coverage'], row['accepted']/n)
                    self.assertEqual(row['yield5'], row['within5']/n)
                    self.assertLessEqual(row['within5'] + row['over10'], row['accepted'])
                    self.assertLessEqual(result['matched'], row['accepted'])
                    if row['accepted'] <= 1:
                        self.assertIsNone(row['mae'])

    def test_prior_replay(self):
        for codec, accepted, good in [('avi', 38, 36), ('28', 17, 13), ('43', 1, 0)]:
            row = DATA['replay'][codec]['prior']
            self.assertEqual((row['accepted'], row['within5']), (accepted, good))
        self.assertEqual(DATA['replay_controls']['shared']['prior']['accepted'], 21)

    def test_noise_and_positive_controls(self):
        for group in ('fresh_controls', 'replay_controls'):
            for kind, result in DATA[group].items():
                row = result['candidate']
                self.assertEqual(row['total'], 100)
                if kind in ('60', '90', '120'):
                    self.assertEqual((row['accepted'], row['mae']), (100, 0))
                else:
                    self.assertLess(row['accepted'], 5)
