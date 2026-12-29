"""Unit and regression tests for reference-free clipped pixel masking and exposure telemetry."""
from __future__ import annotations

import inspect
import json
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
from bench import score as bench_score  # noqa: E402
import highlight_mask as hm  # noqa: E402


class HighlightMaskUnitTests(unittest.TestCase):
    def test_display_flicker_excluded_from_scope(self):
        for cond_key, cfg in hm.CONDITIONS.items():
            self.assertNotIn("flicker", cond_key.lower())
            self.assertNotIn("screen", cond_key.lower())
            self.assertNotIn("flicker_hz", cfg)
            self.assertNotIn("screen_hz", cfg)
            self.assertIn(cfg["glare_mode"], ("none", "static", "moving"))

    def test_srgb_lut_matches_exact_transfer(self):
        for i in range(0, 1001):
            val = i / 1000.0
            exact = hm.linear_to_srgb_u8(val)
            approx = hm._SRGB_LUT[int(val * hm._LUT_SIZE + 0.5)]
            self.assertLessEqual(abs(exact - approx), 1)

    def test_reference_free_api_takes_no_ground_truth(self):
        ext_params = set(inspect.signature(hm.extract_masked_traces_and_telemetry).parameters)
        eval_params = set(inspect.signature(hm.evaluate_extracted).parameters)
        for forbidden in ("reference_bpm", "true_bpm", "tone", "condition"):
            self.assertNotIn(forbidden, ext_params)
            self.assertNotIn(forbidden, eval_params)

    def test_static_boundary_chatter_vs_moving_glare_hysteresis(self):
        # 25-pixel ROI over 600 frames: 5 static clipped pixels (255), 1 static
        # boundary pixel jittering 249<->250 every frame, 19 clean skin pixels.
        static_frames = []
        for t in range(hm.SAMPLES):
            frame = [(255, 255, 255)] * 5
            boundary = 250 if (t % 2 == 0) else 249
            frame.append((boundary, 220, 200))
            frame.extend([(150, 120, 100)] * 19)
            static_frames.append(frame)
        st = hm.extract_masked_traces_and_telemetry(static_frames)
        tel_s = st["telemetry"]
        # Schmitt-trigger hysteresis (250 enter / 244 exit) eliminates 1-DN static chatter.
        self.assertEqual(tel_s["mask_churn_rate"], 0.0)
        self.assertLessEqual(tel_s["glare_sweep_excess"], hm.MAX_GLARE_SWEEP_EXCESS)
        self.assertAlmostEqual(tel_s["persistent_unclipped_frac"], 19 / 25, places=4)
        est_s = {e["method"]: e for e in hm.evaluate_extracted(st)}
        self.assertNotIn("moving_glare_churn", est_s["pos_union_mask_guarded"]["reasons"])

        # Moving 5-pixel clipped highlight sliding across indices 0..19 every 20 frames.
        moving_frames = []
        for t in range(hm.SAMPLES):
            start = (t // 2) % 15
            frame = [
                (255, 255, 255) if start <= p < start + 5 else (150, 120, 100)
                for p in range(25)
            ]
            moving_frames.append(frame)
        mv = hm.extract_masked_traces_and_telemetry(moving_frames)
        tel_m = mv["telemetry"]
        self.assertGreater(tel_m["glare_sweep_excess"], hm.MAX_GLARE_SWEEP_EXCESS)
        self.assertGreater(tel_m["mask_churn_rate"], hm.MAX_MASK_CHURN_RATE)
        est_m = {e["method"]: e for e in hm.evaluate_extracted(mv)}
        self.assertIsNone(est_m["pos_union_mask_guarded"]["bpm"])
        self.assertIn("moving_glare_churn", est_m["pos_union_mask_guarded"]["reasons"])

    def test_underexposed_roi_exposure_telemetry_gate(self):
        dark_frames = [[(24, 20, 16)] * 25 for _ in range(hm.SAMPLES)]
        ext = hm.extract_masked_traces_and_telemetry(dark_frames)
        self.assertEqual(ext["telemetry"]["masked_underexposed_frac"], 1.0)
        self.assertLess(ext["telemetry"]["masked_min_channel_dn"], hm.MIN_CHANNEL_DN)
        est = {e["method"]: e for e in hm.evaluate_extracted(ext)}
        self.assertIsNone(est["pos_union_mask_guarded"]["bpm"])
        self.assertIn("underexposed_roi", est["pos_union_mask_guarded"]["reasons"])

    def test_matched_pair_structure_and_glare_separation(self):
        p_frames, n_frames, meta = hm.simulate_matched_pair(
            "mst_1_3", "moving_glare_local", 72.0, random.Random(7)
        )
        self.assertEqual(len(p_frames), hm.SAMPLES)
        self.assertEqual(len(n_frames), hm.SAMPLES)
        self.assertEqual(len(p_frames[0]), hm.GRID_PIXELS)
        self.assertEqual(meta["glare_mode"], "moving")
        self.assertGreaterEqual(abs(meta["glare_bpm"] - 72.0), 18.0)

        # Clipped pixels are identical between matched pulse and no-pulse clips,
        # and unclipped means track the same baseline exposure/glare trajectory.
        p_ext = hm.extract_masked_traces_and_telemetry(p_frames)
        n_ext = hm.extract_masked_traces_and_telemetry(n_frames)
        self.assertAlmostEqual(
            p_ext["telemetry"]["clip_frac_mean"], n_ext["telemetry"]["clip_frac_mean"], delta=0.01
        )
        self.assertAlmostEqual(
            p_ext["telemetry"]["glare_sweep_excess"],
            n_ext["telemetry"]["glare_sweep_excess"],
            delta=0.05,
        )

        # Single-window record passes strict mirrxor-bench/1 schema validation.
        rec = bench_schema.validate_record(
            {
                "schema": "mirrxor-bench/1",
                "person_id": "HM99",
                "day": 1,
                "start_s": 0.0,
                "duration_s": hm.WINDOW_S,
                "window_id": "HM99-d1-w1",
                "role": "test",
                "condition": "moving_glare_local",
                "reference_bpm": 72.0,
                "subgroups": {"tone": "mst_1_3"},
                "estimates": hm.evaluate_extracted(p_ext),
            }
        )
        self.assertEqual(rec["condition"], "moving_glare_local")


class HighlightMaskStudyRegressionTests(unittest.TestCase):
    def test_results_json_reproducible_privacy_safe_and_discriminating(self):
        raw_text = (HERE / "results.json").read_text(encoding="utf-8")
        # Privacy invariant: no person_id or window_id tokens in aggregate report.
        self.assertNotIn("HM01", raw_text)
        self.assertNotIn("-d1-w", raw_text)

        saved = json.loads(raw_text)
        fresh = hm.run_all()
        self.assertEqual(saved, fresh)

        meta = fresh["synthetic_study"]
        self.assertTrue(meta["display_flicker_excluded"])
        self.assertEqual(meta["total_people"], 24)
        self.assertEqual(meta["pulse_records"], 24 * 2 * len(hm.CONDITIONS))
        self.assertEqual(meta["matched_nopulse_clips"], meta["pulse_records"])

        bench_rep = fresh["bench_pulse_report"]
        self.assertEqual(bench_rep["schema"], "mirrxor-bench/1")
        self.assertEqual(bench_rep["baseline_method"], "pos_unmasked")
        self.assertEqual(bench_rep["baseline_condition"], "diffuse_clean")
        conds = bench_rep["conditions"]
        nopulse = fresh["matched_nopulse_audit"]
        tel = fresh["exposure_telemetry_pulse"]

        # 1. Clean diffuse baseline: zero regression on shared windows across all masking arms.
        for arm in ("pos_frame_mask", "pos_union_mask", "pos_union_mask_guarded"):
            self.assertEqual(conds["diffuse_clean"]["versus_baseline"][arm]["delta_mae"], 0.0)
            self.assertEqual(
                conds["diffuse_clean"]["arms"][arm]["coverage"],
                conds["diffuse_clean"]["arms"]["pos_unmasked"]["coverage"],
            )
        # Honest no-pulse baseline finding: mirror.py quality >= 0.18 emits >15% false accepts
        # on pure-noise clips even with zero glare.
        self.assertGreater(nopulse["diffuse_clean"]["methods"]["pos_unmasked"]["false_accept_rate"], 0.15)
        self.assertEqual(
            nopulse["diffuse_clean"]["methods"]["pos_union_mask_guarded"]["false_accept_rate"],
            nopulse["diffuse_clean"]["methods"]["pos_unmasked"]["false_accept_rate"],
        )

        # 2. Static localized glare: pixel masking recovers large coverage vs blunt whole-window
        # rejection (0%) while reducing mst_8_10 >10 BPM failures (4 -> 2), and stress subgroup
        # scorer exposes the honest mst_8_10 coverage drop (0.5625 -> 0.375).
        sg_local = conds["static_glare_local"]
        self.assertEqual(sg_local["arms"]["pos_window_clip_gate"]["coverage"], 0.0)
        self.assertGreaterEqual(sg_local["arms"]["pos_union_mask_guarded"]["coverage"], 0.75)
        self.assertEqual(
            sg_local["subgroups"]["tone"]["groups"]["mst_1_3"]["arms"]["pos_union_mask_guarded"]["coverage"],
            1.0,
        )
        self.assertEqual(
            sg_local["subgroups"]["tone"]["groups"]["mst_4_7"]["arms"]["pos_union_mask_guarded"]["coverage"],
            1.0,
        )
        self.assertLess(
            sg_local["arms"]["pos_union_mask_guarded"]["over_10"],
            sg_local["arms"]["pos_unmasked"]["over_10"],
        )
        self.assertLess(
            sg_local["subgroups"]["tone"]["groups"]["mst_8_10"]["arms"]["pos_union_mask_guarded"]["coverage"],
            sg_local["subgroups"]["tone"]["groups"]["mst_8_10"]["arms"]["pos_unmasked"]["coverage"],
        )

        # 3. Severe static glare: unmasked RGB emits confident >10 BPM errors and no-pulse FPR;
        # persistent_unclipped_frac < 0.25 eliminates both cleanly.
        sg_sev = conds["static_glare_severe"]
        self.assertGreater(sg_sev["arms"]["pos_unmasked"]["over_10"], 0)
        self.assertGreater(nopulse["static_glare_severe"]["methods"]["pos_unmasked"]["false_accept_rate"], 0.2)
        self.assertEqual(sg_sev["arms"]["pos_union_mask_guarded"]["over_10"], 0)
        self.assertEqual(nopulse["static_glare_severe"]["methods"]["pos_union_mask_guarded"]["false_accept_rate"], 0.0)

        # 4. Moving localized glare: unmasked fails catastrophically; per-frame mask collapses
        # mst_8_10 coverage (coverage_gap = 1.0) and still emits >50% no-pulse FPR; unguarded
        # union mask recovers pulse MAE but leaks >50% no-pulse FPR from moving unclipped halo;
        # guarded union mask eliminates all >10 BPM errors and no-pulse FPR symmetrically.
        mg_local = conds["moving_glare_local"]
        self.assertGreaterEqual(mg_local["arms"]["pos_unmasked"]["over_10"], 40)
        self.assertEqual(nopulse["moving_glare_local"]["methods"]["pos_unmasked"]["false_accept_rate"], 1.0)
        self.assertEqual(mg_local["subgroups"]["tone"]["coverage_gap"]["pos_frame_mask"]["gap"], 1.0)
        self.assertGreater(nopulse["moving_glare_local"]["methods"]["pos_frame_mask"]["false_accept_rate"], 0.5)
        self.assertLess(mg_local["versus_baseline"]["pos_union_mask"]["delta_mae"], -15.0)
        self.assertGreater(nopulse["moving_glare_local"]["methods"]["pos_union_mask"]["false_accept_rate"], 0.5)
        self.assertEqual(mg_local["arms"]["pos_union_mask_guarded"]["over_10"], 0)
        self.assertEqual(mg_local["subgroups"]["tone"]["coverage_gap"]["pos_union_mask_guarded"]["gap"], 0.0)
        self.assertEqual(nopulse["moving_glare_local"]["methods"]["pos_union_mask_guarded"]["false_accept_rate"], 0.0)

        # 5. Moving sweeping glare: unmasked emits 100% no-pulse FPR and >10 BPM pulse errors;
        # union masking eliminates both cleanly.
        mg_sweep = conds["moving_glare_sweep"]
        self.assertGreater(mg_sweep["arms"]["pos_unmasked"]["over_10"], 10)
        self.assertEqual(nopulse["moving_glare_sweep"]["methods"]["pos_unmasked"]["false_accept_rate"], 1.0)
        self.assertEqual(mg_sweep["arms"]["pos_union_mask_guarded"]["over_10"], 0)
        self.assertEqual(nopulse["moving_glare_sweep"]["methods"]["pos_union_mask_guarded"]["false_accept_rate"], 0.0)

        # 6. Underexposed dim exposure floor: mst_8_10 underexposed_frac > 0.20 triggers telemetry.
        self.assertGreater(tel["underexposed_dim"]["mst_8_10"]["mean_masked_underexposed_frac"], 0.20)
        self.assertIn("underexposed_roi", conds["underexposed_dim"]["arms"]["pos_union_mask_guarded"]["reasons"])
        self.assertLess(
            conds["underexposed_dim"]["arms"]["pos_union_mask_guarded"]["over_10"],
            conds["underexposed_dim"]["arms"]["pos_unmasked"]["over_10"],
        )


if __name__ == "__main__":
    unittest.main()
