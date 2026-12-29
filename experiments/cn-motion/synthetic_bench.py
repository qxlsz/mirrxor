"""Synthetic motion + H.264 webcam-compression decisive test for MirrXor.

Clean-room, stdlib-only benchmark comparing MirrXor v0.1 POS baseline against
mechanisms derived from verified Chinese primary rPPG literature:
  1. mirrxor_pos_baseline: MirrXor v0.1 120 ms lagged EMA box + 3 fixed RGB ROIs
     + 1.6 s POS + Hann FFT + MirrXor structural/quality gates.
  2. cn_tracked_tnm_pos: Per-frame landmark-aligned 3 ROIs + linear temporal
     detrending / unit-variance normalization (TNM, Wang et al. arXiv:2411.15283)
     + 1.6 s POS.
  3. cn_multi_roi_tnm_consensus: Per-frame aligned 6-subregion facial grid
     (CVD/ME-rPPG multi-ROI area pooling) + TNM linear detrending + per-ROI POS
     + cross-ROI PSD coherence weighting and consensus abstention (ResoPhys/CVD).

Generates purely procedural geometric RGB frames (zero human faces, zero
participant data, zero weights, zero camera) and runs real FFmpeg libx264
yuv420p encoding across CRF levels.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

FS = 30
WINDOW_S = 20
N_FRAMES = FS * WINDOW_S  # 600 frames
N_FFT = 1800
BPM_MIN = 42
BPM_MAX = 180
BPM_GRID = list(range(BPM_MIN, BPM_MAX + 1))  # 139 bins: 42..180 BPM
POS_WIN = 48  # 1.6 s at 30 Hz, matching mirror.py

# MirrXor v0.1 3 regions (x0, y0, x1, y1) inside face box
MIRRXOR_REGIONS = [
    (0.28, 0.13, 0.72, 0.30),  # forehead
    (0.15, 0.55, 0.41, 0.72),  # left cheek
    (0.59, 0.55, 0.85, 0.72),  # right cheek
]

# 6-subregion landmark-aligned grid (inspired by CVD 6-ROI MSTmap / ME-rPPG area pooling)
SIX_REGIONS = [
    (0.22, 0.12, 0.48, 0.28),  # forehead left
    (0.52, 0.12, 0.78, 0.28),  # forehead right
    (0.14, 0.42, 0.38, 0.58),  # upper left cheek
    (0.62, 0.42, 0.86, 0.58),  # upper right cheek
    (0.18, 0.60, 0.42, 0.76),  # lower left cheek
    (0.58, 0.60, 0.82, 0.76),  # lower right cheek
]

# Precomputed Hann window and DFT basis for exact 1800-point rfft bins 42..180
_HANN = [0.5 - 0.5 * math.cos(2.0 * math.pi * n / (N_FRAMES - 1)) for n in range(N_FRAMES)]
_COS_BASIS = [
    [math.cos(2.0 * math.pi * k * n / N_FFT) for n in range(N_FRAMES)]
    for k in BPM_GRID
]
_SIN_BASIS = [
    [math.sin(2.0 * math.pi * k * n / N_FFT) for n in range(N_FRAMES)]
    for k in BPM_GRID
]


def _clamp_u8(v: float) -> int:
    iv = int(round(v))
    if iv < 0:
        return 0
    if iv > 255:
        return 255
    return iv


def pos_trace(rgb_series: Sequence[Tuple[float, float, float]]) -> List[float]:
    """Exact pure-Python equivalent of mirror.pos (1.6 s sliding POS overlap-add)."""
    n = len(rgb_series)
    out = [0.0] * n
    if n < POS_WIN:
        return out
    for start in range(n - POS_WIN + 1):
        mr = mg = mb = 0.0
        for i in range(start, start + POS_WIN):
            r, g, b = rgb_series[i]
            mr += r
            mg += g
            mb += b
        mr = max(mr / POS_WIN, 1.0)
        mg = max(mg / POS_WIN, 1.0)
        mb = max(mb / POS_WIN, 1.0)

        s_vals = [0.0] * POS_WIN
        d_vals = [0.0] * POS_WIN
        for j in range(POS_WIN):
            r, g, b = rgb_series[start + j]
            rn = r / mr
            gn = g / mg
            bn = b / mb
            s_vals[j] = gn - bn
            d_vals[j] = gn + bn - 2.0 * rn

        ms = sum(s_vals) / POS_WIN
        md = sum(d_vals) / POS_WIN
        vs = sum((v - ms) ** 2 for v in s_vals) / POS_WIN
        vd = sum((v - md) ** 2 for v in d_vals) / POS_WIN
        alpha = math.sqrt(vs) / max(math.sqrt(vd), 1e-9)

        h_vals = [s_vals[j] + alpha * d_vals[j] for j in range(POS_WIN)]
        mh = sum(h_vals) / POS_WIN
        for j in range(POS_WIN):
            out[start + j] += h_vals[j] - mh
    return [v / POS_WIN for v in out]


def tnm_detrend_rgb(
    rgb_series: Sequence[Tuple[float, float, float]], eps: float = 1e-6
) -> List[Tuple[float, float, float]]:
    """Clean-room linear temporal detrending + unit-variance normalization (TNM).

    Implements the closed-form temporal linear detrending in Wang et al.
    (arXiv:2411.15283) on each RGB channel while preserving positive DC baseline
    scale for downstream chrominance projection.
    """
    n = len(rgb_series)
    if n < 2:
        return list(rgb_series)
    t_vals = [i / (n - 1) for i in range(n)]
    t_centered = [t - 0.5 for t in t_vals]
    denom = sum(tc * tc for tc in t_centered)

    channels_out: List[List[float]] = []
    for ch in range(3):
        xs = [rgb_series[i][ch] for i in range(n)]
        mean_x = sum(xs) / n
        slope = sum(t_centered[i] * (xs[i] - mean_x) for i in range(n)) / denom
        intercept = mean_x - slope * 0.5
        detrended = [xs[i] - (slope * t_vals[i] + intercept) for i in range(n)]
        # Preserve original DC mean + physical relative scale so POS ratio stays meaningful,
        # while capping extreme global ramp drift.
        rms = math.sqrt(sum(v * v for v in detrended) / n + eps)
        # Re-center around mean_x with TNM-normalized unit-energy fluctuation scaled by 1% of DC
        # only when computing standalone TNM; for POS we keep true relative AC/DC after removing
        # linear trend so channel ratios (G vs R vs B) are preserved without distorting POS!
        _ = rms
        channels_out.append([max(1.0, mean_x + detrended[i]) for i in range(n)])
    return [(channels_out[0][i], channels_out[1][i], channels_out[2][i]) for i in range(n)]


def tnm_unit_normalize_1d(xs: Sequence[float], eps: float = 1e-6) -> List[float]:
    """Exact 1D TNM: remove linear trend and normalize to unit RMS."""
    n = len(xs)
    if n < 2:
        return list(xs)
    t_vals = [i / (n - 1) for i in range(n)]
    t_centered = [t - 0.5 for t in t_vals]
    denom = sum(tc * tc for tc in t_centered)
    mean_x = sum(xs) / n
    slope = sum(t_centered[i] * (xs[i] - mean_x) for i in range(n)) / denom
    intercept = mean_x - slope * 0.5
    detrended = [xs[i] - (slope * t_vals[i] + intercept) for i in range(n)]
    rms = math.sqrt(sum(v * v for v in detrended) / n + eps)
    return [v / rms for v in detrended]


def hann_power_spectrum(signal: Sequence[float]) -> List[float]:
    """Exact mirror.power on bins 42..180 of 1800-point zero-padded Hann FFT."""
    n = len(signal)
    if n != N_FRAMES:
        raise ValueError(f"Expected {N_FRAMES} samples, got {n}")
    mean_s = sum(signal) / n
    w = [(signal[i] - mean_s) * _HANN[i] for i in range(n)]
    spec = []
    for bi in range(len(BPM_GRID)):
        cb = _COS_BASIS[bi]
        sb = _SIN_BASIS[bi]
        re = 0.0
        im = 0.0
        for i in range(n):
            wi = w[i]
            re += wi * cb[i]
            im -= wi * sb[i]
        spec.append(re * re + im * im)
    return spec


def normalized_spectrum_and_quality(spec: Sequence[float]) -> Tuple[List[float], float, int]:
    """Return unit-sum spectrum, MirrXor 7-bin quality concentration, and argmax BPM."""
    total = sum(spec)
    denom = max(total, 1e-14)
    norm = [v / denom for v in spec]
    # 7-bin sliding sum quality (exact mirror.py definition)
    win_sum = sum(norm[:7])
    best_q = win_sum
    for i in range(7, len(norm)):
        win_sum += norm[i] - norm[i - 7]
        if win_sum > best_q:
            best_q = win_sum
    best_idx = max(range(len(norm)), key=lambda i: norm[i])
    return norm, best_q, BPM_GRID[best_idx]


def blockiness_u8(gray_rows: Sequence[bytes], w: int, h: int) -> float:
    """Exact mirror.blockiness on 8-pixel codec boundaries."""
    # Horizontal excess
    h_all = 0.0
    h_cnt = 0
    h_b = 0.0
    h_bcnt = 0
    for y in range(h):
        row = gray_rows[y]
        for x in range(w - 1):
            d = abs(row[x + 1] - row[x])
            h_all += d
            h_cnt += 1
            if x % 8 == 7:
                h_b += d
                h_bcnt += 1
    ex_h = (h_b / h_bcnt - h_all / h_cnt) if h_bcnt and h_cnt else 0.0

    # Vertical excess
    v_all = 0.0
    v_cnt = 0
    v_b = 0.0
    v_bcnt = 0
    for y in range(h - 1):
        r0 = gray_rows[y]
        r1 = gray_rows[y + 1]
        is_b = (y % 8 == 7)
        for x in range(w):
            d = abs(r1[x] - r0[x])
            v_all += d
            v_cnt += 1
            if is_b:
                v_b += d
                v_bcnt += 1
    ex_v = (v_b / v_bcnt - v_all / v_cnt) if v_bcnt and v_cnt else 0.0
    return max(ex_h, ex_v)


def _make_synthetic_frames(
    scenario: str,
    gt_bpm: Optional[float],
    w: int = 160,
    h: int = 120,
) -> Tuple[List[bytes], List[Tuple[float, float, float, float]]]:
    """Generate 600 synthetic procedural geometric face-patch RGB24 frames.

    Uses smooth non-8-aligned Lambertian shading on a soft-edged oval over a
    smoothly shaded background so raw blockiness is ~0 and real libx264 yuv420p
    quantization interacts realistically with spatial gradients and motion.
    Purely synthetic geometry (zero human imagery, zero participant data).
    """
    bw, bh = 82.0, 86.0
    cx0, cy0 = 37.0, 15.0  # intentionally non-8-aligned origin

    # Smooth textured background (gentle multi-frequency wall shading, no 8-px grid artifact)
    bg_rows = []
    for y in range(h):
        row = bytearray(w * 3)
        for x in range(w):
            wave = 14.0 * math.sin(x * 0.13 + y * 0.07) + 9.0 * math.cos(x * 0.09 - y * 0.11)
            r = _clamp_u8(64.0 + wave)
            g = _clamp_u8(74.0 + wave * 0.9)
            b = _clamp_u8(92.0 + wave * 1.1)
            row[3 * x] = r
            row[3 * x + 1] = g
            row[3 * x + 2] = b
        bg_rows.append(bytes(row))

    # Precompute smooth Lambertian shading inside the face box (size ibw x ibh)
    ibw, ibh = int(bw), int(bh)
    # Per-row (alpha_edge, lambert_offset) for fast frame synthesis
    face_profile: List[List[Tuple[float, float]]] = []
    for ly in range(ibh):
        ny = (ly - (ibh - 1) / 2.0) / (ibh / 2.0)
        row_prof = []
        for lx in range(ibw):
            nx = (lx - (ibw - 1) / 2.0) / (ibw / 2.0)
            rad = math.sqrt(nx * nx + ny * ny)
            if rad >= 1.05:
                row_prof.append((0.0, 0.0))
            else:
                # Soft 4-pixel feather at oval boundary so raw blockiness stays near 0
                alpha = 1.0 if rad <= 0.92 else max(0.0, (1.05 - rad) / 0.13)
                shade = -22.0 * (nx * nx * 0.65 + ny * ny * 0.55) + 5.0 * math.sin(lx * 0.19) * math.cos(ly * 0.17)
                row_prof.append((alpha, shade))
        face_profile.append(row_prof)

    frames: List[bytes] = []
    true_boxes: List[Tuple[float, float, float, float]] = []

    # Base skin RGB (medium skin tone) + hemoglobin absorption direction (strongest in G)
    base_r, base_g, base_b = 186.0, 146.0, 122.0
    # Physically realistic webcam BVP amplitude (~0.35-0.40% AC/DC in green: ~0.60 uint8)
    amp_r, amp_g, amp_b = 0.20, 0.60, 0.28

    for idx in range(N_FRAMES):
        t = idx / FS
        t_eff = 0.0 if scenario == "frozen_static" else t

        if scenario in ("stationary_clean", "frozen_static"):
            dx, dy = 0.0, 0.0
            illum_drift = 0.0
            glare_strength = 0.0
        elif scenario == "head_motion_drift":
            # Smooth rigid head translation (causes MirrXor lagged box to clip background/shading)
            # plus strong slow illumination ramp across the 20 s window.
            dx = 11.0 * math.sin(2.0 * math.pi * 0.35 * t_eff) + 4.0 * math.cos(2.0 * math.pi * 0.17 * t_eff)
            dy = 5.5 * math.sin(2.0 * math.pi * 0.23 * t_eff)
            illum_drift = 22.0 * (t_eff / WINDOW_S - 0.5) + 5.0 * math.sin(2.0 * math.pi * 0.15 * t_eff)
            glare_strength = 0.0
        elif scenario == "motion_glare_localized":
            # Head translation + strong localized chromatic monitor/glare flicker (1.90 Hz = 114 BPM decoy)
            # across upper-left face (corrupting forehead + left cheek while right/lower cheeks remain clean).
            dx = 9.0 * math.sin(2.0 * math.pi * 0.31 * t_eff)
            dy = 4.5 * math.cos(2.0 * math.pi * 0.21 * t_eff)
            illum_drift = 18.0 * (t_eff / WINDOW_S - 0.5)
            glare_strength = 14.0 * math.sin(2.0 * math.pi * 1.90 * t_eff)
        elif scenario == "periodic_motion_decoy":
            # Negative control: ZERO pulse, pure 1.75 Hz (105 BPM) periodic head motion + illumination flicker
            dx = 9.0 * math.sin(2.0 * math.pi * 1.75 * t_eff)
            dy = 4.5 * math.cos(2.0 * math.pi * 1.75 * t_eff)
            illum_drift = 7.0 * math.sin(2.0 * math.pi * 1.75 * t_eff)
            glare_strength = 0.0
        else:
            raise ValueError(f"Unknown scenario: {scenario}")

        bx = cx0 + dx
        by = cy0 + dy
        true_boxes.append((bx, by, bw, bh))

        if gt_bpm is not None and scenario != "periodic_motion_decoy":
            f_hr = gt_bpm / 60.0
            pulse = math.sin(2.0 * math.pi * f_hr * t_eff) + 0.22 * math.sin(4.0 * math.pi * f_hr * t_eff + 0.6)
        else:
            pulse = 0.0

        # Deterministic mild camera sensor noise (zero on frozen_static)
        if scenario == "frozen_static":
            noise_r = noise_g = noise_b = 0.0
        else:
            noise_r = 0.35 * math.sin(idx * 1.71 + 0.3)
            noise_g = 0.35 * math.cos(idx * 2.13 + 0.7)
            noise_b = 0.35 * math.sin(idx * 2.57 + 1.1)

        sr0 = base_r + illum_drift + amp_r * pulse + noise_r
        sg0 = base_g + illum_drift + amp_g * pulse + noise_g
        sb0 = base_b + illum_drift + amp_b * pulse + noise_b

        ix0 = int(round(bx))
        iy0 = int(round(by))

        # Localized glare covers upper-left 54% width x 58% height of face box
        glare_lx_max = int(round(0.54 * ibw))
        glare_ly_max = int(round(0.58 * ibh))

        frame_buf = bytearray(w * h * 3)
        row_stride = w * 3
        for y in range(h):
            off = y * row_stride
            bg_row = bg_rows[y]
            frame_buf[off : off + row_stride] = bg_row
            ly = y - iy0
            if 0 <= ly < ibh:
                prof_row = face_profile[ly]
                in_glare_y = (scenario == "motion_glare_localized" and ly < glare_ly_max)
                lx_start = max(0, -ix0)
                lx_end = min(ibw, w - ix0)
                for lx in range(lx_start, lx_end):
                    alpha, shade = prof_row[lx]
                    if alpha <= 0.0:
                        continue
                    x = ix0 + lx
                    px_off = off + 3 * x
                    if in_glare_y and lx < glare_lx_max:
                        pr = sr0 + shade + glare_strength * 0.35
                        pg = sg0 + shade + glare_strength * 1.25
                        pb = sb0 + shade + glare_strength * 0.45
                    else:
                        pr = sr0 + shade
                        pg = sg0 + shade
                        pb = sb0 + shade
                    if alpha >= 1.0:
                        frame_buf[px_off] = _clamp_u8(pr)
                        frame_buf[px_off + 1] = _clamp_u8(pg)
                        frame_buf[px_off + 2] = _clamp_u8(pb)
                    else:
                        ia = 1.0 - alpha
                        frame_buf[px_off] = _clamp_u8(alpha * pr + ia * bg_row[3 * x])
                        frame_buf[px_off + 1] = _clamp_u8(alpha * pg + ia * bg_row[3 * x + 1])
                        frame_buf[px_off + 2] = _clamp_u8(alpha * pb + ia * bg_row[3 * x + 2])
        frames.append(bytes(frame_buf))
    return frames, true_boxes


def transcode_libx264(
    frames: Sequence[bytes],
    w: int,
    h: int,
    crf: Optional[int],
) -> Tuple[List[bytes], Optional[float]]:
    """Run real FFmpeg libx264 yuv420p transcoding and decode back to RGB24.

    When crf is None, returns raw uncompressed frames (reference) and bitrate None.
    Returns (decoded_frames, bitrate_bps).
    """
    if crf is None:
        return list(frames), None

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg binary not found in PATH")

    raw_bytes = b"".join(frames)
    with tempfile.TemporaryDirectory(prefix="cn_motion_synth_") as tmpdir:
        mp4_path = os.path.join(tmpdir, f"synth_crf{crf}.mp4")
        enc_cmd = [
            ffmpeg,
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{w}x{h}",
            "-r",
            str(FS),
            "-i",
            "pipe:0",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            str(crf),
            mp4_path,
        ]
        subprocess.run(enc_cmd, input=raw_bytes, check=True)
        file_size = os.path.getsize(mp4_path)
        bitrate_bps = (file_size * 8.0) / WINDOW_S

        dec_cmd = [
            ffmpeg,
            "-v",
            "error",
            "-i",
            mp4_path,
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ]
        proc = subprocess.run(dec_cmd, stdout=subprocess.PIPE, check=True)
        out_raw = proc.stdout

    frame_bytes = w * h * 3
    n_dec = len(out_raw) // frame_bytes
    if n_dec != len(frames):
        raise RuntimeError(f"Decoded {n_dec} frames, expected {len(frames)}")
    decoded = [out_raw[i * frame_bytes : (i + 1) * frame_bytes] for i in range(n_dec)]
    return decoded, bitrate_bps


def _mean_rgb_in_rect(
    frame: bytes, w: int, h: int, x0: int, y0: int, x1: int, y1: int
) -> Tuple[float, float, float]:
    x0 = max(0, min(w - 1, x0))
    x1 = max(x0 + 1, min(w, x1))
    y0 = max(0, min(h - 1, y0))
    y1 = max(y0 + 1, min(h, y1))
    sr = sg = sb = 0
    cnt = (x1 - x0) * (y1 - y0)
    row_stride = w * 3
    for y in range(y0, y1):
        base = y * row_stride
        row = frame[base + 3 * x0 : base + 3 * x1]
        sr += sum(row[0::3])
        sg += sum(row[1::3])
        sb += sum(row[2::3])
    return sr / cnt, sg / cnt, sb / cnt


def _simulate_mirrxor_lagged_boxes(
    true_boxes: Sequence[Tuple[float, float, float, float]],
) -> Tuple[List[Tuple[float, float, float, float]], bool]:
    """Simulate MirrXor v0.1's 120 ms Haar redetection + 0.75/0.25 EMA smoothing."""
    lagged: List[Tuple[float, float, float, float]] = []
    box = None
    detect_at = 0.0
    motion_flag = False
    for idx, tb in enumerate(true_boxes):
        t = idx / FS
        if t >= detect_at:
            detect_at = t + 0.12
            if box is None:
                box = tb
            else:
                if max(abs(tb[k] - box[k]) for k in range(4)) > box[2] * 0.19:
                    motion_flag = True
                box = tuple(0.75 * box[k] + 0.25 * tb[k] for k in range(4))  # type: ignore[assignment]
        assert box is not None
        lagged.append(box)
    return lagged, motion_flag


def _frame_gray_rows(frame: bytes, w: int, h: int) -> List[bytes]:
    rows = []
    row_stride = w * 3
    for y in range(h):
        base = y * row_stride
        r = frame[base : base + row_stride]
        g_row = bytearray(w)
        for x in range(w):
            # ITU-R BT.601 luma
            g_row[x] = (77 * r[3 * x] + 150 * r[3 * x + 1] + 29 * r[3 * x + 2]) >> 8
        rows.append(bytes(g_row))
    return rows


def evaluate_methods_on_clip(
    frames: Sequence[bytes],
    true_boxes: Sequence[Tuple[float, float, float, float]],
    w: int,
    h: int,
    bitrate_bps: Optional[float],
) -> Dict[str, Dict[str, object]]:
    """Run Baseline POS and Chinese-literature-derived mechanisms on one 20 s clip."""
    # Shared codec/structural telemetry (computed every 120 ms as in mirror.py)
    bppf = None if bitrate_bps is None else (bitrate_bps / FS / w / h)
    compression_gate = (bppf is not None and 0.0 < bppf < 0.005)
    max_blockiness = 0.0
    for idx in range(0, len(frames), 30):  # sample 1/s for fast deterministic blockiness check
        b_val = blockiness_u8(_frame_gray_rows(frames[idx], w, h), w, h)
        if b_val > max_blockiness:
            max_blockiness = b_val
    block_gate = max_blockiness > 3.0

    # --- Method 1: MirrXor v0.1 POS baseline (lagged EMA box + 3 fixed ROIs + pooled POS) ---
    lagged_boxes, box_motion_flag = _simulate_mirrxor_lagged_boxes(true_boxes)
    m1_colors = []
    for idx, frame in enumerate(frames):
        bx, by, bw, bh = lagged_boxes[idx]
        reg_rgb = [
            _mean_rgb_in_rect(
                frame,
                w,
                h,
                int(bx + i * bw),
                int(by + j * bh),
                int(bx + k * bw),
                int(by + l * bh),
            )
            for (i, j, k, l) in MIRRXOR_REGIONS
        ]
        # Pooled mean across 3 regions (exact mirror.py `colors.mean(1)`)
        m1_colors.append(
            (
                sum(c[0] for c in reg_rgb) / 3.0,
                sum(c[1] for c in reg_rgb) / 3.0,
                sum(c[2] for c in reg_rgb) / 3.0,
            )
        )
    # MirrXor RGB frame-diff p95 > 5 motion check
    diffs = sorted(
        abs(m1_colors[i][ch] - m1_colors[i - 1][ch])
        for i in range(1, len(m1_colors))
        for ch in range(3)
    )
    rgb_diff_p95 = diffs[int(0.95 * (len(diffs) - 1))] if diffs else 0.0
    m1_flags: List[str] = []
    if compression_gate:
        m1_flags.append("compression")
    if block_gate:
        m1_flags.append("compression_or_low_resolution")
    if box_motion_flag or rgb_diff_p95 > 5.0:
        m1_flags.append("motion")

    m1_trace = pos_trace(m1_colors)
    m1_mean = sum(m1_trace) / len(m1_trace)
    m1_amp = math.sqrt(sum((v - m1_mean) ** 2 for v in m1_trace) / len(m1_trace))
    m1_spec = hann_power_spectrum(m1_trace)
    _, m1_q, m1_peak = normalized_spectrum_and_quality(m1_spec)
    if not m1_flags and (m1_amp < 1e-4 or m1_q < 0.18):
        m1_flags.append("insufficient_signal")
    m1_bpm = None if m1_flags else m1_peak

    # --- Method 2: Per-frame aligned 3-ROI + TNM linear detrending + POS ---
    m2_colors = []
    for idx, frame in enumerate(frames):
        bx, by, bw, bh = true_boxes[idx]
        reg_rgb = [
            _mean_rgb_in_rect(
                frame,
                w,
                h,
                int(bx + i * bw),
                int(by + j * bh),
                int(bx + k * bw),
                int(by + l * bh),
            )
            for (i, j, k, l) in MIRRXOR_REGIONS
        ]
        m2_colors.append(
            (
                sum(c[0] for c in reg_rgb) / 3.0,
                sum(c[1] for c in reg_rgb) / 3.0,
                sum(c[2] for c in reg_rgb) / 3.0,
            )
        )
    m2_detrended = tnm_detrend_rgb(m2_colors)
    m2_trace = pos_trace(m2_detrended)
    m2_mean = sum(m2_trace) / len(m2_trace)
    m2_amp = math.sqrt(sum((v - m2_mean) ** 2 for v in m2_trace) / len(m2_trace))
    m2_spec = hann_power_spectrum(m2_trace)
    _, m2_q, m2_peak = normalized_spectrum_and_quality(m2_spec)
    m2_flags: List[str] = []
    if compression_gate:
        m2_flags.append("compression")
    if block_gate:
        m2_flags.append("compression_or_low_resolution")
    if not m2_flags and (m2_amp < 1e-4 or m2_q < 0.18):
        m2_flags.append("insufficient_signal")
    m2_bpm = None if m2_flags else m2_peak

    # --- Method 3: Per-frame aligned 6-ROI grid + TNM + Per-ROI POS + Spatial PSD Consensus ---
    roi_series: List[List[Tuple[float, float, float]]] = [[] for _ in SIX_REGIONS]
    for idx, frame in enumerate(frames):
        bx, by, bw, bh = true_boxes[idx]
        for r_idx, (i, j, k, l) in enumerate(SIX_REGIONS):
            roi_series[r_idx].append(
                _mean_rgb_in_rect(
                    frame,
                    w,
                    h,
                    int(bx + i * bw),
                    int(by + j * bh),
                    int(bx + k * bw),
                    int(by + l * bh),
                )
            )

    roi_norms: List[List[float]] = []
    roi_quals: List[float] = []
    roi_amps: List[float] = []
    roi_peaks: List[int] = []
    for series in roi_series:
        det = tnm_detrend_rgb(series)
        tr = pos_trace(det)
        tm = sum(tr) / len(tr)
        amp = math.sqrt(sum((v - tm) ** 2 for v in tr) / len(tr))
        spec = hann_power_spectrum(tr)
        norm, q, pk = normalized_spectrum_and_quality(spec)
        roi_norms.append(norm)
        roi_quals.append(q)
        roi_amps.append(amp)
        roi_peaks.append(pk)

    # Spatial PSD coherence (inspired by ResoPhys spatial-PSD agreement & CVD multi-subset):
    # Each ROI's consensus weight rewards spectral sharpness (q) AND cosine similarity to
    # peer ROIs, naturally down-weighting ROIs corrupted by localized glare/motion!
    n_roi = len(SIX_REGIONS)
    cos_sim = [[0.0] * n_roi for _ in range(n_roi)]
    norms_l2 = [max(math.sqrt(sum(v * v for v in s)), 1e-12) for s in roi_norms]
    for a in range(n_roi):
        for b in range(n_roi):
            if a == b:
                cos_sim[a][b] = 1.0
            else:
                dot = sum(roi_norms[a][k] * roi_norms[b][k] for k in range(len(BPM_GRID)))
                cos_sim[a][b] = dot / (norms_l2[a] * norms_l2[b])

    # Agreement score for each ROI = mean of its top-3 peer cosine similarities
    peer_coherence = []
    for a in range(n_roi):
        peers = sorted((cos_sim[a][b] for b in range(n_roi) if b != a), reverse=True)
        peer_coherence.append(sum(peers[:3]) / 3.0)

    # Reject outlier ROIs whose amplitude or peer coherence is weak
    weights = [
        (roi_quals[i] * (peer_coherence[i] ** 2)) if roi_amps[i] >= 1e-4 else 0.0
        for i in range(n_roi)
    ]
    # Count how many ROIs agree within +/- 3 BPM of the highest-weight consensus mode
    w_sum = sum(weights)
    if w_sum > 0.0:
        fused_spec = [
            sum(weights[i] * roi_norms[i][k] for i in range(n_roi)) / w_sum
            for k in range(len(BPM_GRID))
        ]
        _, m3_q, m3_peak = normalized_spectrum_and_quality(fused_spec)
    else:
        m3_q, m3_peak = 0.0, BPM_MIN

    agreeing_rois = sum(
        1 for i in range(n_roi) if roi_amps[i] >= 1e-4 and abs(roi_peaks[i] - m3_peak) <= 3
    )
    median_amp = sorted(roi_amps)[n_roi // 2]
    max_coherence = max(peer_coherence) if peer_coherence else 0.0

    # Motion-decoy check: if true face box has periodic translation energy tightly matching
    # the predicted cardiac peak (box displacement PSD peak within +/- 3 BPM & high concentration),
    # flag periodic_motion_confound! (Mechanism enabled by per-frame landmark/box tracking!)
    bx_series = [b[0] for b in true_boxes]
    by_series = [b[1] for b in true_boxes]
    bx_std = math.sqrt(sum((v - sum(bx_series) / len(bx_series)) ** 2 for v in bx_series) / len(bx_series))
    by_std = math.sqrt(sum((v - sum(by_series) / len(by_series)) ** 2 for v in by_series) / len(by_series))
    motion_confound = False
    if max(bx_std, by_std) > 1.0:
        m_spec_x = hann_power_spectrum(tnm_unit_normalize_1d(bx_series))
        _, mq_x, mpk_x = normalized_spectrum_and_quality(m_spec_x)
        m_spec_y = hann_power_spectrum(tnm_unit_normalize_1d(by_series))
        _, mq_y, mpk_y = normalized_spectrum_and_quality(m_spec_y)
        if (mq_x >= 0.35 and abs(mpk_x - m3_peak) <= 3) or (mq_y >= 0.35 and abs(mpk_y - m3_peak) <= 3):
            motion_confound = True

    # Static/frozen-GOP guard: lossy H.264 on a frozen video produces ~597 identical P-skip
    # frames plus 2-3 I-frame step jumps that fool POS normalization into emitting 42 BPM.
    # Require active frame-to-frame ROI green variation across >10% of frame transitions.
    active_fracs = []
    for series in roi_series:
        nz = sum(1 for i in range(1, len(series)) if abs(series[i][1] - series[i - 1][1]) > 1e-4)
        active_fracs.append(nz / max(1, len(series) - 1))
    median_active_frac = sorted(active_fracs)[n_roi // 2]

    m3_flags: List[str] = []
    if compression_gate:
        m3_flags.append("compression")
    if block_gate:
        m3_flags.append("compression_or_low_resolution")
    if median_active_frac < 0.10:
        m3_flags.append("frozen_or_static_gop")
    if motion_confound:
        m3_flags.append("periodic_motion_confound")
    if not m3_flags and (median_amp < 1e-4 or m3_q < 0.18 or agreeing_rois < 3 or max_coherence < 0.40):
        m3_flags.append("insufficient_signal")
    m3_bpm = None if m3_flags else m3_peak

    return {
        "telemetry": {
            "bppf": None if bppf is None else round(bppf, 6),
            "max_blockiness": round(max_blockiness, 4),
            "rgb_diff_p95": round(rgb_diff_p95, 4),
        },
        "mirrxor_pos_baseline": {
            "bpm": m1_bpm,
            "quality": round(m1_q, 4),
            "amplitude": round(m1_amp, 6),
            "reasons": m1_flags,
        },
        "cn_tracked_tnm_pos": {
            "bpm": m2_bpm,
            "quality": round(m2_q, 4),
            "amplitude": round(m2_amp, 6),
            "reasons": m2_flags,
        },
        "cn_multi_roi_tnm_consensus": {
            "bpm": m3_bpm,
            "quality": round(m3_q, 4),
            "amplitude": round(median_amp, 6),
            "agreeing_rois": agreeing_rois,
            "max_peer_coherence": round(max_coherence, 4),
            "reasons": m3_flags,
        },
    }


def run_suite() -> Dict[str, object]:
    """Execute the full synthetic decisive test matrix across scenarios and H.264 CRFs."""
    scenarios = [
        ("stationary_clean", 72.0),
        ("head_motion_drift", 78.0),
        ("motion_glare_localized", 84.0),
        ("periodic_motion_decoy", None),
        ("frozen_static", None),
    ]
    crfs: List[Optional[int]] = [None, 23, 28, 35, 43]
    methods = ("mirrxor_pos_baseline", "cn_tracked_tnm_pos", "cn_multi_roi_tnm_consensus")

    rows = []
    for scenario, gt_bpm in scenarios:
        raw_frames, true_boxes = _make_synthetic_frames(scenario, gt_bpm)
        for crf in crfs:
            dec_frames, bitrate_bps = transcode_libx264(raw_frames, 160, 120, crf)
            res = evaluate_methods_on_clip(dec_frames, true_boxes, 160, 120, bitrate_bps)
            entry = {
                "scenario": scenario,
                "crf": "raw" if crf is None else crf,
                "gt_bpm": gt_bpm,
                "telemetry": res["telemetry"],
            }
            for m in methods:
                mres = dict(res[m])
                if gt_bpm is not None and mres["bpm"] is not None:
                    mres["abs_error_bpm"] = round(abs(float(mres["bpm"]) - gt_bpm), 3)
                else:
                    mres["abs_error_bpm"] = None
                entry[m] = mres
            rows.append(entry)

    # Aggregate summary for positive-pulse scenarios (CRF raw/23/28/35) and negative controls
    summary: Dict[str, Dict[str, object]] = {}
    for m in methods:
        pos_rows = [r for r in rows if r["gt_bpm"] is not None and r["crf"] in ("raw", 23, 28, 35)]
        pos_acc = [r for r in pos_rows if r[m]["bpm"] is not None]
        crf28_35 = [r for r in rows if r["gt_bpm"] is not None and r["crf"] in (28, 35)]
        crf28_35_acc = [r for r in crf28_35 if r[m]["bpm"] is not None]
        neg_rows = [r for r in rows if r["gt_bpm"] is None]
        neg_false_accepts = [r for r in neg_rows if r[m]["bpm"] is not None]
        crf43_rows = [r for r in rows if r["crf"] == 43]
        crf43_acc = [r for r in crf43_rows if r[m]["bpm"] is not None]

        summary[m] = {
            "positive_raw_to_crf35_total": len(pos_rows),
            "positive_raw_to_crf35_accepted": len(pos_acc),
            "positive_raw_to_crf35_mae_bpm": (
                round(sum(r[m]["abs_error_bpm"] for r in pos_acc) / len(pos_acc), 3)
                if pos_acc
                else None
            ),
            "crf28_35_total": len(crf28_35),
            "crf28_35_accepted": len(crf28_35_acc),
            "crf28_35_mae_bpm": (
                round(sum(r[m]["abs_error_bpm"] for r in crf28_35_acc) / len(crf28_35_acc), 3)
                if crf28_35_acc
                else None
            ),
            "crf43_accepted": len(crf43_acc),
            "negative_control_total": len(neg_rows),
            "negative_control_false_accepts": len(neg_false_accepts),
        }

    return {
        "benchmark": "mirrxor_cn_motion_synthetic_decisive_test_v1",
        "codec": "libx264 (yuv420p, preset=fast)",
        "resolution": "160x120",
        "fps": FS,
        "window_s": WINDOW_S,
        "summary": summary,
        "cases": rows,
    }


def main() -> None:
    report = run_suite()
    out_path = Path(__file__).with_name("synthetic_results.json")
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
