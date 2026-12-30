# Bilingual Systematic Evidence Review: Webcam Blink Rate, Incomplete Blinks, Blink Duration, and PERCLOS for Acute Visual Fatigue, Drowsiness, and Attentional Lapses
# 双语系统证据综述：基于消费级 30 fps 摄像头的眨眼频率、不完全眨眼、眨眼持续时间与 PERCLOS 评估急性视疲劳、嗜睡及注意力失误

> **Status:** `PREREGISTERED (PRE-SEARCH)`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-ocular-fatigue-evidence` (based on `origin/main` at `adadbb6`)
> **Protocol Lock:** This preregistration was authored, committed, and pushed **before any web or literature search** was executed. All research questions, inclusion/exclusion criteria, instrument-vs-questionnaire rubric, confounder audit checklist, falsifiable Go / Conditional-Go / No-Go gates, and quantitative pre-search predictions below are locked prior to evidence retrieval and will be preserved verbatim in the final review.

---

## 1. Locked Before the Search (Preregistration / 检索前锁定方案)

### 1.1 Decision Context (MirrXor Hardware & Passive-Capture Scope)

MirrXor already runs a passive **30 fps RGB MacBook webcam** (and browser `getUserMedia` camera) during desk work. Because no additional sensor hardware is required, ocular cues extracted from the same video stream are an appealing candidate wellness/ergonomics feature. However, two distinct failure modes threaten real-world validity:

1. **Measurement validity at 30 fps RGB:** Whether standard 30 fps webcam facial-landmark / Eye Aspect Ratio (EAR) or CNN eye-state trackers accurately capture spontaneous blink rate (SBR), incomplete blink fraction (IBF), blink duration (BD), and Percentage of Eyelid Closure over the Pupil over Time (PERCLOS) compared with objective ocular instruments (EOG, $\ge 120\text{ Hz}$ IR eye-tracking, high-speed video).
2. **Construct validity (Drowsiness vs. Visual Fatigue vs. Cognitive Load):** Whether each ocular cue reliably tracks *acute drowsiness / attentional lapse* and/or *acute digital visual fatigue (asthenopia / computer vision syndrome)* when validated against **objective instruments** (PVT reaction-time lapses, EEG alpha/theta, CFF, accommodative lag/microfluctuations, TBUT/NIBUT, driving-simulator lane deviation) rather than purely subjective self-report scales (KSS, SSS, VAS, CVS-Q) or acted drowsiness videos.

This review evaluates four candidate passive ocular metrics:
- **M1 — Spontaneous Blink Rate (SBR, blinks/min / 自发瞬目频率)**
- **M2 — Incomplete Blink Fraction (IBF, % partial closures / 不完全瞬目比例)**
- **M3 — Blink Duration / Slow Eye Closure Duration (BD, ms / 瞬目持续时间)**
- **M4 — PERCLOS (P80 / P70, % time eyes $\ge 80\%$ or $\ge 70\%$ closed over a 1–3 min window / 眼睑闭合时间百分比)**

Across two distinct target constructs:
- **Target A — Acute Drowsiness, Sleepiness & Attentional Lapse (嗜睡、困倦与注意力失误)**
- **Target B — Acute Digital Visual Fatigue / Asthenopia & Ocular-Surface Strain (急性视疲劳、视屏终端眼部疲劳与眼表干燥)**

---

### 1.2 Preregistered Research Questions (预注册研究问题)

1. **Q1 — 30 fps RGB Webcam Measurement Fidelity vs. Objective Ocular Instruments (30 fps 摄像头测量效度):**
   When a standard 30 fps consumer RGB webcam (landmark/EAR or lightweight vision model) measures SBR, IBF, BD, and PERCLOS, what is its validated agreement (F1/sensitivity/precision, MAE, ICC, Pearson $r$, Bland–Altman LoA) against simultaneous **EOG**, **high-speed IR eye-trackers ($\ge 120\text{–}1000\text{ Hz}$)**, or **high-speed video ($\ge 120\text{–}240\text{ fps}$)**? Specifically, what fundamental temporal-quantization ($\Delta t = 33.33\text{ ms}$) and spatial-resolution errors bound each of the four metrics at 30 fps (and under dim-room VFR frame-rate drops to 15–24 fps)?

2. **Q2 — Objective Instrument Validation vs. Subjective Questionnaire Validation (客观仪器效度 vs. 主观量表效度):**
   How strongly do SBR, IBF, BD, and PERCLOS track:
   - **Target A (Drowsiness / Attentional Lapse):** against objective **PVT lapses / RT**, **EEG alpha/theta power or microsleeps**, and objective driving-performance metrics versus subjective **KSS / SSS / VAS**?
   - **Target B (Acute Visual Fatigue / Asthenopia):** against objective **Critical Flicker Fusion (CFF)**, **accommodative amplitude / microfluctuations / near point of convergence (NPC)**, and **tear-film breakup time (TBUT / NIBUT)** versus subjective **VAS / CVS-Q / OSDI**?
   Does separating objective-instrument benchmarks from subjective-questionnaire or acted-video studies materially change the conclusion?

3. **Q3 — Bilingual English & Chinese Evidence (英文与中文人类工效学、眼科、驾驶监测及中医视疲劳证据):**
   What do peer-reviewed English (PubMed/ophthalmology, IEEE, ACM CHI/UbiComp, human factors/sleep science) and Chinese (《中华眼科杂志》《国际眼科杂志》《眼科新进展》《中国中医眼科杂志》《人类工效学》《航天医学与医学工程》《生物医学工程学杂志》《中国生物医学工程学报》等) studies show about:
   - Blink-rate suppression vs. incomplete blinks during VDT/screen reading and dry-eye disease (干眼/视疲劳/视频终端综合征);
   - PERCLOS and blink duration in Chinese driving-fatigue, aviation/human-factors, and desk-ergonomics validations using simultaneous EOG/EEG/PVT/CFF;
   - Traditional Chinese Medicine (TCM) eye-strain / *gan-lao* / *shi-pi-lao* (中医视疲劳、目涩、肝肾阴虚) studies — specifically auditing whether they use objective ocular/neurophysiological instruments or rely solely on symptom questionnaires.

4. **Q4 — Confounder Sensitivity & MirrXor Product Verdict (混杂因素审计与 MirrXor 产品决策):**
   How severely do real-world desk confounders — eyeglasses glare/frames, dry-eye & cognitive screen-reading blink suppression, ethnic eyelid morphology (epicanthic fold / palpebral fissure height) & dark-room 30 fps/VFR EAR bias, head pose / downward laptop-screen gaze geometry, and cross-person vs. within-person baselines — degrade each metric? Based on the locked gates below, issue a metric-by-metric and construct-by-construct **Go / Conditional-Go / No-Go** verdict for MirrXor on a 30 fps MacBook webcam.

---

### 1.3 Inclusion & Exclusion Criteria (纳入与排除标准)

#### Inclusion Criteria
- Live-verified peer-reviewed journal papers, major conferences (IEEE CVPR/ICCV/T-ITS/T-BME/EMBC, ACM CHI/UbiComp/ETRA, *Sleep*, *Human Factors*, *Accident Analysis & Prevention*, *IOVS*, *Cornea*, *Ocular Surface*, *Ophthalmic & Physiological Optics*, *Clinical & Experimental Optometry*), technical reports from recognized standards/safety agencies (NHTSA, FHWA, ISO), and indexed Chinese peer-reviewed journals (CNKI / Wanfang / PubMed / CSCD / Chinese Core journals).
- Every included primary claim must have a live-verified bibliographic record (DOI, PMID/PMCID, IEEE Xplore, ACM DL, NHTSA/FHWA report ID, or verified Chinese journal volume/issue/page/CNKI-accessible record) retrieved during this sprint.
- Studies reporting quantitative performance metrics (correlation $r/\rho$, AUC/AUROC, sensitivity/specificity/F1, MAE/RMSE, Bland–Altman LoA, effect size $d/\eta^2$, or statistically tested within-subject changes) for at least one of M1–M4 against an explicitly identified reference instrument or validated scale.

#### Exclusion Criteria
- Unverified citations, broken/unresolvable references, blog posts, marketing whitepapers, or vendor accuracy claims without peer-reviewed methods.
- Studies with undisclosed train/test subject leakage (random frame-level or clip-level splits across the same participants) are **flagged and excluded from out-of-subject gate qualification** (they may be cited only in a leakage/methodology audit table).
- Purely acted drowsiness videos (e.g., participants pretending to yawn or close eyes on cue) without physiological sleep deprivation or objective vigilance/neurophysiological ground truth are **excluded from construct-validity gate qualification**.
- Zero local video/dataset downloads, zero model training, zero heavy compute.

---

### 1.4 Strict Instrument-vs-Questionnaire Evidence Rubric (严格的客观仪器与主观量表分级标准)

To prevent subjective self-report bias or acted-dataset inflation from masquerading as physiological validity, every included study will be classified into one of four non-interchangeable tiers:

| Evidence Tier | Reference Modality | What It Can Establish | Gate Eligibility |
|---|---|---|---|
| **Tier 1A — Direct Ocular Measurement Ground Truth** | Simultaneous **EOG**, **high-speed IR eye-tracker ($\ge 120\text{–}1000\text{ Hz}$)**, or **high-speed video ($\ge 120\text{–}240\text{ fps}$)** / clinician-scored high-speed slit-lamp/keratography | Hardware/algorithm measurement accuracy of 30 fps RGB webcam SBR, IBF, BD, and PERCLOS | **Required** for Measurement Validity Gate |
| **Tier 1B — Objective Fatigue, Vigilance & Visual-Strain Instruments** | **PVT** (reaction time, lapses $\ge 500\text{ ms}$), **EEG** (alpha/theta power, microsleeps), **objective driving performance** (lane departures / SDLP), **CFF** (Critical Flicker Fusion), **objective accommodation** (accommodative lag, microfluctuations, NPC), **objective tear-film / ocular surface** (NIBUT/TBUT, tear meniscus, corneal staining) | Physiological & behavioral construct validity for drowsiness/lapse (Target A) and acute visual fatigue/ocular surface strain (Target B) | **Required** for Construct Validity Gate (**GO** or **CONDITIONAL-GO** requires Tier 1B support) |
| **Tier 2 — Validated Subjective Scales Only** | **KSS**, **SSS**, **VAS** (visual fatigue / eye discomfort), **CVS-Q**, **OSDI**, **NASA-TLX**, Chinese visual-fatigue / TCM symptom questionnaires (视疲劳量表 / 中医证候积分) | Perceived discomfort/sleepiness correlation; **cannot** stand alone to validate objective physiological fatigue or vigilance lapse | Supporting context **only**; **cannot** independently pass Go or Conditional-Go |
| **Tier 3 — Acted, Self-Labeled, or Subject-Leaky Benchmarks** | Acted drowsiness datasets (e.g., NTHU-DDD, YawDD), retrospective self-rated clips without PVT/EEG/EOG, or random frame-split ML papers with subject leakage | Algorithmic upper-bound artifacts & failure-mode diagnosis only | **Disqualified** from passing any Go or Conditional-Go gate |

---

### 1.5 Explicit Confounder Audit Checklist (必须显式审计的混杂因素)

Every metric (M1–M4) must be explicitly audited against six mandatory desk-environment confounders:

1. **C1 — Eyeglasses Glare, Frames & Prescription Lenses (眼镜反光、镜框遮挡与屈光畸变):** Screen reflections on spectacles, thick upper rims obscuring eyelid crease, blue-light/anti-reflective coating reflections, and high-power lens magnification/minification affecting EAR landmark stability.
2. **C2 — Dry-Eye Disease (DED/MGD) & Cognitive Screen-Reading Blink Suppression Paradox (干眼症与专注阅读导致的眨眼抑制悖论):** Concentrated reading/coding on a screen suppresses spontaneous blink rate (often by 30–65%) while increasing incomplete blinks and destabilizing the tear film; meanwhile dry-eye irritation can subsequently *elevate* reflex blinking, and drowsiness alters blink timing differently — making raw SBR directionally ambiguous without task/context separation.
3. **C3 — Ethnic Eyelid Morphology & Dark-Room 30 fps/VFR EAR Bias (不同族群眼睑形态差异与暗光 30 fps/变帧率 EAR 偏差):** Epicanthic fold and narrower baseline palpebral fissure height (e.g., East Asian vs. Caucasian anatomical norms) shift raw EAR thresholds downward, causing false-positive "closed eye" / inflated PERCLOS under fixed EAR thresholds; dim ambient lighting further degrades landmark contrast, introduces motion blur, and triggers MacBook/webcam auto-exposure frame-rate drops (30 fps $\to$ 15–24 fps VFR).
4. **C4 — Head Pose & Downward Laptop-Screen Gaze Geometry (头部姿态与笔记本低头俯视几何角度):** Laptop webcams sit at the top bezel while users gaze downward at the lower two-thirds of the display or keyboard; downward gaze naturally lowers the upper eyelid (palpebral fissure narrowing), mimicking partial eye closure, artificially inflating PERCLOS and incomplete-blink rates, and degrading landmark accuracy under pitch/yaw $> 15^\circ\text{–}20^\circ$.
5. **C5 — Cross-Person vs. Within-Person Baseline Variance (跨个体基线差异 vs. 个体内基线校准):** Resting spontaneous blink rate (~5–30 blinks/min), resting EAR (~0.18–0.38), and baseline blink duration vary widely across healthy individuals; static cross-person thresholds fail without individualized per-user open/closed eye calibration and within-person baseline normalization.
6. **C6 — 30 fps Temporal Quantization of Blink Kinematics (30 fps 时间量化误差):** At 30 fps ($\Delta t = 33.33\text{ ms}$; or $50\text{–}66.7\text{ ms}$ under dim-room VFR), a normal spontaneous blink (total duration $\sim 100\text{–}400\text{ ms}$; closing phase $\sim 60\text{–}100\text{ ms}$; minimum-aperture trough $\sim 15\text{–}50\text{ ms}$) spans only 3–12 frames, potentially aliasing peak closure amplitude (distorting incomplete-blink classification) and introducing $\pm 33\text{–}67\text{ ms}$ boundary error on blink duration.

---

### 1.6 Falsifiable Go / Conditional-Go / No-Go Gates (可证伪的决策门槛)

Decisions are evaluated **separately for each metric (M1–M4) $\times$ construct (Target A: Drowsiness/Attentional Lapse; Target B: Acute Visual Fatigue/Asthenopia)** on a standard **30 fps MacBook RGB webcam** without IR illuminators or external sensors.

#### Gate 1 — **GO** (Default-On Passive Metric on Standard 30 fps MacBook Webcam)
*All* of the following must be met by live-verified **Tier 1A + Tier 1B** evidence:
1. **30 fps Measurement Fidelity (Tier 1A):** Out-of-subject webcam-vs-EOG/high-speed-IR agreement reaches:
   - Blink detection $F_1 \ge 0.90$ (SBR MAE $\le 2\text{ blinks/min}$);
   - Blink duration MAE $\le 30\text{ ms}$ (or $r \ge 0.85$);
   - Incomplete blink classification $F_1 \ge 0.80$ (if M2);
   - PERCLOS MAE $\le 3\text{ percentage points}$ or $r \ge 0.85$ (if M4).
2. **Objective Construct Validity (Tier 1B):** Replicated across $\ge 2$ independent subject-disjoint studies with objective ground truth (PVT lapses / EEG alpha-theta for Target A; CFF / accommodation / NIBUT for Target B) achieving meaningful effect size ($|r| \ge 0.50$, or AUROC $\ge 0.80$ for lapse/fatigue detection, or consistent directional sensitivity across desk/screen contexts).
3. **Confounder Resilience:** Performance holds (degradation $\le 15\%$ or mitigated without manual recalibration) across eyeglasses wearers, diverse eyelid morphologies, normal laptop gaze pitch ($-10^\circ$ to $-25^\circ$), and indoor lighting ($\ge 100\text{ lux}$).

#### Gate 2 — **CONDITIONAL-GO** (Strictly Gated, Personalized, Quality-Abstaining Feature / Behavioral Ergonomics Prompt)
Triggered when Gate 1 fails, **provided all** of the following hold in **Tier 1A + Tier 1B** evidence:
1. **30 fps Measurement Feasibility with Calibration/Gating (Tier 1A):** Under explicit quality gating (good illumination, frontal/near-frontal head pose $|\text{yaw}| \le 15^\circ\text{–}20^\circ$, gaze-pitch compensation or calibration, glasses-glare abstention, and **per-user open/closed eye baseline calibration**), the 30 fps metric achieves usable fidelity (e.g., SBR $F_1 \ge 0.85$, or prolonged eye closure / PERCLOS detection AUROC $\ge 0.75\text{–}0.80$ against EOG/IR).
2. **Objective Construct Link (Tier 1B) with Explicit Claim Narrowing:** Tier 1B evidence confirms a reliable **within-person** relationship under narrow, non-diagnostic claims (e.g., prolonged eyelid closure / elevated PERCLOS flagging *severe drowsiness / microsleep risk*, or low blink rate during sustained screen sessions flagging *dry-eye / screen-stare ergonomic break reminders* rather than claiming clinical diagnosis of "visual fatigue" or "mental fatigue").
3. **Mandatory Guardrails Specified:** The feature requires within-person baseline calibration, active SQI/pose/glare/low-FPS abstention, honest non-diagnostic UX framing, and cannot rely on fixed cross-person EAR thresholds.

#### Gate 3 — **NO-GO** (Do Not Ship as a 30 fps Webcam Visual-Fatigue / Drowsiness Metric)
Triggered if **any** of the following holds:
1. **Measurement Breakdown at 30 fps (Tier 1A):** 30 fps RGB sampling/landmarking cannot reliably distinguish the metric from noise/confounders against EOG or high-speed IR (e.g., incomplete blink amplitude or fine blink-duration changes lost to $33.3\text{ ms}$ frame aliasing and downward-gaze geometry, $F_1 < 0.70$ or $r < 0.60$ even after calibration).
2. **Objective Construct Failure or Directional Confounding (Tier 1B):** Validated against objective instruments (PVT, EEG, CFF, accommodation), the metric shows weak, inconsistent, or directionally inverted responses across tasks (e.g., $|r| < 0.35$ or AUROC $< 0.65$, or cognitive-load suppression completely confounds fatigue directionality so the signal cannot separate "focused reading" from "visual fatigue").
3. **Subjective-Only / Acted-Only Evidence Base:** Claims rely predominantly on Tier 2 questionnaires or Tier 3 acted drowsiness datasets without Tier 1B confirmation.

---

### 1.7 Quantitative Pre-Search Predictions (预注册定量预测 — 检索前锁定)

These eight predictions are locked **before searching** and will be scored honestly (**Confirmed / Partially Confirmed / Falsified**) after evidence synthesis:

- **Prediction P1 (30 fps Measurement Hierarchy — Tier 1A):**
  Against simultaneous EOG or $\ge 120\text{ Hz}$ IR eye-tracking, a 30 fps RGB webcam will achieve high accuracy for **complete spontaneous blink counting (SBR)** under frontal, well-lit, no-glasses conditions ($F_1 \approx 0.85\text{–}0.95$), moderate accuracy for **prolonged eye closures / PERCLOS** ($r \approx 0.70\text{–}0.88$ only *after* per-person calibration, dropping sharply under fixed thresholds), poor-to-moderate accuracy for **millisecond blink duration** (MAE $\ge 30\text{–}60\text{ ms}$ due to $\Delta t = 33.3\text{ ms}$ quantization and ambiguous onset/offset), and **poor accuracy for incomplete blink fraction (IBF)** (sensitivity/F1 $< 0.70$ at 30 fps because partial eyelid excursions and brief $< 50\text{ ms}$ troughs are aliased and confounded by downward gaze).

- **Prediction P2 (PERCLOS vs. PVT / EEG for Drowsiness — Target A):**
  **PERCLOS (P80)** and **prolonged blink duration (>300–500 ms)** will be the strongest ocular predictors of **objective drowsiness and PVT attentional lapses** in Tier 1B sleep-deprivation and driving-simulator studies (typical within-subject $r \approx 0.55\text{–}0.85$ with PVT lapses / EEG theta-alpha when measured by IR/EOG), *but* PERCLOS exhibits a **late-onset floor effect** (near 0% during mild-to-moderate fatigue, rising sharply only near severe sleepiness / KSS $\ge 7$ / imminent microsleeps), limiting its sensitivity for subtle daytime office fatigue.

- **Prediction P3 (Spontaneous Blink Rate Paradox — Target A & Target B):**
  **Spontaneous blink rate (SBR)** will fail as a standalone fatigue metric because of a severe directional paradox: during screen reading / cognitively demanding desk tasks, SBR **drops by 40–65%** compared to resting conversation (triggering tear-film evaporation and ocular discomfort), whereas during monotony/sleep deprivation or compensatory dry-eye irritation, SBR can either **increase** or behave non-monotonically across subjects — yielding weak or inconsistent cross-study correlations ($|r| < 0.35$) with both PVT lapses and objective visual fatigue (CFF/accommodation).

- **Prediction P4 (Incomplete Blink Fraction — Strong Ophthalmology Mechanism, Weak 30 fps Capture):**
  Ophthalmology literature (Tier 1A/1B with high-speed video, keratography, or EOG) will confirm that **incomplete blink fraction (IBF)** is strongly associated with VDT use, dry-eye disease, shorter TBUT, and ocular-surface symptoms (often stronger than total blink rate); however, **30 fps RGB consumer webcam validation of IBF against high-speed video or clinician scoring will be scarce or fail Gate 1** due to vertical gaze-angle confounding and 33.3 ms temporal aliasing.

- **Prediction P5 (Objective Visual Fatigue Instruments vs. Subjective Questionnaires — Target B):**
  Objective visual-fatigue instruments (**CFF**, **accommodative lag/microfluctuations**, **TBUT/NIBUT**) will show substantially weaker and more variable correlations with webcam ocular cues than subjective questionnaires (**VAS**, **CVS-Q**, **KSS**) show with each other, and many HCI/TCM eye-strain studies will rely exclusively on Tier 2 subjective scales without Tier 1B physiological verification.

- **Prediction P6 (Confounder Failure Magnitude — Eyeglasses, Gaze Pitch, Ethnicity & Dim Lighting):**
  Fixed-threshold EAR algorithms (e.g., $\text{EAR} < 0.20\text{–}0.25$) will show large systematic error across confounders: (a) **downward laptop gaze pitch ($15^\circ\text{–}30^\circ$)** and **narrower East Asian palpebral fissures** will significantly lower baseline EAR and trigger false-positive closures/PERCLOS inflation without per-person calibration; (b) **eyeglasses glare/frames** will reduce blink/closure detection F1 or tracking availability by $\ge 10\text{–}25$ percentage points; (c) **dim ambient light** will degrade landmark jitter and drop MacBook/webcam frame rates to 15–20 fps.

- **Prediction P7 (Chinese & TCM Evidence Landscape):**
  Chinese peer-reviewed literature will show a sharp bimodal split: (a) strong **Tier 1A/1B** engineering, aviation/ergonomics, and ophthalmology studies (e.g., driving fatigue PERCLOS validated against EEG/EOG/PVT; ophthalmology dry-eye / VDT incomplete-blink studies validated with LipiView/Keratograph NIBUT/TBUT and CFF); contrasted with (b) **Tier 3** deep-learning driver-fatigue papers evaluated on acted datasets (NTHU-DDD, YawDD, CEW) with high reported accuracy ($95\text{–}99\%$) that does not transfer to real-world objective fatigue, and **Tier 2** TCM *shi-pi-lao* (视疲劳) clinical trials using symptom questionnaires and occasionally CFF/TBUT, with almost no webcam-ocular validation against objective instruments.

- **Prediction P8 (Pre-Search Product Verdict Prior for MirrXor on 30 fps MacBook Webcam):**
  Prior to searching, we predict:
  - **No metric achieves unconditional GO** on a standard 30 fps MacBook webcam.
  - **PERCLOS / prolonged eye closure (M4/M3-severe)** for **Target A (severe drowsiness / microsleep alert)** $\to$ **CONDITIONAL-GO** (strictly requiring per-user open/closed calibration, head-pose & gaze-pitch gating, glasses/low-light abstention, and scoped to severe drowsiness rather than mild fatigue).
  - **Spontaneous Blink Rate (M1)** as an **ergonomic "screen-stare / low-blink break reminder" proxy** (explicitly NOT a visual-fatigue or drowsiness diagnostic) $\to$ **CONDITIONAL-GO** (within-person baseline + frontal pose/lighting/glasses gating), while **NO-GO** as a direct fatigue/drowsiness score.
  - **Fine millisecond Blink Duration (M3-continuous)** and **Incomplete Blink Fraction (M2)** at 30 fps RGB $\to$ **NO-GO** on standard 30 fps laptop webcams (pending verification of whether recent 30 fps high-resolution vision models pass Tier 1A validation).

---

### 1.8 Bilingual Search Plan (中英双语检索策略)

After committing and pushing this preregistration, live web/registry searches will span:
1. **30 fps Webcam vs. EOG / High-Speed IR Measurement Validity (Tier 1A):** PubMed, IEEE Xplore, ACM DL, Google Scholar — queries on `"Eye Aspect Ratio" OR "EAR" OR webcam blink detection validation EOG OR "eye tracker" "30 fps" OR "30 Hz"`, `"PERCLOS" webcam RGB validation EOG OR infrared`, `incomplete blink webcam validation OR "high-speed"`.
2. **Drowsiness & Attentional Lapse Objective Validation (Tier 1B vs. Tier 2):** NHTSA/FHWA PERCLOS validation (Dinges, Wierwille, Grace, Abe, Jackson, Johns, Caffier, Schleicher, Wilkinson), `"PERCLOS" "PVT" lapses validation`, `blink duration EOG EEG alpha theta drowsiness PVT`, `KSS vs PVT PERCLOS`.
3. **Acute Visual Fatigue / Asthenopia / VDT / Dry Eye (Tier 1B Ophthalmology & HCI):** Rosenfield, Portello, Chu, Argilés, Hirota, Wang (incomplete blinking & LipiView/keratograph), `computer vision syndrome blink rate incomplete blink TBUT CFF accommodation`, `blink rate suppression reading cognitive load`.
4. **Confounders (Eyeglasses, Ethnicity/Eyelid Morphology, Gaze Pitch, Dim-Light VFR, Baseline Calibration):** `EAR threshold Asian eyelid morphology OR palpebral fissure`, `downward gaze EAR PERCLOS laptop webcam`, `eyeglasses glare blink detection PERCLOS accuracy`, `within-subject calibration PERCLOS blink`.
5. **Chinese Peer-Reviewed Literature (中文文献):**
   - Ophthalmology & VDT visual fatigue: `不完全瞬目 视疲劳 干眼 NIBUT OR TBUT OR LipiView`, `视频终端 视疲劳 眨眼频率 闪光融合频率 CFF 调节`.
   - Ergonomics & Driver/Aviation Fatigue: `PERCLOS 疲劳驾驶 脑电 EEG OR 眼电 EOG OR PVT 验证`, `眨眼持续时间 警觉度 脑电 人类工效学`.
   - TCM eye strain (*shi-pi-lao*): `中医 视疲劳 客观指标 闪光融合频率 OR 泪膜破裂时间 OR 眨眼`.

---

## 2. Live Evidence Synthesis (To Be Populated After Preregistration Commit)

*Locked pre-search. Live retrieval begins only after this preregistration is committed and pushed to `origin/qxlsz/sprint-ocular-fatigue-evidence`.*
