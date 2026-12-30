"""Single-threaded unit and cohort tests for bench.change_gates.

Run from the project root:
  python3 -m unittest -v bench.test_change_gates
All inputs are synthetic. No participant data, cameras, or network access.
"""
import ast
import contextlib
import io
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from bench import change_gates, render, schema, score
from bench.__main__ import main

HERE = Path(__file__).resolve().parent


def _make_hand_records(people_count=12, states=(("activity", 20.0), ("recovery", 10.0)),
                       transform=None, tones=("I-II", "III-IV"), conditions=("original",),
                       cond_transform=None, active_abstain=None):
    """Build deterministic hand-crafted mirrxor-bench/1 records for gate boundary tests."""
    rows = []
    for i in range(people_count):
        pid = "P%02d" % i
        rest = 65.0 + 1.5 * i
        # Deterministic spread in [-6, +6] BPM (between-person SD ~ 3.8 BPM).
        spread = (i - (people_count - 1) / 2.0) * (12.0 / max(1, people_count - 1))
        tone = tones[i % len(tones)] if tones else None
        sub_base = dict(tone=tone) if tone is not None else {}

        plan = [("rest", 0.0), ("rest", 0.0)]
        for st_name, st_mean in states:
            plan.append((st_name, st_mean + spread))
            plan.append((st_name, st_mean + spread))

        for slot, (st_name, delta) in enumerate(plan):
            ref = rest + delta
            wid = "%s-d0-w%02d" % (pid, slot)
            sub = dict(sub_base, state=st_name)
            for cond in conditions:
                if active_abstain and st_name != "rest" and active_abstain(i, slot, cond):
                    pred = None
                    est = dict(method="arm", bpm=None, reasons=["insufficient_signal"])
                else:
                    fn = (cond_transform or {}).get(cond, transform)
                    if fn is None:
                        pred = ref
                    else:
                        pred = fn(i, tone, st_name, rest, delta, cond)
                    est = dict(method="arm", bpm=round(pred, 4))
                rows.append(dict(
                    person_id=pid, day=0, start_s=float(20 * slot), duration_s=20.0,
                    window_id=wid, role="test", condition=cond,
                    reference_bpm=round(ref, 4), subgroups=sub, estimates=[est],
                ))
    return schema.validate_records(rows)


class MetricHelperChecks(unittest.TestCase):
    def test_slope_and_pearson_r_by_hand(self):
        self.assertAlmostEqual(change_gates.slope([0, 1, 2, 3], [5, 7, 9, 11]), 2.0, places=6)
        self.assertAlmostEqual(change_gates.pearson_r([0, 1, 2, 3], [5, 7, 9, 11]), 1.0, places=6)
        self.assertAlmostEqual(change_gates.pearson_r([0, 1, 2, 3], [11, 9, 7, 5]), -1.0, places=6)
        self.assertAlmostEqual(change_gates.slope([1, 2, 3], [5, 5, 5]), 0.0, places=6)
        self.assertIsNone(change_gates.pearson_r([1, 2, 3], [5, 5, 5]))
        self.assertIsNone(change_gates.slope([4, 4, 4], [1, 2, 3]))
        self.assertIsNone(change_gates.slope([1], [2]))
        self.assertIsNone(change_gates.pearson_r([1], [2]))

    def test_lopo_maneuver_baseline_excludes_self(self):
        rows = [
            dict(person="a", state="act", reference=10.0, predicted=10.0),
            dict(person="b", state="act", reference=20.0, predicted=20.0),
            dict(person="c", state="act", reference=30.0, predicted=30.0),
        ]
        preds = change_gates._lopo_maneuver_baseline(rows)
        # For a: mean(20, 30)=25; for b: mean(10, 30)=20; for c: mean(10, 20)=15.
        self.assertEqual(preds, [25.0, 20.0, 15.0])


class HandWorkedGateChecks(unittest.TestCase):
    def test_perfect_tracker_with_personal_offset_passes_all_gates(self):
        records = _make_hand_records(
            people_count=20,
            transform=lambda i, tone, st, rest, delta, cond: rest + (i - 10) * 1.5 + delta,
            tones=("I-II", "III-IV"),
            conditions=("original", "crf28"),
        )
        res = change_gates.evaluate_arm(records, "arm", min_people=10, min_group_people=10)
        self.assertTrue(res["passed"])
        self.assertEqual(res["failed"], [])
        self.assertAlmostEqual(res["G2"]["overall_slope"], 1.0, places=5)
        self.assertAlmostEqual(res["G2"]["overall_r"], 1.0, places=5)
        self.assertAlmostEqual(res["G3"]["change_mae"], 0.0, places=5)
        self.assertAlmostEqual(res["G3"]["skill_vs_rest"], 1.0, places=5)
        self.assertAlmostEqual(res["G3"]["skill_vs_maneuver"], 1.0, places=5)
        self.assertEqual(res["G3"]["missed_share"], 0.0)
        self.assertTrue(res["G4"]["passed"])

    def test_resting_mean_memorizer_fails_g2_g3_g4(self):
        records = _make_hand_records(
            people_count=20,
            transform=lambda i, tone, st, rest, delta, cond: rest,
            tones=("I-II", "III-IV"),
        )
        res = change_gates.evaluate_arm(records, "arm", min_people=10, min_group_people=10)
        self.assertFalse(res["passed"])
        self.assertEqual(res["failed"], ["G2", "G3", "G4"])
        self.assertAlmostEqual(res["G2"]["overall_slope"], 0.0, places=6)
        self.assertIsNone(res["G2"]["overall_r"])
        self.assertAlmostEqual(res["G3"]["skill_vs_rest"], 0.0, places=6)
        self.assertAlmostEqual(res["G3"]["missed_share"], 1.0, places=6)

    def test_high_contrast_maneuver_predictor_caught_by_within_g2_and_maneuver_g3(self):
        # Even when between-state contrast (+30 vs -25) lets overall slope, overall r,
        # and skill_vs_rest pass, within-state G2 and skill_vs_maneuver catch it cleanly.
        means = {"activity": 30.0, "drop": -25.0, "rest": 0.0}
        records = _make_hand_records(
            people_count=20,
            states=(("activity", 30.0), ("drop", -25.0)),
            transform=lambda i, tone, st, rest, delta, cond: rest + means[st],
            tones=("I-II", "III-IV"),
        )
        res = change_gates.evaluate_arm(records, "arm", min_people=10, min_group_people=10)
        self.assertTrue(res["G2"]["overall_passed"])
        self.assertFalse(res["G2"]["within_passed"])
        self.assertFalse(res["G2"]["passed"])
        self.assertTrue(res["G3"]["rest_passed"])
        self.assertFalse(res["G3"]["maneuver_passed"])
        self.assertFalse(res["G3"]["passed"])
        self.assertFalse(res["passed"])

    def test_damped_and_over_amplified_trackers_fail_g2(self):
        for gain in (0.45, 1.60):
            records = _make_hand_records(
                people_count=20,
                transform=lambda i, tone, st, rest, delta, cond, g=gain: rest + g * delta,
                tones=("I-II", "III-IV"),
            )
            res = change_gates.evaluate_arm(records, "arm", min_people=10, min_group_people=10)
            self.assertFalse(res["G2"]["passed"], "gain %.2f should fail G2" % gain)
            self.assertFalse(res["passed"])

    def test_wrong_direction_and_missed_share_limit(self):
        # 10 people x 2 states x 2 windows = 40 active windows; make every delta >= 10.
        def build_with_misses(miss_people):
            def fn(i, tone, st, rest, delta, cond):
                if i < miss_people and st == "activity":
                    return rest - 8.0   # wrong sign counts as missed even though |pred| >= 3
                return rest + delta
            return _make_hand_records(
                people_count=10,
                states=(("activity", 26.0), ("recovery", 16.0)),
                transform=fn,
                tones=None,
                conditions=("original", "crf28"),
            )
        # 1 person misses 2/40 = 5% <= 10% -> missed_passed True.
        ok = change_gates.evaluate_arm(build_with_misses(1), "arm", min_people=10)
        self.assertTrue(ok["G3"]["missed_passed"])
        self.assertAlmostEqual(ok["G3"]["missed_share"], 0.05, places=6)
        # 3 people miss 6/40 = 15% > 10% -> missed_passed False.
        bad = change_gates.evaluate_arm(build_with_misses(3), "arm", min_people=10)
        self.assertFalse(bad["G3"]["missed_passed"])
        self.assertAlmostEqual(bad["G3"]["missed_share"], 0.15, places=6)
        self.assertFalse(bad["G3"]["passed"])

    def test_selective_abstention_fails_evaluability(self):
        records = _make_hand_records(
            people_count=12,
            active_abstain=lambda i, slot, cond: i < 4,  # drops 33% of active windows (< 80%)
            tones=None,
            conditions=("original", "crf28"),
        )
        res = change_gates.evaluate_arm(records, "arm", min_people=10)
        self.assertFalse(res["evaluable"]["passed"])
        self.assertFalse(res["passed"])
        self.assertEqual(res["failed"], ["evaluable", "G2", "G3", "G4"])

    def test_static_and_resting_only_fail_closed(self):
        static_records = _make_hand_records(
            people_count=20, states=(("activity", 0.0), ("recovery", 0.0)),
            transform=lambda i, tone, st, rest, delta, cond: rest,
            tones=("I-II", "III-IV"),
        )
        # Override references to be tiny jitter (< 2 BPM) so no shift reaches threshold.
        for r in static_records:
            r["reference_bpm"] = 70.0 + (0.5 if r["subgroups"]["state"] != "rest" else 0.0)
            r["estimates"]["arm"]["bpm"] = r["reference_bpm"]
        res = change_gates.evaluate_arm(static_records, "arm", min_people=10, min_group_people=10)
        self.assertFalse(res["evaluable"]["passed"])
        self.assertFalse(res["passed"])

        rest_only = [r for r in static_records if r["subgroups"]["state"] == "rest"]
        res2 = change_gates.evaluate_arm(rest_only, "arm", min_people=10, min_group_people=10)
        self.assertFalse(res2["evaluable"]["passed"])
        self.assertFalse(res2["passed"])

    def test_g4_axes_subgroup_only_encode_only_and_missing_axis(self):
        # Subgroup-only axis: degrades dark skin -> fails G4 only (or G4 gap).
        records_sub = _make_hand_records(
            people_count=20,
            transform=lambda i, tone, st, rest, delta, cond: (
                rest + (0.45 if tone == "V-VI" else 1.0) * delta),
            tones=("I-II", "V-VI"),
            conditions=("original",),
        )
        res_sub = change_gates.evaluate_arm(records_sub, "arm", min_people=10, min_group_people=10)
        self.assertTrue(res_sub["G4"]["subgroup"]["evaluated"])
        self.assertFalse(res_sub["G4"]["encode"]["evaluated"])
        self.assertFalse(res_sub["G4"]["passed"])

        # Encode-only axis: clean on original, degraded on crf28 -> passes G2/G3, fails G4.
        records_enc = _make_hand_records(
            people_count=12,
            tones=None,
            conditions=("original", "crf28"),
            cond_transform={
                "original": lambda i, tone, st, rest, delta, cond: rest + delta,
                "crf28": lambda i, tone, st, rest, delta, cond: rest + 0.45 * delta,
            },
        )
        res_enc = change_gates.evaluate_arm(records_enc, "arm", min_people=10)
        self.assertTrue(res_enc["G2"]["passed"])
        self.assertTrue(res_enc["G3"]["passed"])
        self.assertFalse(res_enc["G4"]["subgroup"]["evaluated"])
        self.assertTrue(res_enc["G4"]["encode"]["evaluated"])
        self.assertFalse(res_enc["G4"]["passed"])

        # Neither subgroup nor secondary encode -> G4 fails closed.
        records_none = _make_hand_records(
            people_count=12, tones=None, conditions=("original",))
        res_none = change_gates.evaluate_arm(records_none, "arm", min_people=10)
        self.assertTrue(res_none["G2"]["passed"])
        self.assertTrue(res_none["G3"]["passed"])
        self.assertFalse(res_none["G4"]["passed"])
        self.assertIn("no subgroup or encode", res_none["G4"]["reason"])


class SyntheticCohortChecks(unittest.TestCase):
    def test_synthetic_cohort_is_valid_bench_schema_and_reproducible(self):
        first = change_gates.build_synthetic_cohort(count=30, seed=7)
        second = change_gates.build_synthetic_cohort(count=30, seed=7)
        self.assertEqual(first, second)
        # Valid under bench.score.Bench with any arm chosen as baseline.
        bench_obj = score.Bench(first, baseline="resting_mean_memorizer")
        self.assertEqual(len(bench_obj.tests), 300)
        rep = change_gates.score_change_gates(first)
        md = render.change_gates(rep)
        # Reports never contain person_id or window_id identifiers.
        blob = json.dumps(rep) + md
        for r in first:
            self.assertNotIn(r["person_id"], blob)
            self.assertNotIn(r["window_id"], blob)

    def test_cohort_study_separates_failure_models_from_clean_tracker(self):
        study = change_gates.run_cohort_study(cohorts=20, count=60, seed=0, resamples=200)
        dyn = study["regimes"]["dynamic"]
        stat = study["regimes"]["static_low_variance"]

        for faulty in (
            "resting_mean_memorizer",
            "maneuver_only_predictor",
            "lagged_damped_tracker",
            "weak_dark_skin_tracker",
            "weak_crf28_tracker",
        ):
            self.assertEqual(dyn[faulty]["passed_all"], 0, "%s should fail dynamic" % faulty)

        # Specific gate discrimination checks:
        self.assertEqual(dyn["weak_crf28_tracker"]["g2_passed"], 20)
        self.assertEqual(dyn["weak_crf28_tracker"]["g3_passed"], 20)
        self.assertEqual(dyn["weak_crf28_tracker"]["g4_passed"], 0)
        self.assertGreaterEqual(dyn["weak_dark_skin_tracker"]["g2_passed"], 15)
        self.assertEqual(dyn["weak_dark_skin_tracker"]["g4_passed"], 0)

        # Clean within-person change tracker passes >= 90% (expected 19-20 / 20).
        self.assertGreaterEqual(dyn["clean_change_tracker"]["passed_all"], 18)

        # Static low-variance cohort fails closed for every model including clean tracker.
        for model in change_gates.MODEL_ORDER:
            self.assertEqual(stat[model]["passed_all"], 0)
            self.assertEqual(stat[model]["evaluable_passed"], 0)

    def test_same_answer_under_another_hash_seed(self):
        code = (
            "import json; from bench import change_gates; "
            "print(json.dumps(change_gates.run_cohort_study(cohorts=2, count=30, seed=3), sort_keys=True))"
        )
        root = HERE.parent
        outputs = []
        for hseed in ("1", "99999"):
            env = dict(
                PATH="/usr/bin:/bin:/opt/homebrew/bin",
                PYTHONHASHSEED=hseed,
                OMP_NUM_THREADS="1",
                OPENBLAS_NUM_THREADS="1",
                MKL_NUM_THREADS="1",
                VECLIB_MAXIMUM_THREADS="1",
            )
            for key in ("TMPDIR", "PYTHONPYCACHEPREFIX"):
                if key in os.environ:
                    env[key] = os.environ[key]
            proc = subprocess.run(
                [sys.executable, "-c", code],
                cwd=str(root), env=env, capture_output=True, text=True, check=True,
            )
            outputs.append(proc.stdout)
        self.assertEqual(outputs[0], outputs[1])


class CliAndComplianceChecks(unittest.TestCase):
    def call(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                main([str(a) for a in argv])
                code = 0
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def test_cli_file_and_synthetic_modes(self):
        code, out, _ = self.call(
            "change-gates", "--synthetic", "--cohorts", 2, "--people", 30, "--format", "markdown")
        self.assertEqual(code, 0)
        self.assertIn("## Dynamic", out)
        self.assertIn("## Static low variance", out)
        self.assertIn("clean_change_tracker", out)

        records = change_gates.build_synthetic_cohort(count=30, seed=5)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cohort.jsonl"
            # Convert validated record dict estimates back to JSONL list format.
            lines = []
            for r in records:
                raw = dict(
                    schema=schema.SCHEMA if hasattr(schema, "SCHEMA") else "mirrxor-bench/1",
                    person_id=r["person_id"], day=r["day"], start_s=r["start_s"],
                    duration_s=r["duration_s"], window_id=r["window_id"],
                    role=r["role"], condition=r["condition"],
                    reference_bpm=r["reference_bpm"], subgroups=r["subgroups"],
                    estimates=[dict(method=e["method"], bpm=e["bpm"])
                               for e in r["estimates"].values()],
                )
                lines.append(json.dumps(raw))
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            code, out_json, _ = self.call("change-gates", path)
            self.assertEqual(code, 0)
            parsed = json.loads(out_json)
            self.assertEqual(parsed["kind"], "pulse_change_gates")
            self.assertTrue(parsed["arms"]["clean_change_tracker"]["passed"])
            self.assertFalse(parsed["arms"]["resting_mean_memorizer"]["passed"])
            self.assertFalse(parsed["arms"]["maneuver_only_predictor"]["passed"])

            code, out_md, _ = self.call("change-gates", path, "--format", "markdown")
            self.assertEqual(code, 0)
            self.assertIn("PASS", out_md)
            self.assertIn("FAIL", out_md)

        # Bad CLI usage exits with status 2.
        self.assertEqual(self.call("change-gates")[0], 2)
        self.assertEqual(self.call("change-gates", "--synthetic", "--cohorts", 0)[0], 2)

    def test_pure_stdlib_and_strictly_single_threaded(self):
        tree = ast.parse((HERE / "change_gates.py").read_text(encoding="utf-8"))
        allowed = {"collections", "math", "random", "statistics"}
        forbidden = {"multiprocessing", "threading", "concurrent", "urllib", "requests", "numpy", "torch"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertNotIn(top, forbidden)
                    self.assertIn(top, allowed)
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue
                top = (node.module or "").split(".")[0]
                self.assertNotIn(top, forbidden)
                self.assertIn(top, allowed)


if __name__ == "__main__":
    unittest.main()
