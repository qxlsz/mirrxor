"""Recheck published counts without private inputs."""
import json
from pathlib import Path
import unittest

from peak_metrics import constraints


class Results(unittest.TestCase):
    def test_counts(self):
        dev = json.loads(Path('regional-development.json').read_text())
        replay = json.loads(Path('regional-replay.json').read_text())
        for group, total in [('development', 224), ('replay41', 64), ('replay23', 80),
                             ('replay49', 64), ('combined', 208)]:
            result = dev[group] if group == 'development' else replay[group]
            for codec, cell in result.items():
                after = cell['proposed']
                for name in ('expanded', 'single', 'offline', 'proposed'):
                    counts = cell[name]
                    self.assertEqual(counts['accepted']+counts['abstained'], total)
                    self.assertLessEqual(counts['within5']+counts['over10'], counts['accepted'])
                    if group == 'combined':
                        for key, n in counts.items():
                            self.assertEqual(n, sum(replay[g][codec][name][key]
                                                    for g in ('replay23', 'replay41', 'replay49')))
                for name, changes in cell['vs'].items():
                    self.assertEqual(cell[name]['over10'], sum(changes[k] for k in
                                     ('corrected', 'residual6to10', 'withheld', 'persistent')))
                    self.assertEqual(after['over10'], changes['persistent']+changes['new'])
                    self.assertEqual(after['within5']-cell[name]['within5'],
                                     changes['gained_good']-changes['lost_good'])
                    self.assertLessEqual(changes['matched'], min(after['accepted'], cell[name]['accepted']))
        self.assertEqual(replay['failures'], constraints(replay['combined'], False))
        self.assertEqual(replay['holdout_eligible'], not (dev['failures'] or replay['failures']))
        for c in [dev['controls'], *replay['controls'].values()]:
            self.assertEqual(len(c), 13)
            for kind, row in c.items():
                self.assertEqual(row['total'], 100)
                self.assertGreaterEqual(row['failures'], 100-row['accepted'] if kind in
                                        ('60', '90', '120') else row['accepted'])
