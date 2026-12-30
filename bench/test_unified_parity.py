"""Cross-feature integration parity tests for unified bench CLI and schema.

Verifies that original bench scoring, within-person pulse-change gates (G2-G4),
and dual-metric skin-tone fairness gates (G1-G6) plus optional raw_bpm/quality
schema fields interoperate cleanly with zero schema or CLI conflicts.
"""
import contextlib
import io
import json
from pathlib import Path
import random
import tempfile
import unittest

from bench import change_gates, fairness_gates, schema, score
from bench.__main__ import main

HERE = Path(__file__).resolve().parent


def _run_cli(argv):
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            main(argv)
        except SystemExit as exc:
            code = 0 if exc.code is None else int(exc.code)
    return code, stdout.getvalue(), stderr.getvalue()


def _build_shared_cohort(seed=7, include_raw_and_quality=True):
    """Build one mirrxor-bench/1 cohort valid for validate, score, change-gates, and fairness-gates."""
    rng = random.Random(seed)
    tones = ("I-II", "III-IV", "V-VI")
    records = []
    # 12 people per tone group (36 total) satisfies both change-gates (>=10/group)
    # and fairness-gates (>=5/stratum) with clean within-person shifts and balanced coverage.
    for t_idx, tone in enumerate(tones):
        for local_i in range(12):
            pid = "p_%d_%02d" % (t_idx, local_i)
            rest_hr = rng.uniform(58.0, 82.0)
            act_shift = rng.gauss(22.0, 7.5)
            rec_shift = act_shift * 0.52 + rng.gauss(0.0, 3.5)
            personal_offset = rng.gauss(0.0, 0.4)
            blocks = (
                [("rest", 0.0)] * 4
                + [("activity", act_shift)] * 3
                + [("recovery", rec_shift)] * 3
            )
            for w_idx, (state, shift) in enumerate(blocks):
                wid = "%s_w%02d" % (pid, w_idx)
                ref = max(35.0, min(195.0, rest_hr + shift + rng.gauss(0.0, 1.0)))
                for cond, noise_sd in (("original", 1.1), ("crf28", 1.4)):
                    # Keep 90% acceptance uniformly across strata (1 abstained rest window per person).
                    abstain = (w_idx == 0)
                    pos_pred = max(25.0, min(250.0, ref + rng.gauss(0.0, 1.8)))
                    raw_pred = max(25.0, min(250.0, ref + personal_offset + rng.gauss(0.0, noise_sd)))
                    pos_est = {"method": "pos", "bpm": round(pos_pred, 3), "latency_s": 0.05}
                    if abstain:
                        trk_est = {
                            "method": "unified_tracker",
                            "bpm": None,
                            "reasons": ["low_snr"],
                            "latency_s": 0.06,
                        }
                        if include_raw_and_quality:
                            trk_est["raw_bpm"] = round(raw_pred, 3)
                            trk_est["quality"] = 0.25
                    else:
                        trk_est = {
                            "method": "unified_tracker",
                            "bpm": round(raw_pred, 3),
                            "latency_s": 0.06,
                        }
                        if include_raw_and_quality:
                            trk_est["raw_bpm"] = round(raw_pred, 3)
                            trk_est["quality"] = 0.90
                    if include_raw_and_quality:
                        pos_est["raw_bpm"] = round(pos_pred, 3)
                        pos_est["quality"] = 0.85
                    records.append({
                        "schema": "mirrxor-bench/1",
                        "person_id": pid,
                        "day": 0,
                        "start_s": float(w_idx * 20),
                        "duration_s": 20.0,
                        "window_id": wid,
                        "role": "test",
                        "condition": cond,
                        "reference_bpm": round(ref, 3),
                        "subgroups": {"tone": tone, "state": state},
                        "estimates": [pos_est, trk_est],
                    })
    return records


def _write_jsonl(path, records):
    path.write_text(
        "\n".join(json.dumps(r, allow_nan=False) for r in records) + "\n",
        encoding="utf-8",
    )


class UnifiedBenchParityChecks(unittest.TestCase):
    def test_cli_help_lists_all_six_subcommands_and_subcommand_help(self):
        code, out, err = _run_cli(["--help"])
        self.assertEqual(code, 0, err)
        for cmd in ("export-v02", "validate", "score", "aggregate",
                    "change-gates", "fairness-gates"):
            self.assertIn(cmd, out)

        for cmd in ("change-gates", "fairness-gates", "score", "validate"):
            c_code, c_out, c_err = _run_cli([cmd, "--help"])
            self.assertEqual(c_code, 0, c_err)
            self.assertIn(cmd, c_out)

    def test_window_schema_json_matches_schema_py_contract(self):
        doc = json.loads((HERE / "window.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["$id"], "mirrxor-bench/1")
        self.assertEqual(set(doc["required"]), set(schema.REQUIRED))
        self.assertEqual(
            set(doc["properties"]),
            set(schema.REQUIRED) | set(schema.OPTIONAL),
        )
        est_schema = doc["properties"]["estimates"]["items"]
        self.assertEqual(set(est_schema["required"]), set(schema.ESTIMATE_REQUIRED))
        self.assertEqual(
            set(est_schema["properties"]),
            set(schema.ESTIMATE_REQUIRED) | set(schema.ESTIMATE_OPTIONAL),
        )
        self.assertIn("raw_bpm", est_schema["properties"])
        self.assertIn("quality", est_schema["properties"])

    def test_shared_jsonl_passes_validate_score_change_gates_and_fairness_gates(self):
        with_raw = _build_shared_cohort(seed=7, include_raw_and_quality=True)
        without_raw = _build_shared_cohort(seed=7, include_raw_and_quality=False)

        with tempfile.TemporaryDirectory() as tmp:
            p_raw = Path(tmp) / "shared_with_raw.jsonl"
            p_plain = Path(tmp) / "shared_plain.jsonl"
            _write_jsonl(p_raw, with_raw)
            _write_jsonl(p_plain, without_raw)

            # 1. validate
            code, out, err = _run_cli(["validate", str(p_raw)])
            self.assertEqual(code, 0, err)
            self.assertIn("%d records valid" % len(with_raw), out)

            # 2. score invariance to optional raw_bpm / quality
            code_a, out_a, err_a = _run_cli(["score", str(p_raw), "--resamples", "50", "--seed", "3"])
            code_b, out_b, err_b = _run_cli(["score", str(p_plain), "--resamples", "50", "--seed", "3"])
            self.assertEqual(code_a, 0, err_a)
            self.assertEqual(code_b, 0, err_b)
            self.assertEqual(json.loads(out_a), json.loads(out_b))

            # 3. change-gates JSON + Markdown on the same file
            cg_code, cg_out, cg_err = _run_cli([
                "change-gates", str(p_raw), "--resamples", "50", "--seed", "11", "--format", "json"
            ])
            self.assertEqual(cg_code, 0, cg_err)
            cg_report = json.loads(cg_out)
            self.assertTrue(cg_report["arms"]["unified_tracker"]["passed"])
            self.assertTrue(cg_report["arms"]["unified_tracker"]["G2"]["passed"])
            self.assertTrue(cg_report["arms"]["unified_tracker"]["G3"]["passed"])
            self.assertTrue(cg_report["arms"]["unified_tracker"]["G4"]["passed"])
            json.dumps(cg_report, allow_nan=False)
            self.assertNotIn("p_0_00", cg_out)

            cg_md_code, cg_md_out, cg_md_err = _run_cli([
                "change-gates", str(p_raw), "--resamples", "50", "--seed", "11", "--format", "markdown"
            ])
            self.assertEqual(cg_md_code, 0, cg_md_err)
            self.assertIn("within-person pulse-change gates", cg_md_out)
            self.assertIn("unified_tracker", cg_md_out)

            # 4. fairness-gates JSON + Markdown (multi-tier: original + crf28) on the exact same file
            fg_code, fg_out, fg_err = _run_cli([
                "fairness-gates", str(p_raw),
                "--condition", "original", "--tier2-condition", "crf28",
                "--arm", "unified_tracker", "--format", "json",
            ])
            self.assertEqual(fg_code, 0, fg_err)
            fg_report = json.loads(fg_out)
            self.assertEqual(fg_report["mode"], "multi_tier")
            self.assertTrue(fg_report["arms"]["unified_tracker"]["joint_release_pass"])
            self.assertTrue(fg_report["arms"]["unified_tracker"]["tier1"]["release_pass"])
            self.assertTrue(fg_report["arms"]["unified_tracker"]["tier2"]["release_pass"])
            json.dumps(fg_report, allow_nan=False)
            self.assertNotIn("p_0_00", fg_out)

            fg_md_code, fg_md_out, fg_md_err = _run_cli([
                "fairness-gates", str(p_raw),
                "--condition", "original", "--tier2-condition", "crf28",
                "--arm", "unified_tracker", "--format", "markdown",
            ])
            self.assertEqual(fg_md_code, 0, fg_md_err)
            self.assertIn("dual-metric skin-tone fairness gates", fg_md_out)
            self.assertIn("unified_tracker", fg_md_out)
            self.assertNotIn("p_0_00", fg_md_out)

    def test_synthetic_cli_subcommands_coexist_cleanly(self):
        cg_code, cg_out, cg_err = _run_cli([
            "change-gates", "--synthetic", "--cohorts", "1", "--people", "30",
            "--resamples", "20", "--seed", "0", "--format", "json",
        ])
        self.assertEqual(cg_code, 0, cg_err)
        self.assertEqual(json.loads(cg_out)["kind"], "pulse_change_gates_study")

        fg_code, fg_out, fg_err = _run_cli([
            "fairness-gates", "--synthetic", "--cohorts", "1",
            "--people-per-stratum", "5", "--windows-per-person", "6",
            "--seed", "0", "--format", "json",
        ])
        self.assertEqual(fg_code, 0, fg_err)
        self.assertEqual(json.loads(fg_out)["kind"], "fairness_gates_study")

    def test_reverse_invalid_raw_bpm_fails_closed_across_all_subcommands(self):
        bad_records = _build_shared_cohort(seed=3, include_raw_and_quality=True)[:2]
        bad_records[0]["estimates"][1]["raw_bpm"] = "secret-bad-raw-bpm"

        with tempfile.TemporaryDirectory() as tmp:
            bad_path = Path(tmp) / "bad.jsonl"
            _write_jsonl(bad_path, bad_records)
            for argv in (
                ["validate", str(bad_path)],
                ["score", str(bad_path)],
                ["change-gates", str(bad_path)],
                ["fairness-gates", str(bad_path)],
            ):
                code, out, err = _run_cli(argv)
                self.assertEqual(code, 2, (argv, out, err))
                self.assertNotIn("secret-bad-raw-bpm", out + err)

    def test_reverse_conflicting_cli_flags_rejected(self):
        for argv in (
            ["change-gates"],
            ["change-gates", "dummy.jsonl", "--synthetic"],
            ["fairness-gates"],
            ["fairness-gates", "dummy.jsonl", "--synthetic"],
        ):
            code, _, _ = _run_cli(argv)
            self.assertEqual(code, 2, argv)


if __name__ == "__main__":
    unittest.main()
