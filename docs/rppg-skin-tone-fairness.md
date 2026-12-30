# MirrXor · Bilingual Facial Skin-Tone, Melanin, and Low-Light rPPG Fairness Audit
# MirrXor · 双语面部肤色、黑色素与低照度 rPPG 公平性系统综述

**Status:** Preregistration locked prior to literature search (`pre-search commit`).  
**Date:** 2026-12-29 (Pacific time)  
**Branch:** `qxlsz/sprint-rppg-fairness-evidence` (based on `origin/main` @ `cf835de`)  
**Scope:** Pure literature, optical physics, dataset audit, and fairness-gate specification. No production code edits and no local model training or heavy compute.

---

## 1. Preregistered Protocol (Locked Before Search)

> [!IMPORTANT]
> This section is committed and pushed to `origin/qxlsz/sprint-rppg-fairness-evidence` **before** running any web or bibliography search. In the completed review, this section will remain verbatim (or with any post-hoc amendments explicitly logged) so every quantitative prediction can be audited against live-verified English and Chinese primary sources.

### 1.1 Preregistered Research Questions

- **RQ1 — Quantified Accuracy & SNR Degradation Across Skin Tone, Lighting, ISP, and Compression:**  
  Across Fitzpatrick Skin Types (FST) I–VI and Monk Skin Tone (MST) 1–10 (and objective ITA° / melanin index proxies where reported), what are the quantified heart-rate Mean Absolute Error (MAE, BPM), RMSE, Pearson $r$, and pulsatile Signal-to-Noise Ratio (SNR, dB) gaps for classical signal-processing methods (**POS**, **CHROM**, **ICA**, Green) and deep rPPG models (e.g., PhysNet, TS-CAN, EfficientPhys, RhythmFormer, PhysFormer) under:
  1. Normal diffuse indoor lighting ($\ge 200$ lux) vs. low indoor lighting ($< 100$ lux, e.g., 10–80 lux);
  2. Automatic camera ISP controls — Auto-Exposure (AE), Auto-Gain Control (AGC), Auto-White-Balance (AWB), and gamma/tone-mapping — vs. locked manual exposure/WB;
  3. Video compression (uncompressed / lossless vs. H.264 / H.265 at moderate CRF 23–28 and heavy CRF $\ge 35$ or low bitrates).

- **RQ2 — Abstention-Induced Coverage Disparity & Dual-Metric Fairness Gates:**  
  How do fixed signal-quality / amplitude / spectral-concentration abstention gates (such as MirrXor v0.1/v0.2's `quality < 0.18`, `POS std < 0.0001`, Haar `< 90%` face coverage, and rapid color/grayscale-change vetoes) systematically reject darker skin tones (FST V–VI / MST 7–10) at disproportionately higher rates — creating **hidden coverage disparity** even when accepted-window MAE appears balanced? What exact **dual-metric fairness gates** (jointly constraining worst-group MAE, inter-group MAE gap, minimum worst-group coverage, and abstention-rate parity gap, plus risk-coverage AUC) must MirrXor enforce so abstention cannot mask algorithmic failure on dark skin?

- **RQ3 — Out-of-Subject Validation of Non-Gimmicky Mitigations:**  
  Which algorithmic, ROI, optical/camera-ISP, and calibration mitigations actually reduce cross-subject skin-tone disparity (evaluated strictly on unseen participants and/or cross-dataset transfers, not same-subject splits) without degrading light-skin accuracy or relying on demographic labels at inference? Specifically evaluate:
  1. Adaptive / skin-segmented / melanin-stratified ROI selection (e.g., cheeks/forehead vs. glabrous/low-melanin or high-perfusion regions, Haar vs. landmark/mesh detectors under low light & dark skin);
  2. Melanin-aware or physics-based color projection & optical modeling (POS, CHROM, PBV, adaptive plane/subspace projection, multi-wavelength / RGB+NIR considerations);
  3. Illumination normalization, specular removal, and camera-ISP stabilization (AE/AWB locking, linear vs. gamma-encoded RGB, bit-depth / quantization headroom);
  4. Per-user personal baseline / short-window calibration (distinguishing constant offset bias from pulsatile SNR loss);
  5. Multi-channel / SNR-calibrated gating and melanin-invariant quality metrics (avoiding raw amplitude thresholds).

- **RQ4 — MirrXor Benchmark & Participant Data-Collection Protocol Checklist:**  
  What concrete, auditable engineering and recruitment checklist must MirrXor adopt for its upcoming fairness benchmark and prospective participant study (skin-tone measurement instruments such as spectrophotometer ITA° / MST / FST, stratified sample-size targets, lux & spectrum logging, camera-ISP capture settings, codec ladder, synchronized contact reference validity on dark skin, and release-blocking fairness scorecard)?

---

### 1.2 Preregistered Inclusion, Exclusion, and Verification Criteria

1. **Bilingual Coverage (English + Chinese):**
   - **English sources:** Peer-reviewed journals and conferences (IEEE TBME, IEEE JBHI, IEEE T-PAMI, CVPR/ICCV/ECCV/WACV, MICCAI, NeurIPS Datasets & Benchmarks, *Biomedical Optics Express*, *Nature* / *npj Digital Medicine*, *Scientific Reports*, *J. Biomedical Optics*, *Pattern Recognition*), plus clearly tagged arXiv preprints when they are canonical dataset/benchmark papers (e.g., MCD-rPPG, MMPD, VitalVideos).
   - **Chinese sources:** Peer-reviewed Chinese journals and theses/proceedings indexed in CNKI / Wanfang / Wanfang Med / PubMed / IEEE / Springer (e.g., 《光学学报》, 《中国激光》, 《生物医学工程学杂志》, 《自动化学报》, 《电子与信息学报》, 《光谱学与光谱分析》, 《红外与激光工程》, plus Chinese university teams publishing in English on VIPL-HR, MMPD, RhythmFormer, PhysFormer, camera ISP / melanin optical modeling).
2. **Mandatory Benchmarks & Thematic Domains to Audit:**
   - Core public rPPG datasets and their documented skin-tone distributions: **MMPD**, **VIPL-HR**, **PURE**, **UBFC-rPPG**, **MCD-rPPG**, plus dark-skin-inclusive datasets where verified (e.g., **BP4D+ / MMSE-HR**, **VitalVideos**, **SUMS / EquiPleth / Dark-skin clinical cohorts**, **UBFC-Phys**, **COHFACE**, **MR-NIRP**).
   - Dedicated skin-tone bias and dark-skin clinical validation studies in rPPG (and contact PPG melanin bias where directly relevant to reference-label integrity).
   - Chinese and international optical physics studies of epidermal melanin absorption ($400\text{–}950\text{ nm}$), camera ISP nonlinearities (gamma, AE/AGC, AWB, 8-bit quantization), and H.264/H.265 compression distortion of pulsatile chrominance.
3. **Live-Source Verification Rule:**
   - Every cited paper, DOI, URL, dataset count, and numerical metric **must** be verified live during the search phase. No memory-only citations, no guessed DOIs, no fabricated Chinese journal titles or metrics.
   - Where a Chinese journal full text is paywalled, rely only on verifiable abstracts/metadata/indexed excerpts and explicitly mark unverified fields as `[abstract-only / unverified full text]`.
4. **Methodological Quality / Exclusion Criteria:**
   - Exclude purely marketing whitepapers with no participant count, reference sensor, or error metric.
   - Clearly separate **within-subject / random-clip splits** (high leakage risk) from **subject-independent (leave-subject-out / cross-subject)** and **cross-dataset** evaluations. Only cross-subject or cross-dataset evidence counts toward validating a mitigation in RQ3.
   - Flag reference-sensor limitations (e.g., fingertip pulse oximeter SpO₂/PPG bias or low-perfusion failure vs. ECG R-peak reference).

---

### 1.3 Preregistered Fairness Evaluation Gates for MirrXor

MirrXor must evaluate fairness across **three ordered skin-tone strata** (mapped from objective Individual Typology Angle $\text{ITA}^\circ$ / spectrophotometer or calibrated Monk Skin Tone scale, with FST recorded only as secondary compatibility metadata):
- **Stratum L (Light):** MST 1–3 ($\approx$ FST I–II, $\text{ITA}^\circ > 41^\circ$)
- **Stratum M (Medium):** MST 4–6 ($\approx$ FST III–IV, $10^\circ < \text{ITA}^\circ \le 41^\circ$)
- **Stratum D (Dark):** MST 7–10 ($\approx$ FST V–VI, $\text{ITA}^\circ \le 10^\circ$)

A release candidate passes the **MirrXor Dual-Metric Fairness Gate** only if **both** accuracy and coverage/abstention parity hold simultaneously within each target operating regime (evaluated at participant level with equal weight per participant, then bootstrapped 95% CIs across whole participants):

| Gate ID | Metric | Tier 1: Controlled Indoor ($\ge 200$ lux, locked/stable light, $\le$ CRF 23) | Tier 2: Challenging Indoor ($50\text{–}100$ lux or CRF 28) | Rationale |
|---|---|---|---|---|
| **G1 — Worst-Group Accuracy** | $\max_{g \in \{L,M,D\}} \text{MAE}_g$ (accepted windows) | $\le 5.0\text{ BPM}$ | $\le 8.0\text{ BPM}$ | Aligns with standard consumer HR benchmark bounds (ANSI/AAMI EC13 $\pm 5\text{ BPM}$ ceiling for Tier 1) without letting light-skin averages hide dark-skin failure. |
| **G2 — Inter-Group MAE Gap** | $\Delta\text{MAE} = \text{MAE}_D - \text{MAE}_L$ (and $\max_g - \min_g$) | $\le 2.0\text{ BPM}$ | $\le 3.5\text{ BPM}$ | Bounds disparity in accepted error across skin tones. |
| **G3 — Worst-Group Coverage Floor** | $\min_{g \in \{L,M,D\}} C_g$ (accepted / reference-valid windows) | $\ge 80\%$ | $\ge 60\%$ | Prevents trivial "fairness by silence" where a detector rejects most dark-skin windows. |
| **G4 — Abstention-Rate Parity Gap** | $\Delta A = |A_D - A_L| = |C_L - C_D|$ (and $\max_g A_g - \min_g A_g$) | $\le 10\text{ percentage points}$ | $\le 15\text{ percentage points}$ | Directly detects selective-prediction silencing of darker skin tones. |
| **G5 — Joint Risk-Coverage (AURC) Ratio** | $\text{AURC}_D / \text{AURC}_L$ across operating thresholds | $\le 1.5\times$ | $\le 2.0\times$ | Ensures confidence/quality score ranks true errors comparably across skin tones, not just at one tuned cutoff. |
| **G6 — Uncalibrated Error-at-Fixed-Coverage** | $\text{MAE}_D - \text{MAE}_L$ when each group is evaluated at identical matched coverage $C = 80\%$ (Tier 1) or $60\%$ (Tier 2) | $\le 2.5\text{ BPM}$ | $\le 4.5\text{ BPM}$ | Decouples intrinsic signal-extraction disparity from threshold-calibration disparity. |

> [!NOTE]
> **Hard Fail Rule (No Trade-Off Laundering):** Passing G1+G2 while failing G3 or G4 is a **HARD FAIL ("Coverage Disparity Failure")**. Reporting only accepted-window MAE without per-stratum coverage $(C_L, C_M, C_D)$ and per-gate rejection breakdown is non-compliant with MirrXor's fairness protocol.

---

### 1.4 Preregistered Quantitative Predictions (Locked Prior to Search)

Before conducting any search, we register 10 falsifiable quantitative predictions based on skin-optics first principles and MirrXor's prior codebase findings. After searching, each will be explicitly scored as **Confirmed**, **Partially Confirmed**, **Refuted**, or **Insufficient Evidence**.

| ID | Domain | Preregistered Quantitative Prediction | Falsification Criterion |
|---|---|---|---|
| **P1** | **Optical Physics & SNR Loss** | Moving from light skin (FST I–II) to dark skin (FST V–VI) reduces green-channel ($\sim 530\text{ nm}$) AC/DC pulsatile SNR by at least **4–8 dB** (roughly $2\text{–}3\times$ lower pulsatile amplitude in RGB) due to steep epidermal melanin absorption in the 400–600 nm band. | Literature consistently shows $< 2\text{ dB}$ SNR reduction or no monotonic attenuation with melanin in RGB under matched lux. |
| **P2** | **Normal-Light MAE Gap (Classical POS/CHROM/ICA)** | Under normal indoor illumination ($\ge 200$ lux) with stationary subjects, classical RGB algorithms (POS, CHROM, ICA) exhibit a **$\ge 2.0\text{ to } 6.0\text{ BPM}$ higher MAE** on FST V–VI compared to FST I–II, with ICA degrading worse than POS/CHROM under slight motion or lighting drift. | Published multi-tone benchmarks report $< 1.0\text{ BPM}$ MAE gap between FST I–II and FST V–VI for POS/CHROM/ICA under normal light. |
| **P3** | **Low-Light Amplification ($< 100$ lux)** | Below **100 lux** (especially $< 50$ lux), skin-tone MAE disparity amplifies non-linearly: dark skin (FST V–VI) MAE increases by **$\ge 2\times$** relative to normal light (often exceeding **10–20 BPM**), because camera quantization noise and sensor read/shot noise overwhelm the melanin-attenuated AC pulse signal. | Low-light ($< 100$ lux) studies show linear or negligible amplification ($< 1.3\times$ MAE increase) on dark skin vs. normal light. |
| **P4** | **Deep Learning Generalization Gap** | Deep rPPG models trained predominantly on light/medium-skin datasets (e.g., PURE, UBFC-rPPG, VIPL-HR) show a **larger relative cross-dataset MAE jump** on FST V–VI than physics-based POS/CHROM — often **$> 5\text{–}10\text{ BPM}$** gap on unseen dark-skin cohorts — unless explicitly trained/balanced with dark-skin data or melanin-aware synthesis/augmentation. | Off-the-shelf deep rPPG models trained on PURE/UBFC/VIPL-HR match or beat POS/CHROM parity on unseen FST V–VI subjects with $< 2\text{ BPM}$ gap. |
| **P5** | **Dataset Skin-Tone Imbalance** | Across the five named public benchmarks (**PURE, UBFC-rPPG, VIPL-HR, MCD-rPPG, MMPD**), **FST V–VI representation is $< 10\%$ combined** in at least 4 of the 5 datasets (with PURE, UBFC-rPPG, VIPL-HR, and MCD-rPPG containing almost zero FST V–VI subjects, and MMPD providing broader FST III–VI coverage though still skewed toward III–IV). | Live-verified dataset metadata shows $\ge 15\%$ FST V–VI representation in more than two of these five benchmarks. |
| **P6** | **AE/AWB & ISP Distortion** | Active Auto-Exposure (AE), Auto-Gain Control (AGC), Auto-White-Balance (AWB), and 8-bit gamma encoding induce **disproportionately worse error on dark skin**, because AE raises ISO/sensor gain (amplifying shot/read noise and banding) and AWB channel-gain shifts violate POS/CHROM's constant-illumination-spectrum assumption. | Studies directly comparing locked exposure/WB vs. AE/AWB report zero or smaller error penalty on dark skin than on light skin. |
| **P7** | **H.264 Compression Disparity** | Lossy H.264 compression (CRF $\ge 23\text{–}28$ or low bitrate) degrades dark-skin rPPG **earlier and more severely** than light-skin rPPG (higher MAE jump at the same CRF/bitrate), because H.264 chroma subsampling (4:2:0) and macroblock quantization discard the smaller dark-skin AC pulsatile fluctuations first. | Controlled compression-by-skin-tone studies show equal or smaller degradation on dark skin than light skin at CRF 23–28. |
| **P8** | **Abstention Coverage Disparity** | Fixed raw-amplitude, fixed-SNR, and classical face-detection (e.g., Haar cascade) gates produce **$\ge 15\text{–}30$ percentage points higher abstention/rejection rates** on dark skin (especially under low light) than on light skin, masking underlying failure when metrics are reported only on accepted windows. | Evidence shows fixed SNR/amplitude/Haar gates reject FST V–VI and FST I–II within $\pm 5$ percentage points under low light. |
| **P9** | **Non-Gimmicky Mitigation Ranking** | Out-of-subject evidence will rank **hardware/ISP controls (adequate diffuse illumination + locked AE/AWB + low compression) + melanin-balanced training / physics-informed augmentation + adaptive skin ROI / modern landmark detection** as yielding reproducible dark-skin gains ($\ge 20\text{–}50\%$ MAE reduction), whereas **per-user constant/linear calibration alone cannot recover lost pulsatile SNR** (it only removes static bias and fails to track heart-rate changes $\Delta\text{HR}$). | Peer-reviewed cross-subject studies show simple post-hoc personal bias calibration recovers true $\Delta\text{HR}$ tracking under sub-noise-floor dark-skin low-light signals. |
| **P10** | **Glabrous / NIR & Multi-Band Tradeoff** | In standard RGB-only webcams, switching ROI alone (e.g., forehead vs. cheeks) gives modest gains ($< 25\%$ gap reduction), whereas **near-infrared (NIR, 800–940 nm) or green+red+NIR fusion** substantially narrows melanin disparity because melanin absorption drops steeply in NIR — though with lower absolute pulsatile modulation than green in light skin. | Standard RGB-only ROI tweaks eliminate $> 80\%$ of dark-skin low-light disparity, or NIR shows worse skin-tone disparity than blue/green RGB. |

---

*End of locked preregistration. Literature search and evidence synthesis will be appended below in subsequent commits.*
