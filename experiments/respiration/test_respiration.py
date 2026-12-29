"""Unit tests for the MirrXor shoulder/upper-chest speech respiration assessment."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

try:
    from experiments.respiration import estimator, synthetic_eval
except ImportError:
    import estimator  # type: ignore[no-redef]
    import synthetic_eval  # type: ignore[no-redef]

BASE_DIR = Path(__file__).resolve().parent


class BenchmarkRegistryTests(unittest.TestCase):
    def test_benchmarks_json_schema_and_direct_links(self) -> None:
        data = json.loads((BASE_DIR / "benchmarks.json").read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], "mirrxor-respiration-benchmarks/1")
        self.assertEqual(data["summary"]["open_permissive_video_belt_speech_count"], 0)
        self.assertGreaterEqual(len(data["datasets"]), 8)
        self.assertGreaterEqual(len(data["mac_belt_hardware"]), 3)
        self.assertGreaterEqual(len(data["primary_literature"]), 6)

        ids = set()
        for entry in data["datasets"]:
            self.assertNotIn(entry["id"], ids)
            ids.add(entry["id"])
            self.assertTrue(entry["primary_urls"])
            for url in entry["primary_urls"]:
                self.assertTrue(url.startswith("https://"), f"Non-HTTPS URL: {url}")
            for req in ("belt_reference", "speech_coverage", "access_and_terms", "commercial_weight_rights"):
                self.assertTrue(entry[req], f"Missing {req} in {entry['id']}")

        # Verify key catches are explicitly recorded
        mpsc = next(d for d in data["datasets"] if d["id"] == "mpsc_rr")
        self.assertIn("zero belt", mpsc["belt_reference"].lower())
        vernier = next(h for h in data["mac_belt_hardware"] if h["id"] == "vernier_gdx_rb")
        self.assertIn("educational", vernier["terms_and_compliance"].lower())


class SyntheticRespirationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.report = synthetic_eval.run_benchmark(seed=20261229, trials_per_condition=12)

    def test_pinned_results_match_recomputed_benchmark(self) -> None:
        pinned_path = BASE_DIR / "synthetic_results.json"
        self.assertTrue(pinned_path.exists(), "synthetic_results.json must be generated and committed")
        pinned = json.loads(pinned_path.read_text(encoding="utf-8"))
        self.assertEqual(pinned, self.report)
        self.assertTrue(pinned["synthetic_only"])

    def test_null_and_heavy_motion_fixtures_abstain_completely(self) -> None:
        null_cond = self.report["conditions"]["null_rejection"]
        for method in ("vertical_profile_fft", "compensated_onset_hybrid"):
            self.assertEqual(null_cond["methods"][method]["accepted"], 0)
            self.assertEqual(null_cond["methods"][method]["coverage"], 0.0)
            self.assertIsNone(null_cond["methods"][method]["mae_bpm"])

        heavy = self.report["conditions"]["speech_heavy_motion"]
        for method in ("vertical_profile_fft", "compensated_onset_hybrid"):
            self.assertEqual(heavy["methods"][method]["accepted"], 0)
            self.assertIn("excessive_motion", heavy["methods"][method]["abstention_reasons"])

    def test_quiet_rest_high_accuracy_and_beats_controls(self) -> None:
        quiet = self.report["conditions"]["quiet_rest"]
        for method in ("vertical_profile_fft", "compensated_onset_hybrid"):
            m = quiet["methods"][method]
            self.assertEqual(m["coverage"], 1.0)
            self.assertLess(m["mae_bpm"], 0.5)
            self.assertLess(m["mae_bpm"], quiet["constant_control_mae_bpm"])
            self.assertLess(m["mae_bpm"], m["shuffled_reference_mae_bpm"])

    def test_speech_asymmetry_and_rigid_sway_favor_speech_aware_estimator(self) -> None:
        clean = self.report["conditions"]["speech_clean"]
        fft_clean = clean["methods"]["vertical_profile_fft"]
        hyb_clean = clean["methods"]["compensated_onset_hybrid"]
        self.assertLess(hyb_clean["mae_bpm"], fft_clean["mae_bpm"])
        self.assertLess(hyb_clean["mae_bpm"], clean["constant_control_mae_bpm"])
        self.assertLess(hyb_clean["mae_bpm"], hyb_clean["shuffled_reference_mae_bpm"])

        sway = self.report["conditions"]["speech_rigid_sway"]
        fft_sway = sway["methods"]["vertical_profile_fft"]
        hyb_sway = sway["methods"]["compensated_onset_hybrid"]
        # Uncompensated FFT locks onto common-mode torso/head sway
        self.assertGreater(fft_sway["mae_bpm"], 5.0)
        # Compensated onset hybrid recovers speech breathing cleanly
        self.assertLess(hyb_sway["mae_bpm"], 1.0)
        self.assertLess(hyb_sway["mae_bpm"], sway["constant_control_mae_bpm"])
        self.assertLess(hyb_sway["mae_bpm"], hyb_sway["shuffled_reference_mae_bpm"])

    def test_mild_gestures_and_quantization_limitations(self) -> None:
        mild = self.report["conditions"]["speech_gestures_mild"]
        fft_mild = mild["methods"]["vertical_profile_fft"]
        hyb_mild = mild["methods"]["compensated_onset_hybrid"]
        self.assertLess(hyb_mild["mae_bpm"], fft_mild["mae_bpm"])
        self.assertLess(hyb_mild["mae_bpm"], mild["constant_control_mae_bpm"])

        # Coarse quantization degrades onset accuracy (documented limitation)
        quant = self.report["conditions"]["speech_quantized_codec"]
        hyb_quant = quant["methods"]["compensated_onset_hybrid"]
        self.assertGreater(hyb_quant["mae_bpm"], 1.5)

    def test_short_inputs_and_nonmonotonic_timestamps_rejected(self) -> None:
        tiny_patch = [[[100.0] * 4 for _ in range(16)] for _ in range(40)]
        bad_ts = [i * 0.1 for i in range(40)]
        bad_ts[20] = bad_ts[19]  # nonmonotonic
        res = estimator.estimate_compensated_onset_hybrid(bad_ts, tiny_patch, tiny_patch)
        self.assertIsNone(res["bpm"])
        self.assertIn("nonmonotonic_timestamps", res["reasons"])
        self.assertIn("short_window", res["reasons"])


if __name__ == "__main__":
    unittest.main()
