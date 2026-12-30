# Bilingual Physics & Clinical Evidence Audit: RGB Webcam Temperature, Fever Estimation, and Thermal Imaging
# 双语物理与临床证据审计：消费级 RGB 摄像头测温、发热筛查与红外热成像的科学红线

> **Status:** `COMPLETED (LIVE-SOURCE VERIFIED; PREREGISTRATION LOCKED AT 6e0ed5b)`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-fever-rgb-audit` (based on `origin/main` at `adadbb6`)
> **Protocol Lock:** Section 1 below was authored, committed (`6e0ed5b`), and pushed **before any web or literature search** was executed, and is preserved **verbatim** below. All evidence, Planck calculations, registry citations, gate verdicts, and prediction scores in Sections 2–11 were populated after `6e0ed5b`.

---

## 1. Locked Before the Search (Preregistration / 检索前锁定方案)

### 1.1 Decision Context & MirrXor Product Scope

MirrXor captures passive **30 fps consumer silicon RGB webcam video** (MacBook / laptop webcams and browser `getUserMedia` cameras) during everyday desk work. Users and product stakeholders frequently ask whether a webcam—or an optional add-on sensor—can estimate **core body temperature** or screen for **fever** (e.g., $\ge 38.0\ ^\circ\text{C}$ / $100.4\ ^\circ\text{F}$).

Because false reassurance on fever (missed febrile illness) and false alarms (spurious fever warnings triggered by a warm room, coffee, or a brisk walk) both erode clinical safety and user trust—and because body-temperature / fever screening crosses regulatory medical-device boundaries (FDA, IEC, NMPA)—MirrXor requires clear, source-verified **scientific and regulatory red lines** across four hardware tiers:

1. **Tier H1 — Passive Consumer Silicon RGB Webcam (400–700 nm, standard IR-cut filter):**
   - *Direct thermal sensing* (can a silicon RGB sensor detect human thermal emission?)
   - *Indirect optical/physiological proxies* (facial erythema/flushing color shifts, Liebermeister's rule tachycardia from rPPG heart rate, fever-associated tachypnea from respiratory rate, or end-to-end RGB-to-temperature deep learning).
2. **Tier H2 — Consumer Uncalibrated LWIR Thermal Cameras (8–14 µm uncooled microbolometer dongles/phones such as FLIR One, Seek Thermal, smartphone thermal modules):**
   - Operating without an External Temperature Reference Source (ETRS / blackbody) in uncontrolled home/office rooms.
3. **Tier H3 — Clinical Telethermographic / ETRS-Calibrated LWIR Screening Systems (IEC 80601-2-59 / ISO/TR 13154 compliant):**
   - Controlled ambient environment, external blackbody reference, medial canthus (inner canthus) targeting, acclimatization, and mandatory contact-thermometer confirmation.
4. **Tier H4 — Contact Clinical Thermometers / Wearable Temperature Bridges (BLE oral/tympanic/clinical thermometers, Apple Health / Oura skin-temp deltas):**
   - Reference baseline for whether external contact thermometry should replace optical estimation entirely.

---

### 1.2 Preregistered Research Questions (预注册研究问题)

1. **Q1 — Fundamental Physics Red Line (物理定律红线):**
   Under Planck's blackbody radiation law and Wien's displacement law at human physiological temperatures ($305\text{–}315\text{ K}$, nominal $T = 310.15\text{ K} = 37.0\ ^\circ\text{C}$), what is the peak emission wavelength, spectral radiance, and integrated photon flux inside a silicon RGB webcam's spectral passband ($400\text{–}700\text{ nm}$ with standard IR-cut filter, and hypothetically up to the silicon bandgap $\sim 1.1\ \mu\text{m}$ without an IR-cut filter) compared with the long-wave infrared (LWIR, $8\text{–}14\ \mu\text{m}$) band? Is direct thermal photon sensing with a silicon RGB camera physically possible under any realistic exposure or sensor-noise assumption?

2. **Q2 — Indirect RGB Optical & Cardiorespiratory Proxies Under Real-World Confounders (间接代理指标与混杂因素审计):**
   In peer-reviewed English and Chinese studies claiming RGB-camera temperature estimation or fever screening via (a) **facial flushing / vasodilation / erythema chrominance shifts**, (b) **tachycardia (Liebermeister's rule, $\sim 8\text{–}10\text{ BPM}/^\circ\text{C}$)**, (c) **tachypnea (respiratory rate increase per $^\circ\text{C}$)**, or (d) **RGB-to-temperature / RGB-to-thermal deep learning**, what is their validated accuracy (MAE, Bland–Altman LoA, AUROC, sensitivity, specificity, PPV) against **objective core, oral, tympanic, esophageal, or rectal thermometers**? Do **any** of these indirect proxies survive real-world confounding by:
   - Ambient room temperature & radiant heat/cold drafts ($18\text{–}28\ ^\circ\text{C}$)
   - Recent physical exertion / exercise
   - Caffeine, alcohol, nicotine, and medications (antipyretics, beta-blockers, vasodilators)
   - Psychological stress, anxiety, embarrassment, or social flushing
   - Camera Automatic White Balance (AWB), Auto-Exposure (AE), and ambient Correlated Color Temperature (CCT, $2700\text{–}6500\text{ K}$)
   - Skin melanin / skin tone diversity (Fitzpatrick I–VI / Monk Skin Tone 1–10)
   - Inter-individual resting baseline variance

3. **Q3 — Consumer LWIR vs. Clinical IEC 80601-2-59 / FDA Telethermographic Screening (消费级与医用级红外热成像审计):**
   Even when moving from RGB to dedicated **LWIR thermal cameras ($8\text{–}14\ \mu\text{m}$)**, what are the mandatory technical, environmental, and clinical-workflow requirements in **IEC 80601-2-59**, **ISO/TR 13154**, and **FDA Telethermographic Guidance** (specifically inner-canthus / medial-canthus ROI, External Temperature Reference Source [ETRS] blackbody, laboratory accuracy $\le \pm 0.5\ ^\circ\text{C}$, stability/drift, ambient temperature/humidity control, acclimatization, eyeglasses removal, and single-subject screening)? How do consumer uncooled mobile LWIR accessories (FLIR One, Seek Thermal, smartphone thermal modules) and non-contact infrared forehead thermometers (NCITs) perform in independent clinical validation against core/oral/tympanic thermometers?

4. **Q4 — Chinese Clinical Thermography & TCM *Han-Re* (寒热) Evidence Separation (中文医用红外热成像与中医寒热辨证证据分层):**
   What does peer-reviewed Chinese biomedical, engineering, and Traditional Chinese Medicine (TCM) literature show regarding:
   - Chinese RGB / visible-light / dual-spectrum (RGB+LWIR) fever screening systems and national standards (GB/T, YY/T, NMPA);
   - Medical Infrared Thermography (医用红外热成像 / MIT) for clinical fever screening and regional body-surface temperature mapping;
   - TCM *han-re* (寒热 / 寒热辨证: 寒证、热证、虚寒、实热) facial-color and infrared-thermography studies?
   Specifically, when we **strictly separate** (i) **instrument-measured core/oral/tympanic/axillary temperature**, (ii) **regional surface skin temperature ($\Delta T_{\text{skin}}$)**, and (iii) **TCM practitioner syndrome labels (中医辨证标签)**, what survives as objective thermometric evidence versus autonomic/vasomotor or syndrome-classification correlation?

5. **Q5 — MirrXor Architecture & Product Verdict (产品决策与架构红线):**
   Based on the locked physics, clinical, and regulatory gates, what is the defensible **Go / Conditional-Go / No-Go** verdict for:
   - RGB webcam core temperature or fever estimation;
   - RGB webcam cardiorespiratory elevation context (HR/RR deviation from personal baseline, explicitly non-thermometric);
   - Optional consumer uncalibrated LWIR thermal accessories;
   - IEC 80601-2-59 ETRS-calibrated clinical LWIR systems;
   - Optional external contact clinical thermometers / health-platform temperature imports?

---

### 1.3 Inclusion / Exclusion Criteria & Evidence Hierarchy (纳入/排除标准与证据分级)

#### Inclusion Criteria
- **Languages:** English and Chinese (Simplified & Traditional) peer-reviewed journals, IEEE/ACM/SPIE/MICCAI/CVPR proceedings, official regulatory guidance (FDA, IEC, ISO, ASTM, NMPA/SAC), clinical guidelines, and manufacturer technical datasheets (for hardware radiometric accuracy specifications only, explicitly labeled as spec sheets rather than clinical validation).
- **Domains:** Radiometry & optical physics; rPPG/RGB camera vital signs & flushing; clinical thermometry & fever physiology (Liebermeister's rule, vital-sign triage); telethermography & LWIR screening trials; Chinese medical infrared thermography (医用红外热成像) and TCM *han-re* (寒热) thermography/inspection studies.
- **Verification rule:** Every cited study, standard, or specification must be verified against a live registry/publisher/regulator record (DOI, PMID, PMC, IEEE Xplore, FDA/IEC/ISO/NMPA official page, CNKI/Wanfang/PubMed/CJFD indexed record) during the post-preregistration search phase.

#### Exclusion Criteria
- Unverified blog claims, marketing pages without verifiable technical specs or clinical trials, or synthetic-only RGB-to-thermal image translation (GAN/diffusion "color-to-thermal" papers) unless cited explicitly as negative/Tier 3 examples of non-physical hallucination.
- Studies where the ground-truth "temperature" is solely another unvalidated non-contact skin sensor without core/oral/tympanic/axillary clinical reference (flagged and downgraded to Tier 2/3, never promoted to Tier 1).

#### Evidence Tiers (Strict Separation of Reference Ground Truth)
| Tier | Definition | Ground-Truth Requirement | Permitted Role in Verdict |
| :--- | :--- | :--- | :--- |
| **Tier 0** | Fundamental physics & metrology standards | Planck/Wien radiation physics, silicon QE/IR-cut optics, IEC 80601-2-59, ISO/TR 13154, FDA/NMPA guidance | Hard physical & regulatory red lines |
| **Tier 1A** | Prospective clinical diagnostic validation | Objective **core, esophageal, rectal, pulmonary-artery, oral, or calibrated tympanic thermometer** across real febrile ($\ge 38.0\ ^\circ\text{C}$) & afebrile subjects; reports sensitivity, specificity, AUROC, MAE, or Bland–Altman LoA | Primary basis for clinical Go / No-Go |
| **Tier 1B** | Controlled physiological perturbation / confounder stress-testing | Objective clinical thermometer + explicit evaluation of exercise, ambient temperature, caffeine, stress, AWB/CCT, or skin tone | Primary basis for confounder & specificity audit |
| **Tier 2** | Observational / narrow-range / surface-skin / TCM-syndrome studies | Afebrile-only cohorts, forehead NCIT reference, regional surface skin thermography ($\Delta T_{\text{skin}}$), or TCM practitioner *han-re* syndrome labels | Contextual evidence; **cannot** validate core temperature or fever screening |
| **Tier 3** | Uncontrolled ML / RGB-to-thermal hallucination / vendor whitepapers | Cross-modal RGB→thermal image translation without physical signal, acted/synthetic datasets, or unverified claims | Documented failure modes only |

---

### 1.4 Falsifiable Physics & Clinical Gates (可证伪门控标准)

For any candidate sensing modality to achieve **GO** for displaying an estimated body temperature or fever alert in MirrXor, it must pass **all** applicable gates:

| Gate ID | Name | Pass Threshold (Locked Pre-Search) |
| :--- | :--- | :--- |
| **G1** | **Direct Thermal Physics Gate** | Sensor spectral passband captures human $310\text{ K}$ blackbody photons with physical $\text{SNR} > 1$ (per pixel or ROI-integrated over $\le 1\text{ s}$) above detector dark noise and ambient reflected light. |
| **G2** | **Core Temperature Accuracy Gate** | Independent Tier 1A validation against objective oral/tympanic/core thermometry across febrile and afebrile cohorts achieves $\text{MAE} \le 0.5\ ^\circ\text{C}$ and Bland–Altman 95% LoA within $\pm 0.8\ ^\circ\text{C}$ (clinical thermometer standard $\le \pm 0.3\ ^\circ\text{C}$; IEC 80601-2-59 lab accuracy $\le \pm 0.5\ ^\circ\text{C}$). |
| **G3** | **Fever Screening Discrimination Gate** | Independent Tier 1A prospective screening at clinical fever cutoff ($\ge 38.0\ ^\circ\text{C}$ / $100.4\ ^\circ\text{F}$) achieves Sensitivity $\ge 80\%$ AND Specificity $\ge 85\%$ (or AUROC $\ge 0.85$) without unrealistically inflated lab prevalence. |
| **G4** | **Desk-Work Confounder Robustness Gate** | False-positive fever rate stays $\le 15\%$ across routine consumer confounders: ambient room temperature ($18\text{–}28\ ^\circ\text{C}$), recent light/moderate exercise, caffeine intake, acute psychological stress, camera AWB/CCT changes ($2700\text{–}6500\text{ K}$), and Fitzpatrick I–VI / MST 1–10 skin tones. |
| **G5** | **Consumer LWIR Stability & Calibration Gate** | Uncalibrated consumer LWIR cameras (FLIR One, Seek Thermal, mobile modules) maintain $\le \pm 0.5\ ^\circ\text{C}$ absolute accuracy and $\le 0.2\ ^\circ\text{C}$ drift over a session without an external blackbody ETRS and room acclimatization. |
| **G6** | **Instrument vs. Practitioner Label Validity Gate (CN / TCM)** | Chinese MIT or TCM *han-re* (寒热) thermal signatures validate against objective core-temperature / fever instruments (Tier 1A), rather than solely against surface skin differentials or practitioner syndrome labels (Tier 2). |
| **G7** | **Regulatory & Clinical Safety Gate** | Fever screening or body temperature reporting can be deployed safely in consumer software without violating FDA / NMPA Class II medical-device requirements or creating unmitigated false-reassurance risk. |

#### Verdict Rules
- **GO:** Passes G2, G3, G4, and G7 (and G1 for direct optical thermometry, or G5 for consumer LWIR).
- **CONDITIONAL-GO:** Fails unconditional consumer deployment (e.g., requires controlled kiosk environment + ETRS blackbody + regulatory clearance, OR is strictly scoped away from temperature/fever claims to non-diagnostic baseline context), with explicit hard guardrails and mandatory abstention rules.
- **NO-GO:** Violates fundamental physics (G1 for direct sensing) or fails clinical accuracy (G2), discrimination (G3), confounder robustness (G4), calibration stability (G5), or regulatory safety (G7) with no credible software workaround.

---

### 1.5 Pre-Search Falsifiable Predictions (检索前可证伪预测)

These predictions are locked prior to searching and will be graded (`CONFIRMED`, `PARTIALLY CONFIRMED`, or `REFUTED`) against the retrieved evidence:

- **P1 (Planck Blackbody Impossibility in Visible RGB):** At $T = 310.15\text{ K}$ ($37.0\ ^\circ\text{C}$), Wien's displacement law places peak thermal radiance at $\lambda_{\max} \approx 9.34\text{–}9.35\ \mu\text{m}$ (LWIR). Across the visible silicon RGB band ($400\text{–}700\text{ nm}$), Planck blackbody photon radiance is effectively zero ($< 10^{-15}\text{ photons}\cdot\text{s}^{-1}\cdot\text{m}^{-2}\cdot\text{sr}^{-1}$), meaning **zero** direct human thermal photons reach a webcam pixel in any realistic exposure—refuting any claim of direct RGB thermal imaging.
- **P2 (Silicon Bandgap & IR-Cut Boundary):** Even if a webcam's $\sim 650\text{–}700\text{ nm}$ IR-cut filter were removed, silicon's indirect bandgap ($\sim 1.12\text{ eV}$, cutoff $\sim 1.1\ \mu\text{m}$) still cuts off nearly an order of magnitude shorter than the $8\text{–}14\ \mu\text{m}$ human thermal band; at $1.1\ \mu\text{m}$ and $310\text{ K}$, Planck emission remains astronomically below silicon dark current and ambient reflected NIR illumination.
- **P3 (Failure of RGB Flushing & RGB-to-Temperature ML):** No peer-reviewed English or Chinese study using RGB facial flushing/vasodilation color shifts or RGB-to-temperature deep learning will pass G2 ($\text{MAE} \le 0.5\ ^\circ\text{C}$), G3 (Sens $\ge 80\%$ & Spec $\ge 85\%$), or G4 (confounder robustness across ambient temp, AWB, and skin tone) against objective core/oral/tympanic thermometers in a real febrile+afebrile cohort.
- **P4 (Liebermeister's Rule & Tachypnea — Real Physiology, Poor Standalone Fever Classifier):** Peer-reviewed clinical physiology studies will confirm Liebermeister's rule ($\sim 8\text{–}10\text{ BPM}/^\circ\text{C}$ in adults, often $\sim 7\text{–}10\text{ BPM}/^\circ\text{C}$, and higher $\sim 10\text{–}15\text{ BPM}/^\circ\text{C}$ in children) and fever-associated tachypnea ($\sim 2\text{–}3\text{ breaths/min}/^\circ\text{C}$), **but** HR and RR alone will show weak standalone fever specificity / low PPV in ambulatory/desk populations due to confounding by exercise, caffeine, anxiety, ambient heat, dehydration, antipyretics, and resting baseline spread.
- **P5 (Multi-Vital Screening Depends on LWIR, Not RGB Alone):** Multi-vital non-contact fever screening systems (e.g., clinical triage studies combining thermal imaging + radar/camera HR & RR) will report improved sensitivity over thermal alone, **but** removing the thermal channel (leaving RGB-derived HR + RR alone) will fail G3/G4 in general consumer settings.
- **P6 (Consumer LWIR Cameras Fail IEC 80601-2-59 Without ETRS):** Consumer uncooled mobile LWIR thermal cameras (e.g., FLIR One, Seek Thermal, smartphone thermal modules) carry manufacturer absolute accuracy specifications of $\pm 2\text{ to }\pm 3\ ^\circ\text{C}$ (or $\pm 5\%$), exhibit significant sensor-temperature drift and emissivity/distance/angle errors, and fail IEC 80601-2-59's $\pm 0.5\ ^\circ\text{C}$ laboratory accuracy requirement unless paired with an external blackbody ETRS and controlled protocol.
- **P7 (Clinical IEC 80601-2-59 Systems Still Have Real-World Limits & Mandatory Confirmation):** Even FDA-cleared / IEC 80601-2-59 compliant telethermographic systems using medial-canthus ROI and a blackbody ETRS will show substantial sensitivity dispersion in real-world clinical/airport screening (especially for low-grade fever or antipyretic-treated patients), and FDA/ISO guidance explicitly restricts them to **initial temperature assessment / adjunctive screening** requiring confirmation by a clinical contact thermometer.
- **P8 (Chinese MIT & TCM *Han-Re* Separate Surface/Syndrome From Core Fever):** Chinese biomedical and TCM *han-re* (寒热) literature will show (a) active clinical use of Medical Infrared Thermography (医用红外热成像) for regional skin-temperature patterns associated with TCM 寒证/热证 (e.g., forehead, Danzhong/膻中, Shenque/神阙, palms/soles), overwhelmingly validated against **TCM practitioner syndrome diagnoses** or **surface skin temperature differentials** rather than objective core-body fever thermometry, and (b) Chinese engineering fever-screening papers relying on LWIR or visible+LWIR dual-spectrum cameras with blackbody calibration (GB/T / YY/T standards) rather than RGB-only estimation.
- **P9 (Pre-Search MirrXor Verdict Prior):**
  - **RGB Webcam Temperature / Fever Estimation:** **NO-GO**.
  - **RGB Webcam Indirect Cardiorespiratory Context (non-thermometric HR/RR deviation from personal baseline):** **CONDITIONAL-GO** (explicitly prohibited from displaying temperature or claiming fever).
  - **Consumer Uncalibrated LWIR Dongles (FLIR One / Seek without ETRS):** **NO-GO** for body temperature or fever screening.
  - **IEC 80601-2-59 ETRS-Calibrated Clinical LWIR Kiosk:** **CONDITIONAL-GO (Regulated Clinical/Screening Kiosk Only, Out of Scope for Consumer Desk Webcam)**.
  - **Optional External Contact Clinical Thermometer / HealthKit/BLE Import:** **GO** (the only scientifically sound way to pair core temperature with MirrXor desk vitals).

---

### 1.6 Bilingual Search Plan (中英双语检索策略)

After committing and pushing this preregistration, live searches will cover:

1. **Physics & Radiometry (Tier 0):** Planck blackbody radiance/photon flux at 310 K, Wien displacement law, silicon CMOS spectral quantum efficiency & IR-cut filter cutoffs, uncooled microbolometer LWIR (8–14 µm) physics and human skin emissivity ($\varepsilon \approx 0.98$).
2. **RGB Webcam Indirect Fever / Temperature Proxies (English, Tiers 1–3):**
   - Facial flushing / erythema / vasodilation / skin color vs core temperature & ambient/AWB/skin-tone confounding;
   - Liebermeister's rule clinical meta-analyses & cohort validations (adult & pediatric HR/$^\circ$C, RR/$^\circ$C, diagnostic accuracy of tachycardia/tachypnea for fever, confounding by stress/exercise/caffeine/beta-blockers);
   - RGB camera / rPPG / deep learning fever screening and RGB-to-thermal claims;
   - Multi-vital non-contact screening (Sun, Matsui, Negishi et al. thermal + HR + RR vs core/oral/axillary temp).
3. **LWIR Thermal Cameras, NCITs, and Regulatory Standards (English, Tiers 0–2):**
   - IEC 80601-2-59:2017 (+ AMD1:2023), ISO/TR 13154:2017, FDA Guidance on Telethermographic Systems / Thermal Imaging Systems (Ghassemi et al. FDA/CDRH clinical study, Zhou et al., Ring & Ammer, Mercer & Ring);
   - COVID-19 / clinical systematic reviews & meta-analyses of infrared thermal imaging & forehead NCITs vs oral/tympanic/core thermometry (e.g., Chen et al., Pecoraro et al., Dolibog et al., Khaksari et al., Sullivan et al.);
   - Consumer mobile LWIR hardware specs & independent evaluations (FLIR One Pro/Gen3, Seek Thermal Compact/CompactPRO, smartphone thermal modules).
4. **Chinese Biomedical, Engineering, Regulatory, and TCM *Han-Re* Literature (中文文献):**
   - Visible/RGB & dual-spectrum fever screening: `可见光 摄像头 体温 发热 筛查`, `红外热成像 发热 筛查 内眦 黑体 临床验证`, `GB/T 19146` / `YY/T` 医用红外热像仪及红外人体表面温度快速筛检仪标准;
   - Medical Infrared Thermography (MIT): `医用红外热成像 临床 体温 准确性 核心体温`, `红外热成像 筛查 发热 灵敏度 特异度`;
   - TCM *han-re* (寒热): `中医 寒热 辨证 红外热成像`, `寒证 热证 红外热图 督脉 任脉 神阙 膻中`, `中医 面色 望诊 寒热 发热 体温`.

---

## 2. Executive Verdict & Locked Gate Outcomes (决策摘要与门控结论)

### 2.1 Bottom-Line Product Verdicts for MirrXor

| Candidate Feature / Hardware Path | Verdict | Governing Red Line |
| :--- | :--- | :--- |
| **RGB webcam direct thermal / core temperature estimation** | **NO-GO** | Violates Planck blackbody physics (**G1 FAIL**): at $310.15\text{ K}$, peak emission is $9.34\ \mu\text{m}$ (LWIR); a whole human face emits $1.13 \times 10^{-10}\text{ photons/s}$ into a webcam lens across $400\text{–}700\text{ nm}$ (1 photon per $\sim 280\text{ years}$), or 1 photon per $\sim 39{,}600\text{ years}$ behind a $650\text{ nm}$ IR-cut filter. |
| **RGB webcam indirect fever / temperature proxy** (facial flushing, Liebermeister HR, RR, or RGB-to-thermal ML) | **NO-GO** | Zero Tier 1A clinical validations (**G2/G3 FAIL**); catastrophic confounding by room temperature, exercise, caffeine, anxiety, AWB/CCT, and darker skin tones (**G4 FAIL**); crosses Class II medical-device claims (**G7 FAIL**). |
| **RGB webcam non-thermometric autonomic/cardiorespiratory context** (e.g., personal-baseline HR/RR elevation flag, explicitly *never* displaying °C/°F or claiming fever) | **CONDITIONAL-GO** | Permitted **only** if MirrXor's rPPG HR/RR pipelines pass their own accuracy gates, use within-person rolling baselines, abstain during motion/post-exercise, and carry explicit non-diagnostic copy prohibiting fever or temperature inference. |
| **Consumer uncalibrated LWIR mobile thermal cameras** (FLIR One Pro / Gen 3, Seek Thermal Compact without blackbody ETRS) | **NO-GO** | Manufacturer accuracy $\pm 3\ ^\circ\text{C}$ / $\pm 5\%$ (6× worse than IEC 80601-2-59); independent clinical/bench validation shows $-1.42\ ^\circ\text{C}$ bias, $\approx 6\ ^\circ\text{C}$ 95% LoA, and persistent $1.16\text{–}1.79\ ^\circ\text{C}$ error even after ML calibration (**G2/G5 FAIL**). |
| **IEC 80601-2-59 / GB/T 19146 ETRS-calibrated clinical LWIR screening system** | **CONDITIONAL-GO (Regulated Kiosk Only; Out of Scope for Consumer Desk)** | Achieves AUC $0.95\text{–}0.97$ (Sens/Spec $84\text{–}94\%$) *only* with single-person screening, inner-canthus ROI, external blackbody ETRS ($36\text{–}37\ ^\circ\text{C}$), controlled room ($18\text{–}24\ ^\circ\text{C}$, RH $<50\%$), glasses removal, acclimatization, FDA/NMPA clearance, and mandatory contact-thermometer confirmation. |
| **External contact clinical thermometer / HealthKit & BLE import** (oral, calibrated tympanic) + optional overnight wearable skin-temp *delta* import | **GO (Recommended External Path)** | Only scientifically valid path for pairing body temperature with MirrXor desk vitals. Must label measurement site (oral/tympanic/axillary) and treat wearable wrist/finger skin-temp deltas strictly as relative trend cues, not absolute core temperature. |

### 2.2 Locked Gate Scorecard (G1–G7)

| Gate | RGB Webcam (Direct) | RGB Webcam (Indirect Proxies) | Consumer LWIR (No ETRS) | Clinical LWIR (IEC 80601-2-59 + ETRS) | Contact Clinical Thermometer (Oral/Tympanic) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **G1 — Direct Thermal Physics** | **FAIL** ($\text{SNR} \approx 0$; $7.7 \times 10^{24}\times$ below LWIR) | N/A (relies on indirect proxies) | **PASS** (detects $8\text{–}14\ \mu\text{m}$ photons) | **PASS** (detects $8\text{–}14\ \mu\text{m}$ photons) | N/A (contact conductive/tympanic IR) |
| **G2 — Core Temp Accuracy** ($\text{MAE}\le 0.5\ ^\circ\text{C}$, LoA $\le \pm 0.8\ ^\circ\text{C}$) | **FAIL** | **FAIL** (zero Tier 1A validation) | **FAIL** (bias $-0.52$ to $-1.42\ ^\circ\text{C}$; 95% LoA $\approx 6\ ^\circ\text{C}$; ML MAE $1.16\ ^\circ\text{C}$) | **CONDITIONAL PASS** (lab $\le \pm 0.5\ ^\circ\text{C}$; FDA calibrated $\Delta_{\text{cb}} \pm 0.03\ ^\circ\text{C}$, $\sigma < 0.3\ ^\circ\text{C}$ at rest; **FAILS** post-exercise $\Delta = -1.78\ ^\circ\text{C}$) | **CONDITIONAL PASS** (tympanic/oral best consumer option, though peripheral vs central core 95% LoA still exceeds $\pm 0.5\ ^\circ\text{C}$ in ICU meta-analyses) |
| **G3 — Fever Discrimination** (Sens $\ge 80\%$, Spec $\ge 85\%$) | **FAIL** | **FAIL** (ED HR $>100$ occurs in 28% while fever is 5.2%; pediatric HR+RR+T LDA Sens 18.3%) | **FAIL** (uncalibrated drift & random error) | **CONDITIONAL PASS** (FDA controlled inner-canthus AUC 0.95–0.97, Sens/Spec 84–94%; real-world/pandemic Sens drops sharply, 4–89.6% historically) | **PASS** (gold-standard ambulatory clinical confirmation tool) |
| **G4 — Confounder Robustness** (FPR $\le 15\%$ at desk) | **FAIL** | **FAIL** (ambient temp, exercise, caffeine, anxiety, AWB/CCT, dark skin tone melanin masking) | **FAIL** (ambient drift, angle, distance, sweat, glasses, emissivity) | **FAIL for uncontrolled desk**; **CONDITIONAL PASS** only in controlled $18\text{–}24\ ^\circ\text{C}$ room with acclimatization & no glasses | **PASS** (with standard protocol: avoid hot/cold drinks before oral; proper ear-canal aim for tympanic) |
| **G5 — Consumer LWIR Stability** (No ETRS) | N/A | N/A | **FAIL** (uncompensated IRT drifts up to $0.97\ ^\circ\text{C}$; FLIR One Pro intra-SD $0.30\text{–}0.34\ ^\circ\text{C}$) | N/A (requires ETRS blackbody at $36\text{–}37\ ^\circ\text{C}$ to cut error $< 0.12\ ^\circ\text{C}$) | N/A |
| **G6 — CN MIT & TCM *Han-Re* Label Validity** | N/A | **FAIL** | **FAIL** | **FAIL for core fever equivalence** (TCM *han-re* maps to regional surface $\Delta T_{\text{skin}}$ & practitioner syndrome labels; objective core temp shows $p = 0.18\text{–}0.38$, NS) | N/A |
| **G7 — Regulatory & Safety** | **FAIL** | **FAIL** (unqualified fever claims = Class II medical device risk + false-reassurance harm) | **FAIL** (not FDA 510(k) / NMPA cleared for human fever screening) | **CONDITIONAL PASS** (FDA 510(k) / NMPA Class II clearance + mandatory contact confirmation) | **PASS** (user imports cleared thermometer reading) |

---

## 3. Search & Verification Log (检索与实证核验记录)

All primary citations in this audit were retrieved and cross-verified after commit `6e0ed5b` directly against live registries (**NCBI PubMed E-utilities**, **PubMed Central**, **Crossref API**, **FDA CDRH**, **IEC/ISO**, and **Chinese national standards GB/T & NMPA classification**). Every PMID, PMCID, and DOI listed in Section 11 was programmatically matched against live NCBI/Crossref metadata; mismatched secondary-summary identifiers encountered during broad web searches were explicitly audited and excluded.

- **Verified biomedical & clinical records:** 53 unique peer-reviewed English and Chinese studies directly verified via live PubMed/PMC/Crossref records (spanning physics, rPPG/multi-vital triage, clinical thermometry meta-analyses, FDA CDRH telethermographic trials, consumer FLIR/Seek validations, Greater China clinical fever-screening cohorts, and Chinese/Korean TCM *han-re* infrared thermography trials).
- **Regulatory & metrology records:** IEC 80601-2-59 (Ed. 2.0 / 2.1), ISO/TR 13154:2017, FDA Thermal Imaging Systems safety communication & regulatory science tools, China GB/T 19146-2010 / GB/T 19665, NMPA Class II Medical Device Catalog (`06-13-01`), and official FLIR One Pro / Gen 3 & Seek Thermal Compact technical specifications.
- **Physics computation:** Exact numerical integration of Planck's blackbody law using exact 2019 SI physical constants (Python verification script, zero heavy compute).

---

## 4. Tier 0 Physics Red Line: Planck Blackbody Emission vs. Silicon RGB Cameras (物理定律红线)

### 4.1 Exact Planck Radiation & Photon-Flux Calculations at $310.15\text{ K}$ ($37.0\ ^\circ\text{C}$)

A human face at physiological core/skin temperature ($T \approx 306\text{–}312\text{ K}$, nominal $T = 310.15\text{ K} = 37.0\ ^\circ\text{C}$, skin emissivity $\varepsilon \approx 0.98$) radiates thermal photons according to Planck's spectral radiance law:

$$B_\lambda(\lambda, T) = \frac{2 h c^2}{\lambda^5} \frac{1}{\exp\!\left(\frac{h c}{\lambda k_B T}\right) - 1}, \qquad L_{q,\lambda}(\lambda, T) = \frac{B_\lambda(\lambda, T)}{h c / \lambda}$$

By Wien's displacement law ($\lambda_{\max} = b/T$, with $b = 2.897772 \times 10^{-3}\text{ m}\cdot\text{K}$):
- At **$37.0\ ^\circ\text{C}$ ($310.15\text{ K}$):** $\lambda_{\max} = \mathbf{9.343\ \mu\text{m}}$ (deep inside the **8–14 µm LWIR** atmospheric window; total blackbody exitance $M = \sigma T^4 = 524.69\text{ W/m}^2$, of which **38.22%** is emitted in $8\text{–}14\ \mu\text{m}$).
- At **$38.5\ ^\circ\text{C}$ ($311.65\text{ K}$, febrile):** $\lambda_{\max} = \mathbf{9.298\ \mu\text{m}}$ ($M = 534.91\text{ W/m}^2$).

Integrating exact Planck radiance and photon radiance across the spectral passbands of a consumer silicon RGB webcam versus an uncooled microbolometer LWIR thermal camera yields an insurmountable physical chasm:

| Spectral Band & Sensor Regime | Integrated Radiance $L$ at $310.15\text{ K}$ ($\text{W}\cdot\text{m}^{-2}\cdot\text{sr}^{-1}$) | Integrated Photon Radiance $Q$ at $310.15\text{ K}$ ($\text{ph}\cdot\text{s}^{-1}\cdot\text{m}^{-2}\cdot\text{sr}^{-1}$) | Whole-Face ($200\text{ cm}^2$) Thermal Photons Entering a 2 mm Webcam Lens at 0.5 m ($\Omega = 1.26\times 10^{-5}\text{ sr}$) | Mean Waiting Time for 1 Single Thermal Photon (Whole Face) | Ratio vs. LWIR Photon Flux |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **400–650 nm** (Consumer RGB webcam with typical IR-cut filter) | $9.86 \times 10^{-25}$ | $3.18 \times 10^{-6}$ | **$8.00 \times 10^{-13}\text{ ph/s}$** | **$\approx 39{,}600\text{ years}$** | $1.1 \times 10^{27}\times$ lower |
| **400–700 nm** (Full visible RGB band) | $1.30 \times 10^{-22}$ | $4.50 \times 10^{-4}$ | **$1.13 \times 10^{-10}\text{ ph/s}$** | **$\approx 280\text{ years}$** | $7.74 \times 10^{24}\times$ lower |
| **700–1100 nm** (Hypothetical *bare* silicon CMOS with IR-cut filter physically removed, up to Si 1.12 eV bandgap) | $1.00 \times 10^{-12}$ | $5.42 \times 10^{6}$ | **$1.36\text{ ph/s}$** ($\sim 1.4 \times 10^{-4}\text{ ph/pixel/s}$ on $100\times 100$ ROI) | $\approx 0.73\text{ s}$ (whole face); **$\sim 2\text{ hours}$ per pixel** | $6.43 \times 10^{14}\times$ lower |
| **8–14 µm (LWIR)** (Uncooled VOx / a-Si microbolometer thermal camera) | **$63.83$** | **$3.48 \times 10^{21}$** | **$8.76 \times 10^{14}\text{ ph/s}$** | $1.1 \times 10^{-15}\text{ s}$ | **Baseline ($1\times$)** |

### 4.2 Why No Software, Stacking, or Deep Learning Can Bypass G1

1. **Zero direct thermal signal in silicon RGB:** Every pixel on a laptop webcam receives $\sim 10^5\text{–}10^7\text{ photons/s}$ of *reflected* visible room light, whereas self-emitted $310\text{ K}$ thermal radiation delivers **one photon across the entire face every 280 to 39,600 years** (i.e., literally **0 thermal photons** in every video frame MirrXor will ever record).
2. **Even removing the IR-cut filter fails:** Silicon's indirect bandgap ($E_g \approx 1.12\text{ eV}$, cutoff $\approx 1.11\ \mu\text{m}$) stops responding nearly an order of magnitude shorter than the $9.34\ \mu\text{m}$ human thermal peak. Even with an IR-cut-stripped silicon sensor in pitch darkness, $1.4 \times 10^{-4}\text{ thermal photons/pixel/s}$ is buried $10^5\text{–}10^6\times$ below room-temperature CMOS dark current ($\sim 10\text{–}100\text{ e}^-/\text{pixel/s}$) and $>10^{10}\times$ below reflected ambient NIR light.
3. **Why LWIR cameras are physically delicate too:** Even in the 8–14 µm LWIR band where photons are abundant, a **$+1.0\ ^\circ\text{C}$** temperature rise ($37.0 \to 38.0\ ^\circ\text{C}$) increases in-band radiance by only **$+1.44\%$** ($0.919\text{ W}\cdot\text{m}^{-2}\cdot\text{sr}^{-1}$). In a $22\ ^\circ\text{C}$ room, a mere **$-0.02$ change in skin emissivity** ($\varepsilon = 0.98 \to 0.96$ from facial sebum, moisturizer, makeup, or sweat film) introduces a **$-0.29\ ^\circ\text{C}$ apparent error**—which explains why even dedicated LWIR cameras fail without strict environmental control and an external blackbody reference (Section 6).

**Conclusion on Q1 / G1:** Direct temperature measurement from a consumer silicon RGB webcam is **physically impossible**. Any RGB-only system claiming to measure temperature or detect fever is necessarily relying on **indirect physiological/visual proxies** (Section 5) or **non-physical neural hallucination**.

---

## 5. Indirect RGB Proxies & Confounder Audit (RGB 间接代理指标与混杂因素审计)

Because silicon RGB cameras receive zero thermal photons, English and Chinese proposals for webcam-based fever or temperature estimation fall into four indirect mechanisms: (1) facial flushing / erythema color shifts, (2) tachycardia via Liebermeister's rule, (3) fever-associated tachypnea, and (4) RGB-to-thermal or RGB-to-temperature deep learning. We audit each against objective clinical thermometers and real-world desk confounders.

### 5.1 Absence of Standalone RGB Clinical Validation & The Reality of "RGB-Thermal" Literature

A critical finding of our live PubMed/PMC/Crossref search is the **complete absence of Tier 1A clinical validations showing an RGB-only webcam accurately estimating core temperature or screening fever** against oral, tympanic, or core thermometers.

Every peer-reviewed contactless clinical infection-screening system using an RGB camera in fact pairs it with a **dedicated LWIR thermal camera** (and sometimes a stereo depth sensor):
- **Sun et al. (2017)** (*Int J Infect Dis*, `PMID:28093314`, `PMC7110473`, $n=16$ influenza-like illness + 22 controls): CMOS visible camera extracted rPPG HR, while an **IRT thermal camera** measured facial skin temperature and nasal respiratory rate; combined logistic regression achieved **87.5% sensitivity** and **91.7% NPV**.
- **Negishi et al. (2018, 2019, 2020)** (*IEEE EMBC*, `PMID:30441322`, `PMID:31946564`; *Sensors*, `PMID:32294973`, `PMC7218727`, $n=28$ seasonal influenza + 22 healthy controls): RGB measured BVP/HR ($r=0.87$) and aligned landmarks, while **IRT measured body temperature ($r=0.71$) and nasal RR ($r=0.87$)**; 3-vital SVM achieved **85.7% sensitivity** and **90.1% specificity**.
- **Yang et al. (2022)** (*Sensors*, `PMID:35062589`, `PMC8777727`, $n=10$ healthy diverse-skin subjects): CNN RGB face/landmark detector mapped ROIs onto a **thermal camera** for body temperature; HR MAE was $2.70 \pm 2.28\text{ BPM}$ and RR MAE was $1.47 \pm 1.33\text{ breaths/min}$.
- **Unursaikhan et al. (2022)** (*Front Physiol*, `PMID:35812332`, `PMC9257080`, $n=154$ hospitalized PCR+ COVID-19 inpatients + 147 healthy volunteers, notably *afebrile* $<37.5\ ^\circ\text{C}$ on antivirals): VISC-Camera required **three sensors** (stereo depth camera for RR $r=0.93$, RGB for HR $r=0.97$, and **thermal camera** for BT $r=0.72$), achieving 91% sens / 90% spec (AUROC 0.97) in a hospitalized-inpatient vs healthy-control cohort (severe spectrum bias relative to ambulatory desk users).
- **Chinese engineering systems** (e.g., *J. Beijing Univ. Aeronaut. Astronaut.* dual-spectrum screening systems; **Gleichauf et al. 2023**, `PMID:37430829` for NICU) follow the identical architecture: **RGB for face/ROI tracking, LWIR + blackbody for temperature**.

Meanwhile, **RGB-to-thermal (visible-to-thermal) GAN/CNN papers** (e.g., **Jia et al. 2022**, *V2T-GAN*, `PMID:35336291`; **Cheema et al. 2022**, `PMID:35310577`; **Zhang et al. 2026**, `PMID:42848532`) solve cross-modal *structural* translation (night vision, semantic segmentation, face recognition) by hallucinating typical thermal textures from visible shapes. Because a febrile person ($38.5\ ^\circ\text{C}$) and an afebrile person ($36.7\ ^\circ\text{C}$) share identical visible facial geometry, generative RGB-to-thermal translation is **Tier 3 non-physical hallucination** for thermometry.

### 5.2 Facial Flushing / Vasodilation / Erythema Chrominance Shifts

Claiming fever from RGB facial redness fails on four independent physiological and optical grounds:

1. **Inverted fever-phase physiology:** During the *rising (chill/rigor)* phase of fever—when hypothalamic set-point increases—sympathetic output drives **cutaneous vasoconstriction and facial pallor**, not flushing! Cutaneous vasodilation and facial flushing appear primarily during *defervescence* (when the fever breaks and the body dumps heat), or during non-febrile hyperthermia (warm room, exercise), alcohol/niacin/spicy-food intake, rosacea, or emotional blushing.
2. **Weak erythema–temperature coupling and skin-tone bias (Fitzpatrick / MST):** **Bates-Jensen et al. (2024)** (*J Tissue Viability*, `PMID:39214728`) experimentally induced cutaneous erythema across diverse eumelanin skin tones and measured simultaneous thermal imaging and skin colorimetry. They found **weak correlation between temperature change and colorimetric erythema change**, and **significantly lower colorimetric erythema response in darker eumelanin skin tones** compared to lighter skin tones—demonstrating that visible-spectrum redness is both weakly coupled to local temperature and systematically discriminatory against darker skin!
3. **AWB and illumination CCT destruction:** Quantifying true skin redness ($a^*$ in CIELAB or $R-G$ Erythema Index) requires fixed white balance, daylight-matched lighting, and physical color-reference charts (**Seo et al. 2011**, `PMID:20923467`; **Whitmer et al. 2011**, `PMID:21342293`). On consumer webcams, Automatic White Balance (AWB) dynamically rescales R/G/B channel gains as ambient light shifts between $2700\text{ K}$ warm LEDs, monitor screen glow, and $6500\text{ K}$ daylight—fabricating or erasing apparent "flushing" far larger than any physiological microvascular color shift.
4. **Psychological stress / anxiety confounding:** **Mauriz et al. (2020)** (*Healthcare*, `PMID:32660004`, `PMC7551020`, $n=40$) demonstrated that acute state anxiety (STAI) strongly correlates with facial thermal/vasomotor shifts across the forehead ($r = 0.579, p < 0.001$), periorbital ($r = 0.394, p = 0.006$), and maxillary ($r = 0.328, p = 0.019$) regions during routine cognitive/clinical tasks without fever.

### 5.3 Tachycardia (Liebermeister's Rule) & Fever-Associated Tachypnea

Clinical physiology confirms real population-level slopes linking body temperature to heart rate (HR) and respiratory rate (RR), **yet large-scale clinical datasets simultaneously prove these slopes are far too noisy and confounded for standalone fever detection**:

| Study (Verified) | Population & Design | $\Delta\text{HR}/\Delta T$ (BPM/$^\circ$C) | $\Delta\text{RR}/\Delta T$ (breaths/min/$^\circ$C) | Why Standalone Fever Screening Fails |
| :--- | :--- | :--- | :--- | :--- |
| **Karjalainen & Viitasalo (1986)** (`PMID:2424378`, *Arch Intern Med*) | $n=27$ young men, 24 h Holter ECG during acute uncomplicated fever (mean axillary $38.4\ ^\circ\text{C}$) vs recovery | **+8.5 BPM/$^\circ$C** (within-person: 84.0 vs 66.5 BPM) | Not reported | Controlled within-person recovery study; healthy young males at rest/sleep, no ambulatory confounders. |
| **Kirschen et al. (2020)** (`PMID:31345594`, *Am J Emerg Med*) | $n=8{,}715$ local tertiary ED + **123.3M** weighted national U.S. adult ED visits (NHAMCS) | **+7.2 BPM/$^\circ$C** unadjusted (95% CI 6.2–8.3); **+6.9 BPM/$^\circ$C** adjusted nationally (10.4 locally) | Not reported | **Smoking gun on specificity:** Only **5.2%** of adult ED patients had $T > 38\ ^\circ\text{C}$, yet **28%** had $\text{HR} > 100\text{ BPM}$—meaning $>80\%$ of tachycardic patients were afebrile even in an ED. |
| **Jensen et al. (2019)** (`PMID:31536050`, *Acute Med*) | $n=4{,}493$ acutely admitted adult medical patients (prospective cohort) | **+7.2 ± 0.4** unadjusted; **+6.4 ± 0.4** adjusted (age, $\text{SpO}_2$, MAP) | **+1.4 ± 0.1** unadjusted; **+1.2 ± 0.1** adjusted (+2.3 ± 0.3 at $>38\ ^\circ\text{C}$) | Authors explicitly concluded: *"We only found a modest association between fever and changes in heart rate and respiratory rate."* |
| **Davies & Maconochie (2009)** (`PMID:19700579`, *Emerg Med J*) | $n=21{,}033$ (HR) & $14{,}487$ (RR) UK pediatric ED visits | **$\approx +10$ BPM/$^\circ$C** | Significant modest rise | Pediatric cohort; agitation not controlled; intended to separate fever tachycardia from shock, not to infer temperature. |
| **Bachur et al. (2019)** (`PMID:30659996`, *Acad Pediatr*) | $n=91{,}429$ children $<5\text{ y}$ in urban pediatric ED | Not primary | **+2.6 breaths/min/$^\circ$C** | Massive interpatient spread: at any fixed temperature, RR interquartile range spanned **4 to 16 breaths/min**. |
| **Lam et al. (2021)** (`PMID:34871260`, *Medicine*, Hong Kong) | $n=322$ ED children $\le 5\text{ y}$ with RT-PCR influenza reference | Triage HR DOR **1.16–1.54** | Triage RR DOR **0.78–1.53** | Combined linear discriminant model (age + HR + RR + T) yielded **18.3% sensitivity** (92.5% specificity)—clinically unusable. |

### 5.4 Desk-Work Confounder Audit Matrix (Why G4 Fails Catastrophically for RGB Proxies)

A typical $+1.5\ ^\circ\text{C}$ fever ($36.8 \to 38.3\ ^\circ\text{C}$) raises adult HR by only **$\sim 10\text{–}11\text{ BPM}$** (using Kirschen/Jensen's $\sim 6.9\text{–}7.2\text{ BPM}/^\circ\text{C}$) and adult RR by only **$\sim 1.8\text{–}2.1\text{ breaths/min}$** (which is smaller than or comparable to non-contact webcam RR estimation error of $\sim 1.5\text{–}2.5\text{ breaths/min}$). Compare that weak fever signal against routine desk-work confounders:

| Confounder at a Consumer Desk | Effect on RGB Flushing / Color | Effect on HR (BPM) | Effect on RR (breaths/min) | Net Impact on RGB Fever Proxy |
| :--- | :--- | :--- | :--- | :--- |
| **Inter-individual resting baseline spread** | Melanin & baseline vascularity vary drastically across Fitzpatrick I–VI | Resting HR spans $\sim 55\text{–}90\text{ BPM}$ ($\text{SD} \approx 10\text{–}12\text{ BPM} \equiv 1.5\text{–}1.7\ ^\circ\text{C}$!) | Resting RR spans $12\text{–}20\text{ /min}$ ($\text{IQR } 4\text{–}16$ in pediatrics) | Population-level thresholds unusable; even personal baselines drift with sleep, cycle, fitness. |
| **Recent brisk walk / stairs / exercise** | Strong cutaneous vasodilation & facial flushing | **$+15\text{ to }+50\text{ BPM}$** persisting 5–30 min | $+4\text{ to }+15\text{ /min}$ | Severe **false positive** (mimics $2\text{–}5\ ^\circ\text{C}$ fever). |
| **Ambient room warmth ($24\text{–}28\ ^\circ\text{C}$ vs $18\text{–}20\ ^\circ\text{C}$)** | Warm room triggers facial vasodilation; cold room triggers pallor | $+3\text{ to }+10\text{ BPM}$ under mild heat load | Minimal | Direct **false positive** in warm rooms; **false negative** in cool air-conditioned rooms. |
| **Psychological stress / meeting anxiety** | Sympathetic facial vasomotor/thermal shift ($r=0.579$ forehead, `PMID:32660004`) | **$+8\text{ to }+25\text{ BPM}$** | $+2\text{ to }+8\text{ /min}$ (or irregular breath-holding) | Severe **false positive** during ordinary work calls or deadlines. |
| **Caffeine / energy drinks / nicotine** | Mild peripheral vasomotor/thermogenic shift (`PMID:43092998`, `PMID:43024691`) | $+3\text{ to }+12\text{ BPM}$ + autonomic reactivity changes | Minimal to $+2\text{ /min}$ | Routine desk **false positive**. |
| **Camera AWB / AE / Monitor CCT ($2700\text{–}6500\text{ K}$)** | Channel gain shifts fabricate or erase $R-G$ / $a^*$ erythema (`PMID:20923467`) | Minor rPPG SNR drop on AWB steps | Minor | Destroys facial-color flushing reliability completely. |
| **Dark skin tone (Fitzpatrick IV–VI / MST 7–10)** | Melanin masks erythema change (`PMID:39214728`) | Reduced rPPG SNR under dim light | Minimal | Systematic **false negatives** and fairness failure on darker skin. |
| **Antipyretics (acetaminophen/ibuprofen) & beta-blockers / relative bradycardia** | Suppresses fever response | Beta-blockers blunt HR rise; **relative bradycardia (Faget's sign)** occurs in typhoid, *Legionella*, dengue, COVID-19 (`PMID:30048576`) | Blunted | Dangerous **false negatives** (false reassurance during serious infection). |

**Conclusion on Q2 / G2–G4:** No indirect RGB proxy—alone or combined—survives real-world desk confounding against objective clinical thermometry. **Strict NO-GO for RGB webcam fever or temperature estimation.**

---

## 6. Dedicated LWIR Thermal Cameras: Consumer Accessories vs. FDA / IEC 80601-2-59 Standards (红外热成像审计)

Even when upgrading from a silicon RGB webcam to a dedicated **$8\text{–}14\ \mu\text{m}$ LWIR thermal camera**, the evidence reveals a sharp boundary between **consumer uncalibrated mobile LWIR dongles** and **IEC 80601-2-59 compliant clinical screening systems**—and shows important physiological ceilings even for the latter.

### 6.1 Consumer Uncalibrated LWIR Dongles (FLIR One, Seek Thermal) Fail Clinical & Metrological Gates

Consumer smartphone-attachable thermal cameras (uncooled VOx / microbolometer arrays without an external blackbody reference) are built for qualitative relative heat visualization (building insulation, electrical hot spots), **not** absolute human core thermometry:

1. **Manufacturer accuracy specifications already fail IEC 80601-2-59 by 6×:**
   - Official **FLIR One Pro / FLIR ONE Gen 3** datasheets specify absolute measurement accuracy of **$\pm 3\ ^\circ\text{C}$ ($\pm 5.4\ ^\circ\text{F}$) or $\pm 5\%$** (typical, 60 s after startup in $15\text{–}35\ ^\circ\text{C}$ ambient), with NETD **70 mK** (Pro) or **150 mK** (Gen 3 / Pro LT).
   - Standard consumer **Seek Thermal Compact** datasheets ($206\times 156$ or $320\times 240$ CompactPRO) focus on qualitative thermal imaging ($-40\ ^\circ\text{C}$ to $330\ ^\circ\text{C}$) and omit medical-grade absolute accuracy specifications (Seek reserves $\pm 0.3\ ^\circ\text{C}$ claims strictly for its separate blackbody-calibrated *Seek Scan* kiosk system). **Kirimtat et al. (2020)** (*BMC Bioinformatics*, `PMID:32164529`, `PMC7069161`) compared FLIR One ($160\times 120$, noisier) vs Seek Compact PRO ($320\times 240$) solely for qualitative relative foot-lesion visualization, not core fever accuracy.
2. **Independent validation proves severe bias, huge random error, and failure of ML calibration:**
   - **Ramesh et al. (2026)** (*Sensors*, `PMID:41755233`, `PMC12944422`, $n=40$ healthy adults, **2,400 measurements**): Evaluated the **FLIR One Pro** against a consumer NCIT (iHealth PT3) in both static (Round 1) and repositioned dynamic (Round 2) protocols. The FLIR One Pro exhibited **3–11× worse repeatability** (intra-participant SD **$0.34\ ^\circ\text{C}$** static / **$0.30\ ^\circ\text{C}$** dynamic vs $0.030\text{–}0.092\ ^\circ\text{C}$ reference), a systematic mean bias of **$-1.42\ ^\circ\text{C}$** (R1) and **$-1.15\ ^\circ\text{C}$** (R2), and **95% Bland–Altman Limits of Agreement spanning $\approx 6\ ^\circ\text{C}$**! Crucially, training **10 machine-learning regression calibrators** removed systematic bias yet still left **$1.162\ ^\circ\text{C}$ MAE** (Quantile GBRT) and **$1.792\ ^\circ\text{C}$ RMSE** ($R^2 = 0.152$, Extra Trees). The authors concluded that **algorithmic calibration cannot compensate for fundamental consumer microbolometer hardware noise and drift**.
   - **Mah et al. (2021)** (*Biology*, `PMID:34943242`, `PMC8698704`, $n=30$ adults under controlled cooling/rewarming): Comparing 7 commercial devices against a medical-grade Welch-Allyn reference thermometer, the **FLIR One thermal camera was the least accurate device tested** (mean error **$-0.522\ ^\circ\text{C}$**, significantly different from gold standard), whereas the Braun left-ear tympanic thermometer achieved the closest agreement (mean error **$+0.044\ ^\circ\text{C}$**).
   - **Mazdeyasna et al. (2023)** (FDA/CDRH, *Sensors*, `PMID:37766064`, `PMC10536210`): Even with *professional* benchtop IRTs, operating across $18\text{–}32\ ^\circ\text{C}$ ambient temperature and $15\text{–}80\%$ RH **without an external blackbody (ETRS)** produced absolute errors up to **$0.97\ ^\circ\text{C}$**; adding an ETRS set at $36\text{–}37\ ^\circ\text{C}$ slashed absolute error to **$< 0.12\ ^\circ\text{C}$** (and $< 0.05\ ^\circ\text{C}$ at viewing angles $\theta < 30^\circ$).

### 6.2 FDA, IEC 80601-2-59, ISO/TR 13154, and GB/T 19146 Requirements for Clinical Thermal Screening

International (**IEC 80601-2-59** Ed. 2.0/2.1; **ISO/TR 13154:2017**), U.S. (**FDA CDRH Thermal Imaging Systems Guidance** & Regulatory Science Tools), and Chinese (**GB/T 19146-2010**, **GB/T 19665**, **YY 9706.256**, **NMPA Class II** `06-13-01`) standards establish strict prerequisites before *any* LWIR camera can be used for human elevated body temperature (EBT) screening:

1. **Anatomical target — Medial / Inner Canthus (眼内眦):** The inner canthus of the eye sits over branches of the internal carotid / ophthalmic arteries with thin skin and minimal subcutaneous fat, making it far less perturbed by sweat and ambient air currents than the forehead. FDA's large clinical studies confirm this empirically:
   - **Zhou et al. (2020)** (*J Biomed Opt*, `PMID:32921005`, `PMC7486803`, $n=596$ subjects vs oral thermometry, 17 facial sites): **inner canthi & full-face max achieved AUC 0.95–0.97** vs forehead max **AUC 0.86–0.87**.
   - **Wang et al. (2021)** (*Sensors*, `PMID:35009758`, `PMC8749858`, $n > 1{,}000$ subjects vs oral thermometry): ETRS-calibrated IRT targeting inner canthi / full-face max achieved clinical bias **$\pm 0.03\ ^\circ\text{C}$** ($\sigma < 0.3\ ^\circ\text{C}$) and **sensitivity/specificity 84%–94%**, outperforming forehead NCITs.
2. **External Temperature Reference Source (ETRS / 黑体):** Continuous in-scene blackbody calibrated at $36\text{–}37\ ^\circ\text{C}$ to cancel microbolometer shutter/ambient drift (**Ghassemi et al. 2018**, `PMID:30231046`; **Mazdeyasna et al. 2023**, `PMID:37766064`). Laboratory accuracy must meet **$\le \pm 0.5\ ^\circ\text{C}$** (IEC 80601-2-59) or **$\le \pm 0.4\ ^\circ\text{C}$** (GB/T 19146-2010).
3. **Controlled environment & single-subject workflow:** Room temperature typically controlled around **$18\text{–}24\ ^\circ\text{C}$** (RH $< 50\%$, no drafts, direct sunlight, or radiant heaters); subject acclimatization; **removal of eyeglasses** (glass is opaque to 8–14 µm LWIR!), hats, and hair; viewing angle $\theta < 30^\circ$; **one person screened at a time** (FDA explicitly states thermal imaging systems *"have not been shown to be effective or accurate when used to take the temperature of multiple people at the same time"*).
4. **Initial assessment only — mandatory clinical confirmation:** Both FDA and China's GB/T 19146 / NMPA classify compliant systems strictly as **initial screening tools**, never standalone fever diagnostics; any elevated reading must be confirmed with a clinical contact thermometer.

### 6.3 Real-World Screening Performance & Physiological Ceilings (Even With Dedicated IR Hardware)

Outside tightly controlled FDA lab rooms, non-contact infrared screening (both IRTs and forehead NCITs) suffers major accuracy degradation:

| Study (Verified) | Device & Setting | Reference Thermometer | Key Accuracy / Discrimination Results | Critical Takeaway |
| :--- | :--- | :--- | :--- | :--- |
| **Sullivan et al. (2021)** (FDA, `PMID:34764438`, *Sci Rep*) | 60 units across 6 commercial NCIT models; $n=1{,}113$ adults | Reference oral thermometer | Clinical bias **$-0.9$ to $+0.2\ ^\circ\text{C}$**; individual errors **$-3$ to $+2\ ^\circ\text{C}$**; **48%–88%** outside labeled accuracy; fever ($>38\ ^\circ\text{C}$) **Sens 0%–69%** | Even FDA-marketed forehead NCITs routinely miss fevers when uncalibrated. |
| **Aggarwal et al. (2020)** (`PMID:33043363`, *J Travel Med*) | Meta-analysis (19 studies) of NCITs & thermal scanners | Conventional clinical thermometers | Forehead NCIT: Sens **80.8%** (65.6–90.3%), Spec **92.0%**; Thermal scanners: Sens **81.8%** (75.8–86.6%), Spec **92.3%** | Thermal scanner sensitivity dropped in pandemic outbreak settings; **low PPV** at low fever prevalence. |
| **Lee et al. (2025)** (`PMID:39762771`, *BMC Infect Dis*) | Meta-analysis (34 studies, $N=28{,}996$; 5,358 febrile) | Clinical reference thermometers | NCIT (16 studies, 14,234 readings): Sens **70%** (54–82%), Spec **94%**; TAT: Sens **59%** (**48% adults** vs 77% children) | Substantial false-negative burden in adults even with dedicated IR hardware. |
| **Bitar et al. (2009)** (`PMID:19215720`, *Euro Surveill*) | 6 epidemic screening studies ($N=176\text{–}72{,}327$) | Clinical thermometers | Sensitivity **4.0%–89.6%**, Spec 75.4–99.6%; at 1% fever prevalence, PPV only **3.5%–65.4%** | Real-world border/public screening misses antipyretic-masked and early infections. |
| **Teunissen & Daanen (2011)** (`PMID:21329484`, *J Med Eng Technol*) | Inner-canthus IRT ($n=10$, rest/exercise/passive heat) | Esophageal core thermometer | Mean $\Delta(T_{\text{es}} - T_{\text{ca}}) = \mathbf{1.80 \pm 0.89\ ^\circ\text{C}}$; inconsistent across states | Inner canthus is **not** a stable core-temp estimator across exercise or thermal stress. |
| **Fernandes et al. (2016)** (`PMID:27839549`, *J Therm Biol*) | Inner-canthus IRT ($n=12$, rest/60 min exercise/recovery) | Intestinal telemetry pill ($T_c$) | Bias **$+0.61\ ^\circ\text{C}$** rest, **$-1.78\ ^\circ\text{C}$** exercise, **$-1.00\ ^\circ\text{C}$** recovery; **ICC = 0.49 (rest), $-0.14$ (exercise), $-0.25$ (recovery)** | Sweating & facial cooling invert inner-canthus tracking of core temperature during/after exertion. |
| **Niven et al. (2015)** (`PMID:26571241`, *Ann Intern Med*) & **Pecoraro et al. (2021)** (`PMID:33237494`, *Intern Emerg Med*) | Contact peripheral thermometers (75 studies $N=8{,}682$; 46 studies $N>12{,}000$) | Central catheters / rectal reference | Fever sensitivity **64%** (Niven) to **76–77%** (Pecoraro), Spec **96–98%**; adult febrile 95% LoA **$-1.44\text{ to }+1.46\ ^\circ\text{C}$** | Even *contact* peripheral thermometers have non-trivial scatter vs true central core temperature. |

---

## 7. Chinese Clinical Thermography & TCM *Han-Re* (寒热) Evidence Audit (中文医用红外热成像与中医寒热辨证证据审计)

A major contribution of this bilingual audit is cleanly separating **three fundamentally different constructs** that are routinely conflated in commercial wellness pitches:
1. **Instrument-measured core / clinical body temperature** (oral, tympanic, rectal, esophageal, axillary thermometry for fever $\ge 38.0\ ^\circ\text{C}$);
2. **Regional body-surface skin temperature maps ($\Delta T_{\text{skin}}$)** captured by Medical Infrared Thermography (医用红外热成像 / MIT);
3. **TCM practitioner *han-re* (寒热辨证) syndrome labels** (寒证/热证, 虚寒/实热, 阳虚/阴虚).

### 7.1 Greater China Clinical Fever-Screening Cohorts (Tier 1A/2)

Large prospective hospital studies from Hong Kong, Taiwan, and Mainland China strongly corroborate the FDA/international findings that **distance, ambient temperature, and site selection severely constrain non-contact infrared fever screening**:
- **Chan et al. (2013)** (*Hong Kong Med J*, `PMID:23535669`, $n=1{,}517$ ED patients, Queen Mary Hospital, 7.4% febrile $\ge 38\ ^\circ\text{C}$ vs oral/aural core temp): Remote IRT correlated only moderately with core temp (**$r = 0.36\text{–}0.44$**), decayed inversely with camera distance, achieved AUROC $\approx 0.80$, and missed **13% of febrile patients** even at an ultra-low $35\ ^\circ\text{C}$ alarm cutoff. The authors bluntly concluded: *"Forehead infrared thermography readings from a distance should be abandoned for fever screening."*
- **Chiang et al. (2008)** (*J Formos Med Assoc*, `PMID:19129054`, `PMC7135452`, $n=1{,}032$, Taipei): Distance and ambient discrepancy sharply reduced IRT–tympanic correlation ($r = 0.37\text{–}0.45$ at 10 m; AUROC $0.716\text{–}0.812$).
- **Ng et al. (2005)** (*Ann Trop Paediatr*, `PMID:16297301`, $n=567$ Hong Kong children, 1,000 paired readings): Forehead non-contact IR vs tympanic showed a **$-2.34\ ^\circ\text{C}$ mean bias**, 95% LoA **$0.26\text{–}4.42\ ^\circ\text{C}$**, and PPV of only **33.7%** (high false-positive burden).
- **Lai et al. (2022a, 2022b)** (*Risk Manag Healthc Policy*, `PMID:35300277`, $n=904$; *Front Public Health*, `PMID:36504995`, $n=1{,}860$, Chengdu Women's & Children's Central Hospital, vs mercury axillary reference): NCIT accuracy deteriorated significantly below **$18\ ^\circ\text{C}$** ambient; wrist specificity collapsed to **43.4%**; optimal site-specific cutoffs had to be recalibrated well below $37.5\ ^\circ\text{C}$ (neck $36.75\text{–}37.35\ ^\circ\text{C}$, forehead $36.45\text{–}36.65\ ^\circ\text{C}$).

### 7.2 Chinese Medical Infrared Thermography (医用红外热成像) & TCM *Han-Re* (寒热辨证)

In China and East Asia, medical LWIR thermography is widely researched as a functional imaging adjunct in pain medicine, vascular disease, rheumatology, and TCM pattern/constitution objective evaluation (**Liu et al. 2025**, *Eur J Med Res*, `PMID:39815375`, `PMC11737227`, reviewing 51 PubMed/Web of Science/CNKI articles). However, auditing the ground truth across this literature reveals **three decisive red lines**:

1. **TCM *Han-Re* (寒热) labels do NOT correspond to objective core body temperature:**
   - **Park et al. (2017)** (*Evid Based Complement Alternat Med*, `PMID:29387132`, `PMC5745660`, $n=551$ clinical patients classified by Korean Medicine doctors into Cold-prescription vs Heat-prescription groups): While *subjective* heat sensation significantly predicted Heat-pattern diagnosis ($\text{OR} = 1.68, p < 0.01$), **objectively measured body temperature showed NO significant difference between Heat and Cold groups in either sex** ($p = 0.383$ males; $p = 0.181$ females).
   - **Baek et al. (2018)** (*Evid Based Complement Alternat Med*, `PMID:29977315`, `PMC5994269`, $n=134$ women): Evaluated IRT tongue temperature, tongue color, Cold-Heat Pattern Questionnaire (CHPQ), and objective body temperature. Regional tongue IRT showed only weak correlations with CHPQ subfactors ($r = -0.171\text{ to }-0.203$; tongue luminance $r = 0.236\text{–}0.246$), and **objective body temperature did NOT correlate with CHPQ cold-heat factor scores**.
2. **Chinese TCM MIT studies measure *regional surface thermal differentials* ($\Delta T_{\text{skin}}$) against *practitioner syndrome labels or symptom scores* (Tier 2), not core fever:**
   - Foundational Beijing University of Chinese Medicine work (**Li Hongjuan / 李洪娟 et al.**, *J. Beijing Univ. Tradit. Chin. Med.* 2012, 35(1):42–44; 2015, 38(3):158–161) characterizes TCM "thermal structures" (热结构) by mapping relative LWIR surface gradients along the Governor Vessel (督脉), Conception Vessel (任脉, reporting Du > Ren by $\sim 1.5\ ^\circ\text{C}$ in balanced constitutions), Danzhong (膻中), Shenque (神阙), and Sanjiao (三焦) regions across practitioner-classified *yang-deficiency / cold* (阳虚/寒证) vs *heat* (热证) groups.
   - PubMed-indexed Chinese clinical trials using MIT confirm the exact same Tier 2 reference structure:
     - **Jia et al. (2020)** (*Zhongguo Zhen Jiu*, `PMID:32648395`, $n=70$ kidney-yang deficiency allergic rhinitis): measured regional nasal/projected-organ IRT surface temperatures against symptom VAS.
     - **Ju et al. (2023)** (*Zhonghua Nan Ke Xue*, `PMID:37847088`, $n=165$ damp-heat chronic prostatitis): tracked regional pelvic/perineal IRT surface temperatures ($30.5\text{–}34.3\ ^\circ\text{C}$) against NIH-CPSI and SAS scores.
     - **Huang et al. (2024)** (*Zhongguo Zhen Jiu*, `PMID:39318289`, $n=60$ Wagner grade 0 diabetic foot): used bilateral foot IRT asymmetry alongside Doppler blood-flow velocity and ABI—showing MIT tracks **local microvascular perfusion**, not core temperature.
     - **Deng et al. (2026)** (*Pain Res Manag*, `PMID:42841454`, `PMC13643950`, $n=84$ RCT in cold-dampness knee osteoarthritis): high-frequency warm acupuncture improved WOMAC pain ($p < 0.001$) and TCM syndrome scores ($p < 0.001$), **yet regional knee IRT temperature showed NO significant between-group difference ($p > 0.05$)**—illustrating dissociation even between TCM syndrome-score improvement and local skin thermography.
     - **Wang et al. (2023)** (*Heliyon*, `PMID:36873147`, `PMC9975089`, $n=300$ RA patients in Hangzhou): TCM heat-pattern vs cold-pattern classification aligned with systemic inflammatory markers (CRP, platelets, DAS28) and clinical symptoms rather than core febrile thermometry.
3. **Regulatory & hardware boundary in China:** Clinical MIT devices are **NMPA Class II medical devices** using calibrated LWIR imagers in draft-free acclimatized clinic rooms ($20\text{–}25\ ^\circ\text{C}$), and Chinese fever-screening systems use **LWIR + blackbody** (with RGB strictly for face/landmark localization). Neither Chinese clinical thermography nor TCM *han-re* literature provides any scientific bridge to infer core temperature, fever, or *han-re* status from a consumer RGB webcam.

---

## 8. Scoring the Preregistered Predictions (预注册预测评分)

Every prediction locked in commit `6e0ed5b` is scored transparently below against the live-retrieved evidence:

| ID | Pre-Search Prediction (Locked at `6e0ed5b`) | Verdict | Evidence & Post-Search Audit Notes |
| :--- | :--- | :--- | :--- |
| **P1** | Wien peak $\approx 9.34\text{–}9.35\ \mu\text{m}$ at $310.15\text{ K}$; visible $400\text{–}700\text{ nm}$ photon radiance $< 10^{-15}\text{ ph}\cdot\text{s}^{-1}\cdot\text{m}^{-2}\cdot\text{sr}^{-1}$; zero direct thermal photons on webcam pixel. | **PARTIALLY CONFIRMED** *(physics conclusion confirmed; pre-search radiance exponent corrected)* | Wien peak is exact ($\mathbf{9.343\ \mu\text{m}}$). However, exact Planck integration gives $Q_{400\text{–}700} = \mathbf{4.50 \times 10^{-4}}\text{ ph}\cdot\text{s}^{-1}\cdot\text{m}^{-2}\cdot\text{sr}^{-1}$ (and $3.18 \times 10^{-6}$ behind a $650\text{ nm}$ IR-cut filter)—larger than our loose $<10^{-15}$ pre-search guess! Even so, across an entire $200\text{ cm}^2$ face into a 2 mm webcam lens at 0.5 m, that is only **$1.13 \times 10^{-10}\text{ ph/s}$** (1 thermal photon every **280 years**, or every **39,600 years** with IR-cut), $7.74 \times 10^{24}\times$ below LWIR. Direct RGB thermal sensing remains physically impossible. |
| **P2** | Even without an IR-cut filter, Si bandgap ($\sim 1.1\ \mu\text{m}$) emission at $310\text{ K}$ stays astronomically below dark current and reflected NIR. | **CONFIRMED** | Exact integration over $700\text{–}1100\text{ nm}$ gives $1.36\text{ ph/s}$ across the entire face ($\sim 1.4 \times 10^{-4}\text{ ph/pixel/s}$)—still $10^5\text{–}10^6\times$ below room-temp CMOS dark current and $>10^{10}\times$ below ambient reflected NIR. |
| **P3** | Zero peer-reviewed EN or ZH RGB-only flushing/ML studies pass G2, G3, or G4 against objective core/oral/tympanic thermometers. | **CONFIRMED** | Zero Tier 1A RGB-only studies found. Erythema weakly correlates with temperature and is systematically attenuated on dark skin (`PMID:39214728`); AWB/CCT corrupts RGB skin redness (`PMID:20923467`); RGB-to-thermal GANs (`PMID:35336291`) hallucinate structure rather than measuring temperature. |
| **P4** | Liebermeister's rule ($\sim 7\text{–}10\text{ BPM}/^\circ\text{C}$ adults, $\sim 10\text{–}15$ children) & tachypnea ($\sim 2\text{–}3\text{ /min}/^\circ\text{C}$) confirmed physiologically, but fail standalone fever specificity. | **CONFIRMED** *(adult RR slope even smaller: $1.2\text{–}1.4\text{ /min}/^\circ\text{C}$)* | Confirmed in massive cohorts: Kirschen 2020 (`PMID:31345594`, 123.3M ED visits: $+6.9\text{–}7.2\text{ BPM}/^\circ\text{C}$, 28% tachycardic vs 5.2% febrile); Jensen 2019 (`PMID:31536050`, $n=4{,}493$: $+6.4\text{–}7.2\text{ BPM}/^\circ\text{C}$ and only $+1.2\text{–}1.4\text{ RR}/^\circ\text{C}$); Davies 2009 (`PMID:19700579`: $+10\text{ BPM}/^\circ\text{C}$ children); Bachur 2019 (`PMID:30659996`: $+2.6\text{ RR}/^\circ\text{C}$, IQR 4–16); Lam 2021 (`PMID:34871260`: LDA Sens 18.3%). |
| **P5** | Multi-vital screening depends on LWIR; removing thermal leaves RGB HR+RR failing G3/G4 at desk. | **CONFIRMED** | Sun 2017 (`PMID:28093314`), Negishi 2020 (`PMID:32294973`), Yang 2022 (`PMID:35062589`), and Unursaikhan 2022 (`PMID:35812332`) all require LWIR thermal sensors; removing thermal leaves only confounded HR/RR. |
| **P6** | Consumer LWIR dongles (FLIR One, Seek) specify $\pm 2\text{–}3\ ^\circ\text{C}$ / $\pm 5\%$ and fail IEC 80601-2-59 without ETRS. | **CONFIRMED** | FLIR One Pro/Gen 3 spec $\pm 3\ ^\circ\text{C}$ / $\pm 5\%$. Ramesh 2026 (`PMID:41755233`, 2,400 readings) found $-1.42\ ^\circ\text{C}$ bias, $\approx 6\ ^\circ\text{C}$ 95% LoA, and persistent $1.16\text{–}1.79\ ^\circ\text{C}$ error even after ML calibration; Mah 2021 (`PMID:34943242`) found FLIR One least accurate among 7 devices. |
| **P7** | Even IEC 80601-2-59 / FDA clinical LWIR shows real-world sensitivity dispersion and requires mandatory contact confirmation. | **CONFIRMED** *(with positive nuance for controlled FDA lab ceiling)* | FDA controlled inner-canthus + ETRS trials achieved an impressive ceiling (AUC $0.95\text{–}0.97$, Sens/Spec $84\text{–}94\%$, `PMID:32921005`, `PMID:35009758`), yet real-world/pandemic/exercise settings degrade sharply (`PMID:19215720` 4–89.6%; `PMID:23535669` $r=0.36\text{–}0.44$; `PMID:27839549` exercise ICC $-0.14$), and FDA/GB standards mandate single-person screening + contact thermometer confirmation. |
| **P8** | Chinese MIT & TCM *han-re* validate regional surface $\Delta T_{\text{skin}}$ / practitioner labels rather than core fever; CN engineering fever systems use LWIR+blackbody. | **CONFIRMED** | Park 2017 (`PMID:29387132`, $n=551$) & Baek 2018 (`PMID:29977315`, $n=134$) directly show objective core/body temp does **not** differ across Cold-Heat patterns; Chinese MIT trials (`PMID:32648395`, `PMID:37847088`, `PMID:39318289`, `PMID:42841454`, Li Hongjuan 2012/2015) map regional surface $\Delta T_{\text{skin}}$ against practitioner/symptom scores; CN fever screening relies on LWIR+blackbody (GB/T 19146). |
| **P9** | Final verdict prior: NO-GO RGB temp/fever; CONDITIONAL-GO non-thermometric HR/RR context; NO-GO consumer LWIR; CONDITIONAL-GO clinical IEC LWIR kiosk only; GO contact BLE/HealthKit thermometer. | **CONFIRMED** | Every single branch of the five-part architectural verdict holds cleanly under live-verified evidence. |

---

## 9. Actionable Product & Engineering Red Lines for MirrXor (产品与工程红线建议)

### 9.1 Hard Prohibitions (Never Ship)
1. **No temperature value ($^\circ\text{C}$ / $^\circ\text{F}$) from RGB video:** Never display an estimated body temperature, skin temperature, or "thermal map" derived from a MacBook or browser RGB webcam.
2. **No "fever", "febrile", "infection risk", or TCM "*han-re* (寒热)" labels from RGB video:** Do not infer fever from facial redness, rPPG HR spikes, RR shifts, or any combination thereof.
3. **No consumer USB/smartphone LWIR dongle support for body temperature or fever:** Do not integrate FLIR One or Seek Thermal consumer cameras as a fever/body-temperature feature; hardware random error ($\approx 6\ ^\circ\text{C}$ LoA) cannot be calibrated away in software (`PMID:41755233`).

### 9.2 Permitted & Recommended Alternatives
1. **Non-thermometric physiological baseline context (`CONDITIONAL-GO`):** If MirrXor's rPPG heart-rate pipeline meets its own validation gates, MirrXor may surface neutral, within-person autonomic/cardiorespiratory context—e.g., *"Resting pulse is +12 BPM above your 14-day seated baseline"*—explicitly noting benign everyday drivers (recent movement, caffeine, stress, warm room) and explicitly **never** suggesting fever or displaying a temperature estimate.
2. **External clinical contact thermometer & health-platform integration (`GO`):** For users who want body temperature tracked alongside MirrXor desk vitals:
   - Support **Apple Health (`HKQuantityTypeIdentifier.bodyTemperature`) / BLE clinical thermometer** imports (oral or calibrated tympanic preferred over forehead NCITs, `PMID:34943242`, `PMID:34764438`), always storing and displaying the **measurement site** (`oral`, `tympanic`, `axillary`, `forehead`).
   - Support **Apple Watch / Oura Ring overnight wrist/finger skin-temperature *deltas*** (`HKQuantityTypeIdentifier.appleSleepingWristTemperature`) strictly as **relative nocturnal trend offsets** ($\Delta T$ vs personal baseline, `PMID:38544080`), never converting a peripheral skin delta into an absolute core temperature reading.
3. **Enterprise / Clinical LWIR Kiosk Scope Boundary:** If MirrXor ever explores a clinical screening kiosk in the future, it must be treated as a separate **regulated medical-device product line** (FDA 510(k) / NMPA Class II), built on an **IEC 80601-2-59 / GB/T 19146 compliant LWIR camera + $36\text{–}37\ ^\circ\text{C}$ external blackbody ETRS**, inner-canthus ROI localization (using RGB strictly for landmark alignment), controlled room specs ($18\text{–}24\ ^\circ\text{C}$, RH $<50\%$), glasses-off single-subject workflow, and mandatory contact-thermometer confirmation.

---

## 10. Limitations & Deviations From Protocol (局限性与方案偏差说明)

- **Protocol adherence:** Section 1 (preregistration) was committed and pushed at `6e0ed5b` prior to any literature or web search and was preserved verbatim.
- **Transparency on P1 correction:** Our pre-search numeric guess for visible-band ($400\text{–}700\text{ nm}$) blackbody photon radiance ($<10^{-15}\text{ ph}\cdot\text{s}^{-1}\cdot\text{m}^{-2}\cdot\text{sr}^{-1}$) was overly extreme by 11 orders of magnitude relative to exact Planck integration ($4.50\times 10^{-4}\text{ ph}\cdot\text{s}^{-1}\cdot\text{m}^{-2}\cdot\text{sr}^{-1}$), though the aperture-integrated face flux ($1.13\times 10^{-10}\text{ ph/s}$, 1 photon per ~280 years) still confirms complete physical impossibility. We explicitly graded P1 as `PARTIALLY CONFIRMED`.
- **Chinese database indexing:** Full-text CNKI PDF downloads were not accessed behind paywalls; Chinese-language clinical and TCM evidence was therefore anchored to (a) PubMed/PMC-indexed Chinese & Korean peer-reviewed clinical trials (e.g., *Zhongguo Zhen Jiu*, *Zhonghua Nan Ke Xue*, *Hong Kong Med J*, *J Formos Med Assoc*, *Front Public Health*, *Risk Manag Healthc Policy*, *Heliyon*, *Evid Based Complement Alternat Med*), (b) verified Chinese national/regulatory standards (GB/T 19146-2010, GB/T 19665, NMPA Class II catalog), and (c) Beijing University of Chinese Medicine primary bibliographic records (Li Hongjuan et al., 2012, 2015).

---

## 11. Live-Verified Bibliography & Standards (实时核验参考文献与标准)

### A. Regulatory Standards & Hardware Specifications (Tier 0)
1. **IEC 80601-2-59:2017 / AMD1:2023 (Ed. 2.1).** *Medical electrical equipment — Part 2-59: Particular requirements for the basic safety and essential performance of screening thermographs for human febrile temperature screening.* International Electrotechnical Commission (FDA Recognized Consensus Standard).
2. **ISO/TR 13154:2017.** *Medical electrical equipment — Deployment, implementation and operational guidelines for identifying febrile humans using a screening thermograph.* International Organization for Standardization.
3. **U.S. Food and Drug Administration (FDA).** *Thermal Imaging Systems (Infrared Thermographic Systems / Thermal Imaging Cameras)* — Safety guidance & Regulatory Science Tools (*Infrared Thermographs — Methods for Evaluating Laboratory Performance*). [fda.gov](https://www.fda.gov/medical-devices/general-hospital-devices-and-supplies/thermal-imaging-systems-infrared-thermographic-systems-thermal-imaging-cameras)
4. **GB/T 19146-2010 (中国国家标准).** 《红外人体表面温度快速筛检仪》 (*Infrared devices for instant screening of human skin temperature*); companion standard **GB/T 19665**《红外成像人体表面测温筛查仪通用规范》; **NMPA**《医疗器械分类目录》(`06-13-01` 医用红外热像仪，第二类医疗器械).
5. **Teledyne FLIR.** *FLIR ONE Pro / FLIR ONE Gen 3 Technical Datasheets* (Accuracy: $\pm 3\ ^\circ\text{C}$ / $\pm 5\%$ typical; NETD 70 mK Pro / 150 mK Gen 3). **Seek Thermal.** *Seek Thermal Compact / CompactPRO Specification Sheets* (qualitative thermal imaging; separate blackbody-paired *Seek Scan* for $\pm 0.3\ ^\circ\text{C}$ screening).

### B. Clinical LWIR Thermography, NCITs, Consumer Thermal Cameras & Contact Thermometers (PubMed/PMC Verified)
6. **Zhou Y, Ghassemi P, Chen M, McBride D, Casamento JP, Pfefer TJ, Wang Q (2020).** Clinical evaluation of fever-screening thermography: impact of consensus guidelines and facial measurement location. *J Biomed Opt*. 25(9):097002. PMID: `32921005` | PMCID: `PMC7486803` | DOI: [10.1117/1.JBO.25.9.097002](https://doi.org/10.1117/1.JBO.25.9.097002)
7. **Wang Q, Zhou Y, Ghassemi P, McBride D, Casamento JP, Pfefer TJ (2021).** Infrared Thermography for Measuring Elevated Body Temperature: Clinical Accuracy, Calibration, and Evaluation. *Sensors (Basel)*. 22(1):215. PMID: `35009758` | PMCID: `PMC8749858` | DOI: [10.3390/s22010215](https://doi.org/10.3390/s22010215)
8. **Ghassemi P, Pfefer TJ, Casamento JP, Simpson R, Wang Q (2018).** Best practices for standardized performance testing of infrared thermographs intended for fever screening. *PLoS One*. 13(9):e0203302. PMID: `30231046` | PMCID: `PMC6145558` | DOI: [10.1371/journal.pone.0203302](https://doi.org/10.1371/journal.pone.0203302)
9. **Mazdeyasna S, Ghassemi P, Wang Q (2023).** Best Practices for Body Temperature Measurement with Infrared Thermography: External Factors Affecting Accuracy. *Sensors (Basel)*. 23(18):8011. PMID: `37766064` | PMCID: `PMC10536210` | DOI: [10.3390/s23188011](https://doi.org/10.3390/s23188011)
10. **Sullivan SJL, Rinaldi JE, Hariharan P, Casamento JP, Baek S, Seay N, Vesnovsky O, Topoleski LDT (2021).** Clinical evaluation of non-contact infrared thermometers. *Sci Rep*. 11:22079. PMID: `34764438` | PMCID: `PMC8586154` | DOI: [10.1038/s41598-021-99300-1](https://doi.org/10.1038/s41598-021-99300-1)
11. **Ramesh J, Loney T, Du Plessis S, Rivas H (2026).** Machine Learning Calibration of Smartphone-Based Infrared Thermal Cameras: Improved Bias and Persistent Random Error. *Sensors (Basel)*. 26(4):1295. PMID: `41755233` | PMCID: `PMC12944422` | DOI: [10.3390/s26041295](https://doi.org/10.3390/s26041295)
12. **Mah AJ, Ghazi Zadeh L, Khoshnam Tehrani M, Askari S, Gandjbakhche AH, Shadgan B (2021).** Studying the Accuracy and Function of Different Thermometry Techniques for Measuring Body Temperature. *Biology (Basel)*. 10(12):1327. PMID: `34943242` | PMCID: `PMC8698704` | DOI: [10.3390/biology10121327](https://doi.org/10.3390/biology10121327)
13. **Kirimtat A, Krejcar O, Selamat A, Herrera-Viedma E (2020).** FLIR vs SEEK thermal cameras in biomedicine: comparative diagnosis through infrared thermography. *BMC Bioinformatics*. 21(Suppl 2):88. PMID: `32164529` | PMCID: `PMC7069161` | DOI: [10.1186/s12859-020-3355-7](https://doi.org/10.1186/s12859-020-3355-7)
14. **Aggarwal N, Garg M, Dwarakanathan V, Gautam N, et al. (2020).** Diagnostic accuracy of non-contact infrared thermometers and thermal scanners: a systematic review and meta-analysis. *J Travel Med*. 27(8):taaa193. PMID: `33043363` | PMCID: `PMC7665626` | DOI: [10.1093/jtm/taaa193](https://doi.org/10.1093/jtm/taaa193)
15. **Lee KC, Lin YP, Tzeng YL, Liao WC (2025).** The impact of age on comparative diagnostic accuracy of temporal artery thermometers and non-contact infrared thermometers for fever detection: a systematic review and meta-analysis. *BMC Infect Dis*. 25:76. PMID: `39762771` | PMCID: `PMC11702092` | DOI: [10.1186/s12879-024-10332-0](https://doi.org/10.1186/s12879-024-10332-0)
16. **Bitar D, Goubar A, Desenclos JC (2009).** International travels and fever screening during epidemics: a literature review on the effectiveness and potential use of non-contact infrared thermometers. *Euro Surveill*. 14(6):19115. PMID: `19215720`
17. **Teunissen LP, Daanen HA (2011).** Infrared thermal imaging of the inner canthus of the eye as an estimator of body core temperature. *J Med Eng Technol*. 35(3-4):134–138. PMID: `21329484` | DOI: [10.3109/03091902.2011.554595](https://doi.org/10.3109/03091902.2011.554595)
18. **Fernandes AA, Moreira DG, Brito CJ, da Silva CD, et al. (2016).** Validity of inner canthus temperature recorded by infrared thermography as a non-invasive surrogate measure for core temperature at rest, during exercise and recovery. *J Therm Biol*. 62(Pt A):50–55. PMID: `27839549` | PMCID: `PMC7117007` | DOI: [10.1016/j.jtherbio.2016.09.010](https://doi.org/10.1016/j.jtherbio.2016.09.010)
19. **Ring EF, Ammer K (2012).** Infrared thermal imaging in medicine. *Physiol Meas*. 33(3):R33–R46. PMID: `22370242` | DOI: [10.1088/0967-3334/33/3/R33](https://doi.org/10.1088/0967-3334/33/3/R33)
20. **Niven DJ, Gaudet JE, Laupland KB, Mrklas KJ, Roberts DJ, Stelfox HT (2015).** Accuracy of peripheral thermometers for estimating temperature: a systematic review and meta-analysis. *Ann Intern Med*. 163(10):768–777. PMID: `26571241` | DOI: [10.7326/M15-1150](https://doi.org/10.7326/M15-1150)
21. **Pecoraro V, Petri D, Costantino G, Squizzato A, Moja L, Virgili G, Lucenteforte E (2021).** The diagnostic accuracy of digital, infrared and mercury-in-glass thermometers in measuring body temperature: a systematic review and network meta-analysis. *Intern Emerg Med*. 16(4):1071–1083. PMID: `33237494` | PMCID: `PMC7686821` | DOI: [10.1007/s11739-020-02556-0](https://doi.org/10.1007/s11739-020-02556-0)
22. **Kasl P, Keeler Bruce L, Hartogensis W, Dasgupta S, et al. (2024).** Utilizing Wearable Device Data for Syndromic Surveillance: A Fever Detection Approach. *Sensors (Basel)*. 24(6):1818. PMID: `38544080` | PMCID: `PMC10975930` | DOI: [10.3390/s24061818](https://doi.org/10.3390/s24061818)

### C. Indirect Proxies (Liebermeister's Rule, Tachypnea, Flushing, Confounders, RGB-Thermal Fusion)
23. **Kirschen GW, Singer DD, Thode HC Jr, Singer AJ (2020).** Relationship between body temperature and heart rate in adults and children: A local and national study. *Am J Emerg Med*. 38(5):929–933. PMID: `31345594` | DOI: [10.1016/j.ajem.2019.158355](https://doi.org/10.1016/j.ajem.2019.158355)
24. **Jensen MM, Kellett JG, Hallas P, Brabrand M (2019).** Fever increases heart rate and respiratory rate; a prospective observational study of acutely admitted medical patients. *Acute Med*. 18(3):154–156. PMID: `31536050`
25. **Karjalainen J, Viitasalo M (1986).** Fever and cardiac rhythm. *Arch Intern Med*. 146(6):1169–1171. PMID: `2424378`
26. **Davies P, Maconochie I (2009).** The relationship between body temperature, heart rate and respiratory rate in children. *Emerg Med J*. 26(9):641–643. PMID: `19700579` | DOI: [10.1136/emj.2008.061598](https://doi.org/10.1136/emj.2008.061598)
27. **Bachur RG, Michelson KA, Neuman MI, Monuteaux MC (2019).** Temperature-Adjusted Respiratory Rate for the Prediction of Childhood Pneumonia. *Acad Pediatr*. 19(4):435–440. PMID: `30659996` | DOI: [10.1016/j.acap.2018.11.015](https://doi.org/10.1016/j.acap.2018.11.015)
28. **Lam RPK, Chan KL, Cheung ACK, Wong KW, et al. (2021).** The limited value of triage vital signs in predicting influenza infection in children aged 5 years and under in the emergency department. *Medicine (Baltimore)*. 100(45):e27707. PMID: `34871260` | PMCID: `PMC8568403` | DOI: [10.1097/MD.0000000000027707](https://doi.org/10.1097/MD.0000000000027707)
29. **Ye F, Hatahet M, Youniss MA, Toklu HZ, Mazza JJ, Yale S (2018).** The Clinical Significance of Relative Bradycardia. *WMJ*. 117(2):73–78. PMID: `30048576`
30. **Bates-Jensen BM, Jordan K, Jewell W, Sonenblum SE (2024).** Thermal measurement of erythema across skin tones: Implications for clinical identification of early pressure injury. *J Tissue Viability*. 33(4):646–652. PMID: `39214728` | DOI: [10.1016/j.jtv.2024.08.002](https://doi.org/10.1016/j.jtv.2024.08.002)
31. **Seo SH, Kim JH, Kim JW, Kye YC, Ahn HH (2011).** Better understanding of digital photography for skin color measurement: With a special emphasis on light characteristics. *Skin Res Technol*. 17(3):312–318. PMID: `20923467` | DOI: [10.1111/j.1600-0846.2010.00468.x](https://doi.org/10.1111/j.1600-0846.2010.00468.x)
32. **Whitmer K, Barford B, Turner M, Sullivan D, Sommers M (2011).** Digital image analysis of facial erythema over time in persons with varied skin pigmentation. *Skin Res Technol*. 17(3):348–352. PMID: `21342293` | DOI: [10.1111/j.1600-0846.2011.00505.x](https://doi.org/10.1111/j.1600-0846.2011.00505.x)
33. **Mauriz E, Caloca-Amber S, Vázquez-Casares AM (2020).** Effect of Facial Skin Temperature on the Perception of Anxiety: A Pilot Study. *Healthcare (Basel)*. 8(3):206. PMID: `32660004` | PMCID: `PMC7551020` | DOI: [10.3390/healthcare8030206](https://doi.org/10.3390/healthcare8030206)
34. **Lamp P, Sprod LK, Cobble DD, et al. (2026).** The effects of a single dose of caffeine on autonomic cardiovascular control. *Clin Physiol Funct Imaging*. PMID: `43024691` | PMCID: `PMC13766603` | DOI: [10.1111/cpf.70108](https://doi.org/10.1111/cpf.70108)
35. **Ercan Karakaya Z, Günalan E, Mutlu H (2026).** Thermal Responses During Sequential Carbohydrate Gel and Caffeine Intake Assessed by Infrared Thermography. *Nutrients*. 18(22):3880. PMID: `43092998` | PMCID: `PMC13806425` | DOI: [10.3390/nu18223880](https://doi.org/10.3390/nu18223880)
36. **Sun G, Nakayama Y, Dagdanpurev S, Abe S, Nishimura H, Kirimoto T, Matsui T (2017).** Remote sensing of multiple vital signs using a CMOS camera-equipped infrared thermography system and its clinical application in rapidly screening patients with suspected infectious diseases. *Int J Infect Dis*. 55:113–117. PMID: `28093314` | PMCID: `PMC7110473` | DOI: [10.1016/j.ijid.2017.01.007](https://doi.org/10.1016/j.ijid.2017.01.007)
37. **Negishi T, Sun G, Liu H, Sato S, Matsui T, Kirimoto T (2018).** Stable Contactless Sensing of Vital Signs Using RGB-Thermal Image Fusion System with Facial Tracking for Infection Screening. *Annu Int Conf IEEE Eng Med Biol Soc*. 2018:4371–4374. PMID: `30441322` | DOI: [10.1109/EMBC.2018.8513300](https://doi.org/10.1109/EMBC.2018.8513300)
38. **Negishi T, Sun G, Sato S, Liu H, Matsui T, Abe S, Nishimura H, Kirimoto T (2019).** Infection Screening System Using Thermography and CCD Camera with Good Stability and Swiftness for Non-contact Vital-Signs Measurement by Feature Matching and MUSIC Algorithm. *Annu Int Conf IEEE Eng Med Biol Soc*. 2019:3183–3186. PMID: `31946564` | DOI: [10.1109/EMBC.2019.8857027](https://doi.org/10.1109/EMBC.2019.8857027)
39. **Negishi T, Abe S, Matsui T, Liu H, Kurosawa M, Kirimoto T, Sun G (2020).** Contactless Vital Signs Measurement System Using RGB-Thermal Image Sensors and Its Clinical Screening Test on Patients with Seasonal Influenza. *Sensors (Basel)*. 20(8):2171. PMID: `32294973` | PMCID: `PMC7218727` | DOI: [10.3390/s20082171](https://doi.org/10.3390/s20082171)
40. **Yang F, He S, Sadanand S, Yusuf A, Bolic M (2022).** Contactless Measurement of Vital Signs Using Thermal and RGB Cameras: A Study of COVID-19-Related Health Monitoring. *Sensors (Basel)*. 22(2):627. PMID: `35062589` | PMCID: `PMC8777727` | DOI: [10.3390/s22020627](https://doi.org/10.3390/s22020627)
41. **Unursaikhan B, Amarsanaa G, Sun G, Hashimoto K, et al. (2022).** Development of a Novel Vital-Signs-Based Infection Screening Composite-Type Camera With Truncus Motion Removal Algorithm to Detect COVID-19 Within 10 Seconds and Its Clinical Validation. *Front Physiol*. 13:905931. PMID: `35812332` | PMCID: `PMC9257080` | DOI: [10.3389/fphys.2022.905931](https://doi.org/10.3389/fphys.2022.905931)
42. **Gleichauf J, Hennemann L, Fahlbusch FB, Hofmann O, et al. (2023).** Sensor Fusion for the Robust Detection of Facial Regions of Neonates Using Neural Networks. *Sensors (Basel)*. 23(10):4910. PMID: `37430829` | PMCID: `PMC10223875` | DOI: [10.3390/s23104910](https://doi.org/10.3390/s23104910)
43. **Jia R, Chen X, Li T, et al. (2022).** V2T-GAN: Three-Level Refined Light-Weight GAN with Cascaded Guidance for Visible-to-Thermal Translation. *Sensors (Basel)*. 22(6):2119. PMID: `35336291` | PMCID: `PMC8949294` | DOI: [10.3390/s22062119](https://doi.org/10.3390/s22062119)
44. **Cheema U, Ahmad M, Han D, Moon S (2022).** Heterogeneous Visible-Thermal and Visible-Infrared Face Recognition Using Cross-Modality Discriminator Network and Unit-Class Loss. *Comput Intell Neurosci*. 2022:4623368. PMID: `35310577` | PMCID: `PMC8933114` | DOI: [10.1155/2022/4623368](https://doi.org/10.1155/2022/4623368)
45. **Zhang R, Meng F, Qiu Z, et al. (2026).** Spectrum-Adaptive Modulation for Generalizable RGB-to-Thermal Semantic Segmentation. *IEEE Trans Image Process*. PMID: `42848532` | DOI: [10.1109/TIP.2026.3736812](https://doi.org/10.1109/TIP.2026.3736812)

### D. Chinese Clinical Thermography, Greater China Screening Cohorts & TCM *Han-Re* (寒热) Literature
46. **Chan LS, Lo JL, Kumana CR, Cheung BM (2013).** Utility of infrared thermography for screening febrile subjects. *Hong Kong Med J*. 19(2):109–115. PMID: `23535669`
47. **Chiang MF, Lin PW, Lin LF, Chiou HY, Chien CW, Chu SF, Chiu WT (2008).** Mass screening of suspected febrile patients with remote-sensing infrared thermography: alarm temperature and optimal distance. *J Formos Med Assoc*. 107(12):937–944. PMID: `19129054` | PMCID: `PMC7135452` | DOI: [10.1016/S0929-6646(09)60017-6](https://doi.org/10.1016/S0929-6646(09)60017-6)
48. **Ng DK, Chan CH, Lee RS, Leung LC (2005).** Non-contact infrared thermometry temperature measurement for screening fever in children. *Ann Trop Paediatr*. 25(4):267–275. PMID: `16297301` | DOI: [10.1179/146532805X72412](https://doi.org/10.1179/146532805X72412)
49. **Lai F, Li X, Wang Q, Luo Y, et al. (2022a).** Reliability of Non-Contact Infrared Thermometers for Fever Screening Under COVID-19. *Risk Manag Healthc Policy*. 15:447–456. PMID: `35300277` | PMCID: `PMC8922455` | DOI: [10.2147/RMHP.S357567](https://doi.org/10.2147/RMHP.S357567)
50. **Lai F, Li X, Liu T, Wang X, et al. (2022b).** Optimal diagnostic fever thresholds using non-contact infrared thermometers under COVID-19. *Front Public Health*. 10:985553. PMID: `36504995` | PMCID: `PMC9730337` | DOI: [10.3389/fpubh.2022.985553](https://doi.org/10.3389/fpubh.2022.985553)
51. **Liu Q, Li M, Wang W, Jin S (2025).** Infrared thermography in clinical practice: a literature review. *Eur J Med Res*. 30:33. PMID: `39815375` | PMCID: `PMC11737227` | DOI: [10.1186/s40001-025-02278-z](https://doi.org/10.1186/s40001-025-02278-z)
52. **Park YJ, Nam JH, Yim MH, Kim H, Kim JY (2017).** A Study on the Diagnostic Elements of Cold-Heat Pattern Identification by Korean Medicine Doctors: Association with Objective and Subjective Body Temperature. *Evid Based Complement Alternat Med*. 2017:7593056. PMID: `29387132` | PMCID: `PMC5745660` | DOI: [10.1155/2017/7593056](https://doi.org/10.1155/2017/7593056)
53. **Baek SW, Lee JM, Park YB, Park YJ (2018).** Relationship between Tongue Temperature Estimated by Infrared Thermography, Tongue Color, and Cold-Heat Pathological Patterns: A Retrospective Chart Review Study. *Evid Based Complement Alternat Med*. 2018:6841460. PMID: `29977315` | PMCID: `PMC5994269` | DOI: [10.1155/2018/6841460](https://doi.org/10.1155/2018/6841460)
54. **Li Hongjuan (李洪娟) et al. (2012, 2015).** 《证候的热力学研究初探》 (*Journal of Beijing University of Traditional Chinese Medicine* / 《北京中医药大学学报》, 2012, 35(1):42–44); 《非平衡态热力学理论在证候热力学中的应用》 (*Journal of Beijing University of Traditional Chinese Medicine* / 《北京中医药大学学报》, 2015, 38(3):158–161).
55. **Jia YF, Zhao JP, Wen ZH, Xie Q (2020).** [Clinical observation of herb-separated moxibustion combining western medication on allergic rhinitis of kidney-yang deficiency type and correlation with infrared thermal imaging]. *Zhongguo Zhen Jiu* (《中国针灸》). 40(7):709–713. PMID: `32648395` | DOI: [10.13703/j.0255-2930.20190613-0001](https://doi.org/10.13703/j.0255-2930.20190613-0001)
56. **Ju BJ, Wang ZL, Li X, Chen RB (2023).** [Effect of bird-induced anus-lifting surgery combined with oral Relinqing Granules on LUTS/CP with damp heat syndrome: Evaluation by infrared thermal imaging]. *Zhonghua Nan Ke Xue* (《中华男科学杂志》). 29(4):348–354. PMID: `37847088`
57. **Huang Z, Li Y, Jiang Y, Yan Y (2024).** [Acupuncture artery technique at Zusanli (ST 36) for Wagner grade 0 diabetic foot]. *Zhongguo Zhen Jiu* (《中国针灸》). 44(9):1008–1014. PMID: `39318289` | DOI: [10.13703/j.0255-2930.20231214-k0001](https://doi.org/10.13703/j.0255-2930.20231214-k0001)
58. **Deng H, Su Q, Wang Y, Wang J (2026).** Frequency-Dependent Effects of Warm Needle Acupuncture in Patients With Knee Osteoarthritis With Cold-Dampness Obstruction Syndrome: A Randomized Controlled Trial. *Pain Res Manag*. 2026:1674261. PMID: `42841454` | PMCID: `PMC13643950` | DOI: [10.1155/prm/1674261](https://doi.org/10.1155/prm/1674261)
59. **Wang W, Guan J, Li Z, Wang X (2023).** Rheumatoid arthritis characteristics and classification of heat and cold patterns—an observational study. *Heliyon*. 9(2):e13439. PMID: `36873147` | PMCID: `PMC9975089` | DOI: [10.1016/j.heliyon.2023.e13439](https://doi.org/10.1016/j.heliyon.2023.e13439)
