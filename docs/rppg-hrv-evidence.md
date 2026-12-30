# Bilingual Evidence Review: Heart Rate Variability (HRV) & Autonomic Recovery from Consumer Facial rPPG (30 fps vs ≥60 fps)
# 双语系统证据综述：基于消费级 30 fps 与 ≥60 fps 面部远程光电容积脉搏波（rPPG）的心率变异性（HRV）与自主神经恢复评估

> **Status:** `COMPLETED — PREREGISTERED PROTOCOL + LIVE-VERIFIED EVIDENCE SYNTHESIS`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-rppg-hrv-evidence` (based on `origin/main` `cf835de`)
> **Preregistration Commit (Pre-Search Lock):** `91f3e133d26414396844ca455f718f72514e4aa8` (`91f3e13`) — Sections 1–4 below are preserved verbatim from the pre-search commit.
> **Executive Verdict (执行结论):**
> - **Standard / Unconstrained 30 fps Consumer Webcam HRV (RMSSD, pNN50, LF/HF on MacBook / Browser `getUserMedia`):** **`NO-GO`** (不建议上线).
> - **Strictly Gated Seated-Rest Guided PRV Check (SDNN & $\ln\text{RMSSD}$ within-person trend only, fail-closed uncompressed + $\ge 250\text{ Hz}$ timestamped interpolation + $\ge 60\text{–}120\text{ s}$ window + $\ge 500\text{ lux}$ / SNR $\ge 12\text{–}15\text{ dB}$ + optional native $\ge 60\text{ fps}$, with **LF/HF and pNN50 permanently excluded**):** **`CONDITIONAL-GO`** (有条件放行，须通过内部同步心电验证门槛).
> - **Recommended High-Confidence Autonomic Recovery Path for MirrXor:** Pair camera pulse with **BLE ECG chest strap / wearable PPG bridges** (e.g., Polar H10, Apple Watch, Oura) rather than claiming clinical HRV from default 30 fps webcams.

---

## Executive Summary (中英双语执行摘要)

**English:** Can a standard **30 fps consumer webcam** ($\Delta t = 33.33\text{ ms}$) credibly estimate heart rate variability (**RMSSD, SDNN, pNN50, LF/HF**) and autonomic recovery against **ECG** gold standards? Both first-principles physics and live-verified English and Chinese peer-reviewed evidence point to a sharp split:

1. **Physics & Signal Processing (Q1):** Without sub-frame interpolation, 30 fps frame quantization imposes an exact RMS noise floor of $\Delta t / \sqrt{6} = \mathbf{13.61\text{ ms}}$ on inter-beat intervals (IBI) and $\Delta t / \sqrt{2} = \mathbf{23.57\text{ ms}}$ on successive IBI differences ($\Delta\text{IBI}$), inflating a true 20 ms RMSSD to 30.9 ms (+55%). Cubic-spline or parabolic interpolation eliminates almost all *noiseless* quantization error (down to $0.25\text{ ms}$ RMS at 30 fps on an asymmetric PPG wave), **but does not remove the dominant consumer-webcam bottlenecks**: (a) the **Cramér–Rao timing-jitter floor** of a smooth low-bandwidth facial pulse wave ($f_{\text{eff}} \approx 1.2\text{–}1.5\text{ Hz}$ vs $20\text{–}40\text{ Hz}$ for an ECG QRS complex), which yields $\sigma_t \ge 14\text{–}32\text{ ms}$ ($\sigma_{\Delta\text{IBI}} \ge 35\text{–}78\text{ ms}$) at typical desk in-band SNRs of 3–10 dB; (b) **H.264/VP8 compression** (deep rPPG models trained on raw video fail at H.264/H.265 $\text{CRF} \ge 22$); (c) **VFR jitter and auto-exposure drops** below 20–25 fps in dim light; and (d) the **irreducible physiological divergence between PRV and ECG-HRV** (even medical contact PPG overestimates HF by +18% to +25% and biases LF/HF by −15% to −30% due to Pulse Transit Time [PTT] variability).
2. **English & International Benchmarks (Q2):** In **uncompressed, bright, stationary 30 fps studio/tripod** settings, modern waveform-level pipelines can pass narrow resting time-domain gates—e.g., **Pstraś et al. (2025/2026)** (Shen.AI vs 1-lead ECG, $N=35$, tripod + auxiliary LED, 60 s rest: SDNN MAE **3.5 ms**, $r=0.98$; $\ln\text{RMSSD}$ MAE **0.24** [$\approx \pm 21\text{–}27\%$ linear RMSSD], $r=0.88$), **Odinaev et al. (2023)** WaveHRV (UBFC-rPPG vs contact PPG: SDNN MAE **6.15 ms**, RMSSD MAE **10.5 ms**), and **Rouast (2025)** VitalLens 2.0 ($N=422$ unseen: SDNN MAE **10.18 ms**, RMSSD MAE **16.45 ms**). However, **as soon as compression, VFR, motion, or unconstrained webcams appear**, HRV collapses: in **Gudi et al. (2020)** Table 3, RMSSD MAE leaps from 15.0–16.3 ms (PURE/UBFC-rPPG) to **74.4 ms** (COHFACE, 20 fps MPEG-4), **81.9 ms** (VicarPPG-2, ECG), **108 ms** (MAHNOB-HCI, 61 fps compressed ECG—proving 60 fps alone cannot overcome compression/motion), and **119 ms** (VIPL-HR, 25–30 fps VFR). Frequency-domain **LF/HF** consistently fails individual-level reliability (van Es et al. 2023 NRMSE $> 0.20$; Gudi LF/HF MAE $1.0\text{–}3.18$).
3. **Chinese Clinical & TCM Literature (Q3):** Chinese biomedical engineering studies confirm high resting correlation for **contact PPG PRV vs ECG** ($r > 0.91\text{–}0.98$ in quiet rest, though Bland–Altman LoAs remain too wide for clinical arrhythmia/ICU replacement), and small seated lab facial-rPPG studies (e.g., 张弛等 2020 using a **high-speed camera**, $N=12$ males, RMSSD $r>0.98$, SDNN $r\approx 0.90$; 孔令琴等 2021 fusing facial iPPG HRV + expression for group stress classification). In **Traditional Chinese Medicine (TCM)**, peer-reviewed autonomic/syndrome validation relies on **medical ECG/Holter** or **contact radial pulse transducers (寸关尺压力脉搏波)** paired with ECG (e.g., Hong et al. 2025, *Front. Physiol.*), **not** 30 fps webcam facial rPPG. Zero live-verified Chinese clinical or TCM trials demonstrate ECG-interchangeable RMSSD, pNN50, or LF/HF from standard 30 fps consumer webcams.
4. **Verdict for MirrXor (Q4):** **NO-GO** for general 30 fps webcam HRV, LF/HF, and pNN50; **CONDITIONAL-GO** *only* for a strictly fail-closed **Guided Resting PRV Check** (SDNN / $\ln\text{RMSSD}$ within-person trend over $\ge 60\text{–}120\text{ s}$, uncompressed raw buffers, $\ge 250\text{ Hz}$ timestamped interpolation, SNR $\ge 12\text{–}15\text{ dB}$, $\ge 500\text{ lux}$, seated stillness, and local ECG validation across Fitzpatrick I–VI).

**中文摘要：** 标准 **30 fps 消费级摄像头**（帧间隔 $\Delta t = 33.33\text{ ms}$）能否可靠估计心率变异性（**RMSSD、SDNN、pNN50、LF/HF**）与自主神经恢复状态？综合第一性原理物理推导与中英文同行评审实证，结论明确分化：

1. **物理与信号处理下界：** 不做亚帧插值时，30 fps 帧量化本身就会给逐搏间期（IBI）引入 $\mathbf{13.61\text{ ms}}$ 标准差、给相邻间期差（$\Delta\text{IBI}$）引入 $\mathbf{23.57\text{ ms}}$ 噪声基底，将真实 20 ms 的 RMSSD 虚高至 30.9 ms（+55%）。三次样条或抛物线插值虽可将*无噪*量化误差压至 $0.25\text{ ms}$，但无法消除消费级摄像头的四大核心瓶颈：① 面部脉搏波主峰平缓（有效带宽 $1.2\text{–}1.5\text{ Hz}$，远低于心电 QRS 波的 $20\text{–}40\text{ Hz}$），在普通办公光照 3–10 dB 带内信噪比下，单搏克拉美-罗下界（CRLB）时间抖动仍达 $14\text{–}32\text{ ms}$（对应 RMSSD 噪声 $35\text{–}78\text{ ms}$）；② H.264/VP8 有损压缩（CRF $\ge 22$ 即显著破坏脉搏相位与深度学习模型精度）；③ 弱光下自动曝光触发的可变帧率（VFR）掉帧（跌破 20–25 fps 悬崖）；④ **脉率变异性（PRV）与心电 HRV 的固有生理差异**（即使医用接触式指夹 PPG，受脉搏传导时间 PTT 呼吸/血管舒缩调制影响，也会高估 HF 达 +18%～+25%、低估 LF/HF 达 −15%～−30%）。
2. **国际基准对比：** 在**无压缩、明亮、三脚架静坐**条件下，最新模型对静息时域指标表现尚可（如 Pstraś 等 2025/2026 年 1 导联心电对照：SDNN MAE **3.5 ms**，$r=0.98$；$\ln\text{RMSSD}$ MAE **0.24**，$r=0.88$；VitalLens 2.0 跨 422 名未见受试者：SDNN MAE **10.18 ms**，RMSSD MAE **16.45 ms**）。但一旦进入压缩、VFR、头动或真实场景，RMSSD 误差即断崖恶化至 **43–119 ms**（COHFACE 74.4 ms、VicarPPG-2 81.9 ms、MAHNOB-HCI 61 fps 压缩 108 ms、VIPL-HR 119 ms），频域 **LF/HF** 个体精度普遍失效。
3. **中文临床与中医证据：** 国内生物医学工程研究证实接触式 PPG-PRV 在静息下与 ECG 相关性高（$r > 0.91\text{–}0.98$），但 Bland-Altman 一致性界限仍过宽，不能替代临床心电；面部 rPPG-HRV 验证多限于小样本静坐实验室或高速相机（如张弛等 2020，高速相机，$N=12$）；中医自主神经、脉诊与体质研究主要依赖**医用 ECG/动态心电**或**接触式寸关尺压力脉象仪+ECG**（如 Hong 等 2025），尚无大样本、跨受试者、以同步 ECG 为金标准的 30 fps 消费级面部视频中医 HRV 临床验证。
4. **MirrXor 决策：** 标准 30 fps 无约束摄像头上线 HRV（尤其是 RMSSD、pNN50、LF/HF）判定为 **`NO-GO`**；仅在严格静坐引导、原始未压缩帧、精准硬件时间戳插值（$\ge 250\text{ Hz}$）、$\ge 60\text{–}120\text{ s}$ 长窗、$\ge 500\text{ lux}$ 且带内 SNR $\ge 12\text{–}15\text{ dB}$ 失败即拒答（fail-closed）的前提下，对“静息 PRV 趋势（SDNN / $\ln\text{RMSSD}$）”给出 **`CONDITIONAL-GO`**，且须先通过内部同步 1 导联 ECG 验证。

---

## 1. Preregistered Research Questions (预注册研究问题 — Locked in `91f3e13`)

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

## 2. Inclusion, Exclusion & Evidence-Tier Criteria (纳入/排除标准与证据分级 — Locked in `91f3e13`)

### Inclusion Criteria
- Live-verified peer-reviewed journal articles, major technical conferences (e.g., IEEE TBME, IEEE JBHI, Biomedical Optics Express, Physiological Measurement, Nature / Scientific Reports / npj Digital Medicine, CVPR / ICCV / ECCV / NeurIPS, Sensors, Sensors & Actuators, 中国生物医学工程学报, 生物医学工程学杂志, 仪器仪表学报, 光学学报, 中华中医药杂志, 中国中西医结合杂志, etc.), authoritative clinical standards (ESC/NASPE Task Force 1996, Shaffer & Ginsberg 2017), and open benchmark papers with verifiable DOIs, PMIDs, arXiv IDs, CNKI/Wanfang records, or official URLs.
- Studies reporting quantitative HRV/PRV metrics (IBI/NN, RMSSD, SDNN, pNN50, LF, HF, LF/HF) or exact analytical/empirical timing error bounds as a function of sampling rate, interpolation, VFR jitter, or video compression.

### Exclusion Criteria
- Unverifiable citations or secondary summaries without traceable primary sources.
- Synthetic-only evaluations presented as real-world human accuracy (synthetic/analytical results are included **only** when explicitly labeled as theoretical/simulation bounds).
- Studies claiming "stress" or "autonomic recovery" solely from heart rate (BPM) without beat-to-beat HRV/IBI metrics, unless specifically referenced to contrast HR vs HRV feasibility.
- Unvalidated marketing claims or wellness whitepapers (if mentioned for context, strictly isolated in Tier C).

### Mandatory Evidence-Classification Tiers
Every cited source is explicitly tagged by:
- **Tier A1 (Gold Standard):** Human facial rPPG validated against **simultaneous ECG** on unseen subjects with quantitative HRV metrics (MAE/RMSE/r/LoA).
- **Tier A2 (Silver Standard — Contact PPG Ref):** Human facial rPPG validated against **simultaneous contact PPG** on unseen subjects with quantitative PRV/HRV metrics (noting that contact PPG already omits ECG-to-PPG PTT divergence).
- **Tier B (Physiological / Sampling Ceiling):** Simultaneous **contact PPG vs ECG** validation studies (including Chinese clinical/TCM PRV-vs-ECG studies) and **ECG/PPG downsampling or analytical signal-processing studies** establishing irreducible upper bounds.
- **Tier C (Unvalidated / Indirect):** Subjective ratings (stress/fatigue/TCM symptom scales without ECG HRV ground truth), synthetic/rendered datasets (e.g. SCAMPS synthetic waveforms), single-subject demos, or unvalidated commercial claims.

---

## 3. Falsifiable Go / Conditional-Go / No-Go Gates (可证伪的决策门槛 — Locked in `91f3e13`)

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

## 4. Quantitative Pre-Search Predictions (预注册定量预测 — Locked in `91f3e13`)

- **Prediction P1 (Exact Quantization Floor Without Interpolation):** $\sigma_q = \Delta t / \sqrt{12}$, $\sigma_{\text{IBI}} = \Delta t / \sqrt{6}$ ($13.61\text{ ms}$ at 30 fps; $6.80\text{ ms}$ at 60 fps), and $\sigma_{\Delta\text{IBI}} = \Delta t / \sqrt{2}$ (**$23.57\text{ ms}$ at 30 fps**; **$11.79\text{ ms}$ at 60 fps**), causing upward quadrature bias $\widehat{\text{RMSSD}} \approx \sqrt{\text{RMSSD}^2 + (23.57\text{ ms})^2}$.
- **Prediction P2 (Interpolation & Real-World SNR / VFR / Compression Floor):** Parabolic/cubic-spline interpolation recovers most pure quantization error on high-SNR CFR signals ($<2\text{–}5\text{ ms}$), but real-world webcam SNR, VFR jitter ($\pm 3\text{–}15\text{ ms}$), and H.264/VP8 compression re-introduce $\ge 8\text{–}20\text{ ms}$ per-beat jitter, degrading RMSSD and LF/HF much faster than HR.
- **Prediction P3 (Benchmark Hierarchy):** Mean IBI/HR > SDNN ($r \approx 0.75\text{–}0.95$ on clean studio UBFC/PURE) > RMSSD ($r \approx 0.70\text{–}0.88$, MAE $10\text{–}25\text{ ms}$ clean, degrading to $>20\text{–}40\text{ ms}$ and $r < 0.60$ on compressed/VFR/motion/ECG benchmarks) > LF/HF & pNN50 ($r < 0.65$).
- **Prediction P4 (ECG vs Contact PPG / PRV Physiological Ceiling):** Even medical contact PPG diverges from ECG HRV by $\sim 2\text{–}10\text{ ms}$ on RMSSD (overestimating RMSSD & HF via PTT variability), worsening under stress/cold/posture/exercise.
- **Prediction P5 (Chinese Clinical & TCM Literature):** Strong resting contact-PPG PRV vs ECG agreement with stress/disease caveats; modest-sample lab facial rPPG HRV studies at 30–60+ fps; TCM autonomic studies relying mainly on ECG or contact radial pulse sensors rather than validated 30 fps webcam rPPG.
- **Prediction P6 (Pre-Search Verdict Prior):** **NO-GO** for general-purpose 30 fps webcam RMSSD/pNN50/LF-HF; at most **CONDITIONAL-GO** under strict resting/high-SNR/uncompressed/interpolated/long-window gates.

---

## 5. Q1 — Fundamental Physics & Signal-Processing Bounds (物理与信号处理下界精确推导)

### 5.1 Exact Closed-Form Frame-Quantization Bound (No Interpolation)

Suppose each true systolic pulse fiducial occurs at continuous time $t_k$, and raw discrete frame picking snaps it to the nearest video frame with independent uniform quantization error $e_k \sim \mathcal{U}(-\Delta t/2, +\Delta t/2)$, where $\Delta t = 1000 / f_s\text{ ms}$ and $\operatorname{Var}(e_k) = \sigma_q^2 = \Delta t^2 / 12$.

- **Inter-beat interval (IBI) error:** $\hat{I}_k - I_k = e_{k+1} - e_k$. Because $e_{k+1}$ and $e_k$ are independent,
  $$\operatorname{Var}(\epsilon_{\text{IBI}}) = 2\sigma_q^2 = \frac{\Delta t^2}{6} \implies \sigma_{\text{IBI}} = \frac{\Delta t}{\sqrt{6}}.$$
  Observed SDNN inflates in quadrature: $\widehat{\text{SDNN}} \approx \sqrt{\text{SDNN}_{\text{true}}^2 + \sigma_{\text{IBI}}^2}$.
- **Successive IBI difference ($\Delta\text{IBI}$) error — why RMSSD suffers a $\sqrt{6}\times$ amplification:** Adjacent IBIs share the middle peak $t_{k+1}$ with opposite signs:
  $$\Delta\hat{I}_k - \Delta I_k = (\hat{I}_{k+1} - \hat{I}_k) - (I_{k+1} - I_k) = (e_{k+2} - e_{k+1}) - (e_{k+1} - e_k) = e_{k+2} - 2e_{k+1} + e_k.$$
  Therefore the error variance is **six times** the single-peak variance (not twice!):
  $$\operatorname{Var}(\epsilon_{\Delta\text{IBI}}) = (1^2 + (-2)^2 + 1^2)\sigma_q^2 = 6\sigma_q^2 = \frac{\Delta t^2}{2} \implies \sigma_{\Delta\text{IBI}} = \frac{\Delta t}{\sqrt{2}}.$$
  Consequently, **raw RMSSD** suffers severe systematic upward bias: $\widehat{\text{RMSSD}} \approx \sqrt{\text{RMSSD}_{\text{true}}^2 + \sigma_{\Delta\text{IBI}}^2}$.

| Frame Rate ($f_s$) | Frame Interval $\Delta t$ (ms) | Peak Quantization $\sigma_q = \Delta t/\sqrt{12}$ (ms) | IBI Noise $\sigma_{\text{IBI}} = \Delta t/\sqrt{6}$ (ms) | Successive Diff Noise $\sigma_{\Delta\text{IBI}} = \Delta t/\sqrt{2}$ (ms) | Raw Observed RMSSD when True = 20 ms | Raw Observed RMSSD when True = 40 ms | Raw Observed RMSSD when True = 60 ms |
|---:|---:|---:|---:|---:|---:|---:|---:|
| **15 fps** | 66.67 | 19.25 | 27.22 | **47.14** | 51.21 (+156%) | 61.82 (+55%) | 76.30 (+27%) |
| **20 fps** | 50.00 | 14.43 | 20.41 | **35.36** | 40.62 (+103%) | 53.39 (+33%) | 69.64 (+16%) |
| **25 fps** | 40.00 | 11.55 | 16.33 | **28.28** | 34.64 (+73%) | 48.99 (+22%) | 66.33 (+11%) |
| **30 fps** | **33.33** | **9.62** | **13.61** | **23.57** | **30.91 (+55%)** | **46.43 (+16%)** | **64.46 (+7%)** |
| **50 fps** | 20.00 | 5.77 | 8.16 | **14.14** | 24.49 (+22%) | 42.43 (+6%) | 61.64 (+3%) |
| **60 fps** | **16.67** | **4.81** | **6.80** | **11.79** | **23.21 (+16%)** | **41.70 (+4%)** | **61.15 (+2%)** |
| **100 fps** | 10.00 | 2.89 | 4.08 | **7.07** | 21.21 (+6%) | 40.62 (+1.6%) | 60.42 (+0.7%) |
| **120 fps** | 8.33 | 2.41 | 3.40 | **5.89** | 20.85 (+4%) | 40.43 (+1.1%) | 60.29 (+0.5%) |
| **250 fps** | 4.00 | 1.15 | 1.63 | **2.83** | 20.20 (+1.0%) | 40.10 (+0.3%) | 60.07 (+0.1%) |
| **500 fps** | 2.00 | 0.58 | 0.82 | **1.41** | 20.05 (+0.2%) | 40.02 (+0.1%) | 60.02 (<0.1%) |

**Empirical corroboration (Tier B):**
- **ESC/NASPE Task Force (1996)** (*Circulation* `10.1161/01.CIR.93.5.1043`, PMID `8598068`) recommends **250–500 Hz** (minimum 100 Hz with interpolation) for clinical ECG HRV.
- **Béres & Hejjel (2021)** (*Biomed. Signal Process. Control* 68:102589, `10.1016/j.bspc.2021.102589`) showed on human contact PPG that **without interpolation, $\ge 50\text{ Hz}$** is required for accurate SDNN and RMSSD; **with cubic-spline interpolation**, clean contact PPG preserves SDNN down to 10 Hz and RMSSD down to 20 Hz.
- **Choi & Shin (2017)** (*Physiol. Meas.* 38(3):586–600, `10.1088/1361-6579/aa5efa`, PMID `28169836`) downsampled 10 kHz finger PPG and found statistically significant errors ($p < 0.05$) emerging at $\le 20\text{ Hz}$ for **NN50/pNN50**, $\le 15\text{ Hz}$ for **RMSSD/SDSD**, and $\le 5\text{ Hz}$ for **SDNN**, concluding $\ge 25\text{ Hz}$ as a minimum floor for high-SNR contact PPG (noting high individual jitter without interpolation).
- **pNN50 quantization pathology:** Because **pNN50** applies a discontinuous step function $\mathbb{I}(|\Delta I_k| > 50\text{ ms})$, raw 30 fps sampling quantizes every $\Delta I_k$ to integer multiples of $33.33\text{ ms}$ ($0, 33.3, 66.7\text{ ms}$), creating a severe discretization cliff right across the 50 ms boundary.

---

### 5.2 Sub-Frame Peak Interpolation — What It Solves, and What It Cannot Solve

For a **noiseless, constant-frame-rate (CFR)** asymmetric PPG-like waveform $y(t) = \cos(\omega_0 t) + 0.35\cos(2\omega_0 t - 0.6)$ at 72 BPM ($f_0 = 1.2\text{ Hz}$), exact evaluation of 3-point parabolic peak refinement $\hat{\delta} = \frac{y_{-1} - y_{+1}}{2(y_{-1} - 2y_0 + y_{+1})}\Delta t$ across uniform sub-frame phase offsets yields:

| Frame Rate | $\Delta t$ (ms) | Noiseless Parabolic Max Error (ms) | Noiseless Parabolic RMS Error (ms) | Implied $\Delta\text{IBI}$ Floor $\sqrt{6}\sigma$ (ms) |
|---:|---:|---:|---:|---:|
| 15 fps | 66.67 | 1.799 | 1.140 | 2.793 |
| 20 fps | 50.00 | 0.905 | 0.601 | 1.473 |
| 25 fps | 40.00 | 0.541 | 0.373 | 0.913 |
| **30 fps** | **33.33** | **0.360** | **0.254** | **0.622** |
| **60 fps** | **16.67** | **0.081** | **0.062** | **0.151** |
| 100 fps | 10.00 | 0.028 | 0.022 | 0.054 |

**Critical Insight:** Because human facial PPG energy lies predominantly below 4–5 Hz (well below the 15 Hz Nyquist limit of a 30 fps camera), **pure noiseless temporal quantization at 30 fps is mathematically recoverable via cubic-spline/band-limited interpolation** (confirming Sun et al. 2012 and Béres & Hejjel 2021). **Therefore, why does 30 fps consumer-webcam HRV still fail in practice?**

---

### 5.3 The Real Physical Bottleneck: Cramér–Rao Single-Beat Timing Floor Under Facial rPPG SNR

Consider a single cardiac cycle $T = 1/f_0$ of a physiological PPG waveform with harmonics $y(t) = \sum_{k=1}^K A_k \cos(k\omega_0(t - \tau) + \psi_k)$ embedded in additive white noise of one-sided PSD $N_0$ across the physiological passband $B = 3.5\text{ Hz}$ ($[0.5, 4.0]\text{ Hz}$). Define the standard in-band rPPG signal-to-noise ratio $\text{SNR}_{\text{band}} = \frac{\frac{1}{2}\sum_k A_k^2}{N_0 B}$ (matching the bandpass SNR convention of Wang et al. POS/CHROM). The Fisher information for beat arrival time $\tau$ over one beat is:
$$I(\tau) = \frac{2}{N_0} \int_0^T \left(\frac{\partial y}{\partial \tau}\right)^2 dt = 2\left(\frac{B}{f_0}\right)\,\text{SNR}_{\text{band}} \cdot \omega_{\text{eff}}^2, \qquad \omega_{\text{eff}}^2 = \frac{\sum_k (k\omega_0 A_k)^2}{\sum_k A_k^2}.$$
Hence **no unbiased single-beat timing estimator** (parabolic, cubic spline, matched filter, or neural waveform peak picker) can beat the Cramér–Rao Lower Bound (CRLB):
$$\sigma_t^{\text{CRLB}} = \frac{1}{\omega_{\text{eff}}\sqrt{2\,(B/f_0)\,\text{SNR}_{\text{band}}}}.$$

For a realistic multi-harmonic PPG wave ($f_0 = 1.2\text{ Hz}$ / 72 BPM; $A_1=1, A_2=0.35, A_3=0.15 \implies f_{\text{eff}} = 1.459\text{ Hz}$, vs $20\text{–}40\text{ Hz}$ for an ECG R-peak!):

| In-Band rPPG SNR ($[0.5, 4.0]\text{ Hz}$) | Typical Real-World Regime | CRLB Single-Beat Jitter $\sigma_t$ (ms) | CRLB IBI Jitter $\sqrt{2}\sigma_t$ (ms) | CRLB $\Delta\text{IBI}$ Floor $\sqrt{6}\sigma_t$ (ms) | Minimum Upward Bias on True RMSSD = 35 ms | Minimum Upward Bias on True SDNN = 40 ms |
|---:|---|---:|---:|---:|---:|---:|
| **0 dB** | Motion / dim desk / heavy compression | 45.17 | 63.88 | **110.64** | +81.04 ms | +35.37 ms |
| **3 dB** | Mild motion (Wang et al. baseline ~3.3 dB) | 31.98 | 45.22 | **78.32** | +50.79 ms | +20.37 ms |
| **6 dB** | Typical desk webcam (Wang et al. ~6.8 dB) | 22.64 | 32.01 | **55.45** | +30.57 ms | +11.23 ms |
| **10 dB** | Well-lit seated consumer webcam | 14.28 | 20.20 | **34.99** | +14.49 ms | +4.81 ms |
| **15 dB** | Bright stationary studio (>500 lux, raw) | 8.03 | 11.36 | **19.67** | +5.15 ms | +1.58 ms |
| **20 dB** | Ideal studio tripod + LED + spatial pooling | 4.52 | 6.39 | **11.06** | +1.71 ms | +0.51 ms |

**Why this explains the entire rPPG literature:**
1. **Why HR succeeds while HRV fails:** Mean heart rate averages over $N_b \approx 20\text{–}60$ beats (reducing timing variance by $N_b$ or $N_b^2$ for spectral peak estimation), so 3–6 dB SNR easily yields $<2\text{ BPM}$ MAE. **RMSSD cannot average away per-beat noise**—instead, successive differences *amplify* single-beat noise by $\sqrt{6} \approx 2.45\times$!
2. **Why 60 fps is not a magic bullet without light:** Under fixed room illumination (shot-noise limit), doubling $f_s$ from 30 to 60 fps halves exposure time and photons per frame, leaving continuous-time $N_0$—and thus $\sigma_t^{\text{CRLB}}$—unchanged unless illuminance also increases (consistent with **Tohma/Yamazaki et al. 2021**, `10.3390/s21248357`, requiring $>500\text{ lux}$ front illumination). Where **60 fps genuinely helps** is: (i) eliminating 50/60 Hz indoor flicker aliasing, (ii) providing headroom against low-light VFR drops below 25 fps, (iii) halving residual quantization error when noisy beats break interpolation, and (iv) tracking facial micro-motion twice as finely.

---

### 5.4 VFR Jitter, H.264/WebRTC Compression, and PRV-vs-ECG Physiological Divergence

Combining all five independent timing-error sources in quadrature ($\sigma_{t,\text{total}} = \sqrt{\sigma_{q,\text{res}}^2 + \sigma_{\text{CRLB}}^2 + \sigma_{\text{VFR}}^2 + \sigma_{\text{codec}}^2 + \sigma_{\text{PTT}}^2}$):

1. **Variable Frame Rate (VFR) & OS/Browser Timestamp Jitter:** Consumer webcams under macOS AVFoundation and browser `getUserMedia` routinely vary frame duration dynamically under auto-exposure (dropping from 30 fps to 15–24 fps in dim indoor light) and introduce $\pm 2\text{–}10\text{ ms}$ capture/callback jitter. Treating VFR frames as uniform $1/30\text{ s}$ intervals directly injects frame-interval jitter into IBIs; **Finotti, Di Lernia & Tsakiris (2026)** (*Behav. Res. Methods*, `10.3758/s13428-026-03098-7`, PMID `42509528`) highlight browser frame-drop variability at 30 fps as a primary barrier for online HRV even when HR achieves ICC = 0.96.
2. **Lossy Video Compression (H.264 / H.265 / VP8 / VP9):**
   - **McDuff, Blackford & Estepp (2017)** (*IEEE FG 2017*, `10.1109/FG.2017.17`): Even low H.264/x264 Constant Rate Factors (CRF) degrade BVP SNR linearly up to CRF 36, with steeper degradation under head motion.
   - **Nowara, McDuff & Veeraraghavan (2021)** (*Biomed. Opt. Express* 12(1):494–508, `10.1364/BOE.408471`, PMID `33659085`): Compression-aware training recovers up to 3 dB SNR and cuts HR MAE by up to 6 BPM, yet chroma subsampling (4:2:0) and inter-frame P/B-frame quantization still distort fine pulse-wave phase required for millisecond IBI extraction.
   - **Speth et al.**: Deep rPPG networks trained on uncompressed video effectively fail at **H.264/H.265 CRF $\ge 22$** (and **VP9 CRF $\ge 37$**)—precisely the compression range of typical WebRTC / Zoom / browser `MediaRecorder` streams.
   - **Yu et al. (2019)** (*ICCV 2019*, STVEN + rPPGNet): Even specialized video-enhancement restoration on heavily compressed videos still leaves HR MAE at 4.03–5.57 BPM, far too coarse for clinical RMSSD.
3. **Physiological PRV vs ECG-HRV Floor (Tier B — Even at Infinite Camera Quality):**
   - **Schäfer & Vagedes (2013)** (*Int. J. Cardiol.* 166(1):15–29, `10.1016/j.ijcard.2012.03.119`, PMID `22809539`) and **Pinheiro et al. (2016)** confirm that peripheral Pulse Rate Variability (PRV) is **not physiologically identical to ECG HRV**: respiratory-circulatory coupling and vasomotor fluctuations modulate Pulse Transit Time (PTT), causing **systematic overestimation of RMSSD, pNN50, and HF** and loss of interchangeability during mental stress, physical activity, or vascular shifts.
   - **Yuda et al. (2020)** quantified contact-PPG PRV vs ECG-HRV across measurement sites: PRV deviated by **+24.5% (supine) / +18.3% (sitting) on HF**, **+13.2% / +7.9% on LF**, and **−15.0% / −30.2% on LF/HF**, with **17.5%–18.0% inter-site variation on LF/HF**.
   - **Mejía-Mejía et al. (2020)** (*Physiol. Meas.*, `10.1088/1361-6579/ab998c`) demonstrated statistically significant differences ($p < 0.05$) between ECG-HRV and PPG-PRV in RMSSD and Poincaré SD1 even at baseline and especially during cold-exposure vasoconstriction.

#### Combined Analytical Error-Budget Synthesis (72 BPM, Multi-Harmonic PPG)

| Capture Regime | $\sigma_{q,\text{res}}$ (ms) | $\sigma_{\text{CRLB}}$ (ms) | $\sigma_{\text{VFR}}$ (ms) | $\sigma_{\text{codec}}$ (ms) | $\sigma_{\text{PTT}}$ (ms) | Total $\sigma_t$ (ms) | Implied $\sigma_{\text{IBI}}$ (ms) | Implied $\sigma_{\Delta\text{IBI}}$ (ms) | RMSSD Bias @ 35 ms | SDNN Bias @ 40 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Studio 60 fps raw (SNR 18 dB, CFR) | 0.06 | 5.68 | 0.5 | 0.0 | 3.0 | **6.45** | 9.12 | **15.80** | +3.40 ms | +1.03 ms |
| Studio 30 fps raw + interp (SNR 18 dB, CFR) | 0.25 | 5.68 | 0.5 | 0.0 | 3.0 | **6.45** | 9.13 | **15.81** | +3.40 ms | +1.03 ms |
| MacBook/Web 30 fps ideal seated rest (SNR 12 dB, interp) | 0.25 | 11.34 | 2.0 | 2.0 | 3.0 | **12.07** | 17.08 | **29.57** | +10.82 ms | +3.49 ms |
| MacBook/Web 30 fps raw **NO interp** (SNR 12 dB) | 9.62 | 11.34 | 2.0 | 2.0 | 3.0 | **15.44** | 21.83 | **37.81** | +16.52 ms | +5.57 ms |
| MacBook/Web 30 fps **typical desk** (SNR 7 dB, VFR+H.264) | 0.25 | 20.17 | 5.0 | 5.0 | 4.0 | **21.75** | 30.76 | **53.28** | **+28.75 ms** | +10.46 ms |
| Low-light VFR drop 20 fps compressed (SNR 3 dB) | 0.60 | 31.98 | 10.0 | 10.0 | 5.0 | **35.32** | 49.96 | **86.53** | **+58.34 ms** | +24.00 ms |

---

## 6. Q2 — Out-of-Subject Peer-Reviewed Benchmarks: 30 fps vs ≥60 fps (英文与国际基准综述)

### 6.1 Benchmark Dataset Audit (Ground-Truth Modality, FPS, Compression & Evidence Tier)

A critical pitfall in rPPG literature is conflating **contact-PPG-referenced uncompressed studio datasets** (Tier A2) or **synthetic renders** (Tier C) with **ECG-referenced real-world webcam validation** (Tier A1):

| Dataset | Citation (Live-Verified) | Native FPS | Codec / Capture | Ground Truth | Motion / Conditions | Evidence Tier for ECG HRV |
|---|---|---:|---|---|---|---|
| **UBFC-rPPG** | Bobbia et al. (2019), *Pattern Recognit. Lett.*, `10.1016/j.patrec.2017.10.017` | 30 fps | Uncompressed 8-bit RGB AVI (Logitech C920) | Finger PPG (CMS50E) | Seated, math task, controlled | **Tier A2** (no ECG, uncompressed) |
| **PURE** | Stricker et al. (2014), *IEEE RO-MAN*, `10.1109/ROMAN.2014.6926392` | 30 fps | Uncompressed PNG (industrial camera) | Finger PPG (CMS50E) | 10 subjects, scripted head motion | **Tier A2** (no ECG, uncompressed) |
| **COHFACE** | Heusch et al. (2017), `arXiv:1709.00962` | **20 fps** | Heavy MPEG-4 AVI (Logitech C525) | Contact BVP (PPG) | 40 subjects, studio & natural light | **Tier A2** (compressed, low FPS) |
| **VIPL-HR** | Niu et al. (2018/2020), `arXiv:1810.04927` | **25–30 fps (VFR)** | Device-native compressed (3 cameras) | Finger PPG / Oximeter | 107 subjects, large motion/light | **Tier A2** (HR bench; HRV corrupted) |
| **MMPD** | Tang et al. (2023), *IEEE EMBC*, `10.1109/EMBC40787.2023.10340857` | 30 fps | Mobile H.264 MP4 (Galaxy S22 Ultra) | Wrist PPG (HKG-07C) | Fitzpatrick 3–6, motion/lighting | **Tier A2** (HR MAE 5–10+ BPM) |
| **UBFC-Phys** | Sabour et al. (2023), *IEEE TAFFC*, `10.1109/TAFFC.2021.3056960` | 35 fps | Compressed webcam | Wrist BVP (Empatica E4) | 56 subjects, rest/speech/stress | **Tier A2** (wrist PPG ref, stress) |
| **OBF** | Li et al. (2018), *IEEE FG*, `10.1109/FG.2018.00043` | **60 fps** | High-quality RGB + NIR | **Simultaneous ECG** | Seated rest + post-exercise + AFib | **Tier A1** (60 fps ECG gold std) |
| **VicarPPG / 2** | Gudi et al. (2020), *Appl. Sci.*, `10.3390/app10238630` | **60 fps** (benchmark) | HD digital video | **Dual ECG + cPPG** | Rest, exercise, cognitive stress | **Tier A1** (ECG + cPPG) |
| **SCAMPS** | McDuff et al. (2022), *NeurIPS*, `10.52202/068431-0271` | 30 fps | Lossless synthetic PNG | Synthetic BVP/IBI | 2,800 synthetic avatars | **Tier C** (Synthetic — NOT validation) |

### 6.2 Quantitative Peer-Reviewed Out-of-Subject HRV Results Matrix

| Study & Method (Live-Verified) | Tier | Dataset / Cohort ($N$) | Native FPS & Capture | Ref | SDNN Error / $r$ | RMSSD / $\ln\text{RMSSD}$ Error / $r$ | LF/HF & Frequency Metrics | Key Takeaway |
|---|---|---|---|---|---|---|---|---|
| **Gudi et al. (2020)** *Appl. Sci.* `10.3390/app10238630` (FaceRPPG, unsupervised) | **A2** | PURE (10) | 30 fps uncompressed PNG | PPG | MAE $18.4 \pm 10.4\text{ ms}$ | MAE $15.0 \pm 12.7\text{ ms}$ | LF/HF MAE $1.27 \pm 3.03$ | Cleanest uncompressed studio baseline |
| **Gudi et al. (2020)** (same pipeline) | **A2** | UBFC-rPPG (42) | 30 fps uncompressed AVI | PPG | MAE $18.7 \pm 14.9\text{ ms}$ | MAE $16.3 \pm 22.5\text{ ms}$ | LF/HF MAE $1.00 \pm 0.99$ | Large SD on RMSSD even uncompressed |
| **Gudi et al. (2020)** (same pipeline) | **A2** | COHFACE (40) | **20 fps** MPEG-4 | PPG | MAE $46.2 \pm 35.2\text{ ms}$ | **MAE $74.4 \pm 41.4\text{ ms}$** | LF/HF MAE $1.88 \pm 2.76$ | 20 fps + MPEG-4 collapses RMSSD |
| **Gudi et al. (2020)** (same pipeline) | **A2** | VIPL-HR (107) | 25–30 fps VFR compressed | PPG | MAE $79.8 \pm 39.6\text{ ms}$ | **MAE $119.0 \pm 44.4\text{ ms}$** | LF/HF MAE $2.35 \pm 8.01$ | VFR + compression + motion = catastrophic |
| **Gudi et al. (2020)** (same pipeline) | **A1** | MAHNOB-HCI | **61 fps** heavy H.264 | **ECG** | MAE $107.0 \pm 51.8\text{ ms}$ | **MAE $108.0 \pm 51.4\text{ ms}$** | LF/HF MAE $2.89 \pm 11.8$ | **61 fps fails under heavy compression!** |
| **Gudi et al. (2020)** (same pipeline) | **A1** | VicarPPG / VicarPPG-2 | HD video, stress/motion | **ECG** | MAE $49.4\text{–}53.2\text{ ms}$ | **MAE $72.7\text{–}81.9\text{ ms}$** | LF/HF MAE $1.61\text{–}3.18$ | Motion/stress breaks beat-level RMSSD |
| **Gudi et al. (2020)** (same pipeline) | **A2** | StableSet / EatingSet / MoLi-PPG | Controlled vs motion | PPG | MAE $16.4\text{–}44.1\text{ ms}$ | MAE $21.9$ / $26.5$ / $42.9\text{ ms}$ | LF/HF MAE $0.53\text{–}1.53$ | Even mild chewing/lighting degrades RMSSD |
| **Odinaev et al. (2023)** WaveHRV *Bioeng.* `10.3390/bioengineering10070851` (PMID `37508878`) | **A2** | UBFC-rPPG (42); VIPL-HR | 30 fps raw (UBFC); compressed (VIPL) | PPG | **MAE $6.15\text{ ms}$** (UBFC); large err on VIPL | **MAE $10.5\text{ ms}$** (UBFC); large err on VIPL | — | Wavelet scattering strong on raw 30 fps; fails VIPL |
| **Rouast (2025)** VitalLens 2.0 `arXiv:2510.27028` | **A1/A2** | 422 unseen subjects (trained on 1,413) | Diverse consumer/public face videos | PPG/ECG | **MAE $10.18\text{ ms}$** | **MAE $16.45\text{ ms}$** | HR MAE 1.57 BPM | Best large-scale unseen-subject benchmark to date |
| **Pstraś et al. (2025/2026)** Shen.AI `10.1101/2025.02.13.25322028` / *Sci. Rep.* `10.1038/s41598-026-70292-0` | **A1** | $N=35$ healthy young (20–42 y) | Smartphone on **tripod + aux LED**, 60 s seated rest | **1-lead ECG** | **MAE $3.5\text{ ms}$** (11%), RMSE $4.5\text{ ms}$, **$r = 0.98$** | **$\ln\text{RMSSD}$ MAE $0.24$** (RMSE 0.31, **$r = 0.88$**; $\approx +27\%/-21\%$ linear) | — | Best ECG-validated resting proof; overestimates low HRV; young/bright tripod only |
| **Rodríguez & Ramos-Castro (2018)** *Biomed. Eng. Online* `10.1186/s12938-018-0437-0` (PMID `29378598`) | **A1** | Stationary vs motion webcam | Commercial 30 fps (Logitech / GoPro) | **ECG** | $r > 0.9$ stationary; PP RMSE **$19.45 \pm 5.52\text{ ms}$** (rest) / **$21.56 \pm 6.41\text{ ms}$** (motion) | PP 95% LoA **$-39.5$ to $+39.9\text{ ms}$** (rest) / **$-43.3$ to $+44.2\text{ ms}$** (motion) | — | High correlation hides wide $\pm 40\text{ ms}$ beat-to-beat LoA |
| **Pai et al. (2021)** HRVCam *J. Biomed. Opt.* `10.1117/1.JBO.26.2.022707` (PMID `33569935`) | **A1** | $N=16$ diverse skin tones | 30 fps camera, frequency demodulation | PPG/ECG | $>50\%$ error reduction; $\sim 6\text{ ms}$ low-motion | Evaluated via SDNN/RMSSD & Bland–Altman | LF/HF degrades under motion | Adaptive bandpass + DESA helps dark skin at rest |
| **van Es et al. (2023)** *Sensors* `10.3390/s23031505` (PMID `36772543`) | **A2** | UBFC-rPPG (8 iPPG methods) | 30 fps raw | PPG | POS & CHROM best; SDNN robust ($p<0.05$) | Time-domain stronger than frequency | **HF & LF/HF failed NRMSE $< 0.20$** | Even on uncompressed UBFC, LF/HF fails short-window accuracy |
| **Poh et al. (2011)** *IEEE TBME* `10.1109/TBME.2010.2086456` (PMID `20952328`) | **A1/A2** | $N=12$ seated lab | 15 fps webcam + 256 Hz cubic-spline upsampling | Contact BVP/ECG | — | HR $r=1.00$, RMSE 1.24 BPM | LF $r=0.92$, HF $r=0.92$ (RMSE 12.3 n.u.), LF/HF $r=0.88$ (RMSE 1.1) | Early controlled seated proof; small $N=12$, wide LF/HF RMSE 1.1 |
| **Sun et al. (2012)** *J. Biomed. Opt.* `10.1117/1.JBO.18.6.061205` | **A2** | Seated lab (200 fps vs downsampled 30 fps) | **200 fps** industrial vs 30 fps | Contact PPG | MPP $r=0.998$; **SDPP $r=0.874$** (200 fps) | Interpolation narrows 30 fps vs 200 fps gap | LFn $r=0.971$, HFn $r=0.978$, LF/HF $r=0.875$ (200 fps) | Proved interpolation is mandatory at 30 fps |
| **McDuff et al. (2014)** *IEEE TBME* `10.1109/TBME.2014.2323695` (PMID `24835124`) & *EMBC* `10.1109/EMBC.2014.6944243` | **A2** | Seated rest + cognitive stress | 5-band digital camera (CGO) | Contact PPG | Aggregate HR/RR/HRV $r > 0.92$ ($p < 0.01$) | Group stress shift detected | Spectral match in seated lab | Requires non-consumer 5-band sensor for peak SNR |
| **Finotti, Di Lernia & Tsakiris (2026)** *Behav. Res. Methods* `10.3758/s13428-026-03098-7` (PMID `42509528`) | **A1** | Online browser (Gorilla) vs ECG | **30 fps browser webcam** | **ECG** | HR ICC **0.96**, $r=0.97$, LoA **$-7.36$ to $+4.37\text{ BPM}$** | Notes browser 30 fps frame-drop limits on HRV | Cautious / equivalence bounds only | Confirms browser 30 fps works for HR, remains fragile for beat-level HRV |
| **Tohma / Yamazaki et al. (2021)** *Sensors* `10.3390/s21248357` (PMID `34960451`) | **A1** | Controlled lighting/fps/motion sweep | Multi-fps webcam | **ECG** | Requires **$\ge 30\text{ fps}$** and **$>500\text{ lux}$ front light** | Unconstrained head motion ruins RRI/HRV | $<15\text{ fps}$ destroys LF/HF | Directly sets MirrXor lighting ($\ge 500\text{ lux}$) & FPS ($\ge 30$) floor |

**Note on Transformer / Deep Learning Benchmarks (`PhysFormer`, `Dual-GAN`, `Contrast-Phys+`, `RhythmFormer`, `FacePhys`):**
- **PhysFormer** (Yu et al., CVPR 2022, `10.1109/CVPR52688.2022.00415`, `arXiv:2111.12082`), **Dual-GAN** (Lu et al., CVPR 2021), **Contrast-Phys+** (Sun & Li, *IEEE TPAMI* 2024, `10.1109/TPAMI.2024.3367910`), **RhythmFormer** (Zou et al., 2025, `arXiv:2502.14815`), **rPPG-Toolbox** (Liu et al., NeurIPS 2023, `10.52202/075280-2995`), and **FacePhys** (Tsinghua/UW, NeurIPS, `arXiv:2512.06275`) demonstrate remarkable HR generalization and evaluate spectral HRV primarily on **high-quality 60 fps ECG (OBF)** or **uncompressed 30 fps (UBFC-rPPG)**—and **deliberately omit HRV tables on VIPL-HR and MMPD** because compression, VFR, and motion corrupt beat-to-beat IBI extraction.

### 6.3 Ultra-Short-Term Window Duration Requirements (Tier B — ECG Ground Truth)

MirrXor's current heart-rate pipeline uses **20 s windows** (`README.md`). Authoritative ECG HRV duration studies prove **20 s is insufficient for credible HRV**:
- **Munoz et al. (2015)** (*PLoS ONE* 10(9):e0138921, `10.1371/journal.pone.0138921`, PMID `26414314`): Against 240–300 s gold-standard ECG, **RMSSD** requires $\ge 30\text{–}60\text{ s}$ (even on clean ECG, single 10 s segments have higher variance than 30–120 s), while **SDNN** requires **$\ge 120\text{ s}$** for near-perfect alignment.
- **Shaffer & Ginsberg (2017)** (*Front. Public Health* 5:258, `10.3389/fpubh.2017.00258`, PMID `29034226`): Standard short-term HRV is **5 min (300 s)**; minimum ultra-short-term thresholds even on **clean ECG** are **$\ge 60\text{ s}$ for RMSSD**, **$\ge 120\text{ s}$ for SDNN and HF**, and **$\ge 120\text{–}300\text{ s}$ for LF and LF/HF**. Under noisier facial rPPG (where 5–10% of beats may be artifact-rejected), **60 s is the absolute minimum for $\ln\text{RMSSD}$ and 120 s for SDNN**, while **LF/HF requires $\ge 180\text{–}300\text{ s}$** of uninterrupted motion-free video.

---

## 7. Q3 — Chinese Clinical & TCM Autonomic / Pulse-Variability Evidence (中文临床与中医自主神经/脉率变异性证据)

To avoid conflating clinical evidence with marketing or subjective scales, all live-verified Chinese and TCM studies are strictly partitioned into **Tier A1/A2 (Facial rPPG vs Instrument Reference)**, **Tier B (Contact PPG / TCM Radial Pulse vs ECG)**, and **Tier C (Subjective Scales / Unvalidated Facial-TCM Claims)**.

### 7.1 Tier A1 / A2 — Chinese Facial-Video rPPG HRV & Cardiovascular Validations

| Study (Live-Verified) | Tier | Venue & Identifier | Cohort ($N$) & Capture | Reference | Quantitative Findings & Critical Limitations |
|---|---|---|---|---|---|
| **张弛、袁琳、陈诗惠、朱艺、侯晓旭 (2020)** 《基于非接触式测量的极短时心率变异性分析》 (北航) | **A1** | 《航天医学与医学工程》 2020, 33(2), CN 11-2774/R (CNKI / SinoMed) | **$N=12$ healthy males**, **high-speed camera** (高速摄像机), ICA facial iPPG | Simultaneous **ECG** | Reported ultra-short-term **RMSSD $r > 0.98$**, **SDNN $r \approx 0.90$**, VLF/LF/HF $r > 0.80$. **Limitation:** High-speed lab camera (not 30 fps consumer webcam), very small homogeneous male cohort ($N=12$), seated controlled lighting. |
| **孔令琴、陈飞、赵跃进、董立泉、刘明、惠梅 (2021)** 《融合心率变异性与表情的非接触心理压力检测》 (北理工) | **A1 (task-level)** | 《光学学报》 2021, 41(3), DOI `10.3788/AOS202141.0310003` | Lab facial iPPG + expression multimodal stress task | Simultaneous **ECG** | Extracted SDNN, RMSSD, LF, HF, LF/HF from facial iPPG fused with facial expression in SVM stress classifier; validated stress classification concordance against ECG, **not** clinical millisecond Bland–Altman HRV interchangeability. |
| **Odinaev et al. (2023)** WaveHRV (HKUST 香港科大) | **A2** | *Bioengineering* 10(7):851, `10.3390/bioengineering10070851`, PMID `37508878` | UBFC-rPPG ($N=42$) + Chinese **VIPL-HR** ($N=107$) | Contact PPG | Achieved **RMSSD MAE 10.5 ms**, **SDNN MAE 6.15 ms** on uncompressed 30 fps UBFC-rPPG, but explicitly reported **large MAE/SD breakdown on VIPL-HR** due to compression, VFR, and head motion. |
| **Chin et al. (2026)** PanopticAI & CUHK 威尔斯亲王医院 | **A1 (HR only)** | *Bioengineering* 13(2):246, `10.3390/bioengineering13020246`, PMID `41749785` | **$N=50$ cardiovascular disease (CVD) patients**, 817 samples | Simultaneous **ECG** & PPG | Validated **pulse rate**: MAE **1.061 BPM**, RMSE **2.845 BPM**, $r = 0.962$. Demonstrates clinical hospital feasibility for *mean HR*, **not** beat-level RMSSD/LF-HF in CVD/arrhythmia patients. |
| **赵彦涛等 (2017)** 《基于主成分分析和重叠直方图统计的视频信号心率测量》 & **张家成等 (2017)** | **A1 (HR only)** | 《中国生物医学工程学报》 2017 | Consumer webcam facial iPPG | **ECG** (Bland–Altman) | Validated mean HR consistency against ECG; established illumination/motion preprocessing without 30 fps HRV Bland–Altman equivalence. |
| ***Traditional Medicine Research* (2023)** *"Pulse rate estimation based on facial videos"* | **A2 (HR only)** | *Tradit. Med. Res.*, DOI `10.53388/TMR20230704001` | Self-constructed + public facial video datasets | Contact PPG | Explicitly framed around TCM facial/pulse assessment, but evaluates **pulse rate (PR)** only—**no ECG-validated HRV (RMSSD/SDNN/LF-HF)**. |

### 7.2 Tier B — Chinese Clinical & TCM Contact-PPG / Radial-Pulse PRV vs ECG Studies (Physiological Ceiling)

| Study (Live-Verified) | Tier | Venue & Identifier | Cohort ($N$) & Sensor | Reference | Quantitative Findings & Relevance to TCM / MirrXor |
|---|---|---|---|---|---|
| **《基于脉率变异性的心率变异性估计可行性分析》 (2017)** | **B** | 《东北大学学报（自然科学版）》 2017, DOI `10.3969/j.issn.1005-3026.2017.01.007` | $N=45$ healthy adults, contact PPG / pulse wave | Simultaneous **ECG** | Mean NN difference $< 3\text{ ms}$; SDNN & RMSSD **$r > 0.91$ ($p<0.01$)**; minor HF spectral divergence from respiratory modulation. |
| **《光电容积脉搏波信号与心电信号测量心率变异性的对比研究》 (2018)** | **B** | 《中国生物医学工程学报》 2018 | $N=46$ resting healthy adults, contact PPG | Simultaneous **ECG** | Spectral HRV correlation **$r > 0.98$ ($p<0.01$)** at quiet rest; Chinese clinical Bland–Altman analyses consistently conclude LoAs remain too wide for clinical arrhythmia/critical-care ECG replacement. |
| **Hong et al. (2025)** *"Fusing wrist pulse and ECG data for enhanced identification of coronary heart disease and its complications"* (上海中医药大学团队) | **B** | *Frontiers in Physiology* 2025, `10.3389/fphys.2025.1628309`, PMID `40735393` | Multicenter CHD + control clinical cohort; **contact wrist pressure pulse wave (PPW, 中医寸关尺脉象)** | Simultaneous **limb-lead ECG** (RR, SDNN, RMSSD) | Fusing TCM radial PPW morphology with ECG HRV yielded 76.32% accuracy (F1 75.88%). Crucially, **TCM cardiovascular autonomic validation uses contact radial pressure sensors + ECG**, not 30 fps webcam facial video. |
| **李昭宇等 (2021)** 《小青龙汤治疗寒痰阻肺型慢性心力衰竭的临床疗效及作用机制》 | **B (ECG-based TCM trial)** | 《中国实验方剂学杂志》 2021, DOI `10.13422/j.cnki.syfjx.20201976` | Chronic heart failure TCM syndrome clinical cohort | **Medical ECG HRV** (SDNN, RMSSD, LF, HF) + TCM syndrome score | Exemplifies mainland Chinese TCM autonomic trials: **HRV is captured by clinical ECG/Holter**, paired with TCM syndrome differentiation (辨证积分), never by 30 fps webcams. |

### 7.3 Tier C — Subjective Ratings, Unvalidated Facial-TCM Claims & Evidence Gap
- **Critical Distinction (实证区分):** Across CNKI, Wanfang, PubMed, and Chinese core TCM journals (《中华中医药杂志》《中国中西医结合杂志》), **TCM constitution/syndrome autonomic studies** fall sharply into two non-overlapping worlds:
  1. **Instrument-validated (Tier B):** Medical ECG/Holter HRV or contact radial sphygmograph (脉象仪) + ECG studies correlating autonomic indices (SDNN, RMSSD, LF/HF) with TCM syndromes (e.g., 气虚、阴虚、阳虚、肝郁气滞) or interventions (针刺、太极拳、中药复方).
  2. **Subjective / unvalidated (Tier C):** Facial inspection (望诊/面诊) machine-vision studies mapping static facial color/texture or unvalidated webcam indices to subjective TCM constitution questionnaires or self-reported fatigue/stress scores **without simultaneous ECG HRV ground truth**, plus commercial wellness SDK claims lacking independent unseen-subject Bland–Altman ECG validation.
- **Bottom Line for Q3:** Chinese clinical and TCM literature **reinforces** rather than overturns the international physical limit: resting contact PRV tracks ECG well for broad trends ($r > 0.91\text{–}0.98$), high-speed lab cameras can track ultra-short resting HRV in small seated cohorts ($N=12$), **but zero peer-reviewed Chinese clinical or TCM evidence supports 30 fps consumer-webcam HRV as an ECG substitute**.

---

## 8. Preregistered Prediction Scorecard (预注册预测事后检验)

| Prediction | Pre-Search Hypothesis (Locked in `91f3e13`) | Post-Search Outcome | Live-Verified Evidence Summary |
|---|---|---|---|
| **P1** | Raw 30 fps quantization gives $\sigma_{\text{IBI}} = 13.61\text{ ms}$, $\sigma_{\Delta\text{IBI}} = 23.57\text{ ms}$, inflating RMSSD in quadrature | **CONFIRMED** | Exact analytical derivation verified; Béres & Hejjel (2021) prove $\ge 50\text{ Hz}$ needed without interpolation; Choi & Shin (2017) confirm RMSSD/pNN50 cliff below 15–20 Hz. |
| **P2** | Interpolation fixes noiseless quantization ($<2\text{–}5\text{ ms}$), but SNR + VFR + H.264 re-introduce $\ge 8\text{–}20\text{ ms}$ per-beat jitter | **CONFIRMED (Refined)** | Parabolic interpolation drops noiseless 30 fps error to $0.25\text{ ms}$ RMS, **but** exact CRLB proves in-band rPPG SNR (3–10 dB) alone creates $14\text{–}32\text{ ms}$ per-beat jitter; H.264 CRF $\ge 22$ breaks deep models (Speth et al.; Nowara & McDuff 2021). |
| **P3** | Hierarchy: HR > SDNN ($r\approx 0.75\text{–}0.95$ clean) > RMSSD (10–25 ms clean, $>20\text{–}40\text{ ms}$ compressed/VFR/motion) > LF/HF & pNN50 | **CONFIRMED** | Clean raw 30 fps: SDNN MAE 3.5–18.7 ms, RMSSD MAE 10.5–16.5 ms (Pstraś 2025/2026, WaveHRV 2023, VitalLens 2.0 2025, Gudi 2020). Compressed/VFR/motion: RMSSD MAE **42.9–119 ms** (Gudi Table 3). LF/HF fails (van Es 2023 NRMSE $>0.20$). |
| **P4** | Even contact PPG PRV diverges from ECG by 2–10 ms on RMSSD and overestimates HF/RMSSD via PTT | **CONFIRMED** | Schäfer & Vagedes (2013), Pinheiro (2016), Mejía-Mejía (2020), and Yuda (2020: HF +18.3% to +24.5%, LF/HF −15.0% to −30.2%, inter-site 18%). |
| **P5** | Chinese/TCM literature has strong contact-PPG vs ECG at rest, small lab facial rPPG cohorts, and TCM autonomic studies relying on ECG/radial pulse rather than 30 fps webcams | **CONFIRMED** | 东北大学学报 (2017, $r>0.91$), 中国生物医学工程学报 (2018, $r>0.98$), 张弛等 (2020, $N=12$ high-speed camera), Hong et al. (2025, TCM wrist PPW + ECG), 李昭宇等 (2021, ECG HRV). Zero 30 fps webcam TCM ECG-HRV trials. |
| **P6** | Verdict prior: NO-GO for general 30 fps webcam HRV; at most Conditional-Go under strict resting/raw/interpolated/long-window gates | **CONFIRMED** | Gate 1 (unconditional GO) fails decisively; Gate 2 (Conditional-Go) is met *only* for gated resting SDNN / $\ln\text{RMSSD}$ trend under strict fail-closed protocol. |

---

## 9. Q4 — Final Gate Evaluation & MirrXor Product Decision (MirrXor 最终决策与工程前置条件)

### 9.1 Formal Gate-by-Gate Scoring

| Preregistered Gate | Metric / Criterion | Live Evidence | Gate Result |
|---|---|---|---|
| **Gate 1 — GO** (Default 30 fps MacBook/Web HRV) | $\ge 2$ unseen-subject ECG studies at $\le 30\text{ fps}$ consumer conditions: RMSSD MAE $\le 10\text{ ms}$, $r \ge 0.85$; SDNN MAE $\le 10\text{ ms}$, $r \ge 0.85$; LF/HF $r \ge 0.75$; robust to H.264 + VFR | Fails on consumer/compressed/VFR datasets (RMSSD MAE 43–119 ms on MoLi-PPG/COHFACE/VicarPPG-2/MAHNOB/VIPL-HR; VitalLens 2.0 RMSSD MAE 16.45 ms; LF/HF fails NRMSE < 0.20 and has −15% to −30% physiological bias). | **FAIL (`NO-GO` for default 30 fps)** |
| **Gate 2 — CONDITIONAL-GO** (Strictly Gated Resting PRV Check) | Under enforceable strict gates (seated rest, uncompressed raw frames, timestamped interpolation, $\ge 60\text{–}120\text{ s}$, high SNR), unseen resting SDNN MAE $\le 15\text{ ms}$ ($r \ge 0.80$) OR RMSSD MAE $\le 15\text{–}20\text{ ms}$ ($r \ge 0.75$), with restricted UX scope | **Pstraś et al. (2025/2026)** vs 1-lead ECG (tripod + LED, 60 s rest): SDNN MAE **3.5 ms** ($r=0.98$), $\ln\text{RMSSD}$ MAE **0.24** ($r=0.88$). **VitalLens 2.0 (2025)** ($N=422$ unseen): SDNN MAE **10.18 ms**, RMSSD MAE **16.45 ms**. **WaveHRV (2023)** (raw 30 fps): SDNN **6.15 ms**, RMSSD **10.5 ms**. | **PASS — ONLY under strict fail-closed protocol (SDNN / $\ln\text{RMSSD}$ trend only)** |
| **Gate 3 — NO-GO** (Standard Unconstrained 30 fps / LF-HF / pNN50) | Unconstrained 30 fps consumer webcam RMSSD $> 20\text{–}25\text{ ms}$ or LF/HF & pNN50 unreliable | Triggered for: (1) any unconstrained/desk/compressed/VFR 30 fps recording, (2) **all LF/HF** claims, (3) **all pNN50** claims at 30 fps, (4) MirrXor's current **20 s HR windows**, (5) post-exercise / talking / moving states. | **TRIGGERED (`NO-GO` outside strict rest protocol)** |

### 9.2 Metric-by-Metric Product Disposition for MirrXor

| Metric | Standard 30 fps Desk Webcam (Current 20 s MirrXor Window) | Strictly Gated Guided Rest Protocol ($\ge 60\text{–}120\text{ s}$, Raw, Interp, $\ge 500\text{ lux}$) | Native $\ge 60\text{ fps}$ Uncompressed Guided Rest (e.g. Continuity Camera / 60 fps USB) | BLE ECG Strap / Wearable Bridge (Polar H10 / Apple Watch / Oura) |
|---|---|---|---|---|
| **Mean HR / Resting BPM** | **GO** (existing MirrXor scope) | **GO** | **GO** | **GO** (Gold/Silver) |
| **SDNN (Resting Trend)** | **NO-GO** (20 s too short; VFR/SNR noise) | **CONDITIONAL-GO** ($\ge 120\text{ s}$, fail-closed) | **CONDITIONAL-GO** (stronger flicker/VFR margin) | **GO** |
| **$\ln\text{RMSSD}$ / RMSSD (Resting Trend)** | **NO-GO** (20–100+ ms error swamps recovery) | **CONDITIONAL-GO** ($\ge 60\text{ s}$, report $\ln\text{RMSSD}$ or recovery band + CI, fail-closed) | **CONDITIONAL-GO** (preferred camera path) | **GO** |
| **pNN50** | **NO-GO** (33.3 ms step vs 50 ms threshold) | **NO-GO** at 30 fps | **NO-GO** (PRV-vs-ECG bias + sensitivity) | **GO** (ECG only) |
| **LF / HF / LF-HF Ratio** | **NO-GO** | **NO-GO** (NRMSE $>0.20$ + −15% to −30% PTT bias) | **NO-GO** (irreducible PRV-vs-ECG bias) | **CONDITIONAL-GO** (ECG $\ge 300\text{ s}$ rest only) |

### 9.3 Exact Hardware, FPS, Duration & Engineering Prerequisites (If MirrXor Pursues Conditional-Go)

If MirrXor ever implements a dedicated **"Guided Resting Recovery Check"** (distinct from continuous desk pulse monitoring), **ALL 7 gates below MUST be enforced fail-closed** (abstain and display `"signal quality insufficient for HRV"` rather than outputting noisy numbers):

1. **Uncompressed Local Frame Access (Zero Video-Codec Path):**
   - **macOS:** Read uncompressed BGRA/YUV `CMSampleBuffer` frames directly from `AVCaptureVideoDataOutput` with hardware monotonic `CMSampleBufferGetPresentationTimeStamp` (PTS).
   - **Browser:** Read live `VideoFrame` via WebCodecs / `requestVideoFrameCallback` (`mediaTime` / `presentationTime`) from local `getUserMedia`—**never** run HRV on H.264/VP8 WebRTC streams, `MediaRecorder` files, or compressed MP4/WebM exports with H.264 $\text{CRF} \ge 20$ (Speth et al.; McDuff et al. 2017; Nowara et al. 2021).
2. **Frame-Rate & VFR-Jitter Gate:**
   - **Minimum:** Measured effective FPS $\ge 29.5\text{ fps}$, VFR frame-interval std $\sigma_{\Delta t} \le 2.0\text{ ms}$, max single-frame gap $\le 50\text{ ms}$ (zero dropped frames in scoring segment). Auto-abstain if low-light auto-exposure drops the camera below 28 fps!
   - **Preferred Hardware Tier:** Request **native 60 fps** where supported (external 60 fps USB-C webcams, iPhone Continuity Camera, or 60 fps AVFoundation formats) **only when front illumination is sufficient ($\ge 500\text{ lux}$)** so 60 fps does not starve sensor exposure.
3. **Mandatory Timestamped Sub-Frame Peak Localization:**
   - Resample the extracted facial BVP signal using its **true per-frame presentation timestamps** onto a uniform **$\ge 250\text{–}500\text{ Hz}$ grid** via cubic-spline or band-limited interpolation (or localize systolic peaks/upstroke-midpoints via parabolic/matched-filter refinement). **Never** compute IBIs on the raw 30 Hz frame grid (eliminates the 23.57 ms quantization floor).
4. **Minimum Recording Duration (Separate from 20 s HR Windows):**
   - **$\ge 60\text{ s}$** continuous artifact-free seated rest for **$\ln\text{RMSSD}$** (Munoz et al. 2015; Pstraś et al. 2025/2026).
   - **$\ge 120\text{ s}$** continuous artifact-free seated rest for **SDNN** (Munoz et al. 2015; Shaffer & Ginsberg 2017).
   - Never output HRV on MirrXor's default 20 s pulse windows.
5. **Lighting, Motion & CRLB-Backed SNR Gate (Fail-Closed):**
   - Front-facing even illumination $\ge 500\text{ lux}$ (Tohma/Yamazaki et al. 2021); lock exposure/white balance where OS APIs allow; warn on 50/60 Hz flicker.
   - Require seated stillness (face landmark displacement $< 1.5\text{ px/frame}$, zero talking/chewing/large head turns).
   - Enforce **in-band BVP SNR $\ge 12\text{–}15\text{ dB}$** across $[0.5, 4.0]\text{ Hz}$ (our CRLB shows below 10 dB, single-beat timing jitter exceeds $14\text{ ms}$ and RMSSD upward bias exceeds $+15\text{ ms}$).
   - Apply physiological IBI filtering ($300\text{–}1500\text{ ms}$, successive-beat outlier threshold $\pm 20\%$); **abstain completely** if $> 5\text{–}10\%$ of beats are rejected.
6. **Honest UX Framing & Prohibited Claims:**
   - Label output explicitly as **"Estimated Resting Pulse Rate Variability (PRV — SDNN / $\ln\text{RMSSD}$)"**, framed around **multi-day within-person seated morning baseline trends** (not single-reading absolute clinical scores).
   - Explicitly **exclude** LF/HF ratio ("sympathovagal balance"), pNN50, active/stress/post-exercise HRV, and any clinical/TCM diagnostic claim.
7. **Mandatory Pre-Ship Local ECG Validation Gate:**
   - Before turning on any camera-HRV feature in MirrXor, run a preregistered **unseen-subject simultaneous 1-lead ECG validation** (e.g., Polar H10 chest strap, $N \ge 30$, spanning Fitzpatrick skin types I–VI, actual MacBook FaceTime camera + Chrome `getUserMedia` at typical desk and guided-light setups) and require:
     - **SDNN:** MAE $\le 10\text{ ms}$, Pearson $r \ge 0.85$;
     - **RMSSD / $\ln\text{RMSSD}$:** RMSSD MAE $\le 15\text{ ms}$ (or $\ln\text{RMSSD}$ MAE $\le 0.20$), Pearson $r \ge 0.80$, with Bland–Altman bias and LoA reported transparently across skin-tone strata;
     - **Abstention rate** disclosed honestly (expect high abstention in dim/uncontrolled desk light—that is a feature, not a bug).
   - **Strategic Recommendation:** For MirrXor users who genuinely want accurate daily autonomic recovery / HRV today, **prioritize BLE ECG strap (Polar H10) and wearable PPG bridges (Apple Watch / Oura / HealthKit)**, keeping the 30 fps webcam focused on what it does credibly—resting pulse rate and respiration—until native 60 fps + verified local ECG validation clears Gate 2.

---

## 10. Live-Verified Bilingual Reference Registry (实证核验双语参考文献库)

### A. Standards, Sampling Physics, Compression & PRV-vs-ECG Ceiling (Tier B)
1. **Task Force of the ESC and NASPE (1996).** *Heart rate variability: standards of measurement, physiological interpretation, and clinical use.* Circulation, 93(5), 1043–1065 (also *Eur. Heart J.*, 17(3), 354–381). DOI: `10.1161/01.CIR.93.5.1043` | PMID: `8598068`. [Tier B]
2. **Shaffer, F., & Ginsberg, J. P. (2017).** *An Overview of Heart Rate Variability Metrics and Norms.* Frontiers in Public Health, 5, 258. DOI: `10.3389/fpubh.2017.00258` | PMID: `29034226` | PMCID: `PMC5624990`. [Tier B]
3. **Munoz, M. L., et al. (2015).** *Validity of (Ultra-)Short Recordings for Heart Rate Variability Measurements.* PLoS ONE, 10(9), e0138921. DOI: `10.1371/journal.pone.0138921` | PMID: `26414314` | PMCID: `PMC4586373`. [Tier B]
4. **Choi, A., & Shin, H. (2017).** *Photoplethysmography sampling frequency: pilot assessment of how low can we go to analyze pulse rate variability with reliability?* Physiological Measurement, 38(3), 586–600. DOI: `10.1088/1361-6579/aa5efa` | PMID: `28169836`. [Tier B]
5. **Béres, S., & Hejjel, L. (2021).** *The minimal sampling frequency of the photoplethysmogram for accurate pulse rate variability parameters in healthy volunteers.* Biomedical Signal Processing and Control, 68, 102589. DOI: `10.1016/j.bspc.2021.102589`. [Tier B]
6. **Schäfer, A., & Vagedes, J. (2013).** *How accurate is pulse rate variability as an estimate of heart rate variability? A review on studies comparing photoplethysmographic technology with an electrocardiogram.* International Journal of Cardiology, 166(1), 15–29. DOI: `10.1016/j.ijcard.2012.03.119` | PMID: `22809539`. [Tier B]
7. **Mejía-Mejía, E., Budidha, K., Abay, T. Y., May, J. M., & Kyriacou, P. A. (2020).** *Heart Rate Variability (HRV) and Pulse Rate Variability (PRV) for the Assessment of Autonomic Responses.* Physiological Measurement, 41(7) / Frontiers in Physiology. DOI: `10.1088/1361-6579/ab998c`. [Tier B]
8. **Yuda, E., Shibata, M., Ogata, Y., Ueda, N., Yambe, T., Yoshizawa, M., & Hayano, J. (2020).** *Differences in pulse rate variability with measurement site.* Journal of Physiological Anthropology, 39, 4. [Tier B]
9. **McDuff, D. J., Blackford, E. B., & Estepp, J. R. (2017).** *The Impact of Video Compression on Remote Cardiac Pulse Measurement Using Imaging Photoplethysmography.* IEEE FG 2017, pp. 63–70. DOI: `10.1109/FG.2017.17`. [Tier B]
10. **Nowara, E. M., McDuff, D., & Veeraraghavan, A. (2021).** *Systematic analysis of video-based pulse measurement from compressed videos.* Biomedical Optics Express, 12(1), 494–508. DOI: `10.1364/BOE.408471` | PMID: `33659085` | PMCID: `PMC7899506`. [Tier B]

### B. English & International Facial rPPG-HRV Benchmarks & Validations (Tier A1 / A2 / C)
11. **Poh, M.-Z., McDuff, D. J., & Picard, R. W. (2011).** *Advancements in Noncontact, Multiparameter Physiological Measurements Using a Webcam.* IEEE Trans. Biomed. Eng., 58(1), 7–11. DOI: `10.1109/TBME.2010.2086456` | PMID: `20952328`. [Tier A1/A2]
12. **Sun, Y., Hu, S., Azorin-Peris, V., Kalawsky, R., & Greenwald, S. E. (2012/2013).** *Noncontact imaging photoplethysmography to effectively access pulse rate variability.* Journal of Biomedical Optics, 18(6), 061205. DOI: `10.1117/1.JBO.18.6.061205`. [Tier A2]
13. **McDuff, D., Gontarek, S., & Picard, R. W. (2014).** *Improvements in Remote Cardiopulmonary Measurement Using a Five Band Digital Camera.* IEEE Trans. Biomed. Eng., 61(10), 2593–2601. DOI: `10.1109/TBME.2014.2323695` | PMID: `24835124`; and *Remote Measurement of Cognitive Stress via Heart Rate Variability*, IEEE EMBC 2014, pp. 2957–2960, DOI: `10.1109/EMBC.2014.6944243` | PMID: `25570611`. [Tier A2]
14. **Rodríguez, A. M., & Ramos-Castro, J. (2018).** *Video pulse rate variability analysis in stationary and motion conditions.* BioMedical Engineering OnLine, 17, 11. DOI: `10.1186/s12938-018-0437-0` | PMID: `29378598` | PMCID: `PMC5789600`. [Tier A1]
15. **van der Kooij, K. M., & Naber, M. (2019).** *An open-source remote heart rate imaging method with practical apparatus and algorithms.* Behavior Research Methods, 51, 2106–2119. DOI: `10.3758/s13428-019-01256-8`. [Tier A1 — HR focus]
16. **Gudi, A., Bittner, M., & van Gemert, J. (2020).** *Real-Time Webcam Heart-Rate and Variability Estimation with Clean Ground Truth for Evaluation.* Applied Sciences, 10(23), 8630. DOI: `10.3390/app10238630`. [Tier A1/A2 — 10-dataset HRV benchmark]
17. **Pai, A., Veeraraghavan, A., & Sabharwal, A. (2021).** *HRVCam: robust camera-based measurement of heart rate variability.* Journal of Biomedical Optics, 26(2), 022707. DOI: `10.1117/1.JBO.26.2.022707` | PMID: `33569935`. [Tier A1]
18. **Tohma, A., Nishikawa, M., Hashimoto, T., Yamazaki, Y., & Sun, G. (2021).** *Evaluation of Remote Photoplethysmography Measurement Conditions toward Telemedicine Applications.* Sensors, 21(24), 8357. DOI: `10.3390/s21248357` | PMID: `34960451`. [Tier A1]
19. **Boccignone, G., et al. (2022).** *pyVHR: a Python framework for remote photoplethysmography.* PeerJ Computer Science, 8, e929. DOI: `10.7717/peerj-cs.929` | PMID: `35494872`. [Framework]
20. **Yu, Z., Shen, Y., Shi, J., Zhao, H., Torr, P. H. S., & Zhao, G. (2022).** *PhysFormer: Facial Video-based Physiological Measurement with Temporal Difference Transformer.* IEEE/CVF CVPR 2022, pp. 4176–4186. DOI: `10.1109/CVPR52688.2022.00415` | `arXiv:2111.12082`. [Tier A1 on OBF]
21. **van Es, V. A. A., et al. (2023).** *Contactless Cardiovascular Assessment by Imaging Photoplethysmography: A Comparison with Wearable Monitoring.* Sensors, 23(3), 1505. DOI: `10.3390/s23031505` | PMID: `36772543`. [Tier A2]
22. **Odinaev, I., Wong, K. L., Chin, J. W., Goyal, R., Chan, T. T., & So, R. H. Y. (2023).** *Robust Heart Rate Variability Measurement from Facial Videos.* Bioengineering, 10(7), 851. DOI: `10.3390/bioengineering10070851` | PMID: `37508878`. [Tier A2]
23. **Liu, X., et al. (2023).** *rPPG-Toolbox: Deep Remote PPG Toolbox.* NeurIPS 2023 Datasets & Benchmarks. DOI: `10.52202/075280-2995` | `arXiv:2210.00716`. [Benchmark]
24. **Rouast, P. V. (2025).** *VitalLens 2.0: High-Fidelity rPPG for Heart Rate Variability Estimation from Face Video.* Technical Report, `arXiv:2510.27028` | DOI: `10.48550/arXiv.2510.27028`. [Tier A1/A2 — 422 unseen subjects]
25. **Pstraś, L., Okupnik, T., Ponikowska, B., & Paleczny, B. (2025/2026).** *Estimating heart rate variability using facial video photoplethysmography: a pilot validation study.* medRxiv DOI: `10.1101/2025.02.13.25322028` / *Scientific Reports* (2026), DOI: `10.1038/s41598-026-70292-0`. [Tier A1 — 1-lead ECG]
26. **Finotti, G., Di Lernia, D., & Tsakiris, M. (2026).** *Validation of web-based remote photoplethysmography for heart rate measurement using standardized online infrastructure against ECG benchmarks.* Behavior Research Methods. DOI: `10.3758/s13428-026-03098-7` | PMID: `42509528`. [Tier A1 — Browser 30 fps]
27. **Public Datasets Cited:** PURE (`10.1109/ROMAN.2014.6926392`), UBFC-rPPG (`10.1016/j.patrec.2017.10.017`), COHFACE (`arXiv:1709.00962`), OBF (`10.1109/FG.2018.00043`), VIPL-HR (`arXiv:1810.04927`), UBFC-Phys (`10.1109/TAFFC.2021.3056960`), SCAMPS (`10.52202/068431-0271`, **Tier C synthetic**), MMPD (`10.1109/EMBC40787.2023.10340857`), FacePhys (`arXiv:2512.06275`), Contrast-Phys+ (`10.1109/TPAMI.2024.3367910`), RhythmFormer (`arXiv:2502.14815`).

### C. Chinese Clinical & TCM Autonomic / Pulse-Variability Literature (中文临床与中医文献)
28. **张弛，袁琳，陈诗惠，朱艺，侯晓旭 (2020).** 《基于非接触式测量的极短时心率变异性分析》 (*Very Short-term Heart Rate Variability Analysis Based on Non-contact Measurement*). 《航天医学与医学工程》, 33(2), CN 11-2774/R (CNKI / SinoMed). [Tier A1 — High-speed camera, $N=12$]
29. **孔令琴，陈飞，赵跃进，董立泉，刘明，惠梅 (2021).** 《融合心率变异性与表情的非接触心理压力检测》 (*Non-contact psychological stress detection by fusing heart rate variability with expression*). 《光学学报》, 41(3), 0310003. DOI: `10.3788/AOS202141.0310003`. [Tier A1 — task classification]
30. **Chin, J. W., et al. (2026).** *Clinical Validation of rPPG-Enabled Contactless Pulse Rate Monitoring Software in Cardiovascular Disease Patients* (PanopticAI & Prince of Wales Hospital, CUHK). *Bioengineering*, 13(2), 246. DOI: `10.3390/bioengineering13020246` | PMID: `41749785`. [Tier A1 — Clinical CVD HR]
31. **《基于脉率变异性的心率变异性估计可行性分析》 (2017).** 《东北大学学报（自然科学版）》, 2017(1). DOI: `10.3969/j.issn.1005-3026.2017.01.007`. [Tier B — Contact PPG PRV vs ECG, $N=45$]
32. **《光电容积脉搏波信号与心电信号测量心率变异性的对比研究》 (2018).** 《中国生物医学工程学报》, 2018. [Tier B — Contact PPG PRV vs ECG, $N=46$]
33. **Hong, L.-X., Wu, W.-J., Chen, X., Xiong, D.-Q., Zhang, Y.-Q., Xu, X.-D., Yan, J.-J., & Guo, R. (2025).** *Fusing wrist pulse and ECG data for enhanced identification of coronary heart disease and its complications.* Frontiers in Physiology, 16, 1628309. DOI: `10.3389/fphys.2025.1628309` | PMID: `40735393`. [Tier B — TCM radial pulse + ECG]
34. **李昭宇，王永成，周国锋，等 (2021).** 《小青龙汤治疗寒痰阻肺型慢性心力衰竭的临床疗效及作用机制》. 《中国实验方剂学杂志》, 2021. DOI: `10.13422/j.cnki.syfjx.20201976`. [Tier B — Clinical ECG HRV + TCM syndrome]
35. ***Traditional Medicine Research* (2023).** *Pulse rate estimation based on facial videos: an evaluation and optimization of the classical methods using both self-constructed and public datasets.* Tradit. Med. Res., 2023. DOI: `10.53388/TMR20230704001`. [Tier A2 — PR only, no HRV]
36. **张家成，邱天爽，马济通 (2017).** 《基于改进色度模型的非接触式心率检测与估计》; **赵彦涛，付美玲，王斌，张旭光，李小俚 (2017).** 《基于主成分分析和重叠直方图统计的视频信号心率测量》. 《中国生物医学工程学报》, 2017. [Tier A1 — HR only]
