"""Run with python -m unittest -v check_v02 in the v0.2 environment."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import torch

from benchmark_v02 import CONDITIONS, paired, reference, summarize
from mirrxor import CHECKPOINT, estimate, load_model, waveform


class Checks(unittest.TestCase):
    def test_no_signal_with_face(self):
        batch = [(i/30, np.full((3, 3), 120.), set()) for i in range(600)]
        row = estimate(None, 0, 20, batch, [])
        for field in ("bpm", "pos_bpm"):
            self.assertIsNone(row[field])
        self.assertEqual(row["reasons"], ["insufficient_signal"])

    def test_no_face(self):
        batch = [(i/30, None, set()) for i in range(600)]
        row = estimate(None, 0, 20, batch, [])
        self.assertEqual(row["reasons"], ["insufficient_face"])
        self.assertIsNone(row["bpm"])
        self.assertIsNone(row["pos_bpm"])

    def test_corrupt_weights(self):
        with tempfile.TemporaryDirectory() as d, patch("torch.load") as loader:
            path = Path(d) / "invalid.pth"
            path.write_bytes(bytes(13487297))
            with self.assertRaisesRegex(ValueError, "checksum"):
                load_model(path)
            loader.assert_not_called()

    @unittest.skipUnless(CHECKPOINT.exists(), "Retrieve pinned checkpoint first")
    def test_model_output(self):
        torch.set_num_threads(4)
        x = np.random.default_rng(1).integers(256, size=(600, 128, 128, 3), dtype=np.uint8)
        trace = waveform(load_model(), x)
        self.assertEqual(trace.shape, (600,))
        self.assertTrue(np.isfinite(trace).all())

    def test_matched_only(self):
        result = paired({0:45, 1:-5}, {1:3, 2:10})
        self.assertEqual(result["first"]["n"], 1)
        self.assertEqual(result["delta_mae"], -2)
        self.assertEqual(result["delta_bias"], 8)
        self.assertIsNone(paired({}, {1:10})["delta_mae"])
        self.assertIsNone(paired({}, {})["second"]["mae"])

    def test_zero_coverage_and_joint_intersection(self):
        def observation(pos, model):
            return dict(target=80, pos_bpm=pos, bpm=model, reasons=[], pos_reasons=[],
                        elapsed=0, drift_ms=0, gap_ms=0, encode_ms=0)
        records = [dict(zip(CONDITIONS, [observation(80, 81), observation(78, 85),
                                         observation(None, None)])),
                   dict(zip(CONDITIONS, [observation(83, 81), observation(100, None),
                                         observation(None, None)]))]
        report = summarize(records)
        self.assertEqual(report["conditions"]["crf43"]["pos"]["coverage"], 0)
        self.assertIsNone(report["conditions"]["crf43"]["rhythmformer"]["mae"])
        self.assertEqual(report["both_methods_matched_changes"]["crf28"]["pos"]["delta_mae"], 2)
        self.assertEqual(report["changes"]["pos_original_to_crf28"]["second"]["n"], 2)

    def test_contact(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "signal.csv"
            i = np.arange(4080)
            x = np.stack([i, np.sin(2*np.pi*1.4*i/60)], axis=1)
            np.savetxt(path, x, delimiter=",", header="Count,PPG")
            self.assertEqual(reference(path), 84)
            x[20, 0] += 1
            np.savetxt(path, x, delimiter=",", header="Count,PPG")
            with self.assertRaises(ValueError):
                reference(path)


if __name__ == "__main__":
    unittest.main()
