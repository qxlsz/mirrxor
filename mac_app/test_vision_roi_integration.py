"""Offline integration, C-ABI parity, and fail-closed safety tests for opt-in Apple Vision ROI.

Verifies:
- V1: Compiled Camera.swift + CameraISPGuard.swift + VisionFaceROI.swift C-ABI parity (<= 1e-6)
- V2: MIRRXOR_VISION_ROI defaults strictly OFF (zero behavior change on default capture path)
- V3: Opt-in MIRRXOR_VISION_ROI=1 multi-face handoff into PrimaryFaceLock + coordinate-free
      jaw-aperture & background-strip RGB telemetry in capture frame metadata
- V4: Fail-closed handling of empty/invalid/NaN landmarks, excessive pose, malformed payloads,
      and provider exceptions; strict Early / calibration isolation
- V5: Pure-stdlib vision_roi_bridge.py AST purity, portability.py 0 errors/0 warnings, and
      Build.command / Build-Public-DMG.command wiring
"""
from __future__ import annotations

import ast
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from . import portability
from .face_lock import LockConfig, LockState, PrimaryFaceLock
from .vision_roi_bridge import (
    LiveVisionROIProvider,
    SwiftVisionROIBridge,
    VISION_ROI_ENV_FLAG,
    compute_frame_output_py,
    is_vision_roi_enabled,
    make_vision_error_output,
    run_sequence_py,
    to_flicker_background_boxes,
    to_jaw_veto_sample,
    to_primary_face_lock_detections,
    vision_roi_telemetry_payload,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
MAC_APP = REPO_ROOT / "mac_app"
BRIDGE_PATH = MAC_APP / "vision_roi_bridge.py"
VISION_SWIFT_PATH = MAC_APP / "VisionFaceROI.swift"
CAMERA_SWIFT_PATH = MAC_APP / "Camera.swift"
ISP_SWIFT_PATH = MAC_APP / "CameraISPGuard.swift"

try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import cv2  # noqa: F401
    import numpy as np
    from . import capture
    HAS_CV_DEPS = True
except ImportError:
    HAS_CV_DEPS = False

try:
    from PySide6.QtWidgets import QApplication
    from . import app as app_mod, profile_ui
    from .app import Dashboard
    from .test_app import _SyntheticProcess
    from .test_loop import Pipe
    HAS_GUI_DEPS = HAS_CV_DEPS
except ImportError:
    HAS_GUI_DEPS = False


def make_synthetic_face(
    *,
    image_width: int = 640,
    image_height: int = 480,
    cx: float = 320.0,
    cy: float = 240.0,
    iod_px: float = 80.0,
    roll_deg: float = 0.0,
    yaw_deg: float | None = 0.0,
    pitch_deg: float | None = 0.0,
    mouth_height_iod: float = 0.08,
    mouth_width_iod: float = 0.62,
    brow_offset_iod: float = -0.26,
    top_head_iod: float = -1.04,
    confidence: float = 0.97,
    capture_quality: float | None = 0.88,
) -> dict:
    """Build a deterministic synthetic Apple Vision 76-point observation (no camera needed)."""
    rad = -roll_deg * math.pi / 180.0
    ux_x, ux_y = math.cos(rad), math.sin(rad)
    uy_x, uy_y = -ux_y, ux_x

    def to_img(s: float, t: float) -> tuple[float, float]:
        return (
            cx + (s * iod_px) * ux_x + (t * iod_px) * uy_x,
            cy + (s * iod_px) * ux_y + (t * iod_px) * uy_y,
        )

    left_eye = [
        to_img(-0.64, 0.00), to_img(-0.56, -0.07), to_img(-0.44, -0.07),
        to_img(-0.36, 0.00), to_img(-0.44, 0.07), to_img(-0.56, 0.07),
    ]
    right_eye = [
        to_img(0.36, 0.00), to_img(0.44, -0.07), to_img(0.56, -0.07),
        to_img(0.64, 0.00), to_img(0.56, 0.07), to_img(0.44, 0.07),
    ]
    left_pupil = [to_img(-0.50, 0.00)]
    right_pupil = [to_img(0.50, 0.00)]
    left_brow = [
        to_img(-0.72, brow_offset_iod + 0.04),
        to_img(-0.56, brow_offset_iod),
        to_img(-0.38, brow_offset_iod + 0.02),
        to_img(-0.24, brow_offset_iod + 0.05),
    ]
    right_brow = [
        to_img(0.24, brow_offset_iod + 0.05),
        to_img(0.38, brow_offset_iod + 0.02),
        to_img(0.56, brow_offset_iod),
        to_img(0.72, brow_offset_iod + 0.04),
    ]
    nose_crest = [to_img(0.00, -0.04), to_img(0.00, 0.22), to_img(0.00, 0.48), to_img(0.00, 0.62)]
    nose = [to_img(-0.17, 0.56), to_img(-0.10, 0.65), to_img(0.00, 0.68), to_img(0.10, 0.65), to_img(0.17, 0.56)]

    half_mw = 0.5 * mouth_width_iod
    mc_t = 0.96
    half_ih = 0.5 * mouth_height_iod
    half_oh = half_ih + 0.06
    outer_lips = [
        to_img(-half_mw, mc_t), to_img(-0.20, mc_t - half_oh), to_img(0.00, mc_t - half_oh),
        to_img(0.20, mc_t - half_oh), to_img(half_mw, mc_t), to_img(0.20, mc_t + half_oh),
        to_img(0.00, mc_t + half_oh), to_img(-0.20, mc_t + half_oh),
    ]
    inner_lips = [
        to_img(-half_mw * 0.80, mc_t), to_img(0.00, mc_t - half_ih),
        to_img(half_mw * 0.80, mc_t), to_img(0.00, mc_t + half_ih),
    ]
    contour = [
        to_img(-0.98, -0.05), to_img(-0.96, 0.25), to_img(-0.92, 0.55), to_img(-0.80, 0.90),
        to_img(-0.48, 1.24), to_img(0.00, 1.44), to_img(0.48, 1.24), to_img(0.80, 0.90),
        to_img(0.92, 0.55), to_img(0.96, 0.25), to_img(0.98, -0.05),
    ]

    box_samples = contour + [
        to_img(-0.98, top_head_iod), to_img(0.00, top_head_iod), to_img(0.98, top_head_iod), to_img(0.00, 1.48)
    ]
    min_x = min(p[0] for p in box_samples)
    max_x = max(p[0] for p in box_samples)
    min_y = min(p[1] for p in box_samples)
    max_y = max(p[1] for p in box_samples)

    w, h = float(image_width), float(image_height)
    vbox = {
        "x": min_x / w,
        "y": 1.0 - (max_y / h),
        "width": (max_x - min_x) / w,
        "height": (max_y - min_y) / h,
    }

    def to_rel(pts: list[tuple[float, float]]) -> list[dict[str, float]]:
        out: list[dict[str, float]] = []
        for px, py in pts:
            nx = px / w
            ny_bl = 1.0 - (py / h)
            out.append({"x": (nx - vbox["x"]) / vbox["width"], "y": (ny_bl - vbox["y"]) / vbox["height"]})
        return out

    obs: dict = {
        "bounding_box": vbox,
        "confidence": confidence,
        "roll_deg": roll_deg,
        "landmarks": {
            "left_eye": to_rel(left_eye),
            "right_eye": to_rel(right_eye),
            "left_pupil": to_rel(left_pupil),
            "right_pupil": to_rel(right_pupil),
            "left_eyebrow": to_rel(left_brow),
            "right_eyebrow": to_rel(right_brow),
            "nose": to_rel(nose),
            "nose_crest": to_rel(nose_crest),
            "outer_lips": to_rel(outer_lips),
            "inner_lips": to_rel(inner_lips),
            "face_contour": to_rel(contour),
        },
    }
    if yaw_deg is not None:
        obs["yaw_deg"] = yaw_deg
    if pitch_deg is not None:
        obs["pitch_deg"] = pitch_deg
    if capture_quality is not None:
        obs["capture_quality"] = capture_quality
    return obs


def _assert_nested_close(test: unittest.TestCase, actual, expected, tol: float = 1e-6, path: str = "$"):
    if isinstance(expected, bool) or expected is None or isinstance(expected, str):
        test.assertEqual(actual, expected, f"Mismatch at {path}")
        return
    if isinstance(expected, (int, float)):
        test.assertIsInstance(actual, (int, float), f"Type mismatch at {path}: {type(actual)}")
        test.assertFalse(isinstance(actual, bool), f"Bool mismatch at {path}")
        test.assertLessEqual(abs(float(actual) - float(expected)), tol, f"Float diff at {path}: {actual} vs {expected}")
        return
    if isinstance(expected, dict):
        test.assertIsInstance(actual, dict, f"Dict expected at {path}")
        test.assertEqual(set(actual.keys()), set(expected.keys()), f"Keys mismatch at {path}")
        for k in expected:
            _assert_nested_close(test, actual[k], expected[k], tol=tol, path=f"{path}.{k}")
        return
    if isinstance(expected, list):
        test.assertIsInstance(actual, list, f"List expected at {path}")
        test.assertEqual(len(actual), len(expected), f"Length mismatch at {path}")
        for i, (a, e) in enumerate(zip(actual, expected)):
            _assert_nested_close(test, a, e, tol=tol, path=f"{path}[{i}]")
        return
    test.assertEqual(actual, expected, f"Mismatch at {path}")


class PurityFlagAndPackagingTests(unittest.TestCase):
    def test_vision_roi_bridge_imports_pure_stdlib_only(self):
        tree = ast.parse(BRIDGE_PATH.read_text(encoding="utf-8"))
        allowed = {"__future__", "ctypes", "functools", "json", "math", "os", "pathlib", "typing"}
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertTrue(
            imported.issubset(allowed),
            f"Unexpected imports in vision_roi_bridge.py: {sorted(imported - allowed)}",
        )

    def test_vision_flag_defaults_strictly_off(self):
        self.assertFalse(is_vision_roi_enabled({}))
        for off_val in ("", "0", "false", "FALSE", "no", "off", "2", "  0  "):
            self.assertFalse(is_vision_roi_enabled({VISION_ROI_ENV_FLAG: off_val}), off_val)
        for on_val in ("1", "true", "TRUE", "yes", "on", " 1 "):
            self.assertTrue(is_vision_roi_enabled({VISION_ROI_ENV_FLAG: on_val}), on_val)

    def test_swift_file_contains_expected_exports_and_no_forbidden_apis(self):
        text = VISION_SWIFT_PATH.read_text(encoding="utf-8")
        for symbol in (
            '@_cdecl("vision_roi_abi_version")',
            '@_cdecl("vision_roi_evaluate_frame_json")',
            '@_cdecl("vision_roi_run_sequence_json")',
            '@_cdecl("vision_roi_process_bgra")',
            '@_cdecl("vision_roi_reset")',
            "VNDetectFaceLandmarksRequestRevision3",
            "constellation76Points",
            "VNTrackObjectRequestRevision2",
        ):
            self.assertIn(symbol, text)
        for forbidden in (
            "AVCaptureSession",
            "AVCaptureDevice",
            "AVCaptureMovieFileOutput",
            ".audio",
            "/Users/",
            "/Volumes/",
        ):
            self.assertNotIn(forbidden, text)

    def test_portability_and_build_scripts_wire_vision_roi_cleanly(self):
        self.assertIn("mac_app/vision_roi_bridge.py", portability.SOURCE_FILES_TO_SCAN)
        self.assertIn("mac_app/VisionFaceROI.swift", portability.SOURCE_FILES_TO_SCAN)
        rep = portability.check_source(REPO_ROOT)
        self.assertTrue(rep.ok, rep.findings)
        self.assertEqual(rep.warnings, [], rep.warnings)

        build_text = (MAC_APP / "Build.command").read_text(encoding="utf-8")
        self.assertIn("mac_app.test_vision_roi_integration", build_text)
        self.assertIn(
            "mac_app/Camera.swift mac_app/CameraISPGuard.swift mac_app/VisionFaceROI.swift",
            build_text,
        )
        dmg_text = (MAC_APP / "Build-Public-DMG.command").read_text(encoding="utf-8")
        self.assertIn(
            "mac_app/Camera.swift mac_app/CameraISPGuard.swift mac_app/VisionFaceROI.swift",
            dmg_text,
        )

    def test_telemetry_payload_is_coordinate_free_and_fails_closed(self):
        # Malformed / non-dict / NaN inputs fail closed with finite JSON.
        for bad in (None, "bad", {}, {"valid": True, "candidates": [], "kinematics": None}):
            tel = vision_roi_telemetry_payload(bad)
            self.assertFalse(tel["valid"])
            self.assertIsNone(tel["jaw_kinematics"])
            self.assertEqual(tel["background_strips"]["valid_count"], 0)
            encoded = json.dumps(tel, allow_nan=False)
            self.assertNotIn("vertices", encoded)
            self.assertNotIn("primary_face_box", encoded)

        # NaN kinematics inside a claimed-valid output forces fail-closed valid=False.
        obs = make_synthetic_face(mouth_height_iod=0.14)
        out = compute_frame_output_py(
            timestamp=1.0, image_width=640, image_height=480, observations=[obs]
        )
        self.assertTrue(out["valid"])
        out_nan = json.loads(json.dumps(out))
        out_nan["kinematics"]["jaw_aperture"] = float("nan")
        tel_nan = vision_roi_telemetry_payload(out_nan)
        self.assertFalse(tel_nan["valid"])
        self.assertEqual(tel_nan["status"], "invalid_landmarks")
        self.assertIsNone(tel_nan["jaw_kinematics"])
        self.assertEqual(tel_nan["background_strips"]["valid_count"], 0)
        json.dumps(tel_nan, allow_nan=False)

        # Valid output carries scalar kinematics + background RGB metrics and ZERO raw box/landmark coordinates.
        tel_ok = vision_roi_telemetry_payload(
            out,
            left_bg_rgb=(110.5, 120.25, 130.0),
            right_bg_rgb=(90.0, 95.5, 100.25),
        )
        self.assertTrue(tel_ok["valid"])
        self.assertEqual(tel_ok["candidate_count"], 1)
        self.assertGreater(tel_ok["jaw_kinematics"]["jaw_aperture"], 0.1)
        self.assertEqual(tel_ok["background_strips"]["valid_count"], 2)
        self.assertEqual(tel_ok["background_strips"]["left_mean_rgb"], [110.5, 120.25, 130.0])
        self.assertEqual(tel_ok["background_strips"]["right_mean_rgb"], [90.0, 95.5, 100.25])
        dumped = json.dumps(tel_ok, allow_nan=False)
        for forbidden_key in ("vertices", "primary_face_box", "candidates", "row_start_px", "bounding_box"):
            self.assertNotIn(f'"{forbidden_key}"', dumped)

        # Missing dylib fails closed cleanly in LiveVisionROIProvider.
        missing = LiveVisionROIProvider(Path("/nonexistent/Camera.dylib"))
        err_out = missing.process_bgra(bytes(16 * 16 * 4), 16, 16, 64, 1.0)
        self.assertFalse(err_out["valid"])
        self.assertEqual(err_out["status"], "vision_unavailable")
        missing.reset()


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "requires macOS + swiftc")
class CompiledSwiftVisionBridgeParityTests(unittest.TestCase):
    bridge: SwiftVisionROIBridge
    tmp_dir: tempfile.TemporaryDirectory

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp_dir = tempfile.TemporaryDirectory(prefix="mirrxor_vision_int_")
        cls.addClassCleanup(cls.tmp_dir.cleanup)
        root = Path(cls.tmp_dir.name)
        dylib = root / "Camera.dylib"
        mod_cache = os.environ.get("SWIFT_MODULE_CACHE_PATH") or str(root / "swift-mod")
        Path(mod_cache).mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "swiftc",
                "-j", "1", "-num-threads", "1",
                "-O", "-warnings-as-errors",
                "-emit-library",
                "-target", "arm64-apple-macos15.0",
                "-module-cache-path", mod_cache,
                "-Xlinker", "-install_name", "-Xlinker", "@rpath/Camera.dylib",
                "-o", str(dylib),
                str(CAMERA_SWIFT_PATH),
                str(ISP_SWIFT_PATH),
                str(VISION_SWIFT_PATH),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        cls.bridge = SwiftVisionROIBridge(dylib)

    def test_abi_version_and_single_frame_parity_with_multiface_and_jaw_open(self):
        self.assertEqual(self.bridge.abi_version(), 1)
        self.bridge.reset()

        primary = make_synthetic_face(cx=320.0, cy=240.0, iod_px=80.0, mouth_height_iod=0.22, roll_deg=6.0)
        passerby = make_synthetic_face(cx=90.0, cy=250.0, iod_px=28.0, confidence=0.88)
        req = {
            "timestamp": 2.5,
            "image_width": 640,
            "image_height": 480,
            "mode": "keyframe",
            "tracking_confidence": 0.97,
            "sequence_reset": False,
            "observations": [passerby, primary],
        }
        swift_out = self.bridge.evaluate_frame(req)
        py_out = compute_frame_output_py(
            timestamp=2.5,
            image_width=640,
            image_height=480,
            observations=[passerby, primary],
            mode="keyframe",
            tracking_confidence=0.97,
            sequence_reset=False,
        )
        _assert_nested_close(self, swift_out, py_out, tol=1e-6)
        self.assertTrue(swift_out["valid"])
        self.assertEqual(len(swift_out["candidates"]), 2)
        self.assertGreater(swift_out["candidates"][0]["area_px"], swift_out["candidates"][1]["area_px"])
        self.assertIsNotNone(to_jaw_veto_sample(swift_out))
        self.assertEqual(len(to_flicker_background_boxes(swift_out)), 2)
        self.assertEqual(len(to_primary_face_lock_detections(swift_out)), 2)

    def test_multi_frame_sequence_parity_across_keyframes_tracking_and_gap_reset(self):
        f0 = make_synthetic_face(cx=320.0, cy=240.0, iod_px=80.0, mouth_height_iod=0.06)
        f1 = make_synthetic_face(cx=324.0, cy=240.0, iod_px=80.0, mouth_height_iod=0.18)
        steps = [
            {"timestamp": 0.00, "image_width": 640, "image_height": 480, "keyframe_observations": [f0]},
            {
                "timestamp": 0.04, "image_width": 640, "image_height": 480,
                "tracked_observation": {"bounding_box": f0["bounding_box"], "confidence": 0.92},
            },
            {
                "timestamp": 0.08, "image_width": 640, "image_height": 480,
                "tracked_observation": {"bounding_box": f0["bounding_box"], "confidence": 0.20},  # low conf -> keyframe
                "keyframe_observations": [f1],
            },
            {
                "timestamp": 0.90, "image_width": 640, "image_height": 480,  # > 0.55 s gap -> sequence reset
                "keyframe_observations": [f1],
            },
        ]
        req = {"steps": steps}
        swift_resp = self.bridge.run_sequence(req)
        py_resp = run_sequence_py(req)
        _assert_nested_close(self, swift_resp, py_resp, tol=1e-6)
        self.assertEqual(swift_resp["keyframe_count"], 3)
        self.assertEqual(swift_resp["tracked_frame_count"], 1)
        self.assertGreaterEqual(swift_resp["sequence_reset_count"], 3)

    def test_empty_and_nan_landmarks_fail_closed_in_swift_and_python(self):
        empty_lm = make_synthetic_face()
        empty_lm["landmarks"] = None
        nan_lm = make_synthetic_face()
        for region in ("left_eye", "left_pupil"):
            for pt in nan_lm["landmarks"][region]:
                pt["x"] = float("nan")
                pt["y"] = float("nan")

        for label, obs, expected_status in (
            ("missing_landmarks", empty_lm, "insufficient_landmarks"),
            ("nan_landmarks", nan_lm, "insufficient_landmarks"),
        ):
            with self.subTest(label):
                req = {
                    "timestamp": 1.0,
                    "image_width": 640,
                    "image_height": 480,
                    "observations": [obs],
                }
                swift_out = self.bridge.evaluate_frame(req)
                py_out = compute_frame_output_py(
                    timestamp=1.0, image_width=640, image_height=480, observations=[obs]
                )
                _assert_nested_close(self, swift_out, py_out, tol=1e-6)
                self.assertFalse(swift_out["valid"])
                self.assertEqual(swift_out["status"], expected_status)
                self.assertIsNone(swift_out.get("kinematics"))

    def test_live_bgra_c_abi_rejects_bad_args_and_handles_blank_frame_offline(self):
        with self.assertRaises(ValueError):
            self.bridge.process_bgra(b"", 0, 0, 0, 1.0)
        with self.assertRaises(ValueError):
            self.bridge.process_bgra(bytes(64 * 64 * 4), 64, 64, 64 * 4, float("nan"))

        # Uniform grey BGRA frame has zero faces; exercises real Vision C-ABI without opening any camera.
        blank_bgra = bytes([128, 128, 128, 255] * (64 * 64))
        out = self.bridge.process_bgra(blank_bgra, 64, 64, 64 * 4, 1.0)
        self.assertEqual(out["image_width"], 64)
        self.assertEqual(out["image_height"], 64)
        self.assertFalse(out["valid"])
        self.assertEqual(out["status"], "no_face")
        self.bridge.reset()


if HAS_CV_DEPS:
    def _make_pulsing_stream(
        n_frames: int,
        bpm: float,
        *,
        t0: float = 100.0,
        width: int = 640,
        height: int = 480,
        left_bg_rgb: tuple[int, int, int] = (40, 80, 120),
        right_bg_rgb: tuple[int, int, int] = (140, 100, 60),
        seed: int = 17,
    ) -> list[tuple[float, np.ndarray]]:
        """Synthetic BGR stream with per-ROI dithered rPPG pulse and painted background strips."""
        from macpulse.stream import REGIONS

        rng = np.random.default_rng(seed)
        wave = np.sin(2.0 * math.pi * (bpm / 60.0) * (np.arange(n_frames) / 30.0) + 0.3)
        # Independent per-ROI noise (matching macpulse/verify.py:synthetic_frames) avoids spatial_correlation veto.
        colors = rng.normal(0.0, 0.25, (n_frames, 3, 3)) + np.array([165.0, 122.0, 95.0])
        colors += wave[:, None, None] * np.array([0.12, 0.55, 0.08])

        # Exact primary face bounding box produced by make_synthetic_face(cx=320, cy=240, iod=80).
        ref_obs = make_synthetic_face(image_width=width, image_height=height, cx=320.0, cy=240.0, iod_px=80.0)
        ref_box = compute_frame_output_py(
            timestamp=t0, image_width=width, image_height=height, observations=[ref_obs]
        )["primary_face_box"]
        bx, by, bw, bh = ref_box["x"], ref_box["y"], ref_box["width"], ref_box["height"]

        base = np.empty((height, width, 3), dtype=np.uint8)
        base[:, : width // 2] = (left_bg_rgb[2], left_bg_rgb[1], left_bg_rgb[0])
        base[:, width // 2 :] = (right_bg_rgb[2], right_bg_rgb[1], right_bg_rgb[0])
        fx1, fy1 = int(round(bx)), int(round(by))
        fx2, fy2 = int(round(bx + bw)), int(round(by + bh))
        base[fy1:fy2, fx1:fx2] = (95, 122, 165)

        roi_rects = [
            (
                int(math.floor(bx + rx1 * bw)),
                int(math.floor(by + ry1 * bh)),
                int(math.ceil(bx + rx2 * bw)),
                int(math.ceil(by + ry2 * bh)),
            )
            for rx1, ry1, rx2, ry2 in REGIONS
        ]

        for i in range(n_frames):
            frame = base.copy()
            for rgb, (x1, y1, x2, y2) in zip(colors[i], roi_rects):
                bgr = rgb[::-1]
                patch = frame[y1:y2, x1:x2]
                patch[:] = np.floor(bgr).astype(np.uint8)
                patch += (rng.random(patch.shape) < (bgr % 1.0)).astype(np.uint8)
            # Unique per-frame non-ROI corner pixel so RepeatGuard recognizes fresh frames.
            frame[0, 0] = (i % 251, (i // 251) % 251, (i // 63001) % 251)
            yield (t0 + i / 30.0, frame)

    def _make_pulsing_frame(
        t: float,
        bpm: float,
        *,
        width: int = 640,
        height: int = 480,
        left_bg_rgb: tuple[int, int, int] = (40, 80, 120),
        right_bg_rgb: tuple[int, int, int] = (140, 100, 60),
    ) -> np.ndarray:
        return next(
            _make_pulsing_stream(
                1,
                bpm,
                t0=t,
                width=width,
                height=height,
                left_bg_rgb=left_bg_rgb,
                right_bg_rgb=right_bg_rgb,
                seed=int(round(t * 1000)) % 100000,
            )
        )[1]

    class _StreamCamera:
        def __init__(self, frames_and_times):
            self.code = 1
            self.stamp = None
            self._it = iter(frames_and_times)
            self.released = False

        def read(self):
            item = next(self._it, None)
            if item is None:
                self.code = -1
                return False, None
            self.stamp, frame = item
            return True, frame

        def release(self):
            self.released = True

    class _ScriptedVisionProvider:
        """Deterministic synthetic Vision provider for offline capture.run integration tests."""

        def __init__(self, fn):
            self._fn = fn
            self.calls = 0
            self.resets = 0

        def process_frame(self, frame, t):
            self.calls += 1
            h, w = frame.shape[:2]
            return self._fn(frame, t, w, h)

        def reset(self):
            self.resets += 1


@unittest.skipUnless(HAS_CV_DEPS, "requires numpy/opencv")
class CaptureVisionIntegrationTests(unittest.TestCase):
    def test_default_flag_off_keeps_exact_haar_path_untouched(self):
        from macpulse.pos_decoder import POSDecoder

        frames = [(10.0 + i / 30.0, _make_pulsing_frame(i / 30.0, 72.0)) for i in range(45)]
        sent = []
        haar_calls = []

        class CountingHaar:
            def detectMultiScale(self, *args, **kwargs):
                haar_calls.append(1)
                return np.array([[120.0, 65.0, 110.0, 130.0]], dtype=float)

        def factory(_):
            dec = POSDecoder()
            dec.detector = CountingHaar()
            return dec

        for env_val in (None, "0", "false"):
            sent.clear()
            haar_calls.clear()
            patch_env = {VISION_ROI_ENV_FLAG: env_val} if env_val is not None else {}
            with patch.dict(os.environ, patch_env, clear=False):
                if env_val is None:
                    os.environ.pop(VISION_ROI_ENV_FLAG, None)
                with patch.object(capture, "_build_default_vision_provider") as build_vr, \
                        patch.object(capture, "send", lambda meta, pixels=b"": sent.append(meta)):
                    capture.run(
                        None,
                        threading.Event(),
                        lambda: _StreamCamera(frames),
                        factory,
                        wall_clock=lambda: 1000.0,
                        mono_clock=lambda: 10.0,
                    )
                build_vr.assert_not_called()
            frame_metas = [m for m in sent if "result" in m]
            self.assertEqual(len(frame_metas), len(frames))
            self.assertGreater(len(haar_calls), 0)
            self.assertTrue(all("vision_roi" not in m for m in frame_metas))

    def test_opt_in_env_flag_missing_dylib_fails_closed_cleanly(self):
        from macpulse.pos_decoder import POSDecoder

        frames = [(10.0 + i / 30.0, _make_pulsing_frame(i / 30.0, 72.0)) for i in range(15)]
        sent = []

        def factory(_):
            dec = POSDecoder()
            dec.detector = Mock(detectMultiScale=Mock(return_value=()))
            return dec

        with patch.dict(
            os.environ,
            {
                VISION_ROI_ENV_FLAG: "1",
                "VISION_ROI_DYLIB": "/nonexistent/missing_vision.dylib",
            },
            clear=False,
        ), patch.object(capture, "send", lambda meta, pixels=b"": sent.append(meta)):
            capture.run(
                None,
                threading.Event(),
                lambda: _StreamCamera(frames),
                factory,
                wall_clock=lambda: 1000.0,
                mono_clock=lambda: 10.0,
            )

        frame_metas = [m for m in sent if "result" in m]
        self.assertEqual(len(frame_metas), len(frames))
        for m in frame_metas:
            self.assertIn("vision_roi", m)
            self.assertFalse(m["vision_roi"]["valid"])
            self.assertEqual(m["vision_roi"]["status"], "vision_unavailable")
            self.assertIsNone(m["vision_roi"]["jaw_kinematics"])
            self.assertEqual(m["vision_roi"]["background_strips"]["valid_count"], 0)
            self.assertIsNone(m["result"]["bpm"])
            json.dumps(m, allow_nan=False)

    def test_opt_in_vision_multiface_handoff_passerby_recovery_and_telemetry(self):
        from macpulse.pos_decoder import POSDecoder

        left_rgb = (40, 80, 120)
        right_rgb = (140, 100, 60)
        # 22 s at 30 Hz = 660 frames: covers 0.5 s acquisition, 10 s early POS,
        # Tier-1 background passerby during [5 s, 12 s], jaw opening at [12 s, 14 s], and 20 s full reading.
        total_frames = 660
        frames = _make_pulsing_stream(
            total_frames, 72.0, t0=100.0, left_bg_rgb=left_rgb, right_bg_rgb=right_rgb
        )

        def vision_fn(_frame, t, w, h):
            rel = t - 100.0
            is_keyframe = (round(rel * 30.0) % 8 == 0)
            mouth_h = 0.24 if 12.0 <= rel <= 14.0 else 0.08
            primary = make_synthetic_face(
                image_width=w,
                image_height=h,
                cx=320.0,
                cy=240.0,
                iod_px=80.0,
                mouth_height_iod=mouth_h,
            )
            obs = [primary]
            if is_keyframe and 5.0 <= rel <= 12.0:
                # Tier-1 distant small background passerby (area ~12% of primary, well clear).
                obs.append(make_synthetic_face(image_width=w, image_height=h, cx=80.0, cy=240.0, iod_px=26.0))
            return compute_frame_output_py(
                timestamp=t,
                image_width=w,
                image_height=h,
                observations=obs,
                mode="keyframe" if is_keyframe else "tracked",
                tracking_confidence=0.96,
            )

        provider = _ScriptedVisionProvider(vision_fn)
        haar_mock = Mock(detectMultiScale=Mock(return_value=()))

        def factory(_):
            dec = POSDecoder()
            dec.detector = haar_mock
            return dec

        sent = []
        with patch.object(capture, "send", lambda meta, pixels=b"": sent.append(meta)):
            capture.run(
                None,
                threading.Event(),
                lambda: _StreamCamera(frames),
                factory,
                wall_clock=lambda: 1000.0,
                mono_clock=lambda: 100.0,
                vision_roi=True,
                vision_roi_provider=provider,
            )

        # Haar detector must never be called when Vision ROI is active.
        haar_mock.detectMultiScale.assert_not_called()
        self.assertEqual(provider.calls, total_frames)
        self.assertGreaterEqual(provider.resets, 1)  # Reset called cleanly on teardown.

        frame_metas = [m for m in sent if "result" in m]
        self.assertEqual(len(frame_metas), total_frames)
        self.assertTrue(all("vision_roi" in m for m in frame_metas))
        self.assertFalse(any(m["result"]["status"] == "multiple_faces" for m in frame_metas))

        # Check jaw aperture responds cleanly to speaking interval [12 s, 14 s] and RGB strips match painted colors.
        quiet_jaws = [
            m["vision_roi"]["jaw_kinematics"]["jaw_aperture"]
            for m in frame_metas
            if 2.0 <= m["time"] - 100.0 <= 4.0 and m["vision_roi"]["valid"]
        ]
        open_jaws = [
            m["vision_roi"]["jaw_kinematics"]["jaw_aperture"]
            for m in frame_metas
            if 12.2 <= m["time"] - 100.0 <= 13.8 and m["vision_roi"]["valid"]
        ]
        self.assertGreater(min(open_jaws), max(quiet_jaws) + 0.10)

        sample_vr = frame_metas[100]["vision_roi"]
        self.assertTrue(sample_vr["valid"])
        self.assertEqual(sample_vr["background_strips"]["valid_count"], 2)
        self.assertEqual(sample_vr["background_strips"]["left_mean_rgb"], [40.0, 80.0, 120.0])
        self.assertEqual(sample_vr["background_strips"]["right_mean_rgb"], [140.0, 100.0, 60.0])
        json.dumps(sample_vr, allow_nan=False)

        # PrimaryFaceLock stayed locked in a single epoch through the Tier-1 passerby and reached accepted BPM.
        accepted = [m["result"] for m in frame_metas if m["result"]["status"] == "accepted"]
        self.assertGreater(len(accepted), 0)
        early_accepted = [r for r in accepted if r.get("early") is True]
        full_accepted = [r for r in accepted if not r.get("early") and not r.get("masked")]
        self.assertGreater(len(early_accepted), 0)
        self.assertGreater(len(full_accepted), 0)
        self.assertAlmostEqual(full_accepted[-1]["bpm"], 72.0, delta=2.0)

    def test_opt_in_overlapping_foreground_intruder_triggers_multiple_faces_and_epoch_bump(self):
        from macpulse.pos_decoder import POSDecoder

        # 60 frames = 2.0 s: acquire lock in [0, 0.6 s], then overlapping peer foreground face at t >= 1.0 s.
        frames = [(50.0 + i / 30.0, _make_pulsing_frame(i / 30.0, 72.0)) for i in range(60)]

        def vision_fn(_frame, t, w, h):
            rel = t - 50.0
            primary = make_synthetic_face(image_width=w, image_height=h, cx=320.0, cy=240.0, iod_px=80.0)
            obs = [primary]
            if rel >= 1.0:
                # Overlapping peer foreground intruder (IoU > 0.05).
                obs.append(make_synthetic_face(image_width=w, image_height=h, cx=360.0, cy=245.0, iod_px=78.0))
            return compute_frame_output_py(
                timestamp=t,
                image_width=w,
                image_height=h,
                observations=obs,
                mode="keyframe",
            )

        provider = _ScriptedVisionProvider(vision_fn)
        sent = []
        with patch.object(capture, "send", lambda meta, pixels=b"": sent.append(meta)):
            capture.run(
                None,
                threading.Event(),
                lambda: _StreamCamera(frames),
                lambda _: POSDecoder(),
                wall_clock=lambda: 1000.0,
                mono_clock=lambda: 50.0,
                vision_roi=True,
                vision_roi_provider=provider,
            )

        frame_metas = [m for m in sent if "result" in m]
        multi = [m for m in frame_metas if m["result"]["status"] == "multiple_faces"]
        self.assertGreater(len(multi), 0)
        self.assertTrue(multi[0]["face_lock"]["epoch_reset"])
        self.assertGreaterEqual(multi[0]["face_lock"]["identity_epoch"], 2)

    def test_empty_invalid_landmarks_and_provider_errors_fail_closed(self):
        from macpulse.pos_decoder import POSDecoder

        cases = [
            "missing_landmarks",
            "nan_landmarks",
            "excessive_yaw",
            "provider_exception",
            "malformed_return",
        ]
        for case in cases:
            with self.subTest(case):
                frames = [(20.0 + i / 30.0, _make_pulsing_frame(i / 30.0, 72.0)) for i in range(40)]

                def vision_fn(_frame, t, w, h, _case=case):
                    if _case == "provider_exception":
                        raise RuntimeError("synthetic Vision failure")
                    if _case == "malformed_return":
                        return "not-a-dict"
                    obs = make_synthetic_face(image_width=w, image_height=h, cx=320.0, cy=240.0, iod_px=80.0)
                    if _case == "missing_landmarks":
                        obs["landmarks"] = None
                    elif _case == "nan_landmarks":
                        for region in ("left_eye", "left_pupil"):
                            for pt in obs["landmarks"][region]:
                                pt["x"] = float("nan")
                                pt["y"] = float("nan")
                    elif _case == "excessive_yaw":
                        obs["yaw_deg"] = 48.0
                    return compute_frame_output_py(
                        timestamp=t, image_width=w, image_height=h, observations=[obs], mode="keyframe"
                    )

                provider = _ScriptedVisionProvider(vision_fn)
                sent = []
                with patch.object(capture, "send", lambda meta, pixels=b"": sent.append(meta)):
                    capture.run(
                        None,
                        threading.Event(),
                        lambda: _StreamCamera(frames),
                        lambda _: POSDecoder(),
                        wall_clock=lambda: 1000.0,
                        mono_clock=lambda: 20.0,
                        vision_roi=True,
                        vision_roi_provider=provider,
                    )
                frame_metas = [m for m in sent if "result" in m]
                self.assertEqual(len(frame_metas), len(frames))
                for m in frame_metas:
                    self.assertFalse(m["vision_roi"]["valid"])
                    self.assertIsNone(m["vision_roi"]["jaw_kinematics"])
                    self.assertEqual(m["vision_roi"]["background_strips"]["valid_count"], 0)
                    self.assertIsNone(m["result"]["bpm"])
                    self.assertEqual(m["result"]["status"], "face")
                    json.dumps(m, allow_nan=False)

    def test_locked_session_resets_fail_closed_on_sustained_invalid_landmarks(self):
        from macpulse.pos_decoder import POSDecoder

        # Acquire lock for 1.5 s (45 frames), then emit invalid landmarks for 1.0 s (30 frames > 0.50 s coast).
        frames = [(30.0 + i / 30.0, _make_pulsing_frame(i / 30.0, 72.0)) for i in range(75)]

        def vision_fn(_frame, t, w, h):
            rel = t - 30.0
            obs = make_synthetic_face(image_width=w, image_height=h, cx=320.0, cy=240.0, iod_px=80.0)
            if rel >= 1.5:
                obs["landmarks"] = None
            return compute_frame_output_py(
                timestamp=t, image_width=w, image_height=h, observations=[obs], mode="keyframe"
            )

        provider = _ScriptedVisionProvider(vision_fn)
        sent = []
        with patch.object(capture, "send", lambda meta, pixels=b"": sent.append(meta)):
            capture.run(
                None,
                threading.Event(),
                lambda: _StreamCamera(frames),
                lambda _: POSDecoder(),
                wall_clock=lambda: 1000.0,
                mono_clock=lambda: 30.0,
                vision_roi=True,
                vision_roi_provider=provider,
            )

        frame_metas = [m for m in sent if "result" in m]
        # After 1.5 s + 0.50 s coast ceiling, PrimaryFaceLock must bump identity_epoch and drop back out of LOCKED.
        post_coast = [m for m in frame_metas if m["time"] - 30.0 >= 2.1]
        self.assertGreater(len(post_coast), 0)
        self.assertTrue(all(m["result"]["status"] == "face" for m in post_coast))
        self.assertTrue(all(not m["vision_roi"]["valid"] for m in post_coast))
        epoch_resets = [
            m for m in frame_metas
            if m["time"] - 30.0 >= 1.5 and m.get("face_lock", {}).get("epoch_reset")
        ]
        self.assertGreater(len(epoch_resets), 0)


@unittest.skipUnless(HAS_GUI_DEPS, "requires PySide6/numpy/opencv")
class DashboardVisionTelemetryAndCalibrationIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_vision_telemetry_never_mutates_calibration_or_leaks_early_readings(self):
        from macpulse.pos_decoder import POSDecoder

        self.assertTrue(profile_ui.PAUSED)
        _SyntheticProcess.instances.clear()

        clock_t = [100.0]

        class _Clock:
            @staticmethod
            def monotonic():
                return clock_t[0]

            @staticmethod
            def time():
                return 1_800_000_000.0 + clock_t[0]

        # 13 s at 30 Hz = 390 frames: produces Early · provisional readings (10-12 s) but NO full 20 s readings.
        total = 390
        frames = _make_pulsing_stream(total, 72.0, t0=100.0)

        def vision_fn(_frame, t, w, h):
            is_kf = (round((t - 100.0) * 30.0) % 8 == 0)
            obs = make_synthetic_face(image_width=w, image_height=h, cx=320.0, cy=240.0, iod_px=80.0)
            return compute_frame_output_py(
                timestamp=t,
                image_width=w,
                image_height=h,
                observations=[obs],
                mode="keyframe" if is_kf else "tracked",
            )

        provider = _ScriptedVisionProvider(vision_fn)

        class _ClockCamera(_StreamCamera):
            def read(self):
                ok, fr = super().read()
                if ok:
                    clock_t[0] = self.stamp
                return ok, fr

        with patch.object(app_mod, "time", _Clock), \
                patch.object(app_mod, "QProcess", _SyntheticProcess), \
                patch.object(app_mod.native, "discover", return_value=[("cam-1", "Synthetic Cam")]), \
                patch.object(app_mod.native, "auth_status", return_value=1):
            ui = Dashboard(public=True)
            self.addCleanup(ui.close)
            ui.find()
            ui.toggle()
            # Attach a spy profile to verify Early readings + vision_roi metadata NEVER call profile.observe().
            spy_profile = Mock()
            ui.profile = spy_profile

            with patch.object(sys, "stdout", Pipe(ui.proc, lambda: None)):
                capture.run(
                    None,
                    threading.Event(),
                    lambda: _ClockCamera(frames),
                    lambda _: POSDecoder(),
                    wall_clock=_Clock.time,
                    mono_clock=_Clock.monotonic,
                    vision_roi=True,
                    vision_roi_provider=provider,
                )

            # Confirm Early readings arrived, stayed excluded from calibration & Watch pairs, and UI painted cleanly.
            self.assertGreater(len(ui.session.windows), 0)
            self.assertTrue(all(w.is_early_or_masked for w in ui.session.windows))
            self.assertEqual(ui.session.usable, 0)
            self.assertGreater(ui.session.early_usable, 0)
            spy_profile.observe.assert_not_called()
            self.assertIsNone(ui._last_display)
            pair_note = ui.session.pair(ui.session.windows[-1].end - 0.2, 72.0, "Relay")
            self.assertEqual(pair_note, "Early provisional window")
            self.assertFalse(ui.grab().isNull())

    def test_vision_box_conversion_lifts_forehead_and_turned_peer_triggers_multiple_faces(self):
        """Regression tests for re-audit conditions X11 and X23."""
        from macpulse.pos_decoder import POSDecoder

        # X23: Vision box is converted to Haar forehead-to-chin proportions (wider, taller, higher top).
        raw_out = compute_frame_output_py(
            timestamp=1.0,
            image_width=640,
            image_height=480,
            observations=[make_synthetic_face(cx=320.0, cy=240.0, iod_px=80.0)],
        )
        raw_x, raw_y, raw_w, raw_h = to_primary_face_lock_detections(raw_out)[0]["box"]
        converted = capture._vision_candidates_to_face_detections(raw_out)[0].box
        self.assertAlmostEqual(converted.w, raw_w / 0.85, places=5)
        self.assertAlmostEqual(converted.h, raw_h / 0.85, places=5)
        self.assertLess(converted.y, raw_y)
        self.assertAlmostEqual(converted.y, raw_y - 0.17 * raw_h / 0.85, places=5)

        # X11: Two faces where the larger one is turned 40 deg still reports multiple_faces.
        frames = [(10.0 + i / 30.0, _make_pulsing_frame(i / 30.0, 72.0)) for i in range(45)]
        obs_pair = [
            make_synthetic_face(cx=180.0, cy=240.0, iod_px=70.0, yaw_deg=40.0),
            make_synthetic_face(cx=460.0, cy=240.0, iod_px=62.0, yaw_deg=0.0),
        ]
        provider = _ScriptedVisionProvider(
            lambda _fr, t, w, h: compute_frame_output_py(
                timestamp=t, image_width=w, image_height=h, observations=obs_pair, mode="keyframe"
            )
        )
        sent = []
        with patch.object(capture, "send", lambda meta, pixels=b"": sent.append(meta)):
            capture.run(
                None,
                threading.Event(),
                lambda: _StreamCamera(frames),
                lambda _: POSDecoder(),
                wall_clock=lambda: 1000.0,
                mono_clock=lambda: 10.0,
                vision_roi=True,
                vision_roi_provider=provider,
            )
        statuses = [m["result"]["status"] for m in sent if "result" in m]
        self.assertIn("multiple_faces", statuses)


if __name__ == "__main__":
    unittest.main()
