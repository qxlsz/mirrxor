# Bilingual Biomedical-Optics & Signal-Delay Audit: Face-to-Wrist Pulse Transit Time (PTT) and Apple Watch Averaging Lag in MirrXor
# 双语生物医学光学与信号延迟审计：面部-腕部脉搏波传导时间（PTT）与 Apple Watch 平滑群延迟对 MirrXor 对比误差的定量影响

> **Status:** `PREREGISTERED PROTOCOL (PRE-SEARCH LOCK)`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-ptt-physiological-lag` (based cleanly on `origin/main` `adadbb6`)
> **Context Commits:** Watch trace contract (`84e2530`, showing 1.42–1.43% >2 BPM error persists on continuously changing pulse even with perfect clocks) and bilingual rPPG HRV evidence review (`d294bac`, documenting PRV-vs-ECG PTT variability bias).
> **Methodology:** Research-value-loop — Sections 1–4 below are locked, committed, and pushed to `origin/qxlsz/sprint-ptt-physiological-lag` **before** any external English or Chinese literature search is executed. Post-search findings will be appended in Sections 5–9 while preserving Sections 1–4 verbatim.

---

## 1. Preregistered Research Questions (预注册研究问题)

Following MirrXor's verified Watch trace contract (`84e2530`) and rPPG HRV review (`d294bac`), this audit separates **clock synchronization error** (solved by two-way interval bounds in `84e2530`) from **irreducible physiological propagation delay** and **algorithmic window/filter group delay** across MirrXor's Mac (`mac_app/session.py`, `macpulse/stream.py`, `macpulse/features.py`) and Web (`webapp/public/camera.js`, `webapp/public/dashboard.js`, `webapp/public/correlation.js`, `webapp/public/wearables.js`) comparison engines.

- **Q1 — Physiological Pulse Transit Time (PTT) & Pulse Arrival Time (PAT) Differential (生理脉搏波传导时间差):**
  What are the peer-reviewed quantitative ranges (in ms) for ECG R-peak to facial rPPG (carotid / forehead / cheek, $\text{PAT}_{\text{face}}$), ECG R-peak to radial/wrist PPG (Apple Watch site, $\text{PAT}_{\text{wrist}}$), and the resulting **face-to-wrist differential** ($\Delta\text{PTT}_{\text{wrist}-\text{face}} = \text{PAT}_{\text{wrist}} - \text{PAT}_{\text{face}}$)? How strongly do blood pressure (SBP/MAP), posture, and peripheral vasomotion modulate $\Delta\text{PTT}_{\text{wrist}-\text{face}}$, and how much of the observed BPM error during dynamic HR changes is attributable to physiological PTT vs beat-to-beat IBI/PRV timing?
- **Q2 — Apple Watch Internal Algorithmic Smoothing & Group Delay (Apple Watch 内部平滑算法群延迟):**
  What is the documented and empirically measured internal averaging window, effective group delay ($\tau_{\text{watch}}$), and transient attenuation of Apple Watch optical PPG heart-rate output in **Workout mode** (`HKWorkoutSession`, ~5 s cadence) versus **Resting / Background mode** against chest ECG during non-stationary heart-rate challenges (exercise onset/recovery, Valsalva maneuver, orthostatic stand-up)?
- **Q3 — Causal vs. Centered Webcam rPPG Window Alignment Error on HR Ramps (因果与居中摄像头窗口在心率斜坡上的对齐误差):**
  For a 10–20 s webcam rPPG sliding-window spectral estimator (specifically MirrXor's 20 s Hann-windowed POS/FFT pipeline in `macpulse/features.py` and `webapp/public/camera.js`), why does causal right-edge timestamping (`t_end`, currently used in `mac_app/session.py` with `MAX_LAG = 1.6 s` and `webapp/public/dashboard.js` with `"End times within 2 s"`) versus centered midpoint timestamping (`t_mid = t_end - W/2`, currently used in `webapp/public/correlation.js`) shift apparent camera-vs-Watch correlation error by **2–8+ BPM** during **1–3 BPM/s** HR ramps? How does this mechanistically explain `84e2530`'s persistent **1.42–1.43% >2 BPM** label error (and 6% error up to 6 BPM on 4–10 s bursts) even under perfect clocks?
- **Q4 — Exact Mathematical Lag Compensation & MirrXor Comparison Engine Contract (精确数学延迟补偿与 MirrXor 引擎对齐方案):**
  What exact mathematical lag compensation, matched-window reference filtering, timestamp convention, and dynamic ramp-rate gating should be specified for MirrXor's Mac and Web comparison engines (live display vs offline/delayed comparison), and what device-bench calibration checks are needed before promoting any dynamic-HR Watch label?

---

## 2. Preregistered Hypotheses, Quantitative Lag Bounds & Predictions (检索前预注册假设、定量界限与预测)

All numerical bounds below are stated **prior to web search** and will be explicitly audited as `CONFIRMED`, `REFINED`, or `FALSIFIED` against live-verified English and Chinese literature.

### H1 — Physiological Face-to-Wrist PTT Bounds (生理延迟假设)
- **H1a (Absolute PAT & Arterial PTT):**
  - Pre-ejection period (PEP, ECG Q/R to aortic valve opening): **60–110 ms** at rest (shortening to ~40–70 ms under sympathetic/exercise load).
  - Chest ECG R-peak to facial rPPG (forehead/cheek, supplied via carotid → supraorbital/facial arterial tree): $\text{PAT}_{\text{face}} \in [\mathbf{100,\ 200}]\text{ ms}$ (vascular $\text{PTT}_{\text{face}} \approx 40\text{–}90\text{ ms}$).
  - Chest ECG R-peak to wrist/radial PPG (Apple Watch dorsal wrist / radial arterial tree): $\text{PAT}_{\text{wrist}} \in [\mathbf{180,\ 300}]\text{ ms}$ (vascular $\text{PTT}_{\text{wrist}} \approx 110\text{–}190\text{ ms}$).
  - **Face-to-wrist physiological lag ($\Delta\text{PTT}_{\text{wrist}-\text{face}}$):** Forehead/cheek facial rPPG **leads** wrist PPG by **40–180 ms** across adults (typical seated resting mean predicted at **60–110 ms**; intra-facial forehead-vs-cheek offset predicted $<20\text{ ms}$).
- **H1b (Blood-Pressure & Vasomotor Modulation):**
  - Following the Moens–Korteweg and Hughes nonlinear arterial elasticity relations ($c \propto \sqrt{E_0 e^{\gamma P} h / (2\rho R)}$), elevated blood pressure stiffens arteries and shortens PTT.
  - Predicted BP sensitivity: radial/wrist PAT shortens by **~0.5–1.5 ms/mmHg** (5–15 ms per +10 mmHg SBP/MAP), whereas shorter carotid-facial pathways shorten by **~0.2–0.8 ms/mmHg**, yielding a net face-to-wrist modulation of roughly **−0.3 to −1.0 ms/mmHg** (i.e., **~12–40 ms** total shift during a 40 mmHg pressor transient such as Valsalva or intense exercise).
- **H1c (Scale Separation — BPM vs. Beat Timing):**
  - **Prediction:** Physiological $\Delta\text{PTT}_{\text{wrist}-\text{face}}$ ($\le 0.18\text{ s}$) contributes **$<0.2\text{ BPM}$** of static timing bias on a $1\text{ BPM/s}$ HR ramp and **$<0.5\text{ BPM}$** even from rapid BP-induced $d(\Delta\text{PTT})/dt$ shifts over a 10–20 s HR window. Therefore, physiological PTT is **negligible (<5% of error budget)** for 10–20 s mean-HR comparison against Apple Watch, whereas it is a **first-order confounder** for beat-to-beat IBI/HRV (`d294bac`) and optical beat-alignment.

### H2 — Apple Watch Algorithmic Smoothing & Group Delay Bounds (Apple Watch 算法平滑群延迟假设)
- **H2a (Workout Mode vs. Resting/Background Mode):**
  - **Workout mode** (`HKWorkoutSession` + continuous green LED PPG, ~5 s HealthKit sample interval): predicted effective internal averaging / causal smoothing group delay $\tau_{\text{watch,workout}} \in [\mathbf{3,\ 10}]\text{ s}$ (most likely **4–7 s** effective center lag behind instantaneous ECG HR during steady ramps, plus 1–5 s asynchronous HealthKit delivery latency separate from `startDate`).
  - **Resting / Background mode** (intermittent IR/green PPG, ~3–10 min on earlier watchOS/models; advertised up to ~5–30 s background cadence on newer hardware without guaranteed live delivery): predicted **unsuitable** for tracking HR ramps $>0.3\text{ BPM/s}$ due to sparse sampling, motion suppression, and unexposed integration windows.
- **H2b (Non-Stationary Autonomic Challenges):**
  - **Post-exercise recovery** (typical initial slope $r \approx -0.5\text{ to }-2.0\text{ BPM/s}$ over 15–60 s): predicted Watch-vs-ECG lag of **4–10 s**, creating transient Watch overestimation of **3–12 BPM** during fast recovery drops.
  - **Orthostatic stand-up** (10–20 s transient tachycardia peaking +15 to +30 BPM, ramp $\approx +1.0\text{ to }+2.5\text{ BPM/s}$): predicted peak attenuation of **5–15 BPM** plus 4–8 s phase delay on Watch workout HR.
  - **Valsalva maneuver** (Phase II tachycardia and Phase IV rapid vagal overshoot bradycardia, $|r| \approx 1.5\text{–}4.0\text{ BPM/s}$ over 5–15 s): predicted severe attenuation (>30–50% of peak excursion) on both Apple Watch smoothed HR and 20 s webcam rPPG.

### H3 — Webcam rPPG Window Group Delay & Causal vs. Centered Alignment Bounds (摄像头窗口群延迟与对齐误差假设)
- **H3a (Exact Linear-Ramp Group Delay):**
  - For any symmetric window $w(u)$ on $[t_{\text{end}} - W, t_{\text{end}}]$ (rectangular or Hann, as in `macpulse/features.py` `np.hanning(600)` and `webapp/public/camera.js`), the energy-weighted temporal centroid is exactly $t_{\text{mid}} = t_{\text{end}} - W/2$, giving causal group delay $\tau_{\text{cam}} = W/2$:
    - $W = 20\text{ s}$ (MirrXor Mac & Web default): $\tau_{\text{cam}} = \mathbf{10.0\text{ s}}$.
    - $W = 10\text{ s}$ (short-window POS): $\tau_{\text{cam}} = \mathbf{5.0\text{ s}}$.
  - Under a linear HR ramp $\text{HR}(t) = \text{HR}_0 + r \cdot t$:
    - **Causal right-edge comparison** (`mac_app/session.py` pairing `w.end - stamp <= 1.6 s`; `webapp/public/dashboard.js` `"End times within 2 s"`) incurs systematic bias:
      $$\Delta\text{HR}_{\text{causal}} = \text{HR}_{\text{cam}}(t_{\text{end}}) - \text{HR}_{\text{watch}}(t_{\text{end}}) \approx -r \cdot (\tau_{\text{cam}} - \tau_{\text{watch}})$$
      For $W = 20\text{ s}$ ($\tau_{\text{cam}} = 10\text{ s}$) and $\tau_{\text{watch}} \in [3, 6]\text{ s}$, $\Delta\tau \in [4, 7]\text{ s}$, producing **4–7 BPM** error at $r = 1\text{ BPM/s}$ and **8–14 BPM** at $r = 2\text{ BPM/s}$ (or **2–8 BPM** across $0.5\text{–}2.0\text{ BPM/s}$ ramps, and **10–30 BPM** against unsmoothed ECG at 1–3 BPM/s!).
    - **Centered midpoint comparison** (`webapp/public/correlation.js` matching Watch sample $t$ to $t_{\text{end}} - 10\text{ s}$) removes $\tau_{\text{cam}}$ relative to instantaneous ECG, **but over-corrects against a causal Apple Watch** by reversing the bias to:
      $$\Delta\text{HR}_{\text{midpoint}} \approx +r \cdot \tau_{\text{watch}} \in [+3,\ +6]\text{ BPM at } r = 1\text{ BPM/s}$$
- **H3b (Chirp Smearing & Second-Order Curvature):**
  - On a linear chirp with slope $r$ (BPM/s), total frequency sweep across a window $W$ is $\Delta f_{\text{BPM}} = |r| \cdot W$. When $|r| \cdot W$ exceeds the Hann mainlobe FWHM ($\approx 1.44 \cdot 60/W\text{ BPM} = 4.32\text{ BPM}$ for $W=20\text{ s}$, i.e., $|r| \gtrsim 0.22\text{–}0.35\text{ BPM/s}$), spectral energy spreads across adjacent BPM bins, degrading SNR and causing MirrXor's half-window consistency gates (`support` in `macpulse/features.py` and `agrees(pooled.slice(0,300))` in `webapp/public/camera.js`, which checks $|\text{peak}_{\text{first}} - \text{peak}_{\text{second}}| \le 5\text{ BPM}$, equivalent to $|r| \le 0.5\text{ BPM/s}$!) to either abstain or bias toward the higher-amplitude half.
  - On curved HR peaks/troughs ($\kappa = d^2\text{HR}/dt^2$), a Hann window has **2.55× lower curvature bias** than a rectangular window of the same length ($\sigma_{\text{Hann}}^2 / \sigma_{\text{rect}}^2 \approx 0.0326 / 0.0833 \approx 0.39$, i.e., $0.39\times$ the bias).

### H4 — Reconciliation with `84e2530` & MirrXor Engine Recommendation Prediction (引擎改进预测)
- **Prediction:** Even with zero clock error (`84e2530`), pairing single-point or short-horizon Watch samples to 20 s camera windows without **matched-kernel temporal averaging** or **ramp-rate gating** leaves an irreducible >2 BPM tail ($\ge 1\text{–}6\%$ during changing HR and bursts).
- **Predicted Recommended Architecture:**
  1. Never treat causal right-edge pairing (`w.end - stamp <= 1.6 s`) as temporally aligned during non-stationary HR; separate **display responsiveness** (live causal UI) from **validation pairing** (midpoint/lag-compensated or matched-window integration).
  2. For offline/delayed comparison (Mac trace contract & Web `correlation.js`), compute a **kernel-matched Watch reference** (Hann- or uniform-weighted average of Watch samples across the same $[t_{\text{start}}, t_{\text{end}}]$ shifted by calibrated $\hat{\tau}_{\text{watch}}$) when Watch cadence is dense ($\le 6\text{ s}$ workout mode), and enforce an explicit **stationarity / ramp-rate gate** ($|\widehat{d\text{HR}/dt}| \le 0.25\text{–}0.35\text{ BPM/s}$) whenever $\tau_{\text{watch}}$ is uncalibrated or cadence is sparse.

---

## 3. Preregistered Bilingual Search Strategy & Eligibility Criteria (双语检索策略与纳入标准)

1. **English Biomedical-Optics & Wearable Validation Literature:**
   - Databases/sources via live web search: PubMed / PMC, IEEE Xplore / IEEE TBME / JBHI, *Physiological Measurement*, *Biomedical Optics Express*, *Nature / npj Digital Medicine*, *JMIR mHealth / JMIR Cardio*, Apple Developer Documentation (`HKQuantitySample`, `HKWorkoutSession`, Apple Watch HR validation studies).
   - Core queries: facial rPPG vs wrist/finger PPG PTT/PAT; forehead/cheek vs radial pulse transit time; Moens-Korteweg BP PTT sensitivity; Apple Watch heart rate lag/averaging window during exercise recovery, Valsalva, orthostatic stand-up; sliding-window rPPG group delay and non-stationary heart rate ramp tracking.
2. **Chinese Biomedical Engineering & Optics Literature (中文生物医学工程与光学文献):**
   - Core Chinese journals/sources: 《生物医学工程学杂志》(*Journal of Biomedical Engineering*), 《中国生物医学工程学报》(*Chinese Journal of Biomedical Engineering*), 《光学学报》(*Acta Optica Sinica*), 《仪器仪表学报》(*Chinese Journal of Scientific Instrument*), 《红外与激光工程》, CNKI / Wanfang / CQVIP / PubMed Chinese-author bilingual papers.
   - Core queries: `面部 远程光电容积脉搏波 rPPG 脉搏波传导时间 PTT 腕部 桡动脉`, `额头 面颊 脉搏波到达时间 PAT 血压 调制`, `Apple Watch 运动心率 延迟 平滑窗口 恢复期`, `滑动窗口 rPPG 心率突变 滞后 群延迟`.
3. **Evidence Verification Rule:** Every cited study, number, journal/year, and URL must be verified from live search results returned *after* this preregistration commit is pushed. Any unverified or inaccessible primary figure will be explicitly flagged as unavailable rather than interpolated.

---

## 4. Preregistered Analytical Signal-Delay Plan (解析信号延迟分析计划)

Without heavy compute, we will analytically derive and verify (via closed-form calculus and lightweight 1-D synthetic verification) the exact error equations for:
1. Rectangular vs. Hann window temporal centroid ($\tau = W/2$), second central moment ($\sigma_w^2$), and instantaneous frequency bias under linear ramp ($r$) and quadratic curvature ($\kappa$).
2. Exact spectral chirp broadening ($\Delta f_{\text{chirp}} = |r| W$) vs. Hann mainlobe width and MirrXor's exact half-window consistency gate (`macpulse/features.py` `support`, `webapp/public/camera.js` `±5 BPM` split gate).
3. Exact closed-form comparison error table across MirrXor's three current code paths (`mac_app/session.py`, `webapp/public/dashboard.js`, `webapp/public/correlation.js`) vs. a lag-compensated / matched-kernel comparison contract under $r \in \{0.2, 0.5, 1.0, 2.0, 3.0\}\text{ BPM/s}$ and $\tau_{\text{watch}} \in \{0, 3, 5, 8\}\text{ s}$.

---

*(End of Pre-Search Preregistration Lock — Live literature synthesis and analytical results will be appended below in subsequent commits.)*
