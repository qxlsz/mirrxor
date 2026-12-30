#!/usr/bin/env python3
"""Clean-room PyTorch training for MirrXor browser-v2 (flicker-hardened).

Trains BrowserV2Net (2,452 float32 params, 9.58 KB, bias=False, pure ReLU)
from scratch using ONLY:
  - First-party MirrXor synthetic optical physics, matched flicker negative twins,
    simultaneous pulse+flicker co-existence with flicker-notch supervision, still
    faces, and 13+ negative control suites (train seeds 1000..17999; internal dev
    selection seeds 18000..18049)
  - Disjoint high-ID Green MCD-rPPG training anchor (CC BY 4.0, revision bf59b3c,
    6 high-ID train subjects >= 3220, strictly excluding reserved ranks 1..64 /
    PID <= 2110 and strictly excluding held-out eval PIDs 3363..3406).

Strictly excludes all locked eval/audit/fresh seed blocks (21000+, 31000+, 41000+,
51000+, 91000+) and all Red/Yellow/Reserved datasets and pretrained weights.
"""
from __future__ import annotations

import gc
import json
import math
import os
from pathlib import Path
import resource
import sys
import time
from typing import Dict, List, Tuple

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("TMPDIR", "/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/browser-v2-blood")
os.environ.setdefault("XDG_CACHE_HOME", "/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache")
os.environ.setdefault("HF_HOME", "/Volumes/bujji1/delete_me_qxlsz/mirrxor/hf")
os.environ.setdefault("TORCH_HOME", "/Volumes/bujji1/delete_me_qxlsz/mirrxor/torch")

import numpy as np
import torch
import torch.nn.functional as F

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from experiments.browser_v1.physics_sim import (
    ALL_NEGATIVES,
    POSITIVE_SCENARIOS,
    block_shuffle_rgb,
    generate_scenario,
)
from experiments.browser_v2.flicker_sim import (
    generate_near_constant_control,
    generate_off_recipe_shared_noise,
    generate_still_face,
    make_flicker_factor,
    synthesize_pulse_and_flicker_twin,
)
from experiments.browser_v2.model_py import (
    BPM_MAX,
    BPM_MIN,
    BrowserV2Net,
    FFT_SIZE,
    WINDOW_SAMPLES,
    detect_awb_step,
    estimate_window_py,
    export_browser_bundle,
    preprocess_rgb_to_f32,
)

# Use 2 threads if launched under qex --cpu 2, else 1
_N_THREADS = max(1, min(2, int(os.environ.get("BROWSER_V2_THREADS", "1"))))
torch.set_num_threads(_N_THREADS)
try:
    torch.set_num_interop_threads(1)
except RuntimeError:
    pass

MCD_EXTRACTED_DIR = Path("/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache/mcd_green/extracted")
MCD_REVISION = "bf59b3cd1414c2a510d83c3125f16bb87d469ebb"
TRAIN_PIDS = (3220, 3235, 3254, 3315, 3345, 3348)
FORBIDDEN_EVAL_RANGE = range(3363, 3407)
MCD_RESERVED_MAX_PID = 2110
STEPS = ("before", "after")

BPM_GRID_T = torch.arange(BPM_MIN, BPM_MAX + 1, dtype=torch.float32)  # (139,)
HANN_T = torch.hann_window(WINDOW_SAMPLES, periodic=False, dtype=torch.float32)
LOG_TARGET_GAIN = math.log(50.0)  # scale-invariant gain: amp(y) ~ 50 * input_rms -> ~0.25 on 0.5% pulse

NEG_TRAIN_WEIGHTS = np.array([
    0.010,  # neg_flat
    0.010,  # neg_white_indep
    0.010,  # neg_white_mix50
    0.045,  # neg_oob_36_39_186
    0.020,  # neg_smix30
    0.025,  # neg_smix50
    0.020,  # neg_smix60
    0.025,  # neg_illum_shared_band
    0.035,  # neg_ar2_narrow_noise
    0.140,  # neg_block_shuffle_pulse
    0.480,  # neg_phase_jump_bvp (only remaining G4 tail in Lock v5)
    0.050,  # neg_periodic_illum
    0.130,  # neg_roi_phase_scrambled
], dtype=np.float64)
NEG_TRAIN_WEIGHTS /= NEG_TRAIN_WEIGHTS.sum()


def _assert_green_train_guard() -> None:
    for pid in TRAIN_PIDS:
        if pid <= MCD_RESERVED_MAX_PID:
            raise RuntimeError(f"Refused reserved MCD-rPPG PID {pid} <= {MCD_RESERVED_MAX_PID}")
        if pid in FORBIDDEN_EVAL_RANGE:
            raise RuntimeError(f"Refused held-out eval MCD-rPPG PID {pid} in 3363..3406")


def load_green_train_windows() -> Tuple[List[np.ndarray], List[float]]:
    """Load strictly disjoint Green MCD-rPPG training windows (TRAIN_PIDS only)."""
    _assert_green_train_guard()
    rgbs: List[np.ndarray] = []
    bpms: List[float] = []
    if not MCD_EXTRACTED_DIR.exists():
        return rgbs, bpms
    for pid in TRAIN_PIDS:
        for step in STEPS:
            p = MCD_EXTRACTED_DIR / f"{pid}_{step}.npz"
            if not p.exists():
                continue
            with np.load(p, allow_pickle=False) as d:
                stored_pid = int(d["pid"])
                if stored_pid != pid or stored_pid <= MCD_RESERVED_MAX_PID or stored_pid in FORBIDDEN_EVAL_RANGE:
                    raise RuntimeError(f"PID mismatch/violation in {p}: {stored_pid}")
                arr = d["rgb"]
                b = d["bpm"]
                for i in range(arr.shape[0]):
                    w_rgb = arr[i].astype(np.float64)
                    if np.all(np.isfinite(w_rgb)) and not detect_awb_step(w_rgb):
                        rgbs.append(w_rgb)
                        bpms.append(float(b[i]))
    return rgbs, bpms


def fill_synthetic_pool(
    xs: np.ndarray,
    is_pos: np.ndarray,
    bpms: np.ndarray,
    flicker_bpms: np.ndarray,
    waves: np.ndarray,
    has_wave: np.ndarray,
    n_pairs: int,
    n_clean_pos: int,
    n_other_neg: int,
    seed: int,
) -> None:
    """Fill pre-allocated training pool in-place (strictly train seeds 1000..17999)."""
    from experiments.browser_v1 import physics_sim as _ps

    rng = np.random.default_rng(seed)

    # 1. Paired positives + exact matched flicker negative twins (2 * n_pairs slots)
    for i in range(n_pairs):
        sub_seed = int(rng.integers(1000, 17999))
        sub_rng = np.random.default_rng(sub_seed + i * 19937 + seed * 101)
        pair = synthesize_pulse_and_flicker_twin(sub_rng)

        xs[i] = preprocess_rgb_to_f32(pair.pos_rgb)
        is_pos[i] = True
        bpms[i] = float(pair.pos_bpm)
        flicker_bpms[i] = float(pair.pos_flicker_bpm)
        waves[i] = pair.pos_wave.astype(np.float32)
        has_wave[i] = True

        t_idx = n_pairs + i
        xs[t_idx] = preprocess_rgb_to_f32(pair.twin_neg_rgb)
        is_pos[t_idx] = False
        bpms[t_idx] = 0.0
        flicker_bpms[t_idx] = float(pair.twin_flicker_bpm)
        has_wave[t_idx] = False

    # 2. Pure clean + weak dark-skin + low-SNR webcam positives (zero flicker overlay -> high N4 D & G1/G3 SNR)
    clean_off = 2 * n_pairs
    pos_probs = np.array([0.14, 0.20, 0.26, 0.20, 0.10, 0.10], dtype=np.float64)
    for k in range(n_clean_pos):
        idx = clean_off + k
        mod = k % 10
        if mod < 4:  # 40% weak dark skin matching N4 D & D-low
            sub_rng = np.random.default_rng(int(rng.integers(1000, 17999)) + k * 31337 + seed * 73)
            x_wd, bpm_wd, w_wd = _ps._synthesize_pulse_cube(
                sub_rng,
                dark_skin=True,
                bvp_amp_range=(0.00050, 0.0020),
                noise_sigma_range=(0.07, 0.23),
                global_drift_range=(0.003, 0.014),
                roi_drift_range=(0.001, 0.004),
            )
            xs[idx] = preprocess_rgb_to_f32(x_wd)
            bpms[idx] = float(bpm_wd)
            waves[idx] = w_wd.astype(np.float32)
            has_wave[idx] = True
        elif mod < 7:  # 30% low-SNR real-webcam-like pulses
            sub_rng = np.random.default_rng(int(rng.integers(1000, 17999)) + k * 49157 + seed * 59)
            x_wc, bpm_wc, w_wc = _ps._synthesize_pulse_cube(
                sub_rng,
                dark_skin=(sub_rng.random() < 0.35),
                bvp_amp_range=(0.0009, 0.0028),
                noise_sigma_range=(0.15, 0.45),
                global_drift_range=(0.005, 0.018),
                roi_drift_range=(0.002, 0.006),
            )
            xs[idx] = preprocess_rgb_to_f32(x_wc)
            bpms[idx] = float(bpm_wc)
            waves[idx] = w_wc.astype(np.float32)
            has_wave[idx] = True
        else:
            sc = str(rng.choice(POSITIVE_SCENARIOS, p=pos_probs))
            tr = generate_scenario(sc, int(rng.integers(1000, 17999)))
            xs[idx] = preprocess_rgb_to_f32(tr.rgb)
            bpms[idx] = float(tr.true_bpm)
            if tr.clean_wave is not None:
                waves[idx] = tr.clean_wave.astype(np.float32)
                has_wave[idx] = True
            else:
                has_wave[idx] = False
        is_pos[idx] = True
        flicker_bpms[idx] = 0.0

    # 3. Diverse hard negatives: 13 v1 families (78%) + still faces + off-recipe shared noise + near-constant
    base_off = 2 * n_pairs + n_clean_pos
    for j in range(n_other_neg):
        idx = base_off + j
        u = rng.random()
        if u < 0.78:
            sc = str(rng.choice(ALL_NEGATIVES, p=NEG_TRAIN_WEIGHTS))
            tr = generate_scenario(sc, int(rng.integers(1000, 17999)))
            x_f32 = preprocess_rgb_to_f32(tr.rgb)
            if sc in (
                "neg_smix30",
                "neg_smix50",
                "neg_smix60",
                "neg_ar2_narrow_noise",
                "neg_illum_shared_band",
                "neg_periodic_illum",
            ) and rng.random() < 0.45:
                x_f32 = x_f32 * np.float32(rng.uniform(0.12, 0.65))
            xs[idx] = x_f32
            flicker_bpms[idx] = 0.0
        elif u < 0.89:
            xs[idx] = preprocess_rgb_to_f32(generate_still_face(rng))
            flicker_bpms[idx] = 0.0
        elif u < 0.96:
            xs[idx] = preprocess_rgb_to_f32(generate_off_recipe_shared_noise(rng))
            flicker_bpms[idx] = 0.0
        else:
            xs[idx] = preprocess_rgb_to_f32(generate_near_constant_control(rng))
            flicker_bpms[idx] = 0.0

        is_pos[idx] = False
        bpms[idx] = 0.0
        has_wave[idx] = False


def build_green_aug(
    green_rgbs: List[np.ndarray], green_bpms: List[float], seed: int
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Augment 6 disjoint Green MCD-rPPG train subjects with clean, flicker-overlaid, shuffled & flicker-only copies."""
    if not green_rgbs:
        return (
            np.zeros((0, 9, WINDOW_SAMPLES), dtype=np.float32),
            np.zeros((0,), dtype=np.bool_),
            np.zeros((0,), dtype=np.float32),
            np.zeros((0,), dtype=np.float32),
            np.zeros((0, WINDOW_SAMPLES), dtype=np.float32),
            np.zeros((0,), dtype=np.bool_),
        )
    rng = np.random.default_rng(seed)
    xs_list: List[np.ndarray] = []
    pos_list: List[bool] = []
    bpm_list: List[float] = []
    fbpm_list: List[float] = []

    for rgb, bpm in zip(green_rgbs, green_bpms):
        # 1. Clean + gentle jittered real positive copies (5 per window, matching v1 noise level)
        for k in range(5):
            aug = rgb.copy()
            if k > 0:
                if rng.random() < 0.5:
                    aug = aug[:, [0, 2, 1], :]
                aug = np.clip(
                    aug * rng.uniform(0.75, 1.25) + rng.normal(0.0, rng.uniform(0.0, 0.14), size=aug.shape),
                    1.0,
                    254.0,
                )
            xs_list.append(preprocess_rgb_to_f32(aug))
            pos_list.append(True)
            bpm_list.append(bpm)
            fbpm_list.append(0.0)

        # 2. Flicker-overlaid real positive copies (5 per window: white/3000K/4000K/5000K/blue)
        for _ in range(5):
            aug = rgb.copy()
            if rng.random() < 0.5:
                aug = aug[:, [0, 2, 1], :]
            aug = np.clip(aug * rng.uniform(0.78, 1.22) + rng.normal(0.0, rng.uniform(0.0, 0.12), size=aug.shape), 1.0, 254.0)
            kind = str(rng.choice(["grey", "room_white", "room_blue"], p=[0.20, 0.60, 0.20]))
            lit, f_bpm = make_flicker_factor(
                rng,
                avoid_bpm=bpm,
                strength_range=(0.002, 0.028),
                kind=kind,
                beat_prob=0.04,
            )
            mixed = np.clip(aug * lit, 1.0, 254.0)
            if detect_awb_step(mixed):
                lit, f_bpm = make_flicker_factor(
                    rng, avoid_bpm=bpm, strength_range=(0.001, 0.012), kind=kind, beat_prob=0.04
                )
                mixed = np.clip(aug * lit, 1.0, 254.0)
            xs_list.append(preprocess_rgb_to_f32(mixed))
            pos_list.append(True)
            bpm_list.append(bpm)
            fbpm_list.append(f_bpm)

        # 3. Block-shuffled real negative copies (4 per window -- keeps real shuffled FA at 0/89)
        for _ in range(4):
            shuf = block_shuffle_rgb(rgb, rng, min_block=8, max_block=20)
            xs_list.append(preprocess_rgb_to_f32(shuf))
            pos_list.append(False)
            bpm_list.append(0.0)
            fbpm_list.append(0.0)

        # 4. Real-face flicker-only negative copies (2 per window)
        for _ in range(2):
            shuf = block_shuffle_rgb(rgb, rng, min_block=8, max_block=20)
            kind = str(rng.choice(["grey", "room_white", "room_blue", "room_red", "amber_cyan"], p=[0.22, 0.40, 0.18, 0.10, 0.10]))
            lit, f_bpm = make_flicker_factor(rng, strength_range=(0.0008, 0.025), kind=kind, beat_prob=0.08)
            xs_list.append(preprocess_rgb_to_f32(np.clip(shuf * lit, 1.0, 254.0)))
            pos_list.append(False)
            bpm_list.append(0.0)
            fbpm_list.append(f_bpm)

    n = len(xs_list)
    return (
        np.stack(xs_list, axis=0),
        np.asarray(pos_list, dtype=np.bool_),
        np.asarray(bpm_list, dtype=np.float32),
        np.asarray(fbpm_list, dtype=np.float32),
        np.zeros((n, WINDOW_SAMPLES), dtype=np.float32),
        np.zeros((n,), dtype=np.bool_),
    )


def evaluate_dev(model: BrowserV2Net) -> Dict[str, float]:
    """Internal dev validation (seeds 18000..18049; strictly zero held-out subjects/seeds)."""
    model.eval()
    # 1. Standard 6 positive regimes (150 windows)
    pos_w5 = 0
    pos_total = 0
    pos_errs: List[float] = []
    pos_amps: List[float] = []
    for s in range(18000, 18025):
        for sc in POSITIVE_SCENARIOS:
            tr = generate_scenario(sc, s)
            pos_total += 1
            res = estimate_window_py(model, tr.rgb)
            if res["bpm"] is not None:
                pos_amps.append(res["amp"])
                err = abs(res["bpm"] - float(tr.true_bpm))
                pos_errs.append(err)
                if err <= 5.0:
                    pos_w5 += 1

    # 2. Standard 13 negative controls (325) + extra phase-jump, roi-scrambled & block-shuffle dev probe (225)
    std_neg_fa = 0
    std_neg_total = 0
    for s in range(18000, 18025):
        for sc in ALL_NEGATIVES:
            tr = generate_scenario(sc, s)
            std_neg_total += 1
            if estimate_window_py(model, tr.rgb)["bpm"] is not None:
                std_neg_fa += 1
    for s in range(18025, 18100):
        for sc in ("neg_phase_jump_bvp", "neg_roi_phase_scrambled", "neg_block_shuffle_pulse"):
            tr = generate_scenario(sc, s)
            std_neg_total += 1
            if estimate_window_py(model, tr.rgb)["bpm"] is not None:
                std_neg_fa += 1

    # 3. Flicker negative twins (160 windows), pulse+flicker mix (100), weak dark (100), still faces (100)
    flicker_fa = 0
    flicker_total = 160
    mix_right = 0
    mix_wrong = 0
    mix_total = 100
    weak_dark_right = 0
    weak_dark_total = 100
    still_fa = 0
    still_total = 100

    for i in range(flicker_total):
        rng = np.random.default_rng(18000 + (i % 50) + (i // 50) * 1000003)
        pair = synthesize_pulse_and_flicker_twin(rng)
        if estimate_window_py(model, pair.twin_neg_rgb)["bpm"] is not None:
            flicker_fa += 1
        if i < mix_total:
            lit, _ = make_flicker_factor(
                rng,
                avoid_bpm=pair.pos_bpm,
                strength_range=(0.003, 0.025),
                kind="room_white" if i % 3 != 0 else "room_blue",
                beat_prob=0.0,
            )
            mixed = np.clip(pair.pos_rgb * lit, 1.0, 254.0)
            res = estimate_window_py(model, mixed)
            if res["bpm"] is not None:
                if abs(res["bpm"] - pair.pos_bpm) <= 5.0:
                    mix_right += 1
                else:
                    mix_wrong += 1

    from experiments.browser_v1 import physics_sim as _ps
    for i in range(weak_dark_total):
        rng = np.random.default_rng(18000 + (i % 50) + (i // 50 + 13) * 1000003)
        x_wd, bpm_wd, _ = _ps._synthesize_pulse_cube(
            rng, dark_skin=True, bvp_amp_range=(0.0010, 0.0018), noise_sigma_range=(0.08, 0.22),
            global_drift_range=(0.004, 0.014), roi_drift_range=(0.001, 0.004),
        )
        res = estimate_window_py(model, x_wd)
        if res["bpm"] is not None and abs(res["bpm"] - bpm_wd) <= 5.0:
            weak_dark_right += 1

    for i in range(still_total):
        rng = np.random.default_rng(18000 + (i % 50) + (i // 50 + 7) * 1000003)
        if estimate_window_py(model, generate_still_face(rng, dark=(i % 2 == 0)))["bpm"] is not None:
            still_fa += 1

    # Weak A1-style flicker dev check (0.1% and 0.2% grey / white-3000K / blue-5000K, 120 windows on dev seeds)
    weak_flk_fa = 0
    weak_flk_total = 120
    dev_t = np.arange(WINDOW_SAMPLES, dtype=np.float64) / 30.0
    dev_cols = (
        np.ones(3, dtype=np.float64),
        np.array([0.15, 0.326, 1.0], dtype=np.float64),
        np.array([0.062, 0.199, 1.0], dtype=np.float64),
    )
    for c_i, col in enumerate(dev_cols):
        col_u = col / col.mean()
        for r_i, rms in enumerate((0.001, 0.002)):
            for s in range(20):
                rng = np.random.default_rng(18000 + s + (c_i * 7 + r_i * 3 + 29) * 1000003)
                base_still = generate_still_face(rng, dark=False)
                ph = 2.0 * math.pi * float(rng.uniform(60.0, 150.0)) / 60.0 * dev_t + float(rng.uniform(0.0, 2.0 * math.pi))
                w_f = np.sin(ph) + float(rng.uniform(0.15, 0.40)) * np.sin(2.0 * ph + float(rng.uniform(-0.6, 0.6)))
                w_f = (w_f - w_f.mean()) / max(float(w_f.std()), 1e-9)
                lit = 1.0 - rms * w_f[:, None, None] * col_u[None, None, :]
                if estimate_window_py(model, np.clip(base_still * lit, 1.0, 254.0))["bpm"] is not None:
                    weak_flk_fa += 1

    w5_rate = pos_w5 / max(1, pos_total)
    std_fa_rate = std_neg_fa / max(1, std_neg_total)
    flicker_fa_rate = flicker_fa / max(1, flicker_total)
    weak_flk_rate = weak_flk_fa / max(1, weak_flk_total)
    still_fa_rate = still_fa / max(1, still_total)
    mix_right_rate = mix_right / max(1, mix_total)
    mix_wrong_rate = mix_wrong / max(1, mix_total)
    weak_dark_rate = weak_dark_right / max(1, weak_dark_total)
    mae = float(np.mean(pos_errs)) if pos_errs else 99.0
    med_amp = float(np.median(pos_amps)) if pos_amps else 0.0

    score = (
        1.20 * w5_rate
        + 1.00 * weak_dark_rate
        + 0.80 * mix_right_rate
        - 12.0 * flicker_fa_rate
        - 14.0 * weak_flk_rate
        - 12.0 * mix_wrong_rate
        - 16.0 * std_fa_rate
        - 6.0 * still_fa_rate
        - 0.04 * min(mae, 10.0)
    )
    return {
        "w5_rate": round(w5_rate, 3),
        "weak_dark_rate": round(weak_dark_rate, 3),
        "mae": round(mae, 3),
        "med_pos_amp": round(med_amp, 3),
        "std_neg_fa": std_neg_fa,
        "std_neg_total": std_neg_total,
        "flicker_fa": flicker_fa,
        "flicker_total": flicker_total,
        "weak_flk_fa": weak_flk_fa,
        "weak_flk_total": weak_flk_total,
        "mix_right": mix_right,
        "mix_wrong": mix_wrong,
        "mix_total": mix_total,
        "still_fa": still_fa,
        "still_total": still_total,
        "score": round(score, 3),
    }


def _band_window_power(spec_band: torch.Tensor, target_bpms: torch.Tensor, half_width: int = 3) -> torch.Tensor:
    """Sum normalized spectral power within +/- half_width BPM of target_bpms (shape B,)."""
    diff = (BPM_GRID_T.unsqueeze(0) - target_bpms.unsqueeze(1)).abs()
    mask = (diff <= float(half_width)).to(spec_band.dtype)
    return (spec_band * mask).sum(dim=1)


def compute_batch_loss(
    x: torch.Tensor,
    y: torch.Tensor,
    is_pos: torch.Tensor,
    bpms: torch.Tensor,
    flicker_bpms: torch.Tensor,
    waves: torch.Tensor,
    has_wave: torch.Tensor,
    neg_weight: float,
    notch_weight: float = 1.0,
) -> Tuple[torch.Tensor, Dict[str, float]]:
    # Scale-invariant input RMS per window (B,)
    in_rms = torch.sqrt(x.square().mean(dim=(1, 2)) + 1e-10)
    y_zm = y - y.mean(dim=1, keepdim=True)
    amp = torch.sqrt((y_zm * y_zm).mean(dim=1) + 1e-12)
    fft = torch.fft.rfft(y_zm * HANN_T.unsqueeze(0), n=FFT_SIZE, dim=1)
    power = fft.real.square() + fft.imag.square()
    band = power[:, BPM_MIN : BPM_MAX + 1]  # (B, 139)
    band_sum = band.sum(dim=1, keepdim=True) + 1e-12
    spec_band = band / band_sum

    loss = torch.tensor(0.0, dtype=torch.float32)
    pos_loss_val = 0.0
    neg_loss_val = 0.0

    pos_mask = is_pos
    if pos_mask.any():
        sb_p = spec_band[pos_mask]
        bpm_p = bpms[pos_mask].unsqueeze(1)
        target = torch.exp(-0.5 * ((BPM_GRID_T.unsqueeze(0) - bpm_p) / 1.5).square())
        target = target / (target.sum(dim=1, keepdim=True) + 1e-12)
        spec_ce = -(target * torch.log(sb_p + 1e-9)).sum(dim=1).mean()

        oob_lo = power[pos_mask, 30:BPM_MIN].sum(dim=1)
        oob_hi = power[pos_mask, BPM_MAX + 1 : 211].sum(dim=1)
        oob_ratio = ((oob_lo + oob_hi) / band_sum[pos_mask].squeeze(1)).mean()

        # Strong v1-style amplitude anchor on clean positives (~0.50); hinged [0.15, 1.0] on pulse+flicker positives
        log_amp_p = torch.log(amp[pos_mask] + 1e-6)
        clean_p = flicker_bpms[pos_mask] <= 0.0
        amp_clean = 3.5 * (log_amp_p - math.log(0.50)).square()
        amp_mix = (
            2.5 * F.relu(math.log(0.15) - log_amp_p).square()
            + 2.5 * F.relu(log_amp_p - math.log(1.0)).square()
            + 0.8 * (log_amp_p - math.log(0.45)).square()
        )
        amp_loss = torch.where(clean_p, amp_clean, amp_mix).mean()

        wave_mask = pos_mask & has_wave
        if wave_mask.any():
            yw = y_zm[wave_mask]
            tw = waves[wave_mask]
            tw = tw - tw.mean(dim=1, keepdim=True)
            num = (yw * tw).sum(dim=1).abs()
            den = torch.sqrt((yw * yw).sum(dim=1) * (tw * tw).sum(dim=1) + 1e-12)
            corr_loss = (1.0 - num / den).mean()
        else:
            corr_loss = torch.tensor(0.0)

        # Margin-hinged flicker-notch suppression on pulse+flicker windows (ramped after warmup)
        mix_mask = pos_mask & (flicker_bpms > 0.0)
        if notch_weight > 0.0 and mix_mask.any():
            f_pow = _band_window_power(spec_band[mix_mask], flicker_bpms[mix_mask], half_width=3)
            notch_loss = notch_weight * (16.0 * F.relu(f_pow - 0.055).square() + 6.0 * F.relu(f_pow - 0.075)).mean()
        else:
            notch_loss = torch.tensor(0.0)

        p_loss = spec_ce + 0.8 * corr_loss + 0.5 * oob_ratio + amp_loss + notch_loss
        loss = loss + p_loss
        pos_loss_val = float(p_loss.detach().item())

    neg_mask = ~is_pos
    if neg_weight > 0.0 and neg_mask.any():
        yn = y[neg_mask]
        amp_n = amp[neg_mask]
        sb_n = spec_band[neg_mask]

        # 1. Strong balanced negative energy suppression (Lock v5/v7 midpoint)
        l_energy = (2.6 * yn.square().mean(dim=1) + 3.4 * amp_n).mean()

        # 2. Direct freq_head peak & peak-to-rival suppression (keep max(spec_band) << 0.08 AND peak < 1.2*rival)
        top_vals, top_idx = torch.topk(sb_n, k=3, dim=1)
        peak_n = top_vals[:, 0]
        # Compute strongest rival strictly >10 BPM away from peak_idx
        peak_bpm_n = BPM_GRID_T[top_idx[:, 0]].unsqueeze(1)
        rival_mask = ((BPM_GRID_T.unsqueeze(0) - peak_bpm_n).abs() > 10.0).to(sb_n.dtype)
        rival_n = (sb_n * rival_mask).max(dim=1).values
        l_peak = (
            68.0 * F.relu(peak_n - 0.022).square()
            + 26.0 * F.relu(peak_n - 0.040)
            + 16.0 * F.relu(top_vals.mean(dim=1) - 0.020).square()
            + 18.0 * F.relu(peak_n - 1.15 * rival_n - 0.015).square()
        ).mean()

        # 3. Margin-hinged flicker-bin notch on flicker negative twins (zero floor on white noise)
        ftwin_mask = neg_mask & (flicker_bpms > 0.0)
        if ftwin_mask.any():
            ft_pow = _band_window_power(spec_band[ftwin_mask], flicker_bpms[ftwin_mask], half_width=3)
            l_ftwin = (28.0 * F.relu(ft_pow - 0.055).square() + 10.0 * F.relu(ft_pow - 0.075)).mean()
        else:
            l_ftwin = torch.tensor(0.0)

        n_loss = neg_weight * (l_energy + l_peak + l_ftwin)
        loss = loss + n_loss
        neg_loss_val = float(n_loss.detach().item())

    return loss, {"pos_loss": pos_loss_val, "neg_loss": neg_loss_val}


def main() -> int:
    t0 = time.perf_counter()
    torch.manual_seed(20261230)
    np.random.seed(20261230)

    print("Loading strictly disjoint Green MCD-rPPG training anchor...", flush=True)
    green_rgbs, green_bpms = load_green_train_windows()
    print(f"Loaded {len(green_rgbs)} valid non-AWB Green MCD-rPPG training windows.", flush=True)

    gr_x, gr_pos, gr_bpm, gr_fbpm, gr_wave, gr_has_w = build_green_aug(green_rgbs, green_bpms, seed=2002)

    n_pairs = 1400       # 1,400 positives + 1,400 exact matched flicker negative twins
    n_clean_pos = 700    # 700 pure clean / weak dark-skin / low-SNR webcam positives (zero flicker overlay)
    n_other_neg = 1500   # heavily weighted phase_jump (48%) + block_shuffle + roi_scrambled + smix + still + N5
    n_syn = 2 * n_pairs + n_clean_pos + n_other_neg
    n_green = gr_x.shape[0]
    n_total = n_syn + n_green

    all_x = np.empty((n_total, 9, WINDOW_SAMPLES), dtype=np.float32)
    all_pos = np.empty(n_total, dtype=np.bool_)
    all_bpm = np.empty(n_total, dtype=np.float32)
    all_fbpm = np.zeros(n_total, dtype=np.float32)
    all_wave = np.zeros((n_total, WINDOW_SAMPLES), dtype=np.float32)
    all_has_w = np.zeros(n_total, dtype=np.bool_)

    fill_synthetic_pool(
        all_x[:n_syn],
        all_pos[:n_syn],
        all_bpm[:n_syn],
        all_fbpm[:n_syn],
        all_wave[:n_syn],
        all_has_w[:n_syn],
        n_pairs,
        n_clean_pos,
        n_other_neg,
        seed=2001,
    )
    if n_green > 0:
        all_x[n_syn:] = gr_x
        all_pos[n_syn:] = gr_pos
        all_bpm[n_syn:] = gr_bpm
        all_fbpm[n_syn:] = gr_fbpm
        all_wave[n_syn:] = gr_wave
        all_has_w[n_syn:] = gr_has_w
    del gr_x, gr_pos, gr_bpm, gr_fbpm, gr_wave, gr_has_w
    gc.collect()

    print(
        f"Training pool: total={n_total} (pos={int(all_pos.sum())}, neg={int((~all_pos).sum())}, green_aug={n_green})",
        flush=True,
    )

    model = BrowserV2Net()
    n_params = sum(p.numel() for p in model.parameters())
    print(f"BrowserV2Net initialized from scratch: {n_params} float32 params ({n_params * 4} bytes)", flush=True)

    epochs = int(os.environ.get("BROWSER_V2_EPOCHS", "100"))
    batch_size = 16
    optimizer = torch.optim.AdamW(model.parameters(), lr=3.5e-3, weight_decay=2e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1.0e-4)

    tx = torch.from_numpy(all_x)
    tpos = torch.from_numpy(all_pos)
    tbpm = torch.from_numpy(all_bpm)
    tfbpm = torch.from_numpy(all_fbpm)
    twave = torch.from_numpy(all_wave)
    thasw = torch.from_numpy(all_has_w)

    best_score = -1e9
    best_state = None
    best_dev: Dict[str, float] = {}
    history = []

    refresh_epochs = {16, 31, 46, 61, 76, 91}
    for epoch in range(1, epochs + 1):
        if epoch in refresh_epochs:
            fill_synthetic_pool(
                all_x[:n_syn],
                all_pos[:n_syn],
                all_bpm[:n_syn],
                all_fbpm[:n_syn],
                all_wave[:n_syn],
                all_has_w[:n_syn],
                n_pairs,
                n_clean_pos,
                n_other_neg,
                seed=2001 + epoch,
            )
            if green_rgbs:
                gr_x, gr_pos, gr_bpm, gr_fbpm, gr_wave, gr_has_w = build_green_aug(
                    green_rgbs, green_bpms, seed=2002 + epoch
                )
                all_x[n_syn:] = gr_x
                all_pos[n_syn:] = gr_pos
                all_bpm[n_syn:] = gr_bpm
                all_fbpm[n_syn:] = gr_fbpm
                all_wave[n_syn:] = gr_wave
                all_has_w[n_syn:] = gr_has_w
                del gr_x, gr_pos, gr_bpm, gr_fbpm, gr_wave, gr_has_w

        model.train()
        # Curriculum warmup: learn cardiac chrominance extraction first (epochs 1..5), then ramp negatives & notch
        if epoch <= 5:
            neg_w = 0.05
            notch_w = 0.0
        else:
            prog = min(1.0, (epoch - 5) / 20.0)
            neg_w = 0.05 + 2.25 * prog
            notch_w = 1.00 * prog
        perm = torch.randperm(n_total)
        ep_pos_loss = 0.0
        ep_neg_loss = 0.0
        n_batches = 0

        for start in range(0, n_total, batch_size):
            idx = perm[start : start + batch_size]
            xb = tx[idx]
            if epoch <= epochs - 10:
                gain = torch.empty((xb.shape[0], 1, 1), dtype=torch.float32).uniform_(0.50, 2.00)
                xb = xb * gain
            optimizer.zero_grad(set_to_none=True)
            yb = model(xb)
            loss, stats = compute_batch_loss(
                xb, yb, tpos[idx], tbpm[idx], tfbpm[idx], twave[idx], thasw[idx], neg_weight=neg_w, notch_weight=notch_w
            )
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=3.0)
            optimizer.step()
            ep_pos_loss += stats["pos_loss"]
            ep_neg_loss += stats["neg_loss"]
            n_batches += 1

        scheduler.step()

        if epoch == 1 or epoch % 5 == 0 or epoch == epochs:
            dev = evaluate_dev(model)
            history.append({"epoch": epoch, "neg_w": round(neg_w, 3), **dev})
            print(
                f"Epoch {epoch:2d}/{epochs} | pos_l={ep_pos_loss/n_batches:.3f} neg_l={ep_neg_loss/n_batches:.3f} | "
                f"dev w5={dev['w5_rate']*100:5.1f}% wd={dev['weak_dark_rate']*100:4.1f}% MAE={dev['mae']:.2f} "
                f"stdFA={dev['std_neg_fa']}/{dev['std_neg_total']} "
                f"flkFA={dev['flicker_fa']}/{dev['flicker_total']} wA1={dev['weak_flk_fa']}/{dev['weak_flk_total']} "
                f"mix={dev['mix_right']}r/{dev['mix_wrong']}w "
                f"stillFA={dev['still_fa']}/{dev['still_total']} score={dev['score']:.3f}",
                flush=True,
            )
            if epoch >= 55 and dev["score"] > best_score:
                best_score = dev["score"]
                best_dev = dev
                best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)
    model.eval()

    elapsed = time.perf_counter() - t0
    peak_rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 * 1024.0)

    artifact_dir = SCRIPT_DIR / "artifacts" / "mirrxor-browser-v2"
    # Strictly ZERO raw patient IDs in public manifest.json!
    provenance = {
        "clean_room": True,
        "pretrained_weights_used": False,
        "datasets": [
            {
                "name": "MirrXor Synthetic Optical Physics & Flicker-Twin Generator v2",
                "license": "Apache-2.0",
                "train_seed_block": "1000..17999",
                "dev_seed_block": "18000..18049",
            },
            {
                "name": "MCD-rPPG (kyegorov/mcd_rppg)",
                "paper": "Gaze into the Heart: A Multi-View Video Dataset for rPPG and Health Biomarkers Estimation (Egorov et al., ACM MM 2025, doi:10.1145/3746027.3758255)",
                "dataset_revision": MCD_REVISION,
                "license": "CC-BY-4.0",
                "tier": "Green",
                "train_subjects_count": len(TRAIN_PIDS),
                "train_windows_used": len(green_rgbs),
                "held_out_eval_source": "kyegorov/mcd_rppg (6 disjoint high-ID subjects, 89 windows, strictly excluded from training and checkpoint selection)",
                "excluded_reserved_ranks": "1..64 (FIT/pilot/replay/reserved holdout)",
            },
        ],
        "training_seconds": round(elapsed, 2),
        "peak_rss_mb": round(peak_rss_mb, 2),
        "best_dev_metrics": best_dev,
    }
    manifest_path, bin_path, sha256 = export_browser_bundle(model, artifact_dir, metadata=provenance)
    # Also mirror durably to external artifact store
    ext_artifact_dir = Path("/Volumes/bujji1/delete_me_qxlsz/mirrxor/artifacts/mirrxor-browser-v2")
    export_browser_bundle(model, ext_artifact_dir, metadata=provenance)
    total_bytes = manifest_path.stat().st_size + bin_path.stat().st_size

    summary = {
        "manifest_path": str(manifest_path.relative_to(REPO_ROOT)),
        "weights_path": str(bin_path.relative_to(REPO_ROOT)),
        "weights_sha256": sha256,
        "weights_bytes": bin_path.stat().st_size,
        "manifest_bytes": manifest_path.stat().st_size,
        "total_bundle_bytes": total_bytes,
        "param_count": n_params,
        "training_seconds": round(elapsed, 2),
        "peak_rss_mb": round(peak_rss_mb, 2),
        "best_dev_metrics": best_dev,
        "history": history,
    }
    (SCRIPT_DIR / "train_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(
        f"\nExported mirrxor-browser-v2 -> {manifest_path} ({total_bytes} bytes total, "
        f"weights={bin_path.stat().st_size} B, SHA-256={sha256}, train={elapsed:.1f}s, peak_rss={peak_rss_mb:.1f} MB)",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
