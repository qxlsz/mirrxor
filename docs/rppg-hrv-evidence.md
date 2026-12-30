# Bilingual Evidence Review: Heart Rate Variability (HRV) & Autonomic Recovery from Consumer Facial rPPG (30 fps vs ≥60 fps)
# 双语系统证据综述：基于消费级 30 fps 与 ≥60 fps 面部远程光电容积脉搏波（rPPG）的心率变异性（HRV）与自主神经恢复评估

> **Status:** `PREREGISTERED (PRE-SEARCH)`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-rppg-hrv-evidence` (based on `origin/main`)
> **Protocol Lock:** This preregistration was authored, committed, and pushed **before any web or literature search** was executed. All research questions, inclusion/exclusion criteria, evidence tiers, falsifiable Go / Conditional-Go / No-Go gates, and quantitative pre-search predictions below are locked prior to evidence retrieval.

---

## 1. Preregistered Research Questions (预注册研究问题)

1. **Q1 — Fundamental Physics & Signal-Processing Bounds (物理与信号处理下界):**
   How much inter-beat interval (IBI), RMSSD, SDNN, pNN50, and LF/HF error is introduced by:
   - Discrete temporal frame quantization at **30 fps** ($\Delta t = 33.33\text{ ms}$) vs **60 fps** ($\Delta t = 16.67\text{ ms}$) vs **≥100–250 fps** ($\Delta t \le 10\text{ ms}$);
   - Sub-frame peak localization via parabolic, cubic-spline, or sinc interpolation/upsampling, and the SNR-limited timing-jitter floor (Cramér–Rao bound);
   - Consumer webcam variable frame rate (VFR) and OS/browser timestamp jitter (macOS AVFoundation, browser `getUserMedia` / WebRTC);
   - Lossy inter-frame video compression (H.264 / H.265 / VP8 / VP9) and chroma subsampling distorting pulse waveform phase and systolic peak sharpness;
   - Intrinsic physiological divergence between electrocardiographic **HRV** (ECG R–R intervals) and photoplethysmographic **PRV** (Pulse Rate Variability / facial pulse-to-pulse intervals) caused by Pulse Transit Time (PTT) and Pulse Arrival Time (PAT) modulation from respiration, blood pressure waves, and vasomotion.

2. **Q2 — Out-of-Subject Peer-Reviewed Benchmarks (英文与国际同行评审跨受试者基准):**
   What are the actual out-of-subject (subject-disjoint or cross-dataset) RMSSD, SDNN, pNN50, IBI, and LF/HF errors (MAE, RMSE, Pearson $r$, ICC, Bland–Altman 95% LoA) in peer-reviewed benchmarks — including UBFC-rPPG, PURE, MMPD, VIPL-HR, SCAMPS, COHFACE, UBFC-Phys, VicarPPG, LGI-PPGI, and clinical ECG-paired cohorts — stratified by:
   - Native frame rate ($\le 30\text{ fps}$ vs $50\text{–}60\text{ fps}$ vs $\ge 100\text{ fps}$);
   - Ground-truth reference modality (simultaneous ECG vs contact finger/ear PPG);
   - Video compression, motion, and lighting regime (uncompressed studio vs compressed/desk/real-world webcam).

3. **Q3 — Chinese Clinical & TCM Autonomic / Pulse-Variability Evidence (中文临床与中医自主神经/脉率变异性证据):**
   What do peer-reviewed Chinese biomedical engineering, clinical medicine, and Traditional Chinese Medicine (TCM / 中医望诊、面诊、切诊脉象仪、中医体质/证候与自主神经功能调节) studies show when HRV/PRV derived from facial video (or contact PPG compared against ECG) is validated against simultaneous ECG? Specifically:
   - Which Chinese studies perform **instrument-validated simultaneous ECG (or medical PPG) comparisons** with quantitative HRV error metrics?
   - How do those differ from subjective-rating studies (self-reported stress/fatigue/TCM syndrome scores without ECG HRV ground truth) or synthetic/unvalidated commercial claims?

4. **Q4 — MirrXor Product Verdict & Hardware/Protocol Prerequisites (MirrXor 产品决策与前置条件):**
   Should MirrXor add HRV (RMSSD, SDNN, pNN50, LF/HF) or autonomic recovery metrics on standard **30 fps MacBook and web browser cameras**? Produce an explicit **Go / Conditional-Go / No-Go** verdict and, if Conditional-Go (either for 30 fps under strict gates or only for ≥60 fps / external sensors), specify exact hardware, frame-rate, bitrate, recording-duration, motion/SQI-abstention, and UX claim prerequisites.

---

## 2. Inclusion, Exclusion & Evidence-Tier Criteria (纳入/排除标准与证据分级)

### Inclusion Criteria
- Live-verified peer-reviewed journal articles, major technical conferences (e.g., IEEE TBME, IEEE JBHI, Biomedical Optics Express, Physiological Measurement, Nature / Scientific Reports / npj Digital Medicine, CVPR / ICCV / ECCV / NeurIPS, Sensors, Sensors & Actuators, 中国生物医学工程学报, 生物医学工程学杂志, 仪器仪表学报, 光学学报, 中华中医药杂志, 中国中西医结合杂志, etc.), authoritative clinical standards (ESC/NASPE Task Force 1996, Shaffer & Ginsberg 2017), and open benchmark papers with verifiable DOIs, PMIDs, arXiv IDs, CNKI/Wanfang records, or official URLs.
- Studies reporting quantitative HRV/PRV metrics (IBI/NN, RMSSD, SDNN, pNN50, LF, HF, LF/HF) or exact analytical/empirical timing error bounds as a function of sampling rate, interpolation, VFR jitter, or video compression.

### Exclusion Criteria
- Unverifiable citations or secondary summaries without traceable primary sources.
- Synthetic-only evaluations presented as real-world human accuracy (synthetic/analytical results are included **only** when explicitly labeled as theoretical/simulation bounds).
- Studies claiming "stress" or "autonomic recovery" solely from heart rate (BPM) without beat-to-beat HRV/IBI metrics, unless specifically referenced to contrast HR vs HRV feasibility.
- Unvalidated marketing claims or wellness whitepapers (if mentioned for context, strictly isolated in Tier C).

### Mandatory Evidence-Classification Tiers
Every cited source will be explicitly tagged by:
- **Tier A1 (Gold Standard):** Human facial rPPG validated against **simultaneous ECG** on unseen subjects with quantitative HRV metrics (MAE/RMSE/r/LoA).
- **Tier A2 (Silver Standard — Contact PPG Ref):** Human facial rPPG validated against **simultaneous contact PPG** on unseen subjects with quantitative PRV/HRV metrics (noting that contact PPG already omits ECG-to-PPG PTT divergence).
- **Tier B (Physiological / Sampling Ceiling):** Simultaneous **contact PPG vs ECG** validation studies (including Chinese clinical/TCM PRV-vs-ECG studies) and **ECG/PPG downsampling or analytical signal-processing studies** establishing irreducible upper bounds.
- **Tier C (Unvalidated / Indirect):** Subjective ratings (stress/fatigue/TCM symptom scales without ECG HRV ground truth), synthetic/rendered datasets (e.g. SCAMPS synthetic waveforms), single-subject demos, or unvalidated commercial claims.

---

## 3. Falsifiable Go / Conditional-Go / No-Go Gates (可证伪的决策门槛)

All gates evaluate **out-of-subject (unseen person) performance against simultaneous ECG** (or ECG-adjusted contact PPG where ECG is absent, explicitly accounting for PRV-vs-ECG bias) over standard short-term HRV windows ($\ge 60\text{ s}$ for RMSSD, $\ge 120\text{–}300\text{ s}$ for SDNN and LF/HF).

### Gate 1 — **GO** (Default-On HRV on Standard 30 fps Consumer MacBook/Web Cameras)
Requires **ALL** of the following across $\ge 2$ independent unseen-subject ECG-validated studies at native $\le 30\text{ fps}$ under realistic consumer-webcam conditions (non-studio lighting or standard webcam compression):
1. **RMSSD:** Unseen-subject $\text{MAE} \le 10\text{ ms}$ (or MAPE $\le 15\%$) **AND** Pearson $r \ge 0.85$ vs ECG (Bland–Altman 95% LoA within $\pm 20\text{ ms}$).
2. **SDNN:** Unseen-subject $\text{MAE} \le 10\text{ ms}$ **AND** Pearson $r \ge 0.85$ vs ECG.
3. **pNN50 / LF/HF (if surfaced):** pNN50 $\text{MAE} \le 5\%$ ($r \ge 0.85$) and LF/HF $r \ge 0.75$ vs ECG over $\ge 2\text{–}5\text{ min}$.
4. **Consumer Robustness:** Maintains RMSSD $\text{MAE} \le 15\text{ ms}$ and $r \ge 0.75$ under typical webcam H.264/VP8 compression and consumer VFR jitter (25–30 fps).

### Gate 2 — **CONDITIONAL-GO** (Strictly Gated / Scoped HRV Feature)
Triggered if unconditional 30 fps **GO** fails, **AND ALL** of the following hold under an explicit, enforceable technical gating protocol:
1. Under well-defined constraints (e.g., strictly stationary seated rest, uncompressed or high-bitrate capture, sub-frame peak interpolation or native $\ge 60\text{ fps}$ hardware, $\ge 60\text{–}120\text{ s}$ window for RMSSD / $\ge 120\text{–}300\text{ s}$ for SDNN, strict SQI + ectopic/artifact rejection + abstention), unseen-subject resting **RMSSD** achieves $\text{MAE} \le 15\text{–}20\text{ ms}$ and $r \ge 0.75$ vs ECG, **OR** resting **SDNN** achieves $\text{MAE} \le 15\text{ ms}$ and $r \ge 0.80$ vs ECG;
2. The operational domain (native FPS, bitrate, lighting SNR, face stability, window length) can be detected and enforced automatically at runtime with fail-closed abstention;
3. Product claims are restricted to the validated metric subset (e.g., resting within-person SDNN/RMSSD trend under strict protocol; **excluding** LF/HF sympathovagal balance, pNN50 under 30 fps, active/non-stationary measurements, and clinical diagnostic claims).

### Gate 3 — **NO-GO** (Do Not Ship HRV on Standard 30 fps Consumer Webcams)
Triggered if **ANY** of the following holds:
1. Across peer-reviewed unseen-subject ECG-validated studies at native 30 fps (even with sub-frame interpolation), resting **RMSSD MAE consistently exceeds $20\text{–}25\text{ ms}$** or **$r < 0.70$** (noise floor exceeds typical within-person day-to-day autonomic recovery shifts of $\sim 5\text{–}15\text{ ms}$);
2. Realistic consumer-webcam impairments (30 fps VFR jitter, H.264/WebRTC compression, low-to-moderate desk-lighting SNR, facial micro-motion) push beat-to-beat IBI error above the threshold where RMSSD, pNN50, and LF/HF remain directionally trustworthy;
3. Credible resting HRV requires hardware or capture conditions unavailable on standard 30 fps MacBook/browser webcams (in which case 30 fps webcam HRV is **No-Go**, while a separate path such as native $\ge 60\text{–}100\text{ fps}$ uncompressed capture or BLE/wearable ECG/PPG bridging is documented as an alternative).

---

## 4. Quantitative Pre-Search Predictions (预注册定量预测 — 检索前锁定)

These predictions are recorded **before searching** and will be explicitly scored (Confirmed / Partially Confirmed / Falsified) once live evidence is gathered:

- **Prediction P1 (Exact Quantization Floor Without Interpolation):**
  For independent uniform frame-grid quantization error $e_k \sim \mathcal{U}(-\Delta t/2, \Delta t/2)$ with variance $\sigma_q^2 = \Delta t^2 / 12$:
  - Single peak timing std: $\sigma_q = \Delta t / \sqrt{12}$ ($9.62\text{ ms}$ at 30 fps; $4.81\text{ ms}$ at 60 fps).
  - IBI error std ($e_{k+1} - e_k$): $\sigma_{\text{IBI}} = \Delta t / \sqrt{6}$ ($13.61\text{ ms}$ at 30 fps; $6.80\text{ ms}$ at 60 fps).
  - Successive IBI difference error std ($e_{k+2} - 2e_{k+1} + e_k$): $\sigma_{\Delta\text{IBI}} = \Delta t / \sqrt{2}$ (**$23.57\text{ ms}$ at 30 fps**; **$11.79\text{ ms}$ at 60 fps**; $7.07\text{ ms}$ at 100 fps; $2.83\text{ ms}$ at 250 fps).
  - Consequently, raw 30 fps peak picking without interpolation imposes a quadrature upward bias $\widehat{\text{RMSSD}} \approx \sqrt{\text{RMSSD}^2 + (23.57\text{ ms})^2}$, making raw 30 fps RMSSD physically unusable for typical adult resting RMSSD ($20\text{–}50\text{ ms}$).

- **Prediction P2 (Interpolation & Real-World SNR / VFR / Compression Floor):**
  Parabolic or cubic-spline interpolation recovers most pure quantization error on high-SNR, uncompressed, constant-frame-rate (CFR) signals (bringing noiseless 30 fps synthetic RMSSD error below $2\text{–}5\text{ ms}$). However, real-world webcam rPPG SNR, VFR jitter (often $\pm 3\text{–}15\text{ ms}$ on consumer OS/browser capture), and H.264/VP8 inter-frame compression will re-introduce timing jitter of $\ge 8\text{–}20\text{ ms}$ per beat, causing RMSSD and LF/HF errors to degrade much faster than mean heart rate (BPM).

- **Prediction P3 (Benchmark Hierarchy — SDNN vs RMSSD vs pNN50 vs LF/HF):**
  In published unseen-subject rPPG benchmarks:
  - **Mean IBI / HR** will be the most accurate;
  - **SDNN** (which averages over the full window and is less sensitive to high-frequency single-beat jitter than successive differences) will achieve substantially higher correlation ($r \approx 0.75\text{–}0.95$ in clean 30 fps studio datasets like UBFC-rPPG/PURE) than **RMSSD**;
  - **RMSSD** will show high variance across datasets: potentially $r \approx 0.70\text{–}0.88$ ($\text{MAE} \sim 10\text{–}25\text{ ms}$) in clean uncompressed stationary benchmarks (often vs contact PPG), degrading to $\text{MAE} > 20\text{–}40\text{ ms}$ ($r < 0.60$) on compressed, VFR, motion-bearing, or ECG-referenced datasets (e.g., COHFACE, VIPL-HR, MMPD, UBFC-Phys);
  - **LF/HF** and **pNN50** will be the weakest metrics at 30 fps, with frequent $r < 0.65$ and wide Bland–Altman limits of agreement.

- **Prediction P4 (ECG vs Contact PPG / PRV Physiological Ceiling):**
  Even for medical-grade contact finger/ear PPG (infinite optical SNR compared to webcam rPPG), pulse-rate variability (PRV) will diverge from ECG HRV by $\sim 2\text{–}10\text{ ms}$ on RMSSD (tending to overestimate RMSSD and HF power due to respiratory/vasomotor PTT variability), with larger divergence during stress, cold, posture changes, or exercise recovery.

- **Prediction P5 (Chinese Clinical & TCM Literature):**
  Chinese peer-reviewed studies will show: (a) strong clinical validation of ECG-vs-contact-PPG PRV in resting subjects with documented discrepancies during autonomic stress or cardiovascular disease; (b) facial rPPG HRV papers (mostly lab-based seated cohorts at 30–60 fps, $N \approx 15\text{–}60$) showing acceptable mean IBI/SDNN but markedly higher RMSSD and LF/HF errors against ECG; and (c) TCM autonomic/constitution/syndrome studies relying predominantly on ECG or contact radial/finger pulse devices (脉象仪 / PPG) rather than validated 30 fps webcam rPPG against ECG.

- **Prediction P6 (Pre-Search Verdict Prior):**
  Prior to searching, we expect **NO-GO** for shipping general-purpose RMSSD / pNN50 / LF/HF HRV on standard 30 fps MacBook/browser webcams, and at most **CONDITIONAL-GO** only under a strictly gated resting protocol (high SNR, CFR / accurate timestamps, uncompressed or high-bitrate feed, sub-frame interpolation, $\ge 120\text{ s}$ window, strict abstention, possibly restricted to $\ge 60\text{ fps}$ or trend-only SDNN/RMSSD), pending live evidence verification.

---

## 5. Evidence Review & Analysis (To Be Populated After Preregistration Commit)

*Pending live literature retrieval and exact analytical verification.*
