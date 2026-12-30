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
- wellness-research
datasets:
- kyegorov/mcd_rppg
---

# MirrXor `browser-v1` (Clean-Room Float32 Temporal rPPG Model)

> **Draft Model Card — Pending Independent Verification & Owner Release Sign-Off. Not yet published to Hugging Face.**

**`mirrxor-browser-v1`** is a clean-room, ultra-compact (`7.16 KB` binary float32 weights, `1,832` parameters) dilated 1D temporal convolutional model trained from scratch by MirrXor to estimate pulse rate (`55–165 BPM`) and extract a clean rPPG waveform **100% locally inside a web browser** (`https://mirrxor.com` via `webapp/public/model_runtime.mjs`) in **`~3.3 ms`** per 20-second window.

---

## Intended Use & Safety Notice

- **Intended use:** Experimental, non-clinical wellness and signal-processing research for one consenting adult sitting still in even lighting. Runs entirely in client-side browser RAM with zero server uploads or video storage.
- **Out-of-scope / Prohibited use:** **NOT a medical device.** Do **not** use for clinical diagnosis, patient monitoring, triage, emergency care, biometric identification, surveillance, or health decisions.
- **Limitations:** Evaluated on synthetic optical-physics stress suites and a small 6-subject held-out subset of `kyegorov/mcd_rppg`. Real-world camera performance varies with motion, lighting flicker, heavy video compression, auto-exposure/AWB transients, face-ROI tracking drift, and skin/camera spectral diversity. Abstention (`bpm: null`) is expected whenever signal quality or temporal coherence is insufficient.

---

## Clean-Room Provenance & Release Rights

`mirrxor-browser-v1` was built under MirrXor's **Track 1 Clean-Room Public Permissive Release Policy** (`Apache-2.0`):

1. **Zero external pretrained weights:** Trained from random initialization from scratch by MirrXor. No `RhythmFormer`, `PhysFormer`, or frozen `Pulse v0.4` weights were used for initialization, distillation, or threshold tuning.
2. **Zero Red or Yellow datasets:** Strictly excludes `PURE`, `VIPL-HR`, `MMPD`, `COHFACE`, `BP4D+`, `RLAP-rPPG`, `SCAMPS` (R-UDA non-commercial), `UBFC-rPPG`, and `MR-NIRP`.
3. **Zero holdout contamination:** Strictly excludes all MCD-rPPG frontal after-exercise ranks `1..64` (`patient_id <= 2110`, reserved for MirrXor's internal FIT/pilot/replay/reserved benchmark locks).
4. **Approved clean-room training sources only:**
   - **First-party MirrXor Synthetic Optical Physics Generator (`Apache-2.0`):** Beer-Lambert hemoglobin BVP modulation, Fitzpatrick I–VI skin reflectance and melanin attenuation, VFR capture jitter + 30 Hz resampling, H.264-like quantization/macroblock noise, high/low spatial correlation regimes, and 13 negative-control suites (including `v0.11` partly-shared smoothed noise and temporally block-shuffled decoys).
   - **MCD-rPPG (`kyegorov/mcd_rppg`, `CC BY 4.0` — Green permissive tier):** 6 disjoint high-ID participants (`patient_id ∈ {3220, 3235, 3254, 3315, 3345, 3348}`, 55 valid non-AWB training windows + augmented and block-shuffled copies).
5. **No raw biometric data distributed:** Zero raw video frames, face crops, contact PPG waveforms, subject IDs, or biometric embeddings are packaged in this release. See accompanying `NOTICE` for full CC BY 4.0 attribution.

---

## Model Architecture & Artifact Specification

- **Bundle format:** `mirrxor-browser-weights-v1` (`manifest.json` + `weights.bin`)
- **Architecture ID:** `temporal_conv1d`
- **Parameters:** `1,832` float32 weights (`7,328` bytes binary; `11,313` bytes total with manifest)
- **Weights SHA-256:** `1bf642554feee82ec8212b6e178d69c0246c0cc94a7af75a070dff9d6e516f3c`
- **Input:** 20.0 s window (`600` frames at `30 Hz`) of 3 facial ROI RGB means `(forehead, left cheek, right cheek)` → shape `(600, 3, 3)`, guarded by fail-closed finiteness checks and dual-scale log-ratio AWB step rejection (`detect_awb_step`), then relative-mean normalized to `(9, 600)` float32 (`rgb / max(1, mean_t) - 1`).
- **Sequential layers (`bias = False` throughout → exact zero output on flat RGB):**
  - `Conv1d(9 → 12, k=5, pad=2, dil=1)` → `GELU(tanh)`
  - `Conv1d(12 → 10, k=3, pad=2, dil=2)` → `GELU(tanh)`
  - `Conv1d(10 → 10, k=3, pad=4, dil=4)` → `GELU(tanh)`
  - `Conv1d(10 → 8, k=3, pad=8, dil=8)` → `GELU(tanh)`
  - `Conv1d(8 → 8, k=3, pad=16, dil=16)` → `ReLU`
  - `Conv1d(8 → 8, k=3, pad=32, dil=32)` → `ReLU`
  - `Conv1d(8 → 1, k=1, pad=0, dil=1)` → `freq_head(mode="waveform")` (1800-pt Hann FFT, `42–180 BPM` search, `55–165 BPM` acceptance, `amp >= 1e-6`, `bestPow >= 0.08`, `bestPow >= 1.5 * rival`, out-of-band veto)
- **Temporal receptive field:** `129` frames (`4.30 s`, spanning `4–11` cardiac cycles).

---

## Evaluation Summary (Preregistered Lock v2, Fresh Seeds `31000..31099`)

| Benchmark | Result |
|---|---|
| **JS-vs-Python Float32 Parity (`32` cases, `32000..32031`)** | `max_abs_diff = 1.341e-6` (`< 1e-5`), `32/32` BPM & decision parity (`22/22` in `model_runtime.mjs`) |
| **Pure-JS Inference Latency (20 s window)** | `3.29 ms` median / `3.76 ms` p95 in `model_runtime.mjs` (`4.02 ms` standalone Node) |
| **Fail-Closed Safety** | `10/10` NaN/Inf rejected, `50/50` AWB steps rejected, `0/100` flat FA |
| **Synthetic Positive Regimes (`600` trials)** | Clean: `100%` w5 (`0.24 BPM` MAE); Moderate SNR: `100%` (`0.26`); Fitzpatrick V–VI Dark Skin: `100%` (`0.27`); VFR+H.264: `100%` (`0.25`); High/Low Common Starved: `85%` / `99%` (`0.27` / `0.26`) |
| **Negative Controls (`1,300` trials)** | Legacy `1/400` (`0.25%`), Smoothed-Shared `0/500` (`0.00%`, also `0/500` neural-only with AWB bypassed), Shuffled/Adversarial `0/400` (`0.00%`), Total **`1/1,300 (0.08%)`** |
| **Disjoint Green MCD-rPPG Cross-Check (`6` held-out subjects, `89` windows)** | `23/89` (`25.8%` coverage across `6/6` people), **`1.35 BPM` MAE**, `22/23` (`95.7%`) within 5 BPM, `1` error >10 BPM, **`0/89 (0.00%)`** FA on block-shuffled real-human copies |

---

## Loading Locally in MirrXor (`https://mirrxor.com`)

1. Download `manifest.json` and `weights.bin` locally.
2. Verify `shasum -a 256 weights.bin` equals `1bf642554feee82ec8212b6e178d69c0246c0cc94a7af75a070dff9d6e516f3c`.
3. In MirrXor **Settings → Model → Load local weights**, select both `manifest.json` and `weights.bin`. Weights stay strictly in browser RAM.

---

## Citation & Attribution

If you use `mirrxor-browser-v1`, please retain the Apache-2.0 license notice and the CC BY 4.0 attribution for MCD-rPPG:

- K. Egorov et al., *"Gaze into the Heart: A Multi-Camera Dataset for Remote Photoplethysmography"*, ACM MM 2025 (`arXiv:2508.17924`), [`kyegorov/mcd_rppg`](https://huggingface.co/datasets/kyegorov/mcd_rppg), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

**Takedown / Withdrawal Contact:** Open an issue on `github.com/qxlsz/mirrxor` for any provenance, attribution, or withdrawal request.
