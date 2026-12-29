"""Physics, edge-case, and reproducibility tests for background illumination telemetry."""
import json
import math
from pathlib import Path
import random
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from bench import schema as bench_schema  # noqa: E402
import bg_telemetry as bg  # noqa: E402
import sim_skin_light as sl  # noqa: E402


class BackgroundTelemetryPhysicsTests(unittest.TestCase):
    def test_hilbert_quadrature_shifts_sinusoid_by_90_degrees(self):
        freq_hz = 1.6
        sin_wave = [math.sin(2.0 * math.pi * freq_hz * (i / bg.TARGET_FPS)) for i in range(bg.SAMPLES)]
        cos_wave = [math.cos(2.0 * math.pi * freq_hz * (i / bg.TARGET_FPS)) for i in range(bg.SAMPLES)]
        quad = bg.hilbert_quadrature(sin_wave)
        # Hilbert transform of sin(wt) is -cos(wt) (exact in interior, tiny mirror cusp at edges).
        self.assertLess(bg._corr(quad, cos_wave), -0.99)
        self.assertLess(bg._corr(quad[30:-30], cos_wave[30:-30]), -0.999)
        self.assertLess(abs(bg._corr(quad, sin_wave)), 0.02)

    def test_aliasing_across_frame_rates(self):
        self.assertAlmostEqual(sl.aliased_frequency_hz(120.0, 30.0), 0.0, places=4)
        self.assertAlmostEqual(sl.aliased_frequency_hz(120.0, 29.0) * 60.0, 240.0, places=2)
        self.assertAlmostEqual(sl.aliased_frequency_hz(120.0, 29.6) * 60.0, 96.0, places=2)
        self.assertAlmostEqual(sl.aliased_frequency_hz(120.0, 29.7) * 60.0, 72.0, places=2)
        self.assertAlmostEqual(sl.aliased_frequency_hz(100.0, 24.5) * 60.0, 120.0, places=2)
        self.assertAlmostEqual(sl.aliased_frequency_hz(240.0, 29.85) * 60.0, 72.0, places=2)

    def test_welch_coherence_is_rolling_shutter_phase_invariant(self):
        f_hz = 96.0 / 60.0
        x = [math.sin(2.0 * math.pi * f_hz * (i / bg.TARGET_FPS)) for i in range(bg.SAMPLES)]
        idx_96 = 96 - bg.BPM_MIN
        for phase in (0.0, math.pi / 3.0, math.pi / 2.0, math.pi):
            y = [math.sin(2.0 * math.pi * f_hz * (i / bg.TARGET_FPS) + phase) for i in range(bg.SAMPLES)]
            msc, _, _ = bg.welch_coherence_cardiac(x, y)
            self.assertGreater(msc[idx_96], 0.99)
        # Unrelated frequency should have low coherence at 96 BPM.
        z = [math.sin(2.0 * math.pi * (62.0 / 60.0) * (i / bg.TARGET_FPS)) for i in range(bg.SAMPLES)]
        msc_orth, _, _ = bg.welch_coherence_cardiac(x, z)
        self.assertLess(msc_orth[idx_96], 0.15)

    def test_localized_single_patch_distractor_rejected_by_row_consensus(self):
        scene = bg.simulate_scene_window("mst_1_3", "bg_distractor_one_side", 66.0, random.Random(101))
        btel = bg.extract_background_telemetry(scene)
        self.assertTrue(btel["bg_usable"])
        self.assertFalse(btel["bg_active"])
        row0 = btel["pair_diagnostics"][0]
        row1 = btel["pair_diagnostics"][1]
        self.assertTrue(row0["localized_distractor"])
        self.assertFalse(row1["localized_distractor"])
        ests, _ = bg.evaluate_scene(scene)
        by_m = {e["method"]: e for e in ests}
        self.assertIsNotNone(by_m["pos_bg_gate"]["bpm"])
        self.assertLessEqual(abs(by_m["pos_bg_gate"]["bpm"] - 66.0), 1.0)
        self.assertIsNotNone(by_m["pos_bg_cancel"]["bpm"])
        self.assertLessEqual(abs(by_m["pos_bg_cancel"]["bpm"] - 66.0), 1.0)

    def test_clipped_and_dark_background_patches_degrade_gracefully(self):
        scene = bg.simulate_scene_window("mst_1_3", "clean_diffuse_30fps", 70.0, random.Random(102))
        # Force all 4 background patches clipped (e.g. bright window behind user).
        scene["bg_patch_stats"] = [
            {"min_channel_dn": 254.0, "max_channel_dn": 255.0, "clip_frac": 1.0} for _ in range(4)
        ]
        btel = bg.extract_background_telemetry(scene)
        self.assertFalse(btel["bg_usable"])
        self.assertFalse(btel["bg_active"])
        ests, _ = bg.evaluate_scene(scene)
        by_m = {e["method"]: e for e in ests}
        self.assertIsNotNone(by_m["pos_bg_cancel"]["bpm"])
        self.assertLessEqual(abs(by_m["pos_bg_cancel"]["bpm"] - 70.0), 1.0)

    def test_rolling_shutter_90deg_separates_phosphor_led_where_motion_and_zerolag_fail(self):
        scene = bg.simulate_scene_window(
            "mst_4_7",
            "led120_phosphor_96bpm",
            64.0,
            random.Random(7),
            rolling_shutter_phase_rad=math.pi / 2.0,
        )
        # Smooth 1.6 Hz aliased LED sits well below mirror.py's 5 DN motion cutoff.
        self.assertLess(scene["face_telemetry"]["p95_frame_diff_dn"], 5.0)
        ests, btel = bg.evaluate_scene(scene, include_zerolag_ablation=True)
        by_m = {e["method"]: e for e in ests}
        self.assertTrue(btel["bg_active"])
        self.assertEqual(btel["bg_peak_bpm"], 96)
        # Existing motion guard and naive zero-lag regression are both hijacked to 96 BPM.
        self.assertEqual(by_m["pos_motion_guard"]["bpm"], 96.0)
        self.assertEqual(by_m["pos_bg_cancel_zerolag"]["bpm"], 96.0)
        # Background gate safely abstains; mirror-Hilbert quadrature cancellation recovers 64 BPM.
        self.assertIsNone(by_m["pos_bg_gate"]["bpm"])
        self.assertIsNotNone(by_m["pos_bg_cancel"]["bpm"])
        self.assertLessEqual(abs(by_m["pos_bg_cancel"]["bpm"] - 64.0), 1.0)

    def test_coincident_pulse_and_zero_pulse_decoy_safety(self):
        # Zero-pulse mannequin + 72 BPM aliased phosphor LED.
        decoy = bg.simulate_scene_window("mst_4_7", "decoy_zero_pulse_led_72bpm", 72.0, random.Random(201))
        d_ests, _ = bg.evaluate_scene(decoy)
        d_by_m = {e["method"]: e for e in d_ests}
        self.assertEqual(d_by_m["pos_motion_guard"]["bpm"], 72.0)
        self.assertIsNone(d_by_m["pos_bg_gate"]["bpm"])
        self.assertIn("coincident_background_frequency", d_by_m["pos_bg_gate"]["reasons"])
        self.assertIsNone(d_by_m["pos_bg_cancel"]["bpm"])
        self.assertIn("coincident_background_frequency", d_by_m["pos_bg_cancel"]["reasons"])

        # True 72 BPM pulse coincident with 72 BPM aliased phosphor LED.
        coinc = bg.simulate_scene_window("mst_4_7", "coincident_led120_72bpm", 72.0, random.Random(202))
        c_ests, _ = bg.evaluate_scene(coinc)
        c_by_m = {e["method"]: e for e in c_ests}
        self.assertIsNone(c_by_m["pos_bg_gate"]["bpm"])
        self.assertIn("coincident_background_frequency", c_by_m["pos_bg_gate"]["reasons"])
        self.assertIsNone(c_by_m["pos_bg_cancel"]["bpm"])
        self.assertIn("coincident_background_frequency", c_by_m["pos_bg_cancel"]["reasons"])

        # Schema check on coincident record.
        rec = bench_schema.validate_record(
            {
                "schema": "mirrxor-bench/1",
                "person_id": "SYN99",
                "day": 1,
                "start_s": 100.0,
                "duration_s": bg.WINDOW_S,
                "window_id": "SYN99-d1-coinc-w1",
                "role": "test",
                "condition": "coincident_led120_72bpm",
                "reference_bpm": 72.0,
                "subgroups": {"tone": "mst_4_7"},
                "estimates": c_ests,
            }
        )
        self.assertEqual(rec["condition"], "coincident_led120_72bpm")

    def test_face_only_display_limit_exposes_background_blind_spot(self):
        lim = bg.simulate_scene_window("mst_8_10", "display_face_only_limit", 60.0, random.Random(303))
        btel = bg.extract_background_telemetry(lim)
        # Only 2% wall spill -> background telemetry cannot detect the display swing.
        self.assertFalse(btel["bg_active"])


class BackgroundTelemetryArtifactTests(unittest.TestCase):
    def test_results_json_reproducible_privacy_safe_and_bench_valid(self):
        raw_text = (HERE / "bg_telemetry_results.json").read_text(encoding="utf-8")
        # Privacy invariant: aggregate results must carry no person_id or window_id tokens.
        self.assertNotIn("SYN01", raw_text)
        self.assertNotIn("-d1-w", raw_text)
        self.assertNotIn("-d1-coinc-w", raw_text)

        saved = json.loads(raw_text)
        fresh = bg.run_all()
        self.assertEqual(saved, fresh)

        self.assertEqual(fresh["bench_summary"]["schema"], "mirrxor-bench/1")
        self.assertEqual(fresh["bench_summary"]["inputs"]["people"], 15)

        groups = fresh["group_summary"]
        # Zero lost true positives on clean and benign non-cardiac scenes.
        for grp in ("clean", "benign_noncardiac"):
            self.assertEqual(groups[grp]["pos_bg_gate"]["lost_tp_count"], 0)
            self.assertEqual(groups[grp]["pos_bg_cancel"]["lost_tp_count"], 0)
        # Trial 3 face-only broadband guard loses true positives on benign out-of-band alias.
        self.assertGreater(groups["benign_noncardiac"]["pos_face_only_guard"]["lost_tp_count"], 0)
        self.assertEqual(groups["inband_noncoincident"]["pos_face_only_guard"]["lost_tp_rate"], 1.0)

        # On in-band non-coincident confounds, background cancellation slashes >10 BPM
        # silent failures by >90%, drops MAE < 1 BPM, and achieves positive net TP delta.
        inb = groups["inband_noncoincident"]
        self.assertGreater(inb["pos_motion_guard"]["over_10_count"], 25)
        self.assertLessEqual(inb["pos_bg_cancel"]["over_10_count"], 2)
        self.assertLess(inb["pos_bg_cancel"]["mae_bpm"], 1.0)
        self.assertGreater(inb["pos_bg_cancel"]["net_tp_delta"], 0)

        # On zero-pulse decoys, existing motion guard has >50% false positives;
        # background cancellation cuts decoy FPs below 5%.
        dec = groups["zero_pulse_decoy"]
        self.assertGreater(dec["pos_motion_guard"]["decoy_fp_rate"], 0.50)
        self.assertLess(dec["pos_bg_cancel"]["decoy_fp_rate"], 0.05)

        # Rolling-shutter ablation proves quadrature is required at 90-degree phase lag.
        rs90 = fresh["rolling_shutter_ablation"]["90"]
        self.assertEqual(rs90["pos_bg_cancel_zerolag"]["tp_rate"], 0.0)
        self.assertEqual(rs90["pos_bg_cancel_zerolag"]["over_10_count"], 9)
        self.assertGreaterEqual(rs90["pos_bg_cancel"]["tp_rate"], 0.50)
        self.assertEqual(rs90["pos_bg_cancel"]["over_10_count"], 0)


if __name__ == "__main__":
    unittest.main()
