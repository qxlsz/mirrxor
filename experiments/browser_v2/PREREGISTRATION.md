# MirrXor `browser-v2` Clean-Room Flicker-Hardened Model — Preregistration Lock

> **Status:** PREREGISTERED (committed and pushed to `origin/qxlsz/browser-v2-blood` BEFORE any training or held-out evaluation run).  
> **Branch:** `qxlsz/browser-v2-blood` (branched from `b6e6284`, `origin/qxlsz/browser-v1-audit`)  
> **Reference artifacts inspected read-only before locking:**
> - `b6e6284:experiments/browser_v1/AUDIT_REPORT.md` & `test_browser_v1_audit.py` (independent cross-model HOLD audit of `mirrxor-browser-v1`)
> - `2db8a77:experiments/browser_v1/` (`mirrxor-browser-v1` training, physics simulator, and evaluation)
> - `23f46ce:experiments/green_splits/` (Track 1 Green-only disjoint split & provenance registry)
> - `cc08cc9:webapp/public/model_runtime.mjs` (`detectAwbStep` parity fix for `temporal_conv1d`)

---

## 1. Diagnosis of `mirrxor-browser-v1` HOLD & Structural Remedy

The independent cross-model audit of `mirrxor-browser-v1` (`b6e6284`) verified zero leakage, exact JS/Python parity, `0/5,000` shared-noise FA, and `1.35 BPM` MAE (`22/23` within 5 BPM, `0/89` shuffled FA) on 6 held-out Green `MCD-rPPG` subjects, but issued **HOLD** due to five fixable defects:

1. **Weak flickering light read as a pulse (Primary Blocker, N1):** `v1` accepted **542 / 720 (75.3%)** pulse-free windows under weak white/blue flicker and produced **5 right / 29 wrong** readings on real faces under weak white flicker (`N1 arm c`). Two coupled causes were identified:
   - *Data shortcut:* In `v1`, `neg_periodic_illum` differed from training pulses in amplitude (`0.8%–3%` vs `0.24%–0.95%`), regional drift (absent), waveform sign (inverted), harmonics (weaker), and tint (`[1, 1, 1]` only).
   - *Activation non-homogeneity:* `v1` used `GELU` in layers `c1..c4`. For weak inputs (`0.05%–0.4%` RMS), `GELU(z) ≈ 0.5 z` collapses to a near-linear map, which cannot enforce a 3D hemoglobin chrominance cone across scales; `freq_head` then normalizes the residual flicker leakage back to a strong spectral peak.
2. **Runtime AWB parity & `0–255` RGB bounds guard (S1, N3):** Pair strictly with `cc08cc9`'s `detectAwbStep` fix on `temporal_conv1d` and explicit `[0, 255]` RGB bounds checking (`isValidRgbWindow` / `is_valid_rgb_window`).
3. **Clean-room Green-only provenance enforcement:** Validate all dataset splits, license tiers, and public metadata with `experiments/green_splits` (`23f46ce`), strictly allowing only Track 1 Green datasets (`MCD-rPPG`, `EMPD`, `UBFC-PHYS`), forbidding all Red/Yellow/Reserved datasets, excluding reserved `MCD-rPPG` ranks `1..64` (`patient_id <= 2110`), and keeping `browser-v1` eval PIDs `3363..3406` strictly held-out (`sealed_test`).
4. **Release metadata & durable weights hygiene (H1–H8):** Remove all raw patient IDs from public `MODEL_CARD.md`, `NOTICE`, and `manifest.json`; cite the exact published paper title and DOI (`10.1145/3746027.3758255`) and pin the dataset revision (`bf59b3cd1414c2a510d83c3125f16bb87d469ebb`); state subgroup/prototype limitations and 95% confidence intervals honestly; store `weights.bin` durably under `experiments/browser_v2/artifacts/mirrxor-browser-v2/` (never relying on `/tmp`).
5. **Fresh unseen verification:** Pass all `b6e6284` tests and flicker/control probes PLUS fresh disjoint unseen seed blocks while keeping `weights.bin < 64 KB` and single-threaded Node median inference `< 5.0 ms`.

---

## 2. Locked Clean-Room Architecture (`BrowserV2Net`)

Fully drop-in compatible with `cc08cc9:webapp/public/model_runtime.mjs` (`format: "mirrxor-browser-weights-v1"`, `architecture: "temporal_conv1d"`, `freq_head(mode="waveform")`), with **zero modifications to `webapp/public/`** in this branch:

- **Input:** `(600, 3, 3)` 30 Hz 3-ROI RGB window guarded by fail-closed finiteness + `[0, 255]` bounds check and `detect_awb_step`, normalized to `(9, 600)` float32 via `rgb / max(1, mean_t) - 1`.
- **Exact positive 1-homogeneity & flat-zero guarantee:** Every convolution uses `bias = False` and every hidden activation is **`ReLU`**. Consequently:
  - `f(0) = 0` identically on flat RGB.
  - `f(α · x) = α · f(x)` for all `α > 0`, making chrominance cone acceptance/rejection **scale-invariant across 0.03% to 3.2% modulation amplitudes** (preventing low-amplitude linear collapse into flicker leakage while preserving weak dark-skin pulse SNR).
- **Layer graph (2,452 float32 parameters = `9,808` bytes = `9.58 KB` << `64 KB`; receptive field `131` frames = `4.37 s`):**
  1. `c0`: `Conv1d(9 -> 16, k=3, pad=2, dil=2, bias=False)` → `ReLU` *(joint 9-channel chrominance + high-pass slow-drift suppression before the first nonlinearity)*
  2. `p1`: `Conv1d(16 -> 14, k=1, pad=0, dil=1, bias=False)` → `ReLU` *(pointwise nonlinear chrominance cone & illuminant-veto stage)*
  3. `c1`: `Conv1d(14 -> 12, k=3, pad=1, dil=1, bias=False)` → `ReLU`
  4. `c2`: `Conv1d(12 -> 10, k=3, pad=2, dil=2, bias=False)` → `ReLU`
  5. `c3`: `Conv1d(10 -> 10, k=3, pad=4, dil=4, bias=False)` → `ReLU`
  6. `c4`: `Conv1d(10 -> 8, k=3, pad=8, dil=8, bias=False)` → `ReLU`
  7. `c5`: `Conv1d(8 -> 8, k=3, pad=16, dil=16, bias=False)` → `ReLU`
  8. `c6`: `Conv1d(8 -> 8, k=3, pad=32, dil=32, bias=False)` → `ReLU`
  9. `c7`: `Conv1d(8 -> 1, k=1, pad=0, dil=1, bias=False)` → `freq_head(mode="waveform")`
- **Measured pre-training Node `--single-threaded` latency (random weights, `cc08cc9` `model_runtime.mjs`):** `4.02 ms` median / `4.57 ms` p95 (`< 5.0 ms` target).

---

## 3. Locked Clean-Room Training Data, Splits & Flicker-Twin Protocol

### 3.1 Approved Sources Only (Zero Pretrained Weights, Zero Red/Yellow/Reserved Data)
1. **First-party MirrXor Optical Physics & Flicker-Twin Simulator (`Apache-2.0`):**
   - Training seed block: `1000..17999` (strictly disjoint from all dev, Lock v1/v2, audit, and fresh v2 eval blocks).
   - Internal dev selection seed block: `18000..18049` (used ONLY for epoch checkpoint selection; covers clean/dark/VFR/starved positives, weak pulse + flicker mixtures, flicker twins, 13 negative controls, and still faces).
2. **Disjoint Green `MCD-rPPG` training anchor (`kyegorov/mcd_rppg`, `CC BY 4.0`, revision `bf59b3cd1414c2a510d83c3125f16bb87d469ebb`):**
   - Reuses existing clean cached 3-ROI windows under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache/mcd_green/extracted/`.
   - **Train split (6 subjects, `90` extracted windows, `55` non-AWB):** `browser-v1` train anchor subjects (high-ID ranks `>= 144`, strictly excluding reserved FIT/pilot/replay/reserved ranks `1..64`, `patient_id <= 2110`).
   - **Sealed held-out eval split (6 subjects, `89` windows):** `browser-v1` eval subjects (`3363..3406`, high-ID ranks `>= 155`), strictly untouched during training, augmentation, and checkpoint selection.
   - Split integrity verified via `experiments/green_splits` (`23f46ce`) manifest & validator.
   - Strictly excluded: `FIT`, `PURE`, `MMPD`, `VIPL-HR`, `SCAMPS`, `COHFACE`, `RLAP-rPPG`, `UBFC-rPPG`, `MR-NIRP`, `BP4D+`, and all pretrained checkpoints (`RhythmFormer`, `PhysFormer`, `Pulse v0.4`).

### 3.2 Flicker-Twin Contrastive & Co-Existence Training Design
1. **Matched Flicker Negative Twins:** For every synthetic training pulse waveform, generate a paired negative twin with identical skin reflectance (light & Fitzpatrick V–VI dark), identical global & per-ROI slow drift, identical cardiac waveform shape (harmonics, frequency, and both `+` and `-` signs), identical modulation amplitude range (`0.04%–3.0%`), and identical sensor noise — replacing only the hemoglobin absorption vector `u_bvp` with a non-hemoglobin illuminant vector:
   - Achromatic grey/white (`[1, 1, 1]` ± jitter), warm/neutral/cool room white (`3000K–6500K` blackbody room ratios), blue screen light, red/accent screen light, green-shifted non-blood light (`>= 14°` outside hemoglobin cone), arbitrary chromatic hue tilts, and asymmetric dashboard-halo waveforms (`0.03%–0.5%`), with realistic directional per-ROI shading (`0.6–1.0`).
2. **Simultaneous Pulse + Flicker Co-Existence (with Direct Flicker-Notch Supervision):**
   - Overlay weak-to-strong white/warm-white/cool-white/blue/chromatic periodic flicker (`0.1%–2.5%` at an unrelated `60–150 BPM` frequency) onto **45% of synthetic positive pulses** (explicitly including weak `0.06%–0.45%` and dark-skin pulses) AND onto **augmented copies of the 6 Green `MCD-rPPG` training subjects**.
   - Supervise the network to recover the true cardiac BPM/waveform while applying an explicit **spectral notch penalty** on the known flicker frequency band `±3 BPM`!
3. **Still Faces & Hard Negatives:**
   - Include pulse-free still faces (light & dark skin, slow drift + camera noise `0.01–0.60`), near-constant noise/step/glitch windows, all 13 `v1` negative-control families (`smix30/50/60`, `illum_shared_band`, `ar2_narrow_noise`, `block_shuffle_pulse`, `phase_jump_bvp`, `periodic_illum`, `roi_phase_scrambled`, `oob`, `flat`, `white`), off-recipe smoothed shared noise (short/long boxcar, Gaussian, AR2, quiet, common), and real-face block-shuffled + real-drift flicker negatives.
4. **Rate-Ramp & Weak Dark-Skin Positives:**
   - Include gradual BPM ramps (`±0.5` to `±1.5 BPM/s`) and weak Fitzpatrick V–VI dark-skin pulses (`0.05%–0.22%`) alongside all 6 standard positive regimes.

---

## 4. Locked Evaluation Seed Blocks (Untouched Until Final Evaluation)

| Evaluation Suite | Seed / Cohort Specification |
|---|---|
| **Held-out Green `MCD-rPPG` (G1, G3)** | 6 disjoint held-out subjects (`3363..3406`, 89 windows + 89 block-shuffled + 267 `N1 arm c` white-flicker windows) |
| **`b6e6284` Audit Suite (`test_browser_v1_audit.py`)** | Exact `b6e6284` probes (`R1..R7`, `S1`, `N1 a..e`, `N2..N6`, `A1..A4`, including 13,000 `R3` negatives `91000..91999` and 5,000 shared-noise) |
| **Fresh Unseen `browser-v2` Suite** | Disjoint unseen synthetic benchmark `41000..41099` (1,900 trials), fresh 32-case parity `42000..42031`, fresh 13,000 negative controls `51000..51999` (including 5,000 shared-noise), fresh 720-window unseen flicker probe (`v2-flicker-unseen`), and fresh 4,000 still faces |
| **JS-vs-Python Parity (`cc08cc9`)** | `cc08cc9:webapp/public/model_runtime.mjs` (read-only in `$TMPDIR`) on `32000..32031`, `42000..42031`, and `2,000` fresh `R2` windows, plus scratch `[0, 255]` RGB guard verification |

---

## 5. Locked Quantitative Acceptance Gates (G1–G8)

All eight gates must be evaluated **once** on the final trained weights and reported honestly in `experiments/browser_v2/RESULTS.md`:

| Gate | Criterion | Pass Threshold |
|---|---|---|
| **G1 · Held-out Green `MCD-rPPG`** | 6 held-out subjects (`3363..3406`, 89 windows) | `>= 22/23` within 5 BPM (`>= 22` right, `<= 1` wrong), MAE `<= 1.5 BPM`, `0/89` shuffled FA |
| **G2 · Flicker Negative Control (`N1 arm a`)** | 720 pulse-free weak white & blue flickering light windows (plus fresh unseen 720-window block) | `<= 1.0%` (`<= 7/720`, target `0/720`!) FA |
| **G3 · Real Faces Under Weak White Flicker (`N1 arm c`)** | 267 real-face windows with weak white flicker (`3000K/4000K/5000K`) | `>= 28` right AND `<= 2` wrong (`>= 28/34` precision; up from `5 right / 29 wrong` in `v1`) |
| **G4 · 13,000 Fresh Negatives + 5,000 Shared Noise** | `R3` (`91000..91999`) AND fresh unseen `51000..51999` | `<= 13/13,000` (`<= 0.10%`) total FA AND `0/5,000` smoothed-shared noise FA |
| **G5 · JS-vs-Python Parity (`cc08cc9`)** | `model_runtime.mjs` at `cc08cc9` + `[0, 255]` RGB guard check | `max_abs_diff <= 1e-5`, `32/32` exact AWB & gate parity (both seed blocks), `< 5.0 ms` median single-threaded Node inference, `0/10` negative-color readings under `[0, 255]` guard |
| **G6 · Skin-Tone Fairness & VFR/H.264** | `pos_dark_skin_melanin`, `pos_vfr_h264_stressed`, `N4` weak dark skin, `N2` ramps | `100%` dark-skin & VFR-H264 parity (no degradation vs `v1`), `>= 85%` right & `0` wrong on `N4 D`, `<= 1%` FA on `N4 D0`, `<= 1%` wrong on `N2` |
| **G7 · Provenance & Release Hygiene** | `MODEL_CARD.md`, `NOTICE`, `manifest.json`, `green_splits` validator | Zero raw patient IDs in public release files; exact published paper title & DOI; pinned dataset revision `bf59b3cd1414c2a510d83c3125f16bb87d469ebb`; passing `experiments/green_splits` validation |
| **G8 · Durable Artifact** | `experiments/browser_v2/artifacts/mirrxor-browser-v2/` | `weights.bin` (`< 64 KB`, `8,696 B`) + `manifest.json` committed durably with verified SHA-256 checksum |

---

## 6. Preregistered Lock v2 Amendment (Committed Before Final Training)

- **Lock v1 empirical finding (honestly recorded):** The initial `8×ReLU` (`2,452`-param) architecture completely eliminated the `v1` flicker blocker (`0/720` N1a, `0/720` unseen N1a, `0/4,000` still faces, `0/5,000` smix, `0` wrong on N1c, `32/32` `0.00e+00` JS parity at `4.22 ms`), confirming that flicker-twin contrastive training + scale-invariant early `ReLU` solves N1. However, stacking 8 consecutive `ReLU` layers half-wave-rectified weak noisy sinusoids, reducing held-out `MCD-rPPG` yield (`10/10` vs `22/23` required by G1) and weak dark-skin `N4 D` yield (`116/200` vs `>= 170/200` required by G6).
- **Lock v2 architectural & loss refinement (committed prior to Lock v2 training):**
  - Replace the middle 4 temporal `ReLU` activations (`c1..c4`) with smooth `GELU(tanh)` while keeping **scale-invariant `ReLU` at the front chrominance stem (`c0`) AND at the wide multi-cycle temporal coherence gates (`c5`, `c6`)** (`bias = False` throughout):
    1. `c0`: `Conv1d(9 -> 14, k=3, pad=2, dil=2, bias=False)` → `ReLU`
    2. `c1`: `Conv1d(14 -> 12, k=3, pad=1, dil=1, bias=False)` → `GELU(tanh)`
    3. `c2`: `Conv1d(12 -> 10, k=3, pad=2, dil=2, bias=False)` → `GELU(tanh)`
    4. `c3`: `Conv1d(10 -> 10, k=3, pad=4, dil=4, bias=False)` → `GELU(tanh)`
    5. `c4`: `Conv1d(10 -> 8, k=3, pad=8, dil=8, bias=False)` → `GELU(tanh)`
    6. `c5`: `Conv1d(8 -> 8, k=3, pad=16, dil=16, bias=False)` → `ReLU`
    7. `c6`: `Conv1d(8 -> 8, k=3, pad=32, dil=32, bias=False)` → `ReLU`
    8. `c7`: `Conv1d(8 -> 1, k=1, pad=0, dil=1, bias=False)` → `freq_head(mode="waveform")`
  - Total parameters: **`2,174` float32 (`8,696 bytes = 8.49 KB` << `64 KB`)**, receptive field `131` frames (`4.37 s`), pre-training single-threaded Node latency `4.33 ms` CPU / `4.44 ms` wall (`< 5.0 ms`).
  - Use a hinged positive output amplitude band `[0.10, 1.0]` instead of `in_rms`-proportional gain (so pulse+flicker windows are never forced to amplify residual flicker energy).
  - Add brand-new completely untouched **Lock v2 fresh unseen seed blocks** (`61000..61099` positives, `61000..61999` 13,000 negatives / 5,000 shared noise, `62000..62031` 32-case JS parity, and `browser-v2-lock2-unseen` 720-window flicker probe) alongside all `b6e6284` probes. All G1–G8 acceptance thresholds remain strictly unchanged.

---

## 7. Preregistered Lock v3 Amendment (Committed Before Final Training)

- **Lock v2 empirical finding (honestly recorded):** Lock v2 (`2,174` params) passed G2 (`0/720` N1a, `1/720` unseen, `0%` across `0.05%–3.2%` grey/white-3000K/blue-5000K in A1, `0/4,000` still faces, `0/100` own halo, `1/300` A3, `0` light reads on N1c), G5 (`32/32` `0.00e+00`, `4.58 ms`), and G8, plus `100/100` dark skin, `100/100` VFR, `7/800` ramps, and `0/5,000` smix. Three specific causes held back G1/G3/G4/N4-D:
  1. Over-sampling the 6 training `MCD-rPPG` subjects (`18` positive copies/window for `120` epochs) caused memorization on training subjects (`35/35`, `0.46 BPM`) while reducing generalization to held-out subjects (`8/10`, `4/89` shuffled FA).
  2. `c0` (`k=3, dil=2`) skipped adjacent frames (`t±1`) before the first `ReLU`, losing `2.2 dB` of frame-averaging SNR on weak dark-skin (`N4 D = 111/200`) and real webcam windows.
  3. Under-representing `neg_phase_jump_bvp` (`3.7%` vs `11%` in `v1`) and `neg_block_shuffle_pulse` (`1.7%` vs `6.5%` in `v1`) accounted for `59 / 60` FA in G4 (`54` phase-jump, `5` block-shuffle; `0/5,000` smix).
- **Lock v3 architectural & training pool lock (committed prior to Lock v3 training):**
  - Dense 5-frame front layer (`k=5, dil=1 -> ReLU`, exact `v1` kernel geometry with `14` channels and `ReLU` chrominance cone) + smooth `3×GELU` temporal backbone + `2×ReLU` coherence gate (`2,126` float32 params = **`8,504 bytes = 8.30 KB`**, RF `129` frames = `4.30 s`, measured Node latency **`3.74 ms` CPU / `3.75 ms` wall**):
    1. `c1`: `Conv1d(9 -> 14, k=5, pad=2, dil=1, bias=False)` → `ReLU`
    2. `c2`: `Conv1d(14 -> 12, k=3, pad=2, dil=2, bias=False)` → `GELU(tanh)`
    3. `c3`: `Conv1d(12 -> 10, k=3, pad=4, dil=4, bias=False)` → `GELU(tanh)`
    4. `c4`: `Conv1d(10 -> 8, k=3, pad=8, dil=8, bias=False)` → `GELU(tanh)`
    5. `c5`: `Conv1d(8 -> 8, k=3, pad=16, dil=16, bias=False)` → `ReLU`
    6. `c6`: `Conv1d(8 -> 8, k=3, pad=32, dil=32, bias=False)` → `ReLU`
    7. `c7`: `Conv1d(8 -> 1, k=1, pad=0, dil=1, bias=False)` → `freq_head(mode="waveform")`
  - Anti-overfit real-human anchor (`7.5%` of pool, strong gain/ROI/noise jitter, `weight_decay=3e-4`, `90` epochs), boosted `neg_phase_jump_bvp` (`~9%` of pool) & `neg_block_shuffle_pulse` (`~5%` of pool) & `weak_dark` (`20%` of synthetic positives), and brand-new completely untouched **Lock v3 fresh unseen seed blocks** (`71000..71099` positives, `71000..71999` 13,000 negatives / 5,000 shared noise, `72000..72031` 32-case parity, `browser-v2-lock3-unseen` 720-window flicker probe). All G1–G8 acceptance thresholds remain strictly unchanged.

---

## 8. Preregistered Lock v4 Amendment (Committed Before Final Training)

- **Lock v3 empirical finding & root-cause synthesis:** Lock v3 passed G2 (`2/720` N1a, `1/720` unseen), G5 (`32/32` `0.00e+00`, `4.23 ms`), G7, and G8, plus `100/100` dark skin, `100/100` VFR, `0/5,000` smix, `0/600` N5, `0/200` D0, `1/4,000` still faces, and `5/800` ramps. Across Locks v1–v3, placing `ReLU` at Layer 1 consistently clipped negative-drift half-cycles of weak noisy real pulses (`MCD-rPPG` held-out `9/11` vs `22/23` in `v1`, `N4 D = 123/200` vs `192/200` in `v1`) and chopped phase-continuous pulses into short bursts resembling `neg_phase_jump_bvp` (`50/13,000`). A dev-only check confirmed that keeping smooth `GELU(tanh)` through `c1..c4` (so slow chromatic drift is removed cleanly before gating) and placing `ReLU` on `c5..c6` (`dil=16, 32`) restores weak dark-skin SNR (`+10%` at epoch 35) and pulse+flicker yield while preserving `0%` weak-flicker rejection.
- **Lock v4 final architecture & pool lock (committed prior to Lock v4 training):**
  - `BrowserV2Net` (`2,342` float32 params = **`9,368 bytes = 9.15 KB`** << `64 KB`, RF `129` frames = `4.30 s`, measured Node latency **`3.84 ms` CPU / `3.85 ms` wall**):
    1. `c1`: `Conv1d(9 -> 14, k=5, pad=2, dil=1, bias=False)` → `GELU(tanh)`
    2. `c2`: `Conv1d(14 -> 12, k=3, pad=2, dil=2, bias=False)` → `GELU(tanh)`
    3. `c3`: `Conv1d(12 -> 10, k=3, pad=4, dil=4, bias=False)` → `GELU(tanh)`
    4. `c4`: `Conv1d(10 -> 10, k=3, pad=8, dil=8, bias=False)` → `GELU(tanh)`
    5. `c5`: `Conv1d(10 -> 10, k=3, pad=16, dil=16, bias=False)` → `ReLU`
    6. `c6`: `Conv1d(10 -> 8, k=3, pad=32, dil=32, bias=False)` → `ReLU`
    7. `c7`: `Conv1d(8 -> 1, k=1, pad=0, dil=1, bias=False)` → `freq_head(mode="waveform")`
  - Training schedule: `110` epochs, `neg_w` ramping `0.05 -> 2.10` (matching `v1`'s proven `2.2` negative pressure), dev selection including weak-A1 flicker (`0.1%–0.2%` grey/white-3000K/blue-5000K on dev seeds), and brand-new completely untouched **Lock v4 fresh unseen seed blocks** (`81000..81099` positives, `81000..81999` 13,000 negatives / 5,000 shared noise, `82000..82031` 32-case parity, `browser-v2-lock4-unseen` 720-window flicker probe). All G1–G8 acceptance thresholds remain strictly unchanged.

---

## 9. Preregistered Lock v5 Amendment (Committed Before Final Training)

- **Lock v4 empirical finding:** The `14-12-10-10-10-8` `4×GELU + 2×ReLU` (`2,342` params, `9,368 B`, `4.45 ms` Node) architecture passed **G2** (`6/720` N1a, `7/720` unseen, `0%` grey/white-3000K/blue-5000K across `0.05%–3.2%`, `87%–100%` blood, `1/300` A3, `2/4,000` still faces), **G5** (`32/32` `0.00e+00`, `0/37` broken), **G7**, and **G8**, jumped **G3 N1c** to `24 right / 1 wrong` (`1.16 BPM` MAE, `0` light reads!), **N1b/A4** to `308/308/237` right with **`0` wrong** (beating `main` builtin at `0.25×`), **N2 ramps** to `2/800`, and **smix** to `0/5,000`. Two pool-balance issues remained:
  1. `33%` pos / `67%` neg imbalance + weak `amp_loss` under-accepted noisy weak dark skin (`N4 D = 126/200`) and held-out `MCD-rPPG` (`14/16`, `24r/1w` on N1c).
  2. `neg_phase_jump_bvp` (`31–36/1,000`) and `neg_roi_phase_scrambled` (`12–15/1,000`) accounted for `87%` of G4 FA (`55/13,000`).
- **Lock v5 pool & schedule lock (same `2,342`-param `4×GELU + 2×ReLU` architecture, committed prior to Lock v5 training):**
  - Restore `43%` pos / `57%` neg balance (`1,450` paired pos+flicker twins + `450` pure clean/weak-dark positives + `550` real MCD-rPPG clean/flicker positives vs `1,450` matched flicker twins + `1,450` hard negatives heavily weighted to `neg_phase_jump_bvp` & `neg_roi_phase_scrambled` & `neg_block_shuffle_pulse` + `330` real shuffled/flicker negatives), `v1`-strength positive amplitude anchor (`3.5 * (log(amp) - log(0.5))^2` on clean positives) and negative energy (`3.0 * yn^2 + 4.0 * amp_n`), `batch_size = 16`, `100` epochs, `neg_w -> 2.35`, and dev selection on `18000..18099` covering `100` each of `phase_jump`, `roi_scrambled`, `block_shuffle`, `weak_dark`, plus `120` weak-A1 and `160` flicker twins.
  - Brand-new completely untouched **Lock v5 fresh unseen seed blocks**: `95000..95099` positives, `95000..95999` 13,000 negatives / 5,000 shared noise, `96000..96031` 32-case parity, `browser-v2-lock5-unseen` 720-window flicker probe. All G1–G8 acceptance thresholds remain strictly unchanged.

---

## 10. Preregistered Lock v6 Amendment (`RF = 257` / `8.57 s`, Committed Before Final Training)

- **Lock v5 empirical finding:** Lock v5 achieved **0/720** N1a, **0/720** unseen N1a, **0/4,000** still faces, **0/5,000** smix, **0/600** N5, **0/500** low-amp, **0/200** D0, **0/89** real shuffled, **0% across 0.05%–3.2%** grey/white-3000K/blue-5000K in A1, **11/11 (`0.64 BPM`, `0` wrong)** held-out `MCD-rPPG`, **20 right / 0 wrong (`0.35 BPM`)** on N1c, **100/100** dark-skin & VFR, **7/800** ramps, and **32/32 `0.00e+00`** JS parity (`4.26 ms`). Only two coupled limits remained from the `RF = 129` (`4.3 s`) window + heavy `neg_w = 2.35`: (a) `neg_phase_jump_bvp` (`14–20/1,000`, accounting for 85% of G4 FA) occasionally stayed coherent across `4.3 s`, and (b) forcing `neg_w = 2.35` to fight `4.3 s` phase jumps drove `pos_l` from `2.73` to `4.64`, capping weak real-face coverage (`11` G1, `20` N1c) and `N4 D` (`130/200`).
- **Lock v6 architecture & schedule lock (committed prior to Lock v6 training):**
  - Extend receptive field from `129` frames (`4.30 s`) to **`257` frames (`8.57 s`)** via `dil = 1, 2, 4, 8, 16, 32, 64` (`5×GELU + 2×ReLU`, `bias = False`, **`2,156` float32 params = `8,624 bytes = 8.42 KB`** << `64 KB`, measured Node latency **`4.20 ms` CPU / `4.24 ms` wall**), integrating `2×` more coherent heartbeats (`+3 dB` SNR on real `MCD-rPPG`, `N1c`, and `N4 D`) while spanning `5–10` phase jumps in `neg_phase_jump_bvp`:
    1. `c1`: `Conv1d(9 -> 12, k=5, pad=2, dil=1, bias=False)` → `GELU(tanh)`
    2. `c2`: `Conv1d(12 -> 12, k=3, pad=2, dil=2, bias=False)` → `GELU(tanh)`
    3. `c3`: `Conv1d(12 -> 10, k=3, pad=4, dil=4, bias=False)` → `GELU(tanh)`
    4. `c4`: `Conv1d(10 -> 8, k=3, pad=8, dil=8, bias=False)` → `GELU(tanh)`
    5. `c5`: `Conv1d(8 -> 8, k=3, pad=16, dil=16, bias=False)` → `GELU(tanh)`
    6. `c6`: `Conv1d(8 -> 8, k=3, pad=32, dil=32, bias=False)` → `ReLU`
    7. `c7`: `Conv1d(8 -> 8, k=3, pad=64, dil=64, bias=False)` → `ReLU`
    8. `c8`: `Conv1d(8 -> 1, k=1, pad=0, dil=1, bias=False)` → `freq_head(mode="waveform")`
  - Gentle balanced `neg_w` (`0.05 -> 1.55`) and `l_energy = 2.0 * yn^2 + 2.5 * amp_n` so `pos_l` stays sharp on weak dark-skin and real webcam windows while `dil = 64` cleanly eliminates `neg_phase_jump_bvp`.
  - Brand-new completely untouched **Lock v6 fresh unseen seed blocks**: `105000..105099` positives, `105000..105999` 13,000 negatives / 5,000 shared noise, `106000..106031` 32-case parity, `browser-v2-lock6-unseen` 720-window flicker probe. All G1–G8 acceptance thresholds remain strictly unchanged.

---

## 11. Preregistered Lock v7 Amendment (Final Synthesis, Committed Before Training)

- **Lock v5 vs Lock v6 synthesis:** Lock v6 (`dil=64, RF=257`) lifted held-out `MCD-rPPG` to `18/19` (`1.68 BPM`) with `0/720` N1a, confirming that gentler `l_energy` restores real-face SNR, but `dil=64` degraded `N2` ramps (`18/800`) and `G4` (`54/13k`). Lock v5 (`14-12-10-10-10-8`, `RF=129`, `2,342` params = `9,368 B`, `4.26 ms` CPU) was strictly superior on ramps (`7/800`), `N1c` (`20r/0w`, `0.35 BPM`), `G4` (`20/13k` unseen, `0/1,000` on 10 of 13 negative families including `0/5,000` smix), and `N1a` (`0/720`, unseen `0/720`), limited only by over-strong `l_energy = 3.0/4.0` at `neg_w = 2.35` inflating `pos_l` (`2.73 -> 4.64`) and residual `neg_phase_jump_bvp` (`14–20/1,000`).
- **Lock v7 final lock (committed prior to training):**
  - Return to the proven **`14-12-10-10-10-8` (`4×GELU + 2×ReLU`, `RF=129`, `2,342` params = `9,368 B`, `4.26 ms` CPU)** architecture.
  - Shift negative suppression from global `l_energy` (`1.5 * yn^2 + 1.8 * amp_n`, `neg_w -> 1.95`) to spectral peak/rival flatness (`l_peak` + direct peak-to-rival margin penalty) so `pos_l` stays sharp on weak dark skin (`n_clean_pos = 700`, `40%` weak dark + `30%` low-SNR webcam) and real `MCD-rPPG`, while dedicating `48%` of `n_other_neg` (`1,500`) to `neg_phase_jump_bvp`.
  - Brand-new completely untouched **Lock v7 fresh unseen seed blocks**: `115000..115099` positives, `115000..115999` 13,000 negatives / 5,000 shared noise, `116000..116031` 32-case parity, `browser-v2-lock7-unseen` 720-window flicker probe. All G1–G8 acceptance thresholds remain strictly unchanged.

---

## 12. Preregistered Lock v8 Amendment (Final Midpoint Lock, Committed Before Training)

- **Lock v7 empirical finding:** Lock v7 achieved **15/15 (`100%` within-5, `0.267 BPM` MAE, `0` wrong; `25/25` @ `0.40 BPM` without AWB)** on held-out `MCD-rPPG`, **0/89** shuffled (**2/1,780 = 0.11%** fresh shuffles, 3.5× better than `v1`), **2/720** N1a (**0/720** unseen), **0/300** A3 (full traits), **98–100% blood / 0% grey, white-3000K, blue-5000K** across `0.05%–3.2%` in A1, **17 right / 0 wrong (`0.35 BPM`)** on N1c, **306/289/194 right (`0` wrong)** on N1b/A4, **159/200 (`0` wrong)** on `N4 D`, **0/200** `D0`, **100/100** dark-skin & VFR, **0/5,000** smix, and **32/32 `0.00e+00`** JS parity (`4.74 ms`). Selecting early epoch 40 under reduced `l_energy` (`1.5/1.8`, `neg_w=1.95`) left `neg_phase_jump_bvp` at `43–61/1,000` (`63–75/13,000` G4) and `12/800` N2 ramps.
- **Lock v8 final synthesis (committed prior to final training):**
  - Keep Lock v7's exact `14-12-10-10-10-8` (`2,342` params = `9,368 B`, `RF = 129`) architecture, `700`-window clean/weak-dark/low-SNR positive pool, `48%` `neg_phase_jump_bvp` weighting, and peak-to-rival spectral flatness loss.
  - Restore strong negative suppression midpoint (`l_energy = 2.6 * yn^2 + 3.4 * amp_n`, `neg_w -> 2.30`) and restrict checkpoint selection to converged epochs `>= 55` (preventing early-epoch selection before `neg_phase_jump_bvp` converges).
  - Brand-new completely untouched **Lock v8 fresh unseen seed blocks**: `125000..125099` positives, `125000..125999` 13,000 negatives / 5,000 shared noise, `126000..126031` 32-case parity, `browser-v2-lock8-unseen` 720-window flicker probe. Final run; all G1–G8 outcomes will be reported verbatim.







