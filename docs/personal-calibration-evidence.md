# Bilingual Evidence Review · Few-Shot Personal & Within-Subject rPPG Calibration

> **Status:** PREREGISTERED — Pre-search protocol locked before running any literature search or fetching external sources.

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

- **RQ1 (Label-Free vs. Wearable-Supervised Taxonomy):** Across English and Chinese personalized rPPG literature, what structurally and empirically separates:
  1. **Label-free self-supervised / test-time adaptation (TTA)** — adapting skin-tone chrominance projections, spatial ROI weights, illumination compensation, or temporal encoder parameters from unlabeled facial video alone (immune to biased day-1 wearables), versus
  2. **Supervised few-shot / meta-learning / wearable-calibrated personalization** — updating weights or bias/slope parameters using per-subject PPG, ECG, or wearable HR labels?
- **RQ2 (Multi-Day, Lighting-Shift & Exercise-Shift Generalization):** Which English or Chinese personalized rPPG studies actually evaluate—and outperform strong zero-shot baselines—under (a) **distinct future calendar days** (≥2 days apart), (b) **illumination / camera / setup shifts**, and (c) **physiological state shifts** (rest-to-exercise or post-exercise recovery) without inducing post-exercise harm?
- **RQ3 (Minimum Supervised Calibration Budget & Failure Conditions):** For reference- or wearable-supervised personal calibration, how many distinct HR states (dynamic range), distinct calendar days, and steady-state vs. dynamic reference windows are empirically required before calibration reliably beats zero-shot without overfitting single-day lighting/posture or harming exercise/illumination shifts?
- **RQ4 (Chinese Individualized Facial-Optics & Adaptation Evidence):** What specific methods and empirical findings appear in Chinese-language and Chinese-authored individualized facial-optics / skin-tone / ROI / transfer-learning / TTA rPPG studies, and how do they score on multi-day, lighting-shift, and exercise-shift generalization?
- **RQ5 (Actionable Design Boundary for MirrXor):** Based on live-verified evidence and Item 395 (`090f5db`), which low-cost, local, participant-controlled adaptation approach (if any) warrants a future prospective protocol—and what must remain paused or rejected?

---

## 3. Preregistered Inclusion & Exclusion Criteria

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

Every included primary study will be scored against **7 locked gates** (`PASS`, `PARTIAL`, `FAIL`, or `NOT TESTED`):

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

The following falsifiable predictions are recorded before any search is executed and will be scored (`SUPPORTED`, `PARTIALLY SUPPORTED`, or `REFUTED`) in the final evidence synthesis:

- **P1 (Same-Session Split Dominance):** At least **75%** of published English and Chinese few-shot / meta-learning / TTA rPPG studies (including Meta-rPPG and Dual-TL) evaluate within-subject adaptation only on same-session or single-day video splits (`FAIL` on **G1**), leaving cross-day persistence unestablished.
- **P2 (Clean-Reference Idealization in Supervised Adaptation):** At least **80%** of supervised per-user rPPG adaptation studies rely on clean, synchronized research-grade ECG or finger-PPG waveforms during support adaptation; **zero** live-verified studies will pass **G4b** by testing systematically biased day-1 consumer smartwatch labels.
- **P3 (Label-Free TTA Safety-vs-Drift Tradeoff):** Label-free TTA / self-supervised optical adaptation studies (e.g., Bi-TTA and test-time self-supervised rPPG adaptation) will pass **G4a** (immune to day-1 wearable bias) and avoid resting-offset post-exercise bias injection, *but* will exhibit failure risks under severe motion/lighting shifts (model collapse or error accumulation during continuous adaptation) unless constrained by episodic resets, anchor regularization, or signal-quality gating.
- **P4 (Exercise-Shift Vulnerability):** Supervised few-shot adaptation calibrated on resting or narrow-HR support clips will either omit exercise/recovery tests (`NOT TESTED` on **G3**) or show degraded generalization under large HR shifts compared to multi-state calibration—corroborating Item 395's post-exercise harm.
- **P5 (Chinese Individualized Facial-Optics Focus):** Chinese-language individualized rPPG studies will concentrate on physical/optical front-end adaptation (skin-tone chrominance models, adaptive multi-ROI weighting, illumination/specular suppression, and lightweight transfer learning), providing candidate label-free optical primitives (**G4a**/**G7**), while still largely lacking multi-day prospective validation (**G1**) and post-exercise safety audits (**G3**).
- **P6 (Minimum Supervised Budget Threshold):** No live-verified study will show that a single-day, single-state wearable-supervised calibration beats strong zero-shot rPPG across later days, lighting shifts, and exercise. Credible supervised personalization will require multi-state (rest + elevated HR) and multi-day (≥3 distinct days) provenance-verified references—making **label-free optical/ROI self-adaptation** and **measuring true multi-day zero-shot personal bias** higher-value immediate paths than wearable-offset calibration.

---

## 6. Planned Bilingual Search Protocol

1. **English literature search:**
   - Named anchors: `Meta-rPPG` (Lee et al.), `MetaPhys` (Liu et al.), `Dual-TL` (rPPG dual transfer learning / personalized rPPG), `Bi-TTA` (bi-directional / bilevel test-time adaptation rPPG), `LADH` (longitudinal rPPG).
   - Broader queries: `"test-time adaptation" rPPG`, `"few-shot" personalized rPPG`, `"self-supervised" "test-time" rPPG`, `"within-subject" calibration rPPG multi-day lighting exercise`, `"personalized" rPPG meta-learning`.
2. **Chinese literature search:**
   - Queries in Chinese: `个性化 rPPG 心率 校准`, `个体化 远程光电容积脉搏波 肤色 校准`, `rPPG 测试时自适应 OR 元学习 OR 迁移学习`, `面部光学 肤色自适应 ROI 权重 非接触心率`, `跨光照 运动 非接触心率 个体校准`.
3. **Verification discipline:** Inspect abstracts, methods, dataset splits, calibration budgets (seconds/frames/days/states), baseline comparators, and reported MAE/RMSE/r values directly from primary sources; separate verified facts from unverified fields.

---

*Preregistration locked prior to search. Evidence tables, bilingual study audits, gate scorecards, prediction verdicts, and MirrXor architectural recommendations will be appended after live-source verification.*
