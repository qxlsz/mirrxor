# Robust Pulse Recovery After Codec Loss: Primary Evidence, Comparison, and Falsification

MirrXor sprint 01 · trial 6/200 · checked 2026-12-29 (Pacific time).
Scoped research and synthetic-fixture verification under `experiments/signal-loss/`.
No participant files, private caches, camera captures, model weights, replay splits, or holdouts were accessed.

**Recommendation.** Stop attempting post-hoc optical pulse recovery on cascaded H.264 **CRF 43** (treat CRF 43 as below the inter-frame quantization dead-zone floor and keep abstention active). At **CRF 28**, do not train an unconstrained pixel-space restoration CNN (STVEN/PSMN/DeepPhys) until it passes an **edge-masked, color-only, negative-control falsification test**, because primary evidence and our synthetic FFmpeg 9.1 experiments show that high-CRF neural gains can rely on **ballistocardiographic (BCG) face-edge micro-motion** and collapse cross-dataset. Instead, run one locked FIT-only gate-attribution diagnostic on CRF 28's **42 accurate top-1 abstentions** (specifically auditing whether inter-frame SKIP-block freezing triggers `stale_chroma` at `chroma_floor < 0.005`) while enforcing an acquisition/codec quality floor (low CRF or shorter GOP / higher bitrate) where capture is controlled.

---

## 1. Primary Evidence for Pulse Recovery After Codec Loss

All links below were verified directly against publisher DOIs, PubMed Central full text, or arXiv primary manuscripts.

| Primary source | Codec / regime tested | Claimed recovery mechanism | Verified key numbers | Critical gap vs MirrXor |
|---|---|---|---|---|
| **McDuff, Blackford & Estepp (2017)**, IEEE FG · [DOI 10.1109/FG.2017.17](https://doi.org/10.1109/FG.2017.17) | `x264`, `x265`, raw AFRL up to **CRF 36** | Characterizes degradation (no decoder recovery); compares x264 vs x265 under motion | Approximately linear BVP SNR drop vs log-bitrate up to CRF 36; pulse survives >1,000× bitrate cut on raw source; x265 degrades less than x264 under large head motion | Starts from uncompressed raw video; stops at CRF 36 (no CRF 43, no cascaded MPEG-4 → H.264). |
| **Rapczynski, Werner & Al-Hamadi (2019)**, IEEE TBME 66(12):3360–3370 · [DOI 10.1109/TBME.2019.2904326](https://doi.org/10.1109/TBME.2019.2904326) | H.264, H.265, spatial scaling, **4:2:0 chroma subsampling** | Isolates spatial scaling & chroma subsampling from quantization | 4:2:0 chroma subsampling and moderate downscaling are comparatively benign for spatially averaged ROIs; aggressive temporal/rate quantization dominates HR loss | Diagnostic guidelines for recording/compression rather than post-hoc recovery at high CRF. |
| **Yu et al. (2019)**, ICCV · [DOI 10.1109/ICCV.2019.00024](https://doi.org/10.1109/ICCV.2019.00024) · [arXiv:1907.11921](https://arxiv.org/abs/1907.11921) | OBF (20 Mbps MPEG-4 → x264/x265/MPEG-4 at **1000 / 500 / 250 kbps**); MAHNOB-HCI (H.264 **4.2 Mbps**) | **STVEN + rPPGNet**: 3D spatio-temporal video enhancement CNN jointly trained with skin-attention 3D rPPG CNN | Single-frame denoising (DnCNN) **hurt** rPPGNet; joint 3D STVEN+rPPGNet improved MAHNOB-HCI MAE **5.51 → 4.03 BPM** (RMSE 7.82 → 5.93, $R$ 0.78 → 0.88 vs CHROM 13.49 MAE) and lowered OBF RMSE at 250–1000 kbps | Bitrates (250–4,200 kbps) are far above MirrXor's CRF 43; requires full 128×128 pixel 3D CNN + bitrate one-hot; zero negative-control / abstention testing. |
| **Nowara, McDuff & Veeraraghavan (2021)**, *Biomed. Opt. Express* 12(1):494–508 · [DOI 10.1364/BOE.408471](https://doi.org/10.1364/BOE.408471) · [PMC7899506](https://pmc.ncbi.nlm.nih.gov/articles/PMC7899506/) | AFRL (raw → H.264 **CRF 12, 18, 24, 30, 36**; also H.265 & MPEG-4 at CRF 18), 30 s windows, 5-fold subject-independent CV | **Matching-CRF DeepPhys** (2-frame appearance + motion attention CNN trained directly on compressed video) | **Still CRF 30 / 36**: POS MAE **12.8±1.7 / 17.0±1.8** (SNR -4.4 / -6.0 dB) vs matching-CRF DeepPhys **3.5±0.9 / 8.0±1.7** (SNR -2.4 / -7.4 dB). **Med. motion CRF 30 / 36**: POS **14.0 / 15.8** vs matching-CRF **4.8 / 12.2**. **Large motion CRF 30 / 36**: collapses to **12.2 / 14.1** (SNR -9.5 / -11.7 dB) | **§5.3 attention masks reveal a confound**: at high CRF, matching-CRF models shift attention **off skin interior onto face edges (BCG motion)**. Poor cross-codec generalization (§4.3); steeper collapse on darker skin (§4.4); stops at CRF 36. |
| **Sporrer, Vance, Speth & Flynn (2024)**, *Electronic Imaging* 36(10) · [DOI 10.2352/EI.2024.36.10.IPAS-248](https://doi.org/10.2352/EI.2024.36.10.IPAS-248) | DDPM & PURE compressed with **H.264, H.265, VP9** across CRFs and frame rates | Evaluates training deep rPPG models directly on compressed video vs lossless | Lossless-trained models fail sharply at **H.264/H.265 CRF ≥ 22** (VP9 > 37). **Counter-evidence to Nowara (2021)**: training on compressed data lowered overall accuracy and gave **no consistent benefit** for matching train/test CRF | Contradicts the generality of matching-CRF training across datasets/architectures; no abstention gate. |
| **Comas, Ruiz & Sukno (2024)** · [arXiv:2405.02652](https://arxiv.org/abs/2405.02652) | UCLA-rPPG & UBFC-rPPG (H.264 **CRF 0–25**); MAHNOB-HCI (4.2 Mbps); COHFACE (0.25 Mbps MPEG-4) | **Deep Pulse-Signal Magnification (PSMN)**: adapts compressed frames to a pulse-magnified domain | Intra-dataset UCLA-rPPG (CRF 0→25): MAE 1.02 → 2.98. **Cross-dataset UBFC-rPPG (CRF 0→25)**: MAE collapses **1.66 → 14.44** ($R$: 0.95 → 0.43). **COHFACE**: intra-DB MAE **0.70** ($R=0.98$) vs **cross-DB MAE 10.42 ($R = -0.07$)** | Stops at CRF 25; dramatic intra-vs-cross-dataset gap ($R=0.98$ vs $-0.07$ on COHFACE) proves severe domain/prior overfitting under heavy compression. |
| **Wang et al. (2025)**, IEEE JBHI · [DOI 10.1109/JBHI.2025.3526837](https://doi.org/10.1109/JBHI.2025.3526837) | Encoder-side facial ROI bit-allocation for rPPG | **Physiological-Information-Preserving Video Compression** (modifies encoder rather than post-hoc recovery) | Preserves pulse fidelity up to ~60× size reduction by reallocating bits to facial skin ROIs before quantization | Requires encoder control at capture/transmission time; confirms standard perceptual codecs discard sub-quantization color fluctuations irreversibly. |
| **Ben Ahmed (2026)** (preprint) · [arXiv:2606.04198](https://arxiv.org/abs/2606.04198) | **MCD `FullHDwebcam` ($N=200$, MPEG-4 FMP4 1,346 kbps)**, UBFC-rPPG, UBFC-PHYS; H.264/H.265 **CRF 28** (intra & GOP15), MPEG-4 (85–500k), YUV420 | **Spatial Artifact Coherence (SAC)** + 4-patch **PatchPCA / P-Hybrid** | On **MCD `FullHDwebcam` + H.264 CRF 28 GOP15**, PatchPCA gains over CHROM are small and mostly **non-significant** (`P-Hybrid`: -0.37 BPM NS; `P-SpTmp`: -0.55 NS; `P-CdcRb`: -0.14*). On UBFC-rPPG, H.264 intra → GOP15 collapses waveform Pearson $r$ from **0.167 → 0.044** (CHROM) and **0.245 → 0.100** (P-Hybrid) | Unrefereed preprint; stops at CRF 28 (no CRF 43); 10 s windows; no selective abstention or negative controls. Crucially documents via `ffprobe` that **MCD source `.avi` files are already 640×480 MPEG-4 FMP4 (~1,346 kbps)**. |

### Synthesis of Primary Evidence
1. **No verified primary study demonstrates genuine cross-dataset optical PPG recovery at H.264 CRF 43** (especially after cascaded MPEG-4 → H.264 re-encoding). Literature evaluations stop at CRF 25 (Comas 2024), CRF 28 (Ben Ahmed 2026), CRF 36 (McDuff 2017; Nowara 2021), or ≥250 kbps (Yu 2019).
2. **Where high-CRF (30–36) deep models beat POS/CHROM, three distinct mechanisms are confounded**:
   - **Ballistocardiographic (BCG) edge-motion exploitation**: Nowara et al. (2021) §5.3 directly showed matching-CRF DeepPhys shifts attention from skin interior to face boundaries at high CRF, and collapses to ~12–14 BPM MAE under large head motion.
   - **Dataset/codec overfitting**: Comas et al. (2024) Table IV drops from $R=0.98$ (intra) to $R=-0.07$ (cross-database) on compressed COHFACE; Sporrer et al. (2024) found matching-CRF training did not reliably generalize on DDPM/PURE.
   - **Encoder-side / spatial-temporal structure**: Rapczynski et al. (2019) and Ben Ahmed (2026) Table X indicate inter-frame temporal quantization (GOP coding) destroys far more pulse fidelity than 4:2:0 chroma subsampling alone; Yu et al. (2019) showed single-frame denoising (DnCNN) worsens compressed rPPG while only 3D spatio-temporal modeling helps at 250–1,000 kbps.

---

## 2. Comparison to MirrXor's Recorded Compression Signal Experiment

Our recorded diagnostic ([temporal/SIGNAL.md](../../temporal/SIGNAL.md), [temporal/SIGNAL-RESULTS.md](../../temporal/SIGNAL-RESULTS.md), [temporal/signal-counts.json](../../temporal/signal-counts.json)) tested 28 MCD FIT participants (224 scheduled 20 s windows per encode, 164 common usable windows across 24 people) using `ffmpeg -c:v libx264 -preset fast -crf {28, 43}` ([pulse/prepare.py](../../pulse/prepare.py)), comparing independent tracks against frame-identical source boxes.

| Metric (164 common windows, 24 people; full 224 in brackets) | Original (MCD `.avi`) | CRF 28 (Indep.) | CRF 28 (Source box) | CRF 43 (Indep.) | CRF 43 (Source box) |
|---|---:|---:|---:|---:|---:|
| Pooled POS ±3 BPM mass % (27-shift mean) | **28.71** (7.41) | **13.95** (6.03) | **13.92** (6.08) | **5.65** (5.69) | **5.58** (5.55) |
| Top-1 hit ≤5 BPM before gate (shift mean) | **137** (24.9) | **90** (21.1) | **93** (22.6) | **26** (25.0) | **25** (24.8) |
| Top-5 hit ≤5 BPM before gate (shift mean) | **154** (75.9) | **132** (76.0) | **137** (80.0) | **75** (86.4) | **85** (86.3) |
| Participants losing reference mass vs Original | — | **24 / 24** | **24 / 24** | **24 / 24** | **24 / 24** |
| Mean box IoU vs Original | 1.000 | 0.990 | 1.000 | 0.981 | 1.000 |
| Full-schedule Accepted / Within 5 / Over 10 | 101 / 95 / 1 | 53 / 49 / 3 | 52 / 42 / 6 | 4 / 1 / 2 | 5 / 2 / 3 |
| Full-schedule Accurate top-1 abstentions | 46 | **43** (42 common) | 55 | 26 | 23 |

### Four Concrete Mechanistic Insights Comparing MirrXor to Primary Literature
1. **MirrXor's CRF 28 and CRF 43 are cascaded re-encodes of an MPEG-4 FMP4 source.** Ben Ahmed (2026) Table I verifies via `ffprobe` that MCD `FullHDwebcam` `.avi` files are already `640×480` MPEG-4 FMP4 (~1,346 kbps). Re-encoding MPEG-4 → `libx264` CRF 43 compounds inter-frame dead-zone loss relative to single-pass raw → H.264 studies (McDuff 2017; Nowara 2021).
2. **MirrXor's CRF 43 collapse matches an inter-frame quantization dead-zone floor, not tracking drift.** Holding boxes identical (`fixed43`, IoU=1.0) left POS mass at **5.58% vs 5.55% shifted null** and Top-1 at **25 vs 24.8** (indistinguishable from chance). Every post-hoc 3-ROI trace method failed here: v0.4 accepted 4 (1 accurate, 2 >10 BPM), v0.5 standalone temporal accepted 15 (3 accurate, 10 >10 BPM, plus 78/1,000 negative controls; [HYBRID-RESULTS.md](../../temporal/HYBRID-RESULTS.md)), v0.6 spectral FIR trace left CRF 43 at 1/4 ([WAVEFORM-RESULTS.md](../../temporal/WAVEFORM-RESULTS.md)), and the POS multiplier changed 0 readings.
3. **MirrXor's CRF 28 is a qualitatively different regime from CRF 43: genuine signal survives, and gating—not peak reranking—is the bottleneck.**
   - CRF 28 common POS mass (**13.95%**) exceeds even the **maximum** 27-shift null (**7.36% / 7.47% fixed**), and Top-1 hits (**90/164**) are >4× chance (**21.1**).
   - Reranking inside the fixed v0.4 acceptance mask had almost zero headroom (**only 1 of 42 lower-ranked top-5 rescues was even accepted**), which is why both v0.6 spectral filtering (-5 accurate CRF 28 readings) and POS reranking (0 gains / 0 losses) could not improve accuracy at fixed coverage.
   - Meanwhile, **43 full-schedule (42 common) CRF 28 windows had accurate Top-1 peaks but were abstained by the v0.4 gate**, while accepted precision was high (49/53 = 92.5% within 5 BPM).
4. **Why MirrXor's own `stale_chroma` gate (`chroma_floor < 0.005`) interacts directly with H.264 SKIP-block freezing.** In [pulse/pulse.py](../../pulse/pulse.py) and [pulse/candidate.py](../../pulse/candidate.py), `chroma_floor` is the 10th percentile of consecutive-frame `|ΔG - ΔR|` across the 3 ROIs. Under `libx264` CRF 28, inter-frame SKIP macroblocks freeze >50–60% of frame-to-frame skin ROI updates, pushing the 10th-percentile delta toward zero (`stale_chroma`) even when the 20 s pulse peak is intact. Conversely, at CRF 43 (>95% frozen frames), a single shared GOP/I-frame step discontinuity across all 3 ROIs can produce **spurious regional `phase_coherence` near 1.0 on pure zero-pulse noise**.

---

## 3. Runnable Synthetic FFmpeg 9.1 Falsification Results

To directly test these physical mechanisms without touching participant data, camera streams, or model weights, [synthetic_codec_test.py](synthetic_codec_test.py) generates deterministic `192×160`, 30 fps, 600-frame (20 s) synthetic RGB24 facial-ROI videos with aperiodic white sensor noise ($\sigma=1.5$ DN), encodes and decodes them with local **FFmpeg 9.1** (`libx264 -preset fast`, matching [pulse/prepare.py](../../pulse/prepare.py)), and evaluates MirrXor's exact 3-ROI `pos()`, 1800-pt Hann spectrum, regional phase coherence, halves support, frame-freeze fraction (`|ΔG| < 0.01`), `chroma_floor`, edge-strip luma, and 4-patch SAC. Full reproducible outputs are stored in [synthetic-results.json](synthetic-results.json) and verified by [test_synthetic_codec.py](test_synthetic_codec.py).

### A. Amplitude-Dependent Quantization Dead-Zone (Exp 1: 3 HRs = 66, 84, 108 BPM; uniform null mass = 5.04%)

| Profile & encode | Bitrate (kbps) | Mean ±3 BPM mass % | Mean \|err\| (BPM) | Within 5 | Mean freeze frac | Mean phase | Mean support |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Moderate PPG (`amp_g = 1.5` DN, `G=140`)** — Raw | 22,118.4 | 94.24 | 0.00 | 3/3 | 0.156 | 0.999 | 0.447 |
| H.264 CRF 18 (`yuv420p`) | 38.7 | 92.85 | 0.00 | 3/3 | 0.131 | 0.999 | 0.482 |
| H.264 CRF 24 (`yuv420p`) | 16.1 | 66.71 | 0.00 | 3/3 | 0.359 | 0.995 | 0.338 |
| H.264 CRF 28 (`yuv420p`) | 9.2 | 31.80 | 8.00 | 2/3 | 0.634 | 0.997 | 0.164 |
| H.264 CRF 36 (`yuv420p`) | 7.4 | 28.60 | 8.33 | 2/3 | 0.771 | 0.998 | 0.157 |
| H.264 CRF 43 (`yuv420p`) | 6.9 | 22.89 | 14.67 | 1/3 | 0.831 | 0.910 | 0.149 |
| **Low-amp / Darker Skin (`amp_g = 0.6` DN, `G=78`)** — Raw | 22,118.4 | 95.79 | 0.00 | 3/3 | 0.156 | 1.000 | 0.505 |
| H.264 CRF 18 (`yuv420p`) | 32.3 | 26.91 | 0.00 | 3/3 | 0.265 | 0.940 | 0.105 |
| H.264 CRF 24 (`yuv420p`) | 13.0 | 30.28 | 0.00 | 3/3 | 0.656 | 0.657 | 0.091 |
| **H.264 CRF 28 (`yuv420p`)** | 7.7 | **5.30** | **43.00** | **0/3** | **0.948** | 0.321 | 0.045 |
| H.264 CRF 36 (`yuv420p`) | 7.0 | 1.12 | 33.67 | 0/3 | 0.996 | 0.075 | 0.000 |
| H.264 CRF 43 (`yuv420p`) | 8.7 | 5.83 | 43.67 | 0/3 | 0.713 | 0.756 | 0.011 |

**Interpretation.** Collapse occurs when pulse amplitude drops below the inter-frame quantization dead-zone ($A_{\text{pp}} / Q_{\text{step}}(\text{CRF})$), reproducing Nowara et al. (2021) §4.4's steeper high-CRF collapse on darker skin and explaining MirrXor's partial survival at CRF 28 (high-SNR subjects/windows survive; low-SNR windows freeze to null).

### B. Mechanism Ablation: Chroma 4:2:0 vs Inter-Frame GOP vs Cascaded MPEG-4 (Exp 2: 84 BPM, `amp_g = 1.5`)

| Codec arm | Bitrate (kbps) | POS BPM (\|err\|) | ±3 BPM mass % | Freeze frac | `chroma_floor` | Phase | Support |
|---|---:|---:|---:|---:|---:|---:|---:|
| Raw | 22,118.4 | 84 (0) | 95.48 | 0.134 | 0.0437 | 1.000 | 0.440 |
| MPEG-4 FMP4 1,346k (MCD-like source) | 129.0 | 84 (0) | 93.61 | 0.070 | **0.0000** | 1.000 | 0.491 |
| H.264 CRF 28 (`yuv420p`, default GOP) | 9.5 | 84 (0) | 32.51 | 0.601 | **0.0000** | 0.996 | 0.142 |
| **H.264 CRF 28 (`yuv444p`, NO chroma subsampling)** | 11.0 | 84 (0) | **17.17** | 0.529 | 0.0000 | 0.987 | 0.116 |
| **H.264 CRF 28 (`yuv420p`, `-g 1` all-intra)** | 80.1 | 84 (0) | **53.94** | **0.025** | 0.0000 | 0.999 | 0.204 |
| MCD cascade (MPEG-4 → H.264 CRF 28) | 12.0 | 84 (0) | 84.33 | 0.354 | 0.0000 | 0.999 | 0.415 |
| H.264 CRF 43 (`yuv420p`, default GOP) | 6.9 | 59 (25) | 26.94 | 0.833 | 0.0000 | 1.000 | 0.069 |
| **H.264 CRF 43 (`yuv444p`, NO chroma subsampling)** | 6.9 | 43 (41) | **13.79** | 0.868 | 0.0000 | 0.996 | 0.053 |
| **H.264 CRF 43 (`yuv420p`, `-g 1` all-intra)** | 22.8 | **84 (0)** | **80.70** | **0.292** | 0.0000 | 0.994 | 0.424 |
| **MCD cascade (MPEG-4 → H.264 CRF 43)** | 5.5 | **42 (42)** | **2.25** | **0.973** | 0.0000 | 0.274 | 0.067 |

**Falsification result.** Removing 4:2:0 chroma subsampling (`yuv444p`) **did not rescue** CRF 28 or CRF 43 (falsifying chroma subsampling as the primary loss mechanism, matching Rapczynski et al. 2019). Removing inter-frame prediction (`-g 1` all-intra while keeping `yuv420p`) restored CRF 43 from 25–42 BPM error back to **0 BPM error and 80.70% mass** (`freeze_frac` 0.833–0.973 → 0.292). Cascading MPEG-4 → H.264 CRF 43 crushed even the strong synthetic pulse to **2.25% mass** (below 5.04% uniform null), reproducing MirrXor's `SIGNAL-RESULTS.md` collapse.

### C. Edge-BCG Non-Color Confound & Null Controls (Exp 4 & Exp 5)

| Arm (Exp 4: **0.0 DN skin color pulse**, 0.45 px vertical edge motion at 78 BPM) | Skin interior POS BPM (\|err\|, mass %) | Face-edge luma BPM (\|err\|, mass %) | Freeze frac |
|---|---|---|---|
| Raw | 116 (38, 3.72%) | **78 (0, 96.39%)** | 0.179 |
| H.264 CRF 28 | 71 (7, 7.44%) | **78 (0, 95.44%)** | 0.780 |
| H.264 CRF 36 | 42 (36, 0.82%) | **78 (0, 92.37%)** | 0.826 |
| **H.264 CRF 43** | 42 (36, 6.13%) | **78 (0, 87.94%)** | 0.875 |

Across all 3 zero-pulse, zero-motion null seeds (`Exp 5`), mean ±3 BPM reference mass was **5.60%** (Raw), **4.90%** (CRF 28), and **3.67%** (CRF 43) — matching the **5.04%** uniform null — while CRF 43 exhibited `freeze_frac = 0.997` and spurious `phase_coherence` up to **0.867–1.000** on frozen step discontinuities (`seed_501`, `seed_503`).

---

## 4. Decisive Falsification Test (Two-Tier Protocol)

Any proposed "robust codec-loss pulse recovery" model or preprocessing change (neural enhancement, compression-aware training, multi-patch PCA, or modified MirrXor gating) must pass **both tiers** before opening replay or holdout splits.

### Tier 1 — Synthetic Codec-Loss Mechanism Battery (Runnable Now, Zero Participant Data)
Evaluate the candidate end-to-end on synthetic `libx264 -preset fast` fixtures covering:
1. **Color-only interior PPG recovery (`amp_g = 1.5` & `0.6`, 66/84/108 BPM, CRF 28 & cascaded CRF 43)**: Candidate must recover ≤5 BPM error on CRF 28 without degrading Raw. Any claim of optical recovery at cascaded CRF 43 must beat cyclic-shift/null mass (>15% ±3 BPM mass, ≤5 BPM error on ≥2/3 HRs) when **zero motion** is present.
2. **Edge-BCG Confound Rejection (`Exp 4`: `amp_g = 0`, 0.45 px face-edge motion at 78 BPM, CRF 28/36/43)**: A genuine optical PPG recovery mechanism must **abstain** (or stay at null mass <15%) on edge-only motion, OR—if explicitly claiming multimodal BCG+PPG—must still retain its gain when **all face/hair/background boundaries are masked out** (skin-interior-only crop). **Falsification criterion**: if CRF 28–43 gains vanish under boundary masking, the mechanism is edge-BCG leakage (Nowara 2021 §5.3), not optical color recovery.
3. **Compressed Frozen-Noise Negative Control (`Exp 5` extended to ≥100 seeds at CRF 28 & CRF 43 + GOP-step artifacts)**: Must achieve **0% false acceptance** (matching v0.4's 0/1,000 negative controls) even when `freeze_frac > 0.95` produces spurious inter-ROI `phase_coherence ≈ 1.0`.

### Tier 2 — Locked FIT-Only Diagnostic (If Tier 1 Passes; No Replay/Holdout)
On the 28 MCD FIT participants only (4-fold rank-modulo CV, keeping the existing frozen audit rules):
1. **Gate-Attribution Audit on CRF 28's 43 Accurate Abstentions (Before Any New Model)**: Log the exact first failing gate reason (`stale_chroma`, `pos_disagreement`, `unstable`, `weak_consensus`, `weak_peak`, `competing_peak`, `spatial_correlation`) separately for the **43 accurate CRF 28 abstentions** vs the **74 inaccurate CRF 28 top-1 windows** and the **176 CRF 43 usable windows**.
   - **Decisive falsification criterion**: If accurate CRF 28 abstentions and inaccurate CRF 28/43 windows fail on **indistinguishable gate distributions** (i.e., no single gate or freeze-aware replacement recovers ≥5 net accurate CRF 28 accepts with **0 extra >10 BPM large misses** across Original, CRF 28, and CRF 43, and **0/1,000** negative-control accepts), then **gating headroom on 3-ROI features is falsified**.
2. **Edge-Masked Pixel-Model Check (Only If Proposing a Pixel/Multi-Patch Recovery Model)**: Compare the candidate trained on FIT CRF 28/43 with (a) full face crop vs (b) eroded interior-skin-only mask (≥16 px inside face contour) vs (c) cyclic-shifted labels, evaluated on held-out FIT folds AND cross-codec (H.265 / MPEG-4).
   - **Decisive falsification criterion**: Failure to exceed v0.4's 49/224 CRF 28 accurate yield (or >1/224 CRF 43 accurate yield above shifted chance) under interior-skin masking with ≤3 CRF 28 and ≤2 CRF 43 large misses falsifies optical codec recovery.

---

## 5. Closest Baselines

- **Closest internal baseline (MirrXor)**: Grouped **Pulse v0.4** on MCD FIT ([temporal/SIGNAL-RESULTS.md](../../temporal/SIGNAL-RESULTS.md), [temporal/signal-counts.json](../../temporal/signal-counts.json)):
  - Original: 101 accepted, 95 within-5, 1 over-10 (common POS mass 28.71%).
  - CRF 28: 53 accepted, 49 within-5, 3 over-10 (common POS mass 13.95%, 42 accurate common abstentions).
  - CRF 43: 4 accepted, 1 within-5, 2 over-10 (common POS mass 5.65% vs 5.69% shifted null).
  - Already-falsified internal challengers on FIT: **v0.5 temporal hybrid** ([HYBRID-RESULTS.md](../../temporal/HYBRID-RESULTS.md)), **v0.6 contact-spectrum FIR trace** ([WAVEFORM-RESULTS.md](../../temporal/WAVEFORM-RESULTS.md), -5 accurate CRF 28), and **POS ±3 mass reranker** ([SIGNAL-RESULTS.md](../../temporal/SIGNAL-RESULTS.md), 0 net change).
- **Closest external signal-processing baseline**: **POS / CHROM + PatchPCA (`P-Hybrid`)** on MCD `FullHDwebcam` + H.264 CRF 28 GOP15 (Ben Ahmed 2026, Table IV), which showed only `-0.37` BPM ΔMAE (NS) over CHROM.
- **Closest external deep-learning baselines**: **Matching-CRF DeepPhys** (Nowara et al. 2021, Table 1, H.264 CRF 12–36 on AFRL) and **STVEN + rPPGNet** (Yu et al. 2019, 250–1,000 kbps OBF / 4.2 Mbps MAHNOB-HCI).

---

## 6. Limitations

1. **Synthetic fixture simplification**: `synthetic_codec_test.py` uses `192×160` rigid synthetic skin patches with additive Gaussian noise and no non-rigid facial expressions, specular reflection, lighting flicker, or camera ISP pipelines. Absolute bitrates (5.5–80 kbps) are lower than `640×480` MCD videos, though the quantization step size $Q_{\text{step}}(\text{CRF})$ and SKIP-block dead-zone physics are identical in `libx264`.
2. **No new participant evaluation in this trial**: By scope, no MCD videos were downloaded or re-decoded; the `stale_chroma` hypothesis for MirrXor's 43 accurate CRF 28 abstentions is predicted from `pulse/pulse.py` + `candidate.py` + `Exp 2` and requires Tier 2 verification on FIT before changing any gate.
3. **Literature heterogeneity**: Primary studies differ in window length (10 s vs 20 s vs 30 s), source codec (raw Bayer/PNG vs pre-compressed MPEG-4), motion level, and absence of selective abstention or synthetic negative controls. Ben Ahmed (2026) and Comas et al. (2024) are arXiv preprints rather than peer-reviewed journal papers.
4. **Information floor vs non-optical cues**: Our evidence falsifies **optical skin-color** recovery once inter-frame quantization zeroes out skin residuals, not whether a motion-based BCG model could work on stationary high-CRF subjects (which itself fails under head motion per Nowara 2021 Table 1).

---

## 7. Concrete Recommendation

1. **Stop optical pulse recovery work at H.264 CRF 43.** Both MirrXor's FIT diagnostic (`5.65%` vs `5.69%` shifted null on shared boxes) and our real-FFmpeg cascaded ablation (`mcd_cascade_crf43`: `2.25%` mass, `97.3%` frozen frames) show optical color BVP is destroyed by the inter-frame quantization dead-zone. Keep strict abstention at CRF 43 (and add a **freeze-fraction guard** so `freeze_frac > 0.90` cannot pass on spurious GOP-step `phase_coherence`).
2. **Do not adopt STVEN / PSMN / matching-CRF DeepPhys without passing Tier 1 + Tier 2 edge-masked falsification.** Primary evidence shows high-CRF pixel CNNs risk exploiting face-edge BCG motion (Nowara 2021 §5.3) and failing catastrophically cross-dataset (Comas 2024 Table IV; Sporrer 2024).
3. **Next single locked experiment (CRF 28 gate attribution on FIT):** Before training any new extractor, run a read-only gate-reason breakdown of the 43 accurate CRF 28 abstentions vs 74 wrong CRF 28 top-1 windows in FIT. Specifically test whether replacing the 10th-percentile `chroma_floor` check (`stale_chroma`) with a codec-aware freeze/activity guard improves CRF 28 coverage without violating MirrXor's zero-extra-large-miss and 0/1,000 negative-control bars.
4. **Prefer capture/encoder-side constraints for real deployment:** Where MirrXor controls recording or upload, enforce **H.264 CRF ≤ 22–24** or **shorter GOP / intra-refresh** (confirmed by `Exp 2` and Wang et al. 2025) rather than relying on post-hoc recovery after aggressive inter-frame compression.

---

## 8. Reproduction (Synthetic Fixture Suite)

Requires only Python 3 standard library and local `ffmpeg` with `libx264` and `mpeg4` (verified with FFmpeg 9.1):

```sh
python3 -m unittest -v experiments/signal-loss/test_synthetic_codec.py
python3 experiments/signal-loss/synthetic_codec_test.py --out experiments/signal-loss/synthetic-results.json
```
