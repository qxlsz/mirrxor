import json
from pathlib import Path
import subprocess
import sys
import unittest

import candidate
from controls import fixture
from context_v04 import sequence, SETTINGS
from fit_v04 import PACKAGE
import v04


class Context(unittest.TestCase):
    def test_no_self_support(self):
        x = candidate.features(fixture(21, 90))
        y = candidate.features(fixture(22, 120))
        w = v04.load_model(PACKAGE/'checkpoint')
        rows = list(sequence([x, None, y, y], w, SETTINGS))
        self.assertEqual(rows[0]['reasons'], ['no_corroboration'])
        self.assertIsNone(rows[1])
        self.assertEqual([r['bpm'] for r in rows[2:]], [120, 120])

    def test_reload(self):
        self.assertEqual(Path('context_v04.py').read_bytes(), (PACKAGE/'context_v04.py').read_bytes())
        code = """
from controls import fixture
import candidate, v04, json
from context_v04 import sequence, SETTINGS
x = [candidate.features(fixture(s, k)) for k in (60, 90, 120, 'shared') for s in range(2)]
print(json.dumps([p['bpm'] for p in sequence(x, v04.load_model(), SETTINGS)]))
"""
        result = subprocess.check_output([sys.executable, '-E', '-c', code], cwd=PACKAGE)
        self.assertEqual(json.loads(result), [60, 60, 90, 90, 120, 120, None, None])
        result = subprocess.run([sys.executable, 'context_v04.py', 'sample.avi'],
                                cwd=PACKAGE, capture_output=True)
        self.assertIn(b'--consent', result.stderr)
