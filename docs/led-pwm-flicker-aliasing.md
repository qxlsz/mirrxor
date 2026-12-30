# LED PWM & 50/60 Hz Ambient Flicker Aliasing in Consumer-Webcam rPPG — Bilingual Biomedical-Optics Audit & Background-Patch Veto Specification

> **Status:** Preregistration committed prior to literature search (`research-value-loop`, Phase 1).
> **Branch:** `qxlsz/sprint-led-pwm-aliasing` (based on `origin/main` `82d05c1`).
> **Target pipeline context:** MirrXor cardiac pulse band `0.70–3.00 Hz` (`42–180 BPM`; acceptance window `55–165 BPM` in `pulse/pulse.py`), three facial ROIs (forehead `y ∈ [0.13, 0.30]`, left/right cheeks `y ∈ [0.55, 0.72]` in `pulse/video.py`), 20 s windows resampled to 30 Hz.
> **Scope constraint:** Pure bilingual literature verification + exact analytical aliasing/rolling-shutter optics math. Zero production code edits.

---

## 1. Preregistered Research Questions (Before Literature Search)

- **RQ1 (Temporal Aliasing Geometry — 50 Hz vs. 60 Hz & LED PWM):** Under consumer frame rates (`29.97 fps` NTSC `30000/1001`, exact `30.00 fps`, `25.00 fps` PAL, `24.00 fps` / `23.976 fps`, low-light `15.00 fps`, and realistic VFR sag/drift), which exact combinations of mains flicker (`50/100/200/300 Hz` in China/EU/India; `60/120/240/360 Hz` in US/TW/KR) and `100–240+ Hz` LED PWM frequencies fold directly into the `0.70–3.00 Hz` (`42–180 BPM`) cardiac band or into the `2×` harmonic band used by rPPG rankers?
- **RQ2 (Exposure-Time Sinc Filtering & Anti-Banding Failures):** How does CMOS boxcar exposure integration $H_{\text{exp}}(f) = \operatorname{sinc}(f T_{\text{exp}})$ govern flicker amplitude, and under what realistic indoor conditions (bright mixed daylight forcing short $T_{\text{exp}}$, 50/60 Hz region mismatch in UVC/AVFoundation drivers, non-mains LED PWM frequencies, or RC-oscillator frequency drift) do hardware anti-banding locks fail?
- **RQ3 (Chrominance Leakage Past POS/CHROM):** Since idealized multiplicative achromatic flicker is orthogonal to POS (`g − b`, `g + b − 2r`) and CHROM (`3r − 2g`, `1.5r + g − 1.5b`), which physical and ISP mechanisms (non-linear sRGB gamma/pedestal, dual-illuminant color-temperature mixing, red phosphor millisecond afterglow such as KSF/Mn⁴⁺, Bayer/clipping asymmetry, raw-green channel features, or AE/AWB closed-loop hunting) actually cause aliased flicker to survive into rPPG estimates?
- **RQ4 (Rolling-Shutter Spatial Banding & Inter-ROI Phase Lag):** How does CMOS rolling-shutter row readout ($\tau_{\text{line}}$, total frame readout time $T_{\text{ro}}$) create a vertical phase gradient $\Delta\phi(y) = 2\pi f_L \tau_{\text{line}} \Delta y$ across MirrXor's forehead vs. cheek ROIs and between facial ROIs and background patches—and why does naive time-domain background subtraction fail under rolling shutter?
- **RQ5 (Bilingual Peer-Reviewed Evidence Base):** What do peer-reviewed English (IEEE TBME/TBIOM/CVPR/Access, *Optics Express*, *Biomedical Optics Express*, *Physiological Measurement*) and Chinese (*光学学报*, *中国生物医学工程学报*, *红外与激光工程*, *激光与光电子学进展*, *仪器仪表学报*, *生物医学工程学杂志*, etc.) studies report on indoor LED/mains flicker aliasing, rolling-shutter banding suppression, and background-referenced rPPG?
- **RQ6 (Fail-Closed Background-Patch Veto Rules):** What exact background-reference patch geometry, patch-hygiene filters, phase-invariant coherence / spectral-veto thresholds, and rolling-shutter spatial-banding diagnostics reliably reject aliased flicker without false-vetoing genuine pulse or failing under background shadows/motion?

---

## 2. Preregistered Exact Analytical Aliasing Predictions

### 2.1 Governing Equations

1. **Baseband Aliasing Frequency** for optical flicker frequency $f_L$ sampled at frame rate $f_s$:
   $$f_{\text{alias}}(f_L, f_s) = \left|\, f_L - f_s \cdot \operatorname{round}\!\left(\frac{f_L}{f_s}\right) \right| \in \left[0, \frac{f_s}{2}\right], \qquad \text{BPM}_{\text{alias}} = 60 \cdot f_{\text{alias}}.$$
2. **In-Band VFR Danger Intervals** where $f_{\text{alias}} \in [0.70, 3.00]\text{ Hz}$ (`42–180 BPM`) around harmonic order $k = \operatorname{round}(f_L / f_s)$:
   $$f_s \in \left[\frac{f_L - 3.00}{k},\; \frac{f_L - 0.70}{k}\right] \;\cup\; \left[\frac{f_L + 0.70}{k},\; \frac{f_L + 3.00}{k}\right].$$
3. **PWM Harmonic Comb** for a rectangular LED PWM waveform of frequency $f_{\text{PWM}}$ and duty cycle $D \in (0,1)$:
   $$I(t) = I_{\max}\left[D + \sum_{m=1}^{\infty} \frac{2\sin(\pi m D)}{\pi m}\cos(2\pi m f_{\text{PWM}} t)\right].$$
   Even if the $m=1$ fundamental folds outside $[0.70, 3.00]\text{ Hz}$, harmonics $m = 2, 3, \dots$ fold independently at $f_{\text{alias}}(m f_{\text{PWM}}, f_s)$.
4. **Exposure Integration Transfer Function:**
   $$H_{\text{exp}}(f_L, T_{\text{exp}}) = \operatorname{sinc}(f_L T_{\text{exp}}) = \frac{\sin(\pi f_L T_{\text{exp}})}{\pi f_L T_{\text{exp}}},$$
   which vanishes if and only if $f_L T_{\text{exp}} \in \mathbb{Z}^+$.
5. **Rolling-Shutter Vertical Banding & Inter-ROI Phase Lag:**
   For sensor active height $H$ rows, row-readout interval $\tau_{\text{line}}$, and total readout time $T_{\text{ro}} = H \tau_{\text{line}}$, row $y$ samples the flicker with phase lag $\phi(y) = 2\pi f_L y \tau_{\text{line}}$. Two vertical regions separated by $\Delta y$ rows experience a relative phase shift
   $$\Delta\phi = 2\pi f_L \Delta y\, \tau_{\text{line}} = 2\pi f_L T_{\text{ro}} \frac{\Delta y}{H},$$
   producing $N_{\text{bands}} = f_L T_{\text{ro}}$ bright/dark stripes per frame that scroll vertically at temporal frequency $f_{\text{alias}}(f_L, f_s)$.

### 2.2 Exact Folded Frequencies Across Nominal Frame Rates (`*` = Inside `0.70–3.00 Hz` Cardiac Band)

| Camera FPS ($f_s$) | 50 Hz (50 Hz asym) | 60 Hz (60 Hz asym) | 100 Hz (50 Hz $2\times$) | 120 Hz (60 Hz $2\times$) | 150 Hz (PWM / $3\times$50) | 180 Hz (PWM / $3\times$60) | 200 Hz (PWM / $4\times$50) | 240 Hz (PWM / $4\times$60) | 300 Hz ($6\times$50 / $5\times$60) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **30.000** (exact) | 10.000 Hz | 0.000 Hz | 10.000 Hz | 0.000 Hz | 0.000 Hz | 0.000 Hz | 10.000 Hz | 0.000 Hz | 0.000 Hz |
| **29.970** (`30000/1001`) | 9.940 Hz | 0.060 Hz | 10.090 Hz | 0.120 Hz (resp.) | 0.150 Hz (resp.) | 0.180 Hz (resp.) | 9.790 Hz | 0.240 Hz (resp.) | 0.300 Hz (resp.) |
| **29.700** (1.0% VFR sag) | 9.400 Hz | 0.600 Hz | 10.900 Hz | **1.200 Hz\* (72 BPM)** | **1.500 Hz\* (90 BPM)** | **1.800 Hz\* (108 BPM)** | 7.900 Hz | **2.400 Hz\* (144 BPM)** | **3.000 Hz\* (180 BPM)** |
| **29.500** (1.7% VFR sag) | 9.000 Hz | **1.000 Hz\* (60 BPM)** | 11.500 Hz | **2.000 Hz\* (120 BPM)** | **2.500 Hz\* (150 BPM)** | **3.000 Hz\* (180 BPM)** | 6.500 Hz | 4.000 Hz | 5.000 Hz |
| **29.000** (3.3% VFR sag) | 8.000 Hz | **2.000 Hz\* (120 BPM)** | 13.000 Hz | 4.000 Hz | 5.000 Hz | 6.000 Hz | **3.000 Hz\* (180 BPM)** | 8.000 Hz | 10.000 Hz |
| **25.000** (PAL exact) | 0.000 Hz | 10.000 Hz | 0.000 Hz | 5.000 Hz | 0.000 Hz | 5.000 Hz | 0.000 Hz | 10.000 Hz | 0.000 Hz |
| **24.700** (low-light VFR) | 0.600 Hz | 10.600 Hz | **1.200 Hz\* (72 BPM)** | 3.500 Hz | **1.800 Hz\* (108 BPM)** | 7.100 Hz | **2.400 Hz\* (144 BPM)** | 7.000 Hz | 3.600 Hz |
| **24.000** (cinema/AE step) | **2.000 Hz\* (120 BPM)** | 12.000 Hz | 4.000 Hz (2nd-harm. leak) | 0.000 Hz | 6.000 Hz | 12.000 Hz | 8.000 Hz | 0.000 Hz | 12.000 Hz |
| **23.976** (`24000/1001`) | **2.048 Hz\* (122.9 BPM)** | 11.928 Hz | 4.096 Hz | 0.120 Hz | 6.144 Hz | 11.808 Hz | 8.192 Hz | 0.240 Hz | 11.712 Hz |
| **15.000** (low-light half) | 5.000 Hz | 0.000 Hz | 5.000 Hz | 0.000 Hz | 0.000 Hz | 0.000 Hz | 5.000 Hz | 0.000 Hz | 0.000 Hz |

> **High-harmonic NTSC trap at exact `29.97003 fps`:** Even with ZERO VFR drift, higher PWM harmonics fold directly into the cardiac band at exact NTSC 29.97 fps: `720 Hz` (`3×240 Hz` or `6×120 Hz`) → **`0.719 Hz` (`43.2 BPM`)**; `900 Hz` (`9×100 Hz`) → **`0.899 Hz` (`53.9 BPM`)**; `1200 Hz` (`5×240 Hz` or `12×100 Hz`) → **`1.199 Hz` (`71.9 BPM`)**!

### 2.3 Exact VFR Danger Bands (`f_alias ∈ [0.70, 3.00] Hz`) Near Common Consumer Frame Rates

| Flicker $f_L$ | Grid / Source | Primary Danger Band near 30 fps | Danger Band near 24–25 fps | Danger Band near 15–20 fps |
|---|---|---|---|---|
| **100 Hz** | China/EU/India 50 Hz mains ($2\times$) | None near 30 fps (aliases to ~10 Hz) | `[24.250, 24.825]` & `[25.175, 25.750]` fps ($k=4$) | `[19.400, 19.860]`, `[20.140, 20.600]` ($k=5$); `[14.386, 14.714]` ($k=7$) |
| **120 Hz** | US/TW/KR 60 Hz mains ($2\times$) | **`[29.250, 29.825]`** & `[30.175, 30.750]` fps ($k=4$) | `[23.400, 23.860]` & `[24.140, 24.600]` fps ($k=5$) | `[19.500, 19.883]`, `[20.117, 20.500]` ($k=6$); `[14.625, 14.912]`, `[15.088, 15.375]` ($k=8$) |
| **150 Hz** | 50 Hz $3\times$ / 150 Hz LED PWM | **`[29.400, 29.860]`** & `[30.140, 30.600]` fps ($k=5$) | `[24.500, 24.883]` & `[25.117, 25.500]` fps ($k=6$) | `[14.700, 14.930]` & `[15.070, 15.300]` fps ($k=10$) |
| **180 Hz** | 60 Hz $3\times$ / 180 Hz LED PWM | **`[29.500, 29.883]`** & `[30.117, 30.500]` fps ($k=6$) | `[25.286, 25.614]` & `[25.814, 26.143]` fps ($k=7$) | `[19.667, 19.922]`, `[20.078, 20.333]` ($k=9$); `[14.750, 14.942]` ($k=12$) |
| **200 Hz** | 50 Hz $4\times$ / 200 Hz LED PWM | `[28.143, 28.471]` & `[28.671, 29.000]` fps ($k=7$) | `[24.625, 24.913]` & `[25.087, 25.375]` fps ($k=8$) | `[19.700, 19.930]` & `[20.070, 20.300]` fps ($k=10$) |
| **240 Hz** | 60 Hz $4\times$ / 240 Hz LED/OLED PWM | **`[29.625, 29.913]`** & `[30.087, 30.375]` fps ($k=8$) | `[23.700, 23.930]` & `[24.070, 24.300]` fps ($k=10$) | `[19.750, 19.942]` & `[20.058, 20.250]` fps ($k=12$) |
| **300 Hz** | 50 Hz $6\times$ / 60 Hz $5\times$ / PWM | **`[29.700, 29.930]`** & `[30.070, 30.300]` fps ($k=10$) | `[24.750, 24.942]` & `[25.058, 25.250]` fps ($k=12$) | `[19.800, 19.953]` & `[20.047, 20.200]` fps ($k=15$) |

---

## 3. Preregistered Falsifiable Hypotheses

- **H1 (VFR-Induced Cardiac Band Invasion Dominates Exact 30/29.97 fps):** At exact `30.00 fps` or `29.97 fps`, primary mains flicker (`100 Hz`, `120 Hz`, `240 Hz`) aliases either to DC (`0 Hz`), respiration (`0.12–0.24 Hz`), or far above the pulse band (`10.0–10.09 Hz`). Direct `0.70–3.00 Hz` cardiac-band contamination from primary `100–240 Hz` flicker is driven predominantly by **(a) sub-1 Hz to 2 Hz VFR sag/drift** (e.g., `29.25–29.91 fps` for `120/240 Hz`; `24.25–25.75 fps` for `100 Hz`), **(b) non-mains/free-running LED PWM crystal drift** ($\pm 0.5\text{–}3\%$ off `120/240 Hz`), **(c) exact `24.00/23.976 fps` under asymmetric `50 Hz` flicker**, and **(d) higher PWM harmonics (`720/900/1200 Hz`) at exact `29.97 fps`**.
  - *Falsification criterion:* Literature shows primary `100/120 Hz` flicker directly landing in `0.7–3.0 Hz` at exact `30.00/29.97 fps` without VFR drift, frequency offset, or nonlinear modulation.
- **H2 (Resampling Cannot Undo Optical Aliasing):** Linear or cubic interpolation of VFR frame timestamps onto a uniform `30 Hz` grid (as in `pulse/pulse.py:resample`) preserves any already-aliased sinusoid at its physical-time folded frequency $f_{\text{alias}}$, and non-uniform frame jitter spreads flicker energy into broadband/sideband spurs across `[0.7, 3.0] Hz`.
  - *Falsification criterion:* Evidence that temporal resampling alone removes aliased LED flicker captured at VFR.
- **H3 (Dual-Illuminant & Non-Linear Leakage Breaks POS/CHROM Orthogonality):** In real indoor webcams, POS and CHROM fail to fully cancel aliased flicker because of (i) mixed DC+AC lighting with different color temperatures ($\alpha_R \neq \alpha_G \neq \alpha_B$), (ii) sRGB gamma/tone-curve & pedestal nonlinearity, (iii) millisecond-scale red phosphor decay lag in high-CRI LEDs (e.g., KSF/Mn⁴⁺) or fluorescent phosphors, and (iv) un-normalized green features (`g`) in multi-feature rankers.
  - *Falsification criterion:* Peer-reviewed studies demonstrate that POS/CHROM achieves complete flicker immunity under mixed indoor LED + daylight or sRGB gamma webcams without background referencing or exposure locking.
- **H4 (Rolling-Shutter Phase Lag Breaks Naive Time-Domain Background Subtraction):** Because rolling-shutter readout introduces a vertical phase lag $\Delta\phi = 2\pi f_L \tau_{\text{line}} \Delta y$ across rows (typically $T_{\text{ro}} \approx 10\text{–}33\text{ ms}$, giving $1\text{–}4$ full cycles of `100–120 Hz` flicker across frame height), a background patch positioned above or below the face has an arbitrary phase offset relative to forehead/cheek ROIs. Therefore, **naive time-domain subtraction** (`face(t) − α·bg(t)`) fails or amplifies flicker unless patches are **row-aligned** with the facial ROI scanlines OR mitigation uses **phase-invariant spectral veto / complex adaptive filtering (RLS/NLMS with delay taps)**.
  - *Falsification criterion:* Empirical rolling-shutter rPPG studies show scalar time-domain subtraction from vertically offset background patches reliably cancels `100–240 Hz` rolling-shutter flicker across arbitrary readout times.
- **H5 (Exposure Anti-Banding Is Fragile Under Consumer Auto-Exposure):** Camera anti-banding (`50 Hz` = `10 ms` multiples; `60 Hz` = `8.333 ms` multiples) fails whenever (i) bright ambient light drives $T_{\text{exp}} < 8.33\text{ ms}$, (ii) region setting mismatches the local mains grid (`16.67 ms` under `100 Hz` leaves $|\operatorname{sinc}(5/3)| \approx 16.5\%$ residual; `20 ms` under `120 Hz` leaves $|\operatorname{sinc}(2.4)| \approx 12.6\%$), or (iii) LED PWM operates at a non-mains frequency (e.g., `150/180/200/240/480 Hz` or driver-specific PWM).
  - *Falsification criterion:* Standard OS/UVC 50/60 Hz anti-banding is empirically shown to eliminate LED PWM flicker across consumer laptops/phones without software detection.
- **H6 (Chinese & English rPPG Literature Converge on Background-Referenced Adaptive/Spectral Rejection):** Both IEEE/Optics Express papers (e.g., Wang/de Haan/Verkruysse/Li/Niu/Nowara) and Chinese biomedical-optics papers (*光学学报*, *中国生物医学工程学报*, *生物医学工程学杂志*, *电子学报*) document illumination-flicker artifacts and evaluate background-ROI adaptive filtering (NLMS/RLS/spectral subtraction) or rolling-shutter banding detection, while highlighting background-ROI pitfalls (shadows, specular walls, moving bystanders, and phase mismatch).
  - *Falsification criterion:* Literature search finds no substantive Chinese or English peer-reviewed work linking background patches, rolling-shutter banding, and indoor illumination flicker in rPPG.
- **H7 (Fail-Closed Veto Outperforms Blind Subtraction for MirrXor Safety):** For MirrXor's fail-closed clinical/wellness posture (prefer withholding a window over outputting a false BPM), a **row-aligned background-reference veto** combining magnitude-squared coherence (MSC), spectral peak co-location, and spatial rolling-shutter banding detection provides stronger false-alarm protection with lower distortion risk than unconditional background subtraction.
  - *Falsification criterion:* Literature demonstrates that unconditional subtraction strictly dominates fail-closed veto under rolling shutter and mixed-illuminant geometry without introducing spurious pulse peaks.

---

## 4. Preregistered Background-Reference Patch Veto Design Rules (v0 — Pre-Literature Draft)

To be refined and empirically calibrated against peer-reviewed evidence in Phase 2:

1. **Row-Aligned Dual-Band Geometry (Rolling-Shutter Safe):**
   - Extract background patches strictly within the **same horizontal scanline bands** as MirrXor's facial ROIs (`y_forehead = y_face + [0.13, 0.30]·h_face` and `y_cheeks = y_face + [0.55, 0.72]·h_face`), placed **laterally left and right** outside an expanded face/shoulder exclusion margin (`x < x_face − 0.35·w_face` and `x > x_face + 1.35·w_face`, clamped away from frame borders by ≥5% width).
   - Rationale: Matching the exact scanline rows $y$ locks the rolling-shutter phase $\phi(y)$ of each background strip to its paired facial ROI ($\Delta\phi \approx 0$).
2. **Background Patch Hygiene Gate (Anti-Decoy / Anti-Motion):**
   - Reject any candidate background patch whose pixels fail: (a) non-saturation (`15 < mean(Y) < 235` in 8-bit sRGB, clipped fraction `< 5%`), (b) spatial/temporal stationarity (low frame-to-frame optical flow / absdiff to exclude moving people, curtains, or shoulders), (c) non-skin chroma filter (exclude hands/bystanders), and (d) minimum pixel count (≥ 256 valid pixels per band). If NO valid background patch exists, do not crash; mark `bg_unavailable` and fall back to **spatial rolling-shutter row-profile banding detector** across non-skin background columns.
3. **Rule V1 — Peak Co-Location + Background Tonality Veto (`flicker_bg_peak`):**
   - Compute normalized PSD of background luminance $Y_{\text{bg}}(t)$ and background POS/chrominance projections on the identical 20 s resampled 30 Hz grid (`n=1800` FFT, 1 BPM bins).
   - Veto window if background luminance OR background POS exhibits a narrowband peak within `±3 BPM` (`±0.05 Hz`) of the facial candidate `bpm*` with background local spectral concentration (`bg_local_power[bpm*-3 : bpm*+4] ≥ θ_bg_pow`, initial draft `0.15`) AND background peak SNR above floor (`≥ θ_bg_snr`, initial draft `6 dB`).
4. **Rule V2 — Phase-Invariant Magnitude-Squared Coherence Veto (`flicker_bg_msc`):**
   - Compute Welch/multi-subwindow magnitude-squared coherence $\gamma^2_{\text{face,bg}}(f)$ between row-aligned facial luminance/POS and background luminance/POS at `f* = bpm* / 60` (and its `2×` harmonic `2 f*`).
   - Veto if $\max_{f \in [f^*-0.05, f^*+0.05]} \gamma^2_{\text{face,bg}}(f) \ge \theta_{\text{msc}}$ (initial draft `0.55` across `K ≥ 4` overlapping subwindows, where null 99% critical value for independent noise with `K=5` is $1 - 0.01^{1/(K-1)} \approx 0.68$, or with `K=6` is `0.60` — exact Welch degrees-of-freedom threshold to be finalized in Phase 2).
   - Note: MSC is **invariant to rolling-shutter phase shift $\Delta\phi$**, so it remains valid even if vertical alignment is imperfect!
5. **Rule V3 — Rolling-Shutter Spatial-Banding Wave Detector (`flicker_rs_banding`):**
   - Compute per-row horizontal mean luminance profile across non-face background columns $L_{\text{bg}}(y, t)$, subtract temporal mean $\bar{L}_{\text{bg}}(y)$, and compute 2D spatiotemporal FFT $(f_y, f_t)$ (or vertical spatial PSD per frame + temporal phase-drift speed).
   - Veto if a coherent traveling vertical sinusoid ($f_y \ge 0.5\text{ cycles/frame}$, temporal frequency $f_t \in [0.70, 3.00]\text{ Hz}$ within `±3 BPM` of `bpm*`) exceeds the spatiotemporal banding threshold.
6. **Rule V4 — Timestamp-Aware VFR Danger-Zone Advisory (`vfr_flicker_risk`):**
   - Measure actual frame-interval statistics from capture timestamps (`median(Δt)`, `IQR(Δt)`, instantaneous `f_s(t)`) BEFORE resampling to 30 Hz.
   - If measured `f_s` falls inside a preregistered danger band for `50/100/200/300 Hz` or `60/120/240 Hz` AND background energy at the predicted $f_{\text{alias}}(f_L, f_s)$ is elevated, tighten Rules V1/V2 thresholds (lower $\theta_{\text{msc}}$ and $\theta_{\text{bg\_pow}}$) to fail closed even for subtle dual-illuminant flicker leakage.

---

## 5. Preregistered Search & Verification Protocol

1. **English literature targets:** IEEE Xplore (TBME, TBIOM, Access, CVPR/ICCV workshops), Optica (*Optics Express*, *Biomedical Optics Express*), *Physiological Measurement*, IEEE 1789-2015 (LED PWM modulation / flicker standard), CIE TN 006 / IEC TR 61547-1 (flicker metrics), smartphone/camera rolling-shutter anti-banding & flicker detection papers, and seminal background-referenced rPPG papers (e.g., Li et al. CVPR 2014 illumination rectification, Wang et al. IEEE TBME 2017 POS / 2016 lighting-variation studies, Nowara/McDuff/Poh/Verkruysse/Gudi/etc.).
2. **Chinese literature targets:** Peer-reviewed Chinese journals and theses/articles (*光学学报* Acta Optica Sinica, *中国生物医学工程学报* Chinese Journal of Biomedical Engineering, *激光与光电子学进展*, *红外与激光工程*, *仪器仪表学报*, *生物医学工程学杂志*, *电子与信息学报*, *计算机学报* / *自动化学报*) covering `远程光电容积描记` / `rPPG` + `频闪` / `光照变化` / `背景` / `卷帘快门` / `LED PWM` / `工频 50Hz` / `抗闪烁` / `自适应滤波`.
3. **Verification standard:** Every cited paper, standard, equation, or empirical metric in the final brief must come from a live-verified primary or indexed scholarly source checked during Phase 2, with direct clickable URL/DOI and explicit verification notes separating confirmed claims from unverified details.

---

*(Phase 2 live bilingual literature audit, hypothesis verdicts, analytical verification, and finalized background-patch veto specification to follow after committing and pushing this preregistration.)*
