"""Unit and seeded synthetic evaluation tests for experiments/support/steady_gate.py.

Run with: cd experiments/support && python3 -m unittest test_steady_gate -v
"""
from __future__ import annotations

import copy
import json
import math
import pathlib
import random
import unittest

import evaluate_steady_gate as ev
import steady_gate as sg
import support as s

HERE = pathlib.Path(__file__).resolve().parent
OK_CLOCK = sg.ClockState(status="ok", uncertainty_s=0.05, age_s=10.0)


def _flat_samples(start: float, stop: float, step: float, bpm: float = 72.0, source: str = "workout_relay"):
    out = []
    t = start
    while t <= stop:
        out.append(sg.WatchSample(t, bpm, source))
        t += step
    return out


class SampleIndexMathTest(unittest.TestCase):
    def test_interval_bounds_match_item_381_exactly(self):
        pulse = s.recovery(70, 40, 60)
        dates = [float(t) + 0.5 for t in range(-80, 200, 5)]
        readings = s.read(pulse, s.ALLOWED[3], dates)
        samples = [sg.WatchSample(d, v, "workout_relay") for d, v in zip(readings.dates, readings.values)]
        index = sg.SampleIndex(samples)
        for end in range(-20, 140, 7):
            ref = s.interval(readings, end)
            low, high = index.interval_bounds(end - 20.0, float(end), 20.0, 5.0)
            self.assertAlmostEqual(low, ref.low, places=9)
            self.assertAlmostEqual(high, ref.high, places=9)

    def test_centered_prefix_sums_accurate_on_large_epoch_timestamps(self):
        epoch = 1_798_560_000.0  # Late 2026 Unix epoch seconds
        samples = [sg.WatchSample(epoch + 5 * k, 60.0 + 0.2 * (5 * k)) for k in range(20)]
        index = sg.SampleIndex(samples)
        slope, spread = index.slice_slope_and_std(0, 20)
        self.assertAlmostEqual(slope, 0.2, places=9)
        self.assertGreater(spread, 5.0)
        self.assertAlmostEqual(index.slice_mean(0, 20), 69.5, places=9)

    def test_duplicate_and_conflicting_timestamps(self):
        # Exact duplicates are collapsed cleanly.
        idx_dup = sg.SampleIndex([
            sg.WatchSample(10.0, 70.0, "workout_relay"),
            sg.WatchSample(10.0, 70.0, "workout_relay"),
            sg.WatchSample(15.0, 71.0, "workout_relay"),
        ])
        self.assertEqual(len(idx_dup), 2)
        self.assertEqual(idx_dup.conflict_times, [])

        # Conflicting BPM at same timestamp flags conflict and blocks steady_provisional.
        samples = _flat_samples(-60, 120, 5, bpm=70.0)
        samples.append(sg.WatchSample(10.0, 82.0, "workout_relay"))
        for policy in (sg.POLICY_STEADY_WORKOUT, sg.POLICY_CONSERVATIVE_BRACKET):
            decs = sg.classify_windows([(0.0, 20.0)], samples, policy=policy, clock=OK_CLOCK)
            self.assertEqual(decs[0].status, sg.STATUS_UNVERIFIED_SOURCE)
            self.assertIn("conflicting_duplicate_timestamp", decs[0].reasons)
            self.assertIsNone(decs[0].label_bpm)

    def test_invalid_samples_are_ignored_safely(self):
        samples = _flat_samples(-60, 120, 5, bpm=70.0) + [
            sg.WatchSample(12.0, float("nan")),
            sg.WatchSample(13.0, -5.0),
            sg.WatchSample(14.0, 400.0),
        ]
        index = sg.SampleIndex(samples)
        self.assertEqual(index.invalid_samples, 3)


class ProvenanceClockCadenceTest(unittest.TestCase):
    def setUp(self):
        self.windows = [sg.WindowSpec(0.0, 20.0), sg.WindowSpec(20.0, 40.0)]
        self.steady = _flat_samples(-60.0, 120.0, 5.0, bpm=72.0)

    def test_unverified_sources_rejected_explicitly(self):
        for bad_source in ("typed", "Manual ≈", "desk_background", "relay", "csv", "unknown", ""):
            for policy in (sg.POLICY_STEADY_WORKOUT, sg.POLICY_CONSERVATIVE_BRACKET):
                decs = sg.classify_windows(
                    self.windows, self.steady, policy=policy, source=bad_source, clock=OK_CLOCK
                )
                self.assertEqual(len(decs), 2)
                for d in decs:
                    self.assertEqual(d.status, sg.STATUS_UNVERIFIED_SOURCE)
                    self.assertIsNone(d.label_bpm)
                    self.assertTrue(d.provisional)

    def test_mixed_unverified_sample_inside_span_rejected(self):
        mixed = list(self.steady)
        mixed.append(sg.WatchSample(12.5, 72.0, "typed"))
        for policy in (sg.POLICY_STEADY_WORKOUT, sg.POLICY_CONSERVATIVE_BRACKET):
            decs = sg.classify_windows(
                [sg.WindowSpec(0.0, 20.0)], mixed, policy=policy, source="workout_relay", clock=OK_CLOCK
            )
            self.assertEqual(decs[0].status, sg.STATUS_UNVERIFIED_SOURCE)
            self.assertIsNone(decs[0].label_bpm)

    def test_stale_or_unbounded_clock_rejected_explicitly(self):
        bad_clocks = [
            None,
            sg.ClockState(status="stale", uncertainty_s=0.05, age_s=10.0),
            sg.ClockState(status="unverified", uncertainty_s=0.05, age_s=10.0),
            sg.ClockState(status="ok", uncertainty_s=1.5, age_s=10.0),
            sg.ClockState(status="ok", uncertainty_s=0.05, age_s=301.0),
            sg.ClockState(status="ok", uncertainty_s=float("inf"), age_s=10.0),
        ]
        for bad_clock in bad_clocks:
            for policy in (sg.POLICY_STEADY_WORKOUT, sg.POLICY_CONSERVATIVE_BRACKET):
                decs = sg.classify_windows(
                    self.windows, self.steady, policy=policy, source="workout_relay", clock=bad_clock
                )
                for d in decs:
                    self.assertEqual(d.status, sg.STATUS_STALE_CLOCK)
                    self.assertIsNone(d.label_bpm)

    def test_per_window_clock_state_sequence(self):
        clocks = [OK_CLOCK, sg.ClockState(status="stale", uncertainty_s=0.1, age_s=500.0)]
        decs = sg.classify_windows(
            self.windows,
            self.steady,
            policy=sg.POLICY_CONSERVATIVE_BRACKET,
            source="workout_relay",
            clock=clocks,
        )
        self.assertEqual(decs[0].status, sg.STATUS_STEADY)
        self.assertEqual(decs[1].status, sg.STATUS_STALE_CLOCK)
        with self.assertRaises(ValueError):
            sg.classify_windows(self.windows, self.steady, clock=[OK_CLOCK])

    def test_insufficient_context_at_stream_edges(self):
        short = _flat_samples(0.0, 35.0, 5.0, bpm=72.0)
        for policy in (sg.POLICY_RAW_INTERVAL, sg.POLICY_STEADY_WORKOUT, sg.POLICY_CONSERVATIVE_BRACKET):
            decs = sg.classify_windows([sg.WindowSpec(0.0, 20.0)], short, policy=policy, clock=OK_CLOCK)
            self.assertEqual(decs[0].status, sg.STATUS_INSUFFICIENT_CONTEXT)
            self.assertIsNone(decs[0].label_bpm)

    def test_sparse_30s_desk_mode_withheld_by_cadence(self):
        desk = _flat_samples(-120.0, 240.0, 30.0, bpm=70.0)
        # Raw interval support lets 30 s through; strict workout gates abstain.
        raw = sg.classify_windows(self.windows, desk, policy=sg.POLICY_RAW_INTERVAL, clock=OK_CLOCK)
        self.assertEqual(raw[0].status, sg.STATUS_STEADY)
        for policy in (sg.POLICY_STEADY_WORKOUT, sg.POLICY_CONSERVATIVE_BRACKET):
            decs = sg.classify_windows(self.windows, desk, policy=policy, clock=OK_CLOCK)
            for d in decs:
                self.assertEqual(d.status, sg.STATUS_SPARSE_CADENCE)
                self.assertIsNone(d.label_bpm)
                self.assertGreater(d.max_gap_s, 12.0)


class SteadinessAndPoliciesTest(unittest.TestCase):
    def test_raw_interval_matches_item_381_status_and_labels(self):
        pulse = s.recovery(70, 40, 60)
        dates = [float(t) + 1.5 for t in range(-80, 200, 5)]
        readings = s.read(pulse, s.ALLOWED[3], dates)
        samples = [sg.WatchSample(d, v) for d, v in zip(readings.dates, readings.values)]
        windows = [sg.WindowSpec(float(e - 20), float(e)) for e in range(-20, 140, 5)]
        decs = sg.classify_windows(windows, samples, policy=sg.POLICY_RAW_INTERVAL, clock=OK_CLOCK)
        for dec in decs:
            ref = s.interval(readings, dec.end_s)
            if ref.status == "ok":
                self.assertEqual(dec.status, sg.STATUS_STEADY)
                self.assertAlmostEqual(dec.label_bpm, ref.label, places=9)
            elif ref.status == "changing":
                self.assertEqual(dec.status, sg.STATUS_TRANSIENT_HR)
                self.assertIsNone(dec.label_bpm)

    def test_naive_point_match_mirrors_live_rule(self):
        ends = [20.0, 21.0, 22.0, 30.0]
        windows = [sg.WindowSpec(e - 20.0, e) for e in ends]
        samples = [
            sg.WatchSample(19.9, 79.9),
            sg.WatchSample(20.0, 80.0),
            sg.WatchSample(28.3, 88.3),  # Outside 1.6 s lag before 30.0
        ]
        decs = sg.classify_windows(windows, samples, policy=sg.POLICY_NAIVE, clock=OK_CLOCK)
        self.assertEqual(decs[0].label_bpm, 79.9)
        self.assertEqual(decs[1].label_bpm, 80.0)
        self.assertIsNone(decs[2].label_bpm)
        self.assertEqual(decs[2].status, sg.STATUS_SPARSE_CADENCE)
        self.assertIsNone(decs[3].label_bpm)

    def test_transient_ramp_and_recovery_withheld(self):
        ramp = s.ramp(70, 0.3, 60)
        times = [float(t) for t in range(-80, 200, 5)]
        samples = ev._synth_samples(ramp, s.ALLOWED[3], times, sigma=0.0)
        windows = [sg.WindowSpec(20.0, 40.0), sg.WindowSpec(30.0, 50.0)]
        for policy in (sg.POLICY_STEADY_WORKOUT, sg.POLICY_CONSERVATIVE_BRACKET):
            decs = sg.classify_windows(windows, samples, policy=policy, clock=OK_CLOCK)
            for d in decs:
                self.assertEqual(d.status, sg.STATUS_TRANSIENT_HR)
                self.assertIsNone(d.label_bpm)
                self.assertIsNotNone(d.interval_low_bpm)
                self.assertIsNotNone(d.interval_high_bpm)

    def test_conservative_bracket_catches_delayed_post_step_before_workout_gate(self):
        # Step starts at t=45 under 20 s look-back: window [0, 20] sees up to t=40 under
        # steady_workout_interval (flat), while conservative_bracket_gate sees up to t=55.
        step = s.stairs(70, [(30, 20)])
        times = [float(t) for t in range(-60, 120, 5)]
        samples = ev._synth_samples(step, s.ALLOWED[0], times, sigma=0.0)
        w = [sg.WindowSpec(0.0, 20.0)]
        # Under instant support, [0, 20] actually IS flat (true mean 70), while under 30 s
        # look-back a step at t=15 only starts rising around t=20..45!
        step_at_15 = s.stairs(70, [(15, 20)])
        samples_30s = ev._synth_samples(step_at_15, s.Support("30 s before", 30, 0), times, sigma=0.0)
        d_bracket = sg.classify_windows(w, samples_30s, policy=sg.POLICY_CONSERVATIVE_BRACKET, clock=OK_CLOCK)[0]
        self.assertEqual(d_bracket.status, sg.STATUS_TRANSIENT_HR)
        self.assertIsNone(d_bracket.label_bpm)
        # Sanity check steady window still passes.
        d_steady = sg.classify_windows([sg.WindowSpec(-30.0, -10.0)], samples, policy=sg.POLICY_CONSERVATIVE_BRACKET, clock=OK_CLOCK)[0]
        self.assertEqual(d_steady.status, sg.STATUS_STEADY)
        self.assertAlmostEqual(d_steady.label_bpm, 70.0, places=6)

    def test_causal_immutability_once_trailing_context_arrives(self):
        pulse = s.recovery(70, 40, 60)
        times = [float(t) for t in range(-80, 220, 5)]
        samples = ev._synth_samples(pulse, s.ALLOWED[2], times, sigma=0.0)
        windows = [sg.WindowSpec(float(e - 20), float(e)) for e in range(0, 120, 10)]
        for policy in (sg.POLICY_RAW_INTERVAL, sg.POLICY_STEADY_WORKOUT, sg.POLICY_CONSERVATIVE_BRACKET):
            final = sg.classify_windows(windows, samples, policy=policy, clock=OK_CLOCK)
            first_seen = {}
            for k in range(5, len(samples) + 1):
                cur = sg.classify_windows(windows, samples[:k], policy=policy, clock=OK_CLOCK)
                for idx, d in enumerate(cur):
                    if d.status != sg.STATUS_INSUFFICIENT_CONTEXT:
                        if idx in first_seen:
                            self.assertEqual(first_seen[idx], d)
                        else:
                            first_seen[idx] = d
            self.assertEqual(len(first_seen), len(windows))
            for idx, d in enumerate(final):
                self.assertEqual(first_seen[idx], d)

    def test_unknown_policy_raises(self):
        with self.assertRaises(ValueError):
            sg.classify_windows([(0.0, 20.0)], [], policy="bogus")


class ComparisonTraceIntegrationTest(unittest.TestCase):
    def _sample_trace(self):
        return {
            "schema_version": 1,
            "decoder": "Pulse v0.4",
            "purpose": "local only",
            "camera_category": "Mac webcam",
            "max_lag_s": 1.6,
            "windows": [
                {
                    "start_s": 0.0,
                    "end_s": 20.0,
                    "status": "accepted",
                    "reasons": [],
                    "quality": 0.9,
                    "camera_bpm": 71.0,
                    "watch": {
                        "bpm": 74.0,
                        "source": "relay",
                        "observed_s": 19.2,
                        "end_minus_observed_s": 0.8,
                        "age_at_receipt_s": 0.3,
                        "provisional": True,
                        "uncertainty": "unknown Watch clock offset and measurement interval",
                    },
                },
                {
                    "start_s": 1.0,
                    "end_s": 21.0,
                    "status": "withheld",
                    "reasons": ["weak_peak"],
                    "quality": 0.15,
                    "camera_bpm": None,
                    "watch": None,
                },
            ],
        }

    def test_zero_silent_drops_zero_silent_relabeling_and_json_clean(self):
        trace = self._sample_trace()
        original = copy.deepcopy(trace)
        samples = _flat_samples(-60.0, 100.0, 5.0, bpm=70.0)

        annotated = sg.annotate_comparison_trace(
            trace,
            samples,
            policy=sg.POLICY_CONSERVATIVE_BRACKET,
            source="workout_relay",
            clock=OK_CLOCK,
        )
        # Input trace must not be mutated.
        self.assertEqual(trace, original)
        # Zero silent row drops.
        self.assertEqual(len(annotated["windows"]), len(original["windows"]))
        # Zero silent relabeling of existing live watch or camera fields.
        for out_row, orig_row in zip(annotated["windows"], original["windows"]):
            for key in ("start_s", "end_s", "status", "reasons", "quality", "camera_bpm", "watch"):
                self.assertEqual(out_row[key], orig_row[key])
            gate = out_row["watch_steady_gate"]
            self.assertEqual(gate["status"], sg.STATUS_STEADY)
            self.assertTrue(gate["provisional"])
            self.assertAlmostEqual(gate["label_bpm"], 70.0, places=6)

        self.assertAlmostEqual(annotated["windows"][0]["watch_steady_gate"]["camera_minus_steady_bpm"], 1.0)
        self.assertAlmostEqual(annotated["windows"][0]["watch_steady_gate"]["live_watch_minus_steady_bpm"], 4.0)
        self.assertIsNone(annotated["windows"][1]["watch_steady_gate"]["camera_minus_steady_bpm"])
        self.assertIsNone(annotated["windows"][1]["watch_steady_gate"]["live_watch_minus_steady_bpm"])

        # Output must serialize strictly with allow_nan=False matching mac_app/comparison.py.
        serialized = json.dumps(annotated, allow_nan=False)
        parsed = json.loads(serialized)
        self.assertEqual(parsed["watch_steady_gate_meta"]["total_windows"], 2)
        self.assertTrue(parsed["watch_steady_gate_meta"]["provisional"])

    def test_fail_closed_defaults_on_raw_mac_app_trace(self):
        trace = self._sample_trace()
        samples = _flat_samples(-60.0, 100.0, 5.0, bpm=70.0)
        annotated = sg.annotate_comparison_trace(trace, samples)
        for row in annotated["windows"]:
            self.assertEqual(row["watch_steady_gate"]["status"], sg.STATUS_UNVERIFIED_SOURCE)
            self.assertIsNone(row["watch_steady_gate"]["label_bpm"])

    def test_origin_s_shifts_epoch_samples_onto_trace_axis(self):
        trace = self._sample_trace()
        origin = 1_798_560_000.0
        samples = _flat_samples(origin - 60.0, origin + 100.0, 5.0, bpm=73.0)
        annotated = sg.annotate_comparison_trace(
            trace, samples, source="workout_csv", clock=OK_CLOCK, origin_s=origin
        )
        self.assertEqual(annotated["windows"][0]["watch_steady_gate"]["status"], sg.STATUS_STEADY)
        self.assertAlmostEqual(annotated["windows"][0]["watch_steady_gate"]["label_bpm"], 73.0)


class SeededSyntheticGateTest(unittest.TestCase):
    def test_seeded_steady_recovery_and_desk_contract(self):
        # Fast seeded synthetic regression verifying locked safety & yield behavior.
        steady_w = [sg.WindowSpec(float(e - 20), float(e)) for e in range(20, 601, 20)]
        b_steady = ev._Bucket()
        for seed in range(20):
            rng = random.Random(f"unit/steady/{seed}")
            times = ev._sample_times(-90.0 + rng.uniform(0, 5), 700.0, 5.0, rng, 0.4)
            samples = ev._synth_samples(ev.STEADY_PULSE, s.ALLOWED[1], times, sigma=ev.SITTING_SIGMA, rng=rng)
            b_steady.update(
                sg.classify_windows(steady_w, samples, policy=sg.POLICY_CONSERVATIVE_BRACKET, clock=OK_CLOCK),
                ev.STEADY_PULSE,
            )
        s_sum = b_steady.summary()
        self.assertGreaterEqual(s_sum["labelled_rate"], 0.85)
        self.assertLessEqual(s_sum["wrong_gt2_rate"], 0.02)

        rec_w = [sg.WindowSpec(float(e - 20), float(e)) for e in range(20, 121)]
        rec_p = s.recovery(70, 40, 60)
        b_rec = ev._Bucket()
        for seed in range(15):
            rng = random.Random(f"unit/rec/{seed}")
            times = ev._sample_times(-90.0 + rng.uniform(0, 5), 220.0, 5.0, rng, 0.25)
            samples = ev._synth_samples(rec_p, s.ALLOWED[3], times, sigma=ev.SITTING_SIGMA, rng=rng)
            b_rec.update(
                sg.classify_windows(rec_w, samples, policy=sg.POLICY_CONSERVATIVE_BRACKET, clock=OK_CLOCK),
                rec_p,
            )
        self.assertLessEqual(b_rec.summary()["wrong_gt2_rate"], 0.02)

        # 30 s desk-mode abstention must be 100%.
        rng = random.Random("unit/desk/0")
        desk_times = ev._sample_times(-90.0, 700.0, 30.0, rng, 0.5)
        desk_samples = ev._synth_samples(ev.STEADY_PULSE, s.ALLOWED[0], desk_times, sigma=ev.SITTING_SIGMA, rng=rng)
        desk_decs = sg.classify_windows(steady_w, desk_samples, policy=sg.POLICY_CONSERVATIVE_BRACKET, clock=OK_CLOCK)
        self.assertTrue(all(d.status == sg.STATUS_SPARSE_CADENCE for d in desk_decs))

    def test_pure_40s_delay_defeats_35s_post_bracket(self):
        # Honest boundary check: a 5 s window dated 40 s late stays flat until after the 35 s post-bracket.
        step = s.stairs(70, [(0, 20)])
        sup = s.Support("5 s, dated 40 s late", 45, -40)
        times = [float(t) for t in range(-80, 140, 5)]
        samples = ev._synth_samples(step, sup, times, sigma=0.0)
        dec = sg.classify_windows(
            [sg.WindowSpec(-15.0, 5.0)],
            samples,
            policy=sg.POLICY_CONSERVATIVE_BRACKET,
            clock=OK_CLOCK,
        )[0]
        self.assertEqual(dec.status, sg.STATUS_STEADY)
        self.assertAlmostEqual(dec.label_bpm, 70.0)
        self.assertGreater(abs(dec.label_bpm - step.mean(-15.0, 5.0)), 2.0)

    def test_committed_results_file_when_present(self):
        results_path = HERE / "steady_gate_results.json"
        if not results_path.exists():
            self.skipTest("steady_gate_results.json not yet generated")
        saved = json.loads(results_path.read_text(encoding="utf-8"))
        for policy in sg.POLICIES:
            self.assertIn(policy, saved["gates"])
            self.assertIn(policy, saved["s8_runtime_12h"]["by_policy"])
        self.assertTrue(saved["gates"][sg.POLICY_CONSERVATIVE_BRACKET]["all_gates_pass"])
        self.assertFalse(saved["gates"][sg.POLICY_NAIVE]["all_gates_pass"])
        self.assertFalse(saved["gates"][sg.POLICY_RAW_INTERVAL]["all_gates_pass"])
        self.assertFalse(saved["gates"][sg.POLICY_STEADY_WORKOUT]["all_gates_pass"])
        self.assertEqual(
            saved["s4_desk_mode_30s"]["pooled"][sg.POLICY_CONSERVATIVE_BRACKET]["abstention_rate"],
            1.0,
        )
        self.assertEqual(
            saved["s4_desk_mode_30s"]["pooled"][sg.POLICY_STEADY_WORKOUT]["abstention_rate"],
            1.0,
        )
        self.assertTrue(saved["s7_transparency_audit"][sg.POLICY_CONSERVATIVE_BRACKET]["all_pass"])
        self.assertTrue(saved["s7_transparency_audit"][sg.POLICY_STEADY_WORKOUT]["all_pass"])


if __name__ == "__main__":
    unittest.main()
