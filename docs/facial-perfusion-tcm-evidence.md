# Facial Perfusion, Pallor, Jaundice, and TCM *Wang-Zhen* (望诊) — Bilingual Evidence Review

> **Status: PREREGISTRATION LOCKED (pre-search).**  
> Section 1 was written, committed, and pushed to `origin/qxlsz/sprint-facial-tcm-wangzhen` before any literature search was executed for this sprint. Sections 2+ will be appended after live-source bilingual evidence collection without altering Section 1.

## 1. Preregistration (Locked Before Search)

### 1.1 Decision Record

- **Claim and gap.** Beyond heart rate (rPPG), consumer mirror and camera wellness apps frequently claim or propose reading **anemia/pallor (hemoglobin)**, **jaundice (bilirubin)**, **facial microvascular perfusion/flushing/erythema**, and **Traditional Chinese Medicine facial complexion (*wang-zhen* 望诊 / 面诊 / 五色诊)** from ordinary RGB webcams or smartphones. Existing MirrXor documentation ([china-papers.md](china-papers.md), [china-image-data.md](china-image-data.md), [reference-recorder.md](reference-recorder.md)) notes one enclosed-device Chinese anemia screening paper (TFDA-1, `bes2025.047`) and two multi-view coronary-angiography facial papers, but lacks a systematic bilingual audit separating **objective instrument/laboratory outcomes** from **practitioner visual ratings**, and lacks falsifiable gates governing whether any non-HR facial optical biomarker survives uncalibrated consumer webcam AWB, ambient lighting, makeup, and skin-tone confounders.
- **Closest rivals (null comparators).**
  - Cross-sectional anemia/Hb: demographic prior (age, sex) or prevalence base rate without a camera.
  - Cross-sectional jaundice/bilirubin: clinical visual inspection or prevalence base rate; for newborns, transcutaneous bilirubinometer (TcB).
  - Erythema/perfusion: static baseline skin color or heart-rate-only rPPG scalar.
  - TCM *wang-zhen* complexion: camera-free symptom questionnaire or fixed lightbox hardware (e.g., TFDA-1/DS01) rather than an uncalibrated consumer webcam.
- **Decision value.** A rigorous bilingual audit either identifies a narrow, physically defensible small-model target (with exact calibration/ROI/baseline prerequisites) for MirrXor's R&D roadmap, or prevents shipping scientifically invalid complexion/TCM diagnostic claims on uncalibrated consumer webcams.
- **Scope and bounds.** Pure bilingual literature, standards, and clinical evidence research only (no builds, no simulations, no participant-data downloads, no production code edits). Every included paper must be verified against a live registry, publisher, or index record (title, authors, year, DOI or URL).

### 1.2 Preregistered Research Questions

1. **Instrument vs. Practitioner-Rating Share:** Across **anemia/pallor (hemoglobin)**, **jaundice/bilirubin**, **facial erythema/microvascular perfusion/flushing**, and **TCM *wang-zhen* (望诊 / 面诊) complexion classes**, what exact share of included primary studies validate against **objective lab/instrument measurements** (Classes O1/O2) versus **practitioner/clinician consensus ratings or unverified labels** (Classes S1/S2)?
2. **Uncalibrated Webcam Survival vs. Calibration Prerequisites:** Which specific facial optical biomarker or small-model target (if any) survives **uncalibrated consumer webcam AWB, mixed ambient illumination, consumer ISP tone curves, makeup, and skin-tone variation** (Environment E3) — versus requiring a **physical color checker / enclosed lightbox** (E1/E2), a **non-facial-skin anatomical ROI** (e.g., palpebral conjunctiva, sclera, nailbed), or a **personal within-subject longitudinal / pulsatile baseline**?
3. **Confounder Magnitude:** What is the documented empirical or optical-physics magnitude of **automatic white balance (AWB) / correlated color temperature (CCT) shifts**, **ambient illuminant spectra**, **camera ISP differences**, **cosmetics/makeup**, and **baseline melanin / skin pigmentation** relative to the physiological optical signal of hemoglobin, bilirubin, microvascular perfusion/erythema, and TCM complexion classes?
4. **Chinese TCM *Wang-Zhen* (望诊 / 面诊) Audit:** In Chinese-language and Chinese-authored TCM *wang-zhen* facial computer-vision studies, what fraction use enclosed clinical imaging instruments (e.g., TFDA-1, DS01-A/B, ZBOX), what fraction report inter-rater agreement for practitioner labels, what fraction validate against objective Western laboratory/imaging endpoints, and do any demonstrate external-site or uncalibrated consumer-camera generalization?
5. **MirrXor Roadmap Ranking:** Under the falsifiable gates in §1.6, what is the explicit **Go / Conditional-Go / No-Go** ranking across all four biomarker domains (and their sub-formulations: whole-face static color vs. targeted mucosa/sclera ROI vs. within-subject longitudinal/pulsatile perfusion)?

### 1.3 Inclusion and Exclusion Criteria

- **Include (Primary Human Studies, English & Chinese):**
  1. **Anemia / Pallor / Hemoglobin:** RGB camera, smartphone, webcam, or clinical optical-box studies estimating continuous hemoglobin (Hb, g/dL or g/L) or binary anemia from facial skin, lips, palpebral conjunctiva, or multi-ROI face/tongue/nailbed captures (including conjunctiva/nailbed benchmark studies directly contextualizing why facial skin alone succeeds or fails).
  2. **Jaundice / Bilirubin:** RGB camera/smartphone studies estimating total serum bilirubin (TSB), transcutaneous bilirubin (TcB), or hyperbilirubinemia from facial skin (forehead/cheek/sternum) or ocular sclera.
  3. **Facial Microvascular Perfusion / Erythema / Flushing:** RGB camera/webcam/smartphone studies measuring spatial microvascular perfusion maps (imaging PPG / iPPG amplitude maps), facial erythema index, rosacea/erythema severity, or induced reactive flushing/hyperemia.
  4. **TCM Facial Inspection (*Wang-Zhen* 望诊 / 面诊 / 面色):** English or Chinese computer-vision / ML studies classifying TCM facial complexion categories (五色诊: 青/赤/黄/白/黑; 光泽/荣润/晦暗), TCM syndromes (证候), or clinical disease endpoints from facial photographs/video.
  5. **Confounder & Color-Calibration Benchmarks (tagged separately as Optical/Calibration Studies):** Empirical camera/color-science studies quantifying AWB, illuminant spectrum, camera ISP, makeup, or skin-pigmentation error in perceptual color space ($\Delta E^*_{ab}$, CIE $L^*a^*b^*$) or physiological biomarker units.
- **Exclude:**
  - Pure scalar heart-rate / HRV / rPPG-rate-only papers with no spatial perfusion, erythema, flushing, or complexion biomarker output.
  - Pure tongue-only (*she-zhen* 舌诊) papers with no facial capture (except when directly comparing face vs. tongue in a joint *wang-zhen* study).
  - Purely synthetic, phantom-only, or animal-only papers from the primary human count (if cited for optical physics bounds, they are segregated into a non-human physics reference note and excluded from human validation denominators).
  - Papers without a live-verifiable bibliographic record (title, authors, year, and DOI/URL).
- **Counting & Separation Rules:**
  - Count **Chinese-language papers** separately from **Chinese-authored English papers** and **non-Chinese English papers**.
  - Count **peer-reviewed journal papers**, **conference papers**, and **preprints** separately.
  - Count **reviews/meta-analyses** as secondary leads, never in the primary-study validation denominator (unless extracting primary study counts explicitly).
  - Target corpus: at least **30 live-source-verified primary human studies** spanning all four biomarker families plus calibration/confounder studies.

### 1.4 Strict Objective-Instrument vs. Practitioner-Rating Classification Rules

Every included primary human study is assigned a ground-truth class per endpoint. **Practitioner ratings (S1/S2) NEVER count as objective physiological or biochemical validation.**

| Class | Category | Definition | Counts as Objective Validation? |
|---|---|---|---|
| **O1** | Objective Gold-Standard Lab / Clinical Instrument | Venous/arterial/capillary lab hemoglobin (CBC / hematology analyzer), total serum bilirubin (TSB), laser Doppler flowmetry (LDF), laser speckle contrast imaging (LSCI), diffuse reflectance spectroscopy (DRS), calibrated narrow-band spectrophotometer/colorimeter (e.g., Mexameter MX18, Chromameter CR-400, VISIA-CR calibrated erythema), or clinical diagnostic imaging/pathology (angiography, biopsy) with stated timing | **Yes (Primary Objective)** |
| **O2** | Objective Secondary / Proxy Instrument | Point-of-care capillary device (e.g., HemoCue), transcutaneous bilirubinometer (TcB, e.g., JM-105 / BiliChek), contact PPG perfusion index, or infrared thermography (objective hardware, known calibration/skin-tone limits) | **Yes (Secondary Objective, flagged)** |
| **S1** | Structured Multi-Clinician Consensus Rating | Clinical visual erythema/rosacea scales (e.g., CEA, IGA, EASI erythema subscore) or TCM *wang-zhen* complexion/syndrome labels (五色/光泽/证候) scored by $\ge 2$ qualified clinicians/practitioners **with reported inter-rater reliability** ($\kappa$ / ICC / agreement %) | **No (Subjective Rating)** |
| **S2** | Single-Rater, Unreported-Agreement, or Circular Label | Single practitioner rating, multi-rater consensus **without reported inter-rater reliability**, patient self-report, or labels generated by an unvalidated software/color threshold | **No (Subjective / Weak)** |

If a study evaluates both an objective lab endpoint (e.g., CBC anemia) and a TCM practitioner syndrome label, each endpoint is scored separately and both are reported transparently.

### 1.5 Capture-Environment & Confounder Audit Taxonomy

| Code | Capture Environment | Description |
|---|---|---|
| **E1** | Enclosed Box / Controlled Clinical Studio | Enclosed TCM imaging instrument (TFDA-1, DS01-A/B, ZBOX), cross-polarized dermatology booth (VISIA-CR), darkroom, or fixed-illuminant hospital studio |
| **E2** | Guided Consumer Camera + Physical Reference or Locked Acquisition | Smartphone/webcam in ambient lighting **with** a physical color calibration card/patch in frame (e.g., ColorChecker, BiliCard, fiducial card) OR controlled flash/no-flash subtraction / locked WB+exposure |
| **E3** | Uncalibrated Consumer Webcam / Smartphone in the Wild | Standard consumer webcam/phone with active AWB/AE, variable ambient illuminants (daylight, warm/cool LED, fluorescent, monitor glow), no physical color target in frame |

Every primary study is also audited on five confounder/validity flags:
1. **Participant-level split verified?** (Yes / No / Unclear — guards against same-person leakage across frames/views).
2. **External site or unseen camera tested?** (Yes / No).
3. **Lighting / AWB variation tested?** (Controlled fixed / Color-card corrected / Uncalibrated multi-illuminant).
4. **Skin-tone stratification reported?** (Fitzpatrick IV–VI or objective ITA°/MST bands reported? Yes / No).
5. **Cosmetics / makeup / facial hair / occlusion addressed?** (Excluded only / Tested under makeup / Unreported).

### 1.6 Falsifiable Go / Conditional-Go / No-Go Gates for MirrXor

| Verdict | Decision Rule (All Criteria Required for GO; Trigger Criteria for Conditional-Go / No-Go) |
|---|---|
| **GO** *(Uncalibrated Consumer Webcam Feature)* | Must pass **ALL FOUR** gates:<br>**G1 (Objective Truth):** $\ge 2$ independent Class O1 studies (or 1 multi-center external-validated O1 study) on a facial ROI.<br>**G2 (E3 Uncalibrated Survival):** Validated under **E3** (active AWB, variable ambient lighting $\Delta\text{CCT} \ge 1500\text{ K}$, no physical color card, no enclosed box) on held-out participants across $\ge 2$ distinct cameras.<br>**G3 (Accuracy & Null-Baseline Skill):** Beats a no-camera demographic/base-rate comparator with clinically/physically meaningful error: Hb MAE $\le 1.0\text{ g/dL}$ (or external anemia AUC $\ge 0.85$, sens $\ge 0.80$, spec $\ge 0.75$); TSB MAE $\le 2.0\text{ mg/dL}$ (or external AUC $\ge 0.85$); perfusion/flushing within-subject $r \ge 0.70$ vs. O1 (LSCI/LDF/DRS) or cross-sectional erythema $\Delta a^* \le 2.0$; TCM complexion mapped to O1 biomarker with external AUC $\ge 0.80$.<br>**G4 (Confounder & Skin-Tone Resilience):** Verified performance across light and darker skin tones (no unreported Fitzpatrick IV–VI failure) and explicit resilience/gating for makeup, screen glow, and AWB shifts. |
| **CONDITIONAL-GO** *(Scoped R&D / Hardware-, ROI-, or Baseline-Gated Prototype Only)* | Fails G2 or G4 for passive uncalibrated single-shot mirror capture, **BUT** has verified Class O1/O2 physical signal AND an explicit, falsifiable engineering path:<br>• **Path A (Within-Subject / Pulsatile Normalization):** Temporal AC/DC normalized spatial rPPG perfusion or within-subject relative flushing delta under locked/guarded lighting + AWB-step veto (cancels static melanin and steady illuminant tint, pending validation against O1 LSCI/LDF/DRS).<br>• **Path B (Calibrated / Targeted Active Capture):** Non-facial-skin ROI (palpebral conjunctiva, ocular sclera, fingernail) paired with an in-frame physical color-calibration card or controlled flash/no-flash capture (E2), explicitly outside passive webcam mirror mode.<br>Must specify the exact falsifiable gate required before any user-facing prototype. |
| **NO-GO** *(Do Not Build or Claim in MirrXor)* | Triggered if ANY of the following hold:<br>• Under E3 uncalibrated consumer cameras, AWB/illuminant/ISP/melanin/makeup confounders match or exceed the physiological signal amplitude with no passive software solution.<br>• Evidence relies predominantly on Class S1/S2 practitioner labels inside enclosed clinical boxes (E1) without objective lab/instrument grounding or E3 survival.<br>• Uncalibrated RGB complexion outputs would invite unsupported clinical or TCM diagnostic claims ("anemia", "jaundice", "liver/spleen/qi-blood deficiency") from webcam color noise. |

### 1.7 Preregistered Falsifiable Predictions

**Prior exposure disclosure:** These predictions are not blind. Before drafting Section 1, the author inspected existing repository documentation (`docs/china-papers.md`, `docs/china-image-data.md`, `docs/reference-recorder.md`, which mention the 2025 Shanghai TFDA-1 anemia study `bes2025.047`, two Chinese coronary-disease facial photo studies, and the `TCM-FD` PubMed abstract) and holds general domain knowledge of clinical optics, BiliCam/BiliScreen, HemaApp/fingernail/conjunctiva anemia literature, and TCM *wang-zhen* instruments. All specific study counts, metrics, DOIs, and gate outcomes will be verified live after this commit.

| ID | Preregistered Prediction | Confidence |
|---|---|---:|
| **P1** | Whole-face uncalibrated webcam **anemia/hemoglobin** estimation ends as **NO-GO**; any viable optical anemia screening requires non-skin ROIs (palpebral conjunctiva, fingernail bed) and/or controlled lighting/color reference (at best **Conditional-Go** outside passive mirror mode). | 95% |
| **P2** | Uncalibrated consumer webcam **facial-skin jaundice/bilirubin** ends as **NO-GO**; color-card-assisted neonatal skin or sclera smartphone jaundice is **Conditional-Go** (for active calibrated capture only, not passive adult webcam mirroring). | 90% |
| **P3** | **TCM *wang-zhen* (望诊 / 面色) complexion classification** ends as **NO-GO** for uncalibrated consumer webcams: $\ge 70\%$ of included TCM *wang-zhen* CV studies will rely on enclosed/studio lighting (E1) and $\ge 60\%$ will rely on practitioner visual ratings (S1/S2) rather than objective lab/instrument endpoints as their primary ground truth. | 90% |
| **P4** | Objective validation share (O1+O2) will be **$\ge 80\%$** in English clinical anemia and jaundice studies, **40–75%** in facial erythema/perfusion studies (split between spectrophotometers/LSCI and clinician visual grades), and **$\le 40\%$** in TCM *wang-zhen* complexion-classification studies. | 85% |
| **P5** | Camera/color-science evidence will confirm that consumer AWB/illuminant shifts (e.g., 2700 K–6500 K) and cross-device ISP differences induce perceptual color errors **$\Delta E^*_{ab} > 5$** (or CIE $a^*/b^*$ shifts comparable to or larger than physiological pallor, mild jaundice, or TCM five-color class separations). | 90% |
| **P6** | **Within-subject spatial microvascular perfusion / pulsatile AC-normalized iPPG perfusion mapping** (and controlled relative flushing change) is the strongest **Conditional-Go** candidate for passive webcam R&D, because AC/DC normalization and personal differencing reject static melanin and constant illuminant tint—while remaining vulnerable to AWB steps, motion, and lighting-geometry changes. | 85% |
| **P7** | Fewer than **20%** of included primary studies across anemia, erythema/perfusion, and TCM *wang-zhen* validate on **both unseen camera hardware AND uncontrolled ambient lighting (E3)**. | 85% |
| **P8** | Fewer than **25%** of included facial anemia, jaundice, and TCM *wang-zhen* studies report stratified metrics for **Fitzpatrick skin types IV–VI** (or objective dark-skin ITA° bands), and studies that test pigmentation explicitly report worse facial-skin error or shift to low-melanin ROIs (conjunctiva, sclera, nailbed). | 80% |
| **P9** | Among Chinese-language TCM *wang-zhen* studies, **fewer than 25%** report formal inter-rater reliability ($\kappa$/ICC) for practitioner complexion labels, and **0%** demonstrate validated uncalibrated consumer-webcam accuracy against an objective laboratory reference across an external hospital/site. | 85% |
| **P10** | At least two independent clinical studies will explicitly demonstrate that **facial skin color underperforms mucosa/sclera/nailbed ROIs** or degrades sharply when a physical color-calibration card or controlled illuminant is removed. | 85% |

### 1.8 Bilingual Search Plan

- **Databases & Registries:** PubMed / PMC, Europe PMC, Crossref, OpenAlex, IEEE Xplore, Nature Portfolio (*npj Digital Medicine*, *Nature Communications*, *Scientific Reports*), ACM Digital Library, Springer/Elsevier, and publicly accessible Chinese scholarly indexes / publisher portals (CNKI abstract/metadata indexes, Wanfang/CQVIP indexed records, SciEngine, Chinese journal official websites such as *Journal of Beijing University of Traditional Chinese Medicine*, *World Science and Technology—Modernization of TCM*, *Journal of Biomedical Engineering*, *Biomedical and Environmental Sciences*).
- **English Search Terms:**
  - Anemia/pallor: `(smartphone OR webcam OR camera OR "non-contact" OR facial) AND (anemia OR haemoglobin OR hemoglobin OR pallor) AND (conjunctiva OR face OR skin OR fingernail) AND (validation OR "color calibration" OR lighting)`
  - Jaundice/bilirubin: `(smartphone OR camera OR webcam) AND (jaundice OR bilirubin) AND (facial OR skin OR sclera) AND ("color calibration" OR BiliCam OR BiliScreen OR "white balance")`
  - Perfusion/erythema/flushing: `(camera OR webcam OR smartphone OR "imaging photoplethysmography" OR iPPG) AND ("microvascular perfusion" OR "facial erythema" OR flushing OR "blood perfusion" OR rosacea) AND ("laser speckle" OR "laser Doppler" OR spectrophotometer OR Mexameter OR VISIA)`
  - Confounders: `("white balance" OR AWB OR illuminant OR "color constancy" OR makeup OR "skin tone" OR Fitzpatrick OR melanin) AND (facial OR skin OR dermatology OR erythema OR anemia OR jaundice) AND (camera OR smartphone OR webcam)`
- **Chinese Search Terms:**
  - `望诊 面诊 面色 深度学习 计算机视觉 客观化 分类`
  - `中医 面色 五色诊 光泽 TFDA-1 DS01 舌面诊 客观化`
  - `面色 贫血 血红蛋白 筛查 模型 图像`
  - `面部 图像 黄疸 胆红素 智能手机 色彩校正`
  - `面部 微循环 血流灌注 红斑 成像式光电容积描记 摄像头 白平衡 光照`
- **Stopping Rule:** Stop searching once each of the four domains plus the AWB/lighting/skin-tone confounder section has its strongest English and Chinese primary studies verified at abstract or full-text level against live URLs/DOIs, meeting the $\ge 30$ verified primary-study floor with zero unverified citations.
