"""Synthetic codec-loss falsification harness using real FFmpeg libx264/mpeg4.

Zero third-party dependencies (Python stdlib + local ffmpeg). Generates
deterministic synthetic RGB24 facial-ROI videos (no participant data, no
camera, no model weights), encodes/decodes them through real FFmpeg codecs
matching pulse/prepare.py (`libx264 -preset fast`), and measures MirrXor
POS spectral concentration, temporal dead-zone freeze, regional phase
coherence, halves support, and Spatial Artifact Coherence (SAC).
"""
from __future__ import annotations

import argparse
import json
import math
import random
import subprocess
import tempfile
from pathlib import Path

WIDTH = 192
HEIGHT = 160
FPS = 30
FRAMES = 600  # 20.0 s, matching MirrXor's 600-sample 30 Hz window

# 128x128 face box centered in 192x160; 3 ROIs match pulse/video.py REGIONS:
# [(0.28, .13, .72, .30), (.15, .55, .41, .72), (.59, .55, .85, .72)]
FACE_X, FACE_Y, FACE_W, FACE_H = 32, 16, 128, 128
ROI_BOXES = [
    (FACE_X + int(0.28 * FACE_W), FACE_Y + int(0.13 * FACE_H),
     FACE_X + int(0.72 * FACE_W), FACE_Y + int(0.30 * FACE_H)),  # forehead
    (FACE_X + int(0.15 * FACE_W), FACE_Y + int(0.55 * FACE_H),
     FACE_X + int(0.41 * FACE_W), FACE_Y + int(0.72 * FACE_H)),  # left cheek
    (FACE_X + int(0.59 * FACE_W), FACE_Y + int(0.55 * FACE_H),
     FACE_X + int(0.85 * FACE_W), FACE_Y + int(0.72 * FACE_H)),  # right cheek
]
# Four non-overlapping skin patches for SAC (4x4 green-channel covariance)
SAC_BOXES = [
    (FACE_X + 20, FACE_Y + 18, FACE_X + 60, FACE_Y + 42),  # upper-left forehead
    (FACE_X + 68, FACE_Y + 18, FACE_X + 108, FACE_Y + 42),  # upper-right forehead
    (FACE_X + 20, FACE_Y + 70, FACE_X + 56, FACE_Y + 96),  # lower-left cheek
    (FACE_X + 72, FACE_Y + 70, FACE_X + 108, FACE_Y + 96),  # lower-right cheek
]
# Face-background boundary strip straddling top face edge y=FACE_Y (BCG test)
EDGE_BOX = (FACE_X + 24, FACE_Y - 4, FACE_X + 104, FACE_Y + 4)

BPM_MIN = 42
BPM_MAX = 180
BPM_GRID = list(range(BPM_MIN, BPM_MAX + 1))

# Physiological relative RGB pulsatile absorption ratios (green-dominant BVP).
PPG_RATIO = (0.35, 1.00, 0.55)
BG_RGB = (32, 36, 44)


def clamp_u8(val: float) -> int:
    iv = int(round(val))
    if iv < 0:
        return 0
    if iv > 255:
        return 255
    return iv


def build_base_frame(skin_rgb: tuple[int, int, int], seed: int) -> bytearray:
    """Build textured synthetic face on a dark background."""
    rng = random.Random(seed)
    buf = bytearray(WIDTH * HEIGHT * 3)
    cx = FACE_X + FACE_W / 2.0
    cy = FACE_Y + FACE_H / 2.0
    for y in range(HEIGHT):
        in_y = FACE_Y <= y < FACE_Y + FACE_H
        for x in range(WIDTH):
            in_face = in_y and (FACE_X <= x < FACE_X + FACE_W)
            if in_face:
                dx = (x - cx) / (FACE_W / 2.0)
                dy = (y - cy) / (FACE_H / 2.0)
                shade = -16.0 * (dx * dx + 0.6 * dy * dy) + 6.0 * math.sin(x * 0.27) * math.cos(y * 0.23)
                grain = rng.gauss(0.0, 2.5)
                r = clamp_u8(skin_rgb[0] + shade + grain)
                g = clamp_u8(skin_rgb[1] + shade + grain)
                b = clamp_u8(skin_rgb[2] + shade + grain)
            else:
                grain = rng.gauss(0.0, 1.5)
                r = clamp_u8(BG_RGB[0] + grain)
                g = clamp_u8(BG_RGB[1] + grain)
                b = clamp_u8(BG_RGB[2] + grain)
            p = (y * WIDTH + x) * 3
            buf[p] = r
            buf[p + 1] = g
            buf[p + 2] = b
    return buf


def generate_raw_frames(
    *,
    bpm: float,
    amp_g: float,
    noise_sigma: float,
    skin_rgb: tuple[int, int, int] = (180, 140, 115),
    edge_bcg_px: float = 0.0,
    seed: int = 101,
) -> list[bytes]:
    """Generate 600 RGB24 frames with controlled skin PPG, aperiodic noise, and optional edge BCG."""
    base = build_base_frame(skin_rgb, seed)
    rng = random.Random(seed + 1000)

    # Large aperiodic noise bank: each (frame, row) selects an independent random slice
    # via rng.randrange, guaranteeing zero temporal periodicity across frames.
    row_bytes = FACE_W * 3
    noise_bank: list[int] = []
    if noise_sigma > 0.0:
        bank_len = 65536
        noise_bank = [int(round(rng.gauss(0.0, noise_sigma))) for _ in range(bank_len)]
        max_off = bank_len - row_bytes - 1
    else:
        max_off = 0

    # Precompute base row slices inside face region for fast per-row assembly
    base_face_rows = []
    for y in range(FACE_Y, FACE_Y + FACE_H):
        start = (y * WIDTH + FACE_X) * 3
        base_face_rows.append((start, bytes(base[start:start + row_bytes])))

    # Fast integer clamp table for [-64, 319] -> [0, 255]
    clamp_tbl = bytes(0 if i < 64 else (255 if i > 319 else i - 64) for i in range(384))

    frames: list[bytes] = []
    omega = 2.0 * math.pi * (bpm / 60.0) / FPS

    for t in range(FRAMES):
        wave = math.sin(omega * t)
        frame = bytearray(base)

        if amp_g != 0.0 or noise_bank:
            dr = amp_g * PPG_RATIO[0] * wave
            dg = amp_g * PPG_RATIO[1] * wave
            db = amp_g * PPG_RATIO[2] * wave
            # Use fractional sub-LSB rounding with independent noise per pixel (when noise_sigma > 0)
            # or exact nearest-integer quantization (when noise_sigma == 0).
            if noise_bank:
                idr = int(round(dr))
                idg = int(round(dg))
                idb = int(round(db))
                # Preserve exact fractional pulse via continuous float addition before clamping
                fdr, fdg, fdb = dr + 64.5, dg + 64.5, db + 64.5
                for start, brow in base_face_rows:
                    off = rng.randrange(max_off)
                    nb = noise_bank
                    out = bytearray(row_bytes)
                    for i in range(0, row_bytes, 3):
                        out[i] = clamp_tbl[int(brow[i] + fdr + nb[off + i])]
                        out[i + 1] = clamp_tbl[int(brow[i + 1] + fdg + nb[off + i + 1])]
                        out[i + 2] = clamp_tbl[int(brow[i + 2] + fdb + nb[off + i + 2])]
                    frame[start:start + row_bytes] = out
            else:
                idr = int(round(dr)) + 64
                idg = int(round(dg)) + 64
                idb = int(round(db)) + 64
                for start, brow in base_face_rows:
                    out = bytearray(row_bytes)
                    for i in range(0, row_bytes, 3):
                        out[i] = clamp_tbl[brow[i] + idr]
                        out[i + 1] = clamp_tbl[brow[i + 1] + idg]
                        out[i + 2] = clamp_tbl[brow[i + 2] + idb]
                    frame[start:start + row_bytes] = out

        if edge_bcg_px != 0.0:
            # Sub-pixel vertical rigid shift of face boundary (+/- edge_bcg_px).
            # Leaves interior skin pixels completely color-constant.
            shift = edge_bcg_px * wave
            if shift >= 0.0:
                for x in range(FACE_X, FACE_X + FACE_W):
                    p_top = (FACE_Y * WIDTH + x) * 3
                    for c in range(3):
                        frame[p_top + c] = clamp_u8(frame[p_top + c] * (1.0 - shift) + BG_RGB[c] * shift)
                    p_bot = ((FACE_Y + FACE_H) * WIDTH + x) * 3
                    p_src = ((FACE_Y + FACE_H - 1) * WIDTH + x) * 3
                    for c in range(3):
                        frame[p_bot + c] = clamp_u8(BG_RGB[c] * (1.0 - shift) + frame[p_src + c] * shift)
            else:
                s = -shift
                for x in range(FACE_X, FACE_X + FACE_W):
                    p_above = ((FACE_Y - 1) * WIDTH + x) * 3
                    p_src = (FACE_Y * WIDTH + x) * 3
                    for c in range(3):
                        frame[p_above + c] = clamp_u8(BG_RGB[c] * (1.0 - s) + frame[p_src + c] * s)
                    p_bot = ((FACE_Y + FACE_H - 1) * WIDTH + x) * 3
                    for c in range(3):
                        frame[p_bot + c] = clamp_u8(frame[p_bot + c] * (1.0 - s) + BG_RGB[c] * s)

        frames.append(bytes(frame))
    return frames


def transcode_frames(raw_frames: list[bytes], codec_mode: str) -> tuple[list[bytes], float]:
    """Encode raw RGB24 frames via real FFmpeg and decode back to RGB24."""
    if codec_mode == "raw":
        raw_bytes = len(raw_frames) * WIDTH * HEIGHT * 3
        return raw_frames, (raw_bytes * 8.0 / 1000.0) / (len(raw_frames) / FPS)

    blob = b"".join(raw_frames)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        encoded_path = tmp_dir / "clip.mp4"

        def run_encode(in_args: list[str], out_args: list[str], out_path: Path, stdin_bytes: bytes | None = None):
            cmd = ["ffmpeg", "-nostdin", "-y", "-v", "error", *in_args, *out_args, str(out_path)]
            subprocess.run(cmd, input=stdin_bytes, check=True)

        raw_in = [
            "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "pipe:0",
        ]

        if codec_mode.startswith("h264_crf"):
            crf = codec_mode.replace("h264_crf", "")
            run_encode(
                raw_in,
                ["-an", "-c:v", "libx264", "-preset", "fast", "-threads", "1",
                 "-pix_fmt", "yuv420p", "-crf", crf],
                encoded_path, stdin_bytes=blob,
            )
        elif codec_mode.startswith("h264_444_crf"):
            crf = codec_mode.replace("h264_444_crf", "")
            run_encode(
                raw_in,
                ["-an", "-c:v", "libx264", "-preset", "fast", "-threads", "1",
                 "-pix_fmt", "yuv444p", "-crf", crf],
                encoded_path, stdin_bytes=blob,
            )
        elif codec_mode.startswith("h264_intra_crf"):
            crf = codec_mode.replace("h264_intra_crf", "")
            run_encode(
                raw_in,
                ["-an", "-c:v", "libx264", "-preset", "fast", "-threads", "1",
                 "-pix_fmt", "yuv420p", "-g", "1", "-crf", crf],
                encoded_path, stdin_bytes=blob,
            )
        elif codec_mode == "mpeg4_1346k":
            encoded_path = tmp_dir / "clip.avi"
            run_encode(
                raw_in,
                ["-an", "-c:v", "mpeg4", "-vtag", "FMP4", "-b:v", "1346k", "-pix_fmt", "yuv420p"],
                encoded_path, stdin_bytes=blob,
            )
        elif codec_mode.startswith("mcd_cascade_crf"):
            crf = codec_mode.replace("mcd_cascade_crf", "")
            mid_avi = tmp_dir / "mcd_like.avi"
            run_encode(
                raw_in,
                ["-an", "-c:v", "mpeg4", "-vtag", "FMP4", "-b:v", "1346k", "-pix_fmt", "yuv420p"],
                mid_avi, stdin_bytes=blob,
            )
            run_encode(
                ["-i", str(mid_avi)],
                ["-an", "-c:v", "libx264", "-preset", "fast", "-threads", "1",
                 "-pix_fmt", "yuv420p", "-crf", crf],
                encoded_path,
            )
        else:
            raise ValueError(f"Unknown codec_mode: {codec_mode}")

        file_bytes = encoded_path.stat().st_size
        bitrate_kbps = (file_bytes * 8.0 / 1000.0) / (len(raw_frames) / FPS)

        dec = subprocess.run(
            [
                "ffmpeg", "-nostdin", "-v", "error", "-i", str(encoded_path),
                "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
            ],
            stdout=subprocess.PIPE,
            check=True,
        )
        frame_size = WIDTH * HEIGHT * 3
        raw_out = dec.stdout
        assert len(raw_out) == len(raw_frames) * frame_size
        decoded = [raw_out[i * frame_size:(i + 1) * frame_size] for i in range(len(raw_frames))]
        return decoded, bitrate_kbps


def box_mean_rgb(frame: bytes, box: tuple[int, int, int, int]) -> tuple[float, float, float]:
    x0, y0, x1, y1 = box
    sr = sg = sb = 0
    count = (x1 - x0) * (y1 - y0)
    span = (x1 - x0) * 3
    for y in range(y0, y1):
        start = (y * WIDTH + x0) * 3
        row = frame[start:start + span]
        sr += sum(row[0::3])
        sg += sum(row[1::3])
        sb += sum(row[2::3])
    return sr / count, sg / count, sb / count


def extract_traces(frames: list[bytes]) -> dict:
    """Extract 3-ROI RGB traces, 4-patch green traces (for SAC), and edge-strip luma."""
    rois = [[box_mean_rgb(f, b) for b in ROI_BOXES] for f in frames]
    sac_g = [[box_mean_rgb(f, b)[1] for b in SAC_BOXES] for f in frames]
    edge_luma = []
    for f in frames:
        r, g, b = box_mean_rgb(f, EDGE_BOX)
        edge_luma.append(0.299 * r + 0.587 * g + 0.114 * b)
    return {"rois": rois, "sac_g": sac_g, "edge_luma": edge_luma}


def pos_1d(rgb_seq: list[tuple[float, float, float]]) -> list[float]:
    """Exact port of pulse/pulse.py pos(rgb): 48-frame (1.6 s) overlap-add at 30 Hz."""
    n = len(rgb_seq)
    win = 48
    out = [0.0] * n
    for start in range(n - win + 1):
        chunk = rgb_seq[start:start + win]
        mr = max(sum(c[0] for c in chunk) / win, 1.0)
        mg = max(sum(c[1] for c in chunk) / win, 1.0)
        mb = max(sum(c[2] for c in chunk) / win, 1.0)
        s = [c[1] / mg - c[2] / mb for c in chunk]
        d = [c[1] / mg + c[2] / mb - 2.0 * (c[0] / mr) for c in chunk]
        ms = sum(s) / win
        md = sum(d) / win
        std_s = math.sqrt(sum((v - ms) ** 2 for v in s) / win)
        std_d = math.sqrt(sum((v - md) ** 2 for v in d) / win)
        alpha = std_s / max(std_d, 1e-9)
        p = [s[i] + alpha * d[i] for i in range(win)]
        mp = sum(p) / win
        for i in range(win):
            out[start + i] += p[i] - mp
    return [v / win for v in out]


def hann_dft_bins(signal: list[float], bins: list[int], n_fft: int = 1800) -> list[complex]:
    """Exact demeaned Hann-tapered DFT at integer BPM bins (n_fft=1800 @ 30 Hz)."""
    n = len(signal)
    mean = sum(signal) / n
    tapered = [
        (signal[i] - mean) * (0.5 - 0.5 * math.cos(2.0 * math.pi * i / (n - 1)))
        for i in range(n)
    ]
    out: list[complex] = []
    two_pi_over_n = -2.0 * math.pi / n_fft
    for k in bins:
        re = 0.0
        im = 0.0
        step = two_pi_over_n * k
        for i, val in enumerate(tapered):
            ang = step * i
            re += val * math.cos(ang)
            im += val * math.sin(ang)
        out.append(complex(re, im))
    return out


def normalized_spectrum(signal: list[float]) -> dict[int, float]:
    """Normalized Hann power spectrum over 42..180 BPM (exact match to pulse.spectrum)."""
    dft = hann_dft_bins(signal, BPM_GRID)
    pwr = [abs(z) ** 2 for z in dft]
    total = max(1e-15, sum(pwr))
    return {b: p / total for b, p in zip(BPM_GRID, pwr)}


def boxcar5(seq: list[float]) -> list[float]:
    n = len(seq)
    padded = [seq[2], seq[1], *seq, seq[-2], seq[-3]]
    return [sum(padded[i:i + 5]) / 5.0 for i in range(n)]


def winsorize_5mad(seq: list[float]) -> list[float]:
    s = sorted(abs(v) for v in seq)
    n = len(s)
    med = s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2])
    lim = 5.0 * med + 1e-8
    return [max(-lim, min(lim, v)) for v in seq]


def compute_sac(sac_g: list[list[float]]) -> float:
    """Spatial Artifact Coherence (Ben Ahmed 2026 Eq. 1) on 4-patch green series."""
    bp_bins = list(range(45, 151))  # 0.75-2.50 Hz
    cols = [[row[j] for row in sac_g] for j in range(4)]
    spectra = [hann_dft_bins(col, bp_bins) for col in cols]
    diag = []
    off = []
    for i in range(4):
        for j in range(4):
            cov = sum((spectra[i][k] * spectra[j][k].conjugate()).real for k in range(len(bp_bins)))
            if i == j:
                diag.append(abs(cov))
            else:
                off.append(abs(cov))
    denom = sum(diag) / len(diag)
    if denom < 1e-15:
        return 0.0
    return (sum(off) / len(off)) / denom


def evaluate_traces(traces: dict, true_bpm: float | None) -> dict:
    """Compute MirrXor-aligned POS mass, peak error, phase coherence, support, freeze, SAC, edge."""
    rois = traces["rois"]
    n = len(rois)
    pooled_rgb = [
        (
            (rois[t][0][0] + rois[t][1][0] + rois[t][2][0]) / 3.0,
            (rois[t][0][1] + rois[t][1][1] + rois[t][2][1]) / 3.0,
            (rois[t][0][2] + rois[t][1][2] + rois[t][2][2]) / 3.0,
        )
        for t in range(n)
    ]

    g_deltas = [abs(pooled_rgb[t][1] - pooled_rgb[t - 1][1]) for t in range(1, n)]
    freeze_frac = sum(1 for d in g_deltas if d < 0.01) / len(g_deltas)
    chroma_deltas = [
        sum(abs((rois[t][r][1] - rois[t - 1][r][1]) - (rois[t][r][0] - rois[t - 1][r][0])) for r in range(3)) / 3.0
        for t in range(1, n)
    ]
    chroma_sorted = sorted(chroma_deltas)
    chroma_floor = chroma_sorted[int(0.10 * (len(chroma_sorted) - 1))]

    raw_pos = pos_1d(pooled_rgb)
    pooled_spec = normalized_spectrum(raw_pos)
    pos_bpm = max(BPM_GRID, key=lambda b: pooled_spec[b])
    peak_mass_3 = sum(pooled_spec.get(b, 0.0) for b in range(pos_bpm - 3, pos_bpm + 4))

    smooth_rois = []
    for r in range(3):
        cr = boxcar5([rois[t][r][0] for t in range(n)])
        cg = boxcar5([rois[t][r][1] for t in range(n)])
        cb = boxcar5([rois[t][r][2] for t in range(n)])
        smooth_rois.append(list(zip(cr, cg, cb)))
    reg_pos = [winsorize_5mad(pos_1d(smooth_rois[r])) for r in range(3)]

    reg_dft = [hann_dft_bins(reg_pos[r], BPM_GRID) for r in range(3)]
    phase_at_peak = 0.0
    for b in range(max(BPM_MIN, pos_bpm - 2), min(BPM_MAX, pos_bpm + 2) + 1):
        idx = b - BPM_MIN
        mean_z = (reg_dft[0][idx] + reg_dft[1][idx] + reg_dft[2][idx]) / 3.0
        mean_p = (abs(reg_dft[0][idx]) ** 2 + abs(reg_dft[1][idx]) ** 2 + abs(reg_dft[2][idx]) ** 2) / 3.0
        coh = (abs(mean_z) ** 2) / max(1e-15, mean_p)
        if coh > phase_at_peak:
            phase_at_peak = coh

    first_specs = [normalized_spectrum(reg_pos[r][:300]) for r in range(3)]
    last_specs = [normalized_spectrum(reg_pos[r][300:]) for r in range(3)]
    support_at_peak = sum(
        sum(min(first_specs[r].get(b, 0.0), last_specs[r].get(b, 0.0)) for r in range(3)) / 3.0
        for b in range(max(BPM_MIN, pos_bpm - 2), min(BPM_MAX, pos_bpm + 2) + 1)
    )

    edge_spec = normalized_spectrum(traces["edge_luma"])
    edge_bpm = max(BPM_GRID, key=lambda b: edge_spec[b])

    out = {
        "pos_bpm": pos_bpm,
        "peak_mass_pct": round(100.0 * peak_mass_3, 2),
        "phase_coherence": round(phase_at_peak, 4),
        "halves_support": round(support_at_peak, 4),
        "chroma_floor": round(chroma_floor, 4),
        "freeze_frac": round(freeze_frac, 4),
        "sac": round(compute_sac(traces["sac_g"]), 4),
        "edge_bpm": edge_bpm,
    }
    if true_bpm is not None:
        ref = int(round(true_bpm))
        ref_mass = sum(pooled_spec.get(b, 0.0) for b in range(ref - 3, ref + 4))
        edge_ref_mass = sum(edge_spec.get(b, 0.0) for b in range(ref - 3, ref + 4))
        out.update({
            "true_bpm": ref,
            "abs_err_bpm": abs(pos_bpm - ref),
            "ref_mass_pct": round(100.0 * ref_mass, 2),
            "edge_abs_err_bpm": abs(edge_bpm - ref),
            "edge_ref_mass_pct": round(100.0 * edge_ref_mass, 2),
        })
    return out


def run_suite() -> dict:
    results: dict = {
        "meta": {
            "width": WIDTH,
            "height": HEIGHT,
            "fps": FPS,
            "frames": FRAMES,
            "window_s": FRAMES / FPS,
            "encoder": "ffmpeg libx264 -preset fast (matching pulse/prepare.py)",
            "uniform_null_ref_mass_pct": round(100.0 * 7.0 / len(BPM_GRID), 2),
        },
        "exp1_crf_sweep": {},
        "exp2_mechanism_ablation": {},
        "exp3_dither_deadzone": {},
        "exp4_edge_bcg_confound": {},
        "exp5_null_controls": {},
    }

    # Experiment 1: Realistic textured+noisy skin across H.264 CRF sweep
    hr_grid = [66, 84, 108]
    for profile, amp_g, skin_rgb in [
        ("moderate_ppg_amp1.5", 1.5, (180, 140, 115)),
        ("low_amp_dark_skin_amp0.6", 0.6, (105, 78, 62)),
    ]:
        prof_out = {}
        raw_by_hr = {
            hr: generate_raw_frames(bpm=hr, amp_g=amp_g, noise_sigma=1.5, skin_rgb=skin_rgb, seed=100 + hr)
            for hr in hr_grid
        }
        for mode in ["raw", "h264_crf18", "h264_crf24", "h264_crf28", "h264_crf36", "h264_crf43"]:
            rows = []
            bitrates = []
            for hr in hr_grid:
                dec, kbps = transcode_frames(raw_by_hr[hr], mode)
                bitrates.append(kbps)
                rows.append(evaluate_traces(extract_traces(dec), hr))
            prof_out[mode] = {
                "mean_bitrate_kbps": round(sum(bitrates) / len(bitrates), 1),
                "mean_ref_mass_pct": round(sum(r["ref_mass_pct"] for r in rows) / len(rows), 2),
                "mean_abs_err_bpm": round(sum(r["abs_err_bpm"] for r in rows) / len(rows), 2),
                "within5": sum(1 for r in rows if r["abs_err_bpm"] <= 5),
                "mean_phase": round(sum(r["phase_coherence"] for r in rows) / len(rows), 4),
                "mean_support": round(sum(r["halves_support"] for r in rows) / len(rows), 4),
                "mean_freeze_frac": round(sum(r["freeze_frac"] for r in rows) / len(rows), 4),
                "mean_sac": round(sum(r["sac"] for r in rows) / len(rows), 4),
                "per_hr": rows,
            }
        results["exp1_crf_sweep"][profile] = prof_out

    # Experiment 2: Mechanism isolation at CRF 28 & CRF 43 (4:2:0 vs 4:4:4 vs all-intra -g 1 vs MCD cascade)
    base_84 = generate_raw_frames(bpm=84, amp_g=1.5, noise_sigma=1.5, seed=284)
    for mode in [
        "raw",
        "mpeg4_1346k",
        "h264_crf28",
        "h264_444_crf28",
        "h264_intra_crf28",
        "mcd_cascade_crf28",
        "h264_crf43",
        "h264_444_crf43",
        "h264_intra_crf43",
        "mcd_cascade_crf43",
    ]:
        dec, kbps = transcode_frames(base_84, mode)
        row = evaluate_traces(extract_traces(dec), 84)
        row["bitrate_kbps"] = round(kbps, 1)
        results["exp2_mechanism_ablation"][mode] = row

    # Experiment 3: Static noise-free dead-zone vs sensor-noise dithering (amp_g=1.5, 84 BPM)
    for label, sigma in [("noise_free_sigma0.0", 0.0), ("dithered_sigma1.5", 1.5)]:
        raw = generate_raw_frames(bpm=84, amp_g=1.5, noise_sigma=sigma, seed=384)
        sub = {}
        for mode in ["raw", "h264_crf28", "h264_crf43"]:
            dec, kbps = transcode_frames(raw, mode)
            row = evaluate_traces(extract_traces(dec), 84)
            row["bitrate_kbps"] = round(kbps, 1)
            sub[mode] = row
        results["exp3_dither_deadzone"][label] = sub

    # Experiment 4: Non-color Edge-BCG Confound (ZERO skin color pulse, 0.45 px rigid vertical edge motion at 78 BPM)
    raw_bcg = generate_raw_frames(bpm=78, amp_g=0.0, noise_sigma=1.5, edge_bcg_px=0.45, seed=478)
    for mode in ["raw", "h264_crf28", "h264_crf36", "h264_crf43"]:
        dec, kbps = transcode_frames(raw_bcg, mode)
        row = evaluate_traces(extract_traces(dec), 78)
        row["bitrate_kbps"] = round(kbps, 1)
        results["exp4_edge_bcg_confound"][mode] = row

    # Experiment 5: Null controls (ZERO pulse, ZERO motion, realistic aperiodic noise + codec)
    for seed in [501, 502, 503]:
        raw_null = generate_raw_frames(bpm=84, amp_g=0.0, noise_sigma=1.5, seed=seed)
        sub = {}
        for mode in ["raw", "h264_crf28", "h264_crf43"]:
            dec, kbps = transcode_frames(raw_null, mode)
            row = evaluate_traces(extract_traces(dec), 84)
            row["bitrate_kbps"] = round(kbps, 1)
            sub[mode] = row
        results["exp5_null_controls"][f"seed_{seed}"] = sub

    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Optional JSON output path")
    args = parser.parse_args()
    data = run_suite()
    text = json.dumps(data, indent=2, allow_nan=False) + "\n"
    if args.out:
        args.out.write_text(text)
    else:
        print(text)
