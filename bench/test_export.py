"""Synthetic v0.2 runs only. Never read the local study directory."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import export, schema, score
from .__main__ import main


def synthetic_run():
    def sample(pos, model):
        return dict(start_s=0, end_s=20, target=90, pos_bpm=pos, bpm=model,
                    pos_reasons=[] if pos else ["cut"],
                    reasons=[] if model else ["missing_crop"],
                    elapsed=5, source="private-marker")

    return [dict(original=sample(90, 90), crf28=sample(pos, model),
                 crf43=sample(None, None))
            for pos, model in [(96, 93), (110, None), (None, 95), (None, None)]]


class ExportChecks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        private = patch.object(export, "PRIVATE", root)
        private.start()
        self.addCleanup(private.stop)
        self.source = root / "records.json"
        self.target = root / "bench-v02.jsonl"
        self.source.write_text(json.dumps(synthetic_run()))

    def test_round_trip(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            main(["export-v02"])
        self.assertEqual(output.getvalue(), "12 records written to .private/bench-v02.jsonl\n")
        self.assertEqual(self.target.stat().st_mode & 0o077, 0)
        self.assertNotIn("private-marker", self.target.read_text())
        records = schema.load(self.target)
        report = score.score(records)
        self.assertEqual(report["inputs"]["people"], 4)
        self.assertIn("latency", report["not_evaluated"])
        split = report["splits"]["held_out_people"]
        harsh = split["conditions"]["crf28"]
        self.assertEqual(harsh["arms"]["pos"]["reasons"], {"cut": 2})
        self.assertEqual(harsh["arms"]["rhythmformer"]["reasons"], {"missing_crop": 2})
        pair = harsh["versus_baseline"]["rhythmformer"]
        self.assertEqual((pair["shared_windows"], pair["delta_mae"]), (1, -3))
        self.assertEqual((pair["baseline_only"]["mae"], pair["arm_only"]["mae"]), (20, 5))
        changes = split["compression"]["crf28"]
        self.assertEqual(changes["arms"]["pos"]["delta_mae"], 13)
        self.assertEqual(changes["arms"]["rhythmformer"]["delta_mae"], 4)
        self.assertEqual(changes["versus_baseline"]["rhythmformer"],
                         dict(jointly_matched_windows=1, baseline_delta_mae=6,
                              arm_delta_mae=3, difference=-3))
        self.assertIsNone(split["compression"]["crf43"]["arms"]["pos"]["delta_mae"])

    def test_refuse_aggregates_and_incomplete_or_invalid_runs(self):
        self.target.write_text("prior")
        bad = [dict(conditions={}), synthetic_run()[:3]]
        for change in (dict(target=99), dict(end_s=19), dict(pos_bpm=None),
                       dict(bpm=None, reasons=["private-marker"])):
            run = synthetic_run()
            run[0]["original"].update(change)
            bad.append(run)
        run = synthetic_run()
        del run[0]["crf43"]
        bad.append(run)
        for data in bad:
            self.source.write_text(json.dumps(data))
            with self.assertRaises(schema.ValidationError) as error:
                export.export_v02()
            self.assertNotIn("private-marker", str(error.exception))
            self.assertEqual(self.target.read_text(), "prior")

    def test_output_does_not_follow_symlink(self):
        self.target.symlink_to(self.source)
        before = self.source.read_bytes()
        export.export_v02()
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(self.source.read_bytes(), before)
