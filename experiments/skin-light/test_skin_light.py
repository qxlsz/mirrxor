"""Regression and physics tests for experiments/skin-light synthetic evaluation."""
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
import sim_skin_light as sim  # noqa: E402


class OpticalPhysicsTests(unittest.TestCase):
    def test_ita_degrees_reference_values(self):
        # Del Bino & Bernerd (2013) standard CIELAB ITA boundaries:
        # Very light > 55, Dark < -30, Deeply pigmented <= -50 (FDA 2025).
        self.assertGreater(sim.ita_degrees(72.0, 12.0), 55.0)
        self.assertLess(sim.ita_degrees(30.0, 12.0), -50.0)
        self.assertAlmostEqual(sim.ita_degrees(50.0, 15.0), 0.0, places=6)

    def test_flicker_aliasing_into_cardiac_band(self):
        # 60 Hz mains -> 120 Hz LED ripple sampled at 29.6 fps UVC droop aliases to 1.60 Hz (96 BPM).
        f_60 = sim.aliased_frequency_hz(120.0, 29.6)
        self.assertAlmostEqual(f_60, 1.60, places=4)
        self.assertAlmostEqual(f_60 * 60.0, 96.0, places=2)
        # 50 Hz mains -> 100 Hz LED ripple sampled at 24.5 fps droop aliases to 2.00 Hz (120 BPM).
        f_50 = sim.aliased_frequency_hz(100.0, 24.5)
        self.assertAlmostEqual(f_50, 2.00, places=4)
        self.assertAlmostEqual(f_50 * 60.0, 120.0, places=2)

    def test_srgb_round_trip(self):
        for lin in (0.01, 0.08, 0.25, 0.50, 0.85):
            u8 = sim.linear_to_srgb_u8(lin)
            recovered = sim.srgb_u8_to_linear(u8)
            self.assertAlmostEqual(recovered, lin, delta=0.01)

    def test_goertzel_matches_direct_dft_and_recovers_sinusoid(self):
        target_bpm = 78
        wave = [math.sin(2.0 * math.pi * (target_bpm / 60.0) * (i / 30.0)) for i in range(sim.SAMPLES)]
        bpm, qual, amp = sim.hann_spectrum_bpm(wave)
        self.assertEqual(bpm, target_bpm)
        self.assertGreater(qual, 0.90)
        self.assertAlmostEqual(amp, 1.0 / math.sqrt(2.0), places=2)

        # Verify exact agreement with direct DFT on a composite signal.
        comp = [
            0.7 * math.sin(2.0 * math.pi * (64.0 / 60.0) * (i / 30.0) + 0.3)
            + 0.4 * math.sin(2.0 * math.pi * (128.0 / 60.0) * (i / 30.0) - 0.8)
            for i in range(sim.SAMPLES)
        ]
        bpm_g, qual_g, _ = sim.hann_spectrum_bpm(comp)
        m = sum(comp) / len(comp)
        x = [(comp[i] - m) * sim._HANN[i] for i in range(sim.SAMPLES)]
        direct_powers = []
        for b in range(sim.BPM_MIN, sim.BPM_MAX + 1):
            re = sum(x[i] * math.cos(2.0 * math.pi * i * b / 1800.0) for i in range(sim.SAMPLES))
            im = sum(x[i] * math.sin(2.0 * math.pi * i * b / 1800.0) for i in range(sim.SAMPLES))
            direct_powers.append(re * re + im * im)
        tot = sum(direct_powers)
        norm = [p / tot for p in direct_powers]
        direct_peak7 = max(sum(norm[i : i + 7]) for i in range(len(norm) - 6))
        direct_bpm = sim.BPM_MIN + max(range(len(direct_powers)), key=direct_powers.__getitem__)
        self.assertEqual(bpm_g, direct_bpm)
        self.assertAlmostEqual(qual_g, direct_peak7, places=9)

    def test_clean_diffuse_recovers_pulse_and_flicker_tricks_unguarded_pos(self):
        rng = random.Random(123)
        clean = sim.simulate_window("mst_1_3", "diffuse_300lux", 74.0, rng)
        clean_est = {e["method"]: e for e in sim.evaluate_window(clean)}
        self.assertIsNotNone(clean_est["pos"]["bpm"])
        self.assertLessEqual(abs(clean_est["pos"]["bpm"] - 74.0), 1.0)
        self.assertIsNotNone(clean_est["pos_linear_guarded"]["bpm"])
        self.assertLessEqual(abs(clean_est["pos_linear_guarded"]["bpm"] - 74.0), 1.0)

        # Mixed-spectrum 120 Hz flicker at 29.6 fps aliases to 96 BPM, passes mirror.py's
        # per-frame diff > 5 gate, and is caught by pos_linear_guarded's illumination gate.
        flick = sim.simulate_window("mst_8_10", "mixed_flicker", 66.0, random.Random(124))
        self.assertLess(flick["telemetry"]["p95_frame_diff_dn"], 5.0)
        flick_est_list = sim.evaluate_window(flick)
        flick_est = {e["method"]: e for e in flick_est_list}
        self.assertIsNone(flick_est["pos_linear_guarded"]["bpm"])
        self.assertIn("illumination_modulation", flick_est["pos_linear_guarded"]["reasons"])
        validated = bench_schema.validate_record(
            {
                "schema": "mirrxor-bench/1",
                "person_id": "SYN99",
                "day": 1,
                "start_s": 0.0,
                "duration_s": sim.WINDOW_S,
                "window_id": "SYN99-d1-w1",
                "role": "test",
                "condition": "mixed_flicker",
                "reference_bpm": 66.0,
                "subgroups": {"tone": "mst_8_10"},
                "estimates": flick_est_list,
            }
        )
        self.assertEqual(validated["condition"], "mixed_flicker")


class ArtifactAndBenchTests(unittest.TestCase):
    def test_protocol_json_is_valid_and_complete(self):
        proto = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
        self.assertEqual(proto["schema_version"], 1)
        strata = proto["paired_measurement_protocol"]["skin_pigmentation"]["subjective_co_primary"][
            "fda_2025_alignment"
        ]["strata"]
        self.assertEqual([s["id"] for s in strata], ["mst_1_3", "mst_4_7", "mst_8_10"])
        self.assertGreaterEqual(proto["decisive_test"]["minimum_sample_plan"]["total_min_evaluable_people"], 90)

    def test_results_json_reproducible_and_bench_valid(self):
        raw_text = (HERE / "results.json").read_text(encoding="utf-8")
        # Privacy invariant: aggregate results must carry no person_id or window_id tokens.
        self.assertNotIn("SYN01", raw_text)
        self.assertNotIn("-d1-w", raw_text)
        saved = json.loads(raw_text)
        fresh = sim.run_all()
        self.assertEqual(saved, fresh)
        self.assertEqual(fresh["bench_summary"]["schema"], "mirrxor-bench/1")
        self.assertEqual(fresh["bench_summary"]["inputs"]["people"], 24)
        self.assertEqual(fresh["bench_summary"]["inputs"]["records"], 24 * 3 * len(sim.CONDITIONS))

        # Guarded POS must eliminate silent >10 BPM errors under flicker/screen/glare.
        audit = fresh["condition_by_tone_audit"]
        cond_subgroups = fresh["bench_summary"]["held_out_condition_subgroups"]
        # Native bench per-condition subgroups must agree with the independent audit across
        # every condition, tone band, and arm (including all-abstain guarded stress cells).
        self.assertEqual(
            fresh["bench_summary"]["held_out_baseline_subgroups"],
            cond_subgroups["diffuse_300lux"],
        )
        for cond_key in sim.CONDITIONS:
            bench_tone = cond_subgroups[cond_key]["tone"]
            self.assertEqual(bench_tone["suppressed_groups"], 0)
            for method in ("pos", "chrom", "pos_linear_guarded"):
                audit_m = audit[cond_key]["methods"][method]
                for tone_key in ("mst_1_3", "mst_4_7", "mst_8_10"):
                    got = bench_tone["groups"][tone_key]["arms"][method]
                    want = audit_m["by_tone"][tone_key]
                    self.assertEqual(got["scheduled"], want["scheduled"])
                    self.assertEqual(got["n"], want["accepted"])
                    self.assertAlmostEqual(got["coverage"], want["coverage"], places=4)
                    self.assertEqual(got["over_10"], want["over_10_count"])
                    if want["mae_bpm"] is None:
                        self.assertIsNone(got["mae"])
                        self.assertIsNone(got["within_5_rate"])
                        self.assertIsNone(got["over_10_rate"])
                    else:
                        self.assertAlmostEqual(got["mae"], want["mae_bpm"], places=3)
                        self.assertAlmostEqual(
                            got["over_10_rate"], want["confident_failure_rate"], places=4
                        )
                        self.assertGreaterEqual(got["within_5_rate"], 0.0)
                        self.assertLessEqual(got["within_5_rate"], 1.0)
                if audit_m["coverage_gap"] is None:
                    self.assertNotIn(method, bench_tone["coverage_gap"])
                else:
                    self.assertAlmostEqual(
                        bench_tone["coverage_gap"][method]["gap"],
                        audit_m["coverage_gap"],
                        delta=0.0002,
                    )
                if audit_m["mae_gap_bpm"] is None:
                    self.assertNotIn(method, bench_tone["mae_gap"])
                    self.assertNotIn(method, bench_tone["within_5_rate_gap"])
                    self.assertNotIn(method, bench_tone["over_10_rate_gap"])
                else:
                    self.assertAlmostEqual(
                        bench_tone["mae_gap"][method]["gap"],
                        audit_m["mae_gap_bpm"],
                        delta=0.002,
                    )

        for stress in ("mixed_flicker", "screen_ae_pump", "specular_glare"):
            pos_fail = audit[stress]["methods"]["pos"]["total_confident_failures"]
            guard_fail = audit[stress]["methods"]["pos_linear_guarded"]["total_confident_failures"]
            self.assertGreater(pos_fail, 0)
            self.assertEqual(guard_fail, 0)
            self.assertLess(guard_fail, pos_fail)
            # Native bench exposes the exact mixed_flicker/screen/glare POS disparities
            # while keeping all-abstain guarded error gaps undefined.
            stress_tone = cond_subgroups[stress]["tone"]
            self.assertGreater(stress_tone["mae_gap"]["pos"]["gap"], 5.0)
            self.assertGreater(stress_tone["coverage_gap"]["pos"]["gap"], 0.4)
            self.assertNotIn("pos_linear_guarded", stress_tone["mae_gap"])
            self.assertEqual(stress_tone["coverage_gap"]["pos_linear_guarded"]["gap"], 0.0)


if __name__ == "__main__":
    unittest.main()
