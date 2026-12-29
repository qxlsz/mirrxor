import unittest
from unittest.mock import patch

import numpy as np

from controls import fixture
from expand import FIT
from pulse import BPM, GRID
import signature


class SignatureTests(unittest.TestCase):
    def test_signature_and_interference(self):
        rgb = fixture(kind='flat')
        pulse = np.sin(2*np.pi*1.5*GRID)[:, None, None]
        motion = np.sin(2*np.pi*2*GRID)[:, None, None]
        rgb *= 1 + .005*pulse*[.33, .77, .53] + .01*motion
        p = signature.project(rgb)
        self.assertEqual(BPM[p.argmax()], 90)
        self.assertAlmostEqual(p.sum(), 1)
        np.testing.assert_allclose(signature.project(rgb*[1.1, .8, 1]), p, atol=1e-12)

    def test_flat_and_spacing(self):
        p = signature.project(fixture(kind='flat'))
        np.testing.assert_array_equal(signature.scaled(p), 0)
        self.assertEqual(signature.five(p), ([42, 53, 64, 75, 86], 1))
        p[::10] = 1
        self.assertEqual(signature.five(p), ([42, 62, 82, 102, 122], 5))

    def test_mask_and_range(self):
        self.assertIsNone(signature.infer(None, None))
        scores = (BPM == 90).astype(float) + .9*(BPM == 120) + .9*(BPM == 180)
        with patch.object(signature, 'evidence', return_value=scores), \
                patch.object(signature.v04, 'estimate') as estimate, \
                patch.object(signature, 'project') as project:
            for peak, old, expected in [(120, 90, 120), (180, 90, 90), (120, None, None)]:
                estimate.return_value = dict(bpm=old)
                project.return_value = (BPM == peak).astype(float)
                a, b = signature.infer(fixture(), None)
                self.assertEqual((a[2], b[2]), (old, expected))
                self.assertEqual(b[0][0], peak)

    def test_rotation_and_oracle(self):
        labels = {(r, 0): 90 if i == 0 else 120 for i, r in enumerate(FIT)}
        a = ([120, 60, 75, 140, 160], 5, 120)
        b = ([120, 60, 75, 140, 90], 4, 120)
        pred = {key: None for key in labels}
        pred[FIT[0], 0] = (a, b)
        report = signature.summarize(pred, labels)
        self.assertEqual(report['scheduled'], 28)
        self.assertEqual(report['actual'], [[0, 0, 1], [1, 0, 1]])
        self.assertEqual(report['shift_sum'], [[27, 27], [27, 27]])
        self.assertEqual(report['gains'], [1, 0, 0])
        self.assertEqual(report['rescued'], 1)
        self.assertEqual(report['fill_hits'], [0, 1])
        self.assertEqual(report['changed'], 0)
