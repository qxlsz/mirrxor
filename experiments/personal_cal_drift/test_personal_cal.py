"""Unit tests for the multi-day personal rPPG calibration benchmark.

Uses development seeds (1001-1010) only so the locked primary (70000..70029)
and held-out (71000..71029) blocks remain untouched until after code lock.
Runs pure stdlib, single-threaded, zero network or production edits.
"""

from __future__ import annotations

import dataclasses
import math
import unittest

from bench.schema import validate_records
from bench.score import ProtocolError, protocol_context

from experiments.personal_cal_drift.bench_adapter import (
    export_bench_records,
    find_arm_key,
    score_cohort_with_bench,
)
from experiments.personal_cal_drift.simulator import (
    FITZPATRICK_STRATA,
    REGIME_ORDER,
    CohortData,
    WindowSample,
    simulate_cohort,
)
from experiments.personal_cal_drift.strategies import (
    MAX_WEIGHT_SHIFT,
    POP_WEIGHTS,
    STRATEGY_ORDER,
    _fit_person,
    _lag_v3_filter_day,
    evaluate_strategy_on_cohort,
    fit_strategy,
    predict_test_windows,
)


def _mae(cohort: CohortData, preds, *, min_day: int = 3, tone=None) -> float:
    errs = [
        abs(preds[w.window_id] - w.reference_bpm)
        for w in cohort.test_windows
        if w.day >= min_day and (tone is None or w.tone == tone)
    ]
    return math.fsum(errs) / len(errs)


def _yield5(cohort: CohortData, preds, *, min_day: int = 3, tone=None) -> float:
    hits = [
        1.0 if abs(preds[w.window_id] - w.reference_bpm) <= 5.0 else 0.0
        for w in cohort.test_windows
        if w.day >= min_day and (tone is None or w.tone == tone)
    ]
    return math.fsum(hits) / len(hits)


class PersonalCalDriftTests(unittest.TestCase):
    """18 locked unit tests verifying G1-G6 invariants and bench integration."""

    def test_01_cohort_structure_and_fst_balance(self) -> None:
        cohort = simulate_cohort(seed=1001, regime="clean_steady_watch")
        self.assertEqual(len(cohort.subjects), 30)
        tone_counts = {t: sum(1 for s in cohort.subjects if s.tone == t) for t in FITZPATRICK_STRATA}
        self.assertEqual(tone_counts, {"I-II": 10, "III-IV": 10, "V-VI": 10})
        self.assertEqual(len(cohort.calibration_windows), 30 * 2 * 6)
        self.assertEqual(len(cohort.test_windows), 30 * 5 * 6)
        self.assertTrue(all(w.day in (1, 2) and w.role == "calibration" for w in cohort.calibration_windows))
        self.assertTrue(all(w.day in (3, 4, 5, 6, 7) and w.role == "test" for w in cohort.test_windows))

    def test_02_determinism_and_seed_distinctness(self) -> None:
        c1 = simulate_cohort(seed=1001, regime="clean_steady_watch")
        c2 = simulate_cohort(seed=1001, regime="clean_steady_watch")
        c3 = simulate_cohort(seed=1002, regime="clean_steady_watch")
        self.assertEqual(c1, c2)
        self.assertNotEqual(c1.subjects[0].rest_hr, c3.subjects[0].rest_hr)

    def test_03_all_nine_regimes_generate_cleanly(self) -> None:
        self.assertGreaterEqual(len(REGIME_ORDER), 8)
        self.assertEqual(len(REGIME_ORDER), 9)
        for reg in REGIME_ORDER:
            c = simulate_cohort(seed=1003, regime=reg)
            self.assertEqual(len(c.subjects), 30)
            self.assertEqual(len(c.test_windows), 900)

    def test_04_zero_same_day_leakage_in_fit(self) -> None:
        cohort = simulate_cohort(seed=1001, regime="clean_steady_watch")
        leaked_cal = cohort.calibration_windows + (cohort.test_windows[0],)
        bad_cohort = dataclasses.replace(cohort, calibration_windows=leaked_cal)
        with self.assertRaises(ValueError):
            fit_strategy(bad_cohort, "robust_shrunk_with_rollback")

    def test_05_zero_same_day_leakage_in_predict(self) -> None:
        cohort = simulate_cohort(seed=1001, regime="clean_steady_watch")
        models = fit_strategy(cohort, "robust_shrunk_with_rollback")
        same_day_test = dataclasses.replace(cohort.test_windows[0], day=2)
        bad_cohort = dataclasses.replace(cohort, test_windows=(same_day_test,) + cohort.test_windows[1:])
        with self.assertRaises(ValueError):
            predict_test_windows(bad_cohort, models)

    def test_06_bench_protocol_rejects_same_day_calibrated_estimate(self) -> None:
        cohort = simulate_cohort(seed=1001, regime="clean_steady_watch")
        outputs = {s: evaluate_strategy_on_cohort(cohort, s) for s in STRATEGY_ORDER}
        records = export_bench_records(cohort, outputs)
        # Valid future-day records pass protocol_context cleanly
        ctx = protocol_context(records)
        self.assertEqual(ctx["in_sample_windows_excluded"], 0)

        # Mutate one test record to day=2 (same day as calibration) -> must raise ProtocolError
        bad_raw = []
        mutated = False
        for r in records:
            entry = {
                "schema": "mirrxor-bench/1",
                "person_id": r["person_id"],
                "day": 2 if (not mutated and r["role"] == "test") else r["day"],
                "start_s": 500.0 if (not mutated and r["role"] == "test") else r["start_s"],
                "duration_s": r["duration_s"],
                "window_id": r["window_id"] + ("-leak" if (not mutated and r["role"] == "test") else ""),
                "role": r["role"],
                "condition": r["condition"],
                "reference_bpm": r["reference_bpm"],
                "subgroups": dict(r["subgroups"]),
                "estimates": [
                    {
                        "method": e["method"],
                        "calibration_s": e["calibration_s"],
                        "bpm": e["bpm"],
                        "quality": e["quality"],
                    }
                    for e in r["estimates"].values()
                ],
            }
            if not mutated and r["role"] == "test":
                mutated = True
            bad_raw.append(entry)
        validated = validate_records(bad_raw)
        with self.assertRaises(ProtocolError):
            protocol_context(validated)

    def test_07_frozen_parameters_never_refit_on_test_days(self) -> None:
        cohort = simulate_cohort(seed=1004, regime="day5_person_swap")
        models_before = fit_strategy(cohort, "robust_shrunk_with_rollback")
        out = predict_test_windows(cohort, models_before)
        # Models are frozen dataclasses and remain bit-identical after Days 3-7 prediction
        self.assertEqual(out.models, models_before)
        for m in out.models.values():
            with self.assertRaises(dataclasses.FrozenInstanceError):
                m.active = False  # type: ignore[misc]

    def test_08_convex_simplex_weights_and_hull_bounds(self) -> None:
        cohort = simulate_cohort(seed=1001, regime="clean_steady_watch")
        out = evaluate_strategy_on_cohort(cohort, "robust_shrunk_with_rollback")
        max_allowed = 1.0 / 3.0 + MAX_WEIGHT_SHIFT + 1e-6
        for m in out.models.values():
            self.assertAlmostEqual(sum(m.weights), 1.0, places=6)
            for wk in m.weights:
                self.assertGreaterEqual(wk, -1e-9)
                self.assertLessEqual(wk, max_allowed)
        # Every prediction must lie within the physical convex hull of the 3 camera ROIs
        for w in cohort.test_windows:
            pred = out.predictions[w.window_id]
            self.assertGreaterEqual(pred, min(w.roi_bpms) - 1e-6)
            self.assertLessEqual(pred, max(w.roi_bpms) + 1e-6)

    def test_09_lag_v3_filter_rejects_ramps_dropouts_low_quality_and_spikes(self) -> None:
        def make_w(slot: int, pop: float, watch, qual: float = 0.85) -> WindowSample:
            return WindowSample(
                person_id="P001",
                tone="I-II",
                day=1,
                slot=slot,
                start_s=slot * 20.0,
                duration_s=20.0,
                role="calibration",
                state="rest",
                roi_bpms=(pop, pop, pop),
                roi_qualities=(qual, qual, qual),
                pop_bpm=pop,
                quality=qual,
                watch_bpm=watch,
                reference_bpm=pop,
                true_bpm=pop,
                lighting_index=0.0,
                seat_distance_index=0.0,
                background_index=0.0,
            )

        # Ramp sequence -> every window has step > 3.5 BPM -> 0 clean windows
        ramp = [make_w(i, 65.0 + 8.0 * i, 65.0 + 8.0 * i - 3.5) for i in range(6)]
        self.assertEqual(len(_lag_v3_filter_day(ramp)), 0)

        # Steady sequence with 1 dropout, 1 low quality, and 1 +25 BPM spike
        mixed = [
            make_w(0, 70.0, 70.2),
            make_w(1, 70.5, 70.4),
            make_w(2, 70.1, None),       # dropout
            make_w(3, 70.3, 95.3),       # +25 BPM spike (also fails step check on neighbors!)
            make_w(4, 70.2, 70.5, qual=0.20),  # low camera quality
            make_w(5, 70.4, 70.1),
        ]
        cleaned = _lag_v3_filter_day(mixed)
        kept_slots = {w.slot for w in cleaned}
        self.assertNotIn(2, kept_slots)
        self.assertNotIn(3, kept_slots)
        self.assertNotIn(4, kept_slots)
        self.assertIn(0, kept_slots)

    def test_10_insufficient_one_day_cal_fails_closed(self) -> None:
        cohort = simulate_cohort(seed=1002, regime="insufficient_1day_cal")
        base_out = evaluate_strategy_on_cohort(cohort, "uncalibrated_baseline")
        rb_out = evaluate_strategy_on_cohort(cohort, "robust_shrunk_with_rollback")
        self.assertTrue(all(not m.active for m in rb_out.models.values()))
        self.assertTrue(all(m.refusal_reason == "insufficient_clean_days" for m in rb_out.models.values()))
        self.assertEqual(rb_out.predictions, base_out.predictions)

    def test_11_cross_day_inconsistency_refuses_calibration(self) -> None:
        # Day 1 residual ~ 0 BPM, Day 2 residual ~ +5 BPM -> cross-day diff 5 > 3.0 -> refuse
        wins = []
        for day, w_shift in ((1, 0.0), (2, 5.0)):
            for slot in range(6):
                wins.append(
                    WindowSample(
                        person_id="P001",
                        tone="III-IV",
                        day=day,
                        slot=slot,
                        start_s=slot * 20.0,
                        duration_s=20.0,
                        role="calibration",
                        state="rest",
                        roi_bpms=(68.0, 72.0, 74.0),
                        roi_qualities=(0.85, 0.85, 0.85),
                        pop_bpm=71.3333,
                        quality=0.85,
                        watch_bpm=70.0 + w_shift,
                        reference_bpm=70.0,
                        true_bpm=70.0,
                        lighting_index=0.0,
                        seat_distance_index=0.0,
                        background_index=0.0,
                    )
                )
        model = _fit_person("P001", "robust_shrunk_with_rollback", wins)
        self.assertFalse(model.active)
        self.assertEqual(model.refusal_reason, "cross_day_inconsistency")

    def test_12_poison_resistance_biased_watch_dark_skin(self) -> None:
        # Average over 5 dev seeds to confirm G1 behavior cleanly
        rb_degs, ols_degs, dark_degs = [], [], []
        for seed in range(1001, 1006):
            cohort = simulate_cohort(seed=seed, regime="biased_watch_dark_skin")
            base = evaluate_strategy_on_cohort(cohort, "uncalibrated_baseline")
            ols = evaluate_strategy_on_cohort(cohort, "naive_ols_cal")
            rb = evaluate_strategy_on_cohort(cohort, "robust_shrunk_with_rollback")
            base_mae = _mae(cohort, base.predictions)
            rb_degs.append(_mae(cohort, rb.predictions) - base_mae)
            ols_degs.append(_mae(cohort, ols.predictions) - base_mae)
            dark_degs.append(_mae(cohort, rb.predictions, tone="V-VI") - _mae(cohort, base.predictions, tone="V-VI"))
        self.assertLessEqual(sum(rb_degs) / len(rb_degs), 0.30)
        self.assertLessEqual(sum(dark_degs) / len(dark_degs), 0.30)
        self.assertGreaterEqual(sum(ols_degs) / len(ols_degs), 1.50)

    def test_13_poison_resistance_unaligned_watch_lag(self) -> None:
        rb_degs, ols_degs = [], []
        for seed in range(1001, 1006):
            cohort = simulate_cohort(seed=seed, regime="unaligned_watch_lag")
            base = evaluate_strategy_on_cohort(cohort, "uncalibrated_baseline")
            ols = evaluate_strategy_on_cohort(cohort, "naive_ols_cal")
            rb = evaluate_strategy_on_cohort(cohort, "robust_shrunk_with_rollback")
            base_mae = _mae(cohort, base.predictions)
            rb_degs.append(_mae(cohort, rb.predictions) - base_mae)
            ols_degs.append(_mae(cohort, ols.predictions) - base_mae)
        self.assertLessEqual(sum(rb_degs) / len(rb_degs), 0.30)
        self.assertGreaterEqual(sum(ols_degs) / len(ols_degs), 1.50)

    def test_14_poison_resistance_watch_spike_corruption(self) -> None:
        rb_degs, ols_degs = [], []
        for seed in range(1001, 1006):
            cohort = simulate_cohort(seed=seed, regime="watch_spike_corruption")
            base = evaluate_strategy_on_cohort(cohort, "uncalibrated_baseline")
            ols = evaluate_strategy_on_cohort(cohort, "naive_ols_cal")
            rb = evaluate_strategy_on_cohort(cohort, "robust_shrunk_with_rollback")
            base_mae = _mae(cohort, base.predictions)
            rb_degs.append(_mae(cohort, rb.predictions) - base_mae)
            ols_degs.append(_mae(cohort, ols.predictions) - base_mae)
        self.assertLessEqual(sum(rb_degs) / len(rb_degs), 0.30)
        self.assertGreaterEqual(sum(ols_degs) / len(ols_degs), 1.50)

    def test_15_genuine_multiday_benefit_all_fst_strata(self) -> None:
        gains = {t: [] for t in FITZPATRICK_STRATA}
        y5_gains = {t: [] for t in FITZPATRICK_STRATA}
        false_rb_num = 0
        active_den = 0
        for seed in range(1001, 1006):
            cohort = simulate_cohort(seed=seed, regime="clean_steady_watch")
            base = evaluate_strategy_on_cohort(cohort, "uncalibrated_baseline")
            rb = evaluate_strategy_on_cohort(cohort, "robust_shrunk_with_rollback")
            for tone in FITZPATRICK_STRATA:
                gains[tone].append(_mae(cohort, base.predictions, tone=tone) - _mae(cohort, rb.predictions, tone=tone))
                y5_gains[tone].append(_yield5(cohort, rb.predictions, tone=tone) - _yield5(cohort, base.predictions, tone=tone))
            for pid, m in rb.models.items():
                if m.active:
                    active_den += 1
                    if rb.rollback_day[pid] is not None:
                        false_rb_num += 1
        for tone in FITZPATRICK_STRATA:
            self.assertGreater(sum(gains[tone]) / len(gains[tone]), 0.50)
            self.assertGreater(sum(y5_gains[tone]) / len(y5_gains[tone]), 0.0)
        self.assertLessEqual(false_rb_num / max(1, active_den), 0.10)

    def test_16_day5_person_swap_and_day4_lighting_rollback(self) -> None:
        # Day-5 person swap
        swap_rb_hits = 0
        swap_active = 0
        swap_rb_post, swap_norb_post, swap_base_post = [], [], []
        for seed in range(1001, 1006):
            cohort = simulate_cohort(seed=seed, regime="day5_person_swap")
            base = evaluate_strategy_on_cohort(cohort, "uncalibrated_baseline")
            norb = evaluate_strategy_on_cohort(cohort, "robust_shrunk_cal")
            rb = evaluate_strategy_on_cohort(cohort, "robust_shrunk_with_rollback")
            swap_base_post.append(_mae(cohort, base.predictions, min_day=5))
            swap_norb_post.append(_mae(cohort, norb.predictions, min_day=5))
            swap_rb_post.append(_mae(cohort, rb.predictions, min_day=5))
            for pid, m in rb.models.items():
                if m.active:
                    swap_active += 1
                    if rb.rollback_day[pid] is not None and rb.rollback_day[pid] >= 5:
                        swap_rb_hits += 1
        self.assertGreaterEqual(swap_rb_hits / max(1, swap_active), 0.90)
        self.assertLess(sum(swap_rb_post) / len(swap_rb_post), sum(swap_norb_post) / len(swap_norb_post))
        self.assertLessEqual(
            (sum(swap_rb_post) - sum(swap_base_post)) / len(swap_rb_post),
            0.30,
        )

        # Day-4 lighting/seat-distance regime shift
        light_rb_post, light_norb_post, light_base_post = [], [], []
        for seed in range(1001, 1006):
            cohort = simulate_cohort(seed=seed, regime="day4_lighting_seat_shift")
            base = evaluate_strategy_on_cohort(cohort, "uncalibrated_baseline")
            norb = evaluate_strategy_on_cohort(cohort, "robust_shrunk_cal")
            rb = evaluate_strategy_on_cohort(cohort, "robust_shrunk_with_rollback")
            light_base_post.append(_mae(cohort, base.predictions, min_day=4))
            light_norb_post.append(_mae(cohort, norb.predictions, min_day=4))
            light_rb_post.append(_mae(cohort, rb.predictions, min_day=4))
        self.assertLess(sum(light_rb_post) / len(light_rb_post), sum(light_norb_post) / len(light_norb_post))
        self.assertLessEqual(
            (sum(light_rb_post) - sum(light_base_post)) / len(light_rb_post),
            0.30,
        )

    def test_17_null_and_uniform_identifiability_control(self) -> None:
        # Null regime: no overfitting
        null_c = simulate_cohort(seed=1003, regime="null_no_benefit")
        base_n = evaluate_strategy_on_cohort(null_c, "uncalibrated_baseline")
        rb_n = evaluate_strategy_on_cohort(null_c, "robust_shrunk_with_rollback")
        self.assertLessEqual(abs(_mae(null_c, rb_n.predictions) - _mae(null_c, base_n.predictions)), 0.15)

        # Uniform unidentifiable -4 BPM shift: convex-hull Watch-sanity gate intentionally refuses
        unif_c = simulate_cohort(seed=1003, regime="uniform_unidentifiable_offset")
        rb_u = evaluate_strategy_on_cohort(unif_c, "robust_shrunk_with_rollback")
        refused = sum(1 for m in rb_u.models.values() if not m.active)
        self.assertGreaterEqual(refused, 25)

    def test_18_bench_change_gates_and_fairness_gates_integration(self) -> None:
        cohort = simulate_cohort(seed=1001, regime="clean_steady_watch")
        outputs = {s: evaluate_strategy_on_cohort(cohort, s) for s in STRATEGY_ORDER}
        report = score_cohort_with_bench(cohort, outputs, change_resamples=100, seed=11)
        self.assertEqual(report["n_records"], 30 * 7 * 6)

        cg_arms = report["change_gates"]["arms"]
        fg_arms = report["fairness_gates"]["arms"]
        cg_key = find_arm_key(cg_arms, "robust_shrunk_with_rollback")
        fg_key = find_arm_key(fg_arms, "robust_shrunk_with_rollback")
        self.assertIsNotNone(cg_key)
        self.assertIsNotNone(fg_key)
        self.assertTrue(cg_arms[cg_key]["passed"], f"change-gates failed: {cg_arms[cg_key]['failed']}")
        self.assertTrue(fg_arms[fg_key]["release_pass"], f"fairness-gates failed: {fg_arms[fg_key]['failure_mode']}")


if __name__ == "__main__":
    unittest.main()
