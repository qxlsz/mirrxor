import json
from pathlib import Path
import unittest

import numpy as np

import candidate
from pulse import BPM
from regions_fit import crop, overlap
from signal_fit import FIT, paired, peaks, predict, score
import v04


class Diagnostic(unittest.TestCase):
    def test_report(self):
        data = json.loads(Path(__file__).with_name('signal-counts.json').read_text())
        for group, pairs in [('full', 'pairs'), ('common', 'common_pairs')]:
            for pair, changes in data[pairs].items():
                a, b = pair.split('_')
                if b == 'rerank':
                    b = pair
                def counts(row):
                    return np.array([row['usable'], row['hits'][0], row['hits'][2],
                                     row['accepted'], row['within5'], row['over10']])
                np.testing.assert_equal(counts(data[group][b])-counts(data[group][a]),
                                        np.subtract(changes['gained'], changes['lost']))
            for row in data[group].values():
                assert row['people'] >= 10
                self.assertEqual(row['hits'][0], row['within5']+row['accurate_abstentions'])
                self.assertEqual(row['hits'][2]-row['hits'][0], row['top5_rescues'])
        self.assertEqual(data['remedy'], 'rerank')

    def test_box(self):
        box = np.array([0., 0., 100., 100.])
        self.assertEqual(overlap(box, box), 1)
        self.assertAlmostEqual(overlap(box, box+[50, 0, 0, 0]), 1/3)
        rgb = np.zeros((100, 100, 3), np.uint8)
        rgb[13:30, 28:72, 0] = 1
        np.testing.assert_allclose(crop(rgb, box)[:, 0], [1, 0, 0])
        self.assertTrue(np.isnan(crop(rgb, None)).all())

    def test_peaks(self):
        scores = np.zeros(len(BPM))
        scores[[0, 10, 12, -1]] = [10, 8, 5, 9]
        self.assertEqual(peaks(scores), [42, 180, 54])

    def test_shifts(self):
        labels = {(p, j): 55+3*i+20*j for i, p in enumerate(FIT) for j in range(2)}
        a = {k: ([y], (BPM == y).astype(float), y) for k, y in labels.items()}
        stats = score(a, labels, labels)
        self.assertEqual(stats['hits'], [56]*3)
        self.assertEqual(stats['mass'], 1)
        self.assertEqual(stats['shifted_max'], [0, 54, 54, 54])
        self.assertEqual(stats['shifted_mean'][1], 4)
        b = a.copy()
        b[FIT[0], 0] = None
        b[FIT[1], 0] = ([90, 58], np.zeros(len(BPM)), 90)
        b[FIT[2], 0] = ([61], np.zeros(len(BPM)), None)
        self.assertEqual(paired(a, b, labels), dict(
            gained=[0, 0, 0, 0, 0, 1], lost=[1, 2, 1, 2, 3, 0]))
        sparse = score(b, labels, list(labels)[:6])
        self.assertNotIn('mass', sparse)
        for field in ('top5_rescues', 'accepted_rescues', 'accurate_abstentions'):
            self.assertEqual(sparse[field], 1)

    def test_mask(self):
        rng = np.random.default_rng(234)
        x = candidate.features(100+rng.normal(size=(600, 3, 3)))
        w = rng.normal(size=35)
        baseline = v04.estimate(x, w)['bpm']
        self.assertEqual(predict(x, w)[2], baseline)
        self.assertEqual(predict(x, w, True)[2] is None, baseline is None)
