"""Cross-language parity and C-ABI bridge test suite for VisionFaceROI.swift <-> vision_roi_bridge.py."""

from __future__ import annotations

import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from typing import Any, Dict, List, Optional, Tuple

from experiments.mac_vision_roi.vision_roi_bridge import (
    SwiftVisionROIBridge,
    compute_frame_output_py,
    run_sequence_py,
    to_flicker_background_boxes,
    to_jaw_veto_sample,
    to_primary_face_lock_detections,
)


EXTERNAL_TMP_ROOT = Path("/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mac-vision-roi")
SWIFT_MOD_CACHE = EXTERNAL_TMP_ROOT / "swift-mod"
CLANG_MOD_CACHE = EXTERNAL_TMP_ROOT / "clang-mod"
HERE = Path(__file__).resolve().parent


def make_synthetic_face(
    *,
    image_width: int = 640,
    image_height: int = 480,
    cx: float = 320.0,
    cy: float = 240.0,
    iod_px: float = 80.0,
    roll_deg: float = 0.0,
    yaw_deg: Optional[float] = 0.0,
    pitch_deg: Optional[float] = 0.0,
    mouth_height_iod: float = 0.08,
    mouth_width_iod: float = 0.62,
    brow_offset_iod: float = -0.26,
    top_head_iod: float = -1.04,
    confidence: float = 0.97,
    capture_quality: Optional[float] = 0.88,
) -> Dict[str, Any]:
    rad = -roll_deg * math.pi / 180.0
    ux_x, ux_y = math.cos(rad), math.sin(rad)
    uy_x, uy_y = -ux_y, ux_x

    def to_img(s: float, t: float) -> Tuple[float, float]:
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

    def to_rel(pts: List[Tuple[float, float]]) -> List[Dict[str, float]]:
        out: List[Dict[str, float]] = []
        for px, py in pts:
            nx = px / w
            ny_bl = 1.0 - (py / h)
            out.append({"x": (nx - vbox["x"]) / vbox["width"], "y": (ny_bl - vbox["y"]) / vbox["height"]})
        return out

    obs: Dict[str, Any] = {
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


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "requires macOS + swiftc")
class TestVisionROIBridgeParity(unittest.TestCase):
    bridge: SwiftVisionROIBridge
    dylib_path: Path
    built_here: bool = False

    @classmethod
    def setUpClass(cls) -> None:
        env_dylib = os.environ.get("VISION_ROI_DYLIB")
        if env_dylib and Path(env_dylib).exists():
            cls.dylib_path = Path(env_dylib)
            cls.built_here = False
        else:
            EXTERNAL_TMP_ROOT.mkdir(parents=True, exist_ok=True)
            SWIFT_MOD_CACHE.mkdir(parents=True, exist_ok=True)
            CLANG_MOD_CACHE.mkdir(parents=True, exist_ok=True)
            cls.dylib_path = EXTERNAL_TMP_ROOT / "libvision_face_roi.dylib"
            env = dict(os.environ)
            env.update(
                {
                    "TMPDIR": str(EXTERNAL_TMP_ROOT),
                    "CLANG_MODULE_CACHE_PATH": str(CLANG_MOD_CACHE),
                    "SWIFT_MODULE_CACHE_PATH": str(SWIFT_MOD_CACHE),
                    "OMP_NUM_THREADS": "1",
                    "OPENBLAS_NUM_THREADS": "1",
                    "MKL_NUM_THREADS": "1",
                    "VECLIB_MAXIMUM_THREADS": "1",
                }
            )
            subprocess.run(
                [
                    "swiftc",
                    "-O",
                    "-warnings-as-errors",
                    "-emit-library",
                    "-target",
                    "arm64-apple-macos15.0",
                    "-module-cache-path",
                    str(SWIFT_MOD_CACHE),
                    "-o",
                    str(cls.dylib_path),
                    str(HERE / "VisionFaceROI.swift"),
                ],
                check=True,
                env=env,
            )
            cls.built_here = True
        cls.bridge = SwiftVisionROIBridge(cls.dylib_path)

    def assertStructClose(self, actual: Any, expected: Any, tol: float = 1e-6, path: str = "root") -> None:
        if isinstance(expected, bool) or isinstance(actual, bool):
            self.assertEqual(actual, expected, f"bool mismatch at {path}")
        elif isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
            self.assertTrue(math.isfinite(actual) and math.isfinite(expected), f"non-finite at {path}")
            self.assertLessEqual(
                abs(float(actual) - float(expected)),
                tol,
                f"numeric mismatch at {path}: swift={actual} py={expected}",
            )
        elif isinstance(expected, dict) and isinstance(actual, dict):
            self.assertEqual(set(actual.keys()), set(expected.keys()), f"key mismatch at {path}")
            for k in sorted(expected.keys()):
                self.assertStructClose(actual[k], expected[k], tol=tol, path=f"{path}.{k}")
        elif isinstance(expected, list) and isinstance(actual, list):
            self.assertEqual(len(actual), len(expected), f"length mismatch at {path}")
            for i, (a, e) in enumerate(zip(actual, expected)):
                self.assertStructClose(a, e, tol=tol, path=f"{path}[{i}]")
        else:
            self.assertEqual(actual, expected, f"value mismatch at {path}")

    def test_01_abi_version_and_error_codes(self) -> None:
        self.assertEqual(self.bridge.abi_version(), 1)
        code_bad_json, _ = self.bridge.evaluate_frame_raw(b"{not-valid-json")
        self.assertEqual(code_bad_json, -2)
        req = {
            "timestamp": 1.0,
            "image_width": 640,
            "image_height": 480,
            "observations": [make_synthetic_face()],
        }
        import json
        raw_req = json.dumps(req).encode("utf-8")
        code_small_buf, _ = self.bridge.evaluate_frame_raw(raw_req, out_capacity=16)
        self.assertEqual(code_small_buf, -4)

    def test_02_frontal_face_exact_parity(self) -> None:
        req = {
            "timestamp": 1.25,
            "image_width": 640,
            "image_height": 480,
            "observations": [make_synthetic_face()],
        }
        swift_out = self.bridge.evaluate_frame(req)
        py_out = compute_frame_output_py(**req)
        self.assertTrue(swift_out["valid"])
        self.assertEqual(swift_out["status"], "ok")
        self.assertStructClose(swift_out, py_out, tol=1e-6)

    def test_03_rotated_roll_face_parity(self) -> None:
        for roll in (18.5, -23.0):
            with self.subTest(roll=roll):
                req = {
                    "timestamp": 2.0,
                    "image_width": 1280,
                    "image_height": 720,
                    "observations": [make_synthetic_face(image_width=1280, image_height=720, cx=640, cy=360, iod_px=110.0, roll_deg=roll, mouth_height_iod=0.16)],
                }
                swift_out = self.bridge.evaluate_frame(req)
                py_out = compute_frame_output_py(**req)
                self.assertTrue(swift_out["valid"])
                self.assertAlmostEqual(swift_out["kinematics"]["jaw_aperture"], 0.16, places=6)
                self.assertStructClose(swift_out, py_out, tol=1e-6)

    def test_04_scale_and_translation_invariance_parity(self) -> None:
        f1 = self.bridge.evaluate_frame(
            {
                "timestamp": 1.0,
                "image_width": 1280,
                "image_height": 720,
                "observations": [make_synthetic_face(image_width=1280, image_height=720, cx=420, cy=300, iod_px=54.0, mouth_height_iod=0.19)],
            }
        )
        f2 = self.bridge.evaluate_frame(
            {
                "timestamp": 1.0,
                "image_width": 1280,
                "image_height": 720,
                "observations": [make_synthetic_face(image_width=1280, image_height=720, cx=810, cy=400, iod_px=126.0, mouth_height_iod=0.19)],
            }
        )
        for key in ("jaw_aperture", "mar", "lip_strain", "d_jaw", "brow_height"):
            self.assertAlmostEqual(f1["kinematics"][key], f2["kinematics"][key], places=6)
        self.assertStructClose(
            f2,
            compute_frame_output_py(
                timestamp=1.0,
                image_width=1280,
                image_height=720,
                observations=[make_synthetic_face(image_width=1280, image_height=720, cx=810, cy=400, iod_px=126.0, mouth_height_iod=0.19)],
            ),
            tol=1e-6,
        )

    def test_05_glasses_and_hairline_exclusion_parity(self) -> None:
        req = {
            "timestamp": 3.0,
            "image_width": 640,
            "image_height": 480,
            "observations": [make_synthetic_face(cx=320, cy=240, iod_px=84.0, top_head_iod=-0.78)],
        }
        swift_out = self.bridge.evaluate_frame(req)
        py_out = compute_frame_output_py(**req)
        self.assertStructClose(swift_out, py_out, tol=1e-6)
        # Verify hairline and glasses clearance on Swift output.
        fh = swift_out["forehead_glabella"]["bounding_box"]
        lc = swift_out["left_cheek"]["bounding_box"]
        self.assertGreaterEqual(fh["y"], swift_out["primary_face_box"]["y"] + 0.14 * 84.0 - 1e-4)
        self.assertLessEqual(fh["y"] + fh["height"], 240.0 - 0.28 * 84.0)
        self.assertGreaterEqual(lc["y"], 240.0 + 0.28 * 84.0)

    def test_06_extreme_yaw_and_pitch_fail_closed_parity(self) -> None:
        for kwargs in ({"yaw_deg": 34.0}, {"pitch_deg": -28.0}):
            with self.subTest(**kwargs):
                req = {
                    "timestamp": 4.0,
                    "image_width": 640,
                    "image_height": 480,
                    "observations": [make_synthetic_face(**kwargs)],
                }
                swift_out = self.bridge.evaluate_frame(req)
                py_out = compute_frame_output_py(**req)
                self.assertFalse(swift_out["valid"])
                self.assertEqual(swift_out["status"], "pose_out_of_range")
                self.assertStructClose(swift_out, py_out, tol=1e-6)

    def test_07_multiface_sorting_and_bystander_bg_veto_parity(self) -> None:
        primary = make_synthetic_face(cx=300, cy=240, iod_px=80.0, confidence=0.95)
        bystander_right = make_synthetic_face(cx=470, cy=240, iod_px=46.0, confidence=0.98)
        small_far = make_synthetic_face(cx=80, cy=120, iod_px=28.0, confidence=0.99)
        req = {
            "timestamp": 5.0,
            "image_width": 640,
            "image_height": 480,
            "observations": [small_far, bystander_right, primary],
        }
        swift_out = self.bridge.evaluate_frame(req)
        py_out = compute_frame_output_py(**req)
        self.assertStructClose(swift_out, py_out, tol=1e-6)
        self.assertEqual(len(swift_out["candidates"]), 3)
        self.assertTrue(swift_out["left_background"]["valid"])
        self.assertFalse(swift_out["right_background"]["valid"])

    def test_08_nan_infinity_and_missing_landmarks_fail_closed_parity(self) -> None:
        bad_obs = {
            "bounding_box": {"x": float("nan"), "y": 0.2, "width": 0.3, "height": 0.3},
            "confidence": 0.9,
        }
        missing_lm = make_synthetic_face()
        del missing_lm["landmarks"]
        req = {
            "timestamp": 6.0,
            "image_width": 640,
            "image_height": 480,
            "observations": [bad_obs, missing_lm],
        }
        swift_out = self.bridge.evaluate_frame(req)
        py_out = compute_frame_output_py(**req)
        self.assertFalse(swift_out["valid"])
        self.assertEqual(swift_out["status"], "insufficient_landmarks")
        self.assertEqual(len(swift_out["candidates"]), 1)
        self.assertStructClose(swift_out, py_out, tol=1e-6)

    def test_09_border_clipped_polygon_parity(self) -> None:
        req = {
            "timestamp": 7.0,
            "image_width": 640,
            "image_height": 480,
            "observations": [make_synthetic_face(cx=88.0, cy=92.0, iod_px=80.0, roll_deg=12.0)],
        }
        swift_out = self.bridge.evaluate_frame(req)
        py_out = compute_frame_output_py(**req)
        self.assertTrue(swift_out["valid"])
        self.assertFalse(swift_out["left_background"]["valid"])
        self.assertTrue(swift_out["right_background"]["valid"])
        self.assertStructClose(swift_out, py_out, tol=1e-6)

    def test_10_30hz_keyframe_tracker_cadence_sequence_parity(self) -> None:
        base_face = make_synthetic_face(cx=320.0, cy=240.0, iod_px=80.0, mouth_height_iod=0.10)
        steps: List[Dict[str, Any]] = []
        vbox = dict(base_face["bounding_box"])
        for i in range(16):
            shifted = {
                "x": vbox["x"] + 0.002 * i,
                "y": vbox["y"] + 0.0005 * i,
                "width": vbox["width"],
                "height": vbox["height"],
            }
            kf_face = make_synthetic_face(
                cx=320.0 + 1.2 * i,
                cy=240.0 - 0.3 * i,
                iod_px=80.0,
                mouth_height_iod=0.10 + 0.01 * (i % 4),
            )
            steps.append(
                {
                    "timestamp": i / 30.0,
                    "image_width": 640,
                    "image_height": 480,
                    "keyframe_observations": [kf_face],
                    "tracked_observation": {"bounding_box": shifted, "confidence": 0.93},
                }
            )
        seq_req = {"steps": steps}
        swift_seq = self.bridge.run_sequence(seq_req)
        py_seq = run_sequence_py(seq_req)
        self.assertEqual(swift_seq["keyframe_count"], 2)
        self.assertEqual(swift_seq["tracked_frame_count"], 14)
        self.assertEqual(swift_seq["sequence_reset_count"], 2)
        self.assertStructClose(swift_seq, py_seq, tol=1e-6)

    def test_11_tracker_drop_and_discontinuity_reset_sequence_parity(self) -> None:
        face = make_synthetic_face()
        vbox = face["bounding_box"]
        steps = [
            {"timestamp": 1.000, "image_width": 640, "image_height": 480, "keyframe_observations": [face]},
            {
                "timestamp": 1.033,
                "image_width": 640,
                "image_height": 480,
                "keyframe_observations": [face],
                "tracked_observation": {"bounding_box": vbox, "confidence": 0.20},
            },
            {
                "timestamp": 1.066,
                "image_width": 640,
                "image_height": 480,
                "keyframe_observations": [face],
                "tracked_observation": {"bounding_box": vbox, "confidence": 0.94},
            },
            {
                "timestamp": 1.850,  # > 0.55 s discontinuity
                "image_width": 640,
                "image_height": 480,
                "keyframe_observations": [face],
                "tracked_observation": {"bounding_box": vbox, "confidence": 0.96},
            },
        ]
        seq_req = {"steps": steps}
        swift_seq = self.bridge.run_sequence(seq_req)
        py_seq = run_sequence_py(seq_req)
        self.assertEqual([f["mode"] for f in swift_seq["frames"]], ["keyframe", "keyframe", "tracked", "keyframe"])
        self.assertEqual([f["sequence_reset"] for f in swift_seq["frames"]], [True, True, False, True])
        self.assertStructClose(swift_seq, py_seq, tol=1e-6)

    def test_12_downstream_adapters_facelock_jaw_flicker(self) -> None:
        req = {
            "timestamp": 12.5,
            "image_width": 640,
            "image_height": 480,
            "observations": [make_synthetic_face(mouth_height_iod=0.22, yaw_deg=6.0, pitch_deg=-3.0)],
        }
        swift_out = self.bridge.evaluate_frame(req)
        dets = to_primary_face_lock_detections(swift_out)
        jaw = to_jaw_veto_sample(swift_out)
        bgs = to_flicker_background_boxes(swift_out)

        self.assertEqual(len(dets), 1)
        self.assertEqual(len(dets[0]["box"]), 4)
        self.assertAlmostEqual(dets[0]["yaw"], 6.0, places=6)
        self.assertIsNotNone(jaw)
        self.assertAlmostEqual(jaw["jaw_aperture"], 0.22, places=6)
        self.assertEqual(len(bgs), 2)
        self.assertAlmostEqual(bgs[0]["row_start_px"], bgs[1]["row_start_px"], places=6)
        self.assertAlmostEqual(bgs[0]["row_end_px"], bgs[1]["row_end_px"], places=6)


if __name__ == "__main__":
    unittest.main()
