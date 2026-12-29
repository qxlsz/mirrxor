"""Unit and synthetic-fixture regression tests for experiments/cn-motion."""

from __future__ import annotations

import json
import math
import unittest
from pathlib import Path

from synthetic_bench import (
    BPM_GRID,
    FS,
    N_FRAMES,
    _make_synthetic_frames,
    evaluate_methods_on_clip,
    hann_power_spectrum,
    normalized_spectrum_and_quality,
    pos_trace,
    tnm_unit_normalize_1d,
    transcode_libx264,
)

ROOT = Path(__file__).resolve().parent


class TestSignalPrimitives(unittest.TestCase):
    def test_pos_and_hann_dft_exact_bpm(self) -> None:
        gt_bpm = 76
        f = gt_bpm / 60.0
        rgb = [
            (
                180.0 + 0.3 * math.sin(2.0 * math.pi * f * (i / FS)),
                140.0 + 1.0 * math.sin(2.0 * math.pi * f * (i / FS)),
                115.0 + 0.4 * math.sin(2.0 * math.pi * f * (i / FS)),
            )
            for i in range(N_FRAMES)
        ]
        trace = pos_trace(rgb)
        spec = hann_power_spectrum(trace)
        _, quality, pred_bpm = normalized_spectrum_and_quality(spec)
        self.assertEqual(pred_bpm, gt_bpm)
        self.assertGreater(quality, 0.80)

    def test_tnm_removes_linear_drift_and_unit_normalizes(self) -> None:
        gt_bpm = 66
        f = gt_bpm / 60.0
        raw = [
            50.0 + 30.0 * (i / (N_FRAMES - 1)) + 0.5 * math.sin(2.0 * math.pi * f * (i / FS))
            for i in range(N_FRAMES)
        ]
        normed = tnm_unit_normalize_1d(raw)
        mean_val = sum(normed) / len(normed)
        rms_val = math.sqrt(sum(v * v for v in normed) / len(normed))
        self.assertAlmostEqual(mean_val, 0.0, places=6)
        self.assertAlmostEqual(rms_val, 1.0, places=4)
        _, _, pred_bpm = normalized_spectrum_and_quality(hann_power_spectrum(normed))
        self.assertEqual(pred_bpm, gt_bpm)


class TestSyntheticDecisiveFixtures(unittest.TestCase):
    def test_frozen_static_under_real_libx264_crf28(self) -> None:
        frames, boxes = _make_synthetic_frames("frozen_static", None)
        dec, bitrate = transcode_libx264(frames, 160, 120, 28)
        res = evaluate_methods_on_clip(dec, boxes, 160, 120, bitrate)
        # Multi-ROI + static-GOP guard must abstain on lossy-compressed frozen video
        self.assertIsNone(res["cn_multi_roi_tnm_consensus"]["bpm"])
        self.assertIn("frozen_or_static_gop", res["cn_multi_roi_tnm_consensus"]["reasons"])
        # Documented baseline vulnerability caught by real libx264 CRF 28:
        # MirrXor POS baseline emits 42 BPM due to I-frame/P-frame quantization step leakage
        self.assertEqual(res["mirrxor_pos_baseline"]["bpm"], 42)

    def test_periodic_motion_decoy_rejected_by_consensus(self) -> None:
        frames, boxes = _make_synthetic_frames("periodic_motion_decoy", None)
        dec, bitrate = transcode_libx264(frames, 160, 120, 28)
        res = evaluate_methods_on_clip(dec, boxes, 160, 120, bitrate)
        self.assertIsNone(res["cn_multi_roi_tnm_consensus"]["bpm"])
        self.assertIn("periodic_motion_confound", res["cn_multi_roi_tnm_consensus"]["reasons"])
        # Baseline locks onto the 105 BPM periodic head-bobbing decoy
        self.assertEqual(res["mirrxor_pos_baseline"]["bpm"], 105)

    def test_localized_glare_raw_recovery(self) -> None:
        frames, boxes = _make_synthetic_frames("motion_glare_localized", 84.0)
        res = evaluate_methods_on_clip(frames, boxes, 160, 120, None)
        self.assertEqual(res["cn_multi_roi_tnm_consensus"]["bpm"], 84)
        # Baseline pools forehead + left cheek glare (114 BPM) and fails by 30 BPM
        self.assertEqual(res["mirrxor_pos_baseline"]["bpm"], 114)


class TestArtifactsIntegrity(unittest.TestCase):
    def test_synthetic_results_json_valid(self) -> None:
        path = ROOT / "synthetic_results.json"
        self.assertTrue(path.is_file(), "synthetic_results.json missing")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["benchmark"], "mirrxor_cn_motion_synthetic_decisive_test_v1")
        self.assertEqual(len(data["cases"]), 25)
        summary = data["summary"]
        self.assertEqual(summary["cn_multi_roi_tnm_consensus"]["negative_control_false_accepts"], 0)
        self.assertGreater(summary["mirrxor_pos_baseline"]["negative_control_false_accepts"], 0)
        # Ensure strict JSON without NaN/Inf
        json.dumps(data, allow_nan=False)

    def test_candidates_json_schema_and_links(self) -> None:
        path = ROOT / "candidates.json"
        self.assertTrue(path.is_file(), "candidates.json missing")
        payload = json.loads(path.read_text(encoding="utf-8"))
        rows = payload["candidates"]
        self.assertEqual(payload["count"], len(rows))
        self.assertGreaterEqual(len(rows), 10)
        required = {
            "id",
            "work_name",
            "authors_year",
            "affiliation",
            "paper_url",
            "repo_url",
            "pinned_sha",
            "license_spdx",
            "release_rights_status",
            "distinct_mechanism",
            "closest_mirrxor_baseline",
            "recommendation_tier",
        }
        for row in rows:
            self.assertTrue(required.issubset(set(row.keys())), row.get("id"))
            for k, v in row.items():
                self.assertIsNotNone(v, f"Null field {k} in {row.get('id')}")
            self.assertTrue(row["paper_url"].startswith("https://"), row["id"])
            self.assertTrue(row["repo_url"].startswith("https://github.com/"), row["id"])
            self.assertEqual(len(row["pinned_sha"]), 12, row["id"])
            int(row["pinned_sha"], 16)
            self.assertTrue(len(row["distinct_mechanism"]) > 20, row["id"])


if __name__ == "__main__":
    unittest.main()
