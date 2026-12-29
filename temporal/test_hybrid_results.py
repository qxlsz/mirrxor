"""Regress published aggregate accounting without private inputs."""
import json
from pathlib import Path
import unittest


class Published(unittest.TestCase):
    def test_accounting(self):
        for name in ('hybrid-primary.json', 'hybrid-nested.json'):
            p = Path(__file__).with_name(name)
            result = json.loads(p.read_text())
            for codec, cell in result['encodes'].items():
                with self.subTest(report=p.name, codec=codec):
                    a, t, h = (cell[k] for k in ('v04', 'temporal', 'hybrid'))
                    self.assertEqual(a['accepted'], h['accepted'])
                    for m in (a, t, h):
                        self.assertEqual(m['accepted'] + m['abstained'], 224)
                        self.assertEqual(m['yield5'], m['within5']/224)
                        self.assertLessEqual(m['within5'] + m['over10'], m['accepted'])
                    v = cell['vs_single']
                    self.assertEqual(v['matched'], a['accepted'])
                    self.assertEqual(v['persistent'] + v['new'], h['over10'])
                    self.assertEqual(v['persistent'] + v['corrected'] + v['residual6to10'],
                                     a['over10'])
                    self.assertEqual(a['within5'] + v['gained_good'] - v['lost_good'],
                                     h['within5'])
            for method in ('v04', 'hybrid', 'temporal'):
                for key in ('accepted', 'within5', 'over10'):
                    self.assertEqual(result['pooled'][method][key],
                                     sum(c[method][key] for c in result['encodes'].values()))
            self.assertEqual(len(result['controls']), 13)
            self.assertEqual(result['pooled']['v04']['over10'], 6)
            self.assertEqual(result['pooled']['temporal']['over10'], 17)
            self.assertEqual(result['pooled']['hybrid']['over10'],
                             6 if name == 'hybrid-primary.json' else 7)
            self.assertIn('accurate_to_large', result['failures'])
            for group in result['controls'].values():
                self.assertEqual(group['hybrid']['failures'], 0)
