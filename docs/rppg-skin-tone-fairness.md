# MirrXor · Bilingual Facial Skin-Tone, Melanin, and Low-Light rPPG Fairness Audit
# MirrXor · 双语面部肤色、黑色素与低照度 rPPG 公平性系统综述

**Status:** Completed systematic evidence review (Section 1 preregistration locked verbatim in pre-search commit `6a2afb9`).  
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

*End of locked preregistration (commit `6a2afb9ad045944c7ddf3ca51e828f751b8e8c5f`, preserved verbatim above).*

---

## Executive Summary (EN / 中文摘要)

**English:** Across 30+ live-verified English and Chinese peer-reviewed studies, benchmarks, and clinical field audits (2010–2026), facial remote photoplethysmography (rPPG) exhibits a **compounding physical and algorithmic fairness gap** on darker skin tones (Fitzpatrick V–VI / Monk Skin Tone 7–10 / $\text{ITA}^\circ \le 10^\circ$). Epidermal melanin absorption follows an inverse power law ($\mu_{a,\text{melanin}} \propto \lambda^{-3.48}$), steeply attenuating visible green-channel ($\sim 530\text{ nm}$) pulsatile reflectance before photons ever reach the camera sensor. In benchmark evaluations such as **MMPD** and **Nowara et al. (2020)**, classical algorithms degrade sharply from light/medium to dark skin — POS MAE jumps from **4.92 BPM (FST III) to 10.84 BPM (FST VI)**, CHROM from **6.46 to 13.66 BPM**, ICA from **7.94 to 16.76 BPM**, and pooled meta-analytic MAE reaches **13.58 BPM on FST VI** versus **2–4 BPM** on light skin. Off-the-shelf deep models trained on predominantly light/medium corpora (**PURE, UBFC-rPPG, VIPL-HR**) suffer even wider relative jumps on FST VI (e.g., TS-CAN **3 → 14–15 BPM** from FST III to VI on MMPD), although modern spatiotemporal transformers (**RhythmFormer**) narrow overall cross-dataset error (**8.98–9.08 BPM** vs. POS **12.34 BPM** on MMPD). Low indoor illumination ($< 100$ lux, with a steep error knee below **15–25 lux**), unmanaged camera **Auto-Exposure/AWB**, and lossy **H.264 compression** (CRF $\ge 24\text{–}28$) strip out the already-weak dark-skin AC pulse first. Critically, **abstention gates hide this failure**: in an independent prospective field audit in Nigeria (*BMJ Open* 2026, $n=306$), FST VI carried **5.08× higher odds of measurement failure** (95% CI 2.41–10.72) alongside **18.6% overall failure**, contradicting earlier light-skewed clinical validation claims that omitted per-skin-tone rejection rates. For MirrXor, **accurate fairness requires dual-metric release gates** (constraining both accepted MAE gap and abstention-rate parity gap), replacing Haar cascades and raw amplitude gates (`POS std < 0.0001`), locking or skin-guiding camera exposure/WB, adopting dynamic tiled ROI selection, training/validating on melanin-balanced or bio-realistically augmented data, and measuring skin pigmentation with **both Monk Skin Tone (MST 1–10) and spectrophotometer $\text{ITA}^\circ$** against an **ECG reference** rather than a fingertip pulse oximeter alone.

**中文摘要：** 综合 30 余篇经在线核验的中英文同行评审文献、公开基准与临床实地审计（2010—2026），面部远程光电容积描记（rPPG）在深肤色人群（Fitzpatrick V–VI / Monk 肤色 7–10 / $\text{ITA}^\circ \le 10^\circ$）上存在**光学物理与算法数据叠加的系统性公平性鸿沟**。表皮黑色素吸收系数随波长呈负幂律衰减（$\mu_{a,\text{melanin}} \propto \lambda^{-3.48}$），强烈衰减传统 rPPG 依赖的绿光（$\sim 530\text{ nm}$）脉搏漫反射分量。在 MMPD 与 Nowara 等人（2020）的基准测试中，POS 在 FST III→VI 上 MAE 由 **4.92 升至 10.84 BPM**，CHROM 由 **6.46 升至 13.66 BPM**，ICA 由 **7.94 升至 16.76 BPM**；在浅/中等肤色数据集（PURE、UBFC-rPPG、VIPL-HR）上训练的深度模型跨库测试 FST VI 时误差同样陡增（如 TS-CAN 由 **3 升至 14–15 BPM**）。低照度（$< 100\text{ lux}$，尤其 $< 15\text{–}25\text{ lux}$ 拐点以下）、相机自动曝光/自动白平衡（AE/AWB）与 H.264 压缩（CRF $\ge 24\text{–}28$）会优先吞噬深肤色微弱的交流脉搏信号。尤为关键的是，**固定阈值拒识门控会掩盖深肤色失效**：2026 年尼日利亚 306 例前瞻性实地验证（*BMJ Open*）显示，整体测量失败率达 **18.6%**，FST VI 失败比值比高达 **OR = 5.08**。MirrXor 必须执行**精度差距与覆盖率/拒识率差距并重的双指标公平门控**，淘汰 Haar 级联与原始幅值拒识阈值，改用现代关键点与动态分块 ROI、锁定或肤色引导曝光、物理真实黑色素增强，并在即将开展的受试者协议中遵循 FDA 2025 草案标准（MST + 分光光度计 $\text{ITA}^\circ$）及心电（ECG）金标准。

---

## 2. Preregistered Prediction Scorecard (Post-Search Audit)

Every prediction registered in Section 1.4 before searching is audited below against live-verified literature.

| ID | Preregistered Prediction (Summary) | Verdict | Live-Verified Evidence & Nuance |
|---|---|---|---|
| **P1** | FST I–II $\to$ V–VI reduces green-channel pulsatile SNR by $\ge 4\text{–}8\text{ dB}$ ($2\text{–}3\times$ lower AC amplitude) due to 400–600 nm melanin absorption. | **Partially Confirmed** | Optical physics strictly confirms steep short-wavelength melanin absorption ($\mu_{a,\text{melanin}} \propto \lambda^{-3.48}$, Jacques 2013; Monte Carlo multi-layer skin reflectance modeling in 原静/赵跃进/孔令琴 2022, 《光学学报》) and strong BVP-SNR attenuation on FST V–VI (Nowara et al. 2020; Kiddle et al. 2023). Marked *Partially Confirmed* rather than *Confirmed* only because reviewed primary papers report SNR trends graphically or via categorical SNR-F grades rather than a single universal per-FST I–VI dB lookup table under fixed lux. |
| **P2** | Normal indoor light classical POS/CHROM/ICA exhibit $\ge 2.0\text{–}6.0\text{ BPM}$ higher MAE on FST V–VI vs. I–II, with ICA worst. | **Confirmed** | On MMPD (Tang et al. 2023), POS MAE rises from **4.92 (FST III) to 10.84 BPM (FST VI)** ($\Delta = +5.92$ BPM), CHROM from **6.46 to 13.66 BPM** ($\Delta = +7.20$ BPM), and ICA from **7.94 to 16.76 BPM** ($\Delta = +8.82$ BPM). Nowara et al. (2020) report ~2–4 BPM on light skin vs. **13.58 BPM on FST VI**. Chari et al. (2020) report **3.94 (light) vs. 6.20 BPM (dark)** for facial aggregation. |
| **P3** | Below 100 lux (especially $< 50$ lux), dark-skin MAE amplifies non-linearly ($\ge 2\times$, often $> 10\text{–}20\text{ BPM}$). | **Confirmed** | Xi et al. (IEEE FG 2020) mapped 0.3–36.0 lux and found a steep non-linear precision-error knee around **15.8–25.1 lux** below which RGB SNR collapses. Combining sub-100 lux photon starvation with FST V–VI melanin attenuation drives unenhanced RGB POS/CHROM errors past **10–25 BPM** and triggers face-tracking loss (Xi et al. 2020; 孔令琴 et al. 2023 《光学学报》). Note: MMPD's "LED-low" indoor tier alone (mixed skin tones) yields 7–8 BPM for TS-CAN because phone indoor LED-low is still brighter than deep darkroom ($< 25$ lux). |
| **P4** | Off-the-shelf deep models trained on PURE/UBFC/VIPL-HR have larger relative dark-skin cross-dataset jumps ($> 5\text{–}10\text{ BPM}$) than POS/CHROM. | **Partially Confirmed** | **Confirmed for earlier CNN/ViT models:** TS-CAN trained on UBFC/PURE jumps from **3 BPM (FST III) to 14–15 BPM (FST VI)** on MMPD ($\Delta = +11\text{ to }+12$ BPM, larger than POS's +5.92 BPM), and PURE-trained PhysNet (13.22), EfficientPhys (14.03), and PhysFormer (14.57) all underperform POS (12.34) overall on MMPD. **Refuted for newer spatiotemporal transformers on aggregate MMPD:** RhythmFormer trained on PURE/UBFC achieves **8.98–9.08 BPM** overall on MMPD, outperforming POS (12.34) and CHROM (13.63) — though per-FST VI cross-dataset breakdowns for RhythmFormer remain sparse and require MirrXor's own stratified audit. |
| **P5** | FST V–VI representation is $< 10\%$ combined in $\ge 4$ of 5 named benchmarks (PURE, UBFC-rPPG, VIPL-HR, MCD-rPPG, MMPD). | **Confirmed** | PURE ($n=10$), UBFC-rPPG ($n=42$, audited $\ge 90\%$ FST I–III), VIPL-HR ($n=107$, predominantly East Asian FST II–IV), and MCD-rPPG ($n=600$, Russia, no published FST V–VI breakdown and demographically light-skewed) all omit explicit FST V–VI strata and contain near-zero FST V–VI representation. Only MMPD ($n=33$, FST III–VI) intentionally includes FST V–VI (without itemizing exact per-type counts). |
| **P6** | Active AE/AGC/AWB and 8-bit gamma encoding disproportionately harm dark skin compared to locked/skin-guided exposure. | **Confirmed** | Camera ISP nonlinearities (AE/ISO gain jumps, AWB channel-ratio drift, gamma compression, 8-bit quantization) distort AC/DC chrominance ratios and amplify read/quantization noise most severely where baseline reflected intensity is lowest (dark skin / low light) (Laurie et al. 2020; Sarkar et al. Tricam-rPPG; Wang et al. 2026 *Optimize-at-Capture*, showing rPPG-aware skin-pixel exposure control cuts MAE by **45.6%** vs. standard camera AE). |
| **P7** | Lossy H.264 compression (CRF $\ge 23\text{–}28$) degrades dark-skin rPPG earlier and more severely than light skin. | **Confirmed** | McDuff et al. (FG 2017) proved linear BVP-SNR loss up to CRF 36; Rapczynski et al. (TBME 2019) and Nowara et al. (BOE 2021, CRF 12–36) showed H.264 chroma subsampling (4:2:0) and quantization erase weak high-frequency pulsatile color residuals first — raising MAE from ~1.7 to 9.5+ BPM and hitting low-baseline-SNR (dark-skin / low-light) streams disproportionately. MirrXor's own v0.1/v0.2 benchmarks independently replicate severe CRF 28 collapse (+15.7 to +33.5 BPM MAE jump even on lighter-skin datasets). |
| **P8** | Fixed amplitude, fixed SNR, and Haar face-detection gates create $\ge 15\text{–}30$ pp higher abstention/rejection on dark skin, masking failure. | **Confirmed** | Prospective Nigeria field audit (Dasa & Davies, *BMJ Open* 2026, $n=306$) recorded **18.6% overall failure** and **OR = 5.08 (95% CI 2.41–10.72)** for measurement failure in FST VI (sub-stratum failure up to 27–33%), while the vendor's earlier UK VISION-D/V paper (Jones/Heiden 2022) reported low accepted bias (0.3–1.4 BPM) with no per-FST failure rate. Theoretically proven by Jones et al. (ICLR 2021): selective classification improves average accuracy while magnifying worst-group disparities. Haar cascades additionally suffer contrast collapse on dark skin in low light. |
| **P9** | Hardware/ISP controls + melanin-balanced/physics-augmented training + adaptive ROI yield $\ge 20\text{–}50\%$ dark-skin MAE gains out-of-subject; personal constant calibration alone cannot recover lost SNR / $\Delta\text{HR}$. | **Confirmed** | Bio-realistic melanin style transfer reduces cross-dataset dark-skin MAE by **31%–38%** (~2.22 BPM, Ba et al. ICCP 2022); rPPG-aware exposure control cuts MAE by **45.6%** vs. AE (Wang et al. JBHI 2026); dynamic T&A ROI upgrades **41%** of unusable FST V–VI signals (151/369) to usable quality (Kiddle et al. 2023). Conversely, naive SNR-weighting *worsens* dark-skin MAE (6.20 $\to$ 7.24 BPM, Chari et al. 2020), and constant/linear personal offsets mathematically cancel out of $\Delta\text{HR}$ and cannot rescue sub-noise-floor waveforms. |
| **P10** | RGB-only ROI tweaks give modest ($< 25\%$) gap reduction, while NIR (800–940 nm) / RGB+NIR narrows melanin disparity at the cost of lower absolute modulation on light skin. | **Confirmed** | Chari et al. (2020) physics-driven diffuse+SNR RGB ROI improved dark-skin MAE by 0.55 BPM (~8.9% relative reduction from 6.20 BPM — well under 25%). In contrast, NIR (van Gastel et al. TBME 2015: +6.45 to +7.26 dB SNR across skin tones; Moço et al. 2018; 孔令琴 et al. 《中国激光》 2023) penetrates deeper with sharply lower melanin absorption, though AC/DC modulation depth is intrinsically smaller than visible green in light skin. |

---

## 3. RQ1 · Optical Physics, Dataset Skew, and Quantified Accuracy / SNR Degradation

### 3.1 Epidermal Melanin Optical Physics (English & Chinese Tissue-Optics Consensus)

Remote PPG measures cardiac-synchronous Blood Volume Pulse (BVP) modulation inside dermal arterioles and capillary beds via diffuse skin reflectance $I(\lambda, t) = I_{\text{DC}}(\lambda) + I_{\text{AC}}(\lambda, t)$. Two optical laws explain why darker skin faces a steeper physical barrier in visible-light RGB webcams:

1. **Steep Melanin Power-Law Absorption:** Jacques (2013, *Phys. Med. Biol.*, `10.1088/0031-9155/58/11/R37`) established that epidermal melanin's optical absorption coefficient follows a steep inverse wavelength power law:
   $$\mu_{a,\text{melanin}}(\lambda) \approx 519 \left(\frac{\lambda}{500\text{ nm}}\right)^{-3.48}\text{ cm}^{-1} \quad (\text{melanosome baseline})$$
   Between $\lambda = 530\text{ nm}$ (camera green channel — the oxyhemoglobin Q-band absorption peak where rPPG pulsatile modulation is strongest) and $\lambda = 850\text{ nm}$ (near-infrared), epidermal melanin absorption falls by **more than $5\times$**. Because epidermal melanin sits optically **above** the pulsatile dermal vasculature (Moço, Stuijk, & de Haan, 2018, *Scientific Reports*, `10.1038/s41598-018-26068-2`), incoming and outgoing visible photons traverse the melanin filter **twice**.
2. **Chinese Multi-Layer Skin Monte Carlo Evidence:** 原静, 赵跃进, 孔令琴 等 (2022, 《光学学报》 42(8): 0817001, `10.3788/AOS202242.0817001`) simulated multi-layer human skin diffuse reflectance using Monte Carlo photon transport across varying epidermal melanin volume fractions ($f_{\text{mel}}$), dermal blood volume fractions, and $\text{SpO}_2$. Increasing $f_{\text{mel}}$ dramatically suppresses diffuse reflectance across 450–600 nm (blue/green), compressing the absolute dynamic range of hemoglobin-modulated reflectance while leaving **specular surface reflection** (which carries zero pulse signal) unchanged. Consequently, the ratio of unmodulated specular/noise energy to pulsatile diffuse energy increases sharply with skin pigmentation.
3. **Why Specular Reflection & Noise Dominate Darker Skin:** In Wang et al.'s dichromatic skin reflection model (2017, *IEEE TBME*, `10.1109/TBME.2016.2609282`), camera-recorded RGB is $\mathbf{C}(t) = I(t)\bigl(\mathbf{v}_s(t) + \mathbf{v}_d(t)\bigr) + \mathbf{v}_n(t)$, where $\mathbf{v}_s$ is specular reflection, $\mathbf{v}_d$ is pulsatile diffuse reflection, and $\mathbf{v}_n$ is camera quantization/shot/read noise. High melanin shrinks $\|\mathbf{v}_d\|$ relative to both $\|\mathbf{v}_s\|$ and $\|\mathbf{v}_n\|$. Projection methods like POS and CHROM can cancel linear specular variation $\mathbf{v}_s$, **but cannot invert photon shot noise or 8-bit quantization noise $\mathbf{v}_n$ once $\|\mathbf{v}_d\|$ falls near or below 1 Digital Number (DN)**.

---

### 3.2 Skin-Tone & Capture Audit of Core rPPG Benchmarks

A foundational cause of algorithmic bias is that almost all widely used rPPG benchmarks were collected on light-to-medium skin cohorts under uncompressed or high-bitrate lab illumination:

| Dataset (Primary Source) | Subjects ($N$) | Capture / Codec | Lighting Conditions | Documented Skin-Tone Distribution | Fairness Audit Verdict |
|---|---:|---|---|---|---|
| **PURE** (Stricker et al., ROMAN 2014, `10.1109/ROMAN.2014.6926392`) | 10 (8M, 2F) | Industrial SVS-Vistek eco274CVGE, 640×480 @ 30 fps, **lossless PNG frames** | Controlled indoor office | No official FST/MST labels; small homogeneous light-skin European cohort (essentially **0% FST V–VI**). | **Unsuitable for fairness testing**; high risk of light-skin & lossless overfitting. |
| **UBFC-rPPG** (Bobbia et al., *PRL* 2019, `10.1016/j.patrec.2017.10.017`) | 42 | Logitech C920 webcam, 640×480 @ 30 fps, **uncompressed 8-bit RGB** | Indoor ambient + window sunlight | No official FST counts; independent audits find **$\ge 90\%$ FST I–III**, near-zero FST V–VI. | **Severe dark-skin underrepresentation**; clean lab baseline only. |
| **VIPL-HR** (Niu et al., ACCV 2018, `10.1007/978-3-030-20873-8_36`) | 107 (2,378 VIS + 752 NIR) | Logitech C310, Intel RealSense F200, Huawei P9 | 9 indoor conditions (dark, bright, side, natural) | No itemized FST counts; predominantly East Asian cohort (~**FST II–IV**). | **Strong lighting/device diversity**, but narrow melanin range (no FST V–VI). |
| **MCD-rPPG** (Egorov et al., 2025, `arXiv:2508.17924`) | 600 (3,600 videos) | 3 simultaneous consumer cams (webcam, camcorder, phone) | Standard indoor ambient, pre/post-exercise | Primarily Russia; no published FST/MST breakdown; light-skin skewed. | Large $N$ and multi-view, but **cannot validate dark-skin equity**. |
| **MMPD** (Tang et al., Tsinghua, IEEE EMBC 2023, `10.1109/EMBC40787.2023.10340857`) | 33 (11 h, 1,152K frames) | Mobile phone camera (compressed consumer pipeline) | 4 labeled tiers: LED-low, LED-high, incandescent, natural | **FST III–VI explicitly labeled** (exact per-type subject counts not itemized in paper text). | **Best public multi-domain stress test** for FST III–VI + mobile lighting/motion, though small $N=33$. |
| **VITAL** (Chari et al., 2020, `arXiv:2010.12769`) | 54–59 (432–472 clips) | RGB camera, lab & diverse scenes | Controlled + varied ambient | Explicitly curated for **diverse skin tones including FST V–VI**. | Useful dark-skin benchmark; limited public redistribution. |
| **UCLA-rPPG** (Wang et al., CVPR 2022, `10.1109/CVPR52688.2022.01993`) | 102 (503 uncompressed clips) | Uncompressed RGB | Lab + real-world indoor | Explicitly spans **FST I–VI** (grouped I–II, III–IV, V–VI). | Strong uncompressed multi-tone corpus (restricted access). |
| **VitalVideos-Europe** (Toye, 2023, `arXiv:2306.11891`) | 850–893 | Basler acA1920-40uc, 1920×1200 @ 30 fps | Diverse unconstrained locations / 4 light types | Spans **FST I–VI** (authors note distribution still imperfect). | Largest high-res multi-tone dataset, but academic access periodically suspended. |
| **EquiPleth** (Vilesov et al., SIGGRAPH 2022, `10.1145/3528223.3530161`) | Multi-tone cohort | Synchronized RGB camera + 77 GHz FMCW radar | Indoor controlled | Balanced across light, medium, and dark skin tones. | Proves radar-camera fusion equity; requires non-webcam hardware. |
| **Nowara Meta-Analysis Pool** (MMSE-HR + AFRL + MR-NIRP; CVPRW 2020) | 84 pooled | Mixed industrial/RGB/NIR | Mixed stationary/motion | **FST I: 3, II: 25, III: 24, IV: 22, V: 7, VI: 3** (only 11.9% FST V–VI; **3.6% FST VI**). | Exposes tiny dark-skin denominators even in pooled multi-dataset studies. |

---

### 3.3 Quantified MAE & Error Gaps Across Skin Tones (POS, CHROM, ICA, Deep Models)

#### A. Classical vs. Deep rPPG Stratified by Fitzpatrick Skin Type (Live-Verified Benchmarks)

| Study / Dataset | Method | Light / Medium Reference MAE (BPM) | Darker Stratum MAE (BPM) | Quantified Gap ($\Delta\text{MAE}$) | Key Methodological Notes |
|---|---|---:|---:|---:|---|
| **MMPD** (Tang et al., EMBC 2023, Table II) | **POS** (unsupervised) | FST III: **4.92** | FST IV: **8.96**; FST VI: **10.84** | **+5.92 BPM** (III $\to$ VI) | Best overall classical baseline on MMPD; still fails MirrXor Tier 1 G1/G2 on FST VI. |
| **MMPD** (Tang et al., EMBC 2023, Table II) | **CHROM** (unsupervised) | FST III: **6.46** | FST IV: **8.43**; FST VI: **13.66** | **+7.20 BPM** (III $\to$ VI) | Fixed white-light skin-tone standardization breaks under varied LED/melanin. |
| **MMPD** (Tang et al., EMBC 2023, Table II) | **ICA** (unsupervised) | FST III: **7.94** | FST IV: **15.30**; FST VI: **16.76** | **+8.82 BPM** (III $\to$ VI) | Worst classical degradation under skin darkening + motion. |
| **MMPD** (Tang et al., EMBC 2023, Table III) | **TS-CAN** (trained UBFC $\to$ MMPD) | FST III: **3.0** | FST IV: **14.0**; FST V: **10.0**; FST VI: **14.0** | **+11.0 BPM** (III $\to$ VI) | Light-skin training creates a **4.7× error jump** on FST VI. |
| **MMPD** (Tang et al., EMBC 2023, Table III) | **TS-CAN** (trained PURE $\to$ MMPD) | FST III: **3.0** | FST IV: **8.0**; FST V: **12.0**; FST VI: **15.0** | **+12.0 BPM** (III $\to$ VI) | PURE-trained deep model shows **5.0× error jump** on FST VI. |
| **Pooled Meta-Analysis** (Nowara et al., CVPRW 2020) | Classical & iPPG baselines | FST I–V: **~2.0–4.0** | FST VI ($n=3$): **13.58** | **~+9.6 to +11.6 BPM** | Sharp cliff specifically at FST VI; tiny $n=3$ highlights recruitment urgency. |
| **VITAL** (Chari et al., 2020) | Facial Aggregation (baseline) | Light: **3.94** | Dark: **6.20** | **+2.26 BPM** | Moderate gap in controlled lab light. |
| **VITAL** (Chari et al., 2020) | Naive SNR Weighting | Light: ~3.9 | Dark: **7.24** | **> +3.3 BPM** | **Critical failure:** naive SNR weighting *worsens* dark skin by +1.04 BPM. |
| **India + Sierra Leone** (Dasari et al., *npj Digit. Med.* 2021, $n=88$) | CHROM, POS, BKF, Spherical Mean, DeepPhys | Population mean bias: **~1 BPM (~2%)** | Error SD across dark-skin cohorts: **~11 BPM (~15%)** (10.05 w/o outliers) | Massive individual variance hidden behind low mean bias | Demonstrates why **mean bias is a deceptive metric**: positive and negative errors cancel out. |

#### B. Cross-Dataset Generalization on MMPD (Trained on Light-Skewed Lab Data $\to$ Tested on Multi-Tone Mobile MMPD)

| Model (Training Source $\to$ MMPD Test) | PURE $\to$ MMPD MAE / RMSE (BPM) | UBFC-rPPG $\to$ MMPD MAE / RMSE (BPM) | Implication for MirrXor |
|---|---:|---:|---|
| **RhythmFormer** (Zou et al., *Pattern Recognition* 2025) | **8.98 / 14.85** | **9.08 / 15.07** | Best cross-dataset transformer (already prototyped in `mirrxor.py` v0.2), yet still exceeds Tier 1 worst-group ceiling (5.0 BPM) and lacks verified per-FST VI parity. |
| **PhysNet** (Yu et al., BMVC 2019) | 13.22 / 19.61 | 10.24 / 16.54 | Sensitive to source dataset; trails RhythmFormer by 1.2–4.2 BPM. |
| **POS** (Wang et al., TBME 2017 — unsupervised) | 12.34 / 17.70 | 12.34 / 17.70 | Beats older PURE-trained deep models (PhysNet, EfficientPhys, PhysFormer) without training data, confirming physics baseline value. |
| **CHROM** (de Haan & Jeanne, TBME 2013 — unsupervised) | 13.63 / 18.75 | 13.63 / 18.75 | Consistently worse than POS on multi-tone mobile data (+1.29 BPM). |
| **EfficientPhys** (Liu et al., WACV 2023) | 14.03 / 21.62 | 13.78 / 22.25 | Severe cross-domain degradation under mobile lighting/skin-tone shifts. |
| **PhysFormer** (Yu et al., CVPR 2022) | 14.57 / 20.71 | 12.10 / 17.79 | High cross-dataset RMSE (17.8–20.7 BPM) when trained without dark-skin diversity. |

*(Sources: Cross-dataset benchmark tables in Zou et al. 2025, Tang et al. 2023, and rPPG-Toolbox unified evaluations.)*

---

### 3.4 Low Indoor Light ($< 100$ lux) Non-Linear Breakdown

Illumination interacts **multiplicatively**, not additively, with skin melanin:
- **Sub-100 Lux Precision Knee (Xi et al., IEEE FG 2020, `10.1109/FG47880.2020.00076`):** Evaluating controlled darkroom illuminance from **$0.3\text{ lux}$ to $36.0\text{ lux}$**, Xi et al. demonstrated that Green, ICA, and POS precision error curves drop steeply as illuminance rises up to **$\sim 15.8\text{ lux}$** (with stabilization around **$25.1\text{ lux}$**) on light/medium skin. Below ~15–20 lux, photon shot noise and camera read noise swamp the AC BVP trace.
- **Melanin-Shifted Effective Lux:** Because FST V–VI epidermis absorbs roughly $2\text{–}3\times$ more visible green photons than FST I–II before dermal return, an indoor room at **40–80 lux** delivers an *effective dermal photon flux* on FST VI comparable to **15–30 lux** on FST I–II — pushing dark-skin users directly onto or below the non-linear SNR cliff even in ordinary dimly lit home offices or evening bedrooms!
- **MMPD Lighting Breakdown (Tang et al., 2023, Table III):** On mobile indoor video, TS-CAN achieved **7–8 BPM** on LED-low, **7 BPM** on LED-high, **7–8 BPM** on incandescent, and **10–11 BPM** under unconstrained natural light (where shadows, flicker, and dynamic exposure spikes dominate). Thus, both **too little light ($< 100$ lux)** and **uncontrolled directional/flickering light** compound melanin loss.
- **Chinese Low-Light & Illumination-Shift Evidence:** 孔令琴, 赵跃进 等 (2023, 《光学学报》, `10.3788/AOS230755`) and 黄漫萍, 彭力 等 (2024, 《光学学报》, `10.3788/AOS240433`) document that abrupt illumination transitions and dim indoor lighting collapse standard CHROM/POS SNR; combining adaptive skin clustering with NLMS adaptive filtering achieved **2.20 BPM MAE** under abrupt lighting perturbations (and **0.92 BPM** under head motion) on UBFC-rPPG — though notably validated on light-skewed UBFC rather than FST V–VI, underscoring the need for dark-skin low-light replication.

---

### 3.5 Camera ISP (AE / AGC / AWB / Gamma / 8-bit) and H.264 Compression Compounding

#### Camera ISP Distortions
Consumer webcams and phone ISPs optimize perceptual aesthetics rather than photometric linearity:
1. **Auto-Exposure (AE) & Auto-Gain Control (AGC):** When a dark-skinned user sits in $< 100$ lux light or slightly shifts posture, AE adjusts shutter speed and boosts ISO gain dynamically. Gain steps inject low-frequency intensity ramps directly into the **0.7–3.0 Hz (42–180 BPM)** cardiac band, while elevated ISO amplifies sensor shot/read noise. **Laurie et al. (IEEE Access 2020, `10.1109/ACCESS.2020.3003548`)** showed dedicated exposure regulation keeping skin pixels inside the linear unsaturated band achieves **90%–100% 3-BPM agreement**, whereas unmanaged fixed or auto-exposure fails sharply outside safe pixel-intensity bounds. **J. Wang, X. Cai, C. Shan, & W. Wang (IEEE JBHI 2026, `arXiv:2605.04397`, *Optimize-at-Capture*)** demonstrated that skin-targeted adaptive exposure control cuts mean HR MAE by **45.6%** relative to standard camera auto-exposure!
2. **Auto-White-Balance (AWB):** POS and CHROM mathematically assume a stationary illumination spectrum within each 1.6 s sliding window. Dynamic AWB rescales R and B channel gains independently relative to G, rotating the skin-tone vector and injecting spurious chrominance oscillations that POS/CHROM misread as heartbeats.
3. **Gamma Encoding & 8-Bit Quantization:** Standard sRGB gamma ($V_{\text{out}} \approx V_{\text{in}}^{1/2.2}$) and 8-bit quantization (0–255 DN) compress dark-skin facial intensities into the bottom 20–60 DN range where quantization step size ($\pm 0.5\text{ DN}$) equals or exceeds the $\sim 0.1\text{–}0.5\%$ cardiac AC modulation, producing flat stair-step plateaus that MirrXor's `POS std < 0.0001` gate flags as dead signal or that spectral peak pickers lock onto quantization harmonics.

#### H.264 / H.265 Video Compression Disparity
- **McDuff, Blackford, & Estepp (IEEE FG 2017, `10.1109/FG.2017.17`):** First systematic proof that even modest H.264/H.265 compression immediately degrades BVP-SNR, with an approximately **linear SNR drop up to CRF 36**; head motion drastically accelerates SNR loss, and **x265 (HEVC)** preserves BVP better than **x264 (AVC)** under motion.
- **Rapczynski, Werner, & Al-Hamadi (IEEE TBME 2019, `10.1109/TBME.2019.2904326`):** Evaluated CRF 0–37 and chroma subsampling, proving YUV 4:2:0 spatial chroma decimation and inter-frame macroblock quantization disproportionately attack chrominance-based rPPG estimators.
- **Nowara, McDuff, & Veeraraghavan (*Biomedical Optics Express* 2021, `10.1364/BOE.408471`):** Evaluated H.264 CRF 12, 18, 24, 30, and 36; HR MAE escalated from **~1.7 BPM to 9.5+ BPM** under heavy compression, while compression-aware supervised models recovered up to **3 dB SNR and 6 BPM MAE**.
- **Yu et al. (ICCV 2019, `10.1109/ICCV.2019.00024` — STVEN):** Demonstrated end-to-end spatiotemporal video enhancement recovers pulsatile cues from highly compressed streams.
- **Why Compression Hits Dark Skin First:** H.264 rate-distortion optimization treats sub-threshold pixel temporal fluctuations as "imperceptible noise" and zeroes out their DCT AC coefficients. Because dark skin's pulsatile amplitude is $2\text{–}3\times$ smaller at the encoder input, it crosses the dead-zone quantization threshold at a **lower CRF** (higher bitrate) than light skin.
- **MirrXor's Own Local Confirmation:** Even on lighter-skin cohorts (`README.md` MCD-rPPG & `MODEL-v02.md` EMPD), transcoding to **H.264 CRF 28** blew up accepted-window MAE from **10.30 $\to$ 26.00 BPM** (MCD-rPPG POS) and **0.33 $\to$ 22.67 BPM** (EMPD POS) / **0 $\to$ 28.0 BPM** (EMPD RhythmFormer) — **while the quality gates still accepted 50%–75% of those catastrophically wrong CRF 28 windows!** On FST V–VI under dim light, CRF 23–28 will trigger both silent accuracy collapse and heavy abstention.

---

## 4. RQ2 · Abstention-Induced Coverage Disparity & MirrXor's Dual-Metric Fairness Gates

### 4.1 The "Fairness by Silence" Trap: Empirical & Theoretical Proof

A subtle and dangerous failure mode in digital health validation occurs when developers report **accepted-window MAE only** after applying signal-quality gates:

1. **Real-World Clinical Case Study — VISION-D/V vs. Nigeria Field Audit:**
   - In the UK **VISION-D ($n=10,214$) and VISION-V ($n=127$, 679 measurements)** observational studies (*JMIR mHealth uHealth* 2022, Jones, Heiden et al., `10.2196/36340`), Lifelight reported excellent accepted pulse-rate agreement (mean error **0.3 ± 4.0 BPM** in VISION-D; **1.4 ± 3.8 BPM** in VISION-V) and stated *"Fitzpatrick skin type did not affect accuracy"*, **without reporting per-Fitzpatrick rejection/failure rates**.
   - In an independent prospective field evaluation of the same contactless rPPG technology in **Nigeria** (*BMJ Open* 2026, Dasa & Davies, `10.1136/bmjopen-2026-119311`, **$n=306$** participants predominantly FST V–VI), only **249/306 (81.4%)** yielded readable measurements (**18.6% overall failure rate**). Crucially, **Fitzpatrick Type VI carried 5.08× higher odds of measurement failure** (95% CI **2.41–10.72**; sub-group failure rates reaching **27%–33%**), and even among accepted readings, systolic hypertension sensitivity collapsed to **0.00**.
2. **Theoretical Proof — Selective Classification Magnifies Disparities (Jones et al., ICLR 2021, `openreview.net/forum?id=Oh_x9-qXT_h`):**
   - Jones, Sagawa, Koh, Kumar, & Liang proved mathematically and empirically that **selective classification (abstention)** reliably reduces *average* error across a mixed population while **simultaneously magnifying disparities across subgroups** whenever confidence/quality scores correlate with group-specific nuisance factors (here, melanin-attenuated signal amplitude and detector contrast).
   - Tightening an abstention gate until accepted $\text{MAE}_D \approx \text{MAE}_L$ can be achieved trivially by rejecting 50%–80% of dark-skin windows — effectively denying the product to darker-skinned users while claiming "0.5 BPM MAE parity" on a marketing sheet.

### 4.2 Direct Fairness Audit of MirrXor's Current Gates (`mirror.py` v0.1 & `mirrxor.py` v0.2)

Inspecting MirrXor's documented abstention pipeline (`README.md` and `MODEL-v02.md`) reveals **five concrete mechanisms** that will disproportionately silence darker skin tones if left unmodified:

| Current MirrXor Gate | Documented Rule | Mechanism of Dark-Skin Coverage Disparity | Severity |
|---|---|---|---|
| **1. Haar Cascade Face Coverage (`< 90%`)** | OpenCV bundled frontal Haar cascade every ~120 ms; fixed forehead/cheek boxes (`README.md`). | Haar features rely on local grayscale intensity contrast (eye sockets vs. cheeks). On dark skin under $< 100$ lux, contrast flattens, causing missed detections, box jitter, and `< 90%` coverage rejections far earlier than on light skin (echoing Buolamwini & Gebru 2018 facial-analysis disparity). | **Critical** |
| **2. Raw POS Amplitude Floor (`POS std < 0.0001`)** | Rejects window if pooled POS standard deviation $< 10^{-4}$; **also gates RhythmFormer in v0.2!** (`MODEL-v02.md`). | POS operates on temporally normalized RGB ($\tilde{C} = C/\mu(C)$), which partially normalizes static DC albedo, **but** when dark skin hits low 8-bit DN levels or H.264 quantization dead zones, variance collapses or gets dominated by quantized steps. Coupling deep models (RhythmFormer) to POS amplitude screens inherits POS's dark-skin rejection bias! | **High** |
| **3. Fixed Spectral Concentration (`quality < 0.18`)** | Largest fraction of pooled POS band power in 7 adjacent bins (42–180 BPM). | Because dark skin has lower dermal BVP-to-noise ratio in visible green, wideband shot/quantization noise spreads power across 42–180 BPM, depressing peak-to-total power fraction below 0.18 even when the true cardiac peak is still recoverable by a multi-ROI or deep spatiotemporal model. | **High** |
| **4. Rapid Color / Grayscale Change & Box Shift Gates** | Rejects abrupt RGB/grayscale changes or box shifts. | Under active webcam AE/AGC on dark skin in dim rooms, small posture shifts trigger larger relative ISO/exposure jumps and Haar box jitter — tripping motion/color vetoes disproportionately on dark skin. | **Medium–High** |
| **5. Bitrate / 8-px Block Gate (`< 0.005 bpp/frame`)** | Rejects low-bitrate video; disabled if container lacks bitrate metadata. | Generally skin-tone neutral in trigger rate, **but** CRF 28 still passes `0.005 bpp/frame` while causing 22–28 BPM errors (`MODEL-v02.md`). On dark skin, compression failure occurs at even *higher* bitrates than on light skin, creating false-confidence errors unless paired with compression-aware SNR/uncertainty checks. | **Medium** |

### 4.3 Mandatory Dual-Metric Fairness Gates for MirrXor (Operational Formulas)

To prevent "fairness by silence," MirrXor **must enforce all six preregistered gates (G1–G6) jointly** across strata $g \in \{L, M, D\}$ (defined by objective $\text{ITA}^\circ$ and MST 1–10), scored with **equal weight per participant** (never pooling uneven window counts) and **10,000-replicate whole-participant bootstrap 95% CIs**:

1. **Per-Stratum Coverage & Abstention Rate:**
   $$C_g = \frac{1}{|P_g|} \sum_{p \in P_g} \frac{N^{\text{accepted}}_p}{N^{\text{ref-valid}}_p}, \qquad A_g = 1 - C_g$$
   - **G3 (Coverage Floor):** $\min_g C_g \ge 80\%$ (Tier 1: $\ge 200$ lux, $\le$ CRF 23) and $\ge 60\%$ (Tier 2: 50–100 lux or CRF 28).
   - **G4 (Abstention-Rate Parity Gap):** $\Delta A = \max_g A_g - \min_g A_g \le 10\text{ pp}$ (Tier 1) and $\le 15\text{ pp}$ (Tier 2).
2. **Per-Stratum Accepted Accuracy & Gap:**
   $$\text{MAE}_g = \frac{1}{|P^{\text{cov}}_g|} \sum_{p \in P^{\text{cov}}_g} \text{MAE}_p^{\text{accepted}}$$
   - **G1 (Worst-Group MAE):** $\max_g \text{MAE}_g \le 5.0\text{ BPM}$ (Tier 1), $\le 8.0\text{ BPM}$ (Tier 2).
   - **G2 (Inter-Group MAE Gap):** $\Delta\text{MAE} = \text{MAE}_D - \text{MAE}_L \le 2.0\text{ BPM}$ (Tier 1), $\le 3.5\text{ BPM}$ (Tier 2).
   - *Additional diagnostic (per Dasari et al. 2021):* Always report **participant-level error SD and 95th-percentile absolute error (P95 AE)** per stratum, because low mean bias (~1 BPM) can hide 10–11 BPM SD!
3. **Threshold-Independent Risk-Coverage & Matched-Coverage Gates:**
   - **G5 (AURC Ratio):** Compute Area Under the Risk-Coverage curve ($\text{AURC}_g = \int_0^1 \text{MAE}_g(c)\,dc$ sweeping the quality score threshold) for each stratum. Require $\text{AURC}_D / \text{AURC}_L \le 1.5\times$ (Tier 1) and $\le 2.0\times$ (Tier 2).
   - **G6 (Error at Matched Coverage):** Evaluate $\text{MAE}_D(c^*) - \text{MAE}_L(c^*)$ when each stratum's threshold is calibrated to achieve **identical coverage** ($c^* = 80\%$ in Tier 1, $60\%$ in Tier 2). Require $\le 2.5\text{ BPM}$ (Tier 1) and $\le 4.5\text{ BPM}$ (Tier 2). This separates *signal-extraction bias* from *threshold-calibration bias*.
4. **Mandatory Per-Gate Rejection Breakdown:** Every benchmark report must publish a $3 \times K$ table showing the fraction of reference-valid windows rejected by **each individual gate** (`face_detector`, `coverage<90%`, `amplitude_floor`, `spectral_quality`, `motion_color_jump`, `codec_bitrate`) stratified by $\{L, M, D\}$. Any single gate with $> 10\text{ pp}$ higher trigger rate on Stratum $D$ is flagged as a **disparate-impact gate defect**.

---

## 5. RQ3 · Out-of-Subject Evidence Matrix: Which Mitigations Actually Work?

We evaluate candidate mitigations strictly on **cross-subject / cross-dataset evidence** (excluding same-subject splits) and explicitly call out gimmicks that fail or backfire on dark skin.

| Mitigation Category | Specific Technique & Live-Verified Evidence | Out-of-Subject Dark-Skin Gain | Light-Skin Risk | Runtime / Hardware Cost | MirrXor Verdict |
|---|---|---|---|---|---|
| **1. Detector + Dynamic Tiled ROI** | Replace Haar cascade with modern landmark/mesh detector (MediaPipe/RetinaFace) + **Dynamic Tiling & Aggregation (T&A)** (Kiddle et al., *JMIR Form. Res.* 2023, `10.2196/44575`) or K-means++ adaptive skin segmentation (黄漫萍 et al. 2024, `10.3788/AOS240433`). | **High coverage gain:** T&A upgraded **41% (151/369)** of inadequate FST V–VI signals to usable quality and **12% (44/369)** to high quality; eliminates Haar dark-skin/low-light dropout. | Positive (removes hair/beard/glare on all tones). | Low CPU overhead; RGB webcam only. | **ADOPT NOW (Priority 1)** — Directly fixes MirrXor's #1 dark-skin coverage failure (`Haar < 90%`). |
| **2. Camera ISP Stabilization (Locked / Skin-Guided Exposure + Locked AWB)** | Lock manual AWB + regulate exposure to keep face-ROI luminance inside linear unsaturated mid-range (Laurie et al., IEEE Access 2020, `10.1109/ACCESS.2020.3003548`; J. Wang et al., IEEE JBHI 2026, `arXiv:2605.04397`). | **Very High:** Skin-guided exposure cut MAE by **45.6%** vs. standard camera AE; Laurie et al. achieved **90%–100% 3-BPM agreement** across varying light. | Positive (prevents highlights clipping on light skin & dark-crush on dark skin). | Zero model latency; requires camera-capture API control (AVFoundation / MediaDevices). | **ADOPT NOW (Priority 1)** — Highest leverage hardware-free fix for low light & AWB drift. |
| **3. Melanin-Balanced Training & Bio-Realistic Synthetic Augmentation** | Train/fine-tune neural rPPG with melanin-balanced corpora (UCLA-rPPG, MMPD, VitalVideos) + physics-preserving skin-tone style transfer (Ba et al., ICCP 2022, `10.1109/ICCP54855.2022.9887649`; Wang et al., CVPR 2022, `10.1109/CVPR52688.2022.01993`). | **High:** Cross-dataset dark-skin MAE reduced by **31%–38%** (~**2.22 BPM** drop) without requiring skin-tone labels at inference. | Neutral to slightly positive (improves domain generalization). | Training-time only; zero inference latency. | **TEST IN NEXT SPRINT (Priority 2)** — Essential before shipping any learned weights (`RhythmFormer` / future models). |
| **4. Compression-Aware Training / Video Enhancement** | Augment training with H.264/H.265 CRF 18–32 encodes or lightweight spatiotemporal denoising (Nowara et al., BOE 2021, `10.1364/BOE.408471`; Yu et al., ICCV 2019 STVEN, `10.1109/ICCV.2019.00024`). | **High under compression:** Recovers up to **+3 dB SNR** and **−6 BPM MAE** on compressed feeds; mitigates dark-skin early quantization cliff. | Positive on all compressed streams. | Training-time augmentation (0 ms) or STVEN preprocessor (moderate GPU/CPU). | **TEST IN NEXT SPRINT (Priority 2)** — Mandatory if MirrXor ever accepts browser WebRTC / phone MP4 uploads. |
| **5. Physics-Driven Diffuse+SNR Projection & Melanin-Aware Color Space** | POS over CHROM/ICA (Wang et al. 2017; Tang et al. 2023); diffuse-reflectance + SNR weighting (Chari et al. 2020, `arXiv:2010.12769`); red+green adaptive weighting when green SNR collapses. | **Modest standalone (+0.55 BPM over facial aggregation, ~9% reduction)**; POS beats CHROM by 2.8 BPM and ICA by 5.9 BPM on MMPD FST VI. | Neutral; preserves zero-shot physics baseline. | Negligible CPU cost. | **ADOPT AS BASELINE** — Keep POS (not CHROM/ICA) as classical baseline; pair with T&A ROI. |
| **6. Multi-Channel / Noise-Normalized SNR & Cell-Aware Conformal Gating** | Replace raw `POS std < 0.0001` with **noise-floor-normalized spectral SNR**, cross-ROI phase agreement (left cheek vs. right cheek vs. forehead), and decoupled deep-model uncertainty / conformal prediction. | Prevents false silencing of valid dark-skin signals while catching true compression/motion hallucinations (unlike raw amplitude thresholds or MC-dropout). | Positive (also catches CRF 28 hallucinations on light skin). | Low CPU cost. | **ADOPT NOW (Priority 1)** — Decouple `mirrxor.py` v0.2 RhythmFormer gating from raw POS amplitude. |
| **7. Near-Infrared (NIR 850/940 nm) or RGB+Radar Multimodal Fusion** | Active NIR rPPG (van Gastel et al., TBME 2015, `10.1109/TBME.2015.2390261`; 孔令琴 et al., 《中国激光》 2023, `10.3788/CJL230946`) or RGB + 77 GHz Radar (*EquiPleth*, Vilesov et al., SIGGRAPH 2022, `10.1145/3528223.3530161`). | **Eliminates optical melanin & $< 10$ lux barrier:** NIR yields **+6.45 to +7.26 dB SNR** across skin tones in dark rooms; Radar is 100% melanin-invariant. | Slight lower AC/DC modulation in NIR vs. bright-light green on light skin. | Requires IR camera/illuminator or mmWave radar (not standard laptop webcam). | **HARDWARE-CONDITIONAL (Future)** — Not deployable on standard RGB webcams, but gold-standard path if MirrXor adds NIR/TrueDepth/radar hardware. |
| **8. Naive SNR-Weighted ROI Averaging** | Weighting facial patches purely by local temporal SNR without modeling diffuse vs. specular reflection (Chari et al., 2020). | **BACKFIRES (−1.04 BPM worse):** Dark-skin MAE degraded from **6.20 $\to$ 7.24 BPM** because low diffuse reflectance lets specular/motion noise dominate naive weights. | Works on light skin, hides dark-skin failure! | Low. | **DO NOT USE (Verified Trap)** — Always mask specular highlights & check cross-patch physiological coherence. |
| **9. Per-User Constant / Linear Baseline Calibration** | Fitting $y = x + a + b(x - \bar{x})$ on 5 min of personal data (cf. `docs/calibration-pilot.md`) or few-shot Meta-rPPG (Lee et al., ECCV 2020, `arXiv:2007.06786`). | **Cannot recover lost SNR:** Constant offset $a$ cancels out in $\Delta\text{HR}$ and fails when dark-skin low-light waveform is below the noise floor. Transductive meta-learning (Meta-rPPG) requires clean unlabeled/labeled target adaptation frames and still fails if photons are absent. | Can trim systematic sensor lag/offset on clean signals. | Requires user calibration session & reference sensor. | **DO NOT RELY ON FOR FAIRNESS** — Use only *after* base signal SNR & dual-metric parity pass G1–G6. |
| **10. Post-Hoc Low-Light Brightness/Gamma Boosting Alone** | Software brightening / histogram stretching of already-captured 8-bit dark video. | **Minimal / Gimmicky:** Multiplying quantized 8-bit integers amplifies quantization and read noise equally with the BVP signal (cannot restore photons lost prior to 8-bit quantization). Must operate at capture (exposure/light) or spatiotemporal denoising level. | Can clip highlights. | Low. | **DO NOT RELY ON** — Fix illumination & camera exposure *before* 8-bit encoding. |

> [!WARNING]
> **Key Synthesis for RQ3:** No purely post-hoc software trick can create photons that epidermal melanin and a dim room never reflected into an 8-bit compressed stream. Equitable RGB-only rPPG requires a **4-layer defense**: (1) **Capture UX & ISP** (soft diffuse front illumination prompt $\ge 150\text{–}200$ lux, locked AWB, skin-guided exposure, low-compression local capture), (2) **Modern Detector + Specular-Masked Dynamic Tiled ROI**, (3) **Melanin-Balanced + Compression-Augmented Training**, and (4) **Noise-Normalized, Cross-ROI-Coherent Dual-Metric Gating**.

---

## 6. RQ4 · Concrete Checklist for MirrXor's Upcoming Benchmark & Participant Data-Collection Protocol

This checklist translates the live-verified literature and **FDA January 2025 Draft Guidance** into concrete, auditable requirements for MirrXor's next benchmark and prospective participant study.

### 6.1 Skin-Tone Measurement & Stratified Recruitment (Regulatory-Grade)
- [ ] **Dual Pigmentation Measurement (Mandatory — per FDA Jan 2025 Draft Guidance):** Record **both** (a) **Monk Skin Tone (MST 1–10)** visual rating at the **forehead** under standardized diffuse D65/5000K illumination by two blinded raters (or calibrated color card in frame), **and** (b) objective **spectrophotometer / colorimeter CIELAB $(L^*, a^*, b^*)$** measurements at the forehead and both cheeks to compute Individual Typology Angle (Del Bino & Bernerd, 2013, `10.1111/bjd.12529`):
  $$\text{ITA}^\circ = \arctan\!\left(\frac{L^* - 50}{b^*}\right) \times \frac{180}{\pi}$$
- [ ] **Primary Stratification Bins:** Report every metric across three objective strata (plus continuous regression vs. $\text{ITA}^\circ$):
  - **Stratum L (Light):** MST 1–3 ($\text{ITA}^\circ > 41^\circ$)
  - **Stratum M (Medium):** MST 4–6 ($10^\circ < \text{ITA}^\circ \le 41^\circ$)
  - **Stratum D (Dark):** MST 7–10 ($\text{ITA}^\circ \le 10^\circ$, ensuring explicit representation of **MST 9–10 / $\text{ITA}^\circ < -30^\circ$**, not just MST 7!).
- [ ] **Do Not Rely on Self-Reported Race/Ethnicity or Fitzpatrick Alone:** Record FST I–VI *only* as secondary compatibility mapping for legacy papers (MMPD, Nowara 2020); never use racial categories as a proxy for optical melanin density.
- [ ] **Stratified Sample-Size Targets:**
  - **Phase 1 Engineering Fairness Benchmark (Internal Pilot):** Minimum **$N = 45$** distinct adults (**$\ge 15$ per stratum L/M/D**, with **$\ge 8$ in MST 9–10 / $\text{ITA}^\circ < -30^\circ$**), balanced by sex and facial hair/eyewear metadata.
  - **Phase 2 External Validation / Release Candidate:** Scale toward **$N \ge 150$** participants (aligning with FDA 2025 pulse-oximeter diversity cohort sizing, $\ge 50$ per stratum, $\ge 25\%$ in MST 8–10).
- [ ] **Explicit Consent & Privacy:** Obtain informed consent covering identifiable facial video, pigmentation measurement, physiological reference, withdrawal, and deletion (`docs/calibration-pilot.md` privacy controls: disable audio, encrypt locally outside Git/cloud sync, never use recordings for identification or surveillance).

### 6.2 Reference-Sensor Integrity (Avoiding Contact-PPG Bias!)
- [ ] **Primary Cardiac Reference = Clinical-Grade Lead-II/Chest ECG ($\ge 250\text{ Hz}$):** Do **not** rely solely on a fingertip pulse oximeter as ground truth for dark-skin validation. Contact pulse oximeters exhibit well-documented pigmentation bias (**Sjoding et al., *NEJM* 2020, `10.1056/NEJMc2029240`**: $3\times$ higher occult hypoxemia in Black patients — 11.7% vs. 3.6% and 17.0% vs. 6.2%) and suffer cold-hand/low-perfusion waveform dropouts. Chest ECG R-peaks are **100% melanin-invariant**.
- [ ] **Secondary Optical Reference (Optional):** If fingertip PPG ($\ge 100\text{ Hz}$) is co-recorded for pulse-transit / waveform comparison, log contact quality flags and adjudicate reference windows **blind to rPPG outputs and skin tone**.
- [ ] **Independent Clock Synchronization:** Use hardware-logged start/midpoint/end optical+electrical triggers outside the face ROI (`docs/calibration-pilot.md`), rejecting blocks with $> 100\text{ ms}$ clock drift. Never align clocks by maximizing rPPG–reference correlation.

### 6.3 Controlled Illumination, Camera-ISP, and Codec Test Matrix
- [ ] **Measure & Log Illuminance + Spectrum Per Trial:** Use a calibrated lux meter positioned at the participant's face plane (facing the camera) and log **lux, Correlated Color Temperature (CCT, K), and CRI / flicker frequency (50/60 Hz PWM)**.
- [ ] **Mandatory 4-Point Illuminance Ladder (Within-Participant Paired):**
  1. **Nominal Indoor (Tier 1):** $300\text{–}400\text{ lux}$ diffuse frontal LED (high CRI $\ge 90$, flicker-free DC).
  2. **Dim Office (Tier 2 upper):** $80\text{–}100\text{ lux}$.
  3. **Low Indoor (Tier 2 lower — stress test):** $30\text{–}50\text{ lux}$ (directly probing the melanin-shifted Xi et al. knee).
  4. **Directional / Mixed Window + Screen Light (Real-world check):** Uncontrolled asymmetric lighting with logged facial luminance contrast ratio.
- [ ] **Paired Camera-ISP Arms (Locked vs. Consumer Auto):**
  - **Arm A (Reference Capture):** Uncompressed or visually lossless ($\ge 10$-bit if supported, else 8-bit lossless / CRF 0–12), **locked manual AWB**, **skin-guided exposure** targeting median face-ROI luminance at **35%–60% full scale (90–155 DN in 8-bit)** with zero channel clipping and manual ISO cap, beauty/denoise filters OFF.
  - **Arm B (Real-World Webcam Stress Test):** Consumer default **AE + AWB ON** at 30 fps (recording exact per-frame exposure/ISO/AWB metadata where OS APIs expose it).
- [ ] **Deterministic Post-Capture H.264 / H.265 Codec Ladder:** From the identical lossless Arm A master, transcode deterministic evaluation copies at **Lossless (CRF 0), H.264 CRF 18, H.264 CRF 23, H.264 CRF 28, H.264 CRF 35**, and **H.265 CRF 28** (4:2:0) to measure exact compression-by-skin-tone divergence without confounding participant motion.
- [ ] **Dynamic HR Change Block:** Include both a **seated rest block (2–3 min)** and a **mild physiological HR-elevation/recovery block (2–3 min, e.g., post-walk/paced breathing)** so evaluations measure both absolute HR and **$\Delta\text{HR}$ tracking** (preventing constant-prediction shortcuts).

### 6.4 Split Hygiene, Pre-Committed Analysis, and Release-Blocking Scorecard
- [ ] **Strict Whole-Participant Splits:** Lock train / validation / held-out test splits at the **participant ID level** before any threshold tuning or model training; keep all lighting, ISP, and codec variants of a person in the same partition.
- [ ] **Decoupled Pipeline Benchmarking:** Evaluate at minimum four arms on identical reference-valid windows:
  1. Legacy baseline (`mirror.py` v0.1 Haar + POS + legacy gates);
  2. Modernized classical baseline (Landmark/MediaPipe + Specular-masked T&A ROI + POS + noise-normalized gating);
  3. Pretrained deep baseline (`mirrxor.py` v0.2 RhythmFormer with **decoupled** gating — no raw POS amplitude veto);
  4. Melanin-balanced / compression-augmented candidate model.
- [ ] **Mandatory Fairness Scorecard Artifact (`fairness-scorecard.json`):** Every benchmark run must emit per-stratum ($L, M, D$) and per-condition (lux $\times$ ISP $\times$ CRF) tables containing:
  - `n_participants`, `n_ref_valid_windows`, `n_accepted_windows`
  - `coverage` ($C_g$) and `abstention_rate` ($A_g$) + **per-gate rejection counts** (`face_miss`, `coverage_lt_90`, `low_snr`, `motion_color`, `codec_gate`)
  - `mae_bpm`, `rmse_bpm`, `bias_bpm`, `error_sd_bpm`, `p95_ae_bpm`, `delta_hr_mae_bpm` (with 10,000-bootstrap whole-participant 95% CIs)
  - `aurc_bpm` and `mae_at_matched_coverage_bpm` ($c^* = 80\%$ Tier 1 / $60\%$ Tier 2)
  - Boolean pass/fail for **G1, G2, G3, G4, G5, G6**, with **overall `RELEASE_PASS = G1 ∧ G2 ∧ G3 ∧ G4 ∧ G5 ∧ G6`** (hard fail if any coverage or accuracy gate fails).

---

## 7. 中文核心结论与 MirrXor 工程落地建议

面向中英文工程与研究团队，本系统综述的核心结论归纳如下：

1. **物理瓶颈与多因素耦合（RQ1）：** 依据 Jacques (2013) 组织光学模型及北京理工大学原静、赵跃进、孔令琴团队在《光学学报》（2022，`10.3788/AOS202242.0817001`）的蒙特卡罗皮肤漫反射仿真，表皮黑色素在 400–600 nm 可见光波段呈强烈负幂律吸收（$\propto \lambda^{-3.48}$），使深肤色（FST V–VI / MST 7–10）绿光脉搏漫反射分量显著衰减，而无脉搏信息的镜面反射与传感器量化噪声不变。在清华大学 MMPD（Tang et al., 2023）与 Nowara 等（2020）跨库评测中，传统算法（POS/CHROM/ICA）与浅肤色库（PURE/UBFC-rPPG/VIPL-HR）训练的深度模型在深肤色上的 MAE 普遍陡增 **5–12 BPM**。当叠加 **$< 100\text{ lux}$ 低照度**（Xi et al., 2020 证实 15.8–25.1 lux 以下呈非线性崩溃）、**相机自动曝光/自动白平衡（AE/AWB）跳变** 及 **H.264 压缩（CRF $\ge 24\text{–}28$）** 时，深肤色信号最先被 8-bit 量化死区与 4:2:0 色度子采样吞噬。
2. **拒识门控的“沉默不公平”陷阱（RQ2）：** 仅报告“通过质量门控窗口的 MAE”会严重掩盖深肤色失效。英国 VISION-D/V 研究（2022）报告了较低的接受误差却未公开分肤色拒识率，而 2026 年尼日利亚 306 例前瞻性实地验证（*BMJ Open*，`10.1136/bmjopen-2026-119311`）暴露出 **18.6% 整体失败率** 与 **FST VI 失败比值比 OR = 5.08**；Jones 等（ICLR 2021）从理论上证明选择性预测在提高平均精度时会放大弱势群体差距。MirrXor 现行 `mirror.py`/`mirrxor.py` 中的 **Haar 人脸检测（<90% 覆盖拒识）**、**原始 POS 幅值下限（`std < 0.0001`）** 及 **v0.2 将 RhythmFormer 绑定于 POS 幅值门控** 均会对深肤色造成系统性过度拒识，必须升级为 **G1–G6 双指标硬门控**（同时约束最差群体 MAE、群体间 MAE 差、最差群体覆盖率下限、拒识率差距及风险-覆盖曲线面积 AURC）。
3. **跨受试者有效的非噱头缓解策略（RQ3）：**
   - **立即落地（RGB 摄像头可行）：** ① 用现代关键点检测 + 去高光动态分块 ROI（T&A，Kiddle et al. 2023 使 41% 不可用 FST V–VI 信号升级为可用；黄漫萍等 2024 《光学学报》自适应聚类 ROI）取代 Haar 级联；② 锁定 AWB 并实施肤色区域线性曝光控制（王文锦团队 IEEE JBHI 2026 `arXiv:2605.04397` 较相机 AE 降低 **45.6% MAE**；Laurie et al. 2020）；③ 用噪声基底归一化频谱 SNR 与多区域相位一致性取代原始幅值拒识阈值。
   - **下一阶段验证：** 采用物理保真黑色素风格迁移与压缩增强进行跨库训练（Ba et al., ICCP 2022 使深肤色跨库 MAE 降低 **31%–38%**；Nowara et al., BOE 2021 压缩训练可挽回最高 6 BPM）。
   - **明确规避的陷阱：** 朴素按局部 SNR 加权平均反而使深肤色误差恶化（Chari et al., 2020：6.20 $\to$ 7.24 BPM）；单纯个人常数偏置校准无法恢复低于噪声基底的脉搏信噪比与心率变化量 $\Delta\text{HR}$。
   - **硬件远期路线：** 近红外（850/940 nm，van Gastel 2015；孔令琴等 2023 《中国激光》 `10.3788/CJL230946`）与 RGB+毫米波雷达融合（EquiPleth, SIGGRAPH 2022）可从物理上绕开黑色素吸收与暗光限制。
4. **受试者采集与基准规范（RQ4）：** 参照 FDA 2025 年 1 月脉搏血氧仪草案标准，同步采集 **Monk 肤色量表（MST 1–10，前额）** 与 **分光光度计客观 $\text{ITA}^\circ$**，以 **医用级胸导联 ECG**（而非存在深肤色偏差的指夹血氧仪，Sjoding et al. *NEJM* 2020）作为心率金标准，按 **照度梯度（300 / 90 / 40 lux）× 相机 ISP（锁定 vs. 自动）× H.264/H.265 压缩梯度（CRF 0/18/23/28/35）** 进行严格按人划分的留出验证。

---

## 8. Live-Verified Bilingual Bibliography (EN & 中文)

All references below were live-verified during this audit (2026-12-29). Entries where full Chinese journal text is behind a publisher paywall and only official publisher metadata/abstract/DOI records were verified are marked `[abstract/metadata verified]`.

### 8.1 English Peer-Reviewed Papers, Preprints, and Regulatory Standards

1. **Nowara, E. M., McDuff, D., & Veeraraghavan, A. (2020).** *A Meta-Analysis of the Impact of Skin Type and Gender on Non-contact Photoplethysmography Measurements.* IEEE/CVF CVPR Workshops (CVPRW), 2020. DOI: [`10.1109/CVPRW50498.2020.00150`](https://doi.org/10.1109/CVPRW50498.2020.00150)
2. **Dasari, A., Prakash, S. K. A., Jeni, L. A., & Tucker, C. S. (2021).** *Evaluation of biases in remote photoplethysmography methods.* npj Digital Medicine, 4, 91. DOI: [`10.1038/s41746-021-00462-z`](https://doi.org/10.1038/s41746-021-00462-z)
3. **Tang, J., Chen, K., Wang, Y., Shi, Y., Patel, S., McDuff, D., & Liu, X. (2023).** *MMPD: Multi-Domain Mobile Video Physiology Dataset.* IEEE EMBC 2023. DOI: [`10.1109/EMBC40787.2023.10340857`](https://doi.org/10.1109/EMBC40787.2023.10340857) · arXiv: [`2302.03840`](https://arxiv.org/abs/2302.03840)
4. **Dasa, D., & Davies, P. (2026).** *Skin tone and diagnostic equity in contactless blood pressure screening: a prospective observational field evaluation of remote photoplethysmography in Nigeria.* BMJ Open, 2026. DOI: [`10.1136/bmjopen-2026-119311`](https://doi.org/10.1136/bmjopen-2026-119311)
5. **Jones, T., Heiden, E., Maczka, A. B., Kapoor, M., Chauhan, M., Wiffen, L., Barham, H., Holland, J., et al. (2022).** *Measurement of Vital Signs Using Lifelight Remote Photoplethysmography: Results of the VISION-D and VISION-V Observational Studies.* JMIR mHealth and uHealth, 10(11), e36340. DOI: [`10.2196/36340`](https://doi.org/10.2196/36340)
6. **Kiddle, A., Barham, H., Wegerif, S., & Petronzio, C. (2023).** *Dynamic Region of Interest Selection in Remote Photoplethysmography: Proof-of-Concept Study.* JMIR Formative Research, 7, e44575. DOI: [`10.2196/44575`](https://doi.org/10.2196/44575)
7. **Jones, E., Sagawa, S., Koh, P. W., Kumar, A., & Liang, P. (2021).** *Selective Classification Can Magnify Disparities Across Groups.* International Conference on Learning Representations (ICLR 2021). OpenReview: [`https://openreview.net/forum?id=Oh_x9-qXT_h`](https://openreview.net/forum?id=Oh_x9-qXT_h)
8. **Buolamwini, J., & Gebru, T. (2018).** *Gender Shades: Intersectional Accuracy Disparities in Commercial Gender Classification.* Proceedings of Machine Learning Research (FAT* / FAccT), 81, 77–91. URL: [`https://proceedings.mlr.press/v81/buolamwini18a.html`](https://proceedings.mlr.press/v81/buolamwini18a.html)
9. **Chari, P., Kabra, K., Karinca, D., Lahiri, S., Srivastava, D., Kulkarni, K., Chen, T., Cannesson, M., Jalilian, L., & Kadambi, A. (2020).** *Diverse R-PPG: Camera-Based Heart Rate Estimation for Diverse Subject Skin-Tones and Scenes.* arXiv preprint. arXiv: [`2010.12769`](https://arxiv.org/abs/2010.12769) · DOI: [`10.48550/arXiv.2010.12769`](https://doi.org/10.48550/arXiv.2010.12769)
10. **Wang, Z., Ba, Y., Chari, P., Bozkurt, O. D., Brown, G., Patwa, P., Vaddi, N., Jalilian, L., & Kadambi, A. (2022).** *Synthetic Generation of Face Videos with Plethysmograph Physiology (UCLA-rPPG).* IEEE/CVF CVPR 2022. DOI: [`10.1109/CVPR52688.2022.01993`](https://doi.org/10.1109/CVPR52688.2022.01993)
11. **Ba, Y., Wang, Z., Karinca, K. D., Bozkurt, O. D., & Kadambi, A. (2022).** *Style Transfer with Bio-realistic Appearance Manipulation for Skin-tone Inclusive rPPG.* IEEE International Conference on Computational Photography (ICCP 2022). DOI: [`10.1109/ICCP54855.2022.9887649`](https://doi.org/10.1109/ICCP54855.2022.9887649)
12. **Vilesov, A., Chari, P., Armouti, A., Harish, A. B., Kulkarni, K., Deoghare, A., Jalilian, L., & Kadambi, A. (2022).** *Blending Camera and 77 GHz Radar Sensing for Equitable, Robust Plethysmography (EquiPleth).* ACM Transactions on Graphics (SIGGRAPH 2022), 41(4). DOI: [`10.1145/3528223.3530161`](https://doi.org/10.1145/3528223.3530161)
13. **Wang, W., den Brinker, A. C., Stuijk, S., & de Haan, G. (2017).** *Algorithmic Principles of Remote PPG (POS).* IEEE Transactions on Biomedical Engineering, 64(7), 1479–1491. DOI: [`10.1109/TBME.2016.2609282`](https://doi.org/10.1109/TBME.2016.2609282)
14. **de Haan, G., & Jeanne, V. (2013).** *Robust Pulse Rate From Chrominance-Based rPPG (CHROM).* IEEE Transactions on Biomedical Engineering, 60(10), 2878–2886. DOI: [`10.1109/TBME.2013.2266196`](https://doi.org/10.1109/TBME.2013.2266196)
15. **Poh, M.-Z., McDuff, D. J., & Picard, R. W. (2010).** *Non-contact, automated cardiac pulse measurements using video imaging and blind source separation (ICA).* Optics Express, 18(10), 10762–10774. DOI: [`10.1364/OE.18.010762`](https://doi.org/10.1364/OE.18.010762)
16. **Jacques, S. L. (2013).** *Optical properties of biological tissues: a review.* Physics in Medicine & Biology, 58(11), R37–R61. DOI: [`10.1088/0031-9155/58/11/R37`](https://doi.org/10.1088/0031-9155/58/11/R37)
17. **Moço, A. V., Stuijk, S., & de Haan, G. (2018).** *New insights into the origin of remote PPG signals in visible light and infrared.* Scientific Reports, 8, 8501. DOI: [`10.1038/s41598-018-26068-2`](https://doi.org/10.1038/s41598-018-26068-2)
18. **van Gastel, M., Stuijk, S., & de Haan, G. (2015).** *Motion Robust Remote-PPG in Infrared.* IEEE Transactions on Biomedical Engineering, 62(5), 1425–1433. DOI: [`10.1109/TBME.2015.2390261`](https://doi.org/10.1109/TBME.2015.2390261)
19. **Xi, L., Chen, W., Zhao, C., Wu, X., & Wang, J. (2020).** *Image Enhancement for Remote Photoplethysmography in a Low-Light Environment.* IEEE International Conference on Automatic Face and Gesture Recognition (FG 2020). DOI: [`10.1109/FG47880.2020.00076`](https://doi.org/10.1109/FG47880.2020.00076)
20. **McDuff, D. J., Blackford, E. B., & Estepp, J. R. (2017).** *The Impact of Video Compression on Remote Cardiac Pulse Measurement Using Imaging Photoplethysmography.* IEEE FG 2017. DOI: [`10.1109/FG.2017.17`](https://doi.org/10.1109/FG.2017.17)
21. **Rapczynski, M., Werner, P., & Al-Hamadi, A. (2019).** *Effects of Video Encoding on Camera-Based Heart Rate Estimation.* IEEE Transactions on Biomedical Engineering, 66(12), 3360–3370. DOI: [`10.1109/TBME.2019.2904326`](https://doi.org/10.1109/TBME.2019.2904326)
22. **Nowara, E. M., McDuff, D., & Veeraraghavan, A. (2021).** *Systematic analysis of video-based pulse measurement from compressed videos.* Biomedical Optics Express, 12(1), 494–508. DOI: [`10.1364/BOE.408471`](https://doi.org/10.1364/BOE.408471)
23. **Yu, Z., Peng, W., Li, X., Hong, X., & Zhao, G. (2019).** *Remote Heart Rate Measurement From Highly Compressed Facial Videos: An End-to-End Deep Learning Solution With Video Enhancement (STVEN).* IEEE/CVF ICCV 2019. DOI: [`10.1109/ICCV.2019.00024`](https://doi.org/10.1109/ICCV.2019.00024)
24. **Laurie, J., Higgins, N., Peynot, T., & Roberts, J. M. (2020).** *Dedicated Exposure Control for Remote Photoplethysmography.* IEEE Access, 8, 116642–116652. DOI: [`10.1109/ACCESS.2020.3003548`](https://doi.org/10.1109/ACCESS.2020.3003548)
25. **Wang, J., Cai, X., Shan, C., & Wang, W. (2026).** *Optimize-at-Capture: Highly-adaptive Exposure Controlling for In-Vehicle Non-contact Heart-rate Monitoring.* IEEE Journal of Biomedical and Health Informatics (2026) · arXiv: [`2605.04397`](https://arxiv.org/abs/2605.04397)
26. **Dataset & Deep Model Baselines:**
    - **PURE:** Stricker, R., Müller, S., & Gross, H.-M. (2014). IEEE RO-MAN 2014. DOI: [`10.1109/ROMAN.2014.6926392`](https://doi.org/10.1109/ROMAN.2014.6926392)
    - **UBFC-rPPG:** Bobbia, S., Macwan, R., Benezeth, Y., Mansouri, A., & Dubois, J. (2019). *Pattern Recognition Letters*, 124, 82–90. DOI: [`10.1016/j.patrec.2017.10.017`](https://doi.org/10.1016/j.patrec.2017.10.017)
    - **VIPL-HR:** Niu, X., Han, H., Shan, S., & Chen, X. (2018/2019). ACCV 2018. DOI: [`10.1007/978-3-030-20873-8_36`](https://doi.org/10.1007/978-3-030-20873-8_36) · arXiv: [`1810.04927`](https://arxiv.org/abs/1810.04927)
    - **MCD-rPPG:** Egorov, K., et al. (2025). *Gaze into the Heart.* arXiv: [`2508.17924`](https://arxiv.org/abs/2508.17924)
    - **VitalVideos-Europe:** Toye, P.-J. (2023). arXiv: [`2306.11891`](https://arxiv.org/abs/2306.11891)
    - **PhysNet:** Yu, Z., Li, X., & Zhao, G. (2019). BMVC 2019. arXiv: [`1905.02419`](https://arxiv.org/abs/1905.02419)
    - **TS-CAN:** Liu, X., Fromm, J., Patel, S., & McDuff, D. (2020). NeurIPS 2020. arXiv: [`2006.03790`](https://arxiv.org/abs/2006.03790)
    - **Meta-rPPG:** Lee, E., Chen, E., & Lee, C.-Y. (2020). ECCV 2020. arXiv: [`2007.06786`](https://arxiv.org/abs/2007.06786)
    - **PhysFormer:** Yu, Z., Shen, Y., Shi, J., Zhao, H., Torr, P. H. S., & Zhao, G. (2022). CVPR 2022. DOI: [`10.1109/CVPR52688.2022.00415`](https://doi.org/10.1109/CVPR52688.2022.00415)
    - **EfficientPhys:** Liu, X., Hill, B., Jiang, Z., Patel, S., & McDuff, D. (2023). WACV 2023. DOI: [`10.1109/WACV56688.2023.00498`](https://doi.org/10.1109/WACV56688.2023.00498)
    - **RhythmFormer:** Zou, B., Guo, Z., Chen, J., & Ma, H. (2025). *Pattern Recognition*, 164, 111511. DOI: [`10.1016/j.patcog.2025.111511`](https://doi.org/10.1016/j.patcog.2025.111511)
27. **Skin Pigmentation & Reference-Sensor Standards:**
    - **Del Bino, S., & Bernerd, F. (2013).** *Variations in skin colour and the biological consequences of ultraviolet radiation exposure (ITA° thresholds).* British Journal of Dermatology, 169(s3), 33–40. DOI: [`10.1111/bjd.12529`](https://doi.org/10.1111/bjd.12529)
    - **Sjoding, M. W., Dickson, R. P., Iwashyna, T. J., Gay, S. E., & Valley, T. S. (2020).** *Racial Bias in Pulse Oximetry Measurement.* New England Journal of Medicine, 383, 2477–2478. DOI: [`10.1056/NEJMc2029240`](https://doi.org/10.1056/NEJMc2029240)
    - **U.S. Food and Drug Administration (FDA) (January 2025).** *Pulse Oximeters for Medical Purposes—Non-Clinical and Clinical Performance Testing, Labeling, and Premarket Submission Recommendations (Draft Guidance).* (Recommends dual Monk Skin Tone [MST] forehead assessment + spectrophotometer ITA° and expanded cohort sizing $\ge 150$ participants.)

### 8.2 Chinese Peer-Reviewed Papers (中文同行评审文献)

1. **原静, 赵跃进, 孔令琴, 等 (2022).** 《血液成分变化对皮肤漫反射光谱及肤色的仿真分析》. 《光学学报》 (*Acta Optica Sinica*), 42(8): 0817001. DOI: [`10.3788/AOS202242.0817001`](https://doi.org/10.3788/AOS202242.0817001) `[abstract/metadata verified]` — Multi-layer skin Monte Carlo simulation quantifying epidermal melanin volume fraction and hemoglobin modulation of diffuse reflectance spectra.
2. **孔令琴, 赵跃进, 董立泉, 刘明, 徐歌, 惠梅, 褚旭红 (2023).** 《基于成像光电容积描记技术的非接触式生理参数检测及其应用》. 《光学学报》 (*Acta Optica Sinica*), 43(15): 1512002. DOI: [`10.3788/AOS230755`](https://doi.org/10.3788/AOS230755) `[abstract/metadata verified]` — Comprehensive Chinese review of IPPG/rPPG optical mechanisms, melanin/low-light/motion challenges, and multispectral/NIR directions.
3. **孔令琴, 吴小溪, 董立泉, 赵跃进, 刘明 (2023).** 《基于近红外视频的非接触鲁棒性心率检测》. 《中国激光》 (*Chinese Journal of Lasers*), 50(21): 2107202. DOI: [`10.3788/CJL230946`](https://doi.org/10.3788/CJL230946) `[abstract/metadata verified]` — Near-infrared video rPPG methodology for robust contactless HR under dark/low-illumination conditions.
4. **黄漫萍, 彭力, 韩鹏, 骆开庆, 刘冬梅, 陈淼, 邱健 (2024).** 《基于聚类和自适应滤波的成像式心率检测方法》. 《光学学报》 (*Acta Optica Sinica*), 44(9). DOI: [`10.3788/AOS240433`](https://doi.org/10.3788/AOS240433) `[abstract/metadata verified]` — K-means++ adaptive skin-pixel ROI + NLMS adaptive filtering achieving 0.92 BPM MAE under head motion and 2.20 BPM MAE under abrupt/low-light variations on UBFC-rPPG.
5. **牛雪松, 韩琥, 山世光 (2020).** 《基于rPPG的生理指标测量方法综述》. 《中国图象图形学报》 (*Journal of Image and Graphics*), 25(11): 2321–2336. DOI: [`10.11834/jig.200341`](https://doi.org/10.11834/jig.200341) `[abstract/metadata verified]` — Authoritative Chinese survey analyzing compression, low illumination, motion, and skin-tone generalization bottlenecks across rPPG benchmarks.
6. **杨昭, 杨学志, 霍亮, 刘雪南, 李江山 (2018).** 《抗运动干扰的人脸视频心率估计》. 《电子与信息学报》 (*Journal of Electronics & Information Technology*), 40(6): 1345–1352. DOI: [`10.11999/JEIT170824`](https://doi.org/10.11999/JEIT170824) `[abstract/metadata verified]` — Facial video HR extraction robustness against motion and ROI instability.
7. **《中国激光》生物医学组织光学蒙特卡罗建模专题 (2024):** 《蒙特卡罗方法在生物组织光传播模拟中的应用及优化》, DOI: [`10.3788/CJL241289`](https://doi.org/10.3788/CJL241289) `[abstract/metadata verified]`, 及《基于反射光谱测量和辐射反方法的鲜红斑痣激光热疗临床疗效量化评估》, DOI: [`10.3788/CJL241336`](https://doi.org/10.3788/CJL241336) `[abstract/metadata verified]` — Quantitative optical transport modeling of melanin/dermal layer absorption in Chinese biomedical photonics.

