import unittest

import numpy as np

from diagnose_peaks import classify, offsets, batches, FIT
from peak_metrics import metrics, transitions
from pulse import BPM
from regional import peaks, regional_support, choose, proposals


class Regional(unittest.TestCase):
    def test_offsets(self):
        signal = np.sin(2*np.pi*1.5*np.arange(5300)/29.9)
        self.assertEqual(list(offsets(signal, 0)), [90, 90])
        self.assertEqual(list(offsets(signal, 5)), [90]*4)

    def test_categories(self):
        s = np.zeros(len(BPM))
        s[::15] = np.arange(10, 0, -1)
        self.assertEqual(peaks(s), list(range(0, len(BPM), 15)))
        self.assertEqual(classify(s, 57, 42, [45]), 'offset_sensitive')
        self.assertEqual(classify(s, 57, 42, [61]), 'top_five')
        self.assertEqual(classify(s, 117, 42, []), 'other_peak')
        self.assertEqual(classify(s, 110, 42, []), 'absent')

    def test_counts(self):
        a = np.array([11, 12, 13, 14, 5, np.nan, 10])
        b = np.array([5, 10, np.nan, 12, 13, 15, 10])
        self.assertEqual(metrics(b), dict(total=7, accepted=6, abstained=1, within5=1, over10=3))
        counts = transitions(a, b)
        for k in ('corrected', 'residual6to10', 'persistent', 'withheld',
                  'new_from_accurate', 'new_from_abstention'):
            self.assertEqual(counts[k], 1)
        self.assertEqual(counts['new'], 2)
        self.assertEqual(counts['matched'], 5)

    def test_outlier(self):
        power = np.zeros((181, 4))
        power[60, 1:] = (1e6, .2, .1)
        power[90, 1:] = (1, 1, 1)
        self.assertEqual(regional_support((None, None, None, power), 60), .2)
        self.assertEqual(regional_support((None, None, None, power), 90), 1.)

    def test_peak_selection(self):
        options = [(60, .5, .95, .1, True), (90, .4, .9, 1., True)]
        self.assertEqual(choose(options, (0, 0, .9)), 60)
        self.assertEqual(choose(options, (.5, 1, .9)), 90)
        self.assertIsNone(choose(options, (.5, 0, .9)))
        self.assertIsNone(choose([], (.5, 1, .9)))
        self.assertEqual(list(proposals([None], None)), [[]])

    def test_split(self):
        with self.assertRaises(ValueError):
            list(batches(FIT))
        with self.assertRaises(ValueError):
            list(batches([41], development=True))
