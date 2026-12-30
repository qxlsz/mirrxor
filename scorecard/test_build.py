"""Integration checks using the same public aggregates as build.py."""
import hashlib
import json
import unittest
from pathlib import Path

from build import AUDIT, TRAINER, V11_AUDIT, SUPPLEMENT, aggregate, SNAPSHOT, build, external, trials


class TestImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = aggregate(AUDIT, "ratchet/ledger.jsonl").decode().splitlines()
        cls.report = aggregate(SUPPLEMENT, "v08/README.md")

    def setUp(self):
        self.extra = json.loads(self.history[-1])
        self.extra["prev"] = self.extra.pop("hash")
        self.extra["seq"] += 1
        self.extra["trial"]["id"] = "v0.13"

    def append(self):
        raw = json.dumps(self.extra, sort_keys=True, separators=(",", ":")).encode()
        entry = dict(self.extra, hash=hashlib.sha256(raw).hexdigest())
        return trials("\n".join(self.history + [json.dumps(entry)]), self.report)

    def test_continuation(self):
        result = self.append()
        summary, detail = result["summary"], result["detail"]
        self.assertEqual(result["name"], "v0.13")
        self.assertIn("38</td><td>27", summary)
        self.assertIn("42</td><td>25", summary)
        self.assertIn("46</td><td>—", summary)
        self.assertIn("46</td><td>24", summary)
        self.assertIn("52</td><td>—", summary)
        self.assertIn("v0.13", detail)
        self.assertIn("31 / 26 / 3", detail)

    def test_audited_counts(self):
        result = trials("\n".join(self.history), self.report)
        self.assertEqual(result["verdict"], "rejected")
        self.assertEqual(result["name"], "v0.12")
        self.assertEqual([result[k] for k in ("accepted", "good", "bad", "false")],
                         [170, 157, 6, 0])
        evidence = json.loads(aggregate(AUDIT, "ratchet/evidence/v0.12.json"))
        entry = json.loads(self.history[-1])
        self.assertEqual(entry["failed"], ["run"])
        self.assertFalse(entry["run"]["witnessed"])
        self.assertEqual(entry["audit_verdicts"], ["no_improvement"])
        self.assertEqual([gate["status"] for gate in entry["gates"]], ["pass"] * 15)
        for key, data in entry["scorecard"]["encodes"].items():
            self.assertEqual(data["paired"]["gained_good"], {"avi": 10, "28": 2, "43": 0}[key])
            self.assertEqual(data["paired"]["lost_good"], 0)
            self.assertEqual(data["candidate"], evidence["groups"]["combined"][key]["candidate"])
        positives = {"60", "90", "120"}
        fixtures = evidence["controls"]["0"]
        self.assertEqual(sum(v["candidate"]["accepted"] for k, v in fixtures.items()
                             if k not in positives), 0)
        for key in positives:
            self.assertEqual(fixtures[key]["candidate"], dict(total=100, accepted=100, failures=0))

    def test_supplemental_counts(self):
        audit = aggregate(V11_AUDIT, "ratchet/README.md").decode()
        template = Path(__file__).with_name("template.html").read_text()
        for count in ("109/518", "143/300", "136/300", "111/518"):
            self.assertIn(count, "".join(audit.split()))
            self.assertIn(count, template)
        self.assertIn("23/28participantsunchanged", "".join(audit.split()))
        self.assertIn("23 to 24 of 28 people", template)

    def test_cross_model_audit(self):
        audit = json.loads(aggregate(AUDIT, "v12_audit/counts.json"))
        trainer = json.loads(aggregate(TRAINER, "v12/evidence/results.json"))
        score = audit["score"]["counts"]
        self.assertEqual(score["windows"], trainer["windows"])
        self.assertEqual(score["moves"]["all"]["changed_or_lost"], 0)
        people = audit["score"]["people"]
        self.assertEqual([people[k] for k in ("gained", "lost", "largest_gain_of_one")], [6, 0, 3])
        for key, size in dict(controls=1000, fresh=1000, hard=300, hard_v11=300, paired=518).items():
            record = score["noise"][key]
            self.assertEqual(record["head_only"], dict(total=size, accepted=0))
            self.assertEqual(record["v04"], record["v12"])
        attack = audit["attack"]
        still = attack["LS"]["green moderate"]
        self.assertEqual([still[k] for k in ("windows", "v04", "v12")], [300, 16, 300])
        lamps = [v for k, v in attack["LP"].items() if k.startswith(("green", "magenta"))]
        self.assertEqual(sum(v["released"] for v in lamps), 257)
        self.assertEqual(sum(v["added_at_the_lamp"] for v in lamps), 252)
        report = aggregate(AUDIT, "v12_audit/AUDIT_REPORT.md").decode()
        self.assertIn("12 of 40 cells", report)
        self.assertIn("HOLD. CLEANUP CLEARED.", report)

    def test_sibling_history(self):
        result = trials("\n".join(self.history), self.report)
        for table in ("summary", "detail"):
            for name in ("v0.10", "v0.11", "v0.12"):
                self.assertEqual(result[table].count(f"<th>{name}</th>"), 1)

    def test_external_batches(self):
        rows = external(None)
        self.assertEqual(rows.count("<tr>"), 4)
        self.assertIn("5/22 · 22.7%", rows)
        self.assertIn("4/11 · 36.4%", rows)
        self.assertNotIn("672", rows)

    def test_unreviewed_head(self):
        with self.assertRaisesRegex(ValueError, "independently reviewed"):
            build(None, None, None, "0" * 64)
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
        self.extra["failed"].remove("run")
        with self.assertRaises(ValueError):
            self.append()

    def test_identifier(self):
        self.extra["trial"]["id"] = "<script>"
        with self.assertRaises(ValueError):
            self.append()
