"""Run from the project root with python3 -m unittest -v bench.test_bench.

Every input here is synthetic. Expected values are worked by hand in the
comments or pinned by the regression fixture.
"""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from bench import aggregate, render, schema, score
from bench.__main__ import main
from bench.fixtures import make_synthetic

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixtures" / "synthetic_windows.jsonl"
GOLDEN = HERE / "fixtures" / "synthetic_report.json"
ROOT = HERE.parent


def est(method, bpm, cal=0, latency=None, reasons=None):
    out = dict(method=method, bpm=bpm, calibration_s=cal)
    if bpm is None:
        out["reasons"] = reasons or ["insufficient_signal"]
    if latency is not None:
        out["latency_s"] = latency
    return out


def row(person, window, estimates=(), ref=80, day=0, role="test", condition="original",
        start=0, **extra):
    return dict(person_id=person, window_id=window, day=day, start_s=start, role=role,
                condition=condition, reference_bpm=ref, estimates=list(estimates), **extra)


def run(rows, **options):
    options.setdefault("resamples", 200)
    return score.score(schema.validate_records(rows), **options)


def close(test, got, want, path="report"):
    """Equal structure, with floats compared to the six decimals the report keeps."""
    if isinstance(want, dict):
        test.assertEqual(set(got), set(want), path)
        for key in want:
            close(test, got[key], want[key], path + "." + key)
    elif isinstance(want, list):
        test.assertEqual(len(got), len(want), path)
        for index, pair in enumerate(zip(got, want)):
            close(test, pair[0], pair[1], "%s[%d]" % (path, index))
    elif isinstance(want, float) and isinstance(got, (int, float)):
        test.assertAlmostEqual(got, want, places=5, msg=path)
    else:
        test.assertEqual(got, want, path)


def original(report, split="held_out_people"):
    return report["splits"][split]["conditions"]["original"]


class SchemaChecks(unittest.TestCase):
    def rejects(self, record, pattern):
        with self.assertRaisesRegex(schema.ValidationError, pattern):
            schema.validate_records([record])

    def test_accepts_minimal_record(self):
        record = schema.validate_records([row("p1", "w1", [est("pos", 81)])])[0]
        self.assertEqual(record["duration_s"], 20)
        self.assertEqual(record["estimates"]["pos"]["bpm"], 81)
        self.assertIsNone(record["estimates"]["pos"]["raw_bpm"])
        self.assertIsNone(record["estimates"]["pos"]["quality"])

    def test_optional_raw_bpm_and_quality_backward_compatible(self):
        abstained_with_raw = dict(
            method="pos", bpm=None, raw_bpm=78.5, quality=0.31, reasons=["low_snr"]
        )
        accepted_no_raw = dict(method="model", bpm=80.0, quality=0.92)
        record = schema.validate_records(
            [row("p1", "w1", [abstained_with_raw, accepted_no_raw])]
        )[0]
        self.assertIsNone(record["estimates"]["pos"]["bpm"])
        self.assertEqual(record["estimates"]["pos"]["raw_bpm"], 78.5)
        self.assertEqual(record["estimates"]["pos"]["quality"], 0.31)
        self.assertIsNone(record["estimates"]["model"]["raw_bpm"])
        self.assertEqual(record["estimates"]["model"]["quality"], 0.92)

        # Scoring ignores optional raw_bpm / quality and matches records without them.
        with_raw = run([
            row("p1", "w1", [dict(method="pos", bpm=82, raw_bpm=82, quality=0.9)]),
            row("p1", "w2", [dict(method="pos", bpm=None, raw_bpm=95, quality=0.2,
                                  reasons=["low_snr"])]),
        ])
        without_raw = run([
            row("p1", "w1", [est("pos", 82)]),
            row("p1", "w2", [est("pos", None, reasons=["low_snr"])]),
        ])
        self.assertEqual(with_raw, without_raw)

        # Reverse checks: invalid raw_bpm fails closed without echoing values.
        self.rejects(row("p1", "w1", [dict(method="pos", bpm=None, raw_bpm=10,
                                           reasons=["low_snr"])]), "raw_bpm")
        self.rejects(row("p1", "w1", [dict(method="pos", bpm=None, raw_bpm=350,
                                           reasons=["low_snr"])]), "raw_bpm")
        self.rejects(row("p1", "w1", [dict(method="pos", bpm=None, raw_bpm=float("nan"),
                                           reasons=["low_snr"])]), "raw_bpm")
        self.rejects(row("p1", "w1", [dict(method="pos", bpm=None, raw_bpm=True,
                                           reasons=["low_snr"])]), "raw_bpm")
        try:
            schema.validate_records([row("p1", "w1", [dict(
                method="pos", bpm=None, raw_bpm="secret-bpm", reasons=["low_snr"])])])
        except schema.ValidationError as error:
            self.assertNotIn("secret-bpm", str(error))
        else:
            self.fail("non-numeric raw_bpm accepted")

    def test_rejects_unknown_and_missing_fields(self):
        self.rejects(row("p1", "w1", name="x"), "unknown")
        bad = row("p1", "w1")
        del bad["reference_bpm"]
        self.rejects(bad, "missing")
        self.rejects(row("p1", "w1", [dict(method="pos", bpm=80, waveform=[1])]), "unknown")

    def test_rejects_bad_values(self):
        self.rejects(row("p1", "w1", role="train"), "role")
        self.rejects(row("p1", "w1", day=True), "day")
        self.rejects(row("p1", "w1", day=1.5), "day")
        self.rejects(row("p1", "w1", ref=float("nan")), "reference_bpm")
        self.rejects(row("p1", "w1", ref=500), "reference_bpm")
        self.rejects(row("p1", "w1", [est("pos", 0)]), "bpm")
        self.rejects(row("p1", "w1", [dict(method="pos", bpm=None)]), "reason")
        self.rejects(row("p1", "w1", [dict(method="pos", bpm=80, reasons=["cut"])]), "reasons")
        self.rejects(row("p1", "w1", [est("pos", 80, latency=-1)]), "latency_s")
        self.rejects(row("p1", "w1", [est("pos", 80, cal=-5)]), "calibration_s")
        self.rejects(row("p1", "w1", [est("pos@60s", 80)]), "method")
        self.rejects(row("p1", "w1", [est("pos", 80), est("pos", 81)]), "duplicate")
        self.rejects(row("p1", "w1", subgroups=dict(tone=3)), "subgroups")
        self.rejects(row("p1", "w1", duration_s=0), "duration_s")
        self.rejects(row("p1", "w1", schema="other/9"), "schema")

    def test_messages_do_not_echo_values(self):
        try:
            schema.validate_records([row("Jane Doe", "w1")])
        except schema.ValidationError as error:
            self.assertNotIn("Jane", str(error))
        else:
            self.fail("free text accepted as person_id")

    def test_cross_record_rules(self):
        with self.assertRaisesRegex(schema.ValidationError, "repeats"):
            schema.validate_records([row("p1", "w1"), row("p1", "w1")])
        with self.assertRaisesRegex(schema.ValidationError, "disagrees"):
            schema.validate_records([row("p1", "w1"), row("p1", "w1", ref=90, condition="crf28")])
        with self.assertRaisesRegex(schema.ValidationError, "no records"):
            schema.validate_records([])

    def test_load_rejects_nan_and_broken_lines(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "w.jsonl"
            for text in ('{"reference_bpm": NaN}\n', "{broken\n"):
                path.write_text(text)
                with self.assertRaisesRegex(schema.ValidationError, "line 1"):
                    schema.load(path)
            path.write_text("\n" + json.dumps(row("p1", "w1", [est("pos", 80)])) + "\n\n")
            self.assertEqual(len(schema.load(path)), 1)

    def test_json_schema_lists_the_same_fields(self):
        document = json.loads((HERE / "window.schema.json").read_text())
        self.assertEqual(set(document["required"]), set(schema.REQUIRED))
        self.assertEqual(set(document["properties"]),
                         set(schema.REQUIRED) | set(schema.OPTIONAL))
        item = document["properties"]["estimates"]["items"]
        self.assertEqual(set(item["required"]), set(schema.ESTIMATE_REQUIRED))
        self.assertEqual(set(item["properties"]),
                         set(schema.ESTIMATE_REQUIRED) | set(schema.ESTIMATE_OPTIONAL))
        self.assertEqual(document["properties"]["role"]["enum"], list(schema.ROLES))
        self.assertEqual(document["$defs"]["token"]["pattern"], schema.TOKEN.pattern)


class SharedWindowChecks(unittest.TestCase):
    def test_comparison_uses_only_jointly_accepted_windows(self):
        # POS errors +2, -4, abstain. Model errors +1, abstain, +10.
        report = run([
            row("p1", "w1", [est("pos", 82), est("model", 81)]),
            row("p1", "w2", [est("pos", 76), est("model", None)]),
            row("p2", "w3", [est("pos", None, reasons=["cut", "motion"]), est("model", 90)])])
        entry = original(report)
        pos, model = entry["arms"]["pos"], entry["arms"]["model"]
        self.assertEqual((pos["n"], pos["scheduled"], pos["mae"], pos["bias"]), (2, 3, 3, -1))
        self.assertEqual(pos["reasons"], dict(cut=1, motion=1))
        self.assertEqual(pos["people_without_estimates"], 1)
        self.assertAlmostEqual(model["coverage"], 2 / 3, places=6)
        self.assertEqual((model["mae"], model["over_10"], model["person_macro_mae"]), (5.5, 0, 5.5))
        versus = entry["versus_baseline"]["model"]
        self.assertEqual(versus["shared_windows"], 1)
        self.assertEqual((versus["baseline"]["mae"], versus["arm"]["mae"]), (2, 1))
        self.assertEqual(versus["delta_mae"], -1)
        self.assertEqual((versus["arm_better"], versus["ties"], versus["arm_worse"]), (1, 0, 0))
        self.assertEqual((versus["baseline_only"]["n"], versus["baseline_only"]["mae"]), (1, 4))
        self.assertEqual((versus["arm_only"]["n"], versus["arm_only"]["mae"]), (1, 10))
        self.assertIsNone(versus["delta_mae_ci95"])

    def test_zero_coverage_and_disjoint_acceptance_are_undefined(self):
        report = run([
            row("p1", "w1", [est("pos", 80), est("model", None), est("dead", None)]),
            row("p1", "w2", [est("pos", None), est("model", 95), est("dead", None)])])
        entry = original(report)
        self.assertEqual(entry["arms"]["dead"]["coverage"], 0)
        for field in ("mae", "rmse", "bias", "person_macro_mae"):
            self.assertIsNone(entry["arms"]["dead"][field])
        for arm in ("model", "dead"):
            self.assertEqual(entry["versus_baseline"][arm]["shared_windows"], 0)
            self.assertIsNone(entry["versus_baseline"][arm]["delta_mae"])
        self.assertEqual(entry["arms"]["model"]["over_10"], 1)
        json.dumps(report, allow_nan=False)

    def test_invalid_reference_is_counted_and_never_scored(self):
        report = run([row("p1", "w1", [est("pos", 80), est("model", 80)], ref=None),
                      row("p1", "w2", [est("pos", 83), est("model", 80)])])
        self.assertEqual(report["inputs"]["test_windows_without_reference"], 1)
        self.assertEqual(report["splits"]["held_out_people"]["reference_valid"], 1)
        self.assertEqual(original(report)["arms"]["pos"]["scheduled"], 1)
        self.assertEqual(original(report)["arms"]["pos"]["mae"], 3)

    def test_unreported_arm_counts_as_abstention(self):
        report = run([row("p1", "w1", [est("pos", 80), est("model", 80)]),
                      row("p1", "w2", [est("pos", 80)])])
        model = original(report)["arms"]["model"]
        self.assertEqual((model["scheduled"], model["n"]), (2, 1))
        self.assertEqual(model["reasons"], dict(not_reported=1))

    def test_baseline_must_be_present(self):
        rows = [row("p1", "w1", [est("model", 80)])]
        with self.assertRaisesRegex(score.ProtocolError, "baseline method"):
            run(rows)
        with self.assertRaisesRegex(score.ProtocolError, "baseline condition"):
            run([row("p1", "w1", [est("pos", 80)], condition="crf28")])
        with self.assertRaisesRegex(score.ProtocolError, "no test windows"):
            run([row("p1", "w1", role="fit")])
        self.assertEqual(run(rows, baseline="model")["baseline_method"], "model")

    def test_interval_resamples_people(self):
        def cohort(people, model_bpm):
            return [row("p%d" % i, "w%d" % i, [est("pos", 84), est("model", model_bpm)])
                    for i in range(people)]
        self.assertIsNone(original(run(cohort(4, 81)))["versus_baseline"]["model"]["delta_mae_ci95"])
        # Every person improves by exactly 3 BPM, so every resample does too.
        versus = original(run(cohort(5, 81)))["versus_baseline"]["model"]
        self.assertEqual(versus["delta_mae_ci95"], [-3, -3])
        mixed = cohort(6, 81) + [row("q%d" % i, "v%d" % i, [est("pos", 81), est("model", 90)])
                                 for i in range(4)]
        first = original(run(mixed, seed=1))["versus_baseline"]["model"]
        again = original(run(mixed, seed=1))["versus_baseline"]["model"]
        low, high = first["delta_mae_ci95"]
        self.assertEqual(first, again)
        self.assertEqual(first["delta_mae"], 1.8)   # (6 × -3 + 4 × 9) / 10
        self.assertTrue(-3 <= low < first["delta_mae"] < high <= 9)


class SplitChecks(unittest.TestCase):
    def rows(self):
        both = [est("pos", 82), est("model", 80)]
        return [row("dev", "f1", role="fit", day=1),
                row("dev", "t0", both, day=0),      # before the fit day
                row("dev", "t1", both, day=1),      # on the fit day
                row("dev", "t2", both, day=2),      # later
                row("new", "n0", both, day=0)]

    def test_fitted_people_never_count_as_held_out(self):
        report = run(self.rows())
        held, later = report["splits"]["held_out_people"], report["splits"]["future_days"]
        self.assertEqual((held["people"], held["windows"]), (1, 1))
        self.assertEqual((later["people"], later["windows"]), (1, 1))
        self.assertEqual(report["inputs"]["test_windows_excluded_in_sample"], 2)
        self.assertEqual(report["inputs"]["windows"], dict(fit=1, calibration=0, test=4))

    def test_missing_dimensions_are_named(self):
        report = run([row("p1", "w1", [est("pos", 80)])])
        self.assertIsNone(report["splits"]["future_days"])
        self.assertEqual(set(report["not_evaluated"]),
                         {"future_days", "compression", "calibration_duration",
                          "subgroup_error", "latency"})
        self.assertIn("Not evaluated", render.scored(report))

    def test_held_out_split_ignores_calibrated_arms(self):
        rows = [row("p1", "c1", role="calibration", duration_s=60),
                row("p1", "t1", [est("pos", 85), est("model", 84), est("model", 80, cal=60)], day=1)]
        report = run(rows)
        self.assertEqual(report["splits"]["held_out_people"]["arms"], ["pos", "model"])
        self.assertEqual(report["splits"]["future_days"]["arms"], ["pos", "model", "model@60s"])


class CalibrationChecks(unittest.TestCase):
    def rows(self):
        # Calibration references 70, 90, 100 over three 20 s windows, then a
        # later day with reference 80. Constants: 70 after 20 s, 80 after 40 s
        # (median of 70 and 90), 90 after 60 s.
        rows = [row("p1", "c%d" % i, role="calibration", ref=ref, start=20 * i, day=day)
                for i, (ref, day) in enumerate([(70, 0), (90, 0), (None, 0), (100, 1)])]
        estimates = [est("pos", 86), est("model", 84), est("model", 83, cal=20),
                     est("model", 81, cal=40), est("model", 80, cal=60)]
        return rows + [row("p1", "t1", estimates, day=2), row("p1", "t2", estimates, day=3)]

    def test_budgets_share_windows_and_report_the_personal_constant(self):
        entry = run(self.rows())["calibration"]["model"]
        self.assertEqual((entry["people"], entry["windows"], entry["common_windows"]), (1, 2, 2))
        self.assertEqual(entry["baseline_common_mae"], 6)
        got = [(b["calibration_s"], b["common_mae"], b["delta_mae_versus_baseline"],
                b["constant_common_mae"], b["delta_mae_versus_constant"])
               for b in entry["budgets"]]
        self.assertEqual(got, [(0, 4, -2, None, None), (20, 3, -3, 10, -7),
                               (40, 1, -5, 0, 1), (60, 0, -6, 10, -10)])

    def test_common_windows_need_every_budget_and_the_baseline(self):
        rows = self.rows()
        rows[-1]["estimates"][2] = est("model", None, cal=20)
        entry = run(rows)["calibration"]["model"]
        self.assertEqual((entry["windows"], entry["common_windows"]), (2, 1))
        self.assertEqual(entry["budgets"][1]["coverage"], .5)
        self.assertEqual(entry["budgets"][3]["n"], 2)

    def test_people_without_enough_calibration_are_outside_the_arm(self):
        rows = self.rows() + [
            row("p2", "d1", role="calibration", day=0),
            row("p2", "u1", [est("pos", 80), est("model", 80), est("model", 80, cal=20)], day=4)]
        report = run(rows)
        arms = original(report, "future_days")["arms"]
        self.assertEqual((arms["pos"]["scheduled"], arms["model@20s"]["scheduled"],
                          arms["model@60s"]["scheduled"]), (3, 3, 2))
        self.assertEqual(report["calibration"]["model"]["people"], 1)

    def test_leaks_are_refused(self):
        rows = self.rows()
        rows.append(row("p1", "t0", [est("pos", 80), est("model", 80, cal=20)], day=1))
        with self.assertRaisesRegex(score.ProtocolError, "does not follow"):
            run(rows)
        rows = self.rows()
        rows[-1]["estimates"].append(est("model", 80, cal=80))   # null reference window excluded
        with self.assertRaisesRegex(score.ProtocolError, "more seconds"):
            run(rows)
        with self.assertRaisesRegex(score.ProtocolError, "does not follow"):
            run([row("p1", "w1", [est("pos", 80), est("model", 80, cal=20)])])

    def test_budget_shorter_than_one_window_has_no_constant(self):
        rows = [row("p1", "c1", role="calibration", duration_s=30),
                row("p1", "t1", [est("pos", 80), est("model", 80, cal=10)], day=1)]
        budget = run(rows)["calibration"]["model"]["budgets"][0]
        self.assertEqual(budget["common_mae"], 0)
        self.assertIsNone(budget["constant_common_mae"])


class CompressionChecks(unittest.TestCase):
    def test_changes_use_matched_windows(self):
        def window(person, name, clean, harsh):
            return [row(person, name, clean), row(person, name, harsh, condition="crf28")]
        rows = (window("p1", "w1", [est("pos", 81), est("model", 80)],
                       [est("pos", 90), est("model", 84)])
                + window("p2", "w2", [est("pos", 83), est("model", 82)],
                         [est("pos", 85), est("model", None)])
                + window("p3", "w3", [est("pos", None), est("model", 80)],
                         [est("pos", 80), est("model", 100)])
                + [row("p4", "w4", [est("pos", 80), est("model", 80)])])
        report = run(rows)
        self.assertEqual(report["inputs"]["conditions"], ["original", "crf28"])
        held = report["splits"]["held_out_people"]
        self.assertEqual(held["conditions"]["crf28"]["windows_with_condition"], 3)
        entry = held["compression"]["crf28"]
        # POS matched on w1 and w2: MAE 2 then 7.5. Model on w1 and w3: 0 then 12.
        self.assertEqual((entry["arms"]["pos"]["matched_windows"], entry["arms"]["pos"]["delta_mae"]),
                         (2, 5.5))
        self.assertEqual((entry["arms"]["model"]["matched_windows"], entry["arms"]["model"]["delta_mae"]),
                         (2, 12))
        # Only w1 has both methods in both encodes: POS 1 to 10, model 0 to 4.
        self.assertEqual(entry["versus_baseline"]["model"],
                         dict(jointly_matched_windows=1, baseline_delta_mae=9,
                              arm_delta_mae=4, difference=-5))
        self.assertNotIn("compression", report["not_evaluated"])

    def test_total_rejection_leaves_changes_undefined(self):
        rows = [row("p1", "w1", [est("pos", 81)]),
                row("p1", "w1", [est("pos", None, reasons=["compression"])], condition="crf43")]
        entry = run(rows)["splits"]["held_out_people"]
        self.assertEqual(entry["conditions"]["crf43"]["arms"]["pos"]["reasons"], dict(compression=1))
        self.assertEqual(entry["compression"]["crf43"]["arms"]["pos"]["matched_windows"], 0)
        self.assertIsNone(entry["compression"]["crf43"]["arms"]["pos"]["delta_mae"])


class SubgroupChecks(unittest.TestCase):
    def rows(self, sizes):
        rows = []
        for group, (people, pos, model) in sizes.items():
            rows += [row("%s%d" % (group, i), "%s-w%d" % (group, i),
                         [est("pos", pos), est("model", model)], subgroups=dict(tone=group))
                     for i in range(people)]
        return rows

    def test_error_and_gap_by_group(self):
        report = run(self.rows(dict(a=(5, 82, 81), b=(5, 90, 80), c=(6, 80, 86))))
        entry = report["splits"]["held_out_people"]["subgroups"]["tone"]
        self.assertEqual(entry["suppressed_groups"], 0)
        self.assertEqual(entry["groups"]["b"]["people"], 5)
        self.assertEqual(entry["groups"]["b"]["arms"]["pos"]["mae"], 10)
        self.assertEqual(entry["groups"]["b"]["versus_baseline"]["model"],
                         dict(shared_windows=5, delta_mae=-10))
        self.assertEqual(entry["mae_gap"]["pos"], dict(worst_group="b", gap=10))
        self.assertEqual(entry["mae_gap"]["model"], dict(worst_group="c", gap=6))

    def test_small_groups_are_suppressed_with_a_companion(self):
        report = run(self.rows(dict(a=(7, 82, 81), b=(5, 90, 80), c=(2, 80, 86))))
        entry = report["splits"]["held_out_people"]["subgroups"]["tone"]
        # c is small. b, the next smallest, goes too so c cannot be derived by subtraction.
        self.assertEqual(entry["groups"]["c"], dict(suppressed=True))
        self.assertEqual(entry["groups"]["b"], dict(suppressed=True))
        self.assertEqual(entry["groups"]["a"]["people"], 7)
        self.assertEqual(entry["mae_gap"], {})
        relaxed = run(self.rows(dict(a=(7, 82, 81), c=(2, 80, 86))), min_group_people=2)
        self.assertEqual(
            relaxed["splits"]["held_out_people"]["subgroups"]["tone"]["suppressed_groups"], 0)

    def test_unlabelled_windows_are_counted(self):
        rows = self.rows(dict(a=(5, 82, 81))) + [row("z", "z1", [est("pos", 80), est("model", 80)])]
        entry = run(rows)["splits"]["held_out_people"]["subgroups"]["tone"]
        self.assertEqual(entry["unlabelled_windows"], 1)


class LatencyChecks(unittest.TestCase):
    def test_summary_includes_abstentions(self):
        times = [1, 2, 3, 4, 10]
        rows = [row("p%d" % i, "w%d" % i,
                    [est("pos", 80, latency=.5), est("model", None if i == 4 else 80, latency=t)],
                    duration_s=10)
                for i, t in enumerate(times)]
        rows.append(row("p9", "w9", [est("pos", 80), est("model", 80)], duration_s=10))
        report = run(rows)
        got = original(report)["arms"]["model"]["latency"]
        self.assertEqual(got, dict(n=5, mean_s=4, median_s=3, p95_s=10, mean_realtime_factor=.4))
        self.assertEqual(original(report)["arms"]["pos"]["latency"]["mean_realtime_factor"], .05)
        self.assertNotIn("latency", report["not_evaluated"])


class FixtureChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = score.score(schema.load(FIXTURE), min_group_people=3)

    def test_fixture_is_reproducible(self):
        lines = [json.dumps(r, sort_keys=True) for r in make_synthetic.build()]
        self.assertEqual(FIXTURE.read_text().splitlines(), lines)

    def test_report_matches_the_pinned_regression(self):
        close(self, self.report, json.loads(GOLDEN.read_text()))

    def test_fixture_covers_every_dimension(self):
        report = self.report
        self.assertEqual(report["not_evaluated"], {})
        self.assertEqual(report["inputs"]["people"], 12)
        self.assertEqual(report["inputs"]["test_windows_excluded_in_sample"], 8)
        self.assertEqual(report["inputs"]["test_windows_without_reference"], 1)
        self.assertEqual(report["splits"]["held_out_people"]["people"], 8)
        self.assertEqual(report["splits"]["future_days"]["people"], 10)
        crushed = report["splits"]["held_out_people"]["conditions"]["crf43"]["arms"]
        self.assertEqual({a["coverage"] for a in crushed.values()}, {0})
        self.assertEqual([b["calibration_s"] for b in report["calibration"]["model"]["budgets"]],
                         [0, 60, 300])

    def test_report_carries_no_identifiers(self):
        text = json.dumps(self.report) + render.scored(self.report)
        for record in schema.load(FIXTURE):
            self.assertNotIn(record["person_id"], text)
            self.assertNotIn(record["window_id"], text)

    def test_default_threshold_suppresses_small_groups(self):
        report = score.score(schema.load(FIXTURE), resamples=0)
        groups = report["splits"]["held_out_people"]["subgroups"]["tone"]["groups"]
        self.assertEqual(groups, dict(tone_a=dict(suppressed=True), tone_b=dict(suppressed=True)))
        self.assertIsNone(original(report)["versus_baseline"]["model"]["delta_mae_ci95"])


class AggregateChecks(unittest.TestCase):
    def block(self, n, mae, **extra):
        return dict(n=n, mae=mae, bias=mae, over_10=0, **extra)

    def v02(self):
        def method(n, mae):
            return self.block(n, mae, coverage=n / 4, abstentions=4 - n, reasons={},
                              per_person_coverage=[1, 1, 0, 0])
        def pair(n, a, b):
            return dict(first=self.block(n, a), second=self.block(n, b),
                        delta_mae=None if not n else b - a, delta_bias=None)
        def condition(seconds, pos, model, shared):
            return dict(mean_inference_seconds=seconds, pos=method(*pos),
                        rhythmformer=method(*model), pos_to_rhythmformer=pair(*shared))
        return dict(
            participants=4, windows_per_participant=1,
            conditions=dict(original=condition(20, (3, 2.0), (2, 1.0), (2, 3.0, 1.0)),
                            crf28=condition(5, (2, 9.0), (1, 6.0), (1, 5.0, 6.0))),
            changes=dict(pos_original_to_crf28=pair(2, 2.0, 9.0),
                         rhythmformer_original_to_crf28=pair(1, 0.0, 6.0)),
            both_methods_matched_changes=dict(
                crf28=dict(pos=pair(1, 1.0, 5.0), rhythmformer=pair(1, 0.0, 6.0))))

    def v01(self):
        return dict(
            held_out=dict(total=16, accepted=8, coverage=.5, flags=dict(cut=2),
                          pos=dict(mae=4.0, rmse=5.0), fitted=dict(mae=6.5, rmse=8.0)),
            crf28=dict(total=16, accepted=4, coverage=.25, flags={},
                       pos=dict(mae=9.0, rmse=9.5), fitted=dict(mae=8.0, rmse=9.0)),
            crf43=dict(total=16, accepted=0, coverage=0.0, flags=dict(compression=16),
                       pos=None, fitted=None))

    def write(self, folder, name, data):
        path = Path(folder) / name
        path.write_text(json.dumps(data))
        return path

    def test_maps_synthetic_aggregates(self):
        with tempfile.TemporaryDirectory() as folder:
            report = aggregate.report(self.write(folder, "a.json", self.v01()),
                                      self.write(folder, "b.json", self.v02()))
        old = report["sources"]["v01"]["dimensions"]
        self.assertEqual(old["shared_windows"]["data"]["original"]["delta_mae"], 2.5)
        self.assertIsNone(old["shared_windows"]["data"]["crf43"]["delta_mae"])
        self.assertFalse(old["compression"]["valid"])
        self.assertNotIn("delta_mae", old["compression"]["data"]["crf28"])
        new = report["sources"]["v02"]["dimensions"]
        self.assertEqual(new["shared_windows"]["data"]["original"],
                         dict(shared_windows=2, baseline_mae=3, arm_mae=1, delta_mae=-2,
                              baseline_over_10=0, arm_over_10=0))
        self.assertEqual(new["coverage"]["data"]["crf28"]["rhythmformer"]["scheduled"], 4)
        self.assertEqual(new["compression"]["data"]["per_method"]["crf28"]["pos"]["delta_mae"], 7)
        self.assertEqual(new["compression"]["data"]["jointly_matched"]["crf28"]["difference"], 2)
        self.assertFalse(new["latency"]["valid"])
        for name in ("future_days", "calibration_duration", "subgroup_error"):
            for source in (old, new):
                self.assertFalse(source[name]["valid"])
                self.assertIsNone(source[name]["data"])
        self.assertNotIn("per_person_coverage", json.dumps(report))
        self.assertIn("not evaluated", render.aggregates(report))

    def test_refuses_unexpected_layouts(self):
        with tempfile.TemporaryDirectory() as folder:
            broken = self.v01()
            del broken["crf28"]["pos"]
            with self.assertRaisesRegex(schema.ValidationError, "layout"):
                aggregate.report(self.write(folder, "a.json", broken))
            lopsided = self.v01()
            lopsided["crf43"]["pos"] = dict(mae=1.0, rmse=1.0)
            with self.assertRaisesRegex(schema.ValidationError, "inconsistent"):
                aggregate.report(self.write(folder, "a.json", lopsided))
            with self.assertRaisesRegex(schema.ValidationError, "layout"):
                aggregate.report(None, self.write(folder, "b.json", dict(conditions=[])))
        with self.assertRaisesRegex(schema.ValidationError, "no aggregate"):
            aggregate.report()

    @unittest.skipUnless((ROOT / "results.json").is_file() and (ROOT / "results-v02.json").is_file(),
                         "published aggregate files are absent")
    def test_published_files_are_read_without_change(self):
        paths = [ROOT / "results.json", ROOT / "results-v02.json"]
        before = [p.read_bytes() for p in paths]
        report = aggregate.report(*paths)
        self.assertEqual(before, [p.read_bytes() for p in paths])
        self.assertNotIn("per_person_coverage", json.dumps(report))
        raw = [json.loads(b) for b in before]
        old = report["sources"]["v01"]["dimensions"]["shared_windows"]["data"]["original"]
        self.assertEqual(old["shared_windows"], raw[0]["held_out"]["accepted"])
        self.assertAlmostEqual(old["delta_mae"],
                               raw[0]["held_out"]["fitted"]["mae"] - raw[0]["held_out"]["pos"]["mae"],
                               places=5)
        new = report["sources"]["v02"]["dimensions"]
        self.assertEqual(new["held_out_people"]["data"]["people"], raw[1]["participants"])
        for name, entry in new["shared_windows"]["data"].items():
            accepted = new["coverage"]["data"][name]
            self.assertLessEqual(entry["shared_windows"],
                                 min(a["accepted"] for a in accepted.values()))
            self.assertEqual(entry["delta_mae"] is None, entry["shared_windows"] == 0)


class CommandChecks(unittest.TestCase):
    def call(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                main([str(a) for a in argv])
                code = 0
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def test_validate_and_score(self):
        code, out, _ = self.call("validate", FIXTURE)
        self.assertEqual((code, out), (0, "262 records valid\n"))
        code, out, _ = self.call("score", FIXTURE, "--min-group-people", 3)
        close(self, json.loads(out), json.loads(GOLDEN.read_text()))
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "report.md"
            code, out, _ = self.call("score", FIXTURE, "--format", "markdown", "--out", target,
                                     "--resamples", 50)
            self.assertEqual((code, out), (0, ""))
            text = target.read_text()
        for heading in ("## Held out people", "## Future days", "## Calibration duration",
                        "Compression", "Subgroup `tone`", "suppressed"):
            self.assertIn(heading, text)

    def test_errors_exit_with_usage_status(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.jsonl"
            path.write_text(json.dumps(row("p1", "w1", [est("model", 80)])) + "\n")
            code, _, err = self.call("validate", path)
            self.assertEqual(code, 2)
            self.assertIn("baseline method", err)
            self.assertEqual(self.call("validate", path, "--baseline", "model")[0], 0)
            self.assertEqual(self.call("score", Path(folder) / "absent.jsonl")[0], 2)
            self.assertEqual(self.call("score", path, "--min-group-people", 0)[0], 2)

    @unittest.skipUnless((ROOT / "results.json").is_file() and (ROOT / "results-v02.json").is_file(),
                         "published aggregate files are absent")
    def test_aggregate_command(self):
        code, out, _ = self.call("aggregate", "--format", "markdown")
        self.assertEqual(code, 0)
        self.assertIn("Mirror v0.1", out)
        self.assertIn("MirrXor v0.2", out)


if __name__ == "__main__":
    unittest.main()
