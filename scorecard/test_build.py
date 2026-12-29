"""Integration checks using the same public aggregates as build.py."""
import hashlib
import json
from pathlib import Path
import unittest

from build import SNAPSHOT, build, external, trials


class TestImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = Path("../v10-audit/ratchet/ledger.jsonl").read_text().splitlines()[:8]
        cls.report = Path("../v08-blood/v08/README.md").read_bytes()

    def setUp(self):
        self.extra = json.loads(self.history[-1])
        self.extra["prev"] = self.extra.pop("hash")
        self.extra["seq"] += 1
        self.extra["trial"]["id"] = "v0.11"

    def append(self):
        raw = json.dumps(self.extra, sort_keys=True, separators=(",", ":")).encode()
        entry = dict(self.extra, hash=hashlib.sha256(raw).hexdigest())
        return trials("\n".join(self.history + [json.dumps(entry)]), self.report)

    def test_continuation(self):
        result = self.append()
        summary, detail = result["summary"], result["detail"]
        self.assertEqual(result["name"], "v0.11")
        self.assertIn("38</td><td>27", summary)
        self.assertIn("42</td><td>25", summary)
        self.assertIn("46</td><td>—", summary)
        self.assertIn("46</td><td>24", summary)
        self.assertIn("52</td><td>—", summary)
        self.assertIn("v0.11", detail)
        self.assertIn("31 / 26 / 3", detail)

    def test_audited_counts(self):
        result = trials("\n".join(self.history), self.report)
        self.assertEqual(result["verdict"], "rejected")
        self.assertEqual(result["name"], "v0.10")
        self.assertEqual([result[k] for k in ("accepted", "good", "bad", "false")],
                         [158, 145, 6, 0])
        evidence = json.loads(Path("../v10-audit/ratchet/evidence/v0.10.json").read_text())
        entry = json.loads(self.history[-1])
        self.assertEqual(entry["failed"], ["overall_yield_gain"])
        self.assertTrue(entry["run"]["witnessed"])
        for key, data in entry["scorecard"]["encodes"].items():
            self.assertEqual(data["candidate"], data["baseline"])
            self.assertEqual(data["candidate"], evidence["groups"]["combined"][key]["candidate"])
        positives = {"60", "90", "120"}
        fixtures = evidence["controls"]["0"]
        self.assertEqual(sum(v["candidate"]["accepted"] for k, v in fixtures.items()
                             if k not in positives), 0)
        for key in positives:
            self.assertEqual(fixtures[key]["candidate"], dict(total=100, accepted=100, failures=0))

    def test_external_batches(self):
        rows = external(None)
        self.assertEqual(rows.count("<tr>"), 4)
        self.assertIn("5/22 · 22.7%", rows)
        self.assertIn("4/11 · 36.4%", rows)
        self.assertNotIn("672", rows)

    def test_unreviewed_head(self):
        with self.assertRaisesRegex(ValueError, "independently reviewed"):
            build(Path("../v10-audit/ratchet/ledger.jsonl"), None, None, "0" * 64)
        self.assertEqual(json.loads(self.history[-1])["hash"], SNAPSHOT)

    def test_bad_link(self):
        self.extra["prev"] = "0" * 64
        with self.assertRaises(ValueError):
            self.append()

    def test_changed_total(self):
        self.extra["scorecard"]["pooled"]["candidate"]["within5"] -= 1
        with self.assertRaises(ValueError):
            self.append()

    def test_gate_mismatch(self):
        self.extra["failed"].remove("overall_yield_gain")
        with self.assertRaises(ValueError):
            self.append()

    def test_identifier(self):
        self.extra["trial"]["id"] = "<script>"
        with self.assertRaises(ValueError):
            self.append()
