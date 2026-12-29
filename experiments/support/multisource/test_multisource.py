"""Unit tests for experiments/support/multisource/ (pure Python 3.9+ stdlib, single-threaded)."""
from __future__ import annotations

import json
import pathlib
import random
import sys
import unittest

_THIS_DIR = pathlib.Path(__file__).resolve().parent
_SUPPORT_DIR = _THIS_DIR.parent
if str(_SUPPORT_DIR) not in sys.path:
    sys.path.insert(0, str(_SUPPORT_DIR))

from multisource import correlator as mc
import steady_gate as sg
import support as s

OK_CLOCK = sg.ClockState(status="ok", uncertainty_s=0.05, age_s=10.0)
WINDOWS_20S = [sg.WindowSpec(float(t), float(t + 20)) for t in range(0, 300, 20)]


def _steady_watch_5s(bpm: float = 70.0, source_id: str = "apple_watch_workout") -> list[mc.HealthSample]:
    return [
        mc.HealthSample(
            timestamp_s=float(t),
            bpm=bpm,
            source_id=source_id,
            store="apple_health",
            device_model="Apple Watch Series 12",
            cadence_hint_s=5.0,
            sample_id=f"{source_id}:{t}",
        )
        for t in range(-40, 350, 5)
    ]


def _steady_desk_30s(bpm: float = 70.0) -> list[mc.HealthSample]:
    return [
        mc.HealthSample(
            timestamp_s=float(t),
            bpm=bpm,
            source_id="apple_watch_desk",
            store="apple_health",
            device_model="Apple Watch Series 12",
            cadence_hint_s=30.0,
            sample_id=f"desk:{t}",
        )
        for t in range(-60, 361, 30)
    ]


def _steady_oura_60s(bpm: float = 70.0) -> list[mc.HealthSample]:
    return [
        mc.HealthSample(
            timestamp_s=float(t),
            bpm=bpm,
            source_id="oura_ring_workout",
            store="health_connect",
            device_model="Oura Ring 4",
            cadence_hint_s=60.0,
            sample_id=f"o60:{t}",
        )
        for t in range(-60, 361, 60)
    ]


def _steady_oura_300s(bpm: float = 70.0, t_in: float = 150.0) -> list[mc.HealthSample]:
    return [
        mc.HealthSample(
            timestamp_s=t,
            bpm=bpm,
            source_id="oura_ring_daytime",
            store="apple_health",
            device_model="Oura Ring 4",
            cadence_hint_s=300.0,
            sample_id=f"o300:{t}",
        )
        for t in (t_in - 300.0, t_in, t_in + 300.0)
    ]


class DeduplicationAndProvenanceTest(unittest.TestCase):
    def test_exact_duplicates_deduplicated_and_invalid_filtered(self) -> None:
        base = _steady_watch_5s(72.0)
        dups = list(base[:8])
        invalids = [
            mc.HealthSample(10.0, float("nan"), "apple_watch_workout"),
            mc.HealthSample(15.0, float("inf"), "apple_watch_workout"),
            mc.HealthSample(20.0, 0.0, "apple_watch_workout"),
            mc.HealthSample(25.0, 350.0, "apple_watch_workout"),
        ]
        res = mc.correlate_session(
            0.0, 300.0, base + dups + invalids, windows=WINDOWS_20S, clock=OK_CLOCK
        )
        self.assertEqual(res.status, mc.STATUS_STEADY_WINDOW)
        self.assertEqual(res.audit.exact_duplicates_removed, 8)
        self.assertEqual(res.audit.invalid_samples, 4)
        self.assertEqual(res.audit.same_source_conflicts, 0)
        self.assertAlmostEqual(res.session_mean_bpm, 72.0, places=4)

    def test_same_source_timestamp_conflict_withheld_unverified(self) -> None:
        base = _steady_watch_5s(70.0)
        conflict = [mc.HealthSample(100.0, 88.0, "apple_watch_workout", "apple_health")]
        res = mc.correlate_session(0.0, 300.0, base + conflict, windows=WINDOWS_20S, clock=OK_CLOCK)
        self.assertEqual(res.audit.same_source_conflicts, 1)
        affected = [w for w in res.windows if w.status == mc.STATUS_UNVERIFIED_SOURCE]
        self.assertTrue(len(affected) >= 1)

    def test_cross_source_identical_timestamp_separated_cleanly(self) -> None:
        watch = _steady_watch_5s(70.0)
        oura = _steady_oura_300s(74.0, t_in=100.0)  # Exact same timestamp 100.0 as Watch!
        res_clean = mc.correlate_session(0.0, 300.0, watch, windows=WINDOWS_20S, clock=OK_CLOCK)
        res_mixed = mc.correlate_session(0.0, 300.0, watch + oura, windows=WINDOWS_20S, clock=OK_CLOCK)
        self.assertEqual(res_mixed.audit.same_source_conflicts, 0)
        self.assertTrue(res_mixed.audit.mixed_sources_detected)
        self.assertEqual(res_mixed.selected_source, "apple_watch_workout")
        self.assertIn("oura_ring_daytime", res_mixed.audit.excluded_sources)
        self.assertAlmostEqual(res_mixed.audit.inter_source_offsets_bpm["oura_ring_daytime"], 4.0, places=4)
        # Exact invariance: every window matches clean Watch 5 s alone!
        self.assertEqual(
            [(w.status, w.label_bpm) for w in res_clean.windows],
            [(w.status, w.label_bpm) for w in res_mixed.windows],
        )

    def test_unseparated_mixed_export_emits_withheld_mixed_sources(self) -> None:
        watch = _steady_watch_5s(70.0, source_id="apple_health")
        oura = [
            mc.HealthSample(120.0, 74.0, source_id="apple_health", store="apple_health")
        ]
        for policy in (mc.POLICY_SOURCE_STRATIFIED, mc.POLICY_STRATIFIED_TIERED):
            res = mc.correlate_session(0.0, 300.0, watch + oura, windows=WINDOWS_20S, policy=policy, clock=OK_CLOCK)
            self.assertEqual(res.status, mc.STATUS_MIXED_SOURCES)
            self.assertTrue(all(w.status == mc.STATUS_MIXED_SOURCES for w in res.windows))

    def test_same_tier_conflicting_sources_emit_withheld_mixed_sources(self) -> None:
        w1 = _steady_watch_5s(70.0, source_id="apple_watch_workout")
        w2 = _steady_watch_5s(74.0, source_id="workout_csv")
        res = mc.correlate_session(0.0, 300.0, w1 + w2, windows=WINDOWS_20S, clock=OK_CLOCK)
        self.assertEqual(res.status, mc.STATUS_MIXED_SOURCES)
        self.assertIn("same_tier_source_disagreement", res.reasons)
        self.assertTrue(all(w.status == mc.STATUS_MIXED_SOURCES for w in res.windows))

    def test_unknown_source_and_stale_clock_fail_closed(self) -> None:
        unver = _steady_watch_5s(70.0, source_id="mystery_ring")
        r_src = mc.correlate_session(0.0, 300.0, unver, windows=WINDOWS_20S, clock=OK_CLOCK)
        self.assertEqual(r_src.status, mc.STATUS_UNVERIFIED_SOURCE)
        self.assertTrue(all(w.status == mc.STATUS_UNVERIFIED_SOURCE for w in r_src.windows))

        watch = _steady_watch_5s(70.0)
        stale_clock = sg.ClockState(status="ok", uncertainty_s=0.1, age_s=900.0)
        r_clk = mc.correlate_session(0.0, 300.0, watch, windows=WINDOWS_20S, clock=stale_clock)
        self.assertEqual(r_clk.status, mc.STATUS_STALE_CLOCK)
        self.assertTrue(all(w.status == mc.STATUS_STALE_CLOCK for w in r_clk.windows))


class CadenceTierAndTransientTest(unittest.TestCase):
    def test_coarse_modes_never_promoted_to_20s_window_labels(self) -> None:
        for stream, expected_verified in (
            (_steady_desk_30s(71.0), True),
            (_steady_oura_60s(71.0), True),
            (_steady_oura_300s(71.0), False),
        ):
            # Fine-only policy withholds coarse sessions.
            r_fine = mc.correlate_session(
                0.0, 300.0, stream, windows=WINDOWS_20S, policy=mc.POLICY_SOURCE_STRATIFIED, clock=OK_CLOCK
            )
            self.assertEqual(r_fine.status, mc.STATUS_SPARSE_CADENCE)
            self.assertTrue(all(w.status == mc.STATUS_SPARSE_CADENCE for w in r_fine.windows))

            # Tiered policy keeps windows withheld_sparse_cadence and tags session coarse_session_mean_only.
            r_tier = mc.correlate_session(
                0.0, 300.0, stream, windows=WINDOWS_20S, policy=mc.POLICY_STRATIFIED_TIERED, clock=OK_CLOCK
            )
            self.assertEqual(r_tier.status, mc.STATUS_COARSE_SESSION)
            self.assertFalse(r_tier.window_labels_eligible)
            self.assertEqual(r_tier.steadiness_verified, expected_verified)
            self.assertAlmostEqual(r_tier.session_mean_bpm, 71.0, places=4)
            self.assertTrue(all(w.status == mc.STATUS_SPARSE_CADENCE for w in r_tier.windows))

    def test_mislabeled_workout_source_with_30s_cadence_demoted_by_measured_cadence(self) -> None:
        # Claims apple_watch_workout, but actually sampled every 30 s!
        fake_workout = [
            mc.HealthSample(float(t), 70.0, source_id="apple_watch_workout", cadence_hint_s=5.0)
            for t in range(-60, 361, 30)
        ]
        res = mc.correlate_session(0.0, 300.0, fake_workout, windows=WINDOWS_20S, clock=OK_CLOCK)
        self.assertEqual(res.status, mc.STATUS_COARSE_SESSION)
        self.assertFalse(res.window_labels_eligible)
        self.assertTrue(all(w.status == mc.STATUS_SPARSE_CADENCE for w in res.windows))

    def test_recovery_transient_withheld_on_watch5s_desk30s_and_oura60s(self) -> None:
        pulse = s.recovery(70, 40, 60)
        w5 = [mc.HealthSample(float(t), pulse.mean(t - 5, t), "apple_watch_workout") for t in range(-40, 350, 5)]
        d30 = [mc.HealthSample(float(t), pulse.mean(t - 5, t), "apple_watch_desk") for t in range(-60, 361, 30)]
        o60 = [mc.HealthSample(float(t), pulse.mean(t - 60, t), "oura_ring_workout") for t in range(-60, 361, 60)]

        r5 = mc.correlate_session(0.0, 300.0, w5, windows=WINDOWS_20S, clock=OK_CLOCK)
        self.assertEqual(r5.status, mc.STATUS_TRANSIENT_HR)
        # Early windows withheld as transient, late settled windows accepted accurately.
        self.assertEqual(r5.windows[0].status, mc.STATUS_TRANSIENT_HR)
        self.assertEqual(r5.windows[-1].status, mc.STATUS_STEADY_WINDOW)
        self.assertLess(abs(r5.windows[-1].label_bpm - pulse.mean(280.0, 300.0)), 2.0)

        for stream in (d30, o60):
            rc = mc.correlate_session(0.0, 300.0, stream, windows=WINDOWS_20S, clock=OK_CLOCK)
            self.assertEqual(rc.status, mc.STATUS_TRANSIENT_HR)
            self.assertIsNone(rc.session_mean_bpm)

    def test_mixed_desk30s_and_oura300s_prefers_higher_cadence_verified_coarse_tier(self) -> None:
        desk = _steady_desk_30s(70.0)
        oura = _steady_oura_300s(74.0, t_in=150.0)
        res = mc.correlate_session(0.0, 300.0, desk + oura, windows=WINDOWS_20S, clock=OK_CLOCK)
        self.assertEqual(res.status, mc.STATUS_COARSE_SESSION)
        self.assertEqual(res.selected_source, "apple_watch_desk")
        self.assertTrue(res.steadiness_verified)
        self.assertAlmostEqual(res.session_mean_bpm, 70.0, places=4)
        self.assertAlmostEqual(res.audit.inter_source_offsets_bpm["oura_ring_daytime"], 4.0, places=4)


class DelayedSyncAndTraceContractTest(unittest.TestCase):
    def test_delayed_sync_pending_then_immutable_on_late_oura_arrival(self) -> None:
        watch = [
            mc.HealthSample(float(t), 70.0, "apple_watch_workout", "apple_health", arrival_s=float(t) + 25.0)
            for t in range(-40, 350, 5)
        ]
        oura = [
            mc.HealthSample(150.0, 74.0, "oura_ring_daytime", "oura_cloud", arrival_s=1800.0)
        ]
        combined = watch + oura

        # Before Watch trailing bracket arrives (as_of=310, latest Watch sample is at t=285 < 335).
        r_early = mc.correlate_session(
            0.0, 300.0, combined, windows=WINDOWS_20S, clock=OK_CLOCK, as_of_s=310.0, sync_settlement_s=1800.0
        )
        self.assertEqual(r_early.status, mc.STATUS_PENDING_SYNC)
        self.assertEqual(r_early.windows[-1].status, mc.STATUS_PENDING_SYNC)
        # Early windows whose trailing bracket already arrived are settled and immutable.
        self.assertEqual(r_early.windows[0].status, mc.STATUS_STEADY_WINDOW)

        # Once Watch trailing bracket arrives (as_of=370), session settles cleanly.
        r_settled = mc.correlate_session(
            0.0, 300.0, combined, windows=WINDOWS_20S, clock=OK_CLOCK, as_of_s=370.0, sync_settlement_s=1800.0
        )
        self.assertEqual(r_settled.status, mc.STATUS_STEADY_WINDOW)
        self.assertEqual(r_early.windows[0].label_bpm, r_settled.windows[0].label_bpm)

        # When Oura Cloud arrives much later (as_of=2000), ZERO window or session flips!
        r_late = mc.correlate_session(
            0.0, 300.0, combined, windows=WINDOWS_20S, clock=OK_CLOCK, as_of_s=2000.0, sync_settlement_s=1800.0
        )
        self.assertEqual(r_settled.status, r_late.status)
        self.assertEqual(r_settled.session_mean_bpm, r_late.session_mean_bpm)
        self.assertEqual(
            [(w.status, w.label_bpm) for w in r_settled.windows],
            [(w.status, w.label_bpm) for w in r_late.windows],
        )

    def test_oura_only_pending_before_settlement_and_insufficient_if_empty_after(self) -> None:
        oura_empty: list[mc.HealthSample] = []
        r_pre = mc.correlate_session(
            0.0, 300.0, oura_empty, windows=WINDOWS_20S, clock=OK_CLOCK, as_of_s=600.0, sync_settlement_s=1800.0
        )
        self.assertEqual(r_pre.status, mc.STATUS_PENDING_SYNC)
        r_post = mc.correlate_session(
            0.0, 300.0, oura_empty, windows=WINDOWS_20S, clock=OK_CLOCK, as_of_s=1800.0, sync_settlement_s=1800.0
        )
        self.assertEqual(r_post.status, mc.STATUS_INSUFFICIENT_CONTEXT)

    def test_trace_integration_non_mutating_origin_shift_and_json_clean(self) -> None:
        origin = 1767050000.0
        trace = {
            "schema_version": 1,
            "decoder": "Pulse v0.4",
            "windows": [
                {
                    "start_s": float(t),
                    "end_s": float(t + 20),
                    "status": "accepted",
                    "reasons": [],
                    "camera_bpm": 70.5,
                    "watch": {"bpm": 71.0, "source": "relay", "provisional": True},
                }
                for t in range(0, 300, 20)
            ],
        }
        before = json.dumps(trace, sort_keys=True)
        epoch_samples = [
            mc.HealthSample(origin + float(t), 70.0, "apple_watch_workout", "apple_health")
            for t in range(-40, 350, 5)
        ]

        # Default clock=None fails closed.
        r_def = mc.correlate_session_trace(trace, epoch_samples, origin_s=origin)
        self.assertEqual(r_def["multisource_session_correlation"]["status"], mc.STATUS_STALE_CLOCK)

        # Fresh clock succeeds without mutating input trace.
        r_ok = mc.correlate_session_trace(trace, epoch_samples, origin_s=origin, clock=OK_CLOCK)
        self.assertEqual(json.dumps(trace, sort_keys=True), before)
        self.assertEqual(len(r_ok["windows"]), len(trace["windows"]))
        self.assertEqual(r_ok["multisource_session_correlation"]["status"], mc.STATUS_STEADY_WINDOW)
        self.assertAlmostEqual(
            r_ok["multisource_session_correlation"]["camera_minus_session_wearable_bpm"], 0.5, places=4
        )
        # Strict JSON finite serialization (no NaN/Inf).
        serialized = json.dumps(r_ok, allow_nan=False)
        self.assertIn("steady_window_provisional", serialized)

    def test_unknown_policy_and_invalid_bounds_raise(self) -> None:
        with self.assertRaises(ValueError):
            mc.correlate_session(0.0, 300.0, [], policy="bogus")
        with self.assertRaises(ValueError):
            mc.correlate_session(300.0, 300.0, [])

    def test_two_sample_oura_jump_vetoed_as_transient_and_health_connect_verified(self) -> None:
        two_jump = [
            mc.HealthSample(40.0, 95.0, "health_connect_oura_daytime", "health_connect"),
            mc.HealthSample(280.0, 70.0, "health_connect_oura_daytime", "health_connect"),
        ]
        res = mc.correlate_session(0.0, 300.0, two_jump, windows=WINDOWS_20S, clock=OK_CLOCK)
        self.assertEqual(res.status, mc.STATUS_TRANSIENT_HR)
        self.assertIn("coarse_two_sample_jump_exceeded", res.reasons)

        two_steady = [
            mc.HealthSample(40.0, 71.0, "health_connect_oura_daytime", "health_connect"),
            mc.HealthSample(280.0, 70.0, "health_connect_oura_daytime", "health_connect"),
        ]
        res2 = mc.correlate_session(0.0, 300.0, two_steady, windows=WINDOWS_20S, clock=OK_CLOCK)
        self.assertEqual(res2.status, mc.STATUS_COARSE_SESSION)
        self.assertFalse(res2.steadiness_verified)
        self.assertIn("two_sample_steadiness_unverified", res2.reasons)
        self.assertTrue(bool(json.dumps(res2.to_dict(), allow_nan=False)))

    def test_naive_vs_stratified_dropout_error_inflation(self) -> None:
        # Watch 5 s drops out in [100, 120] while Oura 300 s (+4 BPM offset) lands at t=110.
        watch_gap = [x for x in _steady_watch_5s(70.0) if not (100.0 <= x.timestamp_s <= 120.0)]
        oura = _steady_oura_300s(74.0, t_in=110.0)
        r_naive = mc.correlate_session(
            0.0, 300.0, watch_gap + oura, windows=WINDOWS_20S, policy=mc.POLICY_NAIVE_MIXED, clock=OK_CLOCK
        )
        r_strat = mc.correlate_session(
            0.0, 300.0, watch_gap + oura, windows=WINDOWS_20S, policy=mc.POLICY_STRATIFIED_TIERED, clock=OK_CLOCK
        )
        # Window [100, 120] is index 5.
        self.assertEqual(r_naive.windows[5].status, mc.STATUS_STEADY_WINDOW)
        self.assertAlmostEqual(r_naive.windows[5].label_bpm, 74.0, places=4)
        self.assertEqual(r_strat.windows[5].status, mc.STATUS_SPARSE_CADENCE)
        self.assertIsNone(r_strat.windows[5].label_bpm)


class CommittedResultsRegressionTest(unittest.TestCase):
    def test_committed_multisource_results_json_gates_and_invariants(self) -> None:
        res_path = _THIS_DIR / "results.json"
        self.assertTrue(res_path.exists(), "Expected experiments/support/multisource/results.json")
        data = json.loads(res_path.read_text(encoding="utf-8"))
        gates = data["gates"]
        self.assertFalse(gates[mc.POLICY_NAIVE_MIXED]["all_gates_pass"])
        self.assertFalse(gates[mc.POLICY_UNSTRATIFIED_BRACKET]["all_gates_pass"])
        self.assertFalse(gates[mc.POLICY_SOURCE_STRATIFIED]["all_gates_pass"])
        self.assertTrue(gates[mc.POLICY_STRATIFIED_TIERED]["all_gates_pass"])

        # Exact zero mixed-source inflation for stratified policies.
        inf = data["m3_mixed_watch5s_oura"]["m3a_steady_watch5s_plus_oura300s"][
            "error_inflation_vs_clean_watch"
        ]
        for pol in (mc.POLICY_SOURCE_STRATIFIED, mc.POLICY_STRATIFIED_TIERED):
            self.assertEqual(inf[pol]["delta_mae_all_bpm"], 0.0)
            self.assertEqual(inf[pol]["delta_mae_oura_window_bpm"], 0.0)
            self.assertEqual(inf[pol]["delta_coverage_all_pp"], 0.0)

        # Single-threaded resource cap respected.
        self.assertLess(data["m7_runtime_and_rss"]["peak_rss_mb"], 500.0)
        self.assertTrue(data["m7_runtime_and_rss"]["passes_500mb_rss_cap"])


if __name__ == "__main__":
    unittest.main()
