"""Public count checks and private checkpoint round-trip."""
import json
from pathlib import Path
import unittest

from controls import fixture
from diagnose_peaks import PACKAGE, v04
from fit_pairs import MODEL, gates
import pair_rank


class PairResults(unittest.TestCase):
    def test_checkpoint(self):
        d = json.loads(Path('pair-development.json').read_text())
        base = v04.load_model(PACKAGE/'checkpoint')
        weights = pair_rank.load_weights(MODEL, d['checkpoint_sha256'])
        with self.assertRaises(ValueError):
            pair_rank.load_weights(MODEL, '0'*64)
        for k in (60, 90, 120, 'shared'):
            out = pair_rank.estimate(fixture(4, k), base, weights, d['margin'])
            self.assertEqual(out, None if k == 'shared' else k)

    def test_replay(self):
        dev = json.loads(Path('pair-development.json').read_text())
        replay = json.loads(Path('pair-replay.json').read_text())
        for group, n in [('development', 224), ('combined', 208), ('replay41', 64),
                         ('replay23', 80), ('replay49', 64)]:
            record = dev if group == 'development' else replay
            result = record[group]
            for c, cell in result.items():
                proposed = cell['proposed']
                self.assertEqual(proposed['accepted']+proposed['abstained'], n)
                self.assertEqual(proposed['accepted'], cell['single']['accepted'])
                self.assertEqual(proposed['accepted'], cell['vs']['single']['matched'])
                self.assertEqual(cell['vs']['single']['withheld'], 0)
                for name, t in cell['vs'].items():
                    self.assertEqual(cell[name]['over10'], sum(t[k] for k in
                                     ('corrected', 'residual6to10', 'persistent', 'withheld')))
                    self.assertEqual(proposed['over10'], t['new']+t['persistent'])
                    self.assertEqual(proposed['within5']-cell[name]['within5'],
                                     t['gained_good']-t['lost_good'])
                if group == 'combined':
                    for k, value in proposed.items():
                        self.assertEqual(value, sum(replay[f'replay{g}'][c]['proposed'][k]
                                                     for g in (23, 41, 49)))
            if group in ('combined', 'development'):
                self.assertEqual(gates(result), [f for f in record['failures'] if f != 'controls'])
                self.assertEqual(record['opportunities']['corrected'],
                                 sum(x['vs']['single']['corrected'] for x in result.values()))
        for block in (dev['controls'], *replay['controls'].values()):
            self.assertEqual(len(block), 13)
            for cases in block.values():
                self.assertEqual(cases['single']['accepted'], cases['proposed']['accepted'])
                self.assertEqual(cases['proposed']['total'], 100)
        self.assertEqual(replay['holdout_eligible'], not (dev['failures'] or replay['failures']))
