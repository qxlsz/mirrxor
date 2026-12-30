# Bilingual Physics & Clinical Evidence Audit: RGB Webcam Temperature, Fever Estimation, and Thermal Imaging
# 双语物理与临床证据审计：消费级 RGB 摄像头测温、发热筛查与红外热成像的科学红线

> **Status:** `PREREGISTERED (PRE-SEARCH)`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-fever-rgb-audit` (based on `origin/main` at `adadbb6`)
> **Protocol Lock:** This preregistration was authored, committed, and pushed **before any web or literature search** was executed. All research questions, inclusion/exclusion criteria, evidence tiers, falsifiable physics/clinical gates, confounder audit checklists, and pre-search predictions below are locked prior to evidence retrieval and will be preserved verbatim in the final report.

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

## 2. Live Evidence Synthesis (To Be Populated After Preregistration Commit)

*Locked pre-search. Live literature retrieval and physics calculations begin only after this preregistration is committed and pushed to `origin/qxlsz/sprint-fever-rgb-audit`.*
