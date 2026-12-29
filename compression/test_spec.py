"""Cases 8-12 and the frozen specification, checked against committed aggregates only."""
import hashlib
import importlib
import json
from pathlib import Path
import unittest

from compression.checks import newly_accepted, newly_accepted_count

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SPEC = json.loads((HERE/"fixtures.json").read_text())
CASES = {case["id"]: case for case in SPEC["cases"]}
TRANSFER = json.loads((ROOT/"training/results.json").read_text())["tests"]["mcd"]
V01 = json.loads((ROOT/"results.json").read_text())
V02 = json.loads((ROOT/"results-v02.json").read_text())
OVER = 10  # BPM, the over_10 convention in protocol-v02.md


def resolve(name):
    module, cls, method = name.rsplit(".", 2)
    return getattr(getattr(importlib.import_module(module), cls), method)


class Specification(unittest.TestCase):
    def test_frozen_digest(self):
        digest, name = (HERE/"freeze.sha256").read_text().split()
        self.assertEqual(name, "fixtures.json")
        self.assertEqual(hashlib.sha256((HERE/name).read_bytes()).hexdigest(), digest)

    def test_twelve_cases(self):
        self.assertEqual(sorted(CASES), list(range(1, 13)))
        for case in CASES.values():
            self.assertIn(case["status"], ("known_failure", "pinned", "pending"))
            self.assertIn(case["data"], ("synthetic", "private_fixture"))
            self.assertTrue(case["correct"])
            self.assertEqual(bool(case["known_failures"]), case["status"] == "known_failure")
            if case["status"] != "pending":
                self.assertTrue(case["controls"])

    def test_known_failures_are_marked_and_controls_are_not(self):
        for case in CASES.values():
            for name in case["known_failures"]:
                self.assertTrue(getattr(resolve(name), "__unittest_expecting_failure__", False), name)
            for name in case["controls"] + case["pinned"]:
                self.assertFalse(getattr(resolve(name), "__unittest_expecting_failure__", False), name)


class Monotonicity(unittest.TestCase):
    """Case 8."""

    def counts(self):
        c = TRANSFER["conditions"]
        return (c["original"]["accepted"], c["crf28"]["accepted"],
                TRANSFER["matched"]["crf28"]["encoded"]["accepted"])

    def test_control_checker(self):
        source = [(1, 80, []), (None, 80, ["insufficient_signal"]), (None, 80, ["cut"]), (1, 80, [])]
        encoded = [(1, 80, []), (1, 80, []), (None, 80, ["cut"]), (None, 80, ["compression"])]
        self.assertEqual(newly_accepted(source, encoded), [1])
        self.assertEqual(newly_accepted(source, source), [])
        self.assertEqual(newly_accepted_count(3, 3, 3), 0)
        with self.assertRaises(ValueError):
            newly_accepted(source, encoded[:-1])
        with self.assertRaises(ValueError):
            newly_accepted_count(3, 2, 3)

    @unittest.expectedFailure
    def test_no_window_newly_accepted(self):
        self.assertEqual(newly_accepted_count(*self.counts()), 0)

    def test_pinned_counts(self):
        frozen = CASES[8]["frozen"]
        source, encoded, joint = self.counts()
        total = TRANSFER["conditions"]["original"]["total"]
        self.assertEqual((source, encoded, joint), (frozen["source_accepted"],
                         frozen["encoded_accepted"], frozen["jointly_accepted"]))
        self.assertEqual(newly_accepted_count(source, encoded, joint), frozen["newly_accepted"])
        self.assertEqual(source - joint, frozen["newly_rejected"])
        self.assertEqual(total - source - encoded + joint, frozen["rejected_in_both"])
        # Error carried by the newly accepted windows, by subtraction of committed sums.
        extra = (encoded*TRANSFER["conditions"]["crf28"]["pos"]["mae"]
                 - joint*TRANSFER["matched"]["crf28"]["encoded"]["pos"]["mae"])
        self.assertAlmostEqual(extra, frozen["newly_accepted_pos_abs_error_sum"])
        self.assertAlmostEqual(extra/frozen["newly_accepted"], frozen["newly_accepted_pos_mae"])
        # The v0.1 file reports the same condition.
        self.assertEqual(V01["crf28"]["accepted"], encoded)
        self.assertEqual(V01["crf28"]["pos"], TRANSFER["conditions"]["crf28"]["pos"])


class MatchedDrift(unittest.TestCase):
    """Case 9."""
    matched = TRANSFER["matched"]["crf28"]

    def test_control_source_within_criterion(self):
        for method in ("pos", "pooled"):
            self.assertLessEqual(self.matched["original"][method]["mae"], OVER)

    @unittest.expectedFailure
    def test_encoded_within_criterion(self):
        for method in ("pos", "pooled"):
            self.assertLessEqual(self.matched["encoded"][method]["mae"], OVER)

    def test_pinned_values(self):
        frozen = CASES[9]["frozen"]
        self.assertEqual(self.matched["encoded"]["total"], frozen["n"])
        for method in ("pos", "pooled"):
            self.assertEqual([self.matched[k][method]["mae"] for k in ("original", "encoded")],
                             frozen[method + "_mae"])


class MethodDisagreement(unittest.TestCase):
    """Case 10."""
    matched = V02["both_methods_matched_changes"]["crf28"]

    def test_control_source_within_criterion(self):
        for method in ("pos", "rhythmformer"):
            self.assertEqual(self.matched[method]["first"]["over_10"], 0)

    @unittest.expectedFailure
    def test_no_accepted_window_over_10(self):
        for method in ("pos", "rhythmformer"):
            self.assertEqual(self.matched[method]["second"]["over_10"], 0)

    def test_pinned_values(self):
        frozen = CASES[10]["frozen"]
        gaps = []
        for method in ("pos", "rhythmformer"):
            entry = self.matched[method]
            self.assertEqual(entry["second"]["n"], frozen["n"])
            self.assertEqual([entry["first"]["bias"], entry["second"]["bias"]], frozen[method + "_bias"])
            self.assertEqual(entry["second"]["over_10"], frozen["over_10"][method])
        for condition in ("original", "crf28"):
            pair = self.matched["rhythmformer"], self.matched["pos"]
            key = "first" if condition == "original" else "second"
            gaps.append(pair[0][key]["bias"] - pair[1][key]["bias"])
        self.assertEqual(gaps, frozen["method_gap_bpm"])
        self.assertEqual(V02["conditions"]["crf28"]["pos_to_rhythmformer"]["delta_bias"], gaps[1])


class Pending(unittest.TestCase):
    """Cases 11 and 12. Nothing measured yet, so nothing is asserted about outcomes."""

    def test_not_yet_in_committed_results(self):
        # Fails when new conditions are committed. Freeze their values in fixtures.json then.
        expected = {"original", "crf28", "crf43"}
        self.assertEqual(set(TRANSFER["conditions"]), expected)
        self.assertEqual(set(V02["conditions"]), expected)
        self.assertEqual(set(V01), {"held_out", "crf28", "crf43"})
        for case in (CASES[11], CASES[12]):
            self.assertEqual(case["status"], "pending")
            self.assertIsNone(case["frozen"])
            self.assertTrue(case["procedure"])


if __name__ == "__main__":
    unittest.main()
