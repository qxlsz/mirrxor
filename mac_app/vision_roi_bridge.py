"""Pure-stdlib Python reference implementation and C-ABI ctypes bridge for VisionFaceROI.swift.

Provides:
1. Exact Python mirror of `VisionROIGeometry` and `VisionFaceROIPipeline` for offline cross-checking.
2. `SwiftVisionROIBridge` loading a compiled `libvision_face_roi.dylib` via `ctypes` (mirroring `mac_app/native.py`).
3. Downstream contract adapters for `PrimaryFaceLock` (`56220c1`), `jaw_veto` (`1b43878`), and `flicker_veto` (`923f375`).
"""

from __future__ import annotations

import ctypes as c
import json
import math
import os
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

VISION_ROI_ENV_FLAG = "MIRRXOR_VISION_ROI"
VISION_ROI_DYLIB_ENV = "VISION_ROI_DYLIB"
_TRUTHY_FLAGS = frozenset({"1", "true", "yes", "on"})


def is_vision_roi_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """Return True only when MIRRXOR_VISION_ROI is explicitly opted in (OFF by default)."""
    source = os.environ if env is None else env
    raw = source.get(VISION_ROI_ENV_FLAG, "")
    if not isinstance(raw, str):
        return False
    return raw.strip().lower() in _TRUTHY_FLAGS


DEFAULT_CONFIG: Dict[str, Any] = {
    "keyframe_interval_seconds": 0.25,
    "max_tracked_frames_without_keyframe": 8,
    "max_frame_gap_seconds": 0.55,
    "min_tracking_confidence": 0.40,
    "box_smooth_alpha": 0.35,
    "max_yaw_deg": 30.0,
    "max_pitch_deg": 25.0,
    "max_roll_deg": 35.0,
    "min_iod_px": 8.0,
    "min_roi_area_px": 24.0,
}


def _parse_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _sanitize_confidence(val: Any) -> Optional[float]:
    f = _parse_float(val)
    if f is None:
        return None
    return min(max(f, 0.0), 1.0)


def _sanitize_quality(val: Any) -> Optional[float]:
    f = _parse_float(val)
    if f is None:
        return None
    return min(max(f, 0.0), 1.0)


def _is_valid_vision_box(box: Dict[str, Any]) -> bool:
    x = _parse_float(box.get("x"))
    y = _parse_float(box.get("y"))
    w = _parse_float(box.get("width"))
    h = _parse_float(box.get("height"))
    return (
        x is not None
        and y is not None
        and w is not None
        and h is not None
        and w > 0.0
        and h > 0.0
    )


def vision_box_to_image_rect(
    box: Dict[str, Any],
    image_width: int,
    image_height: int,
) -> Optional[Dict[str, float]]:
    if image_width <= 0 or image_height <= 0 or not _is_valid_vision_box(box):
        return None
    bx = float(box["x"])
    by = float(box["y"])
    bw = float(box["width"])
    bh = float(box["height"])
    w = float(image_width)
    h = float(image_height)

    raw_x1 = bx * w
    raw_x2 = (bx + bw) * w
    raw_y1 = (1.0 - (by + bh)) * h
    raw_y2 = (1.0 - by) * h

    x1 = min(max(raw_x1, 0.0), w)
    x2 = min(max(raw_x2, 0.0), w)
    y1 = min(max(raw_y1, 0.0), h)
    y2 = min(max(raw_y2, 0.0), h)
    cw = x2 - x1
    ch = y2 - y1
    if not (math.isfinite(cw) and math.isfinite(ch) and cw > 0.0 and ch > 0.0):
        return None
    return {"x": x1, "y": y1, "width": cw, "height": ch}


def vision_landmark_to_image_point(
    pt: Dict[str, Any],
    box: Dict[str, Any],
    image_width: int,
    image_height: int,
) -> Optional[Dict[str, float]]:
    if image_width <= 0 or image_height <= 0 or not _is_valid_vision_box(box):
        return None
    px = _parse_float(pt.get("x"))
    py = _parse_float(pt.get("y"))
    if px is None or py is None:
        return None
    bx = float(box["x"])
    by = float(box["y"])
    bw = float(box["width"])
    bh = float(box["height"])
    nx = bx + px * bw
    ny_bl = by + py * bh
    ix = nx * float(image_width)
    iy = (1.0 - ny_bl) * float(image_height)
    if not (math.isfinite(ix) and math.isfinite(iy)):
        return None
    return {"x": ix, "y": iy}


def clip_polygon_to_image(
    polygon: Sequence[Dict[str, float]],
    width: float,
    height: float,
) -> List[Dict[str, float]]:
    if width <= 0.0 or height <= 0.0 or len(polygon) < 3:
        return []

    def clip_edge(pts: List[Dict[str, float]], inside, intersect) -> List[Dict[str, float]]:
        if not pts:
            return []
        out: List[Dict[str, float]] = []
        prev = pts[-1]
        prev_in = inside(prev)
        for curr in pts:
            curr_in = inside(curr)
            if curr_in:
                if not prev_in:
                    out.append(intersect(prev, curr))
                out.append(curr)
            elif prev_in:
                out.append(intersect(prev, curr))
            prev = curr
            prev_in = curr_in
        return out

    poly = list(polygon)
    poly = clip_edge(
        poly,
        lambda p: p["x"] >= 0.0,
        lambda a, b: {
            "x": 0.0,
            "y": a["y"] + ((0.0 - a["x"]) / (b["x"] - a["x"]) if abs(b["x"] - a["x"]) > 1e-12 else 0.0) * (b["y"] - a["y"]),
        },
    )
    poly = clip_edge(
        poly,
        lambda p: p["x"] <= width,
        lambda a, b: {
            "x": width,
            "y": a["y"] + ((width - a["x"]) / (b["x"] - a["x"]) if abs(b["x"] - a["x"]) > 1e-12 else 0.0) * (b["y"] - a["y"]),
        },
    )
    poly = clip_edge(
        poly,
        lambda p: p["y"] >= 0.0,
        lambda a, b: {
            "x": a["x"] + ((0.0 - a["y"]) / (b["y"] - a["y"]) if abs(b["y"] - a["y"]) > 1e-12 else 0.0) * (b["x"] - a["x"]),
            "y": 0.0,
        },
    )
    poly = clip_edge(
        poly,
        lambda p: p["y"] <= height,
        lambda a, b: {
            "x": a["x"] + ((height - a["y"]) / (b["y"] - a["y"]) if abs(b["y"] - a["y"]) > 1e-12 else 0.0) * (b["x"] - a["x"]),
            "y": height,
        },
    )
    return poly


def polygon_area(polygon: Sequence[Dict[str, float]]) -> float:
    n = len(polygon)
    if n < 3:
        return 0.0
    total = 0.0
    for i in range(n):
        a = polygon[i]
        b = polygon[(i + 1) % n]
        total += a["x"] * b["y"] - b["x"] * a["y"]
    return 0.5 * abs(total)


def polygon_bounding_box(polygon: Sequence[Dict[str, float]]) -> Dict[str, float]:
    if not polygon:
        return {"x": 0.0, "y": 0.0, "width": 0.0, "height": 0.0}
    xs = [p["x"] for p in polygon]
    ys = [p["y"] for p in polygon]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    return {
        "x": min_x,
        "y": min_y,
        "width": max(0.0, max_x - min_x),
        "height": max(0.0, max_y - min_y),
    }


def rects_overlap(a: Dict[str, float], b: Dict[str, float]) -> bool:
    ix1 = max(a["x"], b["x"])
    iy1 = max(a["y"], b["y"])
    ix2 = min(a["x"] + a["width"], b["x"] + b["width"])
    iy2 = min(a["y"] + a["height"], b["y"] + b["height"])
    return (ix2 - ix1) > 1e-9 and (iy2 - iy1) > 1e-9


def _convert_region(
    points: Optional[Sequence[Dict[str, Any]]],
    box: Dict[str, Any],
    image_width: int,
    image_height: int,
) -> List[Dict[str, float]]:
    if not points:
        return []
    out: List[Dict[str, float]] = []
    for p in points:
        pt = vision_landmark_to_image_point(p, box, image_width, image_height)
        if pt is not None:
            out.append(pt)
    return out


def _centroid(points: Sequence[Dict[str, float]]) -> Optional[Dict[str, float]]:
    if not points:
        return None
    inv = 1.0 / float(len(points))
    return {
        "x": sum(p["x"] for p in points) * inv,
        "y": sum(p["y"] for p in points) * inv,
    }


def build_sorted_candidates(
    observations: Sequence[Dict[str, Any]],
    image_width: int,
    image_height: int,
) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    pairs: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    for obs in observations:
        box = obs.get("bounding_box")
        if not isinstance(box, dict):
            continue
        rect = vision_box_to_image_rect(box, image_width, image_height)
        conf = _sanitize_confidence(obs.get("confidence"))
        if rect is None or conf is None:
            continue
        yaw = _parse_float(obs.get("yaw_deg"))
        pitch = _parse_float(obs.get("pitch_deg"))
        roll = _parse_float(obs.get("roll_deg"))
        quality = _sanitize_quality(obs.get("capture_quality"))
        cand: Dict[str, Any] = {
            "box": rect,
            "confidence": conf,
            "yaw_deg": 0.0 if yaw is None else yaw,
            "pitch_deg": 0.0 if pitch is None else pitch,
            "roll_deg": 0.0 if roll is None else roll,
            "area_px": max(0.0, rect["width"]) * max(0.0, rect["height"]),
        }
        if quality is not None:
            cand["capture_quality"] = quality
        pairs.append((cand, obs))

    # Match Swift tie-breaking comparator exactly via mergesort-safe cmp_to_key.
    from functools import cmp_to_key

    def compare(lhs, rhs) -> int:
        a, b = lhs[0], rhs[0]
        if abs(a["area_px"] - b["area_px"]) > 1e-9:
            return -1 if a["area_px"] > b["area_px"] else 1
        if abs(a["confidence"] - b["confidence"]) > 1e-9:
            return -1 if a["confidence"] > b["confidence"] else 1
        if abs(a["box"]["x"] - b["box"]["x"]) > 1e-9:
            return -1 if a["box"]["x"] < b["box"]["x"] else 1
        if a["box"]["y"] < b["box"]["y"]:
            return -1
        if a["box"]["y"] > b["box"]["y"]:
            return 1
        return 0

    pairs.sort(key=cmp_to_key(compare))
    return pairs


def build_background_strips(
    primary_box: Dict[str, float],
    all_candidate_boxes: Sequence[Dict[str, float]],
    roi_boxes: Sequence[Dict[str, float]],
    image_width: int,
    image_height: int,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    w = float(image_width)
    h = float(image_height)
    if roi_boxes:
        min_y = min(b["y"] for b in roi_boxes)
        max_y = max(b["y"] + b["height"] for b in roi_boxes)
        y_start = min(max(min_y, 0.0), h)
        y_end = min(max(max_y, 0.0), h)
    else:
        y_start = min(max(primary_box["y"] + 0.13 * primary_box["height"], 0.0), h)
        y_end = min(max(primary_box["y"] + 0.72 * primary_box["height"], 0.0), h)

    strip_h = max(0.0, y_end - y_start)
    margin_x = max(0.18 * primary_box["width"], 16.0)
    target_w = min(max(0.22 * primary_box["width"], 20.0), 0.18 * w)

    def make_strip(name: str, raw_x1: float, raw_x2: float) -> Dict[str, Any]:
        x1 = min(max(raw_x1, 0.0), w)
        x2 = min(max(raw_x2, 0.0), w)
        cw = max(0.0, x2 - x1)
        box = {"x": x1, "y": y_start, "width": cw, "height": strip_h}
        valid = cw >= 12.0 and strip_h >= 16.0
        if valid:
            for face_box in all_candidate_boxes:
                if rects_overlap(box, face_box):
                    valid = False
                    break
        return {
            "name": name,
            "valid": valid,
            "box": box,
            "row_start_px": y_start,
            "row_end_px": y_end,
            "area_px": (cw * strip_h) if valid else 0.0,
        }

    left_strip = make_strip("left_bg", primary_box["x"] - margin_x - target_w, primary_box["x"] - margin_x)
    px2 = primary_box["x"] + primary_box["width"]
    right_strip = make_strip("right_bg", px2 + margin_x, px2 + margin_x + target_w)
    return left_strip, right_strip


def _make_oriented_roi(
    name: str,
    s_min: float,
    s_max: float,
    t_min: float,
    t_max: float,
    min_span_s: float,
    min_span_t: float,
    min_area_px: float,
    e_mid: Dict[str, float],
    ux: Dict[str, float],
    uy: Dict[str, float],
    iod: float,
    image_width: float,
    image_height: float,
) -> Dict[str, Any]:
    span_s = s_max - s_min
    span_t = t_max - t_min
    if not (math.isfinite(span_s) and math.isfinite(span_t) and span_s >= min_span_s and span_t >= min_span_t):
        return {
            "name": name,
            "valid": False,
            "vertices": [],
            "bounding_box": {"x": 0.0, "y": 0.0, "width": 0.0, "height": 0.0},
            "area_px": 0.0,
        }

    def to_img(s: float, t: float) -> Dict[str, float]:
        return {
            "x": e_mid["x"] + (s * iod) * ux["x"] + (t * iod) * uy["x"],
            "y": e_mid["y"] + (s * iod) * ux["y"] + (t * iod) * uy["y"],
        }

    raw_poly = [to_img(s_min, t_min), to_img(s_max, t_min), to_img(s_max, t_max), to_img(s_min, t_max)]
    clipped = clip_polygon_to_image(raw_poly, image_width, image_height)
    area = polygon_area(clipped)
    bbox = polygon_bounding_box(clipped)
    valid = len(clipped) >= 3 and area >= min_area_px
    return {
        "name": name,
        "valid": valid,
        "vertices": clipped if valid else [],
        "bounding_box": bbox if valid else {"x": 0.0, "y": 0.0, "width": 0.0, "height": 0.0},
        "area_px": area if valid else 0.0,
    }


def compute_frame_output_py(
    *,
    timestamp: Any,
    image_width: int,
    image_height: int,
    observations: Sequence[Dict[str, Any]],
    mode: str = "keyframe",
    tracking_confidence: Any = 1.0,
    sequence_reset: bool = False,
    config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)

    ts = _parse_float(timestamp)
    safe_ts = 0.0 if ts is None else ts
    tc = _sanitize_confidence(tracking_confidence)
    safe_tc = 0.0 if tc is None else tc

    if ts is None or image_width <= 0 or image_height <= 0:
        return {
            "timestamp": safe_ts,
            "image_width": max(0, int(image_width)),
            "image_height": max(0, int(image_height)),
            "mode": mode,
            "status": "invalid_input",
            "valid": False,
            "tracking_confidence": safe_tc,
            "sequence_reset": bool(sequence_reset),
            "candidates": [],
        }

    sorted_pairs = build_sorted_candidates(observations, image_width, image_height)
    candidates = [p[0] for p in sorted_pairs]
    all_boxes = [c_item["box"] for c_item in candidates]

    if not sorted_pairs:
        return {
            "timestamp": safe_ts,
            "image_width": int(image_width),
            "image_height": int(image_height),
            "mode": mode,
            "status": "no_face",
            "valid": False,
            "tracking_confidence": safe_tc,
            "sequence_reset": bool(sequence_reset),
            "candidates": [],
        }

    primary_cand, primary_obs = sorted_pairs[0]
    primary_box = primary_cand["box"]

    obs_yaw = _parse_float(primary_obs.get("yaw_deg"))
    obs_yaw = 0.0 if obs_yaw is None else obs_yaw
    obs_pitch = _parse_float(primary_obs.get("pitch_deg"))
    obs_pitch = 0.0 if obs_pitch is None else obs_pitch
    obs_roll = _parse_float(primary_obs.get("roll_deg"))

    def fail_closed(status: str) -> Dict[str, Any]:
        lbg, rbg = build_background_strips(primary_box, all_boxes, [], image_width, image_height)
        return {
            "timestamp": safe_ts,
            "image_width": int(image_width),
            "image_height": int(image_height),
            "mode": mode,
            "status": status,
            "valid": False,
            "tracking_confidence": safe_tc,
            "sequence_reset": bool(sequence_reset),
            "primary_face_box": primary_box,
            "candidates": candidates,
            "left_background": lbg,
            "right_background": rbg,
        }

    if (
        abs(obs_yaw) > cfg["max_yaw_deg"]
        or abs(obs_pitch) > cfg["max_pitch_deg"]
        or (obs_roll is not None and abs(obs_roll) > cfg["max_roll_deg"])
    ):
        return fail_closed("pose_out_of_range")

    lm = primary_obs.get("landmarks")
    if not isinstance(lm, dict):
        return fail_closed("insufficient_landmarks")

    vbox = primary_obs["bounding_box"]
    left_eye = _convert_region(lm.get("left_eye"), vbox, image_width, image_height)
    right_eye = _convert_region(lm.get("right_eye"), vbox, image_width, image_height)
    left_pupil = _convert_region(lm.get("left_pupil"), vbox, image_width, image_height)
    right_pupil = _convert_region(lm.get("right_pupil"), vbox, image_width, image_height)
    left_brow = _convert_region(lm.get("left_eyebrow"), vbox, image_width, image_height)
    right_brow = _convert_region(lm.get("right_eyebrow"), vbox, image_width, image_height)
    nose = _convert_region(lm.get("nose"), vbox, image_width, image_height)
    nose_crest = _convert_region(lm.get("nose_crest"), vbox, image_width, image_height)
    outer_lips = _convert_region(lm.get("outer_lips"), vbox, image_width, image_height)
    inner_lips = _convert_region(lm.get("inner_lips"), vbox, image_width, image_height)
    contour = _convert_region(lm.get("face_contour"), vbox, image_width, image_height)

    all_eyes = left_eye + right_eye
    all_brows = left_brow + right_brow
    nose_combined = nose if nose else nose_crest
    mouth_aperture = inner_lips if inner_lips else outer_lips
    mouth_width_pts = outer_lips if outer_lips else inner_lips

    eye_a = _centroid(left_pupil if left_pupil else left_eye)
    eye_b = _centroid(right_pupil if right_pupil else right_eye)
    if (
        eye_a is None
        or eye_b is None
        or not all_eyes
        or not all_brows
        or not nose_combined
        or not mouth_aperture
        or not mouth_width_pts
    ):
        return fail_closed("insufficient_landmarks")

    if eye_a["x"] <= eye_b["x"]:
        e_left, e_right = eye_a, eye_b
    else:
        e_left, e_right = eye_b, eye_a

    vx = e_right["x"] - e_left["x"]
    vy = e_right["y"] - e_left["y"]
    iod = math.hypot(vx, vy)
    if not math.isfinite(iod) or iod < max(cfg["min_iod_px"], 0.12 * primary_box["width"]):
        return fail_closed("insufficient_landmarks")

    ux = {"x": vx / iod, "y": vy / iod}
    uy = {"x": -ux["y"], "y": ux["x"]}
    e_mid = {"x": 0.5 * (e_left["x"] + e_right["x"]), "y": 0.5 * (e_left["y"] + e_right["y"])}

    landmark_roll_deg = -math.atan2(ux["y"], ux["x"]) * (180.0 / math.pi)
    effective_roll_deg = landmark_roll_deg if obs_roll is None else obs_roll
    if abs(landmark_roll_deg) > cfg["max_roll_deg"] or abs(effective_roll_deg) > cfg["max_roll_deg"]:
        return fail_closed("pose_out_of_range")

    def project(p: Dict[str, float]) -> Tuple[float, float]:
        dx = p["x"] - e_mid["x"]
        dy = p["y"] - e_mid["y"]
        return ((dx * ux["x"] + dy * ux["y"]) / iod, (dx * uy["x"] + dy * uy["y"]) / iod)

    eye_st = [project(p) for p in all_eyes]
    brow_st = [project(p) for p in all_brows]
    nose_st = [project(p) for p in nose_combined]
    mouth_ap_st = [project(p) for p in mouth_aperture]
    mouth_w_st = [project(p) for p in mouth_width_pts]
    contour_st = [project(p) for p in contour]

    jaw_aperture = max(0.0, max(t for _, t in mouth_ap_st) - min(t for _, t in mouth_ap_st))
    lip_strain = max(0.0, max(s for s, _ in mouth_w_st) - min(s for s, _ in mouth_w_st))
    mar = jaw_aperture / max(lip_strain, 1e-6)
    brow_height = sum(-t for _, t in brow_st) / float(len(brow_st))

    d_jaw: Optional[float] = None
    if contour:
        nasion = min(nose_crest, key=lambda p: project(p)[1]) if nose_crest else e_mid
        chin = max(contour, key=lambda p: project(p)[1])
        d_jaw = math.hypot(chin["x"] - nasion["x"], chin["y"] - nasion["y"]) / iod

    kinematics: Dict[str, Any] = {
        "jaw_aperture": jaw_aperture,
        "mar": mar,
        "lip_strain": lip_strain,
        "brow_height": brow_height,
        "interocular_distance_px": iod,
        "roll_deg": effective_roll_deg,
        "yaw_deg": obs_yaw,
        "pitch_deg": obs_pitch,
    }
    if d_jaw is not None:
        kinematics["d_jaw"] = d_jaw

    neg_ts: List[float] = []
    if abs(uy["y"]) > 1e-6:
        ty = (primary_box["y"] - e_mid["y"]) / (iod * uy["y"])
        if ty < 0.0:
            neg_ts.append(ty)
    if uy["x"] > 1e-6:
        tx = (primary_box["x"] - e_mid["x"]) / (iod * uy["x"])
        if tx < 0.0:
            neg_ts.append(tx)
    elif uy["x"] < -1e-6:
        tx = (primary_box["x"] + primary_box["width"] - e_mid["x"]) / (iod * uy["x"])
        if tx < 0.0:
            neg_ts.append(tx)
    t_box_top = max(neg_ts) if neg_ts else -1.00

    t_eye_top = min(t for _, t in eye_st)
    t_eye_bot = max(t for _, t in eye_st)
    t_brow_top = min(t for _, t in brow_st)
    s_brow_left = min(s for s, _ in brow_st)
    s_brow_right = max(s for s, _ in brow_st)

    upper_contour = [st for st in contour_st if st[1] <= 0.25]
    u_src = upper_contour if upper_contour else contour_st
    s_contour_upper_left = min(s for s, _ in u_src) if u_src else -1.00
    s_contour_upper_right = max(s for s, _ in u_src) if u_src else 1.00

    t_hair_limit = max(t_box_top + 0.14, -1.02)
    t_fh_bot = min(t_brow_top - 0.10, t_eye_top - 0.24)
    t_fh_top = max(t_fh_bot - 0.36, t_hair_limit)
    s_fh_left = max(max(s_brow_left + 0.08, s_contour_upper_left + 0.15), -0.52)
    s_fh_right = min(min(s_brow_right - 0.08, s_contour_upper_right - 0.15), 0.52)

    img_w = float(image_width)
    img_h = float(image_height)

    forehead = _make_oriented_roi(
        "forehead_glabella",
        s_fh_left, s_fh_right, t_fh_top, t_fh_bot,
        0.25, 0.14, cfg["min_roi_area_px"],
        e_mid, ux, uy, iod, img_w, img_h,
    )

    s_nose_left = min(s for s, _ in nose_st)
    s_nose_right = max(s for s, _ in nose_st)
    t_nose_bot = max(t for _, t in nose_st)
    outer_st = [project(p) for p in outer_lips] if outer_lips else mouth_ap_st
    t_mouth_top = min(t for _, t in outer_st)

    cheek_contour = [st for st in contour_st if 0.15 <= st[1] <= 0.90]
    c_src = cheek_contour if cheek_contour else contour_st
    s_jaw_left = min(s for s, _ in c_src) if c_src else -0.96
    s_jaw_right = max(s for s, _ in c_src) if c_src else 0.96

    t_cheek_top = max(t_eye_bot + 0.26, 0.34)
    t_cheek_bot = min(min(t_mouth_top - 0.10, t_nose_bot + 0.14), 0.78)
    s_lc_left = max(s_jaw_left + 0.14, -0.88)
    s_lc_right = min(s_nose_left - 0.12, -0.26)
    s_rc_left = max(s_nose_right + 0.12, 0.26)
    s_rc_right = min(s_jaw_right - 0.14, 0.88)

    left_cheek = _make_oriented_roi(
        "left_cheek",
        s_lc_left, s_lc_right, t_cheek_top, t_cheek_bot,
        0.18, 0.16, cfg["min_roi_area_px"],
        e_mid, ux, uy, iod, img_w, img_h,
    )
    right_cheek = _make_oriented_roi(
        "right_cheek",
        s_rc_left, s_rc_right, t_cheek_top, t_cheek_bot,
        0.18, 0.16, cfg["min_roi_area_px"],
        e_mid, ux, uy, iod, img_w, img_h,
    )

    valid_roi_boxes = [r["bounding_box"] for r in (forehead, left_cheek, right_cheek) if r["valid"]]
    lbg, rbg = build_background_strips(primary_box, all_boxes, valid_roi_boxes, image_width, image_height)
    any_valid = forehead["valid"] or left_cheek["valid"] or right_cheek["valid"]

    return {
        "timestamp": safe_ts,
        "image_width": int(image_width),
        "image_height": int(image_height),
        "mode": mode,
        "status": "ok" if any_valid else "roi_collapsed",
        "valid": any_valid,
        "tracking_confidence": safe_tc,
        "sequence_reset": bool(sequence_reset),
        "primary_face_box": primary_box,
        "candidates": candidates,
        "forehead_glabella": forehead,
        "left_cheek": left_cheek,
        "right_cheek": right_cheek,
        "left_background": lbg,
        "right_background": rbg,
        "kinematics": kinematics,
    }


def run_sequence_py(request: Dict[str, Any]) -> Dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if request.get("config"):
        cfg.update(request["config"])

    last_ts: Optional[float] = None
    last_kf_ts: Optional[float] = None
    frames_since_kf = 0
    tracked_box: Optional[Dict[str, float]] = None
    cached_primary: Optional[Dict[str, Any]] = None

    kf_count = 0
    tracked_count = 0
    reset_count = 0
    outputs: List[Dict[str, Any]] = []

    for step in request["steps"]:
        ts = _parse_float(step.get("timestamp"))
        w = int(step["image_width"])
        h = int(step["image_height"])
        if ts is None or w <= 0 or h <= 0:
            outputs.append(
                compute_frame_output_py(
                    timestamp=step.get("timestamp"),
                    image_width=w,
                    image_height=h,
                    observations=[],
                    mode="reset",
                    tracking_confidence=0.0,
                    sequence_reset=False,
                    config=cfg,
                )
            )
            continue

        did_reset = False
        force_kf = False
        if last_ts is not None:
            dt = ts - last_ts
            if dt <= 0.0 or dt > cfg["max_frame_gap_seconds"]:
                tracked_box = None
                cached_primary = None
                last_kf_ts = None
                frames_since_kf = 0
                reset_count += 1
                did_reset = True
                force_kf = True
        last_ts = ts

        if tracked_box is None or cached_primary is None:
            force_kf = True
        elif last_kf_ts is not None and (ts - last_kf_ts) >= (cfg["keyframe_interval_seconds"] - 1e-9):
            force_kf = True
        elif frames_since_kf >= cfg["max_tracked_frames_without_keyframe"]:
            force_kf = True

        if not force_kf and tracked_box is not None and cached_primary is not None:
            tr = step.get("tracked_observation")
            tr_box = tr.get("bounding_box") if isinstance(tr, dict) else None
            tr_conf = _parse_float(tr.get("confidence")) if isinstance(tr, dict) else None
            if (
                isinstance(tr_box, dict)
                and _is_valid_vision_box(tr_box)
                and tr_conf is not None
                and tr_conf >= cfg["min_tracking_confidence"]
            ):
                a = min(max(cfg["box_smooth_alpha"], 0.0), 1.0)
                smoothed = {
                    "x": (1.0 - a) * tracked_box["x"] + a * float(tr_box["x"]),
                    "y": (1.0 - a) * tracked_box["y"] + a * float(tr_box["y"]),
                    "width": (1.0 - a) * tracked_box["width"] + a * float(tr_box["width"]),
                    "height": (1.0 - a) * tracked_box["height"] + a * float(tr_box["height"]),
                }
                tracked_box = smoothed
                cached_obs = dict(cached_primary)
                cached_obs["bounding_box"] = smoothed
                cached_obs["confidence"] = tr_conf
                cached_primary = cached_obs
                frames_since_kf += 1
                tracked_count += 1
                outputs.append(
                    compute_frame_output_py(
                        timestamp=ts,
                        image_width=w,
                        image_height=h,
                        observations=[cached_obs],
                        mode="tracked",
                        tracking_confidence=tr_conf,
                        sequence_reset=did_reset,
                        config=cfg,
                    )
                )
                continue
            else:
                tracked_box = None
                cached_primary = None
                reset_count += 1
                did_reset = True

        if not did_reset:
            reset_count += 1
            did_reset = True

        kf_obs = step.get("keyframe_observations") or []
        kf_count += 1
        last_kf_ts = ts
        frames_since_kf = 0

        sorted_pairs = build_sorted_candidates(kf_obs, w, h)
        if sorted_pairs:
            tracked_box = dict(sorted_pairs[0][1]["bounding_box"])
            cached_primary = dict(sorted_pairs[0][1])
            primary_conf = sorted_pairs[0][0]["confidence"]
        else:
            tracked_box = None
            cached_primary = None
            primary_conf = 0.0

        outputs.append(
            compute_frame_output_py(
                timestamp=ts,
                image_width=w,
                image_height=h,
                observations=kf_obs,
                mode="keyframe",
                tracking_confidence=primary_conf,
                sequence_reset=did_reset,
                config=cfg,
            )
        )

    return {
        "frames": outputs,
        "keyframe_count": kf_count,
        "tracked_frame_count": tracked_count,
        "sequence_reset_count": reset_count,
    }


# MARK: - C-ABI ctypes Bridge (Matches mac_app/native.py pattern)


def _encode_json_nonconforming(obj: Any) -> bytes:
    """Encode Python dicts into JSON, mapping float NaN/Inf to Swift's string tokens."""

    def convert(val: Any) -> Any:
        if isinstance(val, float):
            if math.isnan(val):
                return "NaN"
            if math.isinf(val):
                return "Infinity" if val > 0 else "-Infinity"
            return val
        if isinstance(val, dict):
            return {k: convert(v) for k, v in val.items()}
        if isinstance(val, (list, tuple)):
            return [convert(v) for v in val]
        return val

    return json.dumps(convert(obj), allow_nan=False, separators=(",", ":")).encode("utf-8")


class SwiftVisionROIBridge:
    """ctypes wrapper around compiled `VisionFaceROI.swift` dylib."""

    def __init__(self, dylib_path: Path | str):
        self.dylib_path = Path(dylib_path)
        self.lib = c.CDLL(str(self.dylib_path))
        self.lib.vision_roi_abi_version.argtypes = []
        self.lib.vision_roi_abi_version.restype = c.c_int32

        self.lib.vision_roi_evaluate_frame_json.argtypes = [c.c_char_p, c.c_size_t, c.c_char_p, c.c_size_t]
        self.lib.vision_roi_evaluate_frame_json.restype = c.c_int32

        self.lib.vision_roi_run_sequence_json.argtypes = [c.c_char_p, c.c_size_t, c.c_char_p, c.c_size_t]
        self.lib.vision_roi_run_sequence_json.restype = c.c_int32

        if hasattr(self.lib, "vision_roi_process_bgra"):
            self.lib.vision_roi_process_bgra.argtypes = [
                c.c_void_p,
                c.c_size_t,
                c.c_size_t,
                c.c_size_t,
                c.c_double,
                c.c_char_p,
                c.c_size_t,
            ]
            self.lib.vision_roi_process_bgra.restype = c.c_int32
        if hasattr(self.lib, "vision_roi_reset"):
            self.lib.vision_roi_reset.argtypes = []
            self.lib.vision_roi_reset.restype = None

    def abi_version(self) -> int:
        return int(self.lib.vision_roi_abi_version())

    def evaluate_frame_raw(self, payload: bytes, out_capacity: int = 262144) -> Tuple[int, bytes]:
        out_buf = c.create_string_buffer(out_capacity)
        n = int(self.lib.vision_roi_evaluate_frame_json(payload, len(payload), out_buf, out_capacity))
        return n, (out_buf.raw[:n] if n > 0 else b"")

    def evaluate_frame(self, request: Dict[str, Any], out_capacity: int = 262144) -> Dict[str, Any]:
        payload = _encode_json_nonconforming(request)
        n, raw = self.evaluate_frame_raw(payload, out_capacity=out_capacity)
        if n <= 0:
            raise RuntimeError(f"vision_roi_evaluate_frame_json failed with code {n}")
        return json.loads(raw.decode("utf-8"))

    def run_sequence(self, request: Dict[str, Any], out_capacity: int = 1048576) -> Dict[str, Any]:
        payload = _encode_json_nonconforming(request)
        out_buf = c.create_string_buffer(out_capacity)
        n = int(self.lib.vision_roi_run_sequence_json(payload, len(payload), out_buf, out_capacity))
        if n <= 0:
            raise RuntimeError(f"vision_roi_run_sequence_json failed with code {n}")
        return json.loads(out_buf.raw[:n].decode("utf-8"))

    def process_bgra(
        self,
        bgra_bytes: bytes,
        width: int,
        height: int,
        bytes_per_row: int,
        timestamp: float,
        out_capacity: int = 262144,
    ) -> Dict[str, Any]:
        fn = getattr(self.lib, "vision_roi_process_bgra", None)
        if fn is None:
            raise RuntimeError("vision_roi_process_bgra symbol not exported by dylib")
        if (
            width <= 0
            or height <= 0
            or bytes_per_row < width * 4
            or len(bgra_bytes) < bytes_per_row * height
            or not math.isfinite(timestamp)
        ):
            raise ValueError("Invalid BGRA frame dimensions or timestamp")
        out_buf = c.create_string_buffer(out_capacity)
        n = int(fn(bgra_bytes, width, height, bytes_per_row, float(timestamp), out_buf, out_capacity))
        if n <= 0:
            raise RuntimeError(f"vision_roi_process_bgra failed with code {n}")
        return json.loads(out_buf.raw[:n].decode("utf-8"))

    def reset(self) -> None:
        fn = getattr(self.lib, "vision_roi_reset", None)
        if fn is not None:
            fn()


def make_vision_error_output(
    timestamp: float,
    image_width: int,
    image_height: int,
    error_status: str = "vision_error",
) -> Dict[str, Any]:
    """Build a fail-closed VisionROIFrameOutput dict when Vision is unavailable or errors."""
    ts = float(timestamp) if _parse_float(timestamp) is not None else 0.0
    w = int(image_width) if isinstance(image_width, int) and image_width > 0 else 0
    h = int(image_height) if isinstance(image_height, int) and image_height > 0 else 0
    return {
        "timestamp": ts,
        "image_width": w,
        "image_height": h,
        "mode": "error",
        "status": str(error_status),
        "valid": False,
        "tracking_confidence": 0.0,
        "sequence_reset": False,
        "primary_face_box": None,
        "candidates": [],
        "forehead_glabella": None,
        "left_cheek": None,
        "right_cheek": None,
        "left_background": None,
        "right_background": None,
        "kinematics": None,
    }


class LiveVisionROIProvider:
    """Lazy, fail-closed ctypes wrapper over Camera.dylib for opt-in MIRRXOR_VISION_ROI=1 capture."""

    def __init__(self, dylib_path: Optional[Path | str] = None):
        self._explicit_path = Path(dylib_path) if dylib_path is not None else None
        self._bridge: Optional[SwiftVisionROIBridge] = None
        self._load_failed = False

    def _resolve_dylib_path(self) -> Optional[Path]:
        if self._explicit_path is not None:
            return self._explicit_path
        env_path = os.environ.get(VISION_ROI_DYLIB_ENV, "").strip()
        if env_path:
            return Path(env_path)
        return None

    def _ensure_bridge(self) -> Optional[SwiftVisionROIBridge]:
        if self._bridge is not None:
            return self._bridge
        if self._load_failed:
            return None
        path = self._resolve_dylib_path()
        if path is None or not path.is_file():
            self._load_failed = True
            return None
        try:
            self._bridge = SwiftVisionROIBridge(path)
        except Exception:
            self._load_failed = True
            return None
        return self._bridge

    def process_bgra(
        self,
        bgra_bytes: bytes,
        width: int,
        height: int,
        bytes_per_row: int,
        timestamp: float,
    ) -> Dict[str, Any]:
        bridge = self._ensure_bridge()
        if bridge is None:
            return make_vision_error_output(timestamp, width, height, "vision_unavailable")
        try:
            return bridge.process_bgra(bgra_bytes, width, height, bytes_per_row, timestamp)
        except Exception:
            return make_vision_error_output(timestamp, width, height, "vision_error")

    def reset(self) -> None:
        if self._bridge is not None:
            try:
                self._bridge.reset()
            except Exception:
                pass


# MARK: - Downstream Contract Adapters (`PrimaryFaceLock`, `jaw_veto`, `flicker_veto`)


def to_primary_face_lock_detections(frame_output: Any) -> List[Dict[str, Any]]:
    """Convert VisionROIFrameOutput.candidates into sanitized `PrimaryFaceLock` detection dicts.

    Fails closed by dropping malformed, non-finite, or non-positive candidate boxes.
    """
    if not isinstance(frame_output, Mapping):
        return []
    raw_cands = frame_output.get("candidates")
    if not isinstance(raw_cands, (list, tuple)):
        return []
    out: List[Dict[str, Any]] = []
    for cand in raw_cands:
        if not isinstance(cand, Mapping):
            continue
        box = cand.get("box")
        if not isinstance(box, Mapping):
            continue
        x = _parse_float(box.get("x"))
        y = _parse_float(box.get("y"))
        w = _parse_float(box.get("width"))
        h = _parse_float(box.get("height"))
        conf = _sanitize_confidence(cand.get("confidence"))
        yaw = _parse_float(cand.get("yaw_deg"))
        pitch = _parse_float(cand.get("pitch_deg"))
        if (
            x is None
            or y is None
            or w is None
            or h is None
            or w <= 0.0
            or h <= 0.0
            or conf is None
            or yaw is None
            or pitch is None
        ):
            continue
        out.append(
            {
                "box": (x, y, w, h),
                "confidence": conf,
                "yaw": yaw,
                "pitch": pitch,
            }
        )
    return out


def to_jaw_veto_sample(frame_output: Any) -> Optional[Dict[str, Any]]:
    """Extract per-frame microphone-free kinematics sample for `experiments/jaw_veto/veto.py`."""
    if not isinstance(frame_output, Mapping):
        return None
    kin = frame_output.get("kinematics")
    if not isinstance(kin, Mapping):
        return None
    ts = _parse_float(frame_output.get("timestamp"))
    jaw_aperture = _parse_float(kin.get("jaw_aperture"))
    mar = _parse_float(kin.get("mar"))
    lip_strain = _parse_float(kin.get("lip_strain"))
    brow_height = _parse_float(kin.get("brow_height"))
    yaw_deg = _parse_float(kin.get("yaw_deg"))
    pitch_deg = _parse_float(kin.get("pitch_deg"))
    roll_deg = _parse_float(kin.get("roll_deg"))
    if any(
        v is None
        for v in (ts, jaw_aperture, mar, lip_strain, brow_height, yaw_deg, pitch_deg, roll_deg)
    ):
        return None
    d_jaw_raw = kin.get("d_jaw")
    d_jaw = _parse_float(d_jaw_raw) if d_jaw_raw is not None else None
    if d_jaw_raw is not None and d_jaw is None:
        return None
    return {
        "timestamp": ts,
        "jaw_aperture": jaw_aperture,
        "mar": mar,
        "lip_strain": lip_strain,
        "d_jaw": d_jaw,
        "brow_height": brow_height,
        "yaw_deg": yaw_deg,
        "pitch_deg": pitch_deg,
        "roll_deg": roll_deg,
    }


def to_flicker_background_boxes(frame_output: Any) -> List[Dict[str, Any]]:
    """Extract valid row-aligned non-skin background strips for `experiments/flicker_veto/veto.py` & D7."""
    if not isinstance(frame_output, Mapping):
        return []
    strips: List[Dict[str, Any]] = []
    for key in ("left_background", "right_background"):
        strip = frame_output.get(key)
        if isinstance(strip, Mapping) and strip.get("valid") is True:
            strips.append(dict(strip))
    return strips


def _sanitize_rgb_triplet(rgb: Any) -> Optional[List[float]]:
    if not isinstance(rgb, (list, tuple)) or len(rgb) < 3:
        return None
    vals = [_parse_float(rgb[0]), _parse_float(rgb[1]), _parse_float(rgb[2])]
    if any(v is None for v in vals):
        return None
    return [float(vals[0]), float(vals[1]), float(vals[2])]


def vision_roi_telemetry_payload(
    frame_output: Any,
    *,
    left_bg_rgb: Optional[Sequence[float]] = None,
    right_bg_rgb: Optional[Sequence[float]] = None,
) -> Dict[str, Any]:
    """Build a privacy-safe, coordinate-free, allow_nan=False metadata dict for capture IPC.

    Never exposes raw face bounding boxes or 76-point landmark coordinates; fails closed
    whenever Vision output, kinematics, or background strips are missing or non-finite.
    """
    if not isinstance(frame_output, Mapping):
        return {
            "enabled": True,
            "valid": False,
            "mode": "error",
            "status": "vision_error",
            "tracking_confidence": 0.0,
            "sequence_reset": False,
            "candidate_count": 0,
            "roi_valid": {
                "forehead_glabella": False,
                "left_cheek": False,
                "right_cheek": False,
            },
            "jaw_kinematics": None,
            "background_strips": {
                "valid_count": 0,
                "left_valid": False,
                "right_valid": False,
                "left_area_px": 0.0,
                "right_area_px": 0.0,
                "left_mean_rgb": None,
                "right_mean_rgb": None,
            },
        }

    raw_mode = frame_output.get("mode")
    mode = str(raw_mode) if isinstance(raw_mode, str) and raw_mode else "error"
    raw_status = frame_output.get("status")
    status = str(raw_status) if isinstance(raw_status, str) and raw_status else "vision_error"
    t_conf = _sanitize_confidence(frame_output.get("tracking_confidence"))
    tracking_confidence = float(t_conf) if t_conf is not None else 0.0
    sequence_reset = bool(frame_output.get("sequence_reset"))
    candidates = to_primary_face_lock_detections(frame_output)

    raw_valid = frame_output.get("valid") is True
    kin_out: Optional[Dict[str, Any]] = None
    if raw_valid:
        kin = frame_output.get("kinematics")
        if isinstance(kin, Mapping):
            jaw_aperture = _parse_float(kin.get("jaw_aperture"))
            mar = _parse_float(kin.get("mar"))
            lip_strain = _parse_float(kin.get("lip_strain"))
            brow_height = _parse_float(kin.get("brow_height"))
            iod = _parse_float(kin.get("interocular_distance_px"))
            roll_deg = _parse_float(kin.get("roll_deg"))
            yaw_deg = _parse_float(kin.get("yaw_deg"))
            pitch_deg = _parse_float(kin.get("pitch_deg"))
            d_jaw_raw = kin.get("d_jaw")
            d_jaw = _parse_float(d_jaw_raw) if d_jaw_raw is not None else None
            d_jaw_ok = (d_jaw_raw is None) or (d_jaw is not None)
            if (
                d_jaw_ok
                and jaw_aperture is not None
                and mar is not None
                and lip_strain is not None
                and brow_height is not None
                and iod is not None
                and iod > 0.0
                and roll_deg is not None
                and yaw_deg is not None
                and pitch_deg is not None
            ):
                kin_out = {
                    "jaw_aperture": jaw_aperture,
                    "mar": mar,
                    "lip_strain": lip_strain,
                    "d_jaw": d_jaw,
                    "brow_height": brow_height,
                    "interocular_distance_px": iod,
                    "roll_deg": roll_deg,
                    "yaw_deg": yaw_deg,
                    "pitch_deg": pitch_deg,
                }

    # Fail closed if valid==True was claimed without valid finite kinematics or at least one candidate.
    valid = raw_valid and (kin_out is not None) and (len(candidates) > 0)
    if raw_valid and not valid:
        status = "invalid_landmarks"
        kin_out = None

    def _roi_is_valid(key: str) -> bool:
        if not valid:
            return False
        roi = frame_output.get(key)
        return isinstance(roi, Mapping) and roi.get("valid") is True

    def _strip_metrics(key: str, rgb: Any) -> Tuple[bool, float, Optional[List[float]]]:
        if not valid:
            return False, 0.0, None
        strip = frame_output.get(key)
        if not isinstance(strip, Mapping) or strip.get("valid") is not True:
            return False, 0.0, None
        area = _parse_float(strip.get("area_px"))
        if area is None or area <= 0.0:
            return False, 0.0, None
        return True, area, _sanitize_rgb_triplet(rgb)

    left_ok, left_area, left_rgb = _strip_metrics("left_background", left_bg_rgb)
    right_ok, right_area, right_rgb = _strip_metrics("right_background", right_bg_rgb)

    return {
        "enabled": True,
        "valid": valid,
        "mode": mode,
        "status": status,
        "tracking_confidence": tracking_confidence,
        "sequence_reset": sequence_reset,
        "candidate_count": len(candidates),
        "roi_valid": {
            "forehead_glabella": _roi_is_valid("forehead_glabella"),
            "left_cheek": _roi_is_valid("left_cheek"),
            "right_cheek": _roi_is_valid("right_cheek"),
        },
        "jaw_kinematics": kin_out,
        "background_strips": {
            "valid_count": int(left_ok) + int(right_ok),
            "left_valid": left_ok,
            "right_valid": right_ok,
            "left_area_px": left_area,
            "right_area_px": right_area,
            "left_mean_rgb": left_rgb,
            "right_mean_rgb": right_rgb,
        },
    }
