"""Run from pulse/ after packaging."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

import candidate
from compare_expanded import synthetic
from compare_v04 import TEST, paired
from expand import ALL
from fit_v04 import FILES, PACKAGE
import v04


class PulseV04(unittest.TestCase):
    def test_split(self):
        self.assertEqual(TEST, list(range(49, 57)))
        self.assertFalse(set(ALL).intersection(TEST))

    def test_accounting(self):
        result = paired([(1, [None, None], ['gap+face', 'gap+face']),
                         (2, [-11, None], ['', 'weak_peak']),
                         (3, [None, 5], ['edge', '']),
                         (4, [10, -11], ['', '']),
                         (5, [12, 0], ['', ''])])
        self.assertEqual(result['v04']['abstentions'], {'gap+face': 1, 'weak_peak': 1})
        self.assertEqual(result['v04']['yield5'], .4)
        self.assertEqual(result['matched']['v04']['mae'], 5.5)
        self.assertEqual(result['prior_over10_outcomes'], {'weak_peak': 1, 'within5': 1})
        self.assertIsNone(result['lost']['mae'])
        self.assertEqual(result['gained']['within5'], 1)
        self.assertEqual(result['both_abstain'], 1)

    def test_controls(self):
        weights = v04.load_model(PACKAGE/'checkpoint')
        for kind in ('flat', 'white', 'smooth', 'shared', 'mix30', 'mix50', 'mix60',
                     36, 39, 186, 60, 90, 120):
            for seed in range(20):
                row = v04.estimate(candidate.features(synthetic(seed, kind)), weights)
                self.assertEqual(row['bpm'], kind if kind in (60, 90, 120) else None)
                self.assertEqual(row['pos_bpm'] is None, row['bpm'] is None)

    def test_package(self):
        for name in FILES:
            self.assertEqual(Path(name).read_bytes(), (PACKAGE/name).read_bytes())
        with self.assertRaises(ValueError):
            v04.load_model(Path('.private/expanded/checkpoint'))
        code = """
from controls import fixture
import candidate, v04, json
weights = v04.load_model()
print(json.dumps([v04.estimate(candidate.features(fixture(17, k)), weights)['bpm']
                  for k in (60, 90, 120, 'shared')]))
"""
        result = subprocess.check_output([sys.executable, '-E', '-c', code], cwd=PACKAGE)
        self.assertEqual(json.loads(result), [60, 90, 120, None])
        result = subprocess.run([sys.executable, 'v04.py', 'sample.avi'],
                                cwd=PACKAGE, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'--consent', result.stderr)
