import unittest
import numpy as np

from training.transfer import CONDITIONS, TRAIN, TEST, report, validate


class TransferTests(unittest.TestCase):
    def setUp(self):
        x = np.zeros((139, 6))
        x[30, 0] = x[40, 1] = 1
        self.rows = {(k, c): [(x, 82, ["compression"] if c == "crf43" else [])]
                     for k in TRAIN + TEST for c in CONDITIONS}

    def test_split(self):
        validate(TRAIN, TEST)
        with self.assertRaisesRegex(ValueError, "overlap"):
            validate(tuple(k for k in TRAIN if k != "rest"), TEST + ("rest",))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            validate(TRAIN, TEST[:-1])

    def test_score(self):
        data = report(self.rows)
        self.assertEqual(data["training"]["pooled"]["participants"], 5)
        for target in data["tests"].values():
            raw = target["conditions"]["original"]
            self.assertEqual(raw["pos"]["mae"], 10)
            self.assertEqual(raw["pooled"]["mae"], 0)
            self.assertIsNone(target["conditions"]["crf43"]["pooled"])
            self.assertIsNone(target["matched"]["crf43"]["encoded"])

    def test_singleton(self):
        self.rows["sample3", "original"] = [(None, 82, ["motion"])]
        result = report(self.rows)["tests"]["empd"]
        for entry in (result["conditions"]["original"], result["matched"]["crf28"]["encoded"]):
            self.assertTrue(entry["singleton_suppressed"])
            self.assertIsNone(entry["pooled"])
            self.assertIsNone(entry["pos"])

    def test_mismatch(self):
        self.rows["c", "crf28"] = [(None, 99, ["motion"])]
        with self.assertRaisesRegex(ValueError, "unmatched"):
            report(self.rows)

    def test_empty_domain(self):
        for key in ("sample1", "sample2"):
            self.rows[key, "original"] = [(None, 82, ["gap"])]
        with self.assertRaisesRegex(ValueError, "empty"):
            report(self.rows)
