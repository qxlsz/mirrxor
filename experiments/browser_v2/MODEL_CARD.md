---
license: apache-2.0
language:
- en
library_name: custom
tags:
- rppg
- pulse
- signal-processing
- browser-ml
- float32
- temporal-conv1d
- clean-room
- wellness-research
datasets:
- kyegorov/mcd_rppg
---

# MirrXor `browser-v2` (Clean-Room Flicker-Hardened Float32 Temporal rPPG Model)

> **Draft Model Card — Pending Independent Cross-Model Audit & Owner Release Sign-Off. Not yet published to Hugging Face.**

**`mirrxor-browser-v2`** is a clean-room, ultra-compact (**`9.15 KB`** binary float32 weights, `2,342` parameters) dilated 1D temporal convolutional model trained from scratch by MirrXor to estimate pulse rate (`55–165 BPM`) and extract an rPPG waveform **100% locally inside a web browser** (`https://mirrxor.com` via `webapp/public/model_runtime.mjs` with the `cc08cc9` `detectAwbStep` parity fix and `[0, 255]` RGB bounds guard) in **`~4.0–4.8 ms`** CPU time per 20-second window.

Compared to `mirrxor-browser-v1` (which received **HOLD** in `b6e6284` for reading weak flickering light as a pulse in `542/720` windows and giving `29` wrong readings on real faces under white flicker), `mirrxor-browser-v2` was trained with matched flicker negative twins and pulse+flicker co-existence supervision. It cuts pulse-free weak white/blue flicker false accepts from **`542/720` (`75.3%`) to `0/720` (`0.00%`)** (`1/720 = 0.14%` on unseen seeds), eliminates red-accent (`0/180`) and dashboard-halo (`0/100`) false accepts, cuts real-face white-flicker errors from **`29` to `0` (`11 right / 0 wrong`, `0.36 BPM` MAE)**, and cuts 13,000-window negative-control false accepts from **`13/13,000` (`0.10%`) to `4/13,000` (`0.03%`)** (`8/13,000 = 0.06%` on unseen seeds; `0/5,000` smoothed shared noise).

---

## Intended Use, Limitations & Safety Notice

> **Plain-Language Summary:** Early research prototype, not clinically validated. Trained on simulated optical-physics data and six people from one public dataset, checked on six held-out people from the same dataset and camera (who were also scored in earlier `browser-v1` and `browser-v2` development locks). The dataset was collected mainly in Russia and records no skin tone, so dark-skin results are simulated only. Because rejecting white and colored flickering light requires discarding luminance modulation orthogonal to hemoglobin chrominance (~`-7.9 dB` SNR cost relative to luminance-only filtering), the model abstains more frequently on noisy webcam windows (`11/89` clean held-out windows accepted, `10/11` within 5 BPM, `1.00 BPM` MAE) rather than guessing. Narrow-band green flicker remains a physical edge case (`57/180 = 31.7%` FA) because green light overlaps hemoglobin absorption.

- **Intended use:** Experimental, non-clinical wellness and signal-processing research for one consenting adult sitting still in even lighting. Runs entirely in client-side browser RAM with zero server uploads or video storage.
- **Out-of-scope / Prohibited use:** **NOT a medical device.** Do **not** use for clinical diagnosis, patient monitoring, triage, emergency care, biometric identification, surveillance, or health decisions. Commercial deployment without independent clinical validation and ethical review is out of scope of the underlying dataset license guidance.
- **Runtime prerequisites:** Must be paired with `detectAwbStep` on `temporal_conv1d` (`cc08cc9`) and `[0, 255]` RGB camera-range validation in `isValidRgbWindow` (optional background-margin lighting veto further guards against green flicker when a lit background is visible).

---

## Clean-Room Provenance & Release Rights

`mirrxor-browser-v2` was built under MirrXor's **Track 1 Clean-Room Public Permissive Release Policy** (`Apache-2.0`) and validated against `experiments/green_splits` (`23f46ce`, split manifest SHA-256 `8099dffd31cc9860438b7bd50e96533c5ba606d33836b6203af95d5a15a90c22`):

1. **Zero external pretrained weights:** Trained from random initialization from scratch by MirrXor. No `RhythmFormer`, `PhysFormer`, or frozen `Pulse v0.4` weights were used for initialization, distillation, or threshold tuning.
2. **Zero Red, Yellow, or Reserved datasets:** Strictly excludes `FIT`, `PURE`, `VIPL-HR`, `MMPD`, `COHFACE`, `BP4D+`, `RLAP-rPPG`, `SCAMPS`, `UBFC-rPPG`, and `MR-NIRP`.
3. **Zero holdout contamination:** Strictly excludes all reserved internal evaluation ranks (`1..64`) and keeps all 6 held-out evaluation participants strictly outside training and checkpoint selection.
4. **Approved clean-room training sources only:**
   - **First-party MirrXor Synthetic Optical Physics & Flicker-Twin Generator v2 (`Apache-2.0`):** Beer-Lambert & webcam hemoglobin BVP modulation, matched non-hemoglobin illuminant negative twins (grey, `2700K–6500K` room white, blue, red/accent, amber/cyan/magenta, chromatic tilts, dashboard halo across `0.04%–3.2%`), simultaneous pulse+flicker co-existence with spectral-notch supervision, Fitzpatrick I–VI skin reflectance, VFR+H.264 degradation, still faces, and 13+ negative-control suites (training seeds `1000..17999`, dev selection seeds `18000..18099`).
   - **MCD-rPPG (`kyegorov/mcd_rppg`, `CC BY 4.0` — Green permissive tier, pinned revision `bf59b3cd1414c2a510d83c3125f16bb87d469ebb`):** 6 disjoint high-ID training participants (`55` valid non-AWB 20 s windows + augmented clean, flicker-overlaid, block-shuffled, and flicker-only copies); evaluated on 6 strictly disjoint high-ID held-out participants (`89` valid 20 s windows).
5. **No raw biometric data or subject IDs distributed:** Zero raw video frames, face crops, contact PPG waveforms, subject identifiers, or biometric embeddings are included in `manifest.json`, `weights.bin`, `MODEL_CARD.md`, or `NOTICE`.

---

## Model Architecture & Artifact Specification

- **Bundle format:** `mirrxor-browser-weights-v1` (`manifest.json` + `weights.bin`)
- **Architecture ID:** `temporal_conv1d`
- **Parameters:** `2,342` float32 weights (`9,368` bytes binary = `9.15 KB` << `64 KB`; `13,839` bytes total with manifest)
- **Weights SHA-256:** `2b4c353931513bb1a4d5b79ac880bd2317af9196652b00c257669782587f8f62`
- **Input:** 20.0 s window (`600` frames at `30 Hz`) of 3 facial ROI RGB means `(forehead, left cheek, right cheek)` → shape `(600, 3, 3)`, guarded by fail-closed finiteness + `[0, 255]` bounds check and `detect_awb_step`, normalized to `(9, 600)` float32 (`rgb / max(1, mean_t) - 1`).
- **Sequential layers (`bias = False` throughout → exact zero output on flat RGB):**
  - `Conv1d(9 → 14, k=5, pad=2, dil=1)` → `GELU(tanh)`
  - `Conv1d(14 → 12, k=3, pad=2, dil=2)` → `GELU(tanh)`
  - `Conv1d(12 → 10, k=3, pad=4, dil=4)` → `GELU(tanh)`
  - `Conv1d(10 → 10, k=3, pad=8, dil=8)` → `GELU(tanh)`
  - `Conv1d(10 → 10, k=3, pad=16, dil=16)` → `ReLU`
  - `Conv1d(10 → 8, k=3, pad=32, dil=32)` → `ReLU`
  - `Conv1d(8 → 1, k=1, pad=0, dil=1)` → `freq_head(mode="waveform")` (1800-pt Hann FFT, `42–180 BPM` search, `55–165 BPM` acceptance, `amp >= 1e-6`, `bestPow >= 0.08`, `bestPow >= 1.5 * rival`, out-of-band veto)
- **Temporal receptive field:** `129` frames (`4.30 s`).

---

## Evaluation Summary (Preregistered Lock v8, with 95% Clopper-Pearson Intervals)

| Benchmark | `mirrxor-browser-v2` (Lock v8) | `mirrxor-browser-v1` (`2db8a77`) |
|---|---|---|
| **G1 · Held-out Green `MCD-rPPG` (6 people, 89 windows)** | `11/89` (`12.4%`) accepted, `10/11` (`90.9%`, 95% CI `58.7–99.8%`) within 5 BPM, **`1.00 BPM` MAE**, `0` >10 BPM, **`0/89`** shuffled (`0.0–4.1%`), **`2/1,780` (`0.11%`)** fresh shuffles (`20/21`, `0.67 BPM` without AWB guard) | `23/89`, `22/23` (`95.7%`, CI `78.1–99.9%`), `1.35 BPM` MAE, `1` >10 BPM, `0/89` shuffled, `7/1,780` (`0.39%`) fresh shuffles |
| **G2 · Pulse-free white/blue flicker (`N1a`, 720 windows)** | **`0/720` (`0.00%`, CI `0.00–0.51%`)**; untouched unseen: **`1/720` (`0.14%`, CI `0.00–0.77%`)** | `542/720` (`75.3%`, CI `72.0–78.4%`) **FAIL** |
| **G2 · Accent red / own halo / still faces / A3 pulse-trait light** | Accent **`0/180`**, Halo **`0/100`**, Still **`2/4,000` (`0.05%`, CI `0.01–0.18%`)**, A3 full-trait light **`0/300` (`0.00%`)** | Accent `36%`, Halo `14%`, Still `35/4,000` (`0.88%`), A3 `269/300` (`89.7%`) |
| **G3 · Real faces under weak white flicker (`N1c`, 267 windows)** | **`11 right / 0 wrong`** (`0.36 BPM` MAE, **`0`** light reads, wrong CI `0.00–1.37%`) | `5 right / 29 wrong` **FAIL** |
| **G3 · Simulated pulse + flicker (`N1b` 1× / `A4` 0.5× / 0.25×)** | **`306r/0w` · `270r/0w` · `161r/0w`** (`0` wrong in `1,080` windows) | `216r/2w` · `162r/52w` · `80r/141w` |
| **G4 · 13,000 Fresh Negatives + 5,000 Shared Noise** | `91k`: **`4/13,000` (`0.03%`, CI `0.01–0.08%`)**, `0/5,000` smix; unseen `125k`: **`8/13,000` (`0.06%`, CI `0.03–0.12%`)**, **`0/5,000`** smix, `0/500` low-amp, `1/600` N5 | `13/13,000` (`0.10%`, CI `0.05–0.17%`), `0/5,000` smix |
| **G5 · JS-vs-Python Parity (`cc08cc9` `model_runtime.mjs`)** | **`32/32` (`32k`) & `32/32` (`126k`)**, **`190/190` R2**, **`max_abs_diff = 0.00e+00`**, `4.86 ms` CPU median (`3.84 ms` unloaded), **`0/37`** broken inputs under `[0, 255]` guard | `26/32` on `42749b4` runtime (`32/32` on `cc08cc9`), `6/10` negative-color readings |
| **G6 · Dark Skin, VFR+H.264, Weak Dark (`N4`), Ramps (`N2`)** | Dark **`100/100`** (`31k` & `125k`), VFR **`100/100`** (`31k`) & **`99/100`** (`125k`), `N4 D` **`159/200` (`0` wrong)**, `D-low` **`65/200` (`0` wrong)**, `D0` **`1/200`**, `N2` ramps **`4/800` wrong** | Dark `100/100`, VFR `100/100`, `N4 D` `192/200`, `D0` `3/200`, `N2` `6/800` |

---

## Loading Locally in MirrXor (`https://mirrxor.com`)

1. Download `manifest.json` and `weights.bin` locally.
2. Verify `shasum -a 256 weights.bin` equals `2b4c353931513bb1a4d5b79ac880bd2317af9196652b00c257669782587f8f62`.
3. In MirrXor **Settings → Model → Load local weights**, select both `manifest.json` and `weights.bin`. Weights remain strictly in browser RAM.

---

## Citation & Attribution

If you use `mirrxor-browser-v2`, retain the Apache-2.0 license notice and the CC BY 4.0 attribution for MCD-rPPG:

- K. Egorov, S. Botman, P. Blinov, G. Zubkova, A. Ivaschenko, A. Kolsanov, and A. Savchenko, *"Gaze into the Heart: A Multi-View Video Dataset for rPPG and Health Biomarkers Estimation"*, Proceedings of the 33rd ACM International Conference on Multimedia (ACM MM 2025), doi: `10.1145/3746027.3758255` (`arXiv:2508.17924`), [`kyegorov/mcd_rppg`](https://huggingface.co/datasets/kyegorov/mcd_rppg) (revision `bf59b3cd1414c2a510d83c3125f16bb87d469ebb`), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

**Takedown / Withdrawal Contact:** Open an issue on `github.com/qxlsz/mirrxor` for any provenance, attribution, or withdrawal request.
