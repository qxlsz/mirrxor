import unittest
import numpy as np
from mirror import blockiness, predict
from experiment import fit, score


class Tests(unittest.TestCase):
    def setUp(self):
        self.weights = np.eye(6)[0]
        t = np.arange(600)/30
        self.frames = [(s, np.tile([160, 120 + np.sin(2*np.pi*1.4*s), 90], (3, 1)), set())
                       for s in t]

    def run_model(self):
        return predict((0, 20, self.frames), self.weights)

    def test_periodic(self):
        row = self.run_model()
        self.assertEqual(row["pos_bpm"], 84)
        self.assertEqual(row["bpm"], 84)

    def test_static(self):
        self.frames = [(t, self.frames[0][1], f) for t, _, f in self.frames]
        self.assertEqual(self.run_model()["reasons"], "insufficient_signal")

    def test_gate(self):
        for reason in ("motion", "multiple_faces", "cut", "compression"):
            self.frames[2] = (.067, self.frames[2][1], {reason})
            row = self.run_model()
            self.assertIsNone(row["bpm"])
            self.assertIsNone(row["pos_bpm"])
            self.assertEqual(row["reasons"], reason)

    def test_gap(self):
        del self.frames[200:215]
        self.assertIn("gap", self.run_model()["reasons"])

    def test_motion(self):
        self.frames = [(t, c + 20*(i%2), f) for i,(t,c,f) in enumerate(self.frames)]
        self.assertIn("motion", self.run_model()["reasons"])

    def test_codec_blocks(self):
        image = np.tile(np.repeat([20, 50], 8), (64, 4))
        self.assertGreater(blockiness(image), 3)

    def test_fit_and_score(self):
        x = np.zeros((139,6))
        x[40, 0] = x[60, 1] = 1
        rows = [(x, 102, []), (None, 105, ["gap"])]
        result = score(rows, fit(rows)["coefficients"])
        self.assertEqual(result["coverage"], .5)
        self.assertEqual(result["fitted"]["mae"], 0)
        self.assertEqual(result["pos"]["mae"], 20)
        self.assertIsNone(score(rows[1:], self.weights)["fitted"])
