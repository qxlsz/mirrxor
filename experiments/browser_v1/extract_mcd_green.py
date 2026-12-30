#!/usr/bin/env python3
"""Extract disjoint high-ID Green MCD-rPPG (CC BY 4.0) 3-ROI RGB windows.

Strictly excludes FIT / pilot / replay / reserved MCD-rPPG ranks 1..64
(patient_id <= 2110). Uses ONLY the preregistered high-ID subjects >= 3220:
  - Train anchor (6 subjects): 3220, 3235, 3254, 3315, 3345, 3348
  - Held-out cross-check (6 subjects): 3363, 3364, 3385, 3394, 3401, 3406

All temporary downloads and extracted .npz caches live strictly under
/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache/mcd_green/ (NEVER in git or /tmp).
Raw AVI files are deleted immediately after ROI mean extraction.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import cv2
import numpy as np

# Enforce single-threaded execution
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
cv2.setNumThreads(1)

HF_BASE = "https://huggingface.co/datasets/kyegorov/mcd_rppg/resolve/main"
CACHE_ROOT = Path("/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache/mcd_green")
RAW_DIR = CACHE_ROOT / "raw"
OUT_DIR = CACHE_ROOT / "extracted"

# Preregistered high-ID disjoint Green subjects (ranks >= 145, >80 past rank 64)
TRAIN_PIDS = (3220, 3235, 3254, 3315, 3345, 3348)
EVAL_PIDS = (3363, 3364, 3385, 3394, 3401, 3406)
STEPS = ("before", "after")

# Exact forehead + left/right cheek ROI geometry matching macpulse/stream.py
REGIONS = [(0.28, 0.13, 0.72, 0.30), (0.15, 0.55, 0.41, 0.72), (0.59, 0.55, 0.85, 0.72)]
BPM_MIN = 42
BPM_MAX = 180
GRID_30 = np.arange(600, dtype=np.float64) / 30.0


def assert_disjoint_green_pids() -> None:
    all_pids = set(TRAIN_PIDS) | set(EVAL_PIDS)
    assert set(TRAIN_PIDS).isdisjoint(set(EVAL_PIDS)), "Train and eval PIDs must be disjoint"
    assert min(all_pids) >= 3200, "Refusing to touch low-ID MCD-rPPG subjects near FIT/holdout ranks 1..64"


def download_file(rel_path: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return
    tmp = dest.with_suffix(dest.suffix + ".part")
    url = f"{HF_BASE}/{rel_path}"
    subprocess.run(
        ["curl", "-fsSL", "--retry", "3", "--max-time", "120", "-o", str(tmp), url],
        check=True,
    )
    tmp.replace(dest)


def load_ppg_sync(path: Path) -> np.ndarray:
    vals = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split()
            if parts:
                vals.append(float(parts[0]))
    return np.asarray(vals, dtype=np.float64)


def ppg_peak_bpm(ppg_600: np.ndarray) -> tuple[float, float]:
    """Strongest 42..180 BPM Hann-windowed FFT peak of resampled 30 Hz contact PPG."""
    w = (ppg_600 - ppg_600.mean()) * np.hanning(len(ppg_600))
    p = np.abs(np.fft.rfft(w, n=1800)) ** 2
    band = p[BPM_MIN : BPM_MAX + 1]
    total = float(band.sum())
    if total <= 1e-15:
        return 0.0, 0.0
    k = int(np.argmax(band))
    bpm = float(BPM_MIN + k)
    # Spectral concentration (peak +/- 2 BPM share of 42..180 band)
    lo = max(BPM_MIN, int(bpm) - 2)
    hi = min(BPM_MAX, int(bpm) + 2)
    conc = float(p[lo : hi + 1].sum() / total)
    return bpm, conc


def extract_clip(pid: int, step: str, detector: cv2.CascadeClassifier) -> dict:
    out_path = OUT_DIR / f"{pid}_{step}.npz"
    if out_path.exists():
        with np.load(out_path, allow_pickle=False) as d:
            return {
                "pid": pid,
                "step": step,
                "n_windows": int(d["rgb"].shape[0]),
                "cached": True,
            }

    vid_rel = f"video/{pid}_FullHDwebcam_{step}.avi"
    ppg_rel = f"ppg_sync/{pid}_FullHDwebcam_{step}.txt"
    vid_path = RAW_DIR / f"{pid}_{step}.avi"
    ppg_path = RAW_DIR / f"{pid}_{step}.txt"

    download_file(ppg_rel, ppg_path)
    download_file(vid_rel, vid_path)

    try:
        ppg_raw = load_ppg_sync(ppg_path)
        cap = cv2.VideoCapture(str(vid_path))
        if not cap.isOpened():
            raise RuntimeError(f"Failed to open {vid_path}")

        box = None
        detect_at = 0.0
        rgb_frames = []
        valid_flags = []
        frame_idx = 0
        fps_assumed = 29.9

        while True:
            ok, frame_bgr = cap.read()
            if not ok:
                break
            t = frame_idx / fps_assumed
            frame_idx += 1

            gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
            h, w = gray.shape
            if t >= detect_at or box is None:
                detect_at = t + 0.24
                scale = min(1.0, 360.0 / max(w, h))
                small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                faces = detector.detectMultiScale(small, 1.15, 5, minSize=(30, 30))
                if len(faces) == 1:
                    new_box = faces[0].astype(np.float64) / scale
                    if box is not None:
                        new_box = 0.88 * box + 0.12 * new_box
                    box = new_box
                elif len(faces) > 1:
                    box = None

            if box is not None and box[2] >= 64:
                bx, by, ba, bb = box
                colors = np.empty((3, 3), dtype=np.float64)
                ok_rois = True
                for r_idx, (i, j, k, l) in enumerate(REGIONS):
                    left = max(0, int(bx + i * ba))
                    top = max(0, int(by + j * bb))
                    right = min(w, int(bx + k * ba))
                    bot = min(h, int(by + l * bb))
                    if right <= left + 2 or bot <= top + 2:
                        ok_rois = False
                        break
                    # cv2.mean returns (B, G, R, A) -> reverse first 3 to (R, G, B)
                    bgr_mean = cv2.mean(frame_bgr[top:bot, left:right])[:3]
                    colors[r_idx, 0] = bgr_mean[2]
                    colors[r_idx, 1] = bgr_mean[1]
                    colors[r_idx, 2] = bgr_mean[0]
                if ok_rois:
                    rgb_frames.append(colors)
                    valid_flags.append(True)
                else:
                    rgb_frames.append(np.full((3, 3), np.nan))
                    valid_flags.append(False)
            else:
                rgb_frames.append(np.full((3, 3), np.nan))
                valid_flags.append(False)

        cap.release()
        n_frames = min(len(rgb_frames), len(ppg_raw))
        rgb_arr = np.asarray(rgb_frames[:n_frames], dtype=np.float64)
        valid_arr = np.asarray(valid_flags[:n_frames], dtype=bool)
        ppg_arr = ppg_raw[:n_frames]

        # Slice non-overlapping 20 s windows (598 frames @ 29.9 Hz -> resampled to 600 @ 30 Hz)
        win_len = 598
        max_wins = min(8, n_frames // win_len)
        win_rgbs = []
        win_bpms = []
        win_ppg_conc = []
        win_starts = []

        for w_idx in range(max_wins):
            s = w_idx * win_len
            e = s + win_len
            seg_rgb = rgb_arr[s:e]
            seg_valid = valid_arr[s:e]
            seg_ppg = ppg_arr[s:e]
            if seg_valid.mean() < 0.85:
                continue
            times = np.arange(win_len, dtype=np.float64) / fps_assumed
            v_times = times[seg_valid]
            if np.diff(np.r_[0.0, v_times, 20.0]).max() > 0.55:
                continue
            # Resample RGB (600, 3, 3) and PPG (600,) to uniform 30 Hz
            res_rgb = np.empty((600, 3, 3), dtype=np.float64)
            for r_i in range(3):
                for c_i in range(3):
                    res_rgb[:, r_i, c_i] = np.interp(GRID_30, v_times, seg_rgb[seg_valid, r_i, c_i])
            res_ppg = np.interp(GRID_30, times, seg_ppg)
            bpm, conc = ppg_peak_bpm(res_ppg)
            if 55.0 <= bpm <= 165.0 and conc >= 0.25 and np.all(np.isfinite(res_rgb)):
                win_rgbs.append(res_rgb.astype(np.float32))
                win_bpms.append(bpm)
                win_ppg_conc.append(conc)
                win_starts.append(w_idx * 20.0)

        OUT_DIR.mkdir(parents=True, exist_ok=True)
        if win_rgbs:
            np.savez(
                out_path,
                rgb=np.stack(win_rgbs, axis=0),
                bpm=np.asarray(win_bpms, dtype=np.float32),
                ppg_conc=np.asarray(win_ppg_conc, dtype=np.float32),
                start_s=np.asarray(win_starts, dtype=np.float32),
                pid=np.int32(pid),
            )
        else:
            np.savez(
                out_path,
                rgb=np.zeros((0, 600, 3, 3), dtype=np.float32),
                bpm=np.zeros((0,), dtype=np.float32),
                ppg_conc=np.zeros((0,), dtype=np.float32),
                start_s=np.zeros((0,), dtype=np.float32),
                pid=np.int32(pid),
            )
        return {"pid": pid, "step": step, "n_windows": len(win_rgbs), "cached": False}
    finally:
        # Remove raw AVI immediately to minimize cache footprint and never keep raw video
        if vid_path.exists():
            vid_path.unlink()
        if ppg_path.exists():
            ppg_path.unlink()


def main() -> int:
    assert_disjoint_green_pids()
    detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    if detector.empty():
        raise RuntimeError("Missing OpenCV Haar cascade")

    summary = {"train": [], "eval": []}
    for split, pids in (("train", TRAIN_PIDS), ("eval", EVAL_PIDS)):
        for pid in pids:
            for step in STEPS:
                info = extract_clip(pid, step, detector)
                summary[split].append(info)
                print(f"[{split}] pid={pid} step={step}: {info['n_windows']} valid 20s windows", flush=True)

    train_total = sum(x["n_windows"] for x in summary["train"])
    eval_total = sum(x["n_windows"] for x in summary["eval"])
    manifest = {
        "dataset": "kyegorov/mcd_rppg",
        "license": "CC-BY-4.0",
        "train_pids": list(TRAIN_PIDS),
        "eval_pids": list(EVAL_PIDS),
        "train_windows": train_total,
        "eval_windows": eval_total,
        "clips": summary,
    }
    (CACHE_ROOT / "extraction_summary.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Done: train_windows={train_total}, eval_windows={eval_total}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
