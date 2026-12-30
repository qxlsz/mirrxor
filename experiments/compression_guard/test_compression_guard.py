"""Single-threaded pure-stdlib unit and cross-language parity tests for compression_guard."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import resource
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import compression_guard as cg  # noqa: E402

VECTORS_PATH = HERE / "test_vectors.json"
JS_TEST_PATH = HERE / "test_compression_guard.mjs"


def _peak_rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports ru_maxrss in bytes; Linux reports kilobytes.
    if sys.platform == "darwin":
        return usage / (1024.0 * 1024.0)
    return usage / 1024.0


class TestPreregisteredVectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with VECTORS_PATH.open("r", encoding="utf-8") as fh:
            cls.bundle = json.load(fh)
        cls.vectors = cls.bundle["vectors"]

    def test_vector_count_locked(self) -> None:
        self.assertEqual(len(self.vectors), 30)

    def test_all_preregistered_vectors(self) -> None:
        for vec in self.vectors:
            with self.subTest(vector=vec["id"], desc=vec["description"]):
                res = cg.evaluate_vector(vec)
                exp = vec["expected"]
                self.assertEqual(res["verdict"], exp["verdict"])
                self.assertEqual(res["codec"], exp["codec"])
                if "band" in exp:
                    self.assertEqual(res["band"], exp["band"])
                if "tier" in exp:
                    self.assertEqual(res["tier"], exp["tier"])
                for code in exp["required_warnings"]:
                    self.assertIn(code, res["warnings"])
                for code in exp["required_rejections"]:
                    self.assertIn(code, res["rejections"])
                if exp["verdict"] == "pass":
                    self.assertEqual(res["warnings"], [])
                    self.assertEqual(res["rejections"], [])


class TestBppfFormulasAndBoundaries(unittest.TestCase):
    def test_bppf_video_modes_and_exact_formulas(self) -> None:
        # 1280x720@30 = 27,648,000 px/s; 6,000,000 bps -> 0.217013888...
        m1 = cg.compute_bppf(width=1280, height=720, fps=30, video_bitrate_bps=6_000_000)
        self.assertEqual(m1["source"], "video_bitrate_bps")
        self.assertAlmostEqual(m1["bppf"], 6_000_000 / (1280 * 720 * 30), places=12)
        self.assertAlmostEqual(m1["kbps_per_mpx_sec"], m1["bppf"] * 1000.0, places=12)
        self.assertAlmostEqual(m1["bits_per_pixel_sec"], m1["bppf"] * 30.0, places=12)

        # Video bytes + duration == exact match
        m2 = cg.compute_bppf(
            width=1280, height=720, fps=30, video_bytes=15_000_000, duration_sec=20.0
        )
        self.assertEqual(m2["source"], "video_bytes_duration")
        self.assertAlmostEqual(m2["bppf"], m1["bppf"], places=12)

        # Video bytes + frame_count == exact match (duration cancels)
        m3 = cg.compute_bppf(
            width=1280, height=720, fps=30, video_bytes=15_000_000, frame_count=600
        )
        self.assertEqual(m3["source"], "video_bytes_frame_count")
        self.assertAlmostEqual(m3["bppf"], m1["bppf"], places=12)

    def test_audio_subtraction_and_fail_closed(self) -> None:
        # Total container = 2,000,000 bps, audio = 128,000 bps -> net 1,872,000 bps
        m = cg.compute_bppf(
            width=1280,
            height=720,
            fps=30,
            container_bytes=5_000_000,
            duration_sec=20.0,
            has_audio=True,
            audio_bitrate_bps=128_000,
        )
        self.assertEqual(m["source"], "container_bytes_audio_subtracted")
        self.assertTrue(m["audio_subtracted"])
        self.assertIn("audio_subtracted_estimate", m["warnings"])
        self.assertAlmostEqual(m["bitrate_bps"], 1_872_000.0, places=6)

        # Audio exceeds container total -> fail closed
        bad = cg.compute_bppf(
            width=1280,
            height=720,
            fps=30,
            container_bytes=100_000,
            duration_sec=20.0,
            has_audio=True,
            audio_bitrate_bps=128_000,
        )
        self.assertEqual(bad["source"], "invalid")
        self.assertIn("invalid_audio_subtracted_bitrate", bad["errors"])

    def test_epsilon_boundaries_all_bands(self) -> None:
        # 640x480@30 = 9,216,000 px/s
        px_s = 640 * 480 * 30
        cases = [
            (0.015 - 1e-6, "reject", "hard_reject"),
            (0.015, "warn", "elevated_risk"),
            (0.050 - 1e-6, "warn", "elevated_risk"),
            (0.050, "warn", "marginal"),
            (0.080 - 1e-6, "warn", "marginal"),
            (0.080, "pass", "safe_stationary"),
            (0.150 - 1e-6, "pass", "safe_stationary"),
            (0.150, "pass", "safe_robust"),
        ]
        for target_bppf, expected_verdict, expected_band in cases:
            res = cg.evaluate_stream(
                {
                    "codec": "h264",
                    "width": 640,
                    "height": 480,
                    "fps": 30,
                    "video_bitrate_bps": target_bppf * px_s,
                }
            )
            self.assertEqual(res["verdict"], expected_verdict, f"bppf={target_bppf}")
            self.assertEqual(res["band"], expected_band, f"bppf={target_bppf}")

    def test_invalid_inputs_fail_closed(self) -> None:
        bad_inputs = [
            {"codec": "h264", "width": 0, "height": 480, "fps": 30, "video_bitrate_bps": 6_000_000},
            {"codec": "h264", "width": 640, "height": 480, "fps": math.nan, "video_bitrate_bps": 6_000_000},
            {"codec": "h264", "width": 640, "height": 480, "fps": 30, "video_bitrate_bps": -100},
            {"codec": "h264", "width": True, "height": 480, "fps": 30, "video_bitrate_bps": 6_000_000},
            {"codec": "h264", "width": 100, "height": 100, "fps": 30, "video_bitrate_bps": 6_000_000},
            {"codec": "mrxr_v1", "mrxr_profile": "Z", "color_space": "sRGB", "fps": 30},
            {"codec": "mrxr_v1", "mrxr_profile": "B", "color_space": "sRGB", "fps": 120},
        ]
        for spec in bad_inputs:
            res = cg.evaluate_stream(spec)
            self.assertEqual(res["verdict"], "reject", f"spec={spec}")
            self.assertGreater(len(res["rejections"]), 0)

    def test_codec_alias_normalization(self) -> None:
        self.assertEqual(cg.normalize_codec("video/mp4;codecs=avc1.640028"), "h264")
        self.assertEqual(cg.normalize_codec("video/webm;codecs=vp09.00.10.08"), "vp9")
        self.assertEqual(cg.normalize_codec("video/mp4;codecs=hvc1.1.6.L93.B0"), "h265")
        self.assertEqual(cg.normalize_codec("video/webm;codecs=av01.0.04M.08"), "av1")
        self.assertEqual(cg.normalize_codec("apcs"), "prores")
        self.assertEqual(cg.normalize_codec("application/vnd.mirrxor.roi+deflate"), "mrxr_v1")
        self.assertEqual(cg.normalize_codec("theora"), "unknown")


class TestCaptureHelpersAndValidators(unittest.TestCase):
    def test_select_mediarecorder_config_preference(self) -> None:
        sel = cg.select_mediarecorder_config(
            1280,
            720,
            30,
            is_type_supported=lambda m: m == "video/webm;codecs=vp9",
        )
        self.assertEqual(sel["options"]["mimeType"], "video/webm;codecs=vp9")
        self.assertEqual(sel["options"]["videoBitsPerSecond"], 6_000_000)
        self.assertFalse(sel["audio"])
        self.assertGreaterEqual(sel["target_bppf"], 0.21)

        # Recommended config passes validator cleanly
        v = cg.validate_mediarecorder_config(
            {
                "width": 1280,
                "height": 720,
                "fps": 30,
                "mime_type": sel["options"]["mimeType"],
                "requested_video_bps": sel["options"]["videoBitsPerSecond"],
                "actual_video_bps": sel["options"]["videoBitsPerSecond"],
                "audio_enabled": False,
            }
        )
        self.assertEqual(v["verdict"], "pass")

    def test_recommended_avassetwriter_settings_pass(self) -> None:
        for tier in ("prores", "h264", "hevc"):
            for all_intra in (False, True):
                settings = cg.recommended_avassetwriter_settings(
                    tier=tier, width=1280, height=720, fps=30, all_intra=all_intra
                )
                res = cg.validate_avassetwriter_config(settings)
                self.assertEqual(res["verdict"], "pass", f"tier={tier} all_intra={all_intra}")

    def test_avassetwriter_all_intra_low_bitrate_warns(self) -> None:
        res = cg.validate_avassetwriter_config(
            {
                "AVVideoCodecKey": "h264",
                "AVVideoWidthKey": 1280,
                "AVVideoHeightKey": 720,
                "fps": 30,
                "AVVideoCompressionPropertiesKey": {
                    "AVVideoAllowFrameReorderingKey": False,
                    "AVVideoMaxKeyFrameIntervalKey": 1,
                    "AVVideoAverageBitRateKey": 8_000_000,
                },
            }
        )
        self.assertEqual(res["verdict"], "warn")
        self.assertIn("all_intra_bitrate_below_recommended", res["warnings"])


class TestAdditionalGuardRules(unittest.TestCase):
    def test_audio_inflated_below_hard_floor_still_rejects(self) -> None:
        res = cg.evaluate_stream(
            {
                "codec": "h264",
                "width": 1280,
                "height": 720,
                "fps": 30,
                "container_bytes": 400_000,
                "duration_sec": 20.0,
                "has_audio": True,
            }
        )
        self.assertEqual(res["verdict"], "reject")
        self.assertIn("heavy_compression", res["rejections"])
        self.assertIn("audio_inflated_bitrate_proxy", res["warnings"])

    def test_rate_control_gop_and_strict_capture(self) -> None:
        webrtc_low = cg.evaluate_stream(
            {
                "codec": "h264",
                "width": 1280,
                "height": 720,
                "fps": 30,
                "video_bitrate_bps": 500_000,
                "rate_control": "webrtc_cbr",
            }
        )
        self.assertEqual(webrtc_low["verdict"], "reject")
        self.assertIn("webrtc_cbr_unsafe", webrtc_low["rejections"])

        cbr_mid = cg.evaluate_stream(
            {
                "codec": "h264",
                "width": 1280,
                "height": 720,
                "fps": 30,
                "video_bitrate_bps": 2_500_000,
                "rate_control": "cbr",
                "gop_size": 60,
            }
        )
        self.assertEqual(cbr_mid["verdict"], "warn")
        self.assertIn("cbr_rate_control_risk", cbr_mid["warnings"])
        self.assertIn("long_gop_interval", cbr_mid["warnings"])

        strict_bf = cg.evaluate_stream(
            {
                "codec": "h264",
                "width": 1280,
                "height": 720,
                "fps": 30,
                "video_bitrate_bps": 6_000_000,
                "b_frames": 2,
                "strict_capture": True,
            }
        )
        self.assertEqual(strict_bf["verdict"], "reject")
        self.assertIn("b_frames_enabled", strict_bf["rejections"])

    def test_av1_tier_and_mrxr_profile_b(self) -> None:
        av1_mid = cg.evaluate_stream(
            {
                "codec": "av01.0.04M.08",
                "width": 1280,
                "height": 720,
                "fps": 30,
                "video_bitrate_bps": 2_500_000,
            }
        )
        # 0.0904 bppf < AV1 safe_stationary 0.100 -> marginal warn
        self.assertEqual(av1_mid["verdict"], "warn")
        self.assertEqual(av1_mid["band"], "marginal")
        self.assertIn("av1_evidence_gap_note", av1_mid["info"])

        mrxr_b = cg.evaluate_stream(
            {
                "codec": "mrxr_v1",
                "mrxr_profile": 2,
                "color_space": "sRGB",
                "fps": 30,
                "frame_count": 1800,
                "video_bytes": 3_145_728,
            }
        )
        self.assertEqual(mrxr_b["verdict"], "pass")
        self.assertEqual(mrxr_b["band"], "lossless")
        self.assertAlmostEqual(mrxr_b["bppf"], (3_145_728 * 8.0) / (1920 * 1800), places=12)

    def test_avassetwriter_explicit_reordering_and_missing_bitrate(self) -> None:
        res = cg.validate_avassetwriter_config(
            {
                "AVVideoCodecKey": "h264",
                "AVVideoWidthKey": 1280,
                "AVVideoHeightKey": 720,
                "fps": 30,
                "cfr_locked": False,
                "AVVideoCompressionPropertiesKey": {
                    "AVVideoAllowFrameReorderingKey": True,
                },
            }
        )
        self.assertEqual(res["verdict"], "reject")
        self.assertIn("b_frames_reordering_enabled", res["rejections"])
        self.assertIn("average_bitrate_unspecified", res["rejections"])
        self.assertIn("vfr_capture_unlocked", res["warnings"])
        self.assertIn("max_keyframe_interval_unspecified", res["warnings"])


class TestCrossLanguageParityAndMemory(unittest.TestCase):
    def test_python_and_js_exact_parity_across_all_vectors(self) -> None:
        with VECTORS_PATH.open("r", encoding="utf-8") as fh:
            bundle = json.load(fh)
        py_results = {vec["id"]: cg.evaluate_vector(vec) for vec in bundle["vectors"]}

        env = os.environ.copy()
        env.setdefault("OMP_NUM_THREADS", "1")
        env.setdefault("OPENBLAS_NUM_THREADS", "1")
        env.setdefault("MKL_NUM_THREADS", "1")
        env.setdefault("VECLIB_MAXIMUM_THREADS", "1")
        proc = subprocess.run(
            ["node", str(JS_TEST_PATH), "--dump-vectors"],
            capture_output=True,
            text=True,
            check=True,
            env=env,
        )
        js_results = json.loads(proc.stdout)

        self.assertEqual(set(py_results.keys()), set(js_results.keys()))
        for vid in sorted(py_results.keys()):
            py_obj = py_results[vid]
            js_obj = js_results[vid]
            self.assertEqual(set(py_obj.keys()), set(js_obj.keys()), f"{vid} key mismatch")
            for key in py_obj:
                pv, jv = py_obj[key], js_obj[key]
                if isinstance(pv, float) or isinstance(jv, float):
                    self.assertIsNotNone(pv, f"{vid}.{key}")
                    self.assertIsNotNone(jv, f"{vid}.{key}")
                    self.assertAlmostEqual(float(pv), float(jv), places=12, msg=f"{vid}.{key}")
                else:
                    self.assertEqual(pv, jv, f"{vid}.{key} mismatch: py={pv!r} js={jv!r}")

    def test_peak_rss_under_100mb(self) -> None:
        rss_mb = _peak_rss_mb()
        self.assertLess(rss_mb, 100.0, f"Peak RSS {rss_mb:.2f} MB exceeded 100 MB budget")


if __name__ == "__main__":
    unittest.main(verbosity=2)
