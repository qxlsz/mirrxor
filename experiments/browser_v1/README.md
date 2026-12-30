# MirrXor `browser-v1` Clean-Room Temporal rPPG Model — Preregistration Lock

> **Status:** PREREGISTERED (committed and pushed prior to any training, data extraction, or evaluation).  
> **Branch:** `qxlsz/browser-v1-blood` (base `origin/main` `82d05c1`)  
> **Scope:** Clean-room design, training, pure-JS float32 parity verification, synthetic + negative-control + disjoint Green real-human cross-check, and Hugging Face model card draft under `experiments/browser_v1/`. Zero production edits to `mac_app/`, `macpulse/`, `webapp/`, locked judges, or holdouts. Zero Hugging Face upload in this branch.

---

## 1. Clean-Room Provenance & Zero-Taint Boundary

Per MirrXor's release-rights audit (`origin/qxlsz/sprint-bilingual-dataset-licenses:docs/dataset-license-release-rights.md`, commit `85a8af6`):

- **Zero external pretrained weights:** All parameters are trained from scratch from random initialization by MirrXor. Neither `RhythmFormer`, `PhysFormer`, nor any frozen `v0.4` weights are used for initialization, distillation, or threshold tuning.
- **Zero Red or Yellow datasets:** `PURE`, `VIPL-HR`, `MMPD`, `COHFACE`, `BP4D+`, `RLAP-rPPG`, `SCAMPS` (R-UDA NC), `UBFC-rPPG`, and `MR-NIRP` are strictly excluded.
- **Zero FIT / pilot / replay / reserved holdout access:** All MCD-rPPG frontal after-exercise ranks `1..64` (`patient_id <= 2110`, covering `FIT`, `pilot`, `replay23`, `replay41`, `replay49`, and `reserved 57..64` in `temporal_audit/lock.json`) are strictly untouched.
- **Approved Green-only data sources:**
  1. **First-party MirrXor Synthetic Optical Physics Generator** (clean-room, zero external rights encumbrance): Beer-Lambert hemoglobin BVP modulation, Fitzpatrick I–VI skin reflectance and melanin BVP attenuation, variable-frame-rate (VFR) capture jitter + 30 Hz linear resampling, AWB step transients, H.264/quantization blocking noise, slow illumination/posture drift, spatial high/low `common` regimes, and all 12 hard negative-control families from `v0.11` / `experiments/shared_noise_guard/` plus out-of-band `36/39/186 BPM` tones.
  2. **MCD-rPPG (`kyegorov/mcd_rppg`, CC BY 4.0 — Green tier)**, strictly restricted to high-ID disjoint participants (`patient_id >= 3220`, lexical ranks `>= 145`, >80 participants past rank `64`):
     - **Disjoint Green Training Anchor (6 subjects, `before` + `after` = 12 frontal clips):** `patient_id` ∈ `{3220, 3235, 3254, 3315, 3345, 3348}`
     - **Disjoint Green Offline Cross-Check Split (6 strictly held-out subjects, `before` + `after` = 12 frontal clips):** `patient_id` ∈ `{3363, 3364, 3385, 3394, 3401, 3406}`
     - Zero raw videos, face crops, or contact traces are committed to git or packaged for Hugging Face; all temporary caches live strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache/mcd_green/`.

---

## 2. Locked Model Architecture (`mirrxor-browser-v1`)

Designed for **100% drop-in compatibility** with `webapp/public/model_runtime.mjs` (`format: "mirrxor-browser-weights-v1"`, `architecture: "temporal_conv1d"`):

### 2.1 Input & Fail-Closed Front-End
- **Window geometry:** `T = 600` frames at `fs = 30.0 Hz` (`20.0 s`), `3` facial ROIs (forehead, left cheek, right cheek) × `3` RGB channels `(600, 3, 3)`.
- **Fail-closed guards (before neural forward pass):**
  1. Strict finiteness check on all `5,400` RGB scalars (`non_finite_input`).
  2. Exact `detect_awb_step` dual-scale log-ratio AWB step guard (`awb_step`, matching `macpulse/features.py` and `webapp/public/model_runtime.mjs`).
- **Channel preprocessing (exact `runTemporalConv1DGraph` contract):**
  - Channel index `ch = r * 3 + c` for `r ∈ {0, 1, 2}`, `c ∈ {0, 1, 2}` → shape `(9, 600)` float32.
  - `x[ch, t] = f32(rgb[t][r][c] / max(1.0, mean_t(rgb[:, r, c])) - 1.0)`.
  - No per-channel `layernorm` before Layer 1 so exact `[1, 1, 1]` illumination ratios and cross-ROI amplitude ratios are preserved.

### 2.2 Sequential Float32 Dilated Conv1D Graph (`bias = False` everywhere)
Every convolutional layer omits bias so any flat/constant RGB trace (`x === 0`) maps identically to `y === 0.0` (`amp = 0 < 1e-6`, guaranteed `0%` FA on `neg_flat`), while `ReLU` gates in Layers 5–6 allow exact zero-silencing of non-BVP, phase-incoherent, or temporally broken windows:

| Layer | Type | Shape / Config | Receptive Field | Params (f32) |
|---|---|---|---:|---:|
| 1 | `conv1d` + `gelu` (tanh approx) | `9 → 12`, `k=5`, `pad=2`, `dil=1`, `bias=False` | 5 frames (`0.17 s`) | 540 |
| 2 | `conv1d` + `gelu` (tanh approx) | `12 → 10`, `k=3`, `pad=2`, `dil=2`, `bias=False` | 9 frames (`0.30 s`) | 360 |
| 3 | `conv1d` + `gelu` (tanh approx) | `10 → 10`, `k=3`, `pad=4`, `dil=4`, `bias=False` | 17 frames (`0.57 s`) | 300 |
| 4 | `conv1d` + `gelu` (tanh approx) | `10 → 8`, `k=3`, `pad=8`, `dil=8`, `bias=False` | 33 frames (`1.10 s`) | 240 |
| 5 | `conv1d` + `relu` | `8 → 8`, `k=3`, `pad=16`, `dil=16`, `bias=False` | 65 frames (`2.17 s`) | 192 |
| 6 | `conv1d` + `relu` | `8 → 8`, `k=3`, `pad=32`, `dil=32`, `bias=False` | 129 frames (`4.30 s`) | 192 |
| 7 | `conv1d` | `8 → 1`, `k=1`, `pad=0`, `dil=1`, `bias=False` | 129 frames (`4.30 s`) | 8 |
| 8 | `freq_head` | `mode="waveform"` (1800-pt Hann FFT, `42..180` BPM search, `55..165` BPM accept, `amp >= 1e-6`, `bestPow >= 0.08`, `bestPow >= 1.5 * rival`, out-of-band veto) | `20.0 s` | 0 |

- **Total parameters:** **1,832 float32 weights** = **7,328 bytes (`7.16 KB`)** (`<= 500 KB` budget).
- **Receptive field:** **129 frames (`4.30 s`)**, covering `4–11` cardiac cycles to expose `0.27–0.67 s` block shuffling and short-coherence AR(2)/smoothed noise.

### 2.3 Training Objective (Single-Threaded PyTorch, Random Init)
Trained strictly single-threaded (`OMP_NUM_THREADS=1`, `torch.set_num_threads(1)`, `< 400 MB` RAM) with AdamW + cosine schedule on balanced minibatches of positive cardiac windows (synthetic physics + disjoint Green MCD-rPPG training windows) and hard negative controls:
- **Positive loss:** Spectral cross-entropy against a Gaussian peak (`sigma = 1.5 BPM`) on the exact 1800-pt Hann-windowed power spectrum (`42..180 BPM`) + negative Pearson correlation with the clean ground-truth BVP wave (synthetic windows) + out-of-band energy penalty (`[30..41] ∪ [181..210]`) + amplitude floor hinge `relu(0.15 - std(y))`.
- **Negative loss:** Direct waveform energy suppression (`mean(y^2)` driving `std(y) -> 0` through Layers 5–6 `ReLU` gates) + differentiable `freq_head` peak-suppression hinge (`relu(max(spec[42..180]) - 0.04)` and `relu(peak / (rival + 1e-8) - 1.15)`).
- **Training seed block:** `1000..19999` (strictly disjoint from locked evaluation seed block `21000..21099` and parity seed block `22000..22031`).

---

## 3. Locked Evaluation Suites & Gates

### 3.1 Disjoint Seed Policy
- **Training:** synthetic seeds `1000..19999` + Green MCD-rPPG subjects `{3220, 3235, 3254, 3315, 3345, 3348}`.
- **Locked Evaluation Benchmark:** synthetic seeds `21000..21099` (`100` trials per scenario × `19` scenarios = `1,900` trials, plus `10` NaN/Inf and `50` AWB step safety checks) + Green MCD-rPPG held-out subjects `{3363, 3364, 3385, 3394, 3401, 3406}`.
- **JS-vs-Python Parity Suite:** synthetic seeds `22000..22031` (`32` mixed positive/negative/edge windows).

### 3.2 Locked Synthetic Scenarios (19 Scenarios × 100 Seeds = 1,900 Trials)
- **Positive Cardiac Scenarios (6 scenarios, 600 trials):**
  1. `pos_clean`: Standard Fitzpatrick II–IV skin, clean BVP + physiological 2nd harmonic + gentle HRV drift (`58..155 BPM`).
  2. `pos_moderate_snr`: Realistic webcam sensor noise + slow illumination drift + mild per-ROI jitter.
  3. `pos_dark_skin_melanin`: Fitzpatrick V–VI low skin reflectance (`RGB ~ [60..95, 42..70, 32..55]`) with melanin-attenuated BVP modulation (`0.40–0.65×` relative amplitude) + camera noise.
  4. `pos_vfr_h264_stressed`: Variable-frame-rate capture jitter (`24–31 Hz` jittered timestamps linearly resampled to 30 Hz) + H.264-like temporal quantization/staircase blocking noise + mild illumination drift.
  5. `pos_high_common_starved`: Strong global illumination drift (`common > 0.95`, regime starved by `v0.4`).
  6. `pos_low_common_starved`: Independent per-ROI slow motion/clutter (`common < 0.40`, regime starved by `v0.4`).
- **Negative-Control Scenarios (13 scenarios, 1,300 trials):**
  - *Legacy (4):* `neg_flat`, `neg_white_indep`, `neg_white_mix50`, `neg_oob_36_39_186` (strong out-of-band `36 / 39 / 186 BPM` tones).
  - *Partly-shared smoothed/bandlimited noise (5 — `v0.11` / `shared_noise_guard`):* `neg_smix30`, `neg_smix50`, `neg_smix60`, `neg_illum_shared_band`, `neg_ar2_narrow_noise`.
  - *Shuffled & adversarial decoys (4 — `v0.11` / `shared_noise_guard`):* `neg_block_shuffle_pulse`, `neg_phase_jump_bvp`, `neg_periodic_illum`, `neg_roi_phase_scrambled`.
- **Fail-Closed Safety Checks (60 trials):** `10` NaN/Inf corrupted windows + `50` AWB step windows (3–15% channel-ratio step transients superimposed on valid pulses).

### 3.3 Locked Pass/Fail Gates

| Gate | Requirement |
|---|---|
| **G1 · Footprint & Schema** | Exported `manifest.json + weights.bin <= 500 KB`, valid `mirrxor-browser-weights-v1` schema, verified SHA-256, 100% finite float32 tensors. |
| **G2 · JS-vs-Python Parity & Latency** | `max_abs_diff < 1e-5` across all `32 × 600` waveform outputs, `100%` BPM & accept/reject decision parity, median pure-JS `estimate()` latency `< 5.0 ms` per 20 s window. |
| **G3 · Fail-Closed Safety** | `100%` rejection (`0` accepts) on `10/10` NaN/Inf windows, `50/50` AWB step windows, and `0/100` (`0%`) FA on `neg_flat`. |
| **G4 · Synthetic Positive Accuracy** | `pos_clean`: yield-within-5 `>= 95%`, MAE `<= 1.0 BPM`; `pos_moderate_snr`: yield-within-5 `>= 90%`, MAE `<= 1.5 BPM`; `pos_dark_skin_melanin` & `pos_vfr_h264_stressed`: yield-within-5 `>= 85%`, MAE `<= 2.0 BPM`; `pos_high_common_starved` & `pos_low_common_starved`: yield-within-5 `>= 85%` each. |
| **G5 · Negative-Control FA (`<= 1.0%`)** | Legacy negatives `<= 1.0%` (`<= 4/400`), partly-shared smoothed/bandlimited noise `<= 1.0%` (`<= 5/500`), shuffled & adversarial decoys `<= 1.0%` (`<= 4/400`), and overall negative FA `<= 1.0%` (`<= 13/1300`). |
| **G6 · Disjoint Green MCD-rPPG Cross-Check** | On held-out subjects `{3363, 3364, 3385, 3394, 3401, 3406}` (disjoint from training and FIT/holdouts): accepted MAE `<= 6.0 BPM` with non-trivial coverage (`>= 20%` of valid windows) AND `<= 5.0%` FA on block-shuffled copies of the same real-human windows. Report alongside built-in POS baseline. |
| **G7 · Resource & Cache Cap** | Single-threaded execution (`OMP_NUM_THREADS=1`), peak RSS `< 400 MB`, zero writes to `/tmp`, `~/.cache`, or `~/Library/Caches`. |

---

## 4. Preregistered Predictions (Falsifiable Before Training)

- **P1 (Footprint, speed & parity):** `mirrxor-browser-v1` (`1,832` params, `7.16 KB` binary weights) will achieve median JS inference latency in `2.2–3.8 ms` (`< 5.0 ms`) and JS-vs-Python float32 waveform `max_abs_diff < 5e-6` (`< 1e-5`).
- **P2 (Hard-negative discrimination):** Joint training on all 12 hard negative controls with differentiable peak/energy suppression will cut standalone `temporal_conv1d + freq_head` FA from `v0.4`'s `~36%` (`smix`) and `~12.5%` (`shuffled`) down to `<= 1.0%` overall, with `neg_ar2_narrow_noise` and `neg_block_shuffle_pulse` expected to be the tightest margin cases.
- **P3 (Dark-skin & spatial-starved recovery):** Removing `v0.4`'s broadband `common ∈ [0.45, 0.90]` gate and training across Fitzpatrick V–VI melanin attenuation will achieve `>= 85%` yield-within-5 on `pos_dark_skin_melanin`, `pos_high_common_starved`, and `pos_low_common_starved`.
- **P4 (Disjoint Green real-human transfer):** Including 6 disjoint Green MCD-rPPG training subjects alongside synthetic physics will yield `<= 6.0 BPM` accepted MAE on the 6 held-out Green MCD-rPPG subjects while suppressing block-shuffled copies of those same real videos to `<= 5%` FA. (No clinical validity or population generalization is claimed from 6 held-out subjects.)

---

## 5. Lock v1 Outcome & Preregistered Lock v2 Amendment (Fresh Seeds `31000..31099`)

> **Lock v1 Audit (`results_v1.json`, seeds `21000..21099`):** Passed **6 of 7 gates** (`G1` 11.1 KB, `G2` `3.30e-6` max diff / `3.16 ms` in `model_runtime.mjs`, `G3` 100% NaN/AWB/flat rejection, `G4` 100/100 w5 on clean/mod/dark-skin/VFR-H264/low-common & 89/100 on high-common with `0.24–0.27 BPM` MAE, `G6` 27/89 = 30.3% coverage & **1.07 BPM MAE** with 26/27 within-5 and 1/89 = 1.12% shuffled FA on 6 held-out Green MCD-rPPG subjects, `G7` eval 238 MB RSS). **Two deficits blocked full Lock v1 sign-off:**
> 1. `G5` missed its shuffled/adversarial sub-gate by **1 single trial** (`5/400 = 1.25%` vs `<= 4/400 = 1.00%`: specifically `4/100` on `neg_phase_jump_bvp` and `1/100` on `neg_roi_phase_scrambled`, while legacy `0/400`, smoothed-shared `0/500`, `neg_block_shuffle_pulse` `0/100`, `neg_periodic_illum` `0/100`, and overall negative FA `5/1300 = 0.38%` all passed).
> 2. Training peak RSS (`train_summary_v1.json`) reached `449.5 MB` (exceeding the `< 400 MB` training cap even though evaluation stayed at `238.0 MB`).

### Preregistered Lock v2 Changes (Committed Before v2 Retraining or Scoring)
- **Architecture:** Unchanged (`BrowserV1Net`, `1,832` float32 params, `7,328` bytes, exact `model_runtime.mjs` compatibility).
- **Training adjustment (strictly on train seeds `1000..17999` + dev seeds `18000..18024`):**
  1. Upweight `neg_phase_jump_bvp` (`0.12 → 0.22`) and `neg_roi_phase_scrambled` (`0.08 → 0.12`) in the negative training sampler and extend schedule to `75` epochs with a slightly tighter negative peak margin (`0.025`).
  2. Reduce training pool memory footprint (`n_syn_pos=1000, n_syn_neg=1400`, `batch_size=16`, in-place refresh every 15 epochs) so **both training AND evaluation peak RSS stay strictly `< 400 MB`**.
- **Fresh untouched locked evaluation seed blocks (zero reuse of `21000..21099` for gate scoring):**
  - **Locked synthetic evaluation:** seeds `31000..31099` (`19` scenarios × `100` seeds = `1,900` trials + `10` NaN/Inf + `50` AWB steps).
  - **Locked parity suite:** seeds `32000..32031` (`32` mixed windows).
  - **Additional transparent diagnostic (non-gating):** report neural-only FA on low-amplitude (`0.35×`) `smix30/50/60` and `ar2_narrow_noise` that bypass `detect_awb_step`, verifying that the trained Conv1D weights themselves suppress smoothed-shared noise independently of the AWB front-end.
- **Lock v2 Prediction:** All 7 gates (`G1..G7`, including training peak RSS `< 400 MB` and `<= 4/400` shuffled/adversarial FA on fresh seeds `31000..31099`) will PASS while maintaining `<= 0.35 BPM` synthetic MAE, `>= 95%` clean/dark-skin/VFR-H264 yield-within-5, and `<= 2.5 BPM` held-out Green MCD-rPPG MAE.

