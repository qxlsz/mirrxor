"""Unit and regression tests for the offline belt-reference adapter and sync benchmark."""

from __future__ import annotations

import json
import math
import unittest
from pathlib import Path

try:
    from experiments.respiration import belt_adapter, sync_eval
except ImportError:
    import belt_adapter  # type: ignore[no-redef]
    import sync_eval  # type: ignore[no-redef]

BASE_DIR = Path(__file__).resolve().parent


def _make_clean_session(
    video_fps: float = 30.0,
    belt_hz: float = 50.0,
    drift_ppm: float = 400.0,
    duration_s: float = 200.0,
    true_bpm: float = 12.0,
    video_clock_domain: str = "mac_monotonic_ns",
    belt_clock_domain: str = "belt_device_ticks",
):
    """Helper to build a minimal noiseless asynchronous video + belt session."""
    slope = 1.0 + drift_ppm * 1e-6
    v_epoch = 50.0
    b_epoch = 1000.0
    burst_t0s = (4.0, 100.0, 192.0)
    offsets = (0.0, 0.45, 1.30)

    v_events = []
    b_events = []
    for t0 in burst_t0s:
        for dt in offsets:
            t_true = t0 + dt
            v_events.append(v_epoch + round(t_true * video_fps) / video_fps)
            b_raw = b_epoch + t_true / slope
            b_events.append(round(b_raw * belt_hz) / belt_hz)

    n_v = int(round(duration_s * video_fps)) + 1
    v_frames = tuple(v_epoch + i / video_fps for i in range(n_v))

    n_b = int(round(duration_s * belt_hz)) + 1
    b_ts = []
    b_force = []
    b_rx = []
    freq = true_bpm / 60.0
    for i in range(n_b):
        t_true = i / belt_hz
        b_ts.append(b_epoch + t_true / slope)
        b_force.append(10.0 + 3.0 * math.sin(2.0 * math.pi * freq * t_true))
        b_rx.append(v_epoch + t_true + 0.025)

    video = belt_adapter.VideoStreamLog(
        clock_domain=video_clock_domain,
        fps_nominal=video_fps,
        frame_timestamps_s=v_frames,
        sync_events_s=tuple(v_events),
        marker_uncertainty_ms=5.0,
    )
    belt = belt_adapter.BeltStreamLog(
        clock_domain=belt_clock_domain,
        nominal_hz=belt_hz,
        sample_timestamps_s=tuple(b_ts),
        force_values=tuple(b_force),
        sync_events_s=tuple(b_events),
        host_receive_timestamps_s=tuple(b_rx),
        clip_low=0.0,
        clip_high=20.0,
    )
    windows = [(v_epoch + 10.0, v_epoch + 70.0), (v_epoch + 120.0, v_epoch + 180.0)]
    return video, belt, windows


class BeltAdapterUnitTests(unittest.TestCase):
    def test_clean_affine_fit_recovers_drift_and_transport_delay(self) -> None:
        video, belt, windows = _make_clean_session(drift_ppm=600.0, true_bpm=14.0)
        res = belt_adapter.align_session_windows(video, belt, windows, method="affine_trigger_gated")
        fit = res["sync_fit"]
        self.assertTrue(fit.valid)
        self.assertEqual(fit.reasons, ())
        self.assertLess(abs(fit.drift_ppm - 600.0), 40.0)
        self.assertLessEqual(fit.midpoint_bound_ms, 100.0)
        self.assertIsNotNone(fit.transport_delay_ms)
        self.assertAlmostEqual(fit.transport_delay_ms["median_ms"], 25.0, delta=10.0)

        for w in res["windows"]:
            self.assertTrue(w.valid)
            self.assertLess(abs(w.reference_bpm - 14.0), 0.15)
            self.assertGreaterEqual(w.breath_count, 10)

    def test_unknown_clock_domain_rejected(self) -> None:
        video, belt, windows = _make_clean_session(belt_clock_domain="unknown")
        res = belt_adapter.align_session_windows(video, belt, windows, method="affine_trigger_gated")
        self.assertFalse(res["sync_fit"].valid)
        self.assertIn("unknown_clock_domain", res["sync_fit"].reasons)
        for w in res["windows"]:
            self.assertFalse(w.valid)
            self.assertIn("sync_unverified", w.reasons)

    def test_low_fps_quantization_gate_enforced(self) -> None:
        # At 5 fps (200 ms frame spacing), half-frame quantization alone is 100 ms,
        # so uncertainty_ms = 115 ms > 100 ms and the midpoint gate must reject.
        video, belt, windows = _make_clean_session(video_fps=5.0, drift_ppm=100.0)
        fit = belt_adapter.fit_affine_trigger_gated(video, belt)
        self.assertFalse(fit.valid)
        self.assertIn("midpoint_residual_exceeded", fit.reasons)
        self.assertGreater(fit.uncertainty_ms, 100.0)

    def test_outside_bracket_window_rejected(self) -> None:
        video, belt, _ = _make_clean_session()
        outside_win = [(video.frame_timestamps_s[0] + 193.0, video.frame_timestamps_s[0] + 253.0)]
        res = belt_adapter.align_session_windows(video, belt, outside_win, method="affine_trigger_gated")
        self.assertTrue(res["sync_fit"].valid)
        self.assertFalse(res["windows"][0].valid)
        self.assertIn("outside_sync_bracket", res["windows"][0].reasons)

    def test_detect_belt_tap_events_isolates_sharp_mechanical_taps(self) -> None:
        hz = 50.0
        ts = [i / hz for i in range(500)]
        # Smooth 12 bpm breathing + 3 sharp mechanical taps at 2.0, 2.45, 3.30 s
        vals = [10.0 + 2.5 * math.sin(2.0 * math.pi * 0.2 * t) for t in ts]
        tap_times = (2.0, 2.45, 3.30)
        for tt in tap_times:
            idx = int(round(tt * hz))
            vals[idx] += 3.5
            if idx + 1 < len(vals):
                vals[idx + 1] += 1.5
        detected = belt_adapter.detect_belt_tap_events(ts, vals, nominal_hz=hz)
        self.assertEqual(len(detected), 3)
        for det, exp in zip(detected, tap_times):
            self.assertLess(abs(det - exp), 0.05)

    def test_json_roundtrip_and_waveform_free_summary(self) -> None:
        video, belt, windows = _make_clean_session(drift_ppm=250.0)
        payload = {
            "video": {
                "clock_domain": video.clock_domain,
                "fps_nominal": video.fps_nominal,
                "frame_timestamps_s": list(video.frame_timestamps_s),
                "sync_events_s": list(video.sync_events_s),
            },
            "belt": {
                "clock_domain": belt.clock_domain,
                "nominal_hz": belt.nominal_hz,
                "sample_timestamps_s": list(belt.sample_timestamps_s),
                "force_values": list(belt.force_values),
                "sync_events_s": list(belt.sync_events_s),
            },
            "windows": [list(w) for w in windows],
        }
        v2, b2, w2 = belt_adapter.session_from_dict(payload)
        res = belt_adapter.align_session_windows(v2, b2, w2, method="affine_trigger_gated")
        summary = belt_adapter.alignment_to_dict(res)
        encoded = json.dumps(summary)
        self.assertNotIn("force_values", encoded)
        self.assertTrue(summary["sync_fit"]["valid"])
        self.assertEqual(len(summary["windows"]), 2)

    def test_decoy_lock_predicate(self) -> None:
        self.assertTrue(belt_adapter.is_decoy_lock(pred_bpm=15.2, true_belt_bpm=10.0, decoy_bpm=15.0))
        self.assertFalse(belt_adapter.is_decoy_lock(pred_bpm=10.2, true_belt_bpm=10.0, decoy_bpm=15.0))
        self.assertFalse(belt_adapter.is_decoy_lock(pred_bpm=None, true_belt_bpm=10.0, decoy_bpm=15.0))
        # Not a decoy lock if true belt RR is within 3 bpm of the decoy rate
        self.assertFalse(belt_adapter.is_decoy_lock(pred_bpm=14.8, true_belt_bpm=13.5, decoy_bpm=15.0))


class SyntheticSyncBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.report = sync_eval.run_sync_benchmark(seed=20261229, trials_per_condition=4)

    def test_pinned_sync_results_match_recomputed_benchmark(self) -> None:
        pinned_path = BASE_DIR / "sync_results.json"
        self.assertTrue(pinned_path.exists(), "sync_results.json must be generated and committed")
        pinned = json.loads(pinned_path.read_text(encoding="utf-8"))
        self.assertEqual(pinned, self.report)
        self.assertTrue(pinned["synthetic_only"])
        self.assertFalse(pinned["hardware_tested"])

    def test_clock_drift_advantage_over_naive_alignment(self) -> None:
        mod = self.report["conditions"]["clock_drift_moderate_gate"]["methods"]
        self.assertEqual(mod["affine_trigger_gated"]["window_rejection_rate"], 0.0)
        self.assertLess(mod["affine_trigger_gated"]["max_midpoint_bound_ms"], 100.0)
        self.assertLess(mod["affine_trigger_gated"]["max_center_timing_err_ms"], 20.0)
        self.assertGreater(mod["naive_start_offset"]["max_center_timing_err_ms"], 100.0)
        self.assertGreater(mod["naive_xcorr_align"]["max_center_timing_err_ms"], 100.0)

        sev = self.report["conditions"]["clock_drift_severe_rate_shift"]["methods"]
        self.assertEqual(sev["affine_trigger_gated"]["window_rejection_rate"], 0.0)
        self.assertLess(sev["affine_trigger_gated"]["reference_mae_bpm"], 0.1)
        self.assertGreater(sev["naive_start_offset"]["max_center_timing_err_ms"], 5000.0)
        self.assertGreater(sev["naive_start_offset"]["reference_mae_bpm"], 0.3)
        self.assertGreater(sev["naive_xcorr_align"]["reference_mae_bpm"], 0.5)

    def test_missed_triggers_and_clock_resets_rejected_honestly(self) -> None:
        for cond in ("missed_triggers", "clock_reset_nonlinear_jump"):
            m = self.report["conditions"][cond]["methods"]
            self.assertEqual(m["affine_trigger_gated"]["session_rejection_rate"], 1.0)
            self.assertEqual(m["affine_trigger_gated"]["window_rejection_rate"], 1.0)
            self.assertIsNone(m["affine_trigger_gated"]["reference_mae_bpm"])
            self.assertIsNone(m["affine_trigger_gated"]["max_center_timing_err_ms"])
            # Naive comparators silently emit unverified windows
            self.assertEqual(m["naive_start_offset"]["session_rejection_rate"], 0.0)
            self.assertEqual(m["naive_xcorr_align"]["session_rejection_rate"], 0.0)

        reset_reasons = self.report["conditions"]["clock_reset_nonlinear_jump"]["methods"][
            "affine_trigger_gated"
        ]["sync_rejection_reasons"]
        self.assertEqual(reset_reasons.get("midpoint_residual_exceeded"), 2)
        self.assertEqual(reset_reasons.get("belt_clock_reset_or_nonmonotonic"), 2)

        miss_reasons = self.report["conditions"]["missed_triggers"]["methods"][
            "affine_trigger_gated"
        ]["sync_rejection_reasons"]
        for expected_key in (
            "missing_midpoint_trigger",
            "missing_sync_burst",
            "missed_trigger_pulse",
            "ambiguous_trigger_match",
        ):
            self.assertIn(expected_key, miss_reasons)

    def test_dropped_belt_spans_isolated_and_naive_bias_quantified(self) -> None:
        drop = self.report["conditions"]["dropped_belt_spans"]["methods"]
        ad = drop["affine_trigger_gated"]
        nv = drop["naive_start_offset"]
        xc = drop["naive_xcorr_align"]
        self.assertEqual(ad["clean_window_acceptance_rate"], 1.0)
        self.assertEqual(ad["corrupt_window_rejection_rate"], 1.0)
        self.assertLess(ad["reference_mae_bpm"], 0.1)
        # Naive comparators accept corrupted spans and suffer >1.5 bpm undercount bias
        self.assertEqual(nv["corrupt_window_rejection_rate"], 0.0)
        self.assertGreater(nv["reference_mae_bpm"], 1.5)
        self.assertLess(nv["reference_signed_bias_bpm"], -1.5)
        self.assertGreater(xc["reference_mae_bpm"], 1.5)

    def test_silent_nod_decoy_rigid_vs_nonrigid_limit(self) -> None:
        rigid = self.report["conditions"]["silent_nod_decoy_rigid"]["methods"]
        ad_r = rigid["affine_trigger_gated"]
        xc_r = rigid["naive_xcorr_align"]
        self.assertLess(ad_r["max_center_timing_err_ms"], 20.0)
        self.assertLess(ad_r["reference_mae_bpm"], 0.1)
        self.assertEqual(ad_r["fft_decoy_lock_rate"], 1.0)
        self.assertEqual(ad_r["hybrid_decoy_lock_rate"], 0.0)
        self.assertLess(ad_r["paired_hybrid_mae_bpm"], 0.2)
        # Cross-correlation alignment breaks severely under rigid nods
        self.assertGreater(xc_r["max_center_timing_err_ms"], 1000.0)

        nonrigid = self.report["conditions"]["silent_nod_decoy_nonrigid_limit"]["methods"]
        ad_n = nonrigid["affine_trigger_gated"]
        # Adapter still maintains exact clock sync and reference rate
        self.assertLess(ad_n["max_center_timing_err_ms"], 20.0)
        self.assertLess(ad_n["reference_mae_bpm"], 0.1)
        # Documented video estimator limit: non-rigid bilateral shoulder bobbing breaks Block D gate
        self.assertEqual(ad_n["fft_decoy_lock_rate"], 1.0)
        self.assertGreater(ad_n["hybrid_decoy_lock_rate"], 0.10)
        self.assertGreater(ad_n["paired_hybrid_mae_bpm"], 2.5)


if __name__ == "__main__":
    unittest.main()
