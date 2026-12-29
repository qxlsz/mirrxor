# Desk-Work rPPG Scout: Webcam Pulse Datasets During Natural Typing & Head Motion

**MirrXor Sprint 01 · Trial 1/200** · Verified **2026-12-29 (Pacific time)** via live primary-source REST APIs (Zenodo, Mendeley Data, Figshare, DataCite, Hugging Face, GitHub, OSF), official university dataset pages, and anonymous HTTP `HEAD` checks.

**Epistemic & safety boundary:** Zero participant files, raw media archives, or model weights were downloaded; no login accounts, EULA applications, paid services, cameras, external messages, or Hub uploads were used. Every external dataset below is strictly `metadata_only_untested` or `blocked_or_empty_untested`. Runnable tests in this directory exercise **deterministic synthetic fixtures only** and do not establish real physiological accuracy.

Machine-readable catalog (**18 newly verified entries, 100% disjoint from [research/registry.csv](../../research/registry.csv)**): [candidates.csv](candidates.csv).

---

## 1. Executive Verdict

1. **No openly downloadable English or Chinese dataset currently pairs raw frontal webcam video with synchronized contact PPG/ECG during *natural keyboard typing*.**
   - Every true desk-typing / computer-work dataset with synchronized cardiac ground truth is either **feature-only without raw video** (**SWELL-KW**, Radboud Univ), **academic-EULA gated** (**iBVP** keyboard+mouse+reading & **RLAP** 58 Chinese students — both already in `research/registry.csv`), or **restricted on ScienceDB** (**Weitao Dang 2026** 147-adult 4-level computer n-back video layer & **ZJXU-MOTION** — both verified `restricted access` via DataCite).
2. **However, 9 genuinely downloadable synchronized references *beyond* `research/registry.csv` exist right now** (plus 1 major free-login desk benchmark, **UBFC-Phys**) covering **out-of-plane head motion, talking, natural lighting, home webcams, and multi-region/driving motion** across English and Chinese-region sources:
   - **Best open direct head-motion + talking baseline beyond registry (English):** **MR-NIRP Indoor & Driving** (Rice Univ / MERL — two public Google Drive folders linked directly on the official Rice page, HTTP 200; broadband RGB + NIR + synchronized finger pulse oximeter; explicitly contrasts stationary vs. out-of-plane head motion, mirror glances, talking, and laughing).
   - **Fastest open direct 10-minute webcam + ECG reference (English, noncommercial):** **rPPG-10** (Univ of Lisbon, Mendeley Data `10.17632/bx8982xgwt.1` — 122.0 MB ZIP, 26 subjects × 10 min natural lighting, synchronized ECG `.npy`, `CC BY-NC-SA 4.0`, pre-cropped 64×64 forehead/cheek ROIs).
   - **Largest open `CC BY 4.0` real-home webcam/IR set (English):** **ARPOS** (Univ of St Andrews, Zenodo `6522389` — 40 home participants, 9.97 GB, variable fps, color+IR ROIs + Wellue pulse oximeter).
   - **Best open Chinese-region downloadable sample sets beyond registry:** **MPU-rPPG Sample** (Macao Polytechnic Univ, *Scientific Data* 2026, Figshare `29377835` — 7.81 GB `CC BY 4.0` sample of 2K/60fps RGB + CMS60D oximeter PPG, HTTP `HEAD 200`) and **PhysDrive Sample** (HKUST-GZ, NeurIPS 2025, HF `canliu0312/PhysDrive_sample` — 808.0 MB HTTP `HEAD 200` 1-subject raw RGB/IR + 6 ground truths, **flagged for license conflict**).
   - **Strongest desk-interaction head-motion + speech cohort requiring only a free account (English/French):** **UBFC-Phys** (Univ Bourgogne, IEEE DataPort Open Access `ubfc-phys-2`, 56 subjects × Rest / Speech / Arithmetic at a desk, 35 fps webcam + 64 Hz Empatica E4 BVP, `CC BY 4.0`).

---

## 2. Truly Downloadable Synchronized References Beyond `research/registry.csv`

All 18 entries in [candidates.csv](candidates.csv) are programmatically verified to have **zero ID or URL overlap** with the 107 existing entries in [research/registry.csv](../../research/registry.csv).

### Tier A — Open Direct Downloads (Anonymous API/HEAD Verified 2026-12-29)

| ID | Dataset (Lang/Region) | Desk / Head-Motion Scope | Scale & Verified Size | Video & Synchronized Reference | Verification | License & Weight Rights | Primary Link |
|---|---|---|---|---|---|---|---|
| `mr_nirp_indoor` | **MR-NIRP Indoor** (Rice/MERL, `en`) | Stationary vs. **small out-of-plane head motions & talking** | 8 subjects, 15 videos | Broadband RGB + 940 nm NIR; synced finger pulse oximeter | Public Drive folder HTTP 200 | Academic citation notice (no SPDX) · **Unsettled** | [Rice MR-NIRP](https://computationalimaging.rice.edu/mr-nirp-dataset/) |
| `mr_nirp_driving` | **MR-NIRP Driving** (Rice/MERL, `en`) | **Natural head turns** (mirrors/looking around), talking, laughing, still | 19 subjects, 190 videos | Broadband RGB + 940/975 nm NIR; synced finger pulse oximeter | Public Drive folder HTTP 200 | Academic citation notice (no SPDX) · **Unsettled** | [Rice MR-NIRP](https://computationalimaging.rice.edu/mr-nirp-dataset/) |
| `rppg_10` | **rPPG-10** (Univ of Lisbon, `en`) | 10-min seated natural lighting (no typing task) | 26 subjects × 10 min; `122.0 MB` ZIP | Webcam AVI pre-cropped to 3 ROIs (forehead + cheeks, 64×64); **synced ECG `.npy`** + Fitzpatrick/env `.xlsx` | Mendeley API + SHA-256 verified | `CC BY-NC-SA 4.0` (DataCite) · **Research-only** | [Mendeley `bx8982xgwt/1`](https://data.mendeley.com/datasets/bx8982xgwt/1) |
| `arpos` | **ARPOS** (Univ of St Andrews, `en`) | Real homes, variable fps, rest + light exercise | 40 participants; 40 ZIPs = `9.97 GB` | Color + IR facial ROIs (forehead/cheeks/lips) + distance; Wellue oximeter (subset Apple Watch S6) | Zenodo API + DataCite verified | `CC BY 4.0` · **Privacy unsettled** | [Zenodo `6522389`](https://zenodo.org/records/6522389) |
| `mpu_rppg_sample` | **MPU-rPPG Sample** (Macao Polytechnic Univ, `zh_en`) | Multi-region (face/limbs), rest to high-intensity motion *(sample of 50-person cohort)* | 10 files = `7.81 GB` (1 MKV + 4 MP4 + 5 CSV); full >500 GB gated | 2K / 60 fps RGB; synced CMS60D finger oximeter PPG + HR/SpO₂ | Figshare API + `HEAD 200` (`128.0 MB` MP4) | `CC BY 4.0` (DataCite sample) · **Privacy unsettled** | [Figshare `29377835`](https://doi.org/10.6084/m9.figshare.29377835.v1) |
| `physdrive_sample` | **PhysDrive Sample** (HKUST-GZ, NeurIPS 2025, `zh_en`) | In-vehicle driver head motion, talking, bumpy roads *(1 subject raw RGB/IR open)* | `808.0 MB` ZIP on HF; 1-subject RGB/IR + 48-subject mmWave | RGB.mp4 + IR.mp4; synced ECG + BVP + Resp + HR + RR + SpO₂ | HF API + `HEAD 200` (`807.98 MB`) | **CONFLICT:** HF `apache-2.0` vs. GitHub *"commercial banned"* | [GitHub `PhysDrive-Dataset`](https://github.com/WJULYW/PhysDrive-Dataset) |
| `aiva_rppg` | **AIVA** (Red.es / HI Iberia, `en`) | Facial video rPPG for HR & BP *(motion protocol unverified inside ZIP)* | `aiva-dataset.zip` = `7.09 GB` | Facial video archive; HR & BP references (sync format unverified) | Zenodo API + `HEAD 200` (`7.09 GB`) | `CC BY 4.0` · **Privacy unsettled** | [Zenodo `14764535`](https://zenodo.org/records/14764535) |
| `clbp_400_samples` | **CLBP-400 / 300 Samples** (`en`) | Real-world indoor/outdoor faces *(sample only; spot cuff BP/HR)* | `ClBP-300_samples.rar` = `807.6 MB`; full ~87 GB DUA | HD face videos + lux; electronic BP cuff SBP/DBP/HR (**no continuous PPG/ECG**) | Zenodo API + `HEAD 200` (`807.65 MB`) | `CC BY 4.0` (sample); DUA for full set · **Unsettled** | [Zenodo `19588969`](https://zenodo.org/records/19588969) |
| `driving_sim_rgb_bvp` | **Driving Simulator RGB+BVP** (`en`) | Driving simulator head motion *(extracted ROI RGB traces only)* | `RGB dataset.7z` = `55.3 MB` (79 CSVs) | **No raw video** (timestamped ROI R/G/B CSVs); UNIX-synced Empatica E4 BVP + HR | Zenodo API + `HEAD 200` (`55.30 MB`) | `CC BY 4.0` · **Permissive (de-identified CSVs)** | [Zenodo `16414189`](https://zenodo.org/records/16414189) |

### Tier B — High-Relevance Desk, Cognitive-Load & Chinese Motion Sets (Login / EULA / Restricted)

| ID | Dataset (Lang/Region) | Why It Matters for Desk / Typing / Head Motion | Verified Access Barrier | Primary Link |
|---|---|---|---|---|
| `ubfc_phys` | **UBFC-Phys** (`fr`, 56 subjects) | Desk social-stress protocol (T1 Rest, T2 Speech, T3 Arithmetic), 35 fps webcam + 64 Hz Empatica E4 BVP; natural head motion & facial expressions | `open_gated_login`: IEEE DataPort Open Access (`CC BY 4.0`) requires free IEEE account login; `search-data.ubfc.fr` is behind an Anubis Proof-of-Work challenge | [IEEE DataPort `ubfc-phys-2`](https://ieee-dataport.org/open-access/ubfc-phys-2) |
| `dang_cogload_2026` | **Four-Level Cognitive-Load Face-Video & ECG** (Weitao Dang, `zh`, **147 adults × 2 sessions ≥1 week apart!**) | Visual computer *n*-back task (5,870 1-min segments), 25 fps face video (1920×1200 & 640×400) + synchronized **250 Hz 7-lead ECG** + AUs + rPPG | `academic_eula`: DataCite confirms `300.07 GB` video layer (`10.57760/sciencedb.01bmq`) is **restricted access** (`COAR c_16ec`) | [DOI `10.57760/sciencedb.01bmq`](https://doi.org/10.57760/sciencedb.01bmq) |
| `zjxu_motion` | **ZJXU-MOTION** (Jiaxing Univ, `zh`, 2026) | Uncompressed 30 fps RGB + NIR video + BVP across motion, lighting, and codec compression (H.264/H.265/AV1/VP9) | `academic_eula`: DataCite confirms `1.59 TB` (`561 files`) is **restricted access** (`COAR c_16ec`) | [DOI `10.57760/sciencedb.29663`](https://doi.org/10.57760/sciencedb.29663) |
| `bh_rppg` | **BH-rPPG** (Beihang Univ, `zh`, 12 subjects) | Desk-lamp uneven indoor lighting at ~20 fps (Logitech C310 uncompressed) + 61 Hz CMS50E PPG | `academic_eula`: Official university/institute email request only (Gmail/163 rejected) | [GitHub `BH-rPPG-dataset`](https://github.com/yangze68/BH-rPPG-dataset) |
| `buaa_mihr` | **BUAA-MIHR** (Beihang Univ, `zh`, 15 subjects) | 11 controlled illumination levels (1–100 lux), 165 uncompressed 1-min videos + finger oximeter | `academic_eula`: Official institutional email request only | [DOI `10.1109/TIM.2020.3016414`](https://doi.org/10.1109/TIM.2020.3016414) |
| `ecg_fitness` | **ECG-Fitness** (CVUT, `en`, 17 subjects) | 30 fps RGB + 2-lead ECG during vigorous exercise (~200 GB); non-desk motion profile | `academic_eula`: Signed PDF request form required | [CVUT `ecg_fitness`](https://cmp.felk.cvut.cz/~spetlrad/ecg_fitness/) |

---

## 3. Critical Verification Catches (False Leads & Traps Caught Live)

| Lead | Common Claim | Verified Primary-Source Reality (2026-12-29) | Action |
|---|---|---|---|
| **LGI-PPGI** (`lgi_ppgi`) | Classic `CC BY 4.0` webcam head-rotation + talking benchmark | Author README states hosting was pulled; live HTTP `HEAD` on `gw.cancontrols.com/LGI_DATABASE/id1.zip` **timed out** (`rc=28`). | Do not depend on LGI-PPGI links; mark `unavailable_or_empty`. |
| **SWELL-KW** (`swell_kw`) | 25 knowledge workers typing/emailing at a desk with webcam + ECG | Official Radboud page confirms only **Noldus FaceReader outputs** (head orientation/AUs/emotions) are released — **zero raw webcam video**. | Exclude from rPPG video pipelines. |
| **rPPG in the Wild** (`rppg_in_the_wild_2024`, BRM 2024) | Online webcam rPPG dataset on Zenodo `14657719` & OSF `9eymv` | Both Zenodo and OSF APIs contain **only a 22 KB `.xlsx` table** + 614 KB `.docx` supplement — **zero videos or waveforms**. | Exclude from rPPG video pipelines. |
| **ZJXU-MOTION** & **Dang 2026 Cognitive-Load** | Chinese rPPG datasets hosted on ScienceDB | DataCite metadata verifies **COAR `restricted access` (`c_16ec`)** on both (`1.59 TB` and `300.07 GB` video layers). | Treat as EULA/request-gated, not open direct downloads. |
| **PhysDrive** (`physdrive_sample`) | NeurIPS 2025 Chinese multimodal rPPG dataset on HF `canliu0312/PhysDrive` | **License conflict:** HF card tags `apache-2.0`, GitHub has `MIT` code license, while GitHub README explicitly states *"Any commercial usage is banned."* Only **1 of 48 subjects** has open RGB/IR video. | Research-only until written license clarification; 1-subject video cannot support participant-disjoint evaluation. |
| **Zenodo `5590603`** | Appears in Zenodo `rPPG` dataset search (`32.77 GB`, `CC BY 4.0`) | DataCite & Zenodo metadata confirm it is **MIMIC-III contact PPG + ABP** (`MIMIC-III_ppg_dataset.h5`) with **zero facial video**. | Exclude from camera rPPG catalog. |
| **Thenar-rPPG** (`capruxel/thenar-rppg-hr-2026`) & **PsyPhys-Bench** (`FacePhys/PsyPhys-Bench`) | Recent HF `rppg` datasets (`2026`) | `thenar-rppg-hr-2026` targets the hand thenar and explicitly **excludes raw RGB/NIR/ECG**; `FacePhys/PsyPhys-Bench` contains evaluation indices/README only (`~10 KB`). | Exclude as raw facial-video references. |

---

## 4. Closest Baseline

To prevent moving goalposts, any desk-typing / head-motion rPPG challenger must beat **both** MirrXor's existing code baseline and the closest dataset baseline:

1. **Algorithmic baseline (in-repo):** MirrXor v0.1 ([mirror.py](../../mirror.py)) and v0.2 ([mirrxor.py](../../mirrxor.py)):
   - **Haar frontal cascade** redetected every 120 ms + exponential box smoothing (`0.75 / 0.25`) + fixed forehead/cheek rectangles + 30 Hz interpolation over 20 s disjoint windows.
   - **Raw POS** (1.6 s sliding normalization & overlap-add) with Hann spectral peak on 42–180 BPM, plus frozen **RhythmFormer** (`PURE_cross_RhythmFormer.pth`) as neural comparator.
   - **Existing motion gates:** face coverage `< 90%`, gaps `> 210 ms`, Haar box shift `> 19%` of width, 95th-percentile frame-to-frame RGB delta `> 5.0`, quality `< 0.18`, amplitude `< 0.0001`.
   - **Known weakness for desk typing:** Periodic subtle typing/desk vibration or small rhythmic head bobbing inside 0.7–3.0 Hz (42–180 BPM) produces frame-to-frame RGB changes **well below `5.0`** while injecting a narrowband peak that survives POS projection — causing confident, high-quality **false harmonic lock**.
2. **Dataset baseline (in-registry vs. beyond-registry):**
   - *Inside current registry (all EULA-gated):* **iBVP** (UCL, 32 subjects, explicit keyboard+mouse+screen-reading desk protocol + ear PPG + per-sample SQI) and **RLAP** (CCNU, 58 Chinese students across computer tasks + BVP). Already-tested open sets (**EMPD**, **MCD-rPPG**) are stationary/post-exercise, not desk typing or deliberate head motion.
   - *Closest open beyond-registry proxy:* **MR-NIRP Indoor + Driving** (paired stationary vs. out-of-plane head motion + talking + finger pulse oximeter) paired with **rPPG-10** (10-min natural-lighting webcam + synchronized ECG) and **UBFC-Phys** (free IEEE login, 56 subjects across desk Rest/Speech/Arithmetic + E4 BVP).

---

## 5. Decisive Test

### Stage A — Runnable Synthetic Desk-Motion Confounder Test (Executed & Passing Now)

Implemented in pure Python 3.9+ stdlib in [desk_rppg_check.py](desk_rppg_check.py) and tested by [test_desk_rppg.py](test_desk_rppg.py) (re-implementing `mirror.py`'s exact POS + Hann DFT + gate math, plus a candidate **motion-coherence harmonic guard** that abstains with `motion_harmonic_lock` when the rPPG spectral peak falls within ±2 BPM of a simultaneously tracked head/ROI displacement spectral peak with quality ≥ 0.25).

**Reproduce locally (zero dependencies, < 1 s):**
```sh
python3 -m unittest discover -s experiments/desk-rppg -t experiments/desk-rppg -v
python3 experiments/desk-rppg/desk_rppg_check.py
```

**Observed deterministic synthetic fixture results (`synthetic_fixture_only: true`):**

| Synthetic 20 s Scenario (30 Hz) | True BPM | Baseline POS (`mirror.py` gates) | Candidate + Motion-Coherence Guard | Decisive Takeaway |
|---|---:|---|---|---|
| `clean_seated_72bpm` | 72 | `72 BPM` (err `0`) | `72 BPM` (err `0`) | Zero regression on clean seated pulse. |
| `typing_cadence_confounder_108bpm` | 72 | **`108 BPM` (err `+36`, accepted!)** | **Abstains (`motion_harmonic_lock`, peak `108`)** | Exposes silent false-lock blind spot in current `p95 > 5` gate; motion-coherence guard eliminates the +36 BPM confident error. |
| `typing_out_of_band_4p2hz` | 72 | `72 BPM` (err `0`) | `72 BPM` (err `0`) | Harmless out-of-band typing vibration (4.2 Hz) does not trigger false abstention. |
| `keyboard_glance_gap_300ms` | 72 | Abstains (`gap`) | Abstains (`gap`) | Preserves >210 ms look-down-at-keyboard dropout protection. |
| `large_head_turn_rgb_jump` | 72 | Abstains (`motion`) | Abstains (`motion`) | Preserves existing large-motion rejection. |
| `frozen_frame_control` | — | Abstains (`insufficient_signal`) | Abstains (`insufficient_signal`) | Preserves static-frame control abstention. |

### Stage B — Pre-Registered Real-Data Decisive Test (After Rights Clearance, Not Executed Here)

Once rights clearance is granted for a next trial:
1. **Primary head-motion & talking contrast (no login required):** Run **MR-NIRP Indoor** (stationary vs. out-of-plane head motion + talking) and **MR-NIRP Driving** (mirror-check head turns) comparing:
   - *Baseline:* MirrXor v0.1 Haar + raw POS + existing gates (and frozen RhythmFormer).
   - *Challenger:* Apache-2.0 **MediaPipe Face Landmarker v1** 478-point cheek/forehead mesh ROIs + POS + **3D head-pose / ROI-centroid motion-coherence harmonic guard** (Stage A logic driven by real landmark translation/rotation traces).
2. **Primary natural-lighting & desk-stress contrast:** Add **UBFC-Phys** (T1 Rest vs. T2 Speech vs. T3 Arithmetic, via free IEEE DataPort login) and **rPPG-10** (10-min ECG ground truth, research-only, testing POS spectral stability without face-tracking confounders).
3. **Falsifiable pass/fail criteria (aligned with [docs/experiment-sequence.json](../../docs/experiment-sequence.json)):**
   - **Participant-disjoint splits** (all recordings/tasks of a person kept together; 10,000-replicate paired participant bootstrap, seed 42).
   - **Promote challenger over baseline** only if on the **head-motion / speech tasks**: (a) catastrophic error rate (`|err| > 10 BPM` on accepted windows) drops by `≥ 5 percentage points` (or matched-window participant-macro MAE improves by `≥ 2 BPM` with lower 95% CI `> 0`), (b) stationary/rest MAE regresses by `≤ 0.5 BPM`, (c) stationary coverage drops by `≤ 5%`, and (d) 100% of synthetic/frozen rejection controls still abstain.

### Stage C — Closing the Natural-Typing Gap (Prospective Consented Pilot Extension)

Because no open dataset pairs raw webcam RGB + synchronized ECG/PPG with natural typing, extend [docs/calibration-pilot.md](../../docs/calibration-pilot.md) with a **single-operator consented desk-typing block** (5 min quiet reading + 5 min natural typing with anonymized keystroke-rate timestamps only — never key content — plus Polar H10 chest ECG / ≥100 Hz finger PPG and zero audio) to test whether real keystroke cadence couples into facial rPPG harmonics.

---

## 6. Limitations

1. **No open raw-video natural-typing dataset exists yet:** Every open direct dataset in Tier A tests head motion, talking, driving, home lighting, or long-duration seated viewing rather than actual keyboard typing.
2. **ROI-only crops limit tracking evaluation:** Both **rPPG-10** (64×64 forehead/cheek AVIs) and **ARPOS** (forehead/cheek/lip crops) omit full frames, so they cannot evaluate face detection, Haar-box drift, or MediaPipe mesh stabilization under head yaw/pitch.
3. **Reference sensor caveats:** **UBFC-Phys** and **Zenodo `16414189`** use wrist Empatica E4 BVP, which suffers wrist motion artifacts during typing/gestures; **ARPOS** mixes Wellue oximeters with Apple Watch S6 on a subset; **CLBP-400** provides only spot cuff BP/HR rather than continuous PPG/ECG.
4. **Rights & biometric privacy remain distinct from open download:** `CC BY 4.0` on identifiable face videos (**ARPOS**, **MPU-rPPG Sample**, **AIVA**, **UBFC-Phys**, **CLBP-400**) does not grant biometric/personality clearance for redistributing trained commercial weights. **rPPG-10** is `CC BY-NC-SA 4.0` (noncommercial), and **PhysDrive** has an explicit commercial ban contradicting its HF `apache-2.0` tag.
5. **Single-session dominance:** Among all 18 candidates, only **Dang 2026 (`10.57760/sciencedb.01bmq`, restricted)** documents multi-session separation (`≥ 1 week apart`); none of the open direct downloads test multi-day personal calibration.
6. **Metadata-only & synthetic scope:** Live API/HEAD checks prove reachability and byte sizes only — not container integrity, clock drift, or label quality inside archives. Stage A proves algorithmic behavior on synthetic signals only.

---

## 7. Recommendation & Handoff

1. **Immediate next engineering sprint (zero EULA wait, permissive code):** Implement the **MediaPipe Face Landmarker v1 (`Apache-2.0`) + head-pose/ROI-centroid motion-coherence harmonic guard** inside an experimental branch harness, verified first against the synthetic desk-typing suite in [desk_rppg_check.py](desk_rppg_check.py).
2. **First beyond-registry real-data benchmark (pending rights review):** Prioritize **MR-NIRP Indoor + Driving** (direct open head-motion + talking + finger oximeter) and **UBFC-Phys** (free IEEE account, 56-person desk Rest/Speech/Arithmetic) for full-frame tracking + motion-guard testing; use **MPU-rPPG Sample** (7.81 GB `CC BY 4.0`) as the fastest Chinese-region high-fps sanity check, and keep **rPPG-10** strictly for noncommercial 10-minute ECG spectral stability benchmarks.
3. **High-value EULA requests to file separately (if academic eligibility applies):** File requests for **Dang 2026 Cognitive-Load (`10.57760/sciencedb.01bmq`)** (147 adults × 2 sessions ≥1 week apart + 250 Hz 7-lead ECG during computer n-back — uniquely bridges desk work AND multi-day longitudinal validation!), **iBVP** (explicit keyboard+mouse desk activity), and **ZJXU-MOTION** (`10.57760/sciencedb.29663`, motion + codec compression).
4. **Do not waste time on:** `LGI-PPGI` (dead host), `SWELL-KW` (no raw video), `rPPG in the wild` Zenodo `14657719` (spreadsheet only), `Zenodo 5590603` (contact PPG only), or `PhysDrive` for commercial paths (license conflict + 1-subject video).
