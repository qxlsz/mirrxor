# Bilingual Acoustic-Only Evidence Review: Stress, Fatigue, Vocal Strain, and TCM *Wen-Zhen*

**Status at this commit: preregistered questions, inclusion criteria, acoustic-only privacy filter, falsifiable decision gates, and quantitative predictions only.** No literature search has been run for this review, no audio has been downloaded or recorded, and microphone permissions remain off. Literature findings, live-verified evidence tables, prediction scorecards, and the final MirrXor experiment ranking will be appended below Section 1 in a subsequent commit. Any later modification to a locked line in Section 1 will be explicitly logged as a deviation.

---

## 1. Locked Before the Search (Preregistration)

### 1.1 Decision Record

- **Claim and gap.** Following MirrXor's initial acoustic review (which prioritized quiet-breath rate and kept microphone access off by default), the next candidate acoustic endpoints are acute physiological stress, sleep-deprivation fatigue, vocal-cord strain/fatigue, and Traditional Chinese Medicine (TCM) auscultation / listening diagnosis (*wen-zhen*, 闻诊). The repository has not yet systematically evaluated whether **purely nonverbal acoustic cues** (strictly excluding transcripts, words, phonemes, and semantic meaning) generalize out-of-speaker against **independent objective instruments** rather than subjective questionnaires or practitioner ratings, nor whether short acoustic feature frames remain safe from speech reconstruction.
- **Closest rivals.** Any acoustic-only predictor must outperform low-burden non-acoustic baselines to justify microphone consent and privacy risk:
  1. A constant personal baseline or circadian / time-of-day prior (especially for sleep-deprivation fatigue and diurnal cortisol/stress variation).
  2. Simple covariates: age, sex, self-reported hours awake, caffeine intake, or self-reported daily voice-use duration.
  3. Existing MirrXor contactless camera rPPG or paired wearable HR/HRV streams (for autonomic stress/arousal).
- **Value of the review.** A rigorous bilingual synthesis with hard objective-reference separation and falsifiable gates yields a clear Go / Conditional-Go / No-Go ranking for MirrXor's next small acoustic-only experiment, identifies whether within-person personal calibration is mandatory, and defines the exact feature-level privacy boundary before any sensor code is written.
- **Decisive evidence.** Peer-reviewed primary human studies (in English or Chinese) scoring strictly nonverbal acoustic features from air microphones against independent objective physiological or anatomical instruments, evaluated on held-out speakers (and, where reported, directly contrasting zero-shot cross-speaker performance with within-person personal calibration).
- **Bounds and compute rule.** Live-verified public bibliographic metadata, abstracts, and open full texts only. Zero audio downloads, zero microphone access, zero model training or heavy local compute, and zero production code edits.

### 1.2 Preregistered Research Questions

1. **Q1 (Objective generalization & personal calibration):** Across acute physiological stress (`T1`), sleep-deprivation fatigue (`T2`), and vocal-cord strain / vocal fatigue (`T3`), which specific acoustic-only targets (if any) generalize out-of-speaker against independent objective instruments, and what is the measured within-person personal-calibration gain versus cross-person zero-shot performance?
2. **Q2 (Chinese & TCM *wen-zhen* evidence and dominant confounders):** What is the exact state of Chinese-language and TCM *wen-zhen* (闻诊 / 声诊) acoustic research: how many primary studies validate against independent objective physiological instruments versus clinician ratings or self-report questionnaires, and which confounding variables (speaking task, microphone distance/hardware, room reverberation, emotional state, caffeine/hydration/circadian timing) dominate?
3. **Q3 (Acoustic-only privacy boundary):** Can short acoustic feature frames stored or transmitted without raw waveforms remain non-reconstructible into intelligible speech, or where does the empirical speech-inversion threshold sit across feature types (frame-level MFCC/mel/SSL sequences vs coarse window functionals vs non-lexical sustained vowels)?
4. **Q4 (Experiment ranking for MirrXor):** Based on the locked gates below, what is the Go / Conditional-Go / No-Go ranking for MirrXor's next small acoustic-only experiment after quiet-breath rate?

### 1.3 Acoustic-Only Privacy Filter (Strict Input Scope)

- **Included nonverbal acoustic features (strictly non-lexical):**
  - Fundamental frequency ($F_0$) central tendency, dispersion, and range.
  - Cycle-to-cycle perturbation: jitter (local, RAP, PPQ5) and shimmer (local, APQ3, APQ5, dB).
  - Harmonicity and noise ratios: Harmonics-to-Noise Ratio (HNR), Noise-to-Harmonics Ratio (NHR), glottal-to-noise excitation (GNE).
  - Cepstral measures: Cepstral Peak Prominence (CPP) and smoothed CPP (CPPS).
  - Spectral tilt, slope, and balance: $H_1-H_2$, alpha ratio, Hammarberg index, long-term average spectrum (LTAS) slope, spectral centroid/flux.
  - Amplitude modulation spectra, gross energy envelope statistics, and voiced/unvoiced ratio (without phone segmentation).
  - Standard acoustic paralinguistic feature sets (e.g., eGeMAPS / ComParE acoustic functionals) **only** when stripped of ASR, word, phoneme, and lexical features.
- **Strictly excluded inputs:**
  - Automatic Speech Recognition (ASR) transcripts, words, n-grams, sentiment/LLM text embeddings, linguistic/lexical/syntactic features, phoneme/phone-sequence decoders or phonetic posteriorgrams, and multimodal fusions that do not report an acoustic-only ablation.
- **Privacy-boundary audit tiers (for Q3):**
  - **Tier A (Dense frame sequences):** Frame-rate (10–30 ms hop) mel-spectrograms, MFCCs, filterbank energies, LPC/formant tracks, or self-supervised speech representations (wav2vec 2.0, HuBERT, WavLM).
  - **Tier B (Window-level statistical functionals):** Aggregated summary scalars (mean, SD, quantiles) computed over multi-second windows (e.g., 10–60 s) with raw frames discarded immediately.
  - **Tier C (Non-lexical elicitation):** Sustained vowels (e.g., 3–5 s `/a/`) containing no words or propositional speech content.

### 1.4 Ground-Truth Reference Classification (Strict Separation)

Every included primary study will be tagged into exactly one primary reference class. Subjective and practitioner-rated studies will be tallied and analyzed separately and **cannot** satisfy objective physiological validation gates.

| Class | Ground-Truth Reference | Counts as Objective Physiological / Anatomical Validation? | Examples |
|---|---|---|---|
| **O1** | **Concurrent or session-linked objective physiological/behavioral instrument** | **Yes** | Salivary cortisol or alpha-amylase (pre/post TSST or real-world stressor); continuous ECG/HRV, EDA, or blood pressure during stressor; PSG, actigraphy, or controlled sleep-deprivation lab protocol paired with Psychomotor Vigilance Task (PVT); electroglottography (EGG), aerodynamic phonation threshold pressure (PTP), or pre/post-load videolaryngostroboscopy. |
| **O2** | **Same-visit clinical/anatomical instrument (cross-sectional)** | **Yes (between-person structural only)** | Flexible/rigid laryngoscopy or videostroboscopy confirming structural vocal-fold pathology (nodules, edema, polyps, paresis, reflux laryngitis) or clinical lab assay from the same visit without within-session dynamic tracking. |
| **S1** | **Validated subjective scale or psychometric rating only** | **No** | Perceived Stress Scale (PSS), STAI, NASA-TLX, Karolinska/Stanford Sleepiness Scale (KSS/SSS), Visual Analog Scale (VAS) fatigue, Voice Handicap Index (VHI), Vocal Fatigue Index (VFI), clinician auditory-perceptual ratings (GRBAS, CAPE-V) without instrumental validation. |
| **S2** | **Practitioner syndrome differentiation, acted state, or unverified label** | **No** | TCM syndrome/constitution labels (辨证分型 / 体质辨识, e.g., 气虚, 阴虚, 肝郁, 痰湿) assigned by clinicians without objective physiological instrument; acted/simulated stress or fatigue; crowdsourced or unverified self-label. |

### 1.5 Candidate Targets

- **T1:** Acute physiological stress (autonomic / HPA-axis arousal).
- **T2:** Sleep-deprivation fatigue / objective sleepiness.
- **T3:** Vocal-cord strain / acute vocal fatigue / load-induced dysphonia.
- **T4:** TCM *wen-zhen* (闻诊 / 声诊) constitution or syndrome classification (including fatigue/stress-adjacent patterns such as *qi* deficiency 气虚, *yin* deficiency 阴虚, *liver qi* stagnation 肝郁).

### 1.6 Inclusion and Exclusion Criteria

- **Include:**
  1. Primary human empirical studies (English or Chinese) reporting nonverbal acoustic features for T1, T2, T3, or T4, with an explicit ground-truth reference (O1, O2, S1, or S2) and stated evaluation design (speaker-independent cross-validation/holdout, within-speaker longitudinal/pre-post, or group comparison).
  2. Methodological confounder studies quantifying how microphone type, mouth-to-mic distance, room reverberation, speaking task, emotion, caffeine, or hydration alter the target acoustic features ($F_0$, jitter, shimmer, HNR, CPP, spectral tilt).
  3. Acoustic-feature-to-speech inversion / privacy attack studies measuring intelligibility (WER or human listening) when reconstructing speech from non-waveform acoustic features (MFCCs, mel-filterbanks, pitch/formants, SSL embeddings, or aggregated functionals).
  4. Peer-reviewed journal and flagship conference papers (e.g., INTERSPEECH, ICASSP, JASA, Journal of Voice, Psychoneuroendocrinology, Sleep, IEEE TBME/TAFFC, Chinese core medical/TCM journals). Preprints and challenge overview papers are tracked separately and explicitly labeled as non-peer-reviewed or challenge benchmarks.
- **Exclude:**
  1. Non-human / animal studies.
  2. Purely lexical, ASR, or NLP studies without an acoustic-only ablation.
  3. Acted emotion corpora (e.g., RAVDESS, IEMOCAP, Emo-DB) lacking an objective stress/fatigue physiological reference (tracked only as methodological context, not as objective stress evidence).
  4. Contact-only sensors (neck-surface accelerometers, stethoscopes) as the sole evaluated input without an air-microphone arm (contact sensors such as EGG are valid as O1 *references*, not as the consumer input).
  5. Narrative/systematic reviews (used only as citation leads to primary studies, never double-counted as primary evidence).
  6. Any record whose DOI, PMID, URL, title, authors, and core numeric findings cannot be live-verified during the search.

### 1.7 Falsifiable Go / Conditional-Go / No-Go Gates

Each candidate target (`T1`–`T4`) is scored strictly against six binary gates (`Pass` / `Partial` / `Fail`):

| Gate | Requirement | Pass Criterion |
|---|---|---|
| **G1 · Objective Replication** | Independent objective validation | $\ge 2$ peer-reviewed primary studies from distinct teams using an **O1** (or **O2** for structural vocal strain) reference and an air microphone. |
| **G2 · Acoustic-Only Purity** | Zero lexical / ASR leakage | Reported metrics use strictly nonverbal acoustic features (Section 1.3), with zero words, transcripts, or phone decoders. |
| **G3 · Generalization & Calibration** | Beats non-acoustic baselines on held-out speakers or within-person | **G3-ZeroShot:** Speaker-independent (LOSO / held-out speakers) $\text{AUC} \ge 0.75$, $\text{UAR} \ge 70\%$, or $|r| \ge 0.45$ beating demographic/circadian baselines in $\ge 2$ cohorts.<br>**G3-Calibrated:** Documented within-person / baseline-normalized sensitivity (repeated-measures $|d| \ge 0.50$ or within-speaker $\text{AUC} \ge 0.75$ / $\text{UAR} \ge 70\%$) beating time-of-day/constant baselines in $\ge 2$ cohorts. |
| **G4 · Confounder & Mic Robustness** | Survives consumer recording conditions | Evidence that signal exceeds typical consumer microphone/distance/reverb/task variance, **or** a simple controlled elicitation (e.g., 5 s sustained vowel `/a/` at arm's length) that removes speaking-task and lexical confounders. |
| **G5 · Privacy Boundary Safety** | Non-reconstructible into intelligible speech | Required features either come from non-lexical elicitation (Tier C sustained vowel) **or** use coarse non-invertible window functionals (Tier B) without storing/transmitting Tier A dense frame sequences from natural speech. |
| **G6 · MirrXor Home Reference Feasibility** | Practical small pilot without a clinic | An objective reference (e.g., wearable ECG/HRV, actigraphy + PVT, calibrated vocal-load dose) costs $< \text{US}\$500$ and requires no invasive lab or clinic visit. |

**Decision rules:**
- **GO:** Passes G1, G2, **G3-ZeroShot**, G4, G5, and G6 — ready for a small acoustic-only consumer pilot after quiet-breath rate.
- **CONDITIONAL-GO:** Passes G1, G2, G5, and G6, fails G3-ZeroShot (or G4 under free speech), **but passes G3-Calibrated** and has a controllable elicitation protocol (G4 partial/controlled) — eligible *only* as a narrowly scoped within-person baseline-calibrated experiment with strict elicitation and privacy constraints.
- **NO-GO:** Fails G1, fails G2, fails both G3-ZeroShot and G3-Calibrated, or fails G5 (requires storing/transmitting reconstructible speech frames from natural speech).

### 1.8 Confounders to Audit Explicitly

Every target and Chinese/TCM study cluster will be checked against six recurring confounders:
1. **Speaking task & linguistic load:** Sustained vowel vs read passage vs spontaneous monologue vs stressful public speaking (TSST); cognitive/reading fluency confounding acoustic prosody.
2. **Microphone hardware & mouth-to-mic distance:** Consumer smartphone/laptop AGC, frequency response, proximity effect, and distance shifts altering jitter, shimmer, HNR, spectral tilt, and CPP.
3. **Room reverberation & background noise:** Reverberation ($T_{60}$) smearing harmonic structure and inflating noise/perturbation indices.
4. **Emotional & cognitive co-variation:** Affective arousal, anxiety, or embarrassment during recording masquerading as physiological stress or fatigue.
5. **Physiological state confounders:** Caffeine, hydration/superficial vocal-fold dryness, circadian time-of-day, allergic rhinitis, reflux, and smoking/alcohol.
6. **Evaluation leakage:** Same-speaker clips split across train and test folds, site/device confounding case vs control groups, or clinician raters hearing the voice before assigning labels (circularity).

### 1.9 Preregistered Quantitative Predictions

**Prior exposure disclosure:** These predictions are not blind; the author has prior domain knowledge of voice acoustics, paralinguistic challenges, privacy inversion attacks, and the repository's existing `china-papers.md` notes, but has run zero searches for this specific review prior to locking Section 1.

| ID | Falsifiable Prediction | Confidence |
|---|---|---:|
| **P1** | Cross-speaker zero-shot acoustic-only models for acute physiological stress validated against **O1** (salivary cortisol, ECG/HRV, EDA) will fail the strict GO bar (median speaker-independent AUC $< 0.75$ or UAR $< 70\%$, and acoustic–cortisol correlation $|r| < 0.40$). | 80% |
| **P2** | Across studies directly comparing cross-speaker zero-shot versus within-speaker baseline normalization / personal calibration on the same split, personal calibration will yield a measurable gain of at least $+5$ to $+15$ percentage points in AUC/UAR (or clear jump in within-person effect size). | 80% |
| **P3** | Acoustic-only sleep-deprivation fatigue studies validated against **O1** (PSG, actigraphy, or controlled sleep-deprivation hours + PVT) will show weak cross-speaker generalization (median speaker-independent UAR $< 70\%$ or high inter-speaker variance) and fail G3-ZeroShot. | 75% |
| **P4** | Sustained-vowel vocal-strain / dysphonia features (specifically **CPP/CPPS** and **HNR**) will show the strongest objective acoustic validity among T1–T3 (clinical O2 dysphonia screening AUC $\ge 0.80$), whereas acute non-clinical vocal loading / fatigue in healthy speakers will exhibit smaller, speaker-idiosyncratic shifts requiring personal calibration. | 80% |
| **P5** | At least $75\%$ of retrieved Chinese TCM *wen-zhen* (闻诊 / 声诊) acoustic studies on constitution, fatigue, or syndrome patterns will rely solely on **S1/S2** references (practitioner pattern diagnosis or questionnaires) rather than **O1/O2** objective instruments, and $< 20\%$ will report speaker-independent validation against an O1 instrument. | 85% |
| **P6** | At least two primary methodological studies will demonstrate that consumer microphone hardware, mouth-to-mic distance, room reverberation, or speaking task shifts jitter, shimmer, HNR, or CPP by a magnitude comparable to or larger than reported acute stress or fatigue shifts. | 85% |
| **P7** | Live-verified feature-inversion studies will demonstrate that dense frame-level acoustic features (10–25 ms MFCCs, mel-filterbanks, or SSL embeddings) can be reconstructed into intelligible speech (reported WER $< 40\%$ or high human intelligibility), falsifying the assumption that dropping raw waveforms alone protects speech privacy. | 90% |
| **P8** | No target will earn an unconditional **GO** for passive continuous speech; **T3 (vocal-cord strain / vocal fatigue via brief sustained-vowel `/a/` with within-person personal calibration)** will rank #1 (**Conditional-Go**), while **T4 (TCM *wen-zhen* syndrome classification)** will receive **No-Go**. | 75% |

### 1.10 Bilingual Search Plan

- **English sources:** PubMed, Europe PMC, Crossref, OpenAlex, arXiv, ISCA Archive (INTERSPEECH / ComParE), IEEE, ACM, Nature, Frontiers, *Journal of Voice*, *JASA*, *Psychoneuroendocrinology*, *Sleep*.
- **English query blocks:**
  - *Stress:* `(voice OR speech OR acoustic) AND (F0 OR pitch OR jitter OR shimmer OR HNR OR CPP OR "spectral tilt") AND ("salivary cortisol" OR HRV OR ECG OR TSST OR "acute stress") AND ("speaker-independent" OR "leave-one-subject-out" OR personalized)`
  - *Sleep-deprivation fatigue:* `(voice OR speech OR acoustic) AND ("sleep deprivation" OR "sleepiness" OR fatigue) AND (PSG OR polysomnography OR actigraphy OR PVT OR "hours awake") AND (acoustic OR prosody OR ComParE OR sleepiness)`
  - *Vocal strain / loading:* `(voice OR acoustic) AND ("vocal fatigue" OR "vocal loading" OR dysphonia OR "vocal fold") AND (CPP OR CPPS OR HNR OR jitter OR shimmer) AND (laryngoscopy OR stroboscopy OR electroglottography OR "phonation threshold pressure")`
  - *Confounders:* `(jitter OR shimmer OR HNR OR CPP OR CPPS) AND (microphone OR distance OR reverberation OR hydration OR caffeine OR "speaking task")`
  - *Privacy / feature inversion:* `("speech reconstruction" OR "acoustic feature inversion" OR "MFCC inversion" OR "privacy") AND (MFCC OR "mel spectrogram" OR "wav2vec" OR HuBERT OR "eGeMAPS" OR "paralinguistic") AND (intelligibility OR WER)`
- **Chinese sources:** CNKI / Wanfang / CQVIP / SciEngine / PubMed-indexed Chinese journals / Chinese TCM university journals (*中华中医药杂志*, *北京中医药大学学报*, *上海中医药大学学报*, *世界科学技术-中医药现代化*, *中国中西医结合杂志*, *听力学及言语疾病杂志*).
- **Chinese query blocks:**
  - *TCM wen-zhen:* `("闻诊" OR "声诊") AND ("声学特征" OR "基频" OR "微扰" OR "谐噪比" OR "倒谱" OR "共振峰") AND ("气虚" OR "阴虚" OR "体质" OR "证型" OR "疲劳" OR "客观化")`
  - *Chinese stress/fatigue/vocal strain:* `("嗓音" OR "语音" OR "声学特征") AND ("心理应激" OR "皮质醇" OR "心率变异性" OR "睡眠剥夺" OR "疲劳" OR "嗓音疲劳" OR "喉镜" OR "频闪喉镜" OR "声带")`

---

*End of Section 1 (locked prior to searching).*
