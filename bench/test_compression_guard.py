"""Single-threaded pure-stdlib unit, CLI, and Python-vs-JS parity tests for bench.compression_guard."""

from __future__ import annotations

import contextlib
import io
import json
import math
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import unittest

from bench import compression_guard as cg
from bench.__main__ import main as bench_main

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VECTORS_PATH = HERE / "fixtures" / "compression_guard_vectors.json"
JS_MODULE_PATH = ROOT / "webapp" / "public" / "compression_guard.mjs"
SYNTHETIC_WINDOWS = HERE / "fixtures" / "synthetic_windows.jsonl"
SYNTHETIC_GOLDEN = HERE / "fixtures" / "synthetic_report.json"


def _peak_rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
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
        m1 = cg.compute_bppf(width=1280, height=720, fps=30, video_bitrate_bps=6_000_000)
        self.assertEqual(m1["source"], "video_bitrate_bps")
        self.assertAlmostEqual(m1["bppf"], 6_000_000 / (1280 * 720 * 30), places=12)
        self.assertAlmostEqual(m1["kbps_per_mpx_sec"], m1["bppf"] * 1000.0, places=12)
        self.assertAlmostEqual(m1["bits_per_pixel_sec"], m1["bppf"] * 30.0, places=12)

        m2 = cg.compute_bppf(
            width=1280, height=720, fps=30, video_bytes=15_000_000, duration_sec=20.0
        )
        self.assertEqual(m2["source"], "video_bytes_duration")
        self.assertAlmostEqual(m2["bppf"], m1["bppf"], places=12)

        m3 = cg.compute_bppf(
            width=1280, height=720, fps=30, video_bytes=15_000_000, frame_count=600
        )
        self.assertEqual(m3["source"], "video_bytes_frame_count")
        self.assertAlmostEqual(m3["bppf"], m1["bppf"], places=12)

    def test_audio_subtraction_and_fail_closed(self) -> None:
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
            self.assertEqual(res["verdict"], expected_verdict)
            self.assertEqual(res["band"], expected_band)

    def test_fail_closed_invalid_inputs(self) -> None:
        invalid_specs = [
            {"codec": "h264", "width": 0, "height": 480, "fps": 30, "video_bitrate_bps": 6_000_000},
            {"codec": "h264", "width": 640, "height": -1, "fps": 30, "video_bitrate_bps": 6_000_000},
            {"codec": "h264", "width": 640, "height": 480, "fps": float("nan"), "video_bitrate_bps": 6_000_000},
            {"codec": "h264", "width": 640, "height": 480, "fps": 30, "video_bitrate_bps": float("inf")},
            {"codec": "h264", "width": 640, "height": 480, "fps": 30, "video_bitrate_bps": -100},
            {"codec": "h264", "width": 100, "height": 100, "fps": 30, "video_bitrate_bps": 6_000_000},
            {"codec": "mrxr_v1", "mrxr_profile": "C", "color_space": "sRGB", "fps": 30},
        ]
        for spec in invalid_specs:
            res = cg.evaluate_stream(spec)
            self.assertEqual(res["verdict"], "reject")
            self.assertTrue(res["rejections"])


class TestBenchCompressionCheckCLI(unittest.TestCase):
    def call(self, *argv: object) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                bench_main([str(a) for a in argv])
                code = 0
            except SystemExit as stop:
                code = stop.code if isinstance(stop.code, int) else 1
        return code, out.getvalue(), err.getvalue()

    def test_cli_flags_pass_and_strict_reject(self) -> None:
        code, out, _ = self.call(
            "compression-check",
            "--codec", "h264",
            "--width", "1280",
            "--height", "720",
            "--fps", "30",
            "--video-bitrate-bps", "6000000",
        )
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["verdict"], "pass")
        self.assertEqual(data["band"], "safe_robust")
        self.assertAlmostEqual(data["bppf"], 6_000_000 / (1280 * 720 * 30), places=12)

        # Nowara CRF 30 collapse (~0.0090 bppf) fails strict gate with exit status 2
        code, out, _ = self.call(
            "compression-check",
            "--codec", "h264",
            "--width", "658",
            "--height", "492",
            "--fps", "30",
            "--video-bitrate-bps", "87408",
            "--strict",
        )
        self.assertEqual(code, 2)
        rej = json.loads(out)
        self.assertEqual(rej["verdict"], "reject")
        self.assertIn("heavy_compression", rej["rejections"])

        # Markdown rendering of single stream
        code, md, _ = self.call(
            "compression-check",
            "--codec", "prores",
            "--width", "1280",
            "--height", "720",
            "--fps", "30",
            "--video-bitrate-bps", "30000000",
            "--format", "markdown",
        )
        self.assertEqual(code, 0)
        self.assertIn("# MirrXor Bench · 0.015 bppf compression preflight", md)
        self.assertIn("prores", md)

    def test_cli_vector_bundle_json_markdown_and_batch(self) -> None:
        code, out, _ = self.call("compression-check", VECTORS_PATH)
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["mode"], "vectors")
        self.assertEqual(report["summary"]["total"], 30)
        self.assertGreater(report["summary"]["reject"], 0)

        code_strict, _, _ = self.call("compression-check", VECTORS_PATH, "--strict")
        self.assertEqual(code_strict, 2)

        with tempfile.TemporaryDirectory() as folder:
            md_out = Path(folder) / "preflight.md"
            code, stdout, _ = self.call(
                "compression-check", VECTORS_PATH, "--format", "markdown", "--out", md_out
            )
            self.assertEqual((code, stdout), (0, ""))
            text = md_out.read_text(encoding="utf-8")
            self.assertIn("Evaluated 30 vectors:", text)
            self.assertIn("| V01 |", text)
            self.assertIn("| V30 |", text)

            batch_path = Path(folder) / "batch.json"
            batch_path.write_text(
                json.dumps([
                    {"codec": "h264", "width": 640, "height": 480, "fps": 30, "video_bitrate_bps": 2_000_000},
                    {"codec": "mrxr_v1", "mrxr_profile": "A", "color_space": "sRGB", "fps": 30},
                ]),
                encoding="utf-8",
            )
            code, out, _ = self.call("compression-check", batch_path, "--strict")
            self.assertEqual(code, 0)
            batch_report = json.loads(out)
            self.assertEqual(batch_report["mode"], "batch")
            self.assertEqual(batch_report["summary"], {"total": 2, "pass": 2, "warn": 0, "reject": 0})

    def test_cli_rejects_malformed_or_missing_input(self) -> None:
        code, _, err = self.call("compression-check")
        self.assertEqual(code, 2)
        self.assertIn("Provide a JSON spec file", err)

        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "nan.json"
            bad.write_text('{"codec": "h264", "fps": NaN}', encoding="utf-8")
            code, _, _ = self.call("compression-check", bad)
            self.assertEqual(code, 2)

            code, _, _ = self.call("compression-check", Path(folder) / "missing.json")
            self.assertEqual(code, 2)

    def test_legacy_commands_byte_identical_when_compression_check_not_invoked(self) -> None:
        code, out, _ = self.call("validate", SYNTHETIC_WINDOWS)
        self.assertEqual((code, out), (0, "262 records valid\n"))
        code, out, _ = self.call("score", SYNTHETIC_WINDOWS, "--min-group-people", "3")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), json.loads(SYNTHETIC_GOLDEN.read_text(encoding="utf-8")))


class TestCrossLanguageParityWithWebappMjs(unittest.TestCase):
    def _assert_results_equal(self, py_res: dict, js_res: dict, vector_id: str) -> None:
        self.assertEqual(set(py_res.keys()), set(js_res.keys()), f"Key mismatch on {vector_id}")
        for key in py_res:
            pv, jv = py_res[key], js_res[key]
            if isinstance(pv, float) or isinstance(jv, float):
                self.assertIsNotNone(pv, f"{vector_id}.{key} None mismatch")
                self.assertIsNotNone(jv, f"{vector_id}.{key} None mismatch")
                self.assertTrue(
                    math.isclose(float(pv), float(jv), rel_tol=1e-12, abs_tol=1e-12),
                    f"{vector_id}.{key}: py={pv!r} js={jv!r}",
                )
            else:
                self.assertEqual(pv, jv, f"{vector_id}.{key}: py={pv!r} js={jv!r}")

    def test_exact_30_vector_json_parity_python_vs_node(self) -> None:
        env = dict(os.environ)
        env.update(
            {
                "OMP_NUM_THREADS": "1",
                "OPENBLAS_NUM_THREADS": "1",
                "MKL_NUM_THREADS": "1",
                "VECLIB_MAXIMUM_THREADS": "1",
            }
        )
        script = (
            "import fs from 'node:fs';"
            f"import {{ evaluateVector }} from {json.dumps(JS_MODULE_PATH.as_uri())};"
            f"const bundle = JSON.parse(fs.readFileSync({json.dumps(str(VECTORS_PATH))}, 'utf8'));"
            "const out = {};"
            "for (const v of bundle.vectors) out[v.id] = evaluateVector(v);"
            "process.stdout.write(JSON.stringify(out));"
        )
        proc = subprocess.run(
            ["node", "--single-threaded", "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
            env=env,
            check=True,
        )
        js_results = json.loads(proc.stdout)
        with VECTORS_PATH.open("r", encoding="utf-8") as fh:
            bundle = json.load(fh)
        self.assertEqual(len(js_results), 30)
        for vec in bundle["vectors"]:
            vid = vec["id"]
            py_res = cg.evaluate_vector(vec)
            self._assert_results_equal(py_res, js_results[vid], vid)

    def test_peak_rss_under_politeness_budget(self) -> None:
        self.assertLess(_peak_rss_mb(), 200.0)


if __name__ == "__main__":
    unittest.main()
