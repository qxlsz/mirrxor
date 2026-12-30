"""Integration checks using the same public aggregates as build.py."""
import hashlib
import json
import unittest
from pathlib import Path

from build import (
    AUDIT,
    REPORT_SHA256,
    SNAPSHOT,
    SUPPLEMENT,
    TRAINER,
    V11_AUDIT,
    V12_AUDIT,
    V12_TRAINER,
    V13_AUDIT,
    V13_HEAD,
    V13_REPORT_SHA256,
    V13_TRAINER,
    aggregate,
    build,
    default_ledger,
    external,
    trials,
)


class TestImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = default_ledger().splitlines()
        cls.report = aggregate(SUPPLEMENT, "v08/README.md")

    def setUp(self):
        self.extra = json.loads(self.history[-1])
        self.extra["prev"] = self.extra.pop("hash")
        self.extra["seq"] += 1
        self.extra["trial"]["id"] = "v0.15"

    def append(self):
        raw = json.dumps(self.extra, sort_keys=True, separators=(",", ":")).encode()
        entry = dict(self.extra, hash=hashlib.sha256(raw).hexdigest())
        return trials("\n".join(self.history + [json.dumps(entry)]), self.report)

    def test_continuation(self):
        result = self.append()
        summary, detail = result["summary"], result["detail"]
        self.assertEqual(result["name"], "v0.15")
        self.assertIn("38</td><td>27", summary)
        self.assertIn("42</td><td>25", summary)
        self.assertIn("46</td><td>—", summary)
        self.assertIn("46</td><td>24", summary)
        self.assertIn("52</td><td>—", summary)
        self.assertIn("v0.15", detail)
        self.assertIn("31 / 26 / 3", detail)

    def test_audited_counts(self):
        result = trials("\n".join(self.history), self.report)
        self.assertEqual(result["verdict"], "rejected")
        self.assertEqual(result["name"], "v0.14")
        self.assertEqual([result[k] for k in ("accepted", "good", "bad", "false")],
                         [158, 145, 6, 0])
        raw_evidence = aggregate(TRAINER, "v14_blood/evidence/v0.14.json")
        self.assertEqual(hashlib.sha256(raw_evidence).hexdigest(), REPORT_SHA256)
        evidence = json.loads(raw_evidence)
        entry = json.loads(self.history[-1])
        self.assertEqual(entry["failed"], ["overall_yield_gain"])
        self.assertTrue(entry["run"]["witnessed"])
        self.assertEqual(entry["audit_verdicts"], ["no_improvement"])
        statuses = {g["gate"]: g["status"] for g in entry["gates"]}
        self.assertEqual(len(statuses), 15)
        self.assertEqual(statuses["overall_yield_gain"], "fail")
        self.assertEqual(sum(v == "pass" for v in statuses.values()), 14)
        for key, data in entry["scorecard"]["encodes"].items():
            self.assertEqual(data["paired"]["gained_good"], 0)
            self.assertEqual(data["paired"]["lost_good"], 0)
            self.assertEqual(data["candidate"], data["baseline"])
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
        self.assertIn("23/28 people", template)

    def test_v12_lighting_hold(self):
        audit = json.loads(aggregate(V12_AUDIT, "v12_audit/counts.json"))
        trainer = json.loads(aggregate(V12_TRAINER, "v12/evidence/results.json"))
        score = audit["score"]["counts"]
        self.assertEqual(score["windows"], trainer["windows"])
        self.assertEqual(score["moves"]["all"]["changed_or_lost"], 0)
        people = audit["score"]["people"]
        self.assertEqual([people[k] for k in ("gained", "lost", "largest_gain_of_one")], [6, 0, 3])
        attack = audit["attack"]
        still = attack["LS"]["green moderate"]
        self.assertEqual([still[k] for k in ("windows", "v04", "v12")], [300, 16, 300])
        lamps = [v for k, v in attack["LP"].items() if k.startswith(("green", "magenta"))]
        self.assertEqual(sum(v["released"] for v in lamps), 257)
        self.assertEqual(sum(v["added_at_the_lamp"] for v in lamps), 252)
        report = aggregate(V12_AUDIT, "v12_audit/AUDIT_REPORT.md").decode()
        self.assertIn("12 of 40 cells", report)
        self.assertIn("HOLD. CLEANUP CLEARED.", report)

    def test_v13_cross_model_audit(self):
        audit = json.loads(aggregate(V13_AUDIT, "v13_audit/counts.json"))
        trainer = json.loads(aggregate(V13_TRAINER, "v13_blood/counts.json"))
        self.assertEqual(audit["verdict"], "REJECTED CONFIRMED")
        self.assertEqual(audit["cleanup"], "CLEARED")
        self.assertTrue(all(audit["rules"].values()))
        self.assertEqual(audit["judge"]["J3"]["public_report_sha256"], V13_REPORT_SHA256)
        self.assertEqual(audit["judge"]["J4"]["head"], V13_HEAD)
        self.assertEqual(audit["judge"]["J4"]["gates"], 15)
        self.assertEqual(audit["judge"]["J4"]["gates_passed"], 14)
        self.assertEqual(audit["judge"]["J4"]["failed"], ["overall_yield_gain"])
        self.assertEqual(audit["counts"]["R1_R2"]["differences"], 0)
        self.assertEqual(trainer["windows"]["all"]["v13"], trainer["windows"]["all"]["v04"])
        self.assertEqual(trainer["windows"]["all"]["v13"],
                         dict(attempts=672, accepted=158, within5=145, over10=6, participants=23))
        self.assertEqual(trainer["windows"]["all"]["head_only"]["accepted"], 0)
        self.assertEqual(trainer["moves"]["all"]["released"], 0)
        self.assertEqual(trainer["moves"]["all"]["changed_or_lost"], 0)
        for key, size in dict(controls=1000, fresh=1000, hard=300, hard_v11=300, paired=518).items():
            record = trainer["noise"][key]
            self.assertEqual(record["head_only"]["negatives"], dict(total=size, accepted=0))
            self.assertEqual(record["v04"]["negatives"], record["v13"]["negatives"])
        self.assertEqual(trainer["noise"]["controls"]["head_only"]["positives_exact"], 0)
        self.assertEqual(trainer["noise"]["fresh"]["head_only"]["positives_exact"], 0)
        self.assertEqual(audit["counts"]["R4"]["negatives"], 3118)
        self.assertEqual(audit["red_team"]["T1"]["summary"], trainer["redteam"]["summary"])
        self.assertEqual(audit["red_team"]["T1"]["summary"],
                         dict(total_cells=76, passed_cells=76, failed_cells=0, severe_cells=0, all_passed=True))
        self.assertEqual(audit["red_team"]["T2"]["cells_passed_by_a_head_that_never_reads"], 76)
        self.assertFalse(audit["causes"]["K1_coding_error"]["applies"])
        self.assertFalse(audit["causes"]["K4_green_overlap"]["applies"])
        self.assertEqual(audit["signals"]["S1"]["shape_frames_regions_colours"], {"598x15x3": 672})
        report = aggregate(V13_AUDIT, "v13_audit/AUDIT_REPORT.md").decode()
        self.assertIn("REJECTED CONFIRMED. CLEANUP CLEARED.", report)
        self.assertIn("598 frames × 15 regions × 3 colours", report)
        self.assertIn("non-skin patch", report)

    def test_v14_cross_model_audit(self):
        audit = json.loads(aggregate(AUDIT, "v14_audit/counts.json"))
        trainer = json.loads(aggregate(TRAINER, "v14_blood/counts.json"))
        report = aggregate(AUDIT, "v14_audit/AUDIT_REPORT.md").decode()
        self.assertIn("Verdict: REJECTED CONFIRMED. CLEANUP CLEARED.", report)
        self.assertTrue(audit["held_folder"]["unchanged"])
        self.assertEqual(audit["J"]["J3"]["public_report_sha256"], REPORT_SHA256)
        self.assertTrue(audit["J"]["J3"]["byte_identical"])
        self.assertEqual(audit["J"]["J4"]["head"], SNAPSHOT)
        self.assertEqual(audit["J"]["J4"]["gates"], 15)
        self.assertEqual(audit["J"]["J4"]["gates_passed"], 14)
        self.assertEqual(audit["J"]["J4"]["failed"], ["overall_yield_gain"])
        self.assertTrue(audit["J"]["J2"]["all_pass"])
        self.assertEqual(sum(audit["R"]["R1_R2"]["scored"].values()), 4390)
        self.assertEqual(audit["R"]["R1_R2"]["differences"], 0)
        self.assertEqual(audit["T"]["T1"]["windows"], 48754)
        self.assertEqual(audit["T"]["T1"]["differ_from_held"], [])
        self.assertEqual(audit["T"]["T1"]["differ_from_published"], [])
        self.assertEqual(
            audit["R"]["R3"]["report"]["numbers"]
            + audit["R"]["R3"]["fits"]["numbers"]
            + audit["T"]["T1"]["numbers"],
            1729,
        )
        self.assertEqual(audit["R"]["R3"]["report"]["differ"], [])
        self.assertEqual(audit["R"]["R3"]["fits"]["differ"], [])
        self.assertEqual(audit["V"]["V1"]["encodes"], 84)
        self.assertEqual(audit["V"]["V1"]["windows"], 672)
        self.assertEqual(audit["V"]["V1"]["windows_with_other_gaps_or_flags"], 0)
        self.assertEqual(audit["V"]["V2"]["over_1_percent"], 0)
        self.assertEqual(audit["V"]["V3"]["over_1_percent"], 0)
        self.assertEqual(audit["H"]["H1"]["patch"]["mean_colour_counts_as_skin"], 0)
        self.assertEqual(audit["H"]["H3"]["unsteady_windows"], 121)
        self.assertAlmostEqual(audit["H"]["H3"]["unsteady_percent"], 23.4, places=1)
        bg = trainer["report"]["bg_stats"]
        self.assertEqual([bg["usable_attempts"], bg["usable_with_valid_bg"]], [518, 518])
        self.assertEqual(bg["usable_bg_valid_frac_median"], 0.9477)
        self.assertEqual(trainer["report"]["windows"]["all"]["v14"],
                         trainer["report"]["windows"]["all"]["v04"])
        self.assertEqual(trainer["report"]["windows"]["all"]["v14"],
                         dict(attempts=672, accepted=158, within5=145, over10=6, participants=23))
        self.assertEqual(trainer["report"]["windows"]["all"]["head_only"]["accepted"], 0)
        self.assertEqual(trainer["report"]["moves"]["all"]["released"], 0)
        self.assertEqual(trainer["report"]["moves"]["all"]["changed_or_lost"], 0)
        total_neg = 0
        for key, size in dict(controls=1000, fresh=1000, hard=300, hard_v11=300, paired=518).items():
            record = trainer["report"]["noise"][key]
            self.assertEqual(record["head_only"]["negatives"], dict(total=size, accepted=0))
            self.assertEqual(record["v04"]["negatives"], record["v14"]["negatives"])
            total_neg += size
        self.assertEqual(total_neg, 3118)
        self.assertEqual(trainer["redteam"]["blind_bg"]["max_score_increase_with_bg"], 0.0)
        self.assertEqual(trainer["redteam"]["blind_bg"]["opened_by_patch_total"], 0)
        self.assertTrue(trainer["redteam"]["gates"]["BL_zero_d7_hole"])
        self.assertFalse(trainer["redteam"]["gates"]["NS_non_silent"])
        self.assertEqual(trainer["redteam"]["non_silence"]["head_only_fit_releases"], 0)
        self.assertEqual(trainer["redteam"]["non_silence"]["head_only_locked_tones_exact"], 0)
        self.assertEqual(trainer["redteam"]["non_silence"]["head_only_fresh_tones_exact"], 0)
        self.assertEqual(trainer["redteam"]["non_silence"]["still_blood_pulse_head_within5"], 63)
        levels = [d["level"] for d in trainer["report"]["fits"].values()]
        self.assertAlmostEqual(min(levels), 11.5821, places=4)
        self.assertAlmostEqual(max(levels), 21.2135, places=4)
        replay = audit["D"]["replay"]
        self.assertTrue(replay["exact"])
        self.assertEqual(len(replay["digests_equal_published"]), 5)
        self.assertTrue(all(replay["digests_equal_published"].values()))
        frozen = audit["D"]["D1"]["table"]["frozen"]
        self.assertEqual([frozen["v04"], frozen["total"], frozen["releases"], frozen["wrong"]],
                         [145, 155, 10, 0])
        lit_gates = audit["D"]["rules"]["Y3"]["gates"]
        self.assertFalse(audit["D"]["rules"]["Y3"]["holds"])
        self.assertEqual(sum(not v for v in lit_gates.values()), 3)
        unified = audit["added_later"]["anchor"]["on FIT"]["with_the_spatial_limit"]
        self.assertEqual(unified["all"]["within5"], 150)
        self.assertEqual(unified["avi"]["within5"], 99)
        self.assertEqual(unified["28"]["within5"], 50)
        self.assertEqual(unified["43"]["within5"], 1)
        whatif = audit["added_later"]["whatif"]["one rule for every reading, spatial limit for releases"]
        self.assertEqual([whatif["gates_passed"], whatif["gates"], whatif["failed"]], [15, 15, []])
        cells = audit["added_later"]["anchor"]["lamps"]["real"]["cells"]
        colours = ("green moderate", "magenta moderate", "cyan moderate")
        denom = sum(cells[c]["windows"] for c in colours)
        v04_bad = sum(cells[c]["bad_readings_of_v04"] for c in colours)
        bad_06 = sum(cells[c]["left"]["calm"]["0.06"]
                     + cells[c]["added_with_the_spatial_limit"]["calm"]["0.06"] for c in colours)
        bad_12 = sum(cells[c]["left"]["calm"]["0.12"]
                     + cells[c]["added_with_the_spatial_limit"]["calm"]["0.12"] for c in colours)
        self.assertEqual(round(100 * v04_bad / denom), 82)
        self.assertEqual(round(100 * bad_06 / denom), 5)
        self.assertEqual(round(100 * bad_12 / denom), 2)

    def test_sibling_history(self):
        result = trials("\n".join(self.history), self.report)
        for table in ("summary", "detail"):
            positions = [result[table].index(f"<th>{name}</th>")
                         for name in ("v0.10", "v0.11", "v0.12", "v0.13", "v0.14")]
            self.assertEqual(positions, sorted(positions))
            for name in ("v0.10", "v0.11", "v0.12", "v0.13", "v0.14"):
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
        self.extra["failed"].remove("overall_yield_gain")
        with self.assertRaises(ValueError):
            self.append()

    def test_identifier(self):
        self.extra["trial"]["id"] = "<script>"
        with self.assertRaises(ValueError):
            self.append()
