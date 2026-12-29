# Chinese Primary Work with Code for Motion-Robust rPPG Under Webcam Compression

**MirrXor Sprint 01 · Trial 5/200 (`qxlsz/sprint-cn-motion`)**  
**Verified:** 2026-12-29 (live primary-source GitHub, arXiv, and DOI inspection + local real-`libx264` synthetic fixture benchmark).  
**Boundary:** Zero participant downloads, zero pretrained weights downloaded, zero camera capture, zero private/replay/holdout access, zero external compute or paid services.

## Executive Summary

1. **Landscape & release-rights catch:** Across **10 inspected Chinese / China-led primary rPPG codebases** addressing motion and/or video compression (machine-readable inventory: [candidates.json](candidates.json)), **only two** have genuinely permissive, verified open-source code licenses without an internal non-commercial contradiction or missing private dependency:
   - **[ResoPhys](https://github.com/HeZhongTian-xjtu/ResoPhys/tree/d3706eccc4aa)** (Xi'an Jiaotong Univ, IEEE JBHI 2026) — **clean MIT** (`LICENSE` + vendored `model/mamba/LICENSE`), complete 121-file unsupervised multi-resolution training/eval codebase, zero bundled weights.
   - **[ME-rPPG](https://github.com/KegangWangCCNU/ME-rPPG/tree/3241df871b74)** (Tsinghua Univ & CCNU, `arXiv:2504.01774`) — **explicit MIT** on code and ONNX/H5 weights per `LICENSE` and `README.md`, **with two caveats**: weights were trained on RLAP (`CC BY-NC-ND 4.0` in [research/registry.csv](../../research/registry.csv)) and the `PhysBench` training repo has no `LICENSE` and is still incomplete ("coming soon").
2. **Five critical primary-source traps caught live:**
   - **[remote-PPG/rppg_video_compression](https://github.com/remote-PPG/rppg_video_compression/tree/4ca75440ac6c)** (Qilu Univ of Tech / Shandong Academy of Sciences, IEEE JBHI 2025) is tagged `Apache-2.0`, **but** `.gitmodules` points to a private/404 submodule (`remote-PPG/rppg_toolbox.src.git`) and `README.md` admits core reproduction algorithms are not uploaded.
   - **[ZitongYu/STVEN_rPPGNet](https://github.com/ZitongYu/STVEN_rPPGNet/tree/088c20be7c76)** (ICCV 2019; Chinese first authors at Univ of Oulu, Finland) carries an `MIT` `LICENSE` file **contradicted** by `README.md` and `models/STVEN.py` (*"It is just for research purpose, and commercial use is not allowed"*), and omits dataloaders/preprocessing/weights.
   - **[xjtucsy/CodePhys](https://github.com/xjtucsy/CodePhys/tree/2a2e5cb09f86)** (XJTU + Tencent AI Lab, IEEE JBHI 2025), **[LJW-GIT/Arbitrary_Resolution_rPPG](https://github.com/LJW-GIT/Arbitrary_Resolution_rPPG/tree/3336fb6d363e)** (XJTU + Great Bay Univ, AAAI 2023), **[nxsEdson/CVD-Physiological-Measurement](https://github.com/nxsEdson/CVD-Physiological-Measurement/tree/c06141e6d2ff)** (CAS ICT / UCAS, ECCV 2020), **[EnVision-Research/NEST-rPPG](https://github.com/EnVision-Research/NEST-rPPG/tree/642af482f138)** (HKUST-GZ / Great Bay Univ / CAS, CVPR 2023), **[VUT-HFUT/PhysDiff](https://github.com/VUT-HFUT/PhysDiff/tree/c4a17679cc3c)** (HFUT, AAAI 2025; only 3 files), and **[KegangWangCCNU/TemporalNormalization](https://github.com/KegangWangCCNU/TemporalNormalization)** (CCNU + Tsinghua, `arXiv:2411.15283`) have **no root `LICENSE` file** (All Rights Reserved by default).
3. **Synthetic decisive test discovery (real FFmpeg 9.1 `libx264` `yuv420p`):** Testing clean-room Chinese-inspired mechanisms (per-frame tracking + closed-form `TNM` linear detrending + 6-ROI spectral-coherence fusion + static-GOP/trajectory guards) against MirrXor v0.1's exact POS baseline in [synthetic_bench.py](synthetic_bench.py) ([synthetic_results.json](synthetic_results.json)) exposed:
   - **A real MirrXor gate bug under lossy compression:** on a completely frozen static video encoded with `libx264 -crf 28`, I-frame/P-frame quantization steps trigger MirrXor's POS baseline (`amplitude=0.000115 >= 1e-4`, `quality=0.1852 >= 0.18`) to **falsely emit `42 BPM`**. MirrXor v0.2 only tested `frozen.mp4` at lossless `-crf 0`.
   - **Negative-control false accepts dropped from `6/10` (baseline POS) to `0/10` (multi-ROI + trajectory/static-GOP consensus)** across frozen and 105 BPM periodic-motion decoys.
   - **Raw localized glare (114 BPM decoy on upper-left face) MAE dropped from `30.0 BPM` to `0.0 BPM`**, and CRF 28 head-motion drift dropped from `1.0 BPM` to `0.0 BPM`.
   - **Honest physical boundary:** Under combined motion + heavy `libx264` compression (CRF 35–43) or CRF 23–35 glare with macroblock/QP rate-control bleed, **linear multi-ROI POS alone still fails (`27–30 BPM` error)** because H.264 inter-frame motion residuals and QP modulation are spatially correlated across the entire face. That directly justifies testing learned spatio-temporal / codebook / contrastive architectures (**ME-rPPG**, **ResoPhys**) on real cleared data rather than relying on signal-processing tweaks alone.

---

## 1. Verified Chinese Primary Works with Code & Release Rights Audit

All repositories below were queried live on 2026-12-29 (commit SHA, file tree, `LICENSE`, `README.md`, and core model/loss source files verified directly; no weights or datasets downloaded). Full 18-field JSON inventory: [candidates.json](candidates.json).

| Work & Chinese Team | Primary Paper | Verified Repo & Pinned SHA | Verified Release Rights | Mechanism Distinct from MirrXor v0.1 POS & v0.2 RhythmFormer |
|---|---|---|---|---|
| **ME-rPPG** · Wang et al. (2025), **Tsinghua Univ & CCNU** | [arXiv:2504.01774](https://arxiv.org/abs/2504.01774) | [KegangWangCCNU/ME-rPPG](https://github.com/KegangWangCCNU/ME-rPPG/tree/3241df871b74) (`3241df871b74`), [open-rppg](https://github.com/KegangWangCCNU/open-rppg/tree/fff88d5e15b8), [ME-rPPG-demo](https://github.com/Health-HCI-Group/ME-rPPG-demo) | **MIT** (`LICENSE` + explicit README grant for code & `model.onnx` / `ME.rlap.weights.h5`). **Caveat:** trained on RLAP (`CC BY-NC-ND 4.0`); `PhysBench` training repo has no `LICENSE` and is incomplete. Sibling `FacePhys` is non-commercial. | Per-frame **MediaPipe FaceMesh crop → 36×36 `INTER_AREA` downsampling** (averages across 8×8 codec macroblocks) + causal single-frame **State Space Duality (SSD)** taking explicit frame delta `dt` (handles irregular webcam FPS). Replaces MirrXor's fixed 20 s Haar box and non-causal 160-frame transformer chunks. |
| **ResoPhys** · He, Chu, Li, Jiang, Xu, Zhao, Shi (2026), **Xi'an Jiaotong Univ** (+ Oulu) | [IEEE JBHI 2026](https://doi.org/10.1109/JBHI.2026.3658945) | [HeZhongTian-xjtu/ResoPhys](https://github.com/HeZhongTian-xjtu/ResoPhys/tree/d3706eccc4aa) (`d3706eccc4aa`, 121 files) | **Clean MIT** (root `LICENSE` + `model/mamba/LICENSE`). No weights shipped; cleanest codebase for clean-room training on cleared data. | **Unsupervised plug-and-play front-end:** dynamic 4-expert scale-aware convolutions (`SA_upsample`) + **Multi-Resolution Spatio-Temporal PSD Contrastive Loss** (`ContrastLoss`), evaluated on MPEG-4 compressed COHFACE down to 16×16. Wraps PhysNet, PhysFormer, or RhythmMamba without PPG labels. |
| **TNM** · Wang et al. (2024), **CCNU & Tsinghua Univ** | [arXiv:2411.15283](https://arxiv.org/abs/2411.15283) | [KegangWangCCNU/TemporalNormalization](https://github.com/KegangWangCCNU/TemporalNormalization/tree/d1cb2416b613) (`d1cb2416b613`) | **No root `LICENSE` (404)**; patched PhysNet file carries conflicting research-only/MIT header. **Clean-room usable via paper math** (~15 lines closed-form linear detrending). | Per-pixel/per-feature **closed-form linear temporal detrending + unit-RMS normalization** on **raw** frames, replacing consecutive-frame `diff` inputs that amplify H.264 quantization steps and replacing MirrXor v0.2's global z-score (which leaves lighting/pose ramps intact). |
| **CodePhys** · Chu, Xia, Yuan, Liu, Seppänen, Zhao, Shi (2025), **XJTU & Tencent AI Lab** (+ Oulu) | [IEEE JBHI 2025](https://doi.org/10.1109/JBHI.2025.3540134) · [arXiv:2502.07526](https://arxiv.org/abs/2502.07526) | [xjtucsy/CodePhys](https://github.com/xjtucsy/CodePhys/tree/2a2e5cb09f86) (`2a2e5cb09f86`, 63 files incl. `.pyc`) | **No `LICENSE` (All Rights Reserved).** Complete 2-stage PyTorch training code, zero weights; cannot copy/modify/redistribute without permission. | **Two-stage VQ-VAE Discrete PPG Codebook Querying:** learns discrete noise-free PPG latent atoms from contact PPG (`CodeRppgNet`), then maps motion-, occlusion-, and compression-degraded video features (VIPL-HR, COHFACE) onto clean codebook indices via `CodeLoss` + spatial weight map. Distinct from direct regression. |
| **TFA + PFE** · Li, Yu, Shi (2023), **XJTU & Great Bay Univ** | [AAAI 2023](https://doi.org/10.1609/aaai.v37i1.25217) | [LJW-GIT/Arbitrary_Resolution_rPPG](https://github.com/LJW-GIT/Arbitrary_Resolution_rPPG/tree/3336fb6d363e) (`3336fb6d363e`, 16 files) | **No `LICENSE` (All Rights Reserved).** Bundles `weights/spynet_.pth` with unverified upstream optical-flow terms. | **Temporal Face Alignment (TFA)** via **SPyNet optical-flow pixel warping** between adjacent frames + **Physiological Feature Extraction (PFE)** + **Cross-Resolution Consistency (`crcloss`)**. Explicitly warps pixel-level head motion, unlike MirrXor's static/lagged Haar crops. |
| **CVD** · Niu, Yu, Han, Li, Shan, Zhao (2020), **CAS ICT / UCAS** (+ Oulu) | [ECCV 2020 Oral](https://arxiv.org/abs/2007.08213) | [nxsEdson/CVD-Physiological-Measurement](https://github.com/nxsEdson/CVD-Physiological-Measurement/tree/c06141e6d2ff) (`c06141e6d2ff`, 47 files) | **No `LICENSE` (All Rights Reserved).** Legacy MATLAB 2018b + Python 2.7 + PyTorch 0.4.1; MATLAB `MSTmap` + `test.py` + `model_disentangle.py` (no complete modern trainer). | **63-subset Multi-Scale Spatial-Temporal Map (`MSTmap`)** over 6 landmark ROIs in **RGB + YUV** (aligned with H.264 4:2:0 chroma planes) + **cross-video physiological/noise (`z_p` vs `z_n`) feature disentanglement**. Distinct from MirrXor's 3-box RGB-only pooling. |
| **STVEN + rPPGNet** · Yu, Peng, Li, Hong, Zhao (2019), **Univ of Oulu** *(Chinese authors, Finnish primary institution; Yu now GBU)* | [ICCV 2019](https://arxiv.org/abs/1907.11921) | [ZitongYu/STVEN_rPPGNet](https://github.com/ZitongYu/STVEN_rPPGNet/tree/088c20be7c76) (`088c20be7c76`, 8 files) | **License conflict (Non-commercial):** MIT `LICENSE` contradicted by README & `models/STVEN.py` (*"commercial use is not allowed"*). Incomplete (no dataloader/preprocessing/weights). | **Two-stage Spatio-Temporal Video Enhancement Network (STVEN)** (factorized 2+1D residual convs with L1+PSNR loss restoring 250–1000 kbps H.264 video) feeding **rPPGNet** (skin-segmentation attention + partition constraints). |
| **Physiological-Preserving Compression** · Wang, Shan, Liu, Zhou, Shu (2025), **Shandong Computer Science Center / Qilu Univ of Tech** | [IEEE JBHI 2025](https://doi.org/10.1109/JBHI.2025.3526837) | [remote-PPG/rppg_video_compression](https://github.com/remote-PPG/rppg_video_compression/tree/4ca75440ac6c) (`4ca75440ac6c`) + [CompressedUBFC](https://github.com/WangJieying/CompressedUBFC/tree/790f710de254) | **Apache-2.0 wrapper, but broken/unreproducible:** `.gitmodules` points to private/404 `remote-PPG/rppg_toolbox.src.git`; README states core algorithms are withheld. `CompressedUBFC` has no `LICENSE`. | **Encoder-side** codec benchmark (`libx264`/`libx265`/`av1`/`vp9`/`mjpeg`) + ROI bit allocation on `ZJXU-MOTION` (`static`/`walk`) and UBFC-Phys. Excluded for MirrXor inference because it requires controlling the sender's encoder and core code is withheld. |

*Additional excluded Chinese leads verified live:* **[EnVision-Research/NEST-rPPG](https://github.com/EnVision-Research/NEST-rPPG/tree/642af482f138)** (HKUST-GZ/GBU/CAS, CVPR 2023 — no root `LICENSE`, domain generalization without explicit compression module) and **[VUT-HFUT/PhysDiff](https://github.com/VUT-HFUT/PhysDiff/tree/c4a17679cc3c)** (HFUT, AAAI 2025 — no `LICENSE`, only 3 files: 1-line README + 2 denoiser files, unrunnable).

---

## 2. Closest Baselines in MirrXor

1. **Primary Classical Baseline — MirrXor v0.1 POS ([mirror.py](../../mirror.py)):**
   - 120 ms Haar face redetection with `0.75/0.25` EMA box smoothing, 3 fixed RGB rectangles (forehead + left/right cheeks), 30 Hz interpolation, 1.6 s (48-frame) POS overlap-add, 1800-point Hann FFT over 42–180 BPM, and structural/quality gates (`quality >= 0.18`, `amp >= 1e-4`, `blockiness <= 3`, `bppf >= 0.005`, `rgb_diff_p95 <= 5`, box shift `<= 19%`).
   - Recorded repo performance: MCD-rPPG `10.30 BPM` MAE original → `26.00 BPM` at H.264 CRF 28 (`10/16`); EMPD `0.33 BPM` original → `22.67 BPM` at CRF 28 (`3/4`); `0%` accepted at CRF 43.
2. **Primary Neural Baseline — MirrXor v0.2 Frozen RhythmFormer ([mirrxor.py](../../mirrxor.py), [MODEL-v02.md](../../MODEL-v02.md)):**
   - Fixed first-detected Haar box enlarged 1.5× per 20 s window, 128×128 RGB, global window z-score, four 160-frame non-causal chunks crossfaded (`PURE_cross_RhythmFormer.pth`, USTB/SJTU).
   - Recorded repo performance: EMPD `0.00 BPM` MAE original (`3/4`) → `28.00 BPM` MAE at H.264 CRF 28 (`2/4`, bias `+28 BPM`), `0/4` at CRF 43.
3. **Adjacent Unrun Neural Comparator (already scouted in [research/scout.md](../../research/scout.md)):**
   - **RhythmMamba** (`zizheng-guo/RhythmMamba`, AAAI 2025, USTB/SJTU, MIT code, same upstream PURE/VIPL training-data caveat as RhythmFormer).

---

## 3. Executed Synthetic Decisive Test (Real FFmpeg 9.1 `libx264`)

To test distinct Chinese-literature mechanisms **today** with zero participant downloads or weights, [synthetic_bench.py](synthetic_bench.py) generates 20 s (600-frame, 30 fps, `160×120`) procedural Lambertian face-patch RGB videos at physically realistic webcam BVP modulation (~0.35–0.40% AC/DC: `ΔR=0.20, ΔG=0.60, ΔB=0.28` uint8), transcodes them through **real `ffmpeg -c:v libx264 -preset fast -pix_fmt yuv420p -crf {23,28,35,43}`** (plus `raw`), and compares three methods on identical decoded frames and MirrXor's exact 42–180 BPM Hann FFT grid:

- **`mirrxor_pos_baseline`:** Exact pure-Python port of `mirror.py` (120 ms lagged EMA box + 3 fixed RGB ROIs + pooled 1.6 s POS + MirrXor gates).
- **`cn_tracked_tnm_pos`:** Ablation isolating per-frame face alignment + clean-room `TNM` linear temporal detrending (`arXiv:2411.15283`) on 3 ROIs.
- **`cn_multi_roi_tnm_consensus`:** Per-frame aligned **6-subregion facial grid** (CVD/ME-rPPG) + **`TNM`** linear detrending + per-ROI POS + **pairwise cross-ROI PSD coherence weighting** (ResoPhys/CVD) + **trajectory periodic-motion confound gate** + **static/frozen-GOP active-frame guard**.

### Aggregate Results ([synthetic_results.json](synthetic_results.json))

| Method | Positive Raw–CRF35 Acc | Positive Raw–CRF35 MAE (BPM) | CRF 28–35 Acc | CRF 28–35 MAE (BPM) | Neg. Control False Accepts (out of 10) |
|---|---:|---:|---:|---:|---:|
| `mirrxor_pos_baseline` | 11/12 | 13.818 | 5/6 | 18.400 | **6/10** (5 motion decoy + **1 frozen CRF 28**) |
| `cn_tracked_tnm_pos` | 11/12 | 13.273 | 5/6 | 17.200 | **6/10** (5 motion decoy + **1 frozen CRF 28**) |
| `cn_multi_roi_tnm_consensus` | 11/12 | **10.818** | 5/6 | 17.800 | **0/10** (100% safe abstention) |

### Key Per-Condition Findings (Un-gamed, Real `libx264`)

| Scenario (GT BPM) | Condition | `mirrxor_pos_baseline` | `cn_tracked_tnm_pos` | `cn_multi_roi_tnm_consensus` | Diagnostic Takeaway |
|---|---|---:|---:|---:|---|
| `stationary_clean` (72) | raw / CRF 23 / CRF 28 | 72 / 72 / 72 (0.0 err) | 72 / 72 / 72 (0.0 err) | 72 / 72 / 72 (0.0 err) | Exact parity on clean & moderate CRF 28. |
| `stationary_clean` (72) | CRF 35 / CRF 43 | `None` / `None` | `None` / `None` | `None` / `None` | Quantization erases 0.60-uint8 BVP; all safely abstain. |
| `head_motion_drift` (78) | CRF 28 | 79 (`1.0` err) | **78 (`0.0` err)** | **78 (`0.0` err)** | Per-frame alignment + TNM removes 120 ms box lag & ramp drift. |
| `head_motion_drift` (78) | CRF 35 / CRF 43 | 47 / 47 (`31.0` err) | 52 / 47 (`26.0/31.0`) | 49 / 51 (`29.0/27.0`) | **Real codec wall:** H.264 motion-comp residuals create spatially coherent false peaks across all 6 ROIs. |
| `motion_glare_localized` (84, 114 decoy) | raw | 114 (`30.0` err) | 114 (`30.0` err) | **84 (`0.0` err)** | Spatial PSD consensus isolates 4 clean ROIs from 2 glare ROIs. |
| `motion_glare_localized` (84, 114 decoy) | CRF 23–43 | 114 (`30.0` err) | 114 (`30.0` err) | 114 (`30.0` err) | **Real codec wall:** `yuv420p` macroblock/QP coupling bleeds high-amplitude glare across ROIs. |
| `periodic_motion_decoy` (None, 105 bob) | raw–CRF 43 | 105×4, 47 (`5/5` false) | 105×4, 47 (`5/5` false) | **`None` (`0/5` false)** | Face-trajectory PSD coupling catches periodic-motion lock-on. |
| `frozen_static` (None) | **CRF 28** | **42 (`false accept!`)** | **42 (`false accept!`)** | **`None` (`frozen_or_static_gop`)** | **Real MirrXor gate bug:** lossy H.264 I/P-frame step leaks `quality=0.1852 >= 0.18` at 42 BPM edge bin! |

Reproduce and verify locally (stdlib + FFmpeg only, ~20 s):
```sh
python3 experiments/cn-motion/synthetic_bench.py
python3 -m unittest discover -s experiments/cn-motion -p 'test_*.py' -v
```

---

## 4. Decisive Real-Data Test Protocol (Next Stage, Aligned with [docs/training-strategy.md](../../docs/training-strategy.md))

When authorized fixtures are opened in a dedicated evaluation sprint (not executed here):

1. **Datasets & zero-leakage split:** Evaluate zero-shot on cleared, participant-separated **EMPD** (Taiyuan Univ of Tech, CC BY 4.0) and **MCD-rPPG** (CC BY 4.0) — both strictly disjoint from PURE, UBFC-rPPG, COHFACE, VIPL-HR, and RLAP — plus a consented local webcam motion+compression stress set (natural talking/head-turn + H.264 CRF 23/28/35/43 + lossy frozen-CRF28 negative control).
2. **Four locked arms evaluated on identical 20 s windows, clocks, and structural gates:**
   - **Control 1:** MirrXor v0.1 POS (`mirror.py`, fixed thresholds).
   - **Control 2:** MirrXor v0.2 frozen `RhythmFormer` (`PURE_cross_RhythmFormer.pth`).
   - **Candidate A (Zero-weight permissive signal upgrade):** MediaPipe Face Landmarker (`Apache-2.0`, 478 landmarks) + 6-ROI `YUV/RGB` grid + clean-room `TNM` + multi-ROI PSD consensus + trajectory-confound & lossy-frozen-GOP gates.
   - **Candidate B (Chinese streaming neural upgrade):** `ME-rPPG` (`KegangWangCCNU/ME-rPPG@3241df871b74`, MIT code/ONNX, MediaPipe 36×36 `INTER_AREA` + streaming SSD with explicit `dt`) — internal research benchmark first until RLAP `CC BY-NC-ND 4.0` weight provenance is cleared.
   - **Candidate C (Clean-license trainable neural upgrade, if Candidate B fails rights clearance or CRF 28 target):** `ResoPhys` (`HeZhongTian-xjtu/ResoPhys@d3706eccc4aa`, clean MIT) + clean-room `TNM` trained from scratch on cleared multi-CRF (source + CRF 28/35) participant-separated recordings with unsupervised multi-resolution PSD contrastive pretraining + Gaussian spectral CE loss per [docs/training-strategy.md](../../docs/training-strategy.md).
3. **Pass / Promote Criteria (per [docs/training-strategy.md](../../docs/training-strategy.md)):**
   - **Rejection controls:** `0%` acceptance on empty, frozen-CRF0, **frozen-CRF28**, missing-face, and CRF 43 fixtures.
   - **Co-primary conditions (Source & H.264 CRF 28):** `>= 80%` scorable coverage, `>= 70%` common coverage with both controls, MAE `<= 5 BPM`, `<= 10%` windows with `|error| > 10 BPM`.
   - **Decisive compression gain:** Paired participant-bootstrap (10,000 resamples, seed 42) **CRF 28 MAE reduction `>= 2.0 BPM`** over **both** POS and RhythmFormer on common and equal-80%-coverage sets with **lower 95% CI > 0**, and Source MAE upper 95% regression bound `<= 1.0 BPM`.
   - **Runtime gate:** CPU/WASM p95 latency `<= 5 s` per 20 s clip, peak memory `<= 512 MiB`.

---

## 5. Limitations

- **Synthetic-vs-real domain gap:** Our procedural `160×120` Lambertian oval isolates real `libx264` quantization, 4:2:0 chroma subsampling, GOP refresh steps, rigid translation, and localized glare, **but** does not simulate non-rigid facial expressions, ballistocardiographic (BCG) micro-motion, skin-tone melanin absorbance variance, auto-exposure/auto-white-balance hunting, or real lens noise. Synthetic wins prove mechanism feasibility and gate correctness only — never real-world BPM accuracy.
- **RLAP upstream license caveat on `ME-rPPG`:** Although `KegangWangCCNU/ME-rPPG` explicitly marks both code and `model.onnx` / `ME.rlap.weights.h5` as MIT, RLAP itself is recorded as `CC BY-NC-ND 4.0` in [research/registry.csv](../../research/registry.csv), and `PhysBench` training code is currently unpublished/unlicensed. Confirm whether weights trained on `CC BY-NC-ND 4.0` video are cleared for redistribution before any non-internal release.
- **Unlicensed Chinese SOTA repos:** `CodePhys` (VQ-VAE codebook), `Arbitrary_Resolution_rPPG` (SPyNet TFA+PFE), `CVD` (MSTmap disentanglement), `NEST-rPPG`, `PhysDiff`, and `TemporalNormalization` have **no root `LICENSE`**. Their ideas can inform clean-room re-implementations from published papers, but their source code must **not** be vendored.
- **Unreproducible codec wrapper:** `remote-PPG/rppg_video_compression` cannot be run as published due to its 404 private submodule and withheld core compression code.
- **Residual CRF 35–43 motion failure:** Even with per-frame tracking and 6-ROI consensus, heavy H.264 motion-compensation artifacts remain spatially correlated across the face and require learned neural priors and/or stronger codec-aware abstention.

---

## 6. Recommendation & Handoff

1. **Immediate low-risk hardening (Go now, permissive, zero weights):**
   - Port the **lossy frozen-GOP active-frame guard** and **face-trajectory periodic-motion confound gate** (plus MediaPipe `Apache-2.0` per-frame landmark ROI tracking + clean-room `TNM` + 6-ROI PSD consensus) into the next MirrXor signal-gate evaluation branch — immediately fixing the verified **CRF 28 frozen-video `42 BPM` false accept** and periodic-motion lock-on.
2. **Next internal neural benchmark (Go for internal eval; Hold commercial redistribution pending RLAP clearance):**
   - Benchmark **`ME-rPPG`** (`KegangWangCCNU/ME-rPPG@3241df871b74`, MIT ONNX, 36×36 `INTER_AREA` + streaming SSD with `dt`) alongside `RhythmFormer` and `POS` on the locked EMPD/MCD-rPPG CRF 28 decisive test. Its ~3.6 MB ONNX footprint and native browser/WASM support directly match MirrXor's local-only deployment target.
3. **Clean-license trainable path (Go if `ME-rPPG` fails CRF 28 target or RLAP rights block redistribution):**
   - Adopt **`ResoPhys`** (`HeZhongTian-xjtu/ResoPhys@d3706eccc4aa`, clean MIT) augmented with clean-room **`TNM`** linear detrending and multi-CRF (`source + CRF 28 + CRF 35`) augmentation on cleared participant-separated data.
4. **Explicit No-Go / Do Not Vendor:**
   - Do **not** vendor `CodePhys`, `Arbitrary_Resolution_rPPG`, `CVD`, `NEST-rPPG`, `PhysDiff`, or `STVEN_rPPGNet` (missing licenses or explicit non-commercial conflict), and do **not** build on `remote-PPG/rppg_video_compression` (private 404 submodule + encoder-only scope).
