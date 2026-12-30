#!/usr/bin/env python3
"""Clean-room single-threaded PyTorch training for MirrXor browser-v1.

Trains BrowserV1Net (1,832 float32 params, 7.16 KB) from scratch using ONLY:
  - First-party MirrXor synthetic optical physics & hard negative controls
    (train seeds 1000..17999; internal dev validation seeds 18000..18024)
  - Disjoint high-ID Green MCD-rPPG training split (CC BY 4.0,
    patient_ids {3220, 3235, 3254, 3315, 3345, 3348})

Strictly excludes locked evaluation seeds (21000..21099), parity seeds
(22000..22031), held-out Green MCD-rPPG subjects ({3363..3406}), and all
FIT/holdout/Red/Yellow datasets.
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

# Enforce single-threaded / low-RAM execution before importing torch/numpy
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
os.environ.setdefault("TMPDIR", "/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp")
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

from experiments.browser_v1.model_py import (
    BPM_MAX,
    BPM_MIN,
    BrowserV1Net,
    FFT_SIZE,
    WINDOW_SAMPLES,
    detect_awb_step,
    estimate_window_py,
    export_browser_bundle,
    preprocess_rgb_to_f32,
)
from experiments.browser_v1.physics_sim import (
    ALL_NEGATIVES,
    POSITIVE_SCENARIOS,
    block_shuffle_rgb,
    generate_scenario,
)

torch.set_num_threads(1)
try:
    torch.set_num_interop_threads(1)
except RuntimeError:
    pass

MCD_EXTRACTED_DIR = Path("/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache/mcd_green/extracted")
TRAIN_PIDS = (3220, 3235, 3254, 3315, 3345, 3348)
STEPS = ("before", "after")
BPM_GRID_T = torch.arange(BPM_MIN, BPM_MAX + 1, dtype=torch.float32)  # (139,)
HANN_T = torch.hann_window(WINDOW_SAMPLES, periodic=False, dtype=torch.float32)
LOG_TARGET_AMP = math.log(0.5)

# Weighted negative sampling emphasizing hard non-AWB-caught negatives (Lock v2)
NEG_TRAIN_WEIGHTS = np.array([
    0.02,  # neg_flat
    0.03,  # neg_white_indep
    0.03,  # neg_white_mix50
    0.05,  # neg_oob_36_39_186
    0.05,  # neg_smix30
    0.06,  # neg_smix50
    0.05,  # neg_smix60
    0.06,  # neg_illum_shared_band
    0.08,  # neg_ar2_narrow_noise
    0.13,  # neg_block_shuffle_pulse
    0.22,  # neg_phase_jump_bvp
    0.10,  # neg_periodic_illum
    0.12,  # neg_roi_phase_scrambled
], dtype=np.float64)
NEG_TRAIN_WEIGHTS /= NEG_TRAIN_WEIGHTS.sum()


def load_green_train_windows() -> Tuple[List[np.ndarray], List[float]]:
    """Load disjoint Green MCD-rPPG training windows (strictly TRAIN_PIDS only)."""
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
    waves: np.ndarray,
    has_wave: np.ndarray,
    n_pos: int,
    n_neg: int,
    seed: int,
) -> None:
    """Fill pre-allocated training pool arrays in-place (strictly bounded RAM)."""
    rng = np.random.default_rng(seed)
    pos_probs = np.array([0.18, 0.22, 0.20, 0.18, 0.11, 0.11], dtype=np.float64)
    for i in range(n_pos):
        sc = str(rng.choice(POSITIVE_SCENARIOS, p=pos_probs))
        tr = generate_scenario(sc, int(rng.integers(1000, 17999)))
        xs[i] = preprocess_rgb_to_f32(tr.rgb)
        is_pos[i] = True
        bpms[i] = float(tr.true_bpm)
        if tr.clean_wave is not None:
            waves[i] = tr.clean_wave.astype(np.float32)
            has_wave[i] = True
        else:
            has_wave[i] = False

    for i in range(n_neg):
        idx = n_pos + i
        sc = str(rng.choice(ALL_NEGATIVES, p=NEG_TRAIN_WEIGHTS))
        tr = generate_scenario(sc, int(rng.integers(1000, 17999)))
        x_f32 = preprocess_rgb_to_f32(tr.rgb)
        # Also expose the network to lower-amplitude smix/ar2/illum that would bypass AWB guard
        if sc in ("neg_smix30", "neg_smix50", "neg_smix60", "neg_ar2_narrow_noise", "neg_illum_shared_band", "neg_periodic_illum"):
            if rng.random() < 0.45:
                x_f32 = x_f32 * np.float32(rng.uniform(0.18, 0.65))
        xs[idx] = x_f32
        is_pos[idx] = False
        bpms[idx] = 0.0
        has_wave[idx] = False


def build_green_aug(
    green_rgbs: List[np.ndarray], green_bpms: List[float], seed: int, copies_per_win: int = 5
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    if not green_rgbs:
        return (
            np.zeros((0, 9, WINDOW_SAMPLES), dtype=np.float32),
            np.zeros((0,), dtype=np.bool_),
            np.zeros((0,), dtype=np.float32),
            np.zeros((0, WINDOW_SAMPLES), dtype=np.float32),
            np.zeros((0,), dtype=np.bool_),
        )
    rng = np.random.default_rng(seed)
    xs_list = []
    pos_list = []
    bpm_list = []
    for rgb, bpm in zip(green_rgbs, green_bpms):
        for k in range(copies_per_win):
            aug = rgb.copy()
            if k > 0:
                if rng.random() < 0.5:
                    aug = aug[:, [0, 2, 1], :]
                aug = np.clip(aug * rng.uniform(0.75, 1.20) + rng.normal(0.0, rng.uniform(0.0, 0.15), size=aug.shape), 5.0, 250.0)
            xs_list.append(preprocess_rgb_to_f32(aug))
            pos_list.append(True)
            bpm_list.append(bpm)
        for _ in range(3):
            shuf = block_shuffle_rgb(rgb, rng, min_block=8, max_block=20)
            xs_list.append(preprocess_rgb_to_f32(shuf))
            pos_list.append(False)
            bpm_list.append(0.0)
    n = len(xs_list)
    return (
        np.stack(xs_list, axis=0),
        np.asarray(pos_list, dtype=np.bool_),
        np.asarray(bpm_list, dtype=np.float32),
        np.zeros((n, WINDOW_SAMPLES), dtype=np.float32),
        np.zeros((n,), dtype=np.bool_),
    )


def evaluate_dev(model: BrowserV1Net) -> Dict[str, float]:
    """Stream internal dev validation split (seeds 18000..18024, zero cached RGB RAM)."""
    model.eval()
    pos_w5 = 0
    pos_acc = 0
    pos_total = 0
    pos_errs = []
    pos_amps = []
    for s in range(18000, 18025):
        for sc in POSITIVE_SCENARIOS:
            tr = generate_scenario(sc, s)
            pos_total += 1
            res = estimate_window_py(model, tr.rgb)
            if res["bpm"] is not None:
                pos_acc += 1
                pos_amps.append(res["amp"])
                err = abs(res["bpm"] - float(tr.true_bpm))
                pos_errs.append(err)
                if err <= 5.0:
                    pos_w5 += 1
    neg_fa = 0
    neg_total = 0
    for s in range(18000, 18025):
        for sc in ALL_NEGATIVES:
            tr = generate_scenario(sc, s)
            neg_total += 1
            if estimate_window_py(model, tr.rgb)["bpm"] is not None:
                neg_fa += 1
    w5_rate = pos_w5 / max(1, pos_total)
    fa_rate = neg_fa / max(1, neg_total)
    mae = float(np.mean(pos_errs)) if pos_errs else 99.0
    med_amp = float(np.median(pos_amps)) if pos_amps else 0.0
    score = w5_rate - 5.0 * fa_rate - 0.05 * min(mae, 10.0)
    return {
        "w5_rate": w5_rate,
        "pos_acc_rate": pos_acc / max(1, pos_total),
        "mae": mae,
        "med_pos_amp": round(med_amp, 5),
        "neg_fa_rate": fa_rate,
        "neg_fa_count": neg_fa,
        "neg_total": neg_total,
        "score": score,
    }


def compute_batch_loss(
    y: torch.Tensor,
    is_pos: torch.Tensor,
    bpms: torch.Tensor,
    waves: torch.Tensor,
    has_wave: torch.Tensor,
    neg_weight: float,
) -> Tuple[torch.Tensor, Dict[str, float]]:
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

        # Strong log-scale amplitude anchor around 0.5 so GELU stays in O(1) nonlinear regime
        amp_p = amp[pos_mask]
        amp_loss = (torch.log(amp_p + 1e-6) - LOG_TARGET_AMP).square().mean()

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

        p_loss = spec_ce + 0.8 * corr_loss + 0.5 * oob_ratio + 4.0 * amp_loss
        loss = loss + p_loss
        pos_loss_val = float(p_loss.detach().item())

    neg_mask = ~is_pos
    if neg_mask.any():
        yn = y[neg_mask]
        amp_n = amp[neg_mask]
        sb_n = spec_band[neg_mask]

        # 1. Bounded-gradient negative energy suppression (pushes ReLU gates to exact 0 without global collapse)
        l_energy = (3.0 * yn.square().mean(dim=1) + 4.0 * amp_n).mean()

        # 2. Direct freq_head peak suppression (keep max(spec_band) << 0.08 AND top-3 flat)
        top_vals, _ = torch.topk(sb_n, k=3, dim=1)
        peak_n = top_vals[:, 0]
        l_peak = (
            55.0 * F.relu(peak_n - 0.025).square()
            + 22.0 * F.relu(peak_n - 0.045)
            + 12.0 * F.relu(top_vals.mean(dim=1) - 0.022).square()
        ).mean()

        n_loss = neg_weight * (l_energy + l_peak)
        loss = loss + n_loss
        neg_loss_val = float(n_loss.detach().item())

    return loss, {"pos_loss": pos_loss_val, "neg_loss": neg_loss_val}


def main() -> int:
    t0 = time.perf_counter()
    torch.manual_seed(20261229)
    np.random.seed(20261229)

    print("Loading disjoint Green MCD-rPPG training anchor...", flush=True)
    green_rgbs, green_bpms = load_green_train_windows()
    print(f"Loaded {len(green_rgbs)} valid disjoint Green MCD-rPPG training windows.", flush=True)

    gr_x, gr_pos, gr_bpm, gr_wave, gr_has_w = build_green_aug(green_rgbs, green_bpms, seed=1002, copies_per_win=4)
    n_syn_pos = 1000
    n_syn_neg = 1400
    n_green = gr_x.shape[0]
    n_total = n_syn_pos + n_syn_neg + n_green

    all_x = np.empty((n_total, 9, WINDOW_SAMPLES), dtype=np.float32)
    all_pos = np.empty(n_total, dtype=np.bool_)
    all_bpm = np.empty(n_total, dtype=np.float32)
    all_wave = np.zeros((n_total, WINDOW_SAMPLES), dtype=np.float32)
    all_has_w = np.zeros(n_total, dtype=np.bool_)

    fill_synthetic_pool(
        all_x[: n_syn_pos + n_syn_neg],
        all_pos[: n_syn_pos + n_syn_neg],
        all_bpm[: n_syn_pos + n_syn_neg],
        all_wave[: n_syn_pos + n_syn_neg],
        all_has_w[: n_syn_pos + n_syn_neg],
        n_syn_pos,
        n_syn_neg,
        seed=1001,
    )
    if n_green > 0:
        s0 = n_syn_pos + n_syn_neg
        all_x[s0:] = gr_x
        all_pos[s0:] = gr_pos
        all_bpm[s0:] = gr_bpm
        all_wave[s0:] = gr_wave
        all_has_w[s0:] = gr_has_w
    del gr_x, gr_pos, gr_bpm, gr_wave, gr_has_w
    gc.collect()

    print(
        f"Training pool: total={n_total} (pos={int(all_pos.sum())}, neg={int((~all_pos).sum())}, green_aug={n_green})",
        flush=True,
    )

    model = BrowserV1Net()
    n_params = sum(p.numel() for p in model.parameters())
    print(f"BrowserV1Net initialized from scratch: {n_params} float32 params ({n_params * 4} bytes)", flush=True)

    epochs = 75
    batch_size = 16
    optimizer = torch.optim.AdamW(model.parameters(), lr=3.5e-3, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1.0e-4)

    tx = torch.from_numpy(all_x)
    tpos = torch.from_numpy(all_pos)
    tbpm = torch.from_numpy(all_bpm)
    twave = torch.from_numpy(all_wave)
    thasw = torch.from_numpy(all_has_w)

    best_score = -1e9
    best_state = None
    best_dev: Dict[str, float] = {}
    history = []

    for epoch in range(1, epochs + 1):
        # Refresh synthetic samples in-place every 15 epochs for richer coverage at <400 MB RAM
        if epoch in (16, 31, 46, 61):
            fill_synthetic_pool(
                all_x[: n_syn_pos + n_syn_neg],
                all_pos[: n_syn_pos + n_syn_neg],
                all_bpm[: n_syn_pos + n_syn_neg],
                all_wave[: n_syn_pos + n_syn_neg],
                all_has_w[: n_syn_pos + n_syn_neg],
                n_syn_pos,
                n_syn_neg,
                seed=1001 + epoch,
            )

        model.train()
        neg_w = min(2.2, 0.25 + 1.95 * (epoch / 10.0))
        perm = torch.randperm(n_total)
        ep_pos_loss = 0.0
        ep_neg_loss = 0.0
        n_batches = 0

        for start in range(0, n_total, batch_size):
            idx = perm[start : start + batch_size]
            xb = tx[idx]
            if epoch <= epochs - 8:
                gain = torch.empty((xb.shape[0], 1, 1), dtype=torch.float32).uniform_(0.75, 1.30)
                xb = xb * gain
            optimizer.zero_grad(set_to_none=True)
            yb = model(xb)
            loss, stats = compute_batch_loss(yb, tpos[idx], tbpm[idx], twave[idx], thasw[idx], neg_weight=neg_w)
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
                f"dev w5={dev['w5_rate']*100:5.1f}% MAE={dev['mae']:.2f} amp={dev['med_pos_amp']:.3f} "
                f"FA={dev['neg_fa_count']}/{dev['neg_total']} ({dev['neg_fa_rate']*100:.2f}%) score={dev['score']:.4f}",
                flush=True,
            )
            if dev["score"] > best_score:
                best_score = dev["score"]
                best_dev = dev
                best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)
    model.eval()

    elapsed = time.perf_counter() - t0
    peak_rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 * 1024.0)

    artifact_dir = SCRIPT_DIR / "artifacts" / "mirrxor-browser-v1"
    provenance = {
        "clean_room": True,
        "pretrained_weights_used": False,
        "datasets": [
            {
                "name": "MirrXor Synthetic Optical Physics Generator v1",
                "license": "Apache-2.0 (first-party)",
                "train_seed_block": "1000..17999",
                "dev_seed_block": "18000..18024",
            },
            {
                "name": "MCD-rPPG (kyegorov/mcd_rppg)",
                "license": "CC-BY-4.0",
                "tier": "Green",
                "train_patient_ids": list(TRAIN_PIDS),
                "train_windows_used": len(green_rgbs),
                "excluded_fit_holdout_ranks": "1..64 (patient_id <= 2110)",
            },
        ],
        "training_seconds": round(elapsed, 2),
        "peak_rss_mb": round(peak_rss_mb, 2),
        "best_dev_metrics": best_dev,
    }
    manifest_path, bin_path, sha256 = export_browser_bundle(model, artifact_dir, metadata=provenance)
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
        f"\nExported mirrxor-browser-v1 -> {manifest_path} ({total_bytes} bytes total, "
        f"weights SHA-256={sha256}, train={elapsed:.1f}s, peak_rss={peak_rss_mb:.1f} MB)",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
