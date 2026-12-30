# Bilingual rPPG and Voice Dataset License & Hugging Face Release-Rights Registry

**Standing Rule (MirrXor):** Always verify upstream release rights—separating **training rights** from **derived-model-weight redistribution rights**—before any public Hugging Face release (Apache-2.0 / MIT / CC-BY). Audit both English and Chinese primary sources, including Traditional Chinese Medicine (TCM) auscultation/voice (闻诊/声诊) and clinical research corpora.

> **Disclaimer:** This document is a technical rights-audit and licensing engineering registry compiled from live primary dataset pages, EULAs, DUAs, repository licenses, and official papers. It is not formal legal advice; any borderline (Yellow) corpus requires counsel review or written licensor clearance prior to commercial or permissive public Hugging Face release.

---

## 1. Preregistration Lock (Committed Before Live Verification)

- **Lock date:** 2026-12-29
- **Branch:** `qxlsz/sprint-bilingual-dataset-licenses`
- **Base commit (`origin/main`):** `adadbb6511b01966c876809ee4c163f67ad29b2e`
- **Method:** Live-source primary-page verification only (official project sites, institutional DUA/EULA PDFs or pages, Zenodo/GitHub/Hugging Face/PhysioNet/Mendeley/Chinese portal manifests, and peer-reviewed dataset papers). **Zero dataset downloads, zero model downloads, zero local builds or heavy compute.**

### 1.1 Classification Rubric for Public Hugging Face Weight Release

Every audited dataset is evaluated along two orthogonal axes—**(A) Training Rights** and **(B) Derived Model Weight Redistribution Rights**—and assigned a fail-closed release tier specifically targeting a **public, permissive Hugging Face weight release (Apache-2.0 / MIT / CC-BY)**:

| Tier | Label | Criteria for Public Hugging Face Weight Release (Apache-2.0 / MIT / CC-BY) |
|---|---|---|
| **Green** | **Public HF Permissive Weights Allowed** | Explicit, unambiguous permissive open license on the **data itself** (e.g., CC0 1.0, CC BY 4.0, MIT, Apache-2.0, BSD, CDLA-Permissive-2.0) that permits both research and commercial training **and** imposes no restriction on publishing derived model weights publicly under Apache-2.0 / MIT / CC-BY (standard attribution/notice and citation requirements are acceptable). No gating, no per-release institutional sign-off, no NC clause, and no unresolved code-vs-data license mismatch. |
| **Yellow** | **Research/NC-Only Weights, ShareAlike, or Clearance Needed** | Training is permitted, **and** derived model weight release is *not* unconditionally cleared for permissive Apache-2.0 / MIT / CC-BY Hugging Face hosting due to one or more of: (1) Non-Commercial / academic-only license or EULA (e.g., CC BY-NC 4.0, academic-only DUA that permits open-science non-commercial checkpoints); (2) ShareAlike / Copyleft terms (e.g., CC BY-SA 4.0) creating derivative-licensing friction with Apache-2.0/MIT; (3) explicit requirement for written licensor permission/review before releasing weights; or (4) conflicting/ambiguous license metadata (e.g., Zenodo API vs paper README conflict) requiring written clarification before permissive HF upload. |
| **Red** | **Public HF Weights Barred / Derivative Redistribution Prohibited** | Any of the following fail-closed disqualifiers: (1) EULA/DUA explicitly prohibits redistribution of derivative works, trained models, or model weights (or confines use strictly to internal/institutional evaluation with no public model release); (2) license explicitly bars public distribution of models trained on biometric/clinical human data; (3) dataset has **no public license grant** or is closed/unavailable/clinical-only without an accessible licensing path; or (4) access terms explicitly forbid third-party transfer of data or derived artifacts outside the signing entity. |

**Tie-breaking & Fail-Closed Rules:**
1. **Code license ≠ Data license:** A GitHub repository licensed under MIT or Apache-2.0 does **not** clear underlying video/audio data unless the repository or official dataset card explicitly applies that license to the dataset files.
2. **Narrowest authoritative term governs:** Where a platform tag (e.g., Zenodo/HF metadata) conflicts with the authors' official EULA/README/paper, the narrower restriction governs until resolved in writing.
3. **Unlicensed biometric data defaults to Red:** Identifiable human facial video or clinical audio published without an explicit open license or redistribution grant is classified **Red** (or **Yellow** only if an official institutional EULA explicitly allows non-commercial academic model sharing upon approval).

### 1.2 Preregistered Audit Scope

- **Track A — Facial rPPG (English & Chinese):**
  - PURE (TU Ilmenau)
  - UBFC-rPPG (Université de Bourgogne)
  - UBFC-PHYS (Université de Bourgogne)
  - MMPD (Multi-domain Mobile Video Physiology Dataset)
  - VIPL-HR (ICT CAS, Chinese Academy of Sciences)
  - SCAMPS (Synthetic, Microsoft)
  - COHFACE (Idiap Research Institute)
  - MR-NIRP (Rice University — Indoor / Car)
  - BP4D+ (MMSE-HR, Binghamton University)
  - MCD-rPPG (Multi-Camera Dataset for rPPG)
  - RLAP-rPPG
  - HKBU / Chinese clinical & academic rPPG corpora (including HKBU-MARs / HKBU rPPG, EMPD [Taiyuan Univ. of Technology], PhyRec [NJUST], and any verified Chinese clinical rPPG releases such as BUAA-MIHR / PFF / clinical hospital corpora)
- **Track B — Breathing & Acoustic-Only Voice (English & Chinese, incl. TCM):**
  - ICBHI 2017 (Respiratory Sound Database)
  - Coswara (IISc Bangalore)
  - COUGHVID (EPFL)
  - SPRSound (Shanghai Jiao Tong University / SCMC pediatric respiratory)
  - HF_Lung_V1 (Heroic Faith / Taiwan)
  - Saarbrücken Voice Database (SVD, Universität des Saarlandes)
  - Chinese TCM auscultation / voice (闻诊 / 声诊) & related Chinese non-lexical/respiratory voice corpora (e.g., TCM voice/five-tone 五音 corpora, Su et al. TCM voice/pulse dataset, Emilia-NV / NVSpeech, Nonspeech7k, and any publicly documented TCM auscultation datasets found via Chinese & English primary searches)

### 1.3 Preregistered Research Questions

- **RQ1:** Which English and Chinese facial rPPG datasets carry an explicit, verified permissive license allowing public Hugging Face Apache-2.0 / MIT / CC-BY model weight release (**Green**)?
- **RQ2:** Which rPPG EULAs/DUAs explicitly prohibit or restrict **derived model weights** or derivative redistribution (**Red**), versus merely prohibiting raw dataset redistribution while permitting academic/NC checkpoints (**Yellow**)?
- **RQ3:** Does synthetic data (SCAMPS) provide a clean **Green** anchor for rPPG, or does Microsoft's license impose non-commercial / research-only restrictions?
- **RQ4:** Which English and Chinese breathing / respiratory / acoustic-only voice datasets are **Green** vs **Yellow** vs **Red** for public Hugging Face weights?
- **RQ5:** What publicly documented Chinese TCM auscultation/voice (闻诊/声诊) datasets exist, and do any clear permissive Hugging Face weight release?
- **RQ6:** What is the cleanest, legally airtight **clean-room Hugging Face release blueprint** (permissive Apache-2.0/MIT/CC-BY track vs separate NC research track) for MirrXor?

### 1.4 Preregistered Predictions (Falsifiable Before Search)

- **P1 (Real-human rPPG scarcity):** Fewer than 35% of audited real-human facial rPPG datasets will qualify as **Green**. Legacy academic benchmarks (PURE, UBFC-rPPG, VIPL-HR, COHFACE, BP4D+, MR-NIRP) are predicted to fall predominantly into **Yellow** or **Red** due to signed academic DUAs, non-commercial clauses, or restrictions on derivative redistribution.
- **P2 (Synthetic & newer open-science anchors):** Only a small subset of rPPG datasets—predicted to include recent Zenodo/CC-BY releases (e.g., MCD-rPPG, EMPD, potentially RLAP-rPPG) and possibly SCAMPS *if* published under MIT/CC-BY rather than MSR-LA NC—will qualify as **Green**. (Prediction to test critically: SCAMPS may actually be under a Microsoft research/non-commercial or custom license rather than pure MIT/CC-BY, which would flip it from Green to Yellow.)
- **P3 (Explicit derivative/weight restrictions):** At least 3 major facial rPPG datasets (specifically auditing COHFACE, BP4D+, VIPL-HR, MMPD, and UBFC-rPPG/UBFC-PHYS) will include EULA/DUA terms restricting derivative works, commercial exploitation of derived models, or redistribution outside the signing institution—blocking permissive HF release.
- **P4 (Code-vs-data license trap):** At least 3 datasets hosted on GitHub or Hugging Face will show a permissive code license (MIT/Apache-2.0) alongside a stricter or absent data license.
- **P5 (Acoustic/breathing higher Green rate than facial video):** Breathing and acoustic-only health datasets (ICBHI 2017, COUGHVID, SPRSound, Coswara) will exhibit a higher **Green** rate than identifiable facial rPPG datasets, whereas clinical voice/lung archives (SVD, HF_Lung_V1) are predicted to be **Yellow** or **Red** due to NC terms or absent commercial/derivative grants.
- **P6 (Chinese TCM auscultation scarcity):** Zero or at most one publicly documented Chinese TCM auscultation/voice (闻诊/声诊) dataset will achieve **Green** for raw-audio training and public permissive HF weight release; most Chinese TCM voice studies are predicted to be closed hospital cohorts (**Red**) or feature-only/NC releases (**Yellow**).

---

## 2. Live-Verified Audit Results *(Pending — Populated After Preregistration Push)*

*To be populated after live primary-source verification.*

## 3. EULA / DUA Clause Analysis: Raw Data vs. Derived Model Weights *(Pending)*

*To be populated after live primary-source verification.*

## 4. Preregistered Predictions Scorecard *(Pending)*

*To be populated after live primary-source verification.*

## 5. Clean-Room Hugging Face Release Blueprint *(Pending)*

*To be populated after live primary-source verification.*
