# Bilingual Evidence Review · Few-Shot Personal & Within-Subject rPPG Calibration

> **Status:** COMPLETED — Live-source-verified bilingual evidence synthesis appended to the preregistered protocol locked in commit `ede8807` (checked 2026-12-29 Pacific time). No production code modified; `Personalize` remains paused.

## 1. Context & Mandate

This systematic bilingual (English and Chinese) evidence review implements `SOUL.md`'s core mandate—*"Prioritize low-cost personal calibration, participant control of recordings and separate consent for research sharing"*—in direct response to the negative engineering result in **Item 395 (`090f5db`)** (`experiments/drift/README.md` / `experiments/personal_guard/`).

In Item 395 (`090f5db`), a shadow-mode CUSUM guard wrapping a personal BPM bias offset on frozen Pulse v0.4 failed **3 of 11 locked gates**:

| Item 395 Locked Gate | Limit | Guard Result (worst bound) | Trigger |
|---|---:|---:|---|
| Readings >2 BPM worse than frozen v0.4 | ≤5.0% | **5.5%** (5.1% point) | Post-exercise recovery |
| Readings >5 BPM worse than frozen v0.4 | ≤1.0% | **1.1%** | Post-exercise recovery |
| Bad offsets cleared within 25 pairs | ≥90.0% | **89.4%** (91.9% point, CI below 90%) | Person swap |

Additionally:
- **Undetectable day-1 Watch bias:** Identical observed histories can arise from either a persistent camera/rPPG bias or a persistent Watch bias; any wearable-supervised offset that trusts day-1 labels cannot separate the two.
- **Drift rollback brittleness:** A two-strike drift rule terminated **73.6%** of good corrections on daily Watch labels, and none of four post-hoc guard tweaks passed all gates on a fresh seed.
- **Product decision:** `Personalize` stays paused in the Mac app (no production code edits in this sprint). Before designing any future personalization mechanism, we must audit what the live English and Chinese rPPG literature actually proves—and fails to prove—about within-subject personalization.

---

## 2. Preregistered Research Questions

*(Locked verbatim in `ede8807` prior to search.)*

- **RQ1 (Label-Free vs. Wearable-Supervised Taxonomy):** Across English and Chinese personalized rPPG literature, what structurally and empirically separates:
  1. **Label-free self-supervised / test-time adaptation (TTA)** — adapting skin-tone chrominance projections, spatial ROI weights, illumination compensation, or temporal encoder parameters from unlabeled facial video alone (immune to biased day-1 wearables), versus
  2. **Supervised few-shot / meta-learning / wearable-calibrated personalization** — updating weights or bias/slope parameters using per-subject PPG, ECG, or wearable HR labels?
- **RQ2 (Multi-Day, Lighting-Shift & Exercise-Shift Generalization):** Which English or Chinese personalized rPPG studies actually evaluate—and outperform strong zero-shot baselines—under (a) **distinct future calendar days** (≥2 days apart), (b) **illumination / camera / setup shifts**, and (c) **physiological state shifts** (rest-to-exercise or post-exercise recovery) without inducing post-exercise harm?
- **RQ3 (Minimum Supervised Calibration Budget & Failure Conditions):** For reference- or wearable-supervised personal calibration, how many distinct HR states (dynamic range), distinct calendar days, and steady-state vs. dynamic reference windows are empirically required before calibration reliably beats zero-shot without overfitting single-day lighting/posture or harming exercise/illumination shifts?
- **RQ4 (Chinese Individualized Facial-Optics & Adaptation Evidence):** What specific methods and empirical findings appear in Chinese-language and Chinese-authored individualized facial-optics / skin-tone / ROI / transfer-learning / TTA rPPG studies, and how do they score on multi-day, lighting-shift, and exercise-shift generalization?
- **RQ5 (Actionable Design Boundary for MirrXor):** Based on live-verified evidence and Item 395 (`090f5db`), which low-cost, local, participant-controlled adaptation approach (if any) warrants a future prospective protocol—and what must remain paused or rejected?

---

## 3. Preregistered Inclusion & Exclusion Criteria

*(Locked verbatim in `ede8807` prior to search.)*

### Inclusion Criteria
1. **Language & Venue:** Peer-reviewed conference/journal articles or citable preprints in **English** (IEEE, CVPR/ICCV/ECCV/NeurIPS/AAAI/MICCAI/ACM/Nature/SPIE/arXiv) or **Chinese** (CNKI/Wanfang/Chinese Journal of Biomedical Engineering, Acta Optica Sinica, Optics and Precision Engineering, Journal of Electronics & Information Technology, Chinese Journal of Scientific Instrument, Journal of Image and Graphics, Chinese-team international venues).
2. **Scope:** Primary focus on **within-subject personalization, few-shot adaptation, meta-learning, test-time adaptation (TTA), domain/user transfer learning, or individualized facial-optics/skin-tone/ROI calibration** for camera-based rPPG / imaging PPG (iPPG) heart-rate or BVP estimation.
3. **Required Named Anchors to Verify:** Meta-rPPG, Dual-TL, Bi-TTA, MetaPhys, longitudinal multi-day context (e.g., LADH), and Chinese individualized facial-optics / chrominance / ROI / TTA calibration studies.
4. **Live-Source Verification Rule:** Every cited study, metric, dataset, split, and limitation must be verified directly from a live primary source (paper PDF/HTML, DOI/publisher page, arXiv abstract/full text, or indexed primary bibliographic record) retrieved during this sprint. Any detail unavailable from the retrieved primary text must be explicitly marked as *unverified*.

### Exclusion Criteria
1. Pure cross-subject zero-shot rPPG models with no per-user calibration, adaptation, or test-time parameter update (included only as control/baseline references).
2. Contact PPG or cuffless blood-pressure calibration papers unless clearly segregated as methodological controls (e.g., multi-day drift or constant-predictor sanity checks).
3. Unverifiable claims, blog summaries without primary paper links, or citations whose primary bibliographic/abstract record cannot be retrieved live.

---

## 4. Preregistered Generalization & Evidentiary Gates

*(Locked verbatim in `ede8807` prior to search.)*

Every included primary study is scored against **7 locked gates** (`PASS`, `PARTIAL`, `FAIL`, or `NOT TESTED`):

| Gate | Name | Pass Requirement | Failure Mode Guarded Against |
|---|---|---|---|
| **G1** | **Multi-Day Disjoint Split** | Adaptation/calibration and evaluation occur on strictly disjoint calendar days (≥2 days apart) for the same participant. | Same-session / same-day overfitting to lighting, posture, and resting HR baseline. |
| **G2** | **Lighting / Setup Shift** | Evaluated under an explicit illumination spectrum/intensity, background, or camera/distance change after calibration, still beating zero-shot. | Calibration memorizing session-specific ambient light or specular reflectance. |
| **G3** | **Exercise / State Shift Safety** | Tested across large physiological HR excursions (rest → exercise or post-exercise recovery, ΔHR ≥ 15 BPM) without degrading MAE/RMSE or tail error vs. zero-shot. | Item 395 failure mode: resting-range bias offset harming post-exercise recovery readings. |
| **G4** | **Label-Free / Wearable-Bias Immunity** | **G4a (Label-Free):** Zero HR/PPG labels used during per-user adaptation (immune to day-1 Watch bias). **G4b (Supervised):** Explicitly tests noisy, systematically biased, or delayed wearable labels rather than clean synchronized ECG/finger-PPG. | Item 395 failure mode: trusting a biased or clock-drifted day-1 wearable label. |
| **G5** | **Strong Zero-Shot & Trivial Controls** | Compared head-to-head against a strong zero-shot rPPG baseline (e.g., POS/CHROM or pretrained neural zero-shot) AND (if supervised) guards against trivial personal-mean / narrow-HR shortcuts. | Claiming personalization gain over weak unadapted baselines or predicting resting HR mean. |
| **G6** | **Causal / No-Leakage Protocol** | Strictly causal online updates or disjoint held-out support clips; no future-frame leakage, batch-level target-label peeking, or overlapping window reuse. | Optimistic transductive leakage that cannot run live in a user-facing app. |
| **G7** | **Edge & Participant-Control Feasibility** | Low-cost local computation (CPU/edge-feasible, no server video upload, clean per-user reset/erase) compatible with `SOUL.md`. | Heavy server-side GPU retraining or non-erasable shared model updates. |

---

## 5. Preregistered Predictions (Locked Pre-Search)

*(Locked verbatim in `ede8807` prior to search; scored in Section 12.)*

- **P1 (Same-Session Split Dominance):** At least **75%** of published English and Chinese few-shot / meta-learning / TTA rPPG studies (including Meta-rPPG and Dual-TL) evaluate within-subject adaptation only on same-session or single-day video splits (`FAIL` on **G1**), leaving cross-day persistence unestablished.
- **P2 (Clean-Reference Idealization in Supervised Adaptation):** At least **80%** of supervised per-user rPPG adaptation studies rely on clean, synchronized research-grade ECG or finger-PPG waveforms during support adaptation; **zero** live-verified studies will pass **G4b** by testing systematically biased day-1 consumer smartwatch labels.
- **P3 (Label-Free TTA Safety-vs-Drift Tradeoff):** Label-free TTA / self-supervised optical adaptation studies (e.g., Bi-TTA and test-time self-supervised rPPG adaptation) will pass **G4a** (immune to day-1 wearable bias) and avoid resting-offset post-exercise bias injection, *but* will exhibit failure risks under severe motion/lighting shifts (model collapse or error accumulation during continuous adaptation) unless constrained by episodic resets, anchor regularization, or signal-quality gating.
- **P4 (Exercise-Shift Vulnerability):** Supervised few-shot adaptation calibrated on resting or narrow-HR support clips will either omit exercise/recovery tests (`NOT TESTED` on **G3**) or show degraded generalization under large HR shifts compared to multi-state calibration—corroborating Item 395's post-exercise harm.
- **P5 (Chinese Individualized Facial-Optics Focus):** Chinese-language individualized rPPG studies will concentrate on physical/optical front-end adaptation (skin-tone chrominance models, adaptive multi-ROI weighting, illumination/specular suppression, and lightweight transfer learning), providing candidate label-free optical primitives (**G4a**/**G7**), while still largely lacking multi-day prospective validation (**G1**) and post-exercise safety audits (**G3**).
- **P6 (Minimum Supervised Budget Threshold):** No live-verified study will show that a single-day, single-state wearable-supervised calibration beats strong zero-shot rPPG across later days, lighting shifts, and exercise. Credible supervised personalization will require multi-state (rest + elevated HR) and multi-day (≥3 distinct days) provenance-verified references—making **label-free optical/ROI self-adaptation** and **measuring true multi-day zero-shot personal bias** higher-value immediate paths than wearable-offset calibration.

---

## 6. Planned Bilingual Search Protocol

*(Executed 2026-12-29 Pacific time across arXiv HTML/API, PubMed E-utilities XML, Crossref API, Chinese journal portals `cjig.cn` / `opticsjournal.net` / `researching.cn` / `chineseoptics.net.cn`, and bilingual web search. Primary experimental tables, split definitions, calibration durations, and limitation sections were read directly from full HTML/XML primary records; items behind journal WAFs or paywalls are cited from verified indexed abstracts/DOIs with any unverified sub-fields explicitly noted.)*

---

## 7. Executive Synthesis

**Core Finding:** Across **23 live-source-verified English and Chinese primary records**—including **19 distinct primary adaptation, calibration, and individualized optical-ROI studies** (20 method rows in the locked 7-gate matrix, with MetaPhys scored separately in unsupervised and supervised modes, plus the CHILL zero-shot stress benchmark and 3 Chinese contextual/review records)—**zero studies pass all seven locked gates**. Specifically:

1. **No study validates wearable-supervised personal BPM calibration across days, lighting, and exercise.** Even the strongest longitudinal evidence (**LADH**, `arXiv:2506.09718`) requires **7 training days + 2 validation days** of medical-grade finger-oximeter waveforms across 5 states trained offline on an A100 GPU to cut RGB MAE from 9.34 to 5.73 BPM on day 10—and never tests noisy/biased smartwatch labels or a resting-median control. Meanwhile, **MobilePhys** (`DOI: 10.1145/3517225`), often cited as proving few-shot personalization across lighting and exercise, **recalibrates on the first 18 seconds of every single 60-second trial** (including inside the post-exercise trial and inside each lighting trial) and tests only on the remaining 42 seconds of that same clip!
2. **Label-free optical / ROI / test-time adaptation is structurally immune to day-1 wearable bias—but naive TTA collapses without stabilization or rollback.** Live primary evidence proves four distinct failure modes of naive adaptation:
   - *Generic classification TTA (TENT, SAR) harms rPPG:* Worse than unadapted zero-shot backbones on PURE and VIPL-HR (**Align the GAP** Table 3; **CiCi** Table I).
   - *Long-stream catastrophic forgetting:* Without Retrospective Stabilization, **Bi-TTA**'s self-supervised updates suffer severe error decay after 5,000–6,000 streaming samples (Sec. 4.4, Fig. 6b); in **PhysRAP** Table 1, standard **CoTTA** starts at 0.58 BPM MAE and collapses to 6.96 BPM mean MAE across dynamic lighting shifts.
   - *Pseudo-label poisoning in low SNR:* Unsupervised **MetaPhys** (adapting on POS pseudo-labels) beats supervised MAML on well-lit MMSE-HR (1.87 vs. 2.98 BPM MAE), yet **collapses to 12.63 BPM MAE on iPhone 11 post-exercise** (worse than zero-shot TS-CAN 10.83 BPM) and degrades on Fitzpatrick V–VI skin because POS pseudo-labels become noisy (**MobilePhys** Table 5, Sec. 7.6).
   - *Naive short supervised fine-tuning hurts zero-shot:* Standard fine-tuning on an 18-second labeled support clip worsens zero-shot TS-CAN on MMSE-HR (3.78 → 4.05 BPM MAE) and collapses on UBFC-rPPG (6.26 BPM MAE, SNR −0.23 dB; **MetaPhys** Table 1).
3. **Zero-shot optical/camera control & adaptive ROI front-ends beat heavy personalization on low-light and post-exercise generalization—at CPU cost.**
   - On the **CHILL** low-light & post-exercise benchmark (45 subjects, 54–141 BPM, `arXiv:2503.11697`), **zero-shot classical POS achieves 1.09 BPM overall MAE** (`0.50` LowHR-Bright, `0.63` LowHR-Dark, `1.68` HighHR-Bright, `1.52` HighHR-Dark), beating all four deep learning models trained on resting datasets (COHFACE/PURE → CHILL: PhysNet collapses to **15.90–20.63 BPM**, rPPGNet to **14.90–27.59 BPM**).
   - Hardware optical exposure calibration alone yields larger, label-free gains than BPM offsets: locking exposure/ISO in **MobilePhys** Table 9 cut MAE from **5.6 → 1.2 BPM**; **Skin-Guided Auto-Exposure (Skin-AE)** (`DOI: 10.1109/EMBC53108.2024.10781984`, SUSTech Shenzhen) lifted HR accuracy under frontal/backlighting from **57.96% to 94.25%**.
   - Chinese individualized facial-optics studies (**《光学学报》 2024 `AOS240433`**, **《中国图象图形学报》 2024 `jig.230428`**, **Duan et al. 2023 `Physiol. Meas.`**, **Li et al. 2026 `npj Cardiovasc. Health`**) deliver lightweight, label-free, per-frame adaptive skin-pixel clustering, symmetric multi-ROI quality weighting (identifying glabella, nasal dorsum, and malar regions as lighting-robust), and NLMS illumination filtering—all naturally compatible with `SOUL.md`'s local edge/privacy constraints (**G4a** + **G7**).
4. **Nomenclature Clarification (`Dual-TL`):** Live verification across arXiv, IEEE, Crossref, and PubMed confirms that **`Dual-TL`** in rPPG literature is **Dual-path TokenLearner** (Qian, Guo, Li, Tian & Wang, HFUT, `arXiv:2308.07771` / *IEEE TCSS* 2024)—a zero-shot spatial-temporal Transformer backbone that adaptively weights 63 facial ROI combinations via Spatial TokenLearner (S-TL) and periodic dynamics via Temporal TokenLearner (T-TL), *not* a "Dual Transfer Learning" personalization algorithm. Even with adaptive ROI tokens, its worst VIPL-HR scenario remains **Exercise (13.66 BPM RMSE)**.

---

## 8. Stream A · Label-Free Self-Supervised & Test-Time Adaptation (Zero Wearable Labels)

These methods adapt optical ROI weights, feature representations, or normalization statistics using **unlabeled target facial video alone**—completely avoiding Item 395's undetectable day-1 Watch bias trap (**G4a = PASS**).

### 8.1 Named Anchors & Major International / Bilingual TTA Frameworks

#### 1. Meta-rPPG — Transductive Meta-Learner (ECCV 2020)
- **Primary Source:** Eugene Lee, Evan Chen, Chen-Yi Lee (National Chiao Tung Univ., Taiwan), *Meta-rPPG: Remote Heart Rate Estimation Using a Transductive Meta-Learner*, ECCV 2020, [arXiv:2007.06786](https://arxiv.org/abs/2007.06786) (HTML verified).
- **Mechanism & Budget:** Uses the **first 2 seconds** of an unlabeled deployment video as a warm-start support clip, running $L=10$ transductive gradient steps combining a prototypical distance minimizer and a learned synthetic gradient generator. Crucially, updating **only the visual convolutional encoder** ($f_\theta$) while keeping the temporal rPPG estimator ($h_\phi$) frozen outperforms joint adaptation—showing deployment shift is primarily visual/optical.
- **Verified Results:** On MAHNOB-HCI, Meta-rPPG (`proto+synth`) achieves **3.01 BPM MAE** (RMSE 3.68, $R=0.85$) vs. CHROM 13.49 MAE. On UBFC-rPPG, it drops baseline End-to-End MAE from 12.78 to **5.97 BPM** (RMSE 7.42, $R=0.53$)—**however, classical zero-shot POS in their own Table 3 achieves 4.12 BPM MAE**, beating Meta-rPPG on UBFC!
- **Gate Audit Failures:** Support (2 s) and query are adjacent slices of the **same single video** (**G1 FAIL**); no explicit lighting-shift holdout after adaptation (**G2 NOT TESTED**); no exercise protocol (**G3 NOT TESTED**); requires a separate meta-trained synthetic gradient network and exact $L=10$ step matching.

#### 2. MetaPhys — Unsupervised Mode (ACM CHIL 2021)
- **Primary Source:** Xin Liu, Ziheng Jiang, Josh Fromm, Xuhai Xu, Shwetak Patel, Daniel McDuff (UW & Microsoft), *MetaPhys: Few-Shot Adaptation for Non-Contact Physiological Measurement*, ACM CHIL 2021, [arXiv:2010.01773](https://arxiv.org/abs/2010.01773) · [DOI 10.1145/3450439.3451870](https://doi.org/10.1145/3450439.3451870) (HTML verified).
- **Mechanism & Budget:** MAML on a TS-CAN backbone adapted on an **18-second** support video clip using **optically grounded POS pseudo-labels** (no contact sensor needed at test time). Ablation (Sec. 5.4) shows freezing the motion branch increases MAE by 20%, confirming adaptation modifies both spatial skin attention masks and temporal dynamics.
- **Verified Results & Critical Failure Mode:** On `(AFRL & UBFC) → MMSE-HR`, **unsupervised MetaPhys reaches 1.87 BPM MAE** (RMSE 3.12, $\rho=0.89$), beating both zero-shot TS-CAN (3.78 MAE), CHROM (3.20 MAE), POS (3.98 MAE), and even **supervised MetaPhys (2.98 MAE)**! On `(AFRL & MMSE) → UBFC`, unsupervised MetaPhys gets **2.46 BPM MAE** (vs. supervised MetaPhys 1.90). **However**, when later stress-tested in **MobilePhys** (Table 5 & Sec. 7.6), unsupervised MetaPhys **collapsed to 12.63 BPM MAE ($\rho=0.33$) on iPhone 11 post-exercise** (worse than zero-shot TS-CAN 10.83 BPM) and degraded on Fitzpatrick V–VI skin because POS pseudo-labels become unreliable under low SNR, dark skin, or heavy motion.
- **Gate Audit Failures:** Same-video 18 s support → remainder split (**G1 FAIL**); collapses on low-SNR lighting/exercise/dark skin (**G2/G3 FAIL** in MobilePhys external test).

#### 3. Dual-TL — Dual-Path TokenLearner (IEEE TCSS 2024; Architecture Clarification)
- **Primary Source:** Wei Qian, Dan Guo, Kun Li, Xilan Tian, Meng Wang (Hefei Univ. of Technology & CETC 38th Research Institute, China), *Dual-path TokenLearner for Remote Photoplethysmography-based Physiological Measurement with Facial Videos*, [arXiv:2308.07771](https://arxiv.org/abs/2308.07771) (HTML verified; published *IEEE TCSS* 2024).
- **Clarification & Mechanism:** Contrary to informal confusion with "Dual Transfer Learning," **Dual-TL** is a **native Transformer zero-shot backbone** operating on YUV multi-scale spatiotemporal maps (MSTmaps) with two parallel learnable-token modules: **Spatial TokenLearner (S-TL)** dynamically attends over 63 facial ROI combinations per video to ignore occluded/noisy facial patches, while **Temporal TokenLearner (T-TL)** isolates quasi-periodic pulse rhythm from head motion. There is **no test-time weight update and no user calibration label**.
- **Verified Results & Failure Mode:** Strong cross-dataset generalization over PhysFormer, with S-TL outperforming T-TL in Stable/Dark scenarios and T-TL outperforming S-TL in Motion/Talking/Bright light (e.g., Bright RMSE 5.50 BPM, 8.5% better than S-TL). **Crucial exercise evidence (Sec. IV-D.3):** Across all 9 VIPL-HR scenarios, **Exercise is consistently the worst failure mode** (S-TL 15.26, T-TL 14.20, Dual-TL **13.66 BPM RMSE**).

#### 4. Bi-TTA — Bidirectional Test-Time Adapter (ECCV 2024)
- **Primary Source:** Haodong Li, Hao Lu, Ying-Cong Chen (HKUST-GZ & HKUST), *Bi-TTA: Bidirectional Test-Time Adapter for Remote Physiological Measurement*, ECCV 2024, [arXiv:2409.17316](https://arxiv.org/abs/2409.17316) (HTML verified).
- **Mechanism & Budget:** Single-instance online TTA (`batch_size=1`, `lr=1e-4`, 256-frame STMap on NEST-pretrained ResNet backbone) with zero labels and zero source data. Uses spatial consistency (`SCL`) and temporal consistency (`TCL`) expert priors, plus **Prospective Adaptation (PA)** (sharpness-aware minimization to suppress noisy single-instance gradients) and **Retrospective Stabilization (RS)** (parameter consolidation to prevent forgetting).
- **Verified Results (Table 1, leave-one-dataset-out on 5 benchmarks, MAE BPM):**

| Method | VIPL-HR | V4V | PURE | UBFC-rPPG | BUAA (≥10 lux) |
|---|---:|---:|---:|---:|---:|
| NEST (zero-shot DG backbone) | 7.86 | 9.27 | 6.71 | 4.67 | 2.88 |
| TENT (classification TTA) | 8.09 | 9.98 | 6.86 | 4.57 | 2.37 |
| EATA (classification TTA) | 7.69 | 9.36 | 6.13 | 4.25 | 1.89 |
| Bi-TTA w/o P.R. (priors only) | 7.31 | 8.97 | 5.56 | 3.64 | 1.68 |
| **Bi-TTA (Full PA + RS)** | **7.09** | **9.10** | **5.02** | **3.53** | **1.49** |

- **Crucial Drift & Illumination Findings:** (1) BUAA clips below 10 lux were explicitly excluded as underexposed (Sec. 4.1). (2) **Section 4.4 (Fig. 6b)** proves that between samples 5,000 and 6,000 on VIPL-HR, unstabilized self-supervised TTA (`Ours w/o RS`) suffers severe **performance decay from overfitting and catastrophic forgetting**—directly validating **P3**. (3) Evaluates across cross-dataset single-session benchmarks; no multi-day split (**G1 FAIL**), no rest-to-exercise shift audit (**G3 NOT TESTED**).

#### 5. Synthetic Signal-Guided Fully TTA-rPPG (2024 / Pattern Recognition 2026)
- **Primary Source:** Pei-Kai Huang, Tzu-Hsien Chen, Ya-Ting Chan, Kuan-Wen Chen, Chiou-Ting Hsu (National Tsing Hua Univ., Taiwan), *Fully Test-Time rPPG Estimation via Synthetic Signal-Guided Feature Learning*, [arXiv:2407.13322](https://arxiv.org/abs/2407.13322) (HTML verified; *Pattern Recognition* 2026).
- **Mechanism & Budget:** Post-training conditional generator builds wide-HR synthetic rPPG feature anchors; at test time, adapts on **non-overlapping 10-second clips** via spectral-based entropy minimization without source data or labels.
- **Verified Results (Table II & Table IV):** On `VIPL → PURE`, MAE drops **15.26 → 3.33 BPM**; `VIPL → UBFC`, **14.64 → 5.60 BPM**; `VIPL → COHFACE`, **17.19 → 8.31 BPM**; multi-target `VIPL → [C,P,U]`, **21.41 → 11.14 BPM** (updating only BatchNorm gets 15.85 vs. 11.14 updating full model, at 912–1146 FPS on GPU). Note that the unadapted baseline (`No adaptation`: 14.6–21.4 BPM) is much weaker than strong zero-shot POS/RhythmFormer (**G5 PARTIAL**); no multi-day or exercise-shift protocol (**G1 FAIL**, **G3 NOT TESTED**).

#### 6. SiNC+ — Unsupervised Periodic Personalization & Streaming TTA (2024)
- **Primary Source:** Jeremy Speth, Nathan Vance, Patrick Flynn, Adam Czajka (Univ. of Notre Dame), *SiNC+: Adaptive Camera-Based Vitals with Unsupervised Learning of Periodic Signals*, [arXiv:2404.13449](https://arxiv.org/abs/2404.13449) (HTML verified; extension of CVPR 2023 highlight).
- **Mechanism & Budget:** Non-contrastive unsupervised frequency-domain losses (bandlimited power-spectrum sparsity + batch spectral variance) tested in two label-free regimes on PhysNet:
  1. **Single-subject personalization (Sec. VII):** Fine-tune for 50 epochs on the **first 20 seconds** of unlabeled video from one subject, then freeze for the remainder of the ~10-minute session.
  2. **Streaming TTA (`SiNC+TTA`, Sec. VIII):** Update $N_{\text{TTA}}=1$ step per 120-frame (60-frame stride) incoming clip using 20 augmented copies.
- **Verified Results:** On hard cross-dataset `UBFC → DDPM` (natural conversation/head motion), 20 s single-subject unlabeled personalization cuts MAE from **18.53 → 6.36 BPM** (−65.7%, $r$: 0.38 → 0.84), while cross-subject error stays 14.32 BPM (confirming genuine subject/setup adaptation, with minor forgetting on UBFC/PURE). Streaming `SiNC+TTA` cuts `DDPM → UBFC` from 0.88 → **0.54 BPM** and `DDPM → PURE` from 3.12 → **0.54 BPM**—without ever seeing a ground-truth PPG label!
- **Limits:** Single-session split (**G1 FAIL**), no lighting shift after freezing (**G2 PARTIAL**), no exercise (**G3 NOT TESTED**), and real-time backprop ($N_{\text{TTA}} \le 2$) requires a GPU (**G7 PARTIAL**).

#### 7. CiCi — Spatio-Temporal Consistency + Inconsistency TTA (2025)
- **Primary Source:** Xiao Yang, Jiyao Wang, Yuxuan Fan, Can Liu, Houcheng Su, Weichen Guo, Zitong Yu, Dengbo He, Kaishun Wu (HKUST-GZ & Great Bay Univ.), *Not Only Consistency: Enhance Test-Time Adaptation with Spatio-temporal Inconsistency for Remote Physiological Measurement*, [arXiv:2507.07908](https://arxiv.org/abs/2507.07908) (HTML verified).
- **Mechanism & Budget:** Single-instance TTA (`batch_size=1`, SGD `lr=1e-4`, ResNet-18 STMap pretrained with HSRD) combining frequency-domain consistency (`STFC`), time-domain morphological self-similarity *inconsistency* (`STTI`), and Gradient Dynamic Control (GDC) to resolve conflicting gradients.
- **Verified Results (Table I, MAE BPM):** Beats Bi-TTA on all 5 RGB benchmarks: UBFC (**3.51** vs. 3.62), PURE (**4.87** vs. 5.21), BUAA (**1.53** vs. 1.63), VIPL (**6.84** vs. 7.24), V4V (**8.56** vs. 8.61). Also confirms **TENT and SAR degrade strong DG backbones (HSRD/NEST)** on rPPG regression. Still single-session (**G1 FAIL**), no exercise-shift safety audit (**G3 NOT TESTED**).

#### 8. Align the GAP (`GAP-P` / TTPA) — Driving Day/Night Illumination Audit (2025)
- **Primary Source:** Jiyao Wang, Xiao Yang, Hao Lu, Dengbo He, Kaishun Wu (HKUST-GZ), *Align the GAP: Prior-based Unified Multi-Task Remote Physiological Measurement Framework For Domain Generalization and Personalization*, [arXiv:2506.16160](https://arxiv.org/abs/2506.16160) (HTML verified).
- **Mechanism & Budget:** Introduces Test-Time Personalized Adaptation (**TTPA**) adapting a multi-task rPPG model (`GAP-G` → `GAP-P`) per individual without target labels across 6 public datasets + a real-world in-vehicle driving dataset (**HMPC-D**, Day vs. Night lighting).
- **Verified Results & Real-World Ceiling:** On PURE, `GAP-P` improves zero-shot `GAP-G` from 5.27 → **4.51 BPM MAE** (vs. Bi-TTA 4.89, TENT 6.32—TENT again hurts!). On VIPL-HR, `GAP-P` reaches **7.02 BPM MAE**. **Crucial real-world driving test (Table 6, HMPC-D Day):** `GAP-P` reduces HR RMSE only modestly from 12.09 (`GAP-G`) to **11.34 BPM ($r=0.22$)** (vs. CHROM 33.34), and Sec. 5 explicitly warns that dynamic natural lighting + head motion still severely bound real-world personalized accuracy!

#### 9. PhysRAP — Continual TTA Under Dynamic Lighting/Weather Shifts (2025)
- **Primary Source:** Shuyang Chu, Jingang Shi, Xu Cheng, Haoyu Chen, Xin Liu, Jian Xu, Guoying Zhao (Xi'an Jiaotong Univ. & Univ. of Oulu), *To Remember, To Adapt, To Preempt: A Stable Continual Test-Time Adaptation Framework for Remote Physiological Measurement in Dynamic Domain Shifts*, [arXiv:2510.01282](https://arxiv.org/abs/2510.01282) (HTML verified).
- **Mechanism & Budget:** Designed specifically for **non-stationary continual domain shifts** (evaluated sequentially across 6 domains: `UBFC → UBFC+ → PURE → PURE+ → BUAA-MIHR → BUAA-MIHR+`, where `+` injects dynamic lighting/weather corruptions, pretrained on VIPL-HR with ResNet3D-18). Isolates and **freezes 80% physiology-critical parameters** via weight-level Fisher Information Matrix (FIM) + preemptive gradient modification on augmented future views (`N=10`, `K=4`).
- **Verified Results (Table 1 & Table 4, MEAN across 6 dynamic domains):**
  - Zero-shot **POS**: **7.49 BPM MAE** (RMSE 10.2, $r=0.82$) — beating zero-shot PhysNet (8.48) and PhysMamba (8.76)!
  - Standard **CoTTA**: collapses to **6.96 BPM MAE** (despite 0.58 BPM early!).
  - **PhysRAP**: **1.33 BPM MAE** (RMSE 2.58, $r=0.98$); removing physiology-parameter freezing (`w/o I_P`) degrades `BUAA-MIHR+` MAE from 2.48 to 4.39 BPM.
- **Limits:** Synthetic `+` lighting corruptions rather than real multi-day calendar captures (**G1 FAIL**, **G2 PASS** on synthetic shifts), no exercise-shift test (**G3 NOT TESTED**), and **48 ms/frame on an RTX 3090 GPU** (**G7 FAIL** for CPU-only Mac/browser edge deployment).

#### 10. RhythmFlow + WRAT — Equivariance TTA with Label-Free Rollback Gate (WACV 2027)
- **Primary Source:** Navid Hassan Zadeh, Brian MacDonald, Thi Kieu Khanh Ho, Narges Armanfard (McGill Univ.), *RhythmFlow: Adaptive and Uncertainty-Aware Remote Photoplethysmography with Flow Matching*, [arXiv:2612.38131](https://arxiv.org/abs/2612.38131) (HTML verified; accepted WACV 2027).
- **Mechanism & Budget:** Conditional flow-matching rPPG over dual views (image-plane RGB + MediaPipe UV-unwrapped face texture) paired with **WRAT (Window-Rescaling Adaptation at Test time)**: exploits the exact physical equivariance that resampling video time by factor $r$ multiplies true pulse frequency by exactly $r$. Selects highest-SNR windows, ensembles rescaled predictions as a pseudo-label, adapts **only fusion-stem normalization layers** with stochastic source-weight restoration, and applies a **label-free rollback gate** (reverting to source weights if RGB-vs-UV cross-view cosine agreement drops!).
- **Verified Results (Table 2, 6 cross-dataset transfers, MAE BPM):** Improves all 6 transfers: `PURE→UBFC` 0.46→**0.30**, `UBFC→PURE` 0.31→**0.25**, `PURE→MMPD` 8.76→**7.50**, `UBFC→MMPD` 8.84→**7.54**, `PURE→iBVP` 1.54→**1.44**, `UBFC→iBVP` 1.61→**1.55**.
- **Limits & Architectural Lesson for MirrXor:** Still single-session clips (**G1 FAIL**) and GPU-heavy flow-matching + UV unwrapping (**G7 FAIL**); conformal uncertainty radius calibration uses 1/3 held-out test subjects' labels (separate from WRAT). **Key architectural takeaway:** WRAT demonstrates two ideas directly portable to MirrXor without wearable labels: (a) **temporal-rescaling equivariance** as an exact physics-based self-supervision / sanity check, and (b) a **label-free cross-view agreement rollback gate**!

---

## 9. Stream B · Supervised Few-Shot, Dual-Sensor & Multi-Day Calibration (Label-Dependent)

These methods require ground-truth PPG, ECG, or dual-camera contact labels per user. They directly test **RQ2** and **RQ3**—revealing why single-day or resting-only supervised calibration fails in practice.

#### 11. MetaPhys — Supervised Mode & Vanilla Fine-Tuning Control (ACM CHIL 2021)
- **Primary Source:** Liu et al., [arXiv:2010.01773](https://arxiv.org/abs/2010.01773) · [DOI 10.1145/3450439.3451870](https://doi.org/10.1145/3450439.3451870).
- **Verified Finding (Table 1):** With **18 s** of synchronized contact-sensor PPG/BP ground truth, `Supervised MetaPhys` gets 2.98 MAE on MMSE-HR (actually *worse* than unsupervised POS-MetaPhys 1.87 MAE!) and 1.90 MAE on UBFC. Crucially, **standard supervised fine-tuning (`Supervised Pretrain + FT on Test Support Set`) degraded zero-shot accuracy** on MMSE-HR (3.78 → **4.05 BPM MAE**) and blew up on UBFC (**6.26 BPM MAE**, SNR −0.23 dB). Same-session split (**G1 FAIL**); clean medical sensor only (**G4b FAIL**).

#### 12. MobilePhys — Dual-Camera Smartphone Self-Calibration (ACM IMWUT 2022)
- **Primary Source:** Xin Liu, Yuntao Wang, Sinan Xie, Xiaoyu Zhang, Zixian Ma, Daniel McDuff, Shwetak Patel (UW, Tsinghua, Zhejiang Univ.), *MobilePhys: Personalized Mobile Camera-Based Contactless Physiological Sensing*, ACM IMWUT 6(1), 2022, [arXiv:2201.04039](https://arxiv.org/abs/2201.04039) · [DOI 10.1145/3517225](https://doi.org/10.1145/3517225) (HTML verified).
- **Study Design:** **39 participants** (24 Xiaomi Mi 8, 15 iPhone 11; Fitzpatrick I+II: 11, III+IV: 20, V+VI: 8) across 9 structured 60-second trials covering LED (220/110/55 lux), incandescent, natural sunlight, head motion (talking, yaw, random), and **post-exercise running** (30–60 s exercise immediately followed by 60 s seated recording). Uses simultaneous **rear-camera fingertip contact PPG** as self-supervised calibration labels for MAML adaptation.
- **CRITICAL LIVE-VERIFIED PROTOCOL AUDIT (Sec. 5.2.1, verbatim):**
  > *"In the testing stage, we considered each experimental trial as a task (e.g., natural light + stationary + iPhone 11). The support set is the first 18-second frames recorded from the smartphone's front RGB camera... and the ground-truth PPG labels were generated by its rear RGB camera. The output of this adaptation process for each task is a personalized model, which can be further used to evaluate the rest of the data within the task."*
  - That means MobilePhys **recalibrated inside EVERY 60-second condition** (18 s support → remaining 42 s query of the exact same clip)—including recalibrating *after* exercise during the post-exercise trial, and recalibrating *under* incandescent light during the incandescent trial! It does **NOT** test whether resting natural-light calibration survives a lighting change, post-exercise HR elevation, or a later day (**G1 FAIL**, **G2 FAIL**, **G3 FAIL** for cross-state persistence).
- **Verified Post-Exercise, Lighting & Hardware Findings:**
  - *Post-exercise (Table 5, Xiaomi 8 / iPhone 11 MAE):* MobilePhys **3.49 / 7.68 BPM** vs. TS-CAN 8.67 / 10.83 vs. unsupervised MetaPhys 3.69 / **12.63 BPM** ($\rho=0.33$ on iPhone—worse than zero-shot!).
  - *Lighting (Table 6 & Table 8):* Under LED 220 lux, zero-shot TS-CAN (**1.64 BPM**) slightly beat MobilePhys (1.93 BPM) and beat MetaPhys (4.94 BPM); under 110 lux LED, TS-CAN (6.28) and MetaPhys (6.26) both struggled.
  - *Camera AE/AWB Hardware Calibration (Table 9):* Simply disabling Auto-Exposure and locking shutter (1/30 s) + ISO 100 reduced MAE from **5.6 BPM (AE On) to 1.2 BPM (AE Off)**—a **4.4 BPM label-free gain** from camera optical control alone!

#### 13. LADH — Only Live-Verified Multi-Day Longitudinal Study (IEEE BSN 2025)
- **Primary Source:** Xulin Ma, Jiankai Tang, Zhang Jiang, Songqin Cheng, Yuanchun Shi, Dong Li, Xin Liu, Daniel McDuff, Xiaojing Liu, Yuntao Wang (Tsinghua Univ. & UW), *Non-Contact Health Monitoring During Daily Personal Care Routines*, IEEE BSN 2025, [arXiv:2506.09718](https://arxiv.org/abs/2506.09718) (HTML verified).
- **Study Design:** **21 participants** (**11 across 10 consecutive calendar days**, 10 single-day), 240 synchronized RGB+IR facial videos across 5 daily mirror-facing personal care states: (1) seated rest, (2) seated toothbrushing/hair-combing, (3) standing rest, (4) standing grooming, and (5) **seated post-exercise** (immediately after squats, high knees, or breath-holding). Ground truth: CMS50E finger pulse oximeter + HKH-11C respiratory belt.
- **Verified Multi-Day Within-Subject vs. Cross-Subject Comparison (Tables III & IV, PhysNet/FusionPhysNet trained on A100 GPU):**

| Partition Strategy | RGB (Multi-Task) HR MAE | RGB+IR (Single-Task) HR MAE | RGB+IR (Multi-Task) HR MAE |
|---|---:|---:|---:|
| **Subject-wise** (8 train / 3 val / 10 unseen test users) | 9.34 BPM | 9.02 BPM | 7.12 BPM |
| **Day-wise** (**7 train days + 2 val days → 1 held-out day**) | **5.73 BPM** (−3.61) | **5.23 BPM** (−3.79) | **4.99 BPM** (−2.13) |

- **Critical Interpretation for MirrXor:** LADH is the **only live-verified study passing G1 (multi-day disjoint split)**, proving that real multi-day within-subject personalization *can* reduce HR MAE by ~2.1–3.6 BPM in realistic mirror-facing routines (with occlusions and post-exercise state 5). **However:** (a) it consumed **9 prior labeled days (7 train + 2 val)** of synchronized medical finger-oximeter waveforms across all 5 states per user, trained offline on an NVIDIA A100 GPU (**G4b FAIL**, **G7 FAIL**); (b) whether the 7/2/1 day split is strictly chronological (days 1–7 → day 10) vs. arbitrary day permutation is not explicitly stated in the text (**G6 PARTIAL**); and (c) no personal resting-median control or raw POS baseline is reported (**G5 FAIL**).

#### 14. FedGRC — Federated Heterogeneous Calibration (IEEE JBHI 2025)
- **Primary Source:** Wenan Wang, Qinwei Xu, Xinkun Xu, Shaoxin Li, Feiyue Huang, *Robust Federated Video-based Remote Physiological Measurement for Heterogeneous Multi-source Data*, *IEEE J. Biomed. Health Inform.*, Dec 2025, [PMID:41396744](https://pubmed.ncbi.nlm.nih.gov/41396744/) · [DOI 10.1109/JBHI.2025.3643851](https://doi.org/10.1109/JBHI.2025.3643851) (PubMed XML verified).
- **Role:** Addresses privacy-preserving cross-domain heterogeneity across 6 public datasets via gradient regularization calibration and handcrafted-rPPG pseudo-label output alignment. Valuable as a privacy-preserving federated training pattern (compatible with `SOUL.md`'s separate research consent), *not* a single-user prospective calibration rule (**G1 FAIL**, **G4b FAIL**).

#### 15. CHILL — Zero-Shot Low-Illumination & Post-Exercise Control Benchmark (2025)
- **Primary Source:** Bhargav Acharya, William Saakyan, Barbara Hammer, Hanna Drimalla (CITEC, Bielefeld Univ.), *Generalization of Video-Based Heart Rate Estimation Methods To Low Illumination and Elevated Heart Rates*, [arXiv:2503.11697](https://arxiv.org/abs/2503.11697) (HTML verified).
- **Verified Evidence (Table 3 & Table 4, 45 participants, HR 54–141 BPM, dark mean pixel 33.6 vs. bright 129.7):**

| Method (Train Dataset → CHILL) | LowHR-Bright | LowHR-Dark | HighHR-Bright | HighHR-Dark | ALL MAE (BPM) |
|---|---:|---:|---:|---:|---:|
| **POS (Zero-Shot Classical)** | **0.50** | **0.63** | **1.68** | **1.52** | **1.09** |
| CHROM (Zero-Shot Classical) | 0.53 | 0.73 | 3.08 | 2.72 | 1.76 |
| TS-CAN (Trained on COHFACE) | 0.44 | 0.60 | 1.87 | 1.38 | 1.07 |
| DeepPhys (Trained on COHFACE) | 0.58 | 1.27 | 4.51 | 4.98 | 2.84 |
| PhysNet (Trained on COHFACE) | 6.69 | 4.17 | **15.90** | 4.70 | 7.86 |
| PhysNet (Trained on PURE) | 12.00 | 9.99 | **20.63** | **19.67** | 15.58 |
| rPPGNet (Trained on COHFACE) | 14.47 | **27.59** | 9.24 | **20.96** | 18.06 |

- **Direct Implication for Item 395 & RQ2/RQ3:** Resting-trained deep models catastrophically fail when HR elevates after exercise or light drops (15.9–27.6 BPM MAE), whereas physically grounded zero-shot chrominance projection (**POS**) stays at **1.09 BPM overall** and **1.52–1.68 BPM post-exercise**! Any personal calibration that injects a resting bias offset or overfits resting frequency spectra destroys this exact physical robustness.

---

## 10. Stream C · Chinese Individualized Facial-Optics, Adaptive ROI & Illumination Calibration Studies

Responding directly to **RQ4**, Chinese domestic journals and Chinese-authored international studies reveal a distinct, highly relevant engineering paradigm: **label-free, low-cost, individualized optical/ROI front-end calibration** (adapting pixel clustering, multi-ROI anatomical weights, specular/illumination filtering, and camera exposure per subject/frame without wearable labels).

| # | Study (Chinese Title / English Title & Affiliation) | Venue & Live-Verified Link / DOI | Adaptation Mechanism (Label-Free?) | Verified Performance & Key Limits |
|---|---|---|---|---|
| **16** | **基于聚类和自适应滤波的成像式心率检测方法** (*Imaging Heart Rate Detection Method Based on Clustering and Adaptive Filtering*) — 黄漫萍、彭力、韩鹏、骆开庆、刘冬梅、陈淼、邱健 (华南师范大学) | 《光学学报》 (*Acta Optica Sinica*), 2024, 44(9): 0917002 · [DOI 10.3788/AOS240433](https://doi.org/10.3788/AOS240433) *(indexed primary abstract verified; full text behind journal WAF)* | **Label-free optical/ROI:** Concave-lens facial distortion + **K-means++ skin-pixel clustering** for dynamic ROI construction + CHROM pre-denoising + **adaptive NLMS filter** for severe illumination fluctuation. | Reported **0.92 BPM MAE** (motion) and **2.20 BPM MAE** (severe illumination variation); UBFC-rPPG & Bland-Altman evaluation. Exact subject count/split unverified behind WAF; no multi-day or post-exercise split (**G1 FAIL**, **G4a PASS**, **G7 PASS**). |
| **17** | **非规律运动伪迹干扰鲁棒的人脸视频心率检测** (*Facial Video-Based Heart Rate Measurement Against Irregular Motion Artifacts*) — 成娟、殷辰楚、宋仁成、付静、刘羽 (合肥工业大学) | 《中国图象图形学报》 (*Journal of Image and Graphics*), 2024, 29(7): 2024–2034 · [Journal page](http://www.cjig.cn/zh/article/doi/10.11834/jig.230428/) · [DOI 10.11834/jig.230428](https://doi.org/10.11834/jig.230428) | **Label-free signal unmixing:** Facial skin RGB extraction + **Nonnegative Matrix Factorization (NMF)** to strip irregular motion artifacts + **Independent Vector Analysis (IVA)** pulse unmixing (no training required). | Evaluated on UBFC-rPPG, UBFC-PHYS, and real-scene self-collected set vs. 7 baselines: cuts UBFC-rPPG **MAE by 1.25 BPM** and **RMSE by 1.39 BPM** vs. runner-up SCF; matches/beats selected DL models without training. No multi-day split (**G1 FAIL**, **G4a PASS**, **G7 PASS**). |
| **18** | **基于自适应感兴趣区域的视频心率测量** (*Video Heart Rate Measurement Based on Adaptive Region of Interest*) — 陈森路、刘育梁、徐团伟 (中国科学院半导体研究所) | 《光学精密工程》 (*Optics and Precision Engineering*), 2021, 29(7): 1740–1749 *(indexed bibliographic record verified; full-text table unverified)* | **Label-free optical ROI:** Segments each face frame into candidate skin sub-regions; scores each by **optical reflection angle, green-channel intensity, and SNR model** to adaptively select optimal per-frame ROI. | Improves signal quality and HR robustness under head motion and lighting fluctuations without labels or GPU. Exact per-dataset MAE numbers unverified from open HTML (**G4a PASS**, **G7 PASS**, **G1 NOT TESTED**). |
| **19** | *Anti-motion imaging photoplethysmography via self-adaptive multi-ROI tracking and selection* — Yaran Duan, Chao He, Mei Zhou (华东师范大学, East China Normal Univ.) | *Physiological Measurement*, 2023 · [PMID:37882346](https://pubmed.ncbi.nlm.nih.gov/37882346/) · [DOI 10.1088/1361-6579/ad071f](https://doi.org/10.1088/1361-6579/ad071f) | **Label-free per-frame multi-ROI:** Splits forehead/cheeks/chin into symmetric circular sub-ROIs; dynamically discards occluded/moving half while retaining symmetric twin, then selects optimal ROI via **spectral quality features** every frame. | Cuts RMSE across public benchmarks: **PURE** 4.29 → **4.15**, **VIPL-HR** 7.62 → **3.87**, **UBFC-rPPG** 3.80 → **3.35** (also tested MAHNOB-HCI). Real-time per-frame CPU-feasible (**G4a PASS**, **G7 PASS**, **G1 FAIL**). |
| **20** | *Illumination-robust Camera-PPG via Skin-Guided Auto-Exposure (Skin-AE)* — Shuhan Yi, Dongfang Yu, Yingen Zhu, Wenjin Wang (南方科技大学, SUSTech Shenzhen) | *IEEE EMBC*, 2024 · [PMID:40039522](https://pubmed.ncbi.nlm.nih.gov/40039522/) · [DOI 10.1109/EMBC53108.2024.10781984](https://doi.org/10.1109/EMBC53108.2024.10781984) | **Label-free closed-loop hardware optics:** Real-time **PID exposure controller** driven directly by each individual's facial-skin brightness (adapts to skin tone + frontal/backlighting automatically). | Raises HR accuracy under frontal lighting & backlighting from **57.96% (Global-AE)** to **94.25% (Skin-AE)**! Directly complements MobilePhys Table 9's AE lock (**G2 PASS**, **G4a PASS**, **G7 PASS** where camera API exposes exposure). |
| **21** | *Lighting effects on optimal facial regions for remote heart rate measurement* — Shuo Li, Mohamed Elgendi, Yanmin Zhu, Edmund Y. Lam, Carlo Menon (香港大学 & ETH Zurich) | *npj Cardiovascular Health*, June 2026 · [PMID:42332009](https://pubmed.ncbi.nlm.nih.gov/42332009/) · [DOI 10.1038/s44325-026-00140-7](https://doi.org/10.1038/s44325-026-00140-7) | **Label-free anatomical multi-ROI audit:** Evaluates 15 anatomical facial ROIs across BUAA-MIHR & MMPD using CHROM, LGI, OMIT, and POS under complex lighting. | Proves **glabella, nasal dorsum, and malar regions** are consistently most lighting-robust, and **multi-ROI fusion beats both single-ROI and whole-face averaging** (**G2 PASS**, **G4a PASS**, **G7 PASS**). |
| **22** | **基于频率调控与多尺度时空建模的远程心率估计方法（译）** (*Frequency-regulated and multi-scale spatio-temporal modeling-based remote heart rate estimation*) — Shenyang Sui, Yongxiong Wang, Mengqing Geng *(plus 2025 Chinese review `PMID:40000193` & PHA+FDP `PMID:42790515`)* | 《生物医学工程学杂志》 (*J. Biomed. Eng.*), 2026 · [PMID:41760213](https://pubmed.ncbi.nlm.nih.gov/41760213/) · [DOI 10.7507/1001-5515.202508072](https://doi.org/10.7507/1001-5515.202508072) | **Zero-shot dynamic weighting (no test-time labels):** Frequency-regulated normalization + multi-scale fusion + dynamic spatiotemporal weighting designed for individual physiological variation. | Cross-dataset MAE: `PURE→UBFC` 1.31 → **1.28 BPM**; `UBFC→PURE` 0.97 → **0.82 BPM**. Complementary 2025 Chinese review (Guan et al., `DOI 10.7507/1001-5515.202405057`) confirms cross-skin-tone & lighting generalization remain key barriers; **PHA+FDP** (Shao et al., `DOI 10.1088/1361-6579/aeac9a`) adds unsupervised spectral anchoring. |

**Key Takeaway from Stream C (RQ4):** Chinese rPPG optical calibration studies systematically attack the **front-end physics of facial light reflection**—skin-tone pixel clustering, symmetric multi-ROI visibility & SNR gating, anatomical region selection (glabella/nasal dorsum/malar), closed-loop skin-guided exposure control, and NLMS lighting filtering. Every one of these mechanisms is **label-free (G4a PASS)** and **CPU/edge-feasible (G7 PASS)**—meaning it **cannot be poisoned by a biased Apple Watch**. Yet, exactly like Western TTA papers, Chinese studies evaluate almost exclusively on single-session datasets and omit multi-day prospective splits (**G1**) and rest-to-exercise audits (**G3**).

---

## 11. Locked 7-Gate Audit Matrix

Legend: **PASS** = meets preregistered gate; **PARTIAL** = tested with material caveats (e.g., synthetic lighting, weak baseline, or GPU-only); **FAIL** = violated or degraded; **NT** = Not Tested.

| Study (Year) | Stream | Adaptation / Calibration Mechanism | Budget | G1 Multi-Day | G2 Light Shift | G3 Exercise Shift | G4 Label-Free / Watch Bias | G5 Strong Zero-Shot & Controls | G6 Causal / No-Leak | G7 Edge & Control |
|---|---|---|---|---|---|---|---|---|---|---|
| **Meta-rPPG** (2020) | Label-Free TTA | Transductive proto + synthetic grad (encoder only) | 2 s unlabeled | **FAIL** | NT | NT | **PASS** (G4a) | **FAIL** (POS beats it on UBFC) | **PASS** | **PARTIAL** |
| **MetaPhys — Unsup** (2021) | Label-Free Meta | MAML on POS pseudo-labels | 18 s unlabeled | **FAIL** | **FAIL** (in MobilePhys) | **FAIL** (12.63 iPhone) | **PASS** (G4a) | **PASS** | **PASS** | **PARTIAL** |
| **Dual-TL** (2024) | Zero-Shot ROI | S-TL (63 ROIs) + T-TL Transformer (no TTA) | 0 s (zero-shot) | **FAIL** | **PARTIAL** (Bright) | **FAIL** (13.66 RMSE) | **PASS** (G4a) | **PASS** | **PASS** | **PARTIAL** |
| **Bi-TTA** (2024) | Label-Free TTA | Spatial/temp consistency + PA (SAM) + RS | Streaming 1-inst | **FAIL** | **PARTIAL** (BUAA ≥10 lux) | NT | **PASS** (G4a) | **PASS** (vs NEST) | **PASS** | **PARTIAL** |
| **Synth-TTA** (2024/26) | Label-Free TTA | Wide-HR synthetic features + spectral entropy | 10 s clips | **FAIL** | **PARTIAL** (cross-ds) | NT | **PASS** (G4a) | **PARTIAL** (weak unadapted) | **PASS** | **PARTIAL** |
| **SiNC+** (2024) | Label-Free TTA | Periodic spectrum loss (20 s FT or stream TTA) | 20 s or 120 fr | **FAIL** | NT | NT | **PASS** (G4a) | **PASS** | **PASS** | **PARTIAL** (GPU) |
| **CiCi** (2025) | Label-Free TTA | Freq consistency + time inconsistency + GDC | Streaming 1-inst | **FAIL** | **PARTIAL** (BUAA) | NT | **PASS** (G4a) | **PASS** (vs HSRD/Bi-TTA) | **PASS** | **PARTIAL** |
| **Align the GAP** (2025) | Label-Free TTA | Multi-task TTPA (`GAP-P`) incl. Day/Night driving | Unlabeled stream | **FAIL** | **PARTIAL** (11.34 RMSE) | NT | **PASS** (G4a) | **PASS** | **PASS** | **PARTIAL** |
| **PhysRAP** (2025) | Label-Free CTTA | FIM 80% param freeze + preemptive grad mod | Continual stream | **FAIL** | **PASS** (synth `+`) | NT | **PASS** (G4a) | **PASS** (vs POS/CoTTA) | **PASS** | **FAIL** (48 ms RTX3090) |
| **RhythmFlow+WRAT** (2026) | Label-Free TTA | Time-rescale equivariance + norm TTA + rollback | Target clip | **FAIL** | **PARTIAL** (MMPD) | NT | **PASS** (G4a) | **PASS** | **PARTIAL** (clip-level) | **FAIL** (GPU flow) |
| **MetaPhys — Sup** (2021) | Supervised Meta | MAML on contact PPG/BP (vs naive FT) | 18 s contact GT | **FAIL** | NT | NT | **FAIL** (G4b clean GT) | **PARTIAL** (no median ctrl) | **PASS** | **PARTIAL** |
| **MobilePhys** (2022) | Dual-Cam Sup | Rear-cam finger PPG + MAML *inside each trial* | 18 s / 60 s trial | **FAIL** | **FAIL** (recal per light) | **FAIL** (recal post-ex) | **FAIL** (G4b finger PPG) | **PARTIAL** (no POS/median) | **PASS** | **PASS** (phone) |
| **LADH** (2025) | Multi-Day Sup | Offline RGB+IR multi-task PhysNet (7+2→1 days) | **9 labeled days** | **PASS** | **PARTIAL** (daily ambient) | **PARTIAL** (state 5 incl.) | **FAIL** (G4b CMS50E) | **FAIL** (no POS/median) | **PARTIAL** (day order) | **FAIL** (A100) |
| **FedGRC** (2025) | Federated | Multi-source grad reg + handcrafted pseudo-GT | Multi-site FL | **FAIL** | **PARTIAL** (cross-ds) | NT | **PARTIAL** | **PASS** | **PASS** | **PARTIAL** |
| **AOS240433** (2024, CN) | CN Optical/ROI | Concave-lens + K-means++ skin + CHROM + NLMS | Per-frame | **FAIL** | **PASS** (2.20 MAE) | NT | **PASS** (G4a) | **PARTIAL** | **PASS** | **PASS** |
| **JIG230428** (2024, CN) | CN Optical/BSS | NMF irregular-motion strip + IVA unmixing | Per-window | **FAIL** | NT | NT | **PASS** (G4a) | **PASS** (vs 7 baselines) | **PASS** | **PASS** |
| **OPE2021** (2021, CN) | CN Optical/ROI | Reflection-angle + G-channel + SNR ROI select | Per-frame | **FAIL** | **PARTIAL** | NT | **PASS** (G4a) | *Unverified* | **PASS** | **PASS** |
| **Duan et al.** (2023, CN) | CN Optical/ROI | Symmetric multi-ROI tracking + spectral select | Per-frame | **FAIL** | **PARTIAL** (VIPL) | NT | **PASS** (G4a) | **PASS** | **PASS** | **PASS** |
| **Skin-AE** (2024, CN) | CN Hardware Opt | Skin-brightness PID closed-loop auto-exposure | Real-time PID | **FAIL** | **PASS** (94.3% vs 58%) | NT | **PASS** (G4a) | **PASS** (vs Global-AE) | **PASS** | **PASS** |
| **Li et al.** (2026, CN/HK) | CN Optical/ROI | 15 anatomical ROIs (glabella/nasal/malar) | Zero-shot ROI | **FAIL** | **PASS** (BUAA/MMPD) | NT | **PASS** (G4a) | **PASS** (4 classical) | **PASS** | **PASS** |

*Summary count across 19 distinct primary adaptation/calibration/optical-ROI studies (20 matrix rows, counting MetaPhys Unsup & Sup as two modes of one paper; excluding CHILL zero-shot control and contextual review/zero-shot records):*
- **G1 (Multi-Day):** **1 / 19 studies PASS** (5.3% — LADH only, with 9 labeled days offline; **18 / 19 = 94.7% FAIL**).
- **G3 (Rest-Calibrated → Exercise Shift Safety):** **0 / 19 studies PASS** (LADH includes state 5 inside 7 training days; MobilePhys recalibrates *inside* the post-exercise clip).
- **G4b (Noisy/Biased Wearable Labels Tested):** **0 / 19 studies PASS** (100% of supervised studies use synchronized medical oximeters/ECG or rear-camera contact PPG).

---

## 12. Separation of Label-Free Adaptation vs. Wearable-Supervised Calibration (RQ1 & RQ3)

### 12.1 Structural Comparison

| Dimension | Label-Free Self-Supervised / Optical / TTA Adaptation | Wearable-Supervised Personal Bias / Slope Calibration |
|---|---|---|
| **What gets adapted** | Camera exposure/AWB, facial ROI spatial weights, skin-tone chrominance plane, or visual encoder/normalization layers. | Scalar BPM offset (`a`), affine slope (`b`), or supervised neural fine-tuning weights mapped to external HR labels. |
| **Vulnerability to Day-1 Watch Bias** | **Zero (structurally immune).** Never consumes Watch BPM as ground truth. | **Fatal without independent anchor.** Stationary Watch bias and stationary rPPG bias produce identical observed histories (Item 395 `090f5db`). |
| **Post-Exercise / Elevated-HR Risk** | Low for optical/ROI front-ends and equivariance TTA; **high for pseudo-label MAML** when POS/pseudo-labeler degrades (MetaPhys 12.63 BPM on iPhone 11). | **Severe if calibrated at rest.** A resting offset injects systematic error when state bias flips during recovery (Item 395: 5.5% >2 BPM worse; CHILL: resting neural models 15.9–27.6 BPM MAE). |
| **Illumination-Shift Risk** | Directly targets lighting via Skin-AE, NLMS, glabella/nasal/malar ROI weighting, or continual FIM-frozen TTA (PhysRAP). | **High.** Single-day lighting bias memorized as "personal bias" actively hurts future days with different lighting (`experiments/drift`: −1.44 BPM loss when bias changes daily). |
| **Drift / Forgetting Failure Mode** | Streaming gradient TTA drifts/forgets after thousands of frames (**Bi-TTA** Fig. 6b; **CoTTA** collapse in **PhysRAP**). Solved by freezing physiology weights, norm-only updates, or **label-free rollback** (**RhythmFlow WRAT**). | Requires ongoing provenance-verified Watch labels to detect drift; two-strike rollback killed 73.6% of good corrections, and CUSUM still failed 3 locked gates (Item 395). |
| **Compute & Privacy (`SOUL.md`)** | Optical/ROI/exposure front-ends run at **<5 ms on CPU**, zero stored history, trivially erasable. Deep TTA (PhysRAP/RhythmFlow) currently requires GPU (48 ms/frame on RTX 3090). | Tiny math (`O(1)`), *but* stores sensitive historical paired physiological logs requiring encryption, exclusion from backups, and provenance verification (`docs/webcam-learning.md`). |

### 12.2 Minimum Supervised Calibration Budget Required to Beat Zero-Shot Safely (RQ3)

Synthesizing Item 395 (`090f5db`), `experiments/drift/README.md`, `docs/calibration-pilot.md`, **MetaPhys**, **MobilePhys**, **LADH**, and **CHILL**, **no single-day or single-state wearable calibration meets safety gates**. Before any wearable-supervised calibration can plausibly beat strong zero-shot rPPG (POS / Pulse v0.4) without harming exercise or lighting shifts, the evidence defines **five hard minimum requirements**:

1. **Precondition — Measure Whether Persistent Personal Bias Exists First:** As `090f5db` notes, Pulse v0.4 already achieves **1.09 BPM average error** on its 35 independent original videos, and on **CHILL** raw zero-shot POS achieves **1.09 BPM MAE** across dark light and post-exercise. In `experiments/drift`, when true personal bias SD is 2 BPM (rather than 4 BPM), even the locked CUSUM guard gains only **+0.21 BPM** and rolls back 10.5% of good corrections. **If zero-shot rPPG's cross-day persistent personal bias SD is <2–3 BPM, supervised BPM offset calibration has negative expected value.**
2. **Minimum Distinct Calendar Days:** At least **≥3 distinct calendar days** for shrunk offset estimation (`D/(D+1)` day-level shrinkage, `experiments/drift`), and **7+ days** for full multi-state neural adaptation (**LADH**). Counting multiple windows from Day 1 as independent samples (`by_windows` or MobilePhys's 18 s clip) severely under-shrinks and memorizes day-1 lighting/posture.
3. **Minimum Distinct Physiological States (HR Dynamic Range):** At least **≥2 distinct physiological states per calibration day**—specifically **seated steady-state rest AND post-exercise elevated/recovery HR** ($\Delta\text{HR} \ge 15\text{–}20\text{ BPM}$)—so calibration never extrapolates a resting-only bias onto post-exercise recovery (avoiding Item 395's 5.5% >2 BPM harm and CHILL's resting-model collapse). Fitting a slope (`b`) from resting-only windows with occasional outliers actively *destroys* pulse-change tracking (`−1.25 BPM` in `experiments/drift`).
4. **Minimum Reference Quality & Provenance (Anti-Watch-Bias Gate):** Every reference label must carry (i) **provable single-window timestamp bounds** (eliminating `docs/webcam-learning.md`'s 10–30 s clock-skew ambiguity), (ii) **deduplicated measurement ID**, and (iii) **verified bias bound <2 BPM** (chest-strap ECG or finger-oximeter waveform—NOT unverified consumer wrist-PPG, whose resting error SD of ~4.5 BPM cut guard gain to +0.64 BPM and triggered 21.6% false rollbacks in `090f5db`).
5. **Minimum Lighting/Setup Coverage & Reset Boundary:** Calibration must either span the user's real ambient lighting conditions (day/evening/artificial) **or** automatically pause/reset on illumination/camera/AE change—because hardware exposure alone shifts MAE by up to **4.4 BPM** (**MobilePhys** Table 9).

---

## 13. Scorecard of Preregistered Predictions (P1–P6)

| ID | Preregistered Prediction (Locked in `ede8807`) | Live-Verified Outcome | Verdict |
|---|---|---|---|
| **P1** | ≥75% of English/Chinese few-shot/meta/TTA studies fail **G1** (same-session splits only). | **18 of 19 distinct studies (94.7%)** fail G1; only LADH tests multi-day disjoint splits (and uses 9 labeled days offline). Even MobilePhys recalibrates inside each 60 s trial! | **SUPPORTED** |
| **P2** | ≥80% of supervised adaptation uses clean ECG/PPG; **zero** test biased day-1 consumer smartwatch labels (**G4b**). | **100%** of supervised studies use synchronized medical PPG/ECG or rear-camera fingertip PPG; **0 of 19 studies** test biased/delayed day-1 smartwatch labels. | **SUPPORTED** |
| **P3** | Label-free TTA passes **G4a** and avoids resting-offset exercise bias, but risks collapse/drift without stabilization, resets, or gating. | Confirmed by **Bi-TTA** Fig. 6b (5,000–6,000 sample decay w/o RS), **PhysRAP** Table 1 (CoTTA collapses 0.58→6.96 MAE), **CiCi/GAP** (TENT/SAR worsen zero-shot), and **MobilePhys** (POS-MetaPhys collapses to 12.63 MAE on iPhone post-exercise). | **SUPPORTED** |
| **P4** | Supervised resting few-shot adaptation omits exercise tests or degrades under elevated HR. | Confirmed: most studies omit **G3**; MobilePhys only passes post-exercise by recalibrating *inside* the post-exercise clip; Dual-TL's worst scenario is Exercise (13.66 RMSE); CHILL shows resting-trained neural models collapse to 15.9–27.6 MAE on HighHR while zero-shot POS stays 1.52–1.68 MAE. | **SUPPORTED** |
| **P5** | Chinese individualized studies focus on label-free facial-optics/ROI/lighting front-ends (**G4a**/**G7**), lacking **G1**/**G3**. | Confirmed across `AOS240433`, `jig.230428`, `OPE2021`, Duan et al. (2023), Skin-AE (2024), and Li et al. (2026): all 6 deliver label-free edge-feasible optical/ROI primitives; **0 of 6** test multi-day or exercise-shift splits. | **SUPPORTED** |
| **P6** | Zero studies prove single-day single-state wearable calibration beats strong zero-shot across days/lighting/exercise; minimum supervised budget needs multi-state + multi-day verified refs. | Confirmed across all 23 verified records: **0 studies** support day-1 resting smartwatch calibration. Label-free optical/ROI adaptation + measuring real multi-day persistence first dominate wearable-offset calibration. | **SUPPORTED** |

---

## 14. Concrete Architectural Recommendations for MirrXor (RQ5)

Aligned with `SOUL.md` (*low-cost personal calibration, participant control of recordings, separate consent for research sharing*) and Item 395 (`090f5db`):

1. **Keep Wearable-Supervised `Personalize` Paused — Do Not Build Another Offset Guard:** The bilingual literature confirms Item 395's negative result was not an unlucky threshold bug. No published paper validates day-1 smartwatch-supervised BPM bias calibration across days, lighting, or post-exercise recovery. Reopening wearable-supervised personalization before (a) proving timestamp/source provenance and (b) measuring real multi-day persistent bias SD on MacBook cameras (>3 BPM across ≥3 days in both rest and post-exercise states) is not justified.
2. **Pivot "Low-Cost Personal Calibration" to Label-Free Optical, Exposure & Multi-ROI Self-Adaptation (Zero Watch Bias, CPU-Feasible):**
   - **Priority 1 — Skin-Guided Exposure / Camera Optical Lock (inspired by MobilePhys Table 9 & SUSTech Skin-AE `DOI:10.1109/EMBC53108.2024.10781984`):** Lock or skin-brightness-regulate webcam exposure/AWB during capture sessions. Zero personal labels, zero stored personal data, immediate multi-BPM gain in mixed lighting.
   - **Priority 2 — Per-Frame Symmetric & Anatomical Multi-ROI Quality Weighting (inspired by Li et al. 2026 `npj Cardiovasc. Health`, Duan et al. 2023 `Physiol. Meas.`, and `AOS240433`):** Replace fixed or whole-face averaging with per-frame quality-weighted fusion across lighting-robust anatomical sub-ROIs (**glabella, nasal dorsum, symmetric malar/cheek patches**), dynamically discarding shadowed/occluded/high-motion half-ROIs via spectral SNR and skin-pixel clustering. Runs locally on CPU, resets cleanly every session, and cannot inject post-exercise BPM bias.
   - **Priority 3 — Physics-Grounded Equivariance & Cross-ROI Rollback Gating (inspired by RhythmFlow WRAT `arXiv:2612.38131` & PhysRAP `arXiv:2510.01282`):** If MirrXor later explores lightweight neural test-time adaptation (e.g., adapting only normalization statistics on a small local model), enforce three hard safety invariants from the literature: (i) **freeze physiology-critical backbone weights** (never unrestricted full-model streaming updates), (ii) use **temporal-rescaling equivariance** (not brittle POS pseudo-labels or classification entropy), and (iii) require a **label-free cross-ROI/cross-view agreement rollback gate** that instantly reverts to frozen zero-shot weights if spatial agreement drops.
3. **If Supervised Multi-Day Persistence Is Tested Later (Separate Consented Research Protocol):** Follow `docs/calibration-pilot.md`'s 10-day prospective design (or institutional access to **LADH** `arXiv:2506.09718` for offline verification) using **strictly chronological future-day splits**, **both rest and post-exercise blocks per day**, **synchronized contact PPG/ECG timestamps (never unverified Apple Watch samples)**, and mandatory head-to-head controls against **frozen zero-shot POS / Pulse v0.4** and a **personal resting median**.

---

## 15. Live-Verified Bibliography

### English & International Primary Sources
1. Lee, E., Chen, E., & Lee, C.-Y. (2020). *Meta-rPPG: Remote Heart Rate Estimation Using a Transductive Meta-Learner*. ECCV 2020. [arXiv:2007.06786](https://arxiv.org/abs/2007.06786)
2. Liu, X., Jiang, Z., Fromm, J., Xu, X., Patel, S., & McDuff, D. (2021). *MetaPhys: Few-Shot Adaptation for Non-Contact Physiological Measurement*. ACM CHIL 2021. [arXiv:2010.01773](https://arxiv.org/abs/2010.01773) · [DOI 10.1145/3450439.3451870](https://doi.org/10.1145/3450439.3451870)
3. Liu, X., Wang, Y., Xie, S., Zhang, X., Ma, Z., McDuff, D., & Patel, S. (2022). *MobilePhys: Personalized Mobile Camera-Based Contactless Physiological Sensing*. Proc. ACM IMWUT, 6(1). [arXiv:2201.04039](https://arxiv.org/abs/2201.04039) · [DOI 10.1145/3517225](https://doi.org/10.1145/3517225)
4. Qian, W., Guo, D., Li, K., Tian, X., & Wang, M. (2023/2024). *Dual-path TokenLearner for Remote Photoplethysmography-based Physiological Measurement with Facial Videos* (Dual-TL). IEEE TCSS. [arXiv:2308.07771](https://arxiv.org/abs/2308.07771)
5. Speth, J., Vance, N., Flynn, P., & Czajka, A. (2024). *SiNC+: Adaptive Camera-Based Vitals with Unsupervised Learning of Periodic Signals*. [arXiv:2404.13449](https://arxiv.org/abs/2404.13449)
6. Huang, P.-K., Chen, T.-H., Chan, Y.-T., Chen, K.-W., & Hsu, C.-T. (2024/2026). *Fully Test-Time rPPG Estimation via Synthetic Signal-Guided Feature Learning*. Pattern Recognition. [arXiv:2407.13322](https://arxiv.org/abs/2407.13322)
7. Li, H., Lu, H., & Chen, Y.-C. (2024). *Bi-TTA: Bidirectional Test-Time Adapter for Remote Physiological Measurement*. ECCV 2024. [arXiv:2409.17316](https://arxiv.org/abs/2409.17316)
8. Acharya, B., Saakyan, W., Hammer, B., & Drimalla, H. (2025). *Generalization of Video-Based Heart Rate Estimation Methods To Low Illumination and Elevated Heart Rates* (CHILL). [arXiv:2503.11697](https://arxiv.org/abs/2503.11697)
9. Ma, X., Tang, J., Jiang, Z., Cheng, S., Shi, Y., Li, D., Liu, X., McDuff, D., Liu, X., & Wang, Y. (2025). *Non-Contact Health Monitoring During Daily Personal Care Routines* (LADH). IEEE BSN 2025. [arXiv:2506.09718](https://arxiv.org/abs/2506.09718)
10. Wang, J., Yang, X., Lu, H., He, D., & Wu, K. (2025). *Align the GAP: Prior-based Unified Multi-Task Remote Physiological Measurement Framework For Domain Generalization and Personalization*. [arXiv:2506.16160](https://arxiv.org/abs/2506.16160)
11. Yang, X., Wang, J., Fan, Y., Liu, C., Su, H., Guo, W., Yu, Z., He, D., & Wu, K. (2025). *Not Only Consistency: Enhance Test-Time Adaptation with Spatio-temporal Inconsistency for Remote Physiological Measurement* (CiCi). [arXiv:2507.07908](https://arxiv.org/abs/2507.07908)
12. Chu, S., Shi, J., Cheng, X., Chen, H., Liu, X., Xu, J., & Zhao, G. (2025). *To Remember, To Adapt, To Preempt: A Stable Continual Test-Time Adaptation Framework for Remote Physiological Measurement in Dynamic Domain Shifts* (PhysRAP). [arXiv:2510.01282](https://arxiv.org/abs/2510.01282)
13. Wang, W., Xu, Q., Xu, X., Li, S., & Huang, F. (2025). *Robust Federated Video-based Remote Physiological Measurement for Heterogeneous Multi-source Data* (FedGRC). IEEE JBHI. [PMID:41396744](https://pubmed.ncbi.nlm.nih.gov/41396744/) · [DOI 10.1109/JBHI.2025.3643851](https://doi.org/10.1109/JBHI.2025.3643851)
14. Hassan Zadeh, N., MacDonald, B., Ho, T. K. K., & Armanfard, N. (2026/2027). *RhythmFlow: Adaptive and Uncertainty-Aware Remote Photoplethysmography with Flow Matching* (WRAT). WACV 2027. [arXiv:2612.38131](https://arxiv.org/abs/2612.38131)

### Chinese-Language & Chinese-Authored Individualized Facial-Optics / Adaptation Sources
15. 陈森路, 刘育梁, 徐团伟 (2021). 基于自适应感兴趣区域的视频心率测量. 《光学精密工程》 (*Optics and Precision Engineering*), 29(7): 1740–1749.
16. Duan, Y., He, C., & Zhou, M. (2023). *Anti-motion imaging photoplethysmography via self-adaptive multi-ROI tracking and selection*. Physiological Measurement. [PMID:37882346](https://pubmed.ncbi.nlm.nih.gov/37882346/) · [DOI 10.1088/1361-6579/ad071f](https://doi.org/10.1088/1361-6579/ad071f)
17. 黄漫萍, 彭力, 韩鹏, 骆开庆, 刘冬梅, 陈淼, 邱健 (2024). 基于聚类和自适应滤波的成像式心率检测方法. 《光学学报》 (*Acta Optica Sinica*), 44(9): 0917002. [DOI 10.3788/AOS240433](https://doi.org/10.3788/AOS240433)
18. 成娟, 殷辰楚, 宋仁成, 付静, 刘羽 (2024). 非规律运动伪迹干扰鲁棒的人脸视频心率检测. 《中国图象图形学报》 (*Journal of Image and Graphics*), 29(7): 2024–2034. [Journal page](http://www.cjig.cn/zh/article/doi/10.11834/jig.230428/) · [DOI 10.11834/jig.230428](https://doi.org/10.11834/jig.230428)
19. Yi, S., Yu, D., Zhu, Y., & Wang, W. (2024). *Illumination-robust Camera-PPG via Skin-Guided Auto-Exposure* (Skin-AE). IEEE EMBC 2024. [PMID:40039522](https://pubmed.ncbi.nlm.nih.gov/40039522/) · [DOI 10.1109/EMBC53108.2024.10781984](https://doi.org/10.1109/EMBC53108.2024.10781984)
20. Guan, S., Lyu, Y., Li, Y., Xia, C., Qi, L., & Xu, L. (2025). 基于面部视频的非接触式心率测量的深度学习方法综述 (*A review of deep learning methods for non-contact heart rate measurement based on facial videos*). 《生物医学工程学杂志》 (*Journal of Biomedical Engineering*), 42(1). [PMID:40000193](https://pubmed.ncbi.nlm.nih.gov/40000193/) · [DOI 10.7507/1001-5515.202405057](https://doi.org/10.7507/1001-5515.202405057)
21. Sui, S., Wang, Y., & Geng, M. (2026). 基于频率调控与多尺度时空建模的远程心率估计方法（译） (*Frequency-regulated and multi-scale spatio-temporal modeling-based remote heart rate estimation method*). 《生物医学工程学杂志》 (*Journal of Biomedical Engineering*). [PMID:41760213](https://pubmed.ncbi.nlm.nih.gov/41760213/) · [DOI 10.7507/1001-5515.202508072](https://doi.org/10.7507/1001-5515.202508072)
22. Li, S., Elgendi, M., Zhu, Y., Lam, E. Y., & Menon, C. (2026). *Lighting effects on optimal facial regions for remote heart rate measurement*. npj Cardiovascular Health. [PMID:42332009](https://pubmed.ncbi.nlm.nih.gov/42332009/) · [DOI 10.1038/s44325-026-00140-7](https://doi.org/10.1038/s44325-026-00140-7)
23. Shao, D., Peng, Y., Yi, S., Wang, H., & Gao, S. (2026). *Progressive hierarchical attention and frequency-domain decoupled physiological loss for unsupervised remote photoplethysmography*. Physiological Measurement. [PMID:42790515](https://pubmed.ncbi.nlm.nih.gov/42790515/) · [DOI 10.1088/1361-6579/aeac9a](https://doi.org/10.1088/1361-6579/aeac9a)
