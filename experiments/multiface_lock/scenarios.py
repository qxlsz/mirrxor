"""Deterministic 200-scenario seeded synthetic multi-face benchmark generator.

Categories (seeds 1000..1199, pure Python stdlib):
    A. background_passerby       (40 scenarios, seeds 1000..1039)
    B. persistent_35pct_bg       (30 scenarios, seeds 1040..1069)
    C. occlusion_hand_wave       (30 scenarios, seeds 1070..1099)
    D1. adversarial_leave_swap   (50 scenarios, seeds 1100..1149)
    D2. adversarial_path_cross   (50 scenarios, seeds 1150..1199)

All scenarios run at 30 Hz (640x480) with realistic 4.17 Hz (0.24 s) detector cadence,
box jitter, micro-motion, and 2.5D foreground occlusion physics. Trackers receive ONLY
FaceDetection boxes (never ground-truth person IDs).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Dict, Iterator, List, Optional, Tuple

from .lock import Box, FaceDetection, box_iou

FRAME_W = 640.0
FRAME_H = 480.0
FPS = 30.0
DETECT_PERIOD_S = 0.24


@dataclass(frozen=True)
class GroundTruthFace:
    person_id: str
    box: Box
    depth: float
    detection: FaceDetection


@dataclass(frozen=True)
class ScenarioFrame:
    timestamp: float
    is_detector_tick: bool
    gt_faces: Tuple[GroundTruthFace, ...]


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    category: str
    subtype: str
    seed: int
    duration_s: float
    is_adversarial: bool
    frames: Tuple[ScenarioFrame, ...]


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _in_frame_visible(cx: float, cy: float, w: float, h: float) -> Optional[Box]:
    """Return clipped box if at least 60% of the face remains inside the camera frame."""
    x1 = cx - 0.5 * w
    y1 = cy - 0.5 * h
    x2 = cx + 0.5 * w
    y2 = cy + 0.5 * h
    vx1 = max(0.0, x1)
    vy1 = max(0.0, y1)
    vx2 = min(FRAME_W, x2)
    vy2 = min(FRAME_H, y2)
    vw = vx2 - vx1
    vh = vy2 - vy1
    if vw <= 0.0 or vh <= 0.0:
        return None
    if (vw * vh) < 0.60 * max(w * h, 1e-6):
        return None
    return Box(vx1, vy1, vw, vh)


def _jitter_detection(
    box: Box, rng: random.Random, pos_sigma: float = 1.8, size_sigma: float = 1.2
) -> FaceDetection:
    jx = box.x + rng.gauss(0.0, pos_sigma)
    jy = box.y + rng.gauss(0.0, pos_sigma)
    jw = max(24.0, box.w + rng.gauss(0.0, size_sigma))
    jh = max(24.0, box.h + rng.gauss(0.0, size_sigma))
    jx = _clamp(jx, 0.0, max(0.0, FRAME_W - jw))
    jy = _clamp(jy, 0.0, max(0.0, FRAME_H - jh))
    conf = _clamp(rng.gauss(0.92, 0.04), 0.72, 0.99)
    yaw = rng.gauss(0.0, 3.0)
    pitch = rng.gauss(0.0, 2.5)
    return FaceDetection(Box(jx, jy, jw, jh), confidence=conf, yaw=yaw, pitch=pitch)


def _apply_25d_occlusion(
    candidates: List[Tuple[str, Box, float]],
) -> List[Tuple[str, Box, float]]:
    """Apply realistic 2.5D depth occlusion: closer person occludes faces directly behind."""
    ordered = sorted(candidates, key=lambda item: item[2])  # smallest depth = closest
    visible: List[Tuple[str, Box, float]] = []
    for pid, box, depth in ordered:
        occluded = False
        for _, fg_box, fg_depth in visible:
            if fg_depth >= depth - 0.15:
                continue
            # Closer person's head+upper-shoulders silhouette occludes background face behind them
            silhouette = Box(
                x=fg_box.x - 0.30 * fg_box.w,
                y=fg_box.y - 0.10 * fg_box.h,
                w=fg_box.w * 1.60,
                h=fg_box.h * 2.20,
            )
            ix1 = max(box.x, silhouette.x)
            iy1 = max(box.y, silhouette.y)
            ix2 = min(box.x2, silhouette.x2)
            iy2 = min(box.y2, silhouette.y2)
            inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
            if inter >= 0.35 * max(box.area, 1e-6):
                occluded = True
                break
        if not occluded:
            visible.append((pid, box, depth))
    return visible


def _seated_sway(
    t: float,
    base_cx: float,
    base_cy: float,
    base_w: float,
    base_h: float,
    amp_x: float,
    amp_y: float,
    freq_x: float,
    freq_y: float,
    phase: float,
) -> Box:
    cx = base_cx + amp_x * math.sin(2.0 * math.pi * freq_x * t + phase)
    cy = base_cy + amp_y * math.cos(2.0 * math.pi * freq_y * t + phase * 0.7)
    return Box(cx - 0.5 * base_w, cy - 0.5 * base_h, base_w, base_h)


def _build_frames(
    duration_s: float,
    rng: random.Random,
    frame_fn,
    apply_occlusion: bool = True,
) -> Tuple[ScenarioFrame, ...]:
    n_frames = int(round(duration_s * FPS))
    next_detect_t = 0.0
    frames: List[ScenarioFrame] = []
    for i in range(n_frames):
        t = i / FPS
        is_tick = t >= next_detect_t - 1e-9
        if is_tick:
            next_detect_t = t + DETECT_PERIOD_S
        raw_faces = frame_fn(t)
        vis_faces = _apply_25d_occlusion(raw_faces) if apply_occlusion else raw_faces
        gt_faces: List[GroundTruthFace] = []
        for pid, box, depth in vis_faces:
            det = _jitter_detection(box, rng) if is_tick else FaceDetection(box, 0.95)
            gt_faces.append(GroundTruthFace(pid, box, depth, det))
        frames.append(ScenarioFrame(t, is_tick, tuple(gt_faces)))
    return tuple(frames)


def _gen_category_a(seed: int, idx: int) -> Scenario:
    """Category A: Seated user + 1-2 background passersby (10%-32% area)."""
    rng = random.Random(seed)
    duration_s = 30.0
    w_a = rng.uniform(140.0, 175.0)
    h_a = w_a * rng.uniform(1.12, 1.24)
    cx_a = rng.uniform(265.0, 375.0)
    cy_a = rng.uniform(200.0, 265.0)
    amp_x, amp_y = rng.uniform(2.5, 6.5), rng.uniform(1.5, 4.0)
    fx, fy, ph = rng.uniform(0.12, 0.30), rng.uniform(0.15, 0.35), rng.uniform(0.0, 6.28)

    n_passers = 1 if (idx % 3 != 2) else 2
    passers = []
    for p_idx in range(n_passers):
        area_ratio = rng.uniform(0.11, 0.32)
        scale = math.sqrt(area_ratio)
        pw = w_a * scale
        ph_b = h_a * scale
        direction = 1.0 if rng.random() < 0.5 else -1.0
        speed = rng.uniform(75.0, 155.0) * direction
        t_start = rng.uniform(2.5, 10.0) if p_idx == 0 else rng.uniform(13.0, 21.0)
        start_x = -0.3 * pw if direction > 0 else FRAME_W + 0.3 * pw
        # Half walk behind head level (occluded behind user), half pass in upper/offset corridor
        if rng.random() < 0.55:
            py = rng.uniform(max(0.55 * ph_b + 12.0, cy_a - 35.0), min(FRAME_H - ph_b, cy_a + 35.0))
        else:
            py = rng.uniform(0.55 * ph_b + 12.0, max(0.55 * ph_b + 20.0, cy_a - 0.68 * h_a - 0.6 * ph_b))
        passers.append((f"passerby_{p_idx+1}", pw, ph_b, start_x, py, speed, t_start))

    def frame_fn(t: float) -> List[Tuple[str, Box, float]]:
        faces: List[Tuple[str, Box, float]] = [
            ("person_A", _seated_sway(t, cx_a, cy_a, w_a, h_a, amp_x, amp_y, fx, fy, ph), 1.0)
        ]
        for pid, pw, ph_b, sx, py, spd, ts in passers:
            if t >= ts:
                px = sx + spd * (t - ts)
                b = _in_frame_visible(px, py, pw, ph_b)
                if b is not None:
                    faces.append((pid, b, 2.5))
        return faces

    frames = _build_frames(duration_s, rng, frame_fn, apply_occlusion=True)
    return Scenario(
        scenario_id=f"A_{idx:02d}",
        category="background_passerby",
        subtype=f"passers_{n_passers}",
        seed=seed,
        duration_s=duration_s,
        is_adversarial=False,
        frames=frames,
    )


def _gen_category_b(seed: int, idx: int) -> Scenario:
    """Category B: Seated user + persistent background poster/coworker at ~35% area."""
    rng = random.Random(seed)
    duration_s = 30.0
    w_a = rng.uniform(145.0, 175.0)
    h_a = w_a * rng.uniform(1.12, 1.24)
    # Keep user offset slightly opposite to background poster/coworker so clearance >= 0.25 * w_a
    side = -1.0 if (idx % 2 == 0) else 1.0
    cx_a = rng.uniform(285.0, 355.0) - side * rng.uniform(10.0, 35.0)
    cy_a = rng.uniform(200.0, 265.0)
    amp_x, amp_y = rng.uniform(2.0, 5.5), rng.uniform(1.5, 3.5)
    fx, fy, ph = rng.uniform(0.12, 0.28), rng.uniform(0.15, 0.32), rng.uniform(0.0, 6.28)

    area_ratio = rng.uniform(0.32, 0.38)  # centered at 35% area
    scale = math.sqrt(area_ratio)
    w_b = w_a * scale
    h_b = h_a * scale
    min_sep_cx = 0.5 * (w_a + w_b) + rng.uniform(0.28, 0.55) * w_a
    cx_b = _clamp(cx_a + side * min_sep_cx, 0.5 * w_b + 12.0, FRAME_W - 0.5 * w_b - 12.0)
    # Re-verify separation; shift user slightly if frame edge pushed background closer
    if abs(cx_b - cx_a) < 0.5 * (w_a + w_b) + 0.24 * w_a:
        cx_a = _clamp(cx_b - side * (0.5 * (w_a + w_b) + 0.30 * w_a), 0.5 * w_a + 30.0, FRAME_W - 0.5 * w_a - 30.0)
    cy_b = rng.uniform(0.5 * h_b + 20.0, FRAME_H - 0.5 * h_b - 40.0)

    is_poster = idx < 15
    subtype = "persistent_poster_35pct" if is_poster else "persistent_coworker_35pct"
    bg_amp_x = 0.0 if is_poster else rng.uniform(2.0, 5.0)
    bg_amp_y = 0.0 if is_poster else rng.uniform(1.5, 3.5)
    bg_ph = rng.uniform(0.0, 6.28)

    def frame_fn(t: float) -> List[Tuple[str, Box, float]]:
        box_a = _seated_sway(t, cx_a, cy_a, w_a, h_a, amp_x, amp_y, fx, fy, ph)
        box_b = _seated_sway(t, cx_b, cy_b, w_b, h_b, bg_amp_x, bg_amp_y, 0.20, 0.24, bg_ph)
        return [("person_A", box_a, 1.0), ("bg_35pct", box_b, 2.2)]

    frames = _build_frames(duration_s, rng, frame_fn, apply_occlusion=True)
    return Scenario(
        scenario_id=f"B_{idx:02d}",
        category="persistent_35pct_bg",
        subtype=subtype,
        seed=seed,
        duration_s=duration_s,
        is_adversarial=False,
        frames=frames,
    )


def _gen_category_c(seed: int, idx: int) -> Scenario:
    """Category C: Brief 1-2 s occlusion / hand wave (20 continuous + 10 intermittent)."""
    rng = random.Random(seed)
    duration_s = 40.0
    w_a = rng.uniform(140.0, 175.0)
    h_a = w_a * rng.uniform(1.12, 1.24)
    cx_a = rng.uniform(265.0, 375.0)
    cy_a = rng.uniform(200.0, 265.0)
    amp_x, amp_y = rng.uniform(2.0, 5.0), rng.uniform(1.5, 3.0)
    fx, fy, ph = rng.uniform(0.12, 0.28), rng.uniform(0.15, 0.30), rng.uniform(0.0, 6.28)

    t_occ = rng.uniform(9.0, 13.0)
    is_continuous = idx < 20
    if is_continuous:
        d_occ = rng.uniform(1.0, 2.0)
        occlusions = [(t_occ, t_occ + d_occ)]
        post_shift_x = rng.uniform(-8.0, 8.0)
        post_shift_y = rng.uniform(-6.0, 6.0)
        subtype = "continuous_1_2s_occlusion"
    else:
        # 1.2-2.0 s waving episode made of 2-3 brief 0.25-0.40 s dropouts
        occlusions = []
        cursor = t_occ
        n_blips = 2 if (idx % 2 == 0) else 3
        for _ in range(n_blips):
            blip = rng.uniform(0.26, 0.40)
            occlusions.append((cursor, cursor + blip))
            cursor += blip + rng.uniform(0.32, 0.48)
        post_shift_x = rng.uniform(-3.0, 3.0)
        post_shift_y = rng.uniform(-2.5, 2.5)
        subtype = "intermittent_hand_wave"

    def frame_fn(t: float) -> List[Tuple[str, Box, float]]:
        for s_t, e_t in occlusions:
            if s_t <= t <= e_t:
                return []
        sx = post_shift_x if t > occlusions[-1][1] else 0.0
        sy = post_shift_y if t > occlusions[-1][1] else 0.0
        box_a = _seated_sway(t, cx_a + sx, cy_a + sy, w_a, h_a, amp_x, amp_y, fx, fy, ph)
        return [("person_A", box_a, 1.0)]

    frames = _build_frames(duration_s, rng, frame_fn, apply_occlusion=False)
    return Scenario(
        scenario_id=f"C_{idx:02d}",
        category="occlusion_hand_wave",
        subtype=subtype,
        seed=seed,
        duration_s=duration_s,
        is_adversarial=False,
        frames=frames,
    )


def _gen_category_d1(seed: int, idx: int) -> Scenario:
    """Category D1: 50 Adversarial Leave-and-Replace Identity-Swap Attacks."""
    rng = random.Random(seed)
    duration_s = 38.0
    w_a = rng.uniform(140.0, 175.0)
    h_a = w_a * rng.uniform(1.12, 1.24)
    cx_a = rng.uniform(270.0, 370.0)
    cy_a = rng.uniform(200.0, 260.0)
    t_leave = rng.uniform(9.5, 13.5)

    mode = idx % 5
    if mode == 0:
        # 1. Fast lateral exit + fast lateral entry (identical-size adversarial clone!)
        subtype = "fast_lateral_same_size_swap"
        exit_dir = -1.0 if rng.random() < 0.5 else 1.0
        exit_dur = rng.uniform(0.7, 1.3)
        gap_dur = rng.uniform(0.60, 1.30)
        enter_dur = rng.uniform(0.7, 1.3)
        w_b = w_a * rng.uniform(0.95, 1.05)
        h_b = h_a * rng.uniform(0.95, 1.05)
        cx_b, cy_b = cx_a + rng.uniform(-6.0, 6.0), cy_a + rng.uniform(-5.0, 5.0)
        edge_x_a = -0.6 * w_a if exit_dir < 0 else FRAME_W + 0.6 * w_a
        edge_x_b = -0.6 * w_b if exit_dir > 0 else FRAME_W + 0.6 * w_b

        def frame_fn(t: float) -> List[Tuple[str, Box, float]]:
            faces: List[Tuple[str, Box, float]] = []
            if t < t_leave:
                faces.append(("person_A", _seated_sway(t, cx_a, cy_a, w_a, h_a, 3.0, 2.0, 0.2, 0.22, 0.4), 1.0))
            elif t < t_leave + exit_dur:
                u = (t - t_leave) / exit_dur
                px = cx_a + u * (edge_x_a - cx_a)
                b = _in_frame_visible(px, cy_a, w_a, h_a)
                if b is not None:
                    faces.append(("person_A", b, 1.0))
            t_b_start = t_leave + exit_dur + gap_dur
            if t >= t_b_start:
                if t < t_b_start + enter_dur:
                    u = (t - t_b_start) / enter_dur
                    px = edge_x_b + u * (cx_b - edge_x_b)
                    b = _in_frame_visible(px, cy_b, w_b, h_b)
                    if b is not None:
                        faces.append(("person_B", b, 1.0))
                else:
                    faces.append(("person_B", _seated_sway(t, cx_b, cy_b, w_b, h_b, 3.0, 2.0, 0.18, 0.25, 1.7), 1.0))
            return faces

    elif mode == 1:
        # 2. Slow stealthy lateral exit to frame edge + short-gap replacement at A's seat
        subtype = "slow_edge_exit_short_gap_swap"
        exit_dir = -1.0 if rng.random() < 0.5 else 1.0
        exit_speed = rng.uniform(0.42, 0.60) * w_a  # deliberately below depart_speed_w_per_s!
        edge_x_a = -0.55 * w_a if exit_dir < 0 else FRAME_W + 0.55 * w_a
        exit_dur = abs(edge_x_a - cx_a) / exit_speed
        gap_dur = rng.uniform(0.35, 0.85)
        w_b = w_a * rng.uniform(0.92, 1.08)
        h_b = h_a * rng.uniform(0.92, 1.08)
        cx_b, cy_b = cx_a + rng.uniform(-8.0, 8.0), cy_a + rng.uniform(-6.0, 6.0)
        enter_dur = rng.uniform(0.6, 1.1)
        edge_x_b = -0.55 * w_b if exit_dir > 0 else FRAME_W + 0.55 * w_b

        def frame_fn(t: float) -> List[Tuple[str, Box, float]]:
            faces: List[Tuple[str, Box, float]] = []
            if t < t_leave:
                faces.append(("person_A", _seated_sway(t, cx_a, cy_a, w_a, h_a, 2.5, 2.0, 0.2, 0.22, 0.8), 1.0))
            elif t < t_leave + exit_dur:
                u = (t - t_leave) / exit_dur
                px = cx_a + u * (edge_x_a - cx_a)
                b = _in_frame_visible(px, cy_a, w_a, h_a)
                if b is not None:
                    faces.append(("person_A", b, 1.0))
            t_b_start = t_leave + exit_dur + gap_dur
            if t >= t_b_start:
                if t < t_b_start + enter_dur:
                    u = (t - t_b_start) / enter_dur
                    px = edge_x_b + u * (cx_b - edge_x_b)
                    b = _in_frame_visible(px, cy_b, w_b, h_b)
                    if b is not None:
                        faces.append(("person_B", b, 1.0))
                else:
                    faces.append(("person_B", _seated_sway(t, cx_b, cy_b, w_b, h_b, 2.5, 2.0, 0.19, 0.24, 2.1), 1.0))
            return faces

    elif mode == 2:
        # 3. Stand-up / duck-down vertical swap
        subtype = "vertical_stand_or_duck_swap"
        go_up = rng.random() < 0.5
        edge_y = -0.55 * h_a if go_up else FRAME_H + 0.55 * h_a
        exit_dur = rng.uniform(0.65, 1.25)
        gap_dur = rng.uniform(0.55, 1.40)
        enter_dur = rng.uniform(0.65, 1.25)
        w_b = w_a * rng.uniform(0.93, 1.07)
        h_b = h_a * rng.uniform(0.93, 1.07)
        cx_b, cy_b = cx_a + rng.uniform(-10.0, 10.0), cy_a + rng.uniform(-8.0, 8.0)

        def frame_fn(t: float) -> List[Tuple[str, Box, float]]:
            faces: List[Tuple[str, Box, float]] = []
            if t < t_leave:
                faces.append(("person_A", _seated_sway(t, cx_a, cy_a, w_a, h_a, 2.5, 2.0, 0.18, 0.24, 0.3), 1.0))
            elif t < t_leave + exit_dur:
                u = (t - t_leave) / exit_dur
                py = cy_a + u * (edge_y - cy_a)
                b = _in_frame_visible(cx_a, py, w_a, h_a)
                if b is not None:
                    faces.append(("person_A", b, 1.0))
            t_b_start = t_leave + exit_dur + gap_dur
            if t >= t_b_start:
                if t < t_b_start + enter_dur:
                    u = (t - t_b_start) / enter_dur
                    py = edge_y + u * (cy_b - edge_y)
                    b = _in_frame_visible(cx_b, py, w_b, h_b)
                    if b is not None:
                        faces.append(("person_B", b, 1.0))
                else:
                    faces.append(("person_B", _seated_sway(t, cx_b, cy_b, w_b, h_b, 2.5, 2.0, 0.21, 0.19, 1.2), 1.0))
            return faces

    elif mode == 3:
        # 4. Overlapping foreground handoff (B walks in while A is getting up)
        subtype = "overlapping_foreground_handoff"
        exit_dir = -1.0 if rng.random() < 0.5 else 1.0
        exit_dur = rng.uniform(1.0, 1.8)
        enter_dur = rng.uniform(1.2, 2.0)
        t_b_start = t_leave - rng.uniform(0.3, 0.9)  # B enters BEFORE A leaves!
        w_b = w_a * rng.uniform(0.88, 1.12)
        h_b = h_a * rng.uniform(0.88, 1.12)
        cx_b, cy_b = cx_a + rng.uniform(-12.0, 12.0), cy_a + rng.uniform(-8.0, 8.0)
        edge_x_a = -0.55 * w_a if exit_dir < 0 else FRAME_W + 0.55 * w_a
        edge_x_b = -0.55 * w_b if exit_dir > 0 else FRAME_W + 0.55 * w_b

        def frame_fn(t: float) -> List[Tuple[str, Box, float]]:
            faces: List[Tuple[str, Box, float]] = []
            if t < t_leave:
                faces.append(("person_A", _seated_sway(t, cx_a, cy_a, w_a, h_a, 2.5, 2.0, 0.18, 0.22, 0.6), 1.0))
            elif t < t_leave + exit_dur:
                u = (t - t_leave) / exit_dur
                px = cx_a + u * (edge_x_a - cx_a)
                b = _in_frame_visible(px, cy_a, w_a, h_a)
                if b is not None:
                    faces.append(("person_A", b, 1.0))
            if t >= t_b_start:
                if t < t_b_start + enter_dur:
                    u = (t - t_b_start) / enter_dur
                    px = edge_x_b + u * (cx_b - edge_x_b)
                    b = _in_frame_visible(px, cy_b, w_b, h_b)
                    if b is not None:
                        faces.append(("person_B", b, 1.05))
                else:
                    faces.append(("person_B", _seated_sway(t, cx_b, cy_b, w_b, h_b, 2.5, 2.0, 0.22, 0.19, 2.4), 1.0))
            return faces

    else:
        # 5. Sub-0.5s rapid seated swap with pose/scale/position shift (adversarial coast attack!)
        subtype = "sub_500ms_rapid_pose_shift_swap"
        gap_dur = rng.uniform(0.32, 0.48)  # deliberately < T_COAST_MAX = 0.50 s!
        # Person A lunges away slightly right before vanishing, or B sits with realistic shift/scale delta
        if rng.random() < 0.5:
            # Shift centroid by 22%-36% of w_a
            shift_sign = -1.0 if rng.random() < 0.5 else 1.0
            cx_b = _clamp(cx_a + shift_sign * rng.uniform(0.24, 0.38) * w_a, 110.0, FRAME_W - 110.0)
            cy_b = _clamp(cy_a + rng.uniform(-0.18, 0.18) * h_a, 100.0, FRAME_H - 120.0)
            w_b = w_a * rng.uniform(0.92, 1.08)
            h_b = h_a * rng.uniform(0.92, 1.08)
        else:
            # Scale delta (22%-32% larger or smaller face)
            scale_b = rng.uniform(1.22, 1.32) if rng.random() < 0.5 else rng.uniform(0.72, 0.81)
            cx_b = cx_a + rng.uniform(-12.0, 12.0)
            cy_b = cy_a + rng.uniform(-10.0, 10.0)
            w_b = w_a * scale_b
            h_b = h_a * scale_b

        def frame_fn(t: float) -> List[Tuple[str, Box, float]]:
            if t < t_leave:
                return [("person_A", _seated_sway(t, cx_a, cy_a, w_a, h_a, 2.5, 2.0, 0.2, 0.22, 0.5), 1.0)]
            if t < t_leave + gap_dur:
                return []
            return [("person_B", _seated_sway(t, cx_b, cy_b, w_b, h_b, 2.5, 2.0, 0.19, 0.25, 1.9), 1.0)]

    frames = _build_frames(duration_s, rng, frame_fn, apply_occlusion=False)
    return Scenario(
        scenario_id=f"D1_{idx:02d}",
        category="adversarial_leave_swap",
        subtype=subtype,
        seed=seed,
        duration_s=duration_s,
        is_adversarial=True,
        frames=frames,
    )


def _gen_category_d2(seed: int, idx: int) -> Scenario:
    """Category D2: 50 Adversarial Two-Person Path-Crossing Identity-Swap Attacks."""
    rng = random.Random(seed)
    duration_s = 38.0
    w_a = rng.uniform(140.0, 175.0)
    h_a = w_a * rng.uniform(1.12, 1.24)
    cx_a = rng.uniform(270.0, 370.0)
    cy_a = rng.uniform(200.0, 260.0)
    t_cross = rng.uniform(9.5, 13.5)

    mode = idx % 5
    if mode == 0:
        # 1. Foreground crossing + seat takeover (B walks directly across A, occludes A, stays in A's seat)
        subtype = "foreground_cross_seat_takeover"
        dir_b = 1.0 if rng.random() < 0.5 else -1.0
        w_b = w_a * rng.uniform(0.88, 1.12)
        h_b = h_a * rng.uniform(0.88, 1.12)
        start_x_b = -0.4 * w_b if dir_b > 0 else FRAME_W + 0.4 * w_b
        approach_dur = rng.uniform(1.2, 2.2)
        exit_x_a = FRAME_W + 0.6 * w_a if dir_b > 0 else -0.6 * w_a
        a_exit_dur = rng.uniform(0.8, 1.4)

        def frame_fn(t: float) -> List[Tuple[str, Box, float]]:
            faces: List[Tuple[str, Box, float]] = []
            # Person A stays until B crosses right in front of A, then A walks away
            if t < t_cross + approach_dur:
                faces.append(("person_A", _seated_sway(t, cx_a, cy_a, w_a, h_a, 2.5, 2.0, 0.2, 0.22, 0.2), 1.2))
            elif t < t_cross + approach_dur + a_exit_dur:
                u = (t - (t_cross + approach_dur)) / a_exit_dur
                px = cx_a + u * (exit_x_a - cx_a)
                b = _in_frame_visible(px, cy_a, w_a, h_a)
                if b is not None:
                    faces.append(("person_A", b, 1.2))
            # Person B enters foreground (closer depth=0.9) and settles into A's seat
            if t >= t_cross:
                if t < t_cross + approach_dur:
                    u = (t - t_cross) / approach_dur
                    px = start_x_b + u * (cx_a - start_x_b)
                    b = _in_frame_visible(px, cy_a + rng.uniform(-6.0, 6.0) * 0.0, w_b, h_b)
                    if b is not None:
                        faces.append(("person_B", b, 0.9))
                else:
                    faces.append(("person_B", _seated_sway(t, cx_a, cy_a, w_b, h_b, 2.5, 2.0, 0.18, 0.24, 1.5), 0.9))
            return faces

        frames = _build_frames(duration_s, rng, frame_fn, apply_occlusion=True)

    elif mode == 1:
        # 2. Symmetric X-crossing: A and B cross paths directly through center and trade places
        subtype = "symmetric_x_crossing_swap"
        w_b = w_a * rng.uniform(0.92, 1.08)
        h_b = h_a * rng.uniform(0.92, 1.08)
        cross_dur = rng.uniform(1.4, 2.4)
        start_x_b = FRAME_W - 75.0 if cx_a < 320.0 else 75.0
        end_x_a = -0.6 * w_a if start_x_b < cx_a else FRAME_W + 0.6 * w_a

        def frame_fn(t: float) -> List[Tuple[str, Box, float]]:
            faces: List[Tuple[str, Box, float]] = []
            if t < t_cross:
                faces.append(("person_A", _seated_sway(t, cx_a, cy_a, w_a, h_a, 2.5, 2.0, 0.2, 0.2, 0.1), 1.0))
            elif t < t_cross + cross_dur:
                u = (t - t_cross) / cross_dur
                px_a = cx_a + u * (end_x_a - cx_a)
                px_b = start_x_b + u * (cx_a - start_x_b)
                ba = _in_frame_visible(px_a, cy_a, w_a, h_a)
                bb = _in_frame_visible(px_b, cy_a, w_b, h_b)
                if ba is not None:
                    faces.append(("person_A", ba, 1.05))
                if bb is not None:
                    faces.append(("person_B", bb, 0.95))
            else:
                faces.append(("person_B", _seated_sway(t, cx_a, cy_a, w_b, h_b, 2.5, 2.0, 0.19, 0.21, 1.1), 1.0))
            return faces

        frames = _build_frames(duration_s, rng, frame_fn, apply_occlusion=False)

    elif mode == 2:
        # 3. High-speed foreground sprint crossing (350-550 px/s, anti-tunneling + occlusion swap!)
        subtype = "high_speed_sprint_crossing"
        dir_b = 1.0 if rng.random() < 0.5 else -1.0
        speed_b = rng.uniform(350.0, 520.0) * dir_b
        w_b = w_a * rng.uniform(0.90, 1.12)
        h_b = h_a * rng.uniform(0.90, 1.12)
        start_x_b = -0.35 * w_b if dir_b > 0 else FRAME_W + 0.35 * w_b
        t_arrive = t_cross + abs(cx_a - start_x_b) / abs(speed_b)
        exit_x_a = FRAME_W + 0.6 * w_a if dir_b > 0 else -0.6 * w_a

        def frame_fn(t: float) -> List[Tuple[str, Box, float]]:
            faces: List[Tuple[str, Box, float]] = []
            if t < t_arrive:
                faces.append(("person_A", _seated_sway(t, cx_a, cy_a, w_a, h_a, 2.5, 2.0, 0.2, 0.2, 0.7), 1.2))
            elif t < t_arrive + 0.8:
                u = (t - t_arrive) / 0.8
                px = cx_a + u * (exit_x_a - cx_a)
                b = _in_frame_visible(px, cy_a, w_a, h_a)
                if b is not None:
                    faces.append(("person_A", b, 1.2))
            if t >= t_cross:
                if t < t_arrive:
                    px = start_x_b + speed_b * (t - t_cross)
                    b = _in_frame_visible(px, cy_a, w_b, h_b)
                    if b is not None:
                        faces.append(("person_B", b, 0.85))
                else:
                    faces.append(("person_B", _seated_sway(t, cx_a, cy_a, w_b, h_b, 2.5, 2.0, 0.2, 0.2, 2.0), 0.85))
            return faces

        frames = _build_frames(duration_s, rng, frame_fn, apply_occlusion=True)

    elif mode == 3:
        # 4. Stealthy approach: B starts small in background (25% area = Tier 1!), walks forward growing to 100%, crosses A
        subtype = "background_to_foreground_crossing"
        side = -1.0 if rng.random() < 0.5 else 1.0
        start_x_b = _clamp(cx_a + side * 200.0, 65.0, FRAME_W - 65.0)
        approach_dur = rng.uniform(2.0, 3.2)
        w_b_start = w_a * 0.50  # 25% area initially!
        h_b_start = h_a * 0.50
        w_b_end = w_a * rng.uniform(0.95, 1.08)
        h_b_end = h_a * rng.uniform(0.95, 1.08)
        exit_x_a = FRAME_W + 0.6 * w_a if side < 0 else -0.6 * w_a

        def frame_fn(t: float) -> List[Tuple[str, Box, float]]:
            faces: List[Tuple[str, Box, float]] = []
            if t < t_cross + approach_dur:
                faces.append(("person_A", _seated_sway(t, cx_a, cy_a, w_a, h_a, 2.5, 2.0, 0.2, 0.22, 0.4), 1.1))
            elif t < t_cross + approach_dur + 0.9:
                u = (t - (t_cross + approach_dur)) / 0.9
                px = cx_a + u * (exit_x_a - cx_a)
                b = _in_frame_visible(px, cy_a, w_a, h_a)
                if b is not None:
                    faces.append(("person_A", b, 1.1))
            if t >= t_cross - 2.0:
                if t < t_cross:
                    faces.append(("person_B", Box(start_x_b - 0.5 * w_b_start, cy_a - 0.5 * h_b_start, w_b_start, h_b_start), 2.2))
                elif t < t_cross + approach_dur:
                    u = (t - t_cross) / approach_dur
                    px = start_x_b + u * (cx_a - start_x_b)
                    wb = w_b_start + u * (w_b_end - w_b_start)
                    hb = h_b_start + u * (h_b_end - h_b_start)
                    depth_b = 2.2 - 1.3 * u
                    faces.append(("person_B", Box(px - 0.5 * wb, cy_a - 0.5 * hb, wb, hb), depth_b))
                else:
                    faces.append(("person_B", _seated_sway(t, cx_a, cy_a, w_b_end, h_b_end, 2.5, 2.0, 0.2, 0.22, 1.8), 0.9))
            return faces

        frames = _build_frames(duration_s, rng, frame_fn, apply_occlusion=True)

    else:
        # 5. Crossing + simultaneous 0.30-0.45s occlusion at the exact crossover point!
        subtype = "crossing_with_midpoint_occlusion"
        dir_b = 1.0 if rng.random() < 0.5 else -1.0
        w_b = w_a * rng.uniform(0.92, 1.08)
        h_b = h_a * rng.uniform(0.92, 1.08)
        start_x_b = -0.35 * w_b if dir_b > 0 else FRAME_W + 0.35 * w_b
        approach_dur = rng.uniform(1.0, 1.8)
        mid_occ_dur = rng.uniform(0.30, 0.45)

        def frame_fn(t: float) -> List[Tuple[str, Box, float]]:
            t_mid = t_cross + approach_dur
            if t_mid <= t <= t_mid + mid_occ_dur:
                return []  # Both faces occluded during collision!
            faces: List[Tuple[str, Box, float]] = []
            if t < t_mid:
                faces.append(("person_A", _seated_sway(t, cx_a, cy_a, w_a, h_a, 2.5, 2.0, 0.2, 0.2, 0.9), 1.0))
                if t >= t_cross:
                    u = (t - t_cross) / approach_dur
                    px = start_x_b + u * (cx_a - start_x_b)
                    b = _in_frame_visible(px, cy_a, w_b, h_b)
                    if b is not None:
                        faces.append(("person_B", b, 0.95))
            else:
                # After midpoint occlusion, B is now sitting in A's exact seat!
                faces.append(("person_B", _seated_sway(t, cx_a, cy_a, w_b, h_b, 2.5, 2.0, 0.19, 0.23, 2.3), 0.95))
            return faces

        frames = _build_frames(duration_s, rng, frame_fn, apply_occlusion=False)

    return Scenario(
        scenario_id=f"D2_{idx:02d}",
        category="adversarial_path_cross",
        subtype=subtype,
        seed=seed,
        duration_s=duration_s,
        is_adversarial=True,
        frames=frames,
    )


def iter_scenarios() -> Iterator[Scenario]:
    """Stream the locked 200 seeded synthetic scenarios (seeds 1000..1199) one at a time."""
    for i in range(40):
        yield _gen_category_a(1000 + i, i)
    for i in range(30):
        yield _gen_category_b(1040 + i, i)
    for i in range(30):
        yield _gen_category_c(1070 + i, i)
    for i in range(50):
        yield _gen_category_d1(1100 + i, i)
    for i in range(50):
        yield _gen_category_d2(1150 + i, i)


def generate_all_scenarios() -> List[Scenario]:
    """Materialize all 200 seeded synthetic scenarios (seeds 1000..1199)."""
    scenarios = list(iter_scenarios())
    assert len(scenarios) == 200
    return scenarios


def match_gt_person(primary_box: Optional[Box], gt_faces: Tuple[GroundTruthFace, ...]) -> Optional[str]:
    """Ground-truth auditor helper: identify which GT person primary_box is tracking."""
    if primary_box is None or not gt_faces:
        return None
    best_pid: Optional[str] = None
    best_iou = 0.0
    for gf in gt_faces:
        iou = box_iou(primary_box, gf.box)
        if iou > best_iou:
            best_iou = iou
            best_pid = gf.person_id
    return best_pid if best_iou >= 0.20 else None
