"""Unit & end-to-end integration tests for experiments/wearable_bench_harness/.

Run from project root:
  python3 -B -m unittest -v experiments.wearable_bench_harness.test_harness
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from experiments.wearable_bench_harness.__main__ import main as cli_main
from experiments.wearable_bench_harness.bench_runner import run_compression_check
from experiments.wearable_bench_harness.ble_validator import (
    get_harness_tmpdir,
    validate_ble_packets_file,
)
from experiments.wearable_bench_harness.lag_v3 import (
    CameraWindowEstimate,
    estimate_camera_window,
    hann_matched_reference,
    normalize_ref_source,
    pair_window_lag_v3,
)
from experiments.wearable_bench_harness.orchestrator import evaluate_session
from experiments.wearable_bench_harness.report import (
    canonical_sha256,
    render_session_markdown,
    to_canonical_json,
)
from experiments.wearable_bench_harness.shortcut_validator import (
    classify_clock_skew,
    format_skew_notice,
    validate_shortcut_file,
)
from experiments.wearable_bench_harness.synthetic_sessions import (
    BASE_EPOCH_MS,
    SCENARIO_IDS,
    _encode_ble_hrm_packet,
    _synthesize_ppg_trace,
    generate_scenario,
    run_synthetic_suite,
)


class _TmpDirTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.work_dir = Path(
            tempfile.mkdtemp(prefix="harness_test_", dir=str(get_harness_tmpdir()))
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.work_dir, ignore_errors=True)


class TestShortcutValidator(_TmpDirTestCase):
    def test_01_clock_skew_boundaries_and_notice(self) -> None:
        self.assertEqual(classify_clock_skew(100_000, 95_000), (5000, "ok"))
        self.assertEqual(classify_clock_skew(100_000, 105_000), (-5000, "ok"))
        self.assertEqual(classify_clock_skew(100_000, 94_999), (5001, "warn_skew"))
        self.assertEqual(classify_clock_skew(100_000, 105_001), (-5001, "warn_skew"))
        self.assertEqual(classify_clock_skew(100_000, None), (None, "unknown"))
        notice = format_skew_notice(7500, "warn_skew")
        self.assertIn("7.5 s behind", notice)
        self.assertIn("Set Automatically", notice)

    def test_02_shortcut_pipe_text_and_phone_time_line(self) -> None:
        p = self.work_dir / "shortcut_pipe.json"
        p.write_text(json.dumps({
            "serverNowMs": BASE_EPOCH_MS + 20_000,
            "samples": (
                "PHONE_TIME|2025-12-29T20:26:59.000Z\n"
                "2025-12-29T20:26:40.000Z|2025-12-29T20:26:45.000Z|71,5|bpm|Apple Watch\n"
                "2025-12-29T20:26:45.000Z|2025-12-29T20:26:50.000Z|72.0|beats/min|Apple Watch"
            ),
        }), encoding="utf-8")
        res = validate_shortcut_file(p, session_start_epoch_ms=BASE_EPOCH_MS)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["clock_skew_ms"], 1000)
        self.assertEqual(res["clock_skew_status"], "ok")
        self.assertEqual(res["bpms"], [71.5, 72.0])

    def test_03_shortcut_rejects_invalid_date_and_out_of_order(self) -> None:
        p = self.work_dir / "shortcut_bad.json"
        p.write_text(json.dumps({
            "serverNowMs": BASE_EPOCH_MS + 20_000,
            "phoneTime": "2025-12-29T20:26:59.500Z",
            "samples": [
                {"start": "2025-12-29T20:26:45.000Z", "end": "2025-12-29T20:26:50.000Z", "bpm": 70, "source": "Apple Watch"},
                {"start": "2025-12-29T20:26:40.000Z", "end": "2025-12-29T20:26:44.000Z", "bpm": 71, "source": "Apple Watch"},
                {"start": "2026-02-30T00:00:00.000Z", "end": "2026-02-30T00:00:05.000Z", "bpm": 72, "source": "Apple Watch"},
            ],
        }), encoding="utf-8")
        res = validate_shortcut_file(p, session_start_epoch_ms=BASE_EPOCH_MS)
        self.assertFalse(res["ok"])
        codes = {e["code"] for e in res["errors"]}
        self.assertIn("ERR_SHORTCUT_OUT_OF_ORDER", codes)
        self.assertIn("ERR_SHORTCUT_ROW_INVALID", codes)
        self.assertEqual(res["times_s"], [])

    def test_04_shortcut_rejects_missing_phone_time_when_required(self) -> None:
        p = self.work_dir / "shortcut_no_phone.json"
        p.write_text(json.dumps({
            "serverNowMs": BASE_EPOCH_MS + 20_000,
            "samples": [
                {"start": "2025-12-29T20:26:40.000Z", "end": "2025-12-29T20:26:45.000Z", "bpm": 72, "source": "Apple Watch"},
            ],
        }), encoding="utf-8")
        res = validate_shortcut_file(p, session_start_epoch_ms=BASE_EPOCH_MS, require_clock_check=True)
        self.assertFalse(res["ok"])
        self.assertEqual(res["clock_skew_status"], "unknown")
        self.assertIn("ERR_CLOCK_SKEW_UNKNOWN", {e["code"] for e in res["errors"]})


class TestBleBridgeValidator(_TmpDirTestCase):
    def test_05_ble_bridge_decodes_valid_packets_and_gates_no_contact(self) -> None:
        p = self.work_dir / "ble_valid.json"
        packets = [
            {"endMs": BASE_EPOCH_MS + 1000, "hex": _encode_ble_hrm_packet(68, [880.0], contact_detected=True)},
            {"endMs": BASE_EPOCH_MS + 2000, "hex": _encode_ble_hrm_packet(69, [], contact_detected=False)},
            {"endMs": BASE_EPOCH_MS + 3000, "hex": _encode_ble_hrm_packet(70, [857.0], contact_detected=True)},
        ]
        p.write_text(json.dumps({"deviceName": "Polar H10 DEADBEEF", "packets": packets}), encoding="utf-8")
        res = validate_ble_packets_file(p, session_start_epoch_ms=BASE_EPOCH_MS)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["source"], "ble_hr:polar_h10")
        self.assertEqual(res["gated_count"], 1)
        self.assertEqual(res["gated_reasons"], {"no_contact": 1})
        self.assertEqual(res["bpms"], [68.0, 70.0])

    def test_06_ble_bridge_fails_closed_on_truncated_trailing_and_out_of_order(self) -> None:
        p = self.work_dir / "ble_bad.json"
        p.write_text(json.dumps({
            "deviceName": "Wahoo TICKR 1234",
            "packets": [
                {"endMs": BASE_EPOCH_MS + 2000, "hex": "0748"},      # ERR_TRUNCATED_HR16
                {"endMs": BASE_EPOCH_MS + 3000, "hex": "064800"},    # ERR_TRAILING_BYTES (strict)
                {"endMs": BASE_EPOCH_MS + 1000, "hex": "0648"},      # ERR_OUT_OF_ORDER_TIMESTAMP
            ],
        }), encoding="utf-8")
        res = validate_ble_packets_file(p, session_start_epoch_ms=BASE_EPOCH_MS)
        self.assertFalse(res["ok"])
        codes = {e["code"] for e in res["errors"]}
        self.assertEqual(codes, {"ERR_TRUNCATED_HR16", "ERR_TRAILING_BYTES", "ERR_OUT_OF_ORDER_TIMESTAMP"})
        self.assertEqual(res["times_s"], [])
        self.assertIsNone(res["hrv"])


class TestLagV3Engine(_TmpDirTestCase):
    def test_07_normalize_ref_source_mapping(self) -> None:
        self.assertEqual(normalize_ref_source("apple_watch_workout"), ("apple_watch_workout", "watch_workout"))
        self.assertEqual(normalize_ref_source("ble_chest_strap"), ("ble_chest_strap", "chest_strap"))
        self.assertEqual(normalize_ref_source("unknown"), ("unknown", "unknown"))
        with self.assertRaises(ValueError):
            normalize_ref_source("invalid_sensor")

    def test_08_hann_matched_reference_blocks_internal_gap_and_nan(self) -> None:
        # Clean 5 s series passes
        res_ok = hann_matched_reference([0.0, 5.0, 10.0, 15.0, 20.0], [70.0] * 5, 0.0, 20.0, 0.0)
        self.assertTrue(res_ok.ok)
        self.assertAlmostEqual(res_ok.bpm, 70.0, places=4)

        # 12 s internal gap (> 8 s max) fails closed
        res_gap = hann_matched_reference([0.0, 2.0, 14.0, 20.0], [70.0] * 4, 0.0, 20.0, 0.0)
        self.assertFalse(res_gap.ok)

        # Non-finite reading inside window fails closed
        res_nan = hann_matched_reference([0.0, 5.0, 10.0, 15.0, 20.0], [70.0, float("nan"), 70.0, 70.0, 70.0], 0.0, 20.0, 0.0)
        self.assertFalse(res_nan.ok)

    def test_09_ble_strap_5s_grouped_guard_preserves_rest_hrv_yield(self) -> None:
        sig, _ = _synthesize_ppg_trace(lambda t: 68.0, duration_s=40.0, seed=409)
        cam = estimate_camera_window(sig, 5.0)
        # 1 Hz strap with realistic ±3.2 BPM beat-to-beat RSA jitter (unbinned range > 6 BPM, 5 s binned steady!)
        times = [float(s) for s in range(0, 35)]
        bpms = [68.0 + (3.4 if (s % 2 == 0) else -3.4) for s in range(0, 35)]
        dec_strap = pair_window_lag_v3(cam, times, bpms, ref_source="ble_chest_strap")
        dec_watch = pair_window_lag_v3(cam, times, bpms, ref_source="apple_watch_workout")
        self.assertTrue(dec_strap.accepted, dec_strap)
        self.assertFalse(dec_watch.accepted)
        self.assertEqual(dec_watch.reason, "ref_slope_burst_reject")

    def test_10_unknown_source_abstains_on_mild_spread(self) -> None:
        cam = CameraWindowEstimate(
            window_id="w_test",
            window_start=20.0,
            window_end=40.0,
            window_mid=30.0,
            bpm_full=72.0,
            bpm_h1=71.2,
            bpm_mid=72.0,
            bpm_h2=72.8,
            half_delta_bpm=1.6,
            spectral_ok=True,
            half_spectral_ok=True,
            legacy_half_gate_ok=True,
            tight_half_gate_ok=True,
            rival_ratio=12.0,
            mass_density=0.40,
            seg_spread_bpm=1.6,  # passes watch_workout <=2.5, fails unknown <=1.0
            local_peak_to_bg=80.0,
            phase_coherence_3seg=0.95,
            phase_coherence_12=0.94,
            phase_coherence_4q=0.94,
            amp_ratio_4q=0.90,
            pre_window_20s_ok=True,
        )
        times = [float(t) for t in range(0, 60, 5)]
        bpms = [72.0] * len(times)
        dec_unk = pair_window_lag_v3(cam, times, bpms, ref_source="unknown")
        self.assertFalse(dec_unk.accepted)
        self.assertEqual(dec_unk.reason, "unknown_source_ramp_abstain")


class TestBenchIntegrationAndCli(_TmpDirTestCase):
    def test_11_compression_check_pass_and_reject(self) -> None:
        ok_res = run_compression_check({
            "kind": "stream",
            "input": {"codec": "mrxr_v1", "width": 640, "height": 480, "fps": 30, "mrxr_profile": "A"},
        })
        self.assertTrue(ok_res["ok"])
        self.assertEqual(ok_res["verdict"], "pass")

        bad_res = run_compression_check({
            "kind": "stream",
            "input": {"codec": "h264", "width": 1280, "height": 720, "fps": 30, "video_bitrate_bps": 200_000, "crf": 28},
        })
        self.assertFalse(bad_res["ok"])
        self.assertEqual(bad_res["exit_code"], 2)
        self.assertEqual(bad_res["verdict"], "reject")

    def test_12_cli_evaluate_exit_codes_and_markdown_rendering(self) -> None:
        s01_dir = generate_scenario("S01_clean_mac_apple_watch_workout", self.work_dir)
        s03_dir = generate_scenario("S03_clock_skew_violation", self.work_dir)

        out1 = io.StringIO()
        with contextlib.redirect_stdout(out1):
            code1 = cli_main(["evaluate", str(s01_dir), "--format", "markdown"])
        self.assertEqual(code1, 0)
        self.assertIn("**`GO`**", out1.getvalue())

        out3 = io.StringIO()
        with contextlib.redirect_stdout(out3):
            code3 = cli_main(["evaluate", str(s03_dir), "--format", "json"])
        self.assertEqual(code3, 2)
        rep3 = json.loads(out3.getvalue())
        self.assertEqual(rep3["verdict"], "FAIL-CLOSED")
        self.assertEqual(rep3["stages"]["stage3_lag_v3_pairing"]["total_accepted_pairs"], 0)

    def test_13_dual_reference_provenance_separation(self) -> None:
        s06_dir = generate_scenario("S06_dual_ref_watch_vs_ble_strap", self.work_dir)
        rep = evaluate_session(s06_dir)
        self.assertEqual(rep["verdict"], "GO")
        cross = rep["stages"]["stage3_lag_v3_pairing"]["cross_device_comparison"]
        self.assertTrue(cross["provenance_separated"])
        self.assertGreaterEqual(cross["overlap_windows"], 10)
        md = render_session_markdown(rep)
        self.assertIn("Cross-Device Provenance Comparison", md)
        self.assertIn("apple_watch_workout", md)
        self.assertIn("ble_chest_strap", md)

    def test_14_r1_r3_cohort_guards_fire_without_pii_leak(self) -> None:
        s07_dir = generate_scenario("S07_uncalibrated_dark_skin_missing_ref_cohort", self.work_dir)
        rep = evaluate_session(s07_dir)
        self.assertEqual(rep["verdict"], "FAIL-CLOSED")
        s4 = rep["stages"]["stage4_bench_cohort_gates"]
        self.assertTrue(s4["r1_r3_guards"]["triggered"])
        self.assertEqual(s4["change_gates"]["arms"]["arm@60s"]["people_not_scored"], 10)
        self.assertGreater(s4["change_gates"]["test_windows_without_reference"], 0)
        self.assertEqual(s4["fairness_gates"]["arms"]["arm@60s"]["people_without_calibration"], 10)
        self.assertNotIn("SUBJ0", to_canonical_json(rep))

    def test_15_full_8_scenario_e2e_suite_all_pass(self) -> None:
        suite = run_synthetic_suite(self.work_dir / "suite_a")
        self.assertEqual(suite["scenario_count"], 8)
        self.assertEqual(len(SCENARIO_IDS), 8)
        for entry in suite["scenarios"]:
            self.assertTrue(entry["passed"], f"{entry['scenario_id']}: {entry['summary_note']}")
        self.assertTrue(suite["all_passed"])

    def test_16_two_sequential_runs_byte_identical_json(self) -> None:
        run1 = run_synthetic_suite(self.work_dir / "det_1")
        run2 = run_synthetic_suite(self.work_dir / "det_2")
        j1 = to_canonical_json(run1)
        j2 = to_canonical_json(run2)
        self.assertEqual(j1, j2)
        self.assertEqual(run1["report_sha256"], run2["report_sha256"])
        self.assertEqual(canonical_sha256(run1), canonical_sha256(run2))


if __name__ == "__main__":
    unittest.main()
