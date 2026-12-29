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

    def test_within_5_and_over_10_boundaries(self):
        # Errors: 0, +5 (inclusive within 5), -5 (inclusive within 5), +5.1 (not within 5),
        # +10 (not over 10), -10.1 (over 10).
        rows = [
            row("p1", "w1", [est("pos", 80.0), est("dead", None)]),
            row("p2", "w2", [est("pos", 85.0), est("dead", None)]),
            row("p3", "w3", [est("pos", 75.0), est("dead", None)]),
            row("p4", "w4", [est("pos", 85.1), est("dead", None)]),
            row("p5", "w5", [est("pos", 90.0), est("dead", None)]),
            row("p6", "w6", [est("pos", 69.9), est("dead", None)]),
        ]
        report = run(rows)
        self.assertEqual(report["settings"]["within_bpm"], 5)
        self.assertEqual(report["settings"]["over_bpm"], 10)
        pos = original(report)["arms"]["pos"]
        self.assertEqual(pos["within_5"], 3)
        self.assertAlmostEqual(pos["within_5_rate"], 0.5, places=6)
        self.assertEqual(pos["over_10"], 1)
        self.assertAlmostEqual(pos["over_10_rate"], 1 / 6, places=6)
        dead = original(report)["arms"]["dead"]
        self.assertEqual((dead["within_5"], dead["over_10"]), (0, 0))
        self.assertIsNone(dead["within_5_rate"])
        self.assertIsNone(dead["over_10_rate"])

    def test_subgroups_across_stress_conditions_and_backward_compatibility(self):
        # Identical 0-gap performance at baseline; severe tone_b collapse under stress.
        rows = []
        for group in ("tone_a", "tone_b"):
            for i in range(5):
                wid = "%s-w%d" % (group, i)
                pid = "%s-%d" % (group, i)
                rows.append(row(pid, wid, [est("pos", 81), est("model", 81)],
                                condition="original", subgroups=dict(tone=group)))
                if group == "tone_a":
                    stress_est = [est("pos", 82), est("model", 82)]
                else:
                    # 2 accepted with +15 BPM error, 3 abstained -> 40% coverage, 0% within 5, 100% >10.
                    stress_est = ([est("pos", 95), est("model", 95)] if i < 2
                                  else [est("pos", None, reasons=["illumination_modulation"]),
                                        est("model", None, reasons=["illumination_modulation"])])
                rows.append(row(pid, wid, stress_est, condition="mixed_flicker",
                                subgroups=dict(tone=group)))
        report = run(rows)
        held = report["splits"]["held_out_people"]
        # Backward compatibility: split["subgroups"] aliases baseline condition subgroups.
        self.assertEqual(held["subgroups"], held["conditions"]["original"]["subgroups"])
        self.assertEqual(held["subgroups"]["tone"]["mae_gap"]["pos"]["gap"], 0)
        self.assertEqual(held["subgroups"]["tone"]["coverage_gap"]["pos"]["gap"], 0)
        stress = held["conditions"]["mixed_flicker"]["subgroups"]["tone"]
        self.assertEqual(stress["suppressed_groups"], 0)
        tb = stress["groups"]["tone_b"]["arms"]["pos"]
        self.assertEqual((tb["n"], tb["scheduled"], tb["abstentions"], tb["people_without_estimates"]),
                         (2, 5, 3, 3))
        self.assertAlmostEqual(tb["coverage"], 0.4, places=6)
        self.assertEqual(tb["mae"], 15)
        self.assertEqual((tb["within_5"], tb["within_5_rate"]), (0, 0))
        self.assertEqual((tb["over_10"], tb["over_10_rate"]), (2, 1))
        self.assertEqual(stress["mae_gap"]["pos"], dict(worst_group="tone_b", gap=13))
        self.assertEqual(stress["coverage_gap"]["pos"],
                         dict(worst_group="tone_b", best_group="tone_a", gap=0.6))
        self.assertEqual(stress["within_5_rate_gap"]["pos"],
                         dict(worst_group="tone_b", best_group="tone_a", gap=1.0))
        self.assertEqual(stress["over_10_rate_gap"]["pos"],
                         dict(worst_group="tone_b", best_group="tone_a", gap=1.0))

    def test_simpson_reversal_exposed_by_stress_subgroups(self):
        # Classic Simpson reversal driven by differential stress abstention across subgroups:
        # Both arms accept 25/40 (62.5%) windows overall in stress condition "low_lux".
        # g_easy (5 people x 4 windows = 20):
        #   pos accepts 5 (err +2 -> MAE 2, within_5 100%, over_10 0%)
        #   model accepts 20 (err +3 -> MAE 3, within_5 100%, over_10 0%)
        # g_hard (5 people x 4 windows = 20):
        #   pos accepts 20 (err +12 -> MAE 12, within_5 0%, over_10 100%)
        #   model accepts 5 (err +14 -> MAE 14, within_5 0%, over_10 100%)
        # Aggregate (unmatched): pos MAE = (5*2 + 20*12)/25 = 10.0, within_5 = 20%, over_10 = 80%;
        #   model MAE = (20*3 + 5*14)/25 = 5.2, within_5 = 80%, over_10 = 20%.
        # Model looks dramatically better overall, yet is strictly WORSE inside EVERY subgroup
        # and on shared windows (delta_mae = +1 in g_easy, +2 in g_hard, +1.5 overall).
        rows = []
        for group in ("g_easy", "g_hard"):
            for p in range(5):
                pid = "%s-p%d" % (group, p)
                for s in range(4):
                    wid = "%s-w%d" % (pid, s)
                    # Clean baseline record for every window.
                    rows.append(row(pid, wid, [est("pos", 80), est("model", 80)],
                                    start=20 * s, condition="original", subgroups=dict(tone=group)))
                    if group == "g_easy":
                        pos_e = est("pos", 82) if s == 0 else est("pos", None, reasons=["glare"])
                        mod_e = est("model", 83)
                    else:
                        pos_e = est("pos", 92)
                        mod_e = est("model", 94) if s == 0 else est("model", None, reasons=["low_snr"])
                    rows.append(row(pid, wid, [pos_e, mod_e],
                                    start=20 * s, condition="low_lux", subgroups=dict(tone=group)))
        report = run(rows)
        low_lux = report["splits"]["held_out_people"]["conditions"]["low_lux"]
        # Aggregate unmatched metrics show the Simpson illusion favoring model.
        agg_pos, agg_mod = low_lux["arms"]["pos"], low_lux["arms"]["model"]
        self.assertEqual((agg_pos["coverage"], agg_mod["coverage"]), (0.625, 0.625))
        self.assertEqual((agg_pos["mae"], agg_mod["mae"]), (10.0, 5.2))
        self.assertEqual((agg_pos["within_5_rate"], agg_mod["within_5_rate"]), (0.2, 0.8))
        self.assertEqual((agg_pos["over_10_rate"], agg_mod["over_10_rate"]), (0.8, 0.2))
        # Shared-window aggregate and EVERY subgroup reverse the sign: model is strictly worse.
        self.assertEqual(low_lux["versus_baseline"]["model"]["delta_mae"], 1.5)
        sg = low_lux["subgroups"]["tone"]
        self.assertGreater(sg["groups"]["g_easy"]["arms"]["model"]["mae"],
                           sg["groups"]["g_easy"]["arms"]["pos"]["mae"])
        self.assertGreater(sg["groups"]["g_hard"]["arms"]["model"]["mae"],
                           sg["groups"]["g_hard"]["arms"]["pos"]["mae"])
        self.assertEqual(sg["groups"]["g_easy"]["versus_baseline"]["model"]["delta_mae"], 1.0)
        self.assertEqual(sg["groups"]["g_hard"]["versus_baseline"]["model"]["delta_mae"], 2.0)
        # Opposite 75 pp coverage gaps reveal the differential abstention mechanism.
        self.assertEqual(sg["coverage_gap"]["pos"],
                         dict(worst_group="g_easy", best_group="g_hard", gap=0.75))
        self.assertEqual(sg["coverage_gap"]["model"],
                         dict(worst_group="g_hard", best_group="g_easy", gap=0.75))

    def test_all_abstain_stress_condition_and_single_group_collapse(self):
        rows = []
        for group in ("g_intact", "g_collapse"):
            for i in range(5):
                pid = "%s-%d" % (group, i)
                wid = "%s-w%d" % (group, i)
                rows.append(row(pid, wid, [est("pos", 81), est("model", 81)],
                                condition="original", subgroups=dict(tone=group)))
                # Total all-abstain condition (e.g. crf43).
                rows.append(row(pid, wid, [est("pos", None, reasons=["compression"]),
                                           est("model", None, reasons=["compression"])],
                                condition="crf43", subgroups=dict(tone=group)))
                # Single-subgroup all-abstain condition (only g_collapse abstains completely).
                if group == "g_intact":
                    one_est = [est("pos", 82), est("model", 81)]
                else:
                    one_est = [est("pos", None, reasons=["underexposed_roi"]),
                               est("model", None, reasons=["underexposed_roi"])]
                rows.append(row(pid, wid, one_est, condition="dim_stress",
                                subgroups=dict(tone=group)))
        report = run(rows)
        held = report["splits"]["held_out_people"]

        # 1. Total all-abstain condition.
        crf43_sg = held["conditions"]["crf43"]["subgroups"]["tone"]
        self.assertEqual(crf43_sg["suppressed_groups"], 0)
        for group in ("g_intact", "g_collapse"):
            arm = crf43_sg["groups"][group]["arms"]["pos"]
            self.assertEqual((arm["n"], arm["scheduled"], arm["abstentions"], arm["coverage"],
                              arm["people_without_estimates"], arm["within_5"], arm["over_10"]),
                             (0, 5, 5, 0.0, 5, 0, 0))
            for undef in ("mae", "rmse", "bias", "person_macro_mae", "within_5_rate", "over_10_rate"):
                self.assertIsNone(arm[undef])
            self.assertEqual(crf43_sg["groups"][group]["versus_baseline"]["model"],
                             dict(shared_windows=0, delta_mae=None))
        self.assertEqual(crf43_sg["mae_gap"], {})
        self.assertEqual(crf43_sg["within_5_rate_gap"], {})
        self.assertEqual(crf43_sg["over_10_rate_gap"], {})
        self.assertEqual(crf43_sg["coverage_gap"]["pos"]["gap"], 0.0)

        # 2. Single-subgroup all-abstain condition: error gaps undefined, coverage_gap = 1.0!
        dim_sg = held["conditions"]["dim_stress"]["subgroups"]["tone"]
        self.assertEqual(dim_sg["mae_gap"], {})
        self.assertEqual(dim_sg["within_5_rate_gap"], {})
        self.assertEqual(dim_sg["over_10_rate_gap"], {})
        self.assertEqual(dim_sg["coverage_gap"]["pos"],
                         dict(worst_group="g_collapse", best_group="g_intact", gap=1.0))
        self.assertEqual(dim_sg["groups"]["g_collapse"]["arms"]["pos"]["people_without_estimates"], 5)

        # Strict JSON (no NaN/Inf) and clean Markdown rendering.
        json.dumps(report, allow_nan=False)
        md = render.scored(report)
        self.assertIn("Subgroup `tone` (`crf43`).", md)
        self.assertIn("Subgroup `tone` (`dim_stress`).", md)
        self.assertIn("100.0% (g_collapse)", md)

    def test_small_cell_suppression_per_stress_condition(self):
        # All three groups meet min_group_people=5 in baseline ("original"),
        # but under stress ("crf28") group c drops to 2 people -> c and companion b
        # must be suppressed in crf28 while remaining visible in original.
        rows = []
        for group, total_n, stress_n in (("a", 7, 7), ("b", 5, 5), ("c", 5, 2)):
            for i in range(total_n):
                pid = "person-%s-%d" % (group, i)
                wid = "win-%s-%d" % (group, i)
                rows.append(row(pid, wid, [est("pos", 82), est("model", 81)],
                                condition="original", subgroups=dict(tone=group)))
                if i < stress_n:
                    rows.append(row(pid, wid, [est("pos", 90), est("model", 84)],
                                    condition="crf28", subgroups=dict(tone=group)))
                # Small all-abstain cell under crf43 (only 2 people in c).
                if i < stress_n:
                    rows.append(row(pid, wid, [est("pos", None, reasons=["compression"]),
                                               est("model", None, reasons=["compression"])],
                                    condition="crf43", subgroups=dict(tone=group)))
        report = run(rows)
        held = report["splits"]["held_out_people"]
        orig_sg = held["conditions"]["original"]["subgroups"]["tone"]
        self.assertEqual(orig_sg["suppressed_groups"], 0)
        self.assertEqual(orig_sg["groups"]["c"]["people"], 5)

        for cond in ("crf28", "crf43"):
            sg = held["conditions"][cond]["subgroups"]["tone"]
            self.assertEqual(sg["suppressed_groups"], 2)
            self.assertEqual(sg["groups"]["c"], dict(suppressed=True))
            self.assertEqual(sg["groups"]["b"], dict(suppressed=True))
            self.assertEqual(sg["groups"]["a"]["people"], 7)
            self.assertEqual(sg["mae_gap"], {})
            self.assertEqual(sg["coverage_gap"], {})
            self.assertEqual(sg["within_5_rate_gap"], {})
            self.assertEqual(sg["over_10_rate_gap"], {})

        # Reference-validity drop: 5 people in group c, but only 2 have valid references.
        ref_rows = []
        for group in ("a", "b", "c"):
            for i in range(5):
                valid_ref = 80 if (group != "c" or i < 2) else None
                ref_rows.append(row("r-%s-%d" % (group, i), "rw-%s-%d" % (group, i),
                                    [est("pos", 82), est("model", 81)],
                                    ref=valid_ref, condition="original", subgroups=dict(tone=group)))
        ref_sg = run(ref_rows)["splits"]["held_out_people"]["conditions"]["original"]["subgroups"]["tone"]
        self.assertEqual(ref_sg["suppressed_groups"], 2)
        self.assertEqual(ref_sg["groups"]["c"], dict(suppressed=True))

        # No person_id or window_id leakage in JSON or Markdown.
        blob = json.dumps(report) + render.scored(report)
        self.assertNotIn("person-c-0", blob)
        self.assertNotIn("win-c-0", blob)

    def test_render_backward_compatible_with_legacy_report(self):
        # Simulate a legacy mirrxor-bench/1 report without within_5_rate, over_10_rate,
        # or per-condition subgroups.
        report = run(self.rows(dict(a=(5, 82, 81), b=(5, 90, 80))))
        held = report["splits"]["held_out_people"]
        del held["conditions"]["original"]["subgroups"]
        for arm in held["conditions"]["original"]["arms"].values():
            arm.pop("within_5_rate", None)
            arm.pop("over_10_rate", None)
        for group in held["subgroups"]["tone"]["groups"].values():
            for arm in group["arms"].values():
                arm.pop("within_5_rate", None)
                arm.pop("over_10_rate", None)
        for gap_key in ("coverage_gap", "within_5_rate_gap", "over_10_rate_gap"):
            held["subgroups"]["tone"].pop(gap_key, None)
        md = render.scored(report)
        self.assertIn("Subgroup `tone` (`original`).", md)
        self.assertIn("MAE gap", md)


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
                        "Compression", "Subgroup `tone` (`original`).",
                        "Subgroup `tone` (`crf28`).", "Subgroup `tone` (`crf43`).",
                        "Within 5", ">10 BPM", "suppressed"):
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
