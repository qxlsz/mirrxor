"""Run with the private candidate package present."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

import candidate
from compare_expanded import PACKAGE, summarize, synthetic
from expand import ALL, FIT, FRESH, REPLAY
import pulse


class Expanded(unittest.TestCase):
    def test_groups(self):
        self.assertEqual(len(set(ALL)), 46)
        self.assertEqual((len(FIT), len(FRESH), len(REPLAY)), (28, 8, 10))
        self.assertEqual(FRESH, list(range(41, 49)))

    def test_metrics(self):
        self.assertEqual(summarize([None, -5, 10, -11]), dict(
            total=4, accepted=3, coverage=.75, within5=1, yield5=.25, mae=26/3, over10=1))
        self.assertIsNone(summarize([None])['mae'])

    def test_controls(self):
        weights = pulse.load_model(PACKAGE/'checkpoint')
        for kind in ('shared', 'smooth', 'white', 'flat', 'mix30', 'mix50', 'mix60',
                     36, 39, 186, 60, 90, 120):
            for seed in range(20):
                x = candidate.features(synthetic(seed, kind))
                row = candidate.estimate(x, weights)
                self.assertEqual(row['bpm'], kind if kind in (60, 90, 120) else None)
                self.assertEqual(row['pos_bpm'] is None, row['bpm'] is None)

    def test_reload(self):
        for name in ('candidate.py', 'video.py', 'pulse.py', 'controls.py'):
            self.assertEqual(Path(name).read_bytes(), (PACKAGE/name).read_bytes())
        code = """
from controls import fixture
import candidate, pulse, json
weights = pulse.load_model(pulse.HERE/'checkpoint')
print(json.dumps([candidate.estimate(candidate.features(fixture(17, k)), weights)
                  for k in (60, 90, 120, 'shared')]))
"""
        rows = json.loads(subprocess.check_output([sys.executable, '-E', '-c', code], cwd=PACKAGE))
        self.assertEqual([r['bpm'] for r in rows], [60, 90, 120, None])
        result = subprocess.run([sys.executable, 'candidate.py', 'sample.avi'],
                                cwd=PACKAGE, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'--consent', result.stderr)


if __name__ == '__main__':
    unittest.main()
