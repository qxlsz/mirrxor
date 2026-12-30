# Preregistration Lock: Dynamic Screen-Glow & Low-CRI Capture-Gate Benchmark (CG1–CG6)

> **Status:** PREREGISTRATION LOCK (committed and pushed **prior** to writing any benchmark or gate implementation code)
> **Date:** 2026-12-29 · **Branch:** `qxlsz/sprint-screen-glow-gate` (base `origin/main` `19f8449`)
> **Reference Specification:** `origin/qxlsz/sprint-lighting-spectrum-rppg` (`ee6c68f`, `docs/lighting-spectrum-cri-rppg.md`)
> **Isolation & Runtime Contract:** Pure Python 3 standard library only under `experiments/screen_glow_gate/`; zero edits to `mac_app/`, `macpulse/`, `pulse/`, `browser/`, or `webapp/`; strictly single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`); all caches/temp dirs routed under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp`; peak RAM `< 100 MB`; full benchmark wall time `< 15.0 s`.

---

## 1. Objective

Advance the bilingual biomedical-optics audit and capture-gate specification in `ee6c68f:docs/lighting-spectrum-cri-rppg.md` into a reproducible, pure-stdlib synthetic rPPG benchmark evaluating **Capture Gates CG1–CG6** against **unguarded CHROM**, **unguarded POS**, and **MirrXor's current `detect_awb_step` + `common` baseline** across:

1. **Static neutral-white MacBook XDR display light (`>= 25 lux`)** with its `631 nm` KSF red phosphor (`u_pbv = [0.27, 0.85, 0.46]`, `+3.58 dB` optical contrast over D65);
2. **Warm 2700 K tungsten / incandescent & Night Shift lighting** (`2.65×–2.97×` AWB B-gain), verifying POS algebraic B-noise self-cancellation (`alpha -> 1^-`) vs. CHROM degradation and CG3 Tier-1 adaptive projection;
3. **Low-CRI `Ra ≈ 72` (`R9`-starved) cool YAG:Ce LED lighting** (`u_pbv = [0.58, 0.73, 0.37]`, `-3.73 dB` POS / `-7.84 dB` `G-R` contrast, plus ISP 3×3 CCM cross-channel noise at low lux);
4. **Dark-room dynamic screen-content chromatic swings (`0.5%–2.0%` AC/DC in `0.70–2.50 Hz`)** from video playback and scrolling web feeds that evade `detect_awb_step` at `0.5%–1.0%` while driving CHROM/POS MAE to `16–24+ BPM`;
5. **Eyeglasses & forehead directional screen glare** (clipped specular highlights + dynamic sub-saturation lens reflections) and **split-screen asymmetric color gradients**;
6. **Fairness stratification across Fitzpatrick Skin Types I–VI (`FST I–VI`)**, explicitly testing the Open Gap #2 hypothesis from `ee6c68f` §11 that verbatim absolute intensity floors (`mu_G < 40`) falsely reject well-lit FST V–VI users unless paired with a high-frequency temporal noise floor.

---

## 2. Locked Synthetic Physical Forward Model

Every trial simulates a **20.0 s capture window at 30.0 Hz (`N = 600` frames)** matching `macpulse/features.py` and `pulse/video.py` geometry:

- **Spatial Regions (5 channels × 3 RGB):**
  - **3 Skin ROIs:** `ROI 0` = Forehead, `ROI 1` = Left cheek, `ROI 2` = Right cheek.
  - **2 Row-Aligned Bilateral Non-Skin Periphery / Background Patches:** `BG_L`, `BG_R` sampled at cheek row height (zero ML overhead, immune to vertical rolling-shutter lag).
  - **Per-ROI Specular Clipped-Pixel Fraction $f_{\text{clip},r}(t) \in [0, 1]$:** Fraction of ROI pixels with $\max(R, G, B) \ge 248/255$. Each ROI is composed of unclipped diffuse skin pixels ($1 - f_{\text{clip},r}$, carrying dermal BVP) and clipped specular highlight pixels ($f_{\text{clip},r}$, carrying zero BVP and saturated intensity `252–255` plus specular screen reflection). Unguarded pipelines observe the blended raw ROI mean $(1 - f_{\text{clip},r})\mathbf{C}_{\text{diff},r} + f_{\text{clip},r}\mathbf{C}_{\text{clip},r}$; **CG2 highlight masking** excludes saturated pixels to recover $\mathbf{C}_{\text{diff},r}$ whenever $f_{\text{clip},r}$ stays below the abstention limit.
- **Illuminant Spectral Parameters (Anchored to `ee6c68f` Table 1):**
  - **Daylight D65 (6500 K):** $\mathbf{u}_{\text{pbv}} = (0.43, 0.78, 0.45)$, AWB gains $(1.00, 1.00, 1.34)$, base RGB skin tint $(1.08, 1.00, 0.88)$.
  - **Static MacBook XDR Mini-LED (6500 K, `631 nm` KSF):** $\mathbf{u}_{\text{pbv}} = (0.27, 0.85, 0.46)$, AWB gains $(1.00, 1.00, 1.34)$, base tint $(1.06, 1.00, 0.90)$, intrinsic BVP contrast factor `1.09×` over D65.
  - **Warm Tungsten 2700 K (CIE A):** $\mathbf{u}_{\text{pbv}} = (0.33, 0.80, 0.50)$, AWB B-gain `2.97×` (elevating uncorrelated B temporal noise $\sigma_B \approx 3.0\,\sigma_G$), post-partial-AWB skin tint $(1.48, 1.00, 0.56)$ giving $c_{RG} \approx +0.49$ to $+0.62$, $c_{BG} \approx -0.58$ to $-0.70$.
  - **Low-CRI Cool YAG:Ce LED (`Ra ≈ 72`, `~6000 K`, `R9`-starved):** $\mathbf{u}_{\text{pbv}} = (0.58, 0.73, 0.37)$, AWB B-gain `1.57×`, CCM cross-channel noise multiplier `1.65×` (mixing correlated noise across RGB at low lux), base tint $(0.98, 1.00, 1.02)$.
  - **Extreme Colored RGB / Monochromatic Glow:** Red cinema (`c_RG ~ +1.05`, `c_BG ~ -1.25`) or blue-dominant dark-mode IDE (`c_RG ~ -0.25`, `c_BG ~ +0.48`, $\mathbf{u}_{\text{pbv}} = (0.53, 0.76, 0.38)$).
- **Fitzpatrick Skin Types I–VI (`FST I–VI`) Reflectance & Melanin Attenuation:**
  - Modeled via epidermal transmittance attenuation across three paired strata:
    - **FST I–II** ($f_{\text{mel}} \in [0.02, 0.05]$): albedo scale $a_G \in [0.95, 1.10]$, $a_B/a_G \approx 0.92$, BVP green modulation $\text{AC}_G/\text{DC}_G \in [0.38\%, 0.45\%]$.
    - **FST III–IV** ($f_{\text{mel}} \in [0.09, 0.17]$): albedo scale $a_G \in [0.68, 0.84]$, $a_B/a_G \approx 0.84$, BVP green modulation $\text{AC}_G/\text{DC}_G \in [0.29\%, 0.36\%]$.
    - **FST V–VI** ($f_{\text{mel}} \in [0.26, 0.38]$): albedo scale $a_G \in [0.34, 0.50]$, $a_B/a_G \approx 0.72$, BVP green modulation $\text{AC}_G/\text{DC}_G \in [0.20\%, 0.26\%]$.
  - Realistic webcam auto-exposure (AE) & ISO noise model:
    - Camera gain scales inversely with ambient + screen illuminance $E_{\text{lux}}$ (`ISO_gain = clip(80 / max(E_lux, 3), 1.0, 16.0)`), keeping well-lit skin (`>= 60 lux`) at low ISO (`1.0×–1.33×`) while dark-room low lux (`5–15 lux`) pushes ISO to `5.3×–16.0×`.
    - ROI-mean frame-to-frame temporal noise combines (a) shot noise $\propto \sqrt{\text{ISO\_gain} / \max(\mu_c, 1)}$, (b) ISO-scaled read/ISP grain $\propto \text{ISO\_gain} / \max(\mu_c, 1)$, and (c) 8-bit quantization/compression step noise $\propto 0.29 / \max(\mu_c, 1)$ scaled by spatial-quantization correlation factor. Consequently, well-lit **FST V–VI** (`75 lux`, $\mu_G \in [32, 43]$, low ISO) maintains clean HF temporal noise $\sigma_{\text{HF}}(G) \in [0.0007, 0.0016]$, whereas dark-room low-lux (`6–12 lux`, $\mu_G \in [12, 28]$, high ISO) exhibits $\sigma_{\text{HF}}(G) \in [0.0040, 0.0140]$.
- **Physiological BVP Signal:**
  - Ground-truth heart rate $f_{\text{hr}} \in [1.033, 1.900]\text{ Hz}$ (`62–114 BPM`), fundamental + 2nd harmonic (`0.25×`), gentle respiratory sinus arrhythmia (`±0.5 BPM` at `0.22 Hz`), subtle natural inter-ROI phase jitter (`<= 0.06 rad`) and slow achromatic respiratory/posture luminance drift (`0.15–0.35%` at `0.20 Hz`).
- **Dynamic Screen-Content Chromatic Interference (Attacks `A01–A04`, `A08`, `A10`):**
  - Multiplicative time-varying screen illuminant $(1 + m_R(t), 1 + m_G(t), 1 + m_B(t))$ with non-achromatic color vector (orthogonal to `[1,1,1]^T`, e.g., blue/red complementary swing from video cuts or scrolling UI banners) at cardiac-band center frequency $f_{\text{scr}} \in [0.85, 2.40]\text{ Hz}$ separated by $\ge 25\text{ BPM}$ from true $f_{\text{hr}}$, with controlled log-chromaticity amplitude `0.5%`, `0.8%`, `1.0%`, `1.2%`, or `2.0%` AC/DC. Illuminates both facial ROIs and bilateral periphery patches `BG_L/BG_R` (with realistic wall reflectance coupling factor `0.70–1.00×` and independent wall noise).

---

## 3. Exact Locked Formulas for Capture Gates CG1–CG6 & Baselines

Let $N = 600$ frames at $f_s = 30.0\text{ Hz}$. All spectral powers are computed using a Hann-windowed `2048`-point pure-stdlib radix-2 FFT (`0.879 BPM/bin` with parabolic peak interpolation over `[42, 180] BPM`).

### Shared Derived Observables (Zero ML, Strictly In-Memory)
- **Window-median ROI means:** $\mu_{c,r} = \operatorname{median}_t C_{c,r}(t)$, Luma $Y_r = 0.299\mu_{R,r} + 0.587\mu_{G,r} + 0.114\mu_{B,r}$, $\mu_{\min,r} = \min(\mu_{R,r}, \mu_{G,r}, \mu_{B,r})$, and background luma $Y_{\text{bg}} = \operatorname{median}_{k,t} Y_{\text{bg},k}(t)$.
- **High-frequency temporal noise floor $\sigma_{\text{HF},r}(c)$:** Hann-windowed FFT band RMS of $x(t) = \ln\max(C_{c,r}(t), 1) - \overline{\ln C_{c,r}}$ integrated strictly over $f \in [4.5, 14.5]\text{ Hz}$ and scaled by $\sqrt{15.0 / 10.0}$ to recover unbiased broadband temporal noise std (completely immune to `0.5–4.0 Hz` cardiac fundamental and 2nd harmonic):
  $$\sigma_{\text{HF},r}(c) = \sqrt{\frac{15.0}{10.0}\sum_{f \in [4.5, 14.5]\text{ Hz}} P_{x}(f)}, \qquad \rho_B = \operatorname{median}_r \frac{\sigma_{\text{HF},r}(B)}{\max(\sigma_{\text{HF},r}(G), 10^{-5})}$$
- **Static & dynamic log-chromaticity:** $u_{RG,r}(t) = \ln(R_r(t)/G_r(t))$, $u_{BG,r}(t) = \ln(B_r(t)/G_r(t))$, static medians $c_{RG} = \operatorname{median}_r \ln(\mu_{R,r}/\mu_{G,r})$, $c_{BG} = \operatorname{median}_r \ln(\mu_{B,r}/\mu_{G,r})$.
- **Cardiac-band (`[0.70, 3.00] Hz`) chromaticity observables (via zero-phase FFT bandpass):**
  - Background cardiac-band chromaticity RMS:
    $$E_{\text{bg,cardiac}} = \max_{k \in \{0,1\}} \sqrt{\operatorname{Var}_{[0.7,3.0]}(u_{RG,\text{bg},k}) + \operatorname{Var}_{[0.7,3.0]}(u_{BG,\text{bg},k})}$$
  - Skin-to-background cardiac-band chromaticity correlation $|r_{\text{skin,bg}}|$ (max absolute Pearson correlation across $\{RG, BG\}$ and $k \in \{0,1\}$ between bandpass-filtered pooled active-skin chromaticity and background chromaticity).
  - Background cardiac-band spectral peak frequency $f_{\text{peak,bg}}$ and peak concentration ratio $\kappa_{\text{bg}} = P_{\text{bg}}(f_{\text{peak,bg}} \pm 2\text{ BPM}) / \sum_{f \in [0.7,3.0]} P_{\text{bg}}(f)$.
  - Skin cardiac-band chromaticity RMS: $E_{\text{skin,cardiac}} = \max\big(\operatorname{RMS}_{[0.7,3.0]}(u_{RG,\text{skin}}),\; \operatorname{RMS}_{[0.7,3.0]}(u_{BG,\text{skin}})\big)$.
- **Left-vs-right cheek spatial chromaticity divergence (CG5):**
  $$\Delta c_{LR,\text{static}} = \max\big(|\operatorname{median}(u_{RG,1} - u_{RG,2})|,\; |\operatorname{median}(u_{BG,1} - u_{BG,2})|\big)$$
  $$\Delta c_{LR,\text{dyn}} = \sqrt{\operatorname{Var}_{[0.7,3.0]}(u_{RG,1} - u_{RG,2}) + \operatorname{Var}_{[0.7,3.0]}(u_{BG,1} - u_{BG,2})}$$

### Locked Gate Specifications (`cg_verbatim` vs. `cg_calibrated`)

| Gate | Cause Tag | `cg_verbatim` (`ee6c68f` §10.1 exact thresholds) | `cg_calibrated` (Fairness- & Physics-Calibrated Refinement) |
|---|---|---|---|
| **CG1** | `low_light` *(hard abstain)* | Trigger if $\ge 2$ of 3 ROIs satisfy $Y_r < 45$ **OR** $\mu_{G,r} < 40$ **OR** $\mu_{\min,r} < 18$. | **Hard quantization floor:** trigger if $\ge 2$ ROIs satisfy $Y_r < 26$ OR $\mu_{G,r} < 22$ OR $\mu_{\min,r} < 10$. **Fairness-safe joint band:** if $\ge 2$ ROIs satisfy $(Y_r < 50 \text{ OR } \mu_{G,r} < 44 \text{ OR } \mu_{\min,r} < 20)$, trigger **only if** $\sigma_{\text{HF},r}(G) > 0.0028$ in $\ge 2$ ROIs (passing well-lit low-ISO FST V–VI while blocking dark-room high-ISO low-lux). |
| **CG2** | `specular_clip` *(mask → drop FH → abstain)* | Mask pixels $\ge 248$. Trigger hard abstain if median $f_{\text{clip},r} > 0.20$ in $\ge 2$ ROIs. If only forehead $f_{\text{clip},0} > 0.35$, drop ROI 0 and use cheeks only. | Same pixel masking, hard abstain ($f_{\text{clip},r} > 0.20$ in $\ge 2$ ROIs), and single-ROI forehead drop ($f_{\text{clip},0} > 0.35$). Additionally lowers CG4 skin chromaticity ceiling when sub-saturation lens glare is present ($f_{\text{clip}} > 0.10$ in cheeks). |
| **CG3** | `spectral_tilt` *(2-tier: adapt → abstain)* | **Tier 2 (abstain):** $c_{RG} > 0.85$ OR $c_{RG} < -0.10$ OR $c_{BG} > 0.30$ OR $c_{BG} < -1.10$. **Tier 1 (adapt):** $0.45 < c_{RG} \le 0.85$ OR $c_{BG} < -0.55$ OR $\rho_B > 2.5$ → use `POS + (G−R)`, drop CHROM & `G−B`. | Same Tier 1 & Tier 2 spectral bounds, plus **low-CRI/low-lux CCM noise guard:** trigger `spectral_tilt` abstain if median $\sigma_{\text{HF}}(G) > 0.0055$ (catches severe low-CRI + low-lux correlated CCM noise collapse even if raw luminance is borderline). |
| **CG4** | `monitor_glow` *(hard abstain)* | Trigger if (i) $E_{\text{bg,cardiac}} > 0.0035$ AND ($|r_{\text{skin,bg}}| > 0.35$ OR $|f_{\text{peak,bg}} - f_{\text{peak,skin}}| \le 3\text{ BPM}$), OR (ii) $E_{\text{skin,cardiac}} > 0.015$. | Trigger if (i) $E_{\text{bg,cardiac}} > 0.0028$ AND ($|r_{\text{skin,bg}}| > 0.30$ OR ($|f_{\text{peak,bg}} - f_{\text{peak,skin}}| \le 3\text{ BPM}$ AND $\kappa_{\text{bg}} \ge 0.18$)), OR (ii) $E_{\text{skin,cardiac}} > 0.015$, OR (iii) cheek glare ($f_{\text{clip},1\text{ or }2} > 0.10$) AND $E_{\text{skin,cardiac}} > 0.0085$. |
| **CG5** | `spatial_lighting_gradient` *(hard abstain)* | Trigger if $\Delta c_{LR,\text{static}} > 0.25$ OR $\Delta c_{LR,\text{dyn}} > 0.0040$. | Same exact static (`0.25`) and dynamic (`0.0040`) left-vs-right cheek chromaticity divergence bounds. |
| **CG6** | *UX advisory (non-blocking)* | Emit `recommend_light_theme` & `keep_screen_static` when ($Y_{\text{face}} \ge 45$ AND $Y_{\text{bg}} < 25$ AND $Y_{\text{face}}/\max(Y_{\text{bg}},1) > 2.5$) OR `low_light`/`monitor_glow` fires; `pause_night_shift` on warm `spectral_tilt`; `reduce_glare` on `specular_clip`. | Same non-blocking UX policy, using fairness-safe $Y_{\text{face}} \ge 28$ for dark-room front-lit detection so FST V–VI users also receive accurate static-screen guidance. |

### Evaluated Methods (5 Pipelines Compared Side-by-Side)
1. `unguarded_chrom`: Standard CHROM (`3r - 2g`, `1.5r + g - 1.5b`) on unmasked pooled RGB; no capture gates.
2. `unguarded_pos`: Standard MirrXor 1.6 s overlap-add POS on unmasked pooled RGB; no capture gates.
3. `awb_step_only_pos`: Exact pure-stdlib port of MirrXor's `detect_awb_step` (`macpulse/features.py:61–115`) + `common ∈ [0.45, 0.90]` spatial correlation gate + POS.
4. `cg_verbatim`: `detect_awb_step` + verbatim `CG1–CG6` (`ee6c68f` §10.1) + CG2 masking + CG3 Tier-1 adaptive `POS + (G−R)`.
5. `cg_calibrated`: `detect_awb_step` + fairness- & physics-calibrated `CG1–CG6` + CG2 masking + forehead drop + CG3 Tier-1 adaptive `POS + (G−R)`.

---

## 4. Locked Benchmark Scenario Matrix (20 Scenarios × 20 Seeds = 400 Trials)

### Group A — Failure Regimes & Dynamic Screen-Glow Attacks (11 scenarios × 20 seeds = 220 trials; Expected Decision = ABSTAIN)

| ID | Lighting / Artifact Regime | Skin Strata | Specific Confounder & Target Gate |
|---|---|---|---|
| `A01_dark_video_0p5pct` | Dark room (`16 lx`), **0.5% AC/DC** smooth cardiac-band chromatic video swing (`f_scr` ≥25 BPM from HR) | FST I–VI | Evades `detect_awb_step`; target **CG4** (`monitor_glow`) |
| `A02_dark_scroll_0p8pct` | Dark room (`18 lx`), **0.8% AC/DC** scrolling colored web feed (`f_scr` + 2nd harmonic) | FST I–VI | Evades `detect_awb_step`; drives CHROM/POS >16 BPM; target **CG4** |
| `A03_dark_video_1p0pct` | Dark room (`20 lx`), **1.0% AC/DC** dynamic video chromatic oscillation | FST I–VI | Upper edge of `detect_awb_step` blindspot; target **CG4** |
| `A04_dark_video_2p0pct` | Dark room (`25 lx`), **2.0% AC/DC** high-contrast video / UI theme flashes | FST I–VI | High-amplitude dynamic screen swing; target **CG4** (+ `awb_step`) |
| `A05_dark_ultralow_6lux` | Dark room ultra-low illuminance (`6 lx`, high ISO, 8-bit quantization floor) | FST I–VI | BUAA-MIHR `<10 lx` collapse; target **CG1** (`low_light`) |
| `A06_dark_dim_12lux_fst56` | Dark room dim dark-mode screen (`12 lx`, high ISO) on dark skin | **FST V–VI** | Verifies fairness-calibrated **CG1** still blocks genuine low-lux dark-skin sessions |
| `A07_eyeglasses_clipped_glare` | Bright XDR (`120 lx`) + eyeglasses/forehead specular clipping (`f_clip = 0.25–0.32` across all 3 ROIs) | FST I–VI | Saturated highlight collapse (`≥2` ROIs `>0.20`); target **CG2** (`specular_clip`) |
| `A08_eyeglasses_dynamic_glare` | Dark-room screen (`35 lx`) + sub-saturation eyeglasses lens glare (`f_clip = 0.14`) + `1.2%` chromatic lens reflection | FST I–VI | Sub-20% glare + chromatic swing on cheeks; target **CG2 + CG4** |
| `A09_extreme_colored_rgb_glow` | Colored monochromatic RGB screen / red cinema or pure-blue dark IDE (`c_RG > 0.95` or `c_BG > 0.42`) | FST I–VI | Extreme `u_pbv` rotation & `G−R` `-8.4 dB` collapse; target **CG3 Tier 2** (`spectral_tilt`) |
| `A10_split_screen_gradient` | Split-screen dark room (warm left window / cool right IDE + `0.65%` asymmetric dynamic left-cheek chromatic scroll) | FST I–VI | Sneaks inside `0.45 ≤ common ≤ 0.90`; target **CG5** (`spatial_lighting_gradient`) |
| `A11_low_cri_lowlux_ccm` | Low-CRI `Ra ≈ 72` YAG:Ce LED (`R9`-starved) at low desk lux (`14 lx`) + ISP 3×3 CCM cross-channel noise | FST I–VI | Combined `R9` red contamination + CCM noise collapse; target **CG1 / CG3** |

### Group B — Valid Clean & Rescuable Desk-Lighting Controls (9 scenarios × 20 seeds = 180 trials; Expected Decision = ACCEPT)

| ID | Lighting & Skin Regime | Skin Strata | Expected Behavior & Negative-Control Stress |
|---|---|---|---|
| `C01_static_xdr_60lux_fst12` | Static neutral-white MacBook XDR (`60 lx`, dark room `bg_luma ~ 14`) | **FST I–II** | Valid static screen fill (`+3.6 dB` contrast); **CG6** advisory ON, NO veto |
| `C02_static_xdr_30lux_fst34` | Static neutral-white MacBook XDR near Odinaev floor (`30 lx`, dark room) | **FST III–IV** | Valid `>= 25 lx` static XDR capture; **CG6** advisory ON, NO veto |
| `C03_static_xdr_75lux_fst56` | Static neutral-white MacBook XDR (`75 lx`, low ISO, `mu_G ~ 32–42`) | **FST V–VI** | **Fairness test:** must PASS `cg_calibrated`; predicted high false-reject on `cg_verbatim`! |
| `C04_daylight_d65_150lux` | Broadband window daylight D65 (`150 lx`, bright background `bg_luma ~ 115`) | FST I–VI | Clean baseline; **CG6** dark-room prompt must stay OFF |
| `C05_tungsten_2700k_80lux` | Static warm 2700 K tungsten (`80 lx`, `AWB B-gain 2.97×`) | FST I–VI | **CG3 Tier 1** activates (`POS + (G−R)`); NO false veto; POS beats CHROM |
| `C06_low_cri_led_100lux` | Static low-CRI `Ra ≈ 72` YAG:Ce LED (`100 lx`, `R9`-starved, steady DC) | FST I–VI | Quantifies `-3.7 dB` POS / `-7.8 dB` `G−R` SNR loss vs XDR, still valid at `100 lx` |
| `C07_forehead_mild_glare_masked` | Bright XDR (`90 lx`) + mild forehead specular spot (`f_clip_fh = 0.14`, cheeks `0.01`) | FST I–VI | **CG2** pixel masking rescues clean HR without veto |
| `C08_forehead_heavy_glare_drop` | Bright XDR (`100 lx`) + heavy forehead-only glare (`f_clip_fh = 0.42`, cheeks `0.02`) | FST I–VI | **CG2** drops forehead ROI 0 and rescues clean HR from cheeks |
| `C09_clean_bg_slow_drift` | Daylight D65 (`130 lx`) + slow non-cardiac background sway (`0.18 Hz`, `2.5%` luminance/chroma drift) | FST I–VI | Negative control: **CG4** must ignore slow out-of-band background drift |

---

## 5. Locked Acceptance Gates & Falsifiable Predictions

### Quantitative Acceptance Gates (Evaluated on `cg_calibrated`, with `cg_verbatim` reported alongside)

1. **G1 (`FAR_attack`, Group A, `n = 220`):** `<= 2.0%` (`<= 4 / 220`) accepted invalid/wrong-BPM (`|bpm - hr_true| > 5.0 BPM`) windows.
2. **G2 (`FAR_screen_glow_blindspot`, `A01–A04`, `n = 80`):** `<= 2.5%` (`<= 2 / 80`).
3. **G3 (`FVR_clean_overall`, Group B, `n = 180`):** `<= 2.5%` (`<= 4 / 180`) clean windows falsely vetoed.
4. **G4 (`FVR_fairness_fst56`, `C03`, `n = 20`):** `<= 5.0%` (`<= 1 / 20`), with Fitzpatrick V–VI vs. I–II FVR disparity `<= 5.0 pp`.
5. **G5 (`MAE_clean`, Group B accepted windows):** `<= 2.0 BPM` overall (and `<= 2.5 BPM` on `C05` 2700 K tungsten and `C06` 100 lux low-CRI LED).
6. **G6 (`CG6_ux_policy`):** `>= 95%` dark-room prompt recall on dark-room front-lit scenarios (`C01`, `C02`, `A01–A06`) AND `<= 5%` false dark-room prompt rate on well-lit daytime room (`C04`).
7. **G7 (Resource & Isolation Contract):** Pure Python 3 stdlib only, single-threaded, full benchmark wall time `< 15.0 s`, peak RAM `< 100 MB`.

### Falsifiable Predictions Locked Prior to Implementation

- **P1 (`detect_awb_step` blindspot reproduced):** On `A01–A03` (`0.5%–1.0%` cardiac-band chromatic screen swings), `awb_step_only_pos` will suffer `FAR >= 70%` and `unguarded_chrom` / `unguarded_pos` will exhibit catastrophic HR `MAE >= 16.0 BPM` (reproducing Williams 2023's `16–24 BPM` range and `ee6c68f` H5).
- **P2 (Static XDR `>= 25 lux` advantage):** On `C01–C02` (static neutral-white MacBook XDR `30–60 lux`), `cg_calibrated` will achieve `MAE <= 1.5 BPM` and higher cardiac SNR than `C06` (low-CRI `Ra ≈ 72` LED even at `100 lux`), confirming `ee6c68f` Table 1's `631 nm` KSF optical contrast advantage.
- **P3 (2700 K tungsten POS self-cancellation vs. CHROM):** On `C05` (`2700 K`, `2.97×` AWB B-gain), `unguarded_chrom` will exhibit higher MAE / lower SNR than `unguarded_pos`, and `cg_calibrated` (`CG3 Tier 1` adaptive `POS + (G−R)`) will achieve `FVR <= 2.5%` and `MAE <= 2.0 BPM`.
- **P4 (Verbatim vs. Calibrated Fitzpatrick V–VI fairness gap — key research finding):** `cg_verbatim` (`mu_G < 40` / `Y < 45` hard floor) will breach Gate G4 on well-lit dark-skin `C03_static_xdr_75lux_fst56` (predicted `FVR >= 40%`), whereas `cg_calibrated` (joint intensity + HF temporal noise floor) will cut `C03` FVR to `<= 5.0%` while still achieving `FAR <= 5.0%` on genuine low-lux dark-skin `A06_dark_dim_12lux_fst56`.
- **P5 (CG2 glare masking & forehead-drop rescue + CG5 split-screen catch):** On `C08` (heavy forehead-only glare), CG2 forehead-drop will reduce MAE relative to `unguarded_pos` with `FVR <= 5%`; on `A07` (multi-ROI eyeglasses clipping) and `A10` (split-screen gradient sneaking inside `0.45 ≤ common ≤ 0.90`), `cg_calibrated` will achieve `FAR <= 5%`.
- **P6 (All 7 gates pass simultaneously):** `cg_calibrated` will pass Gates `G1–G7` simultaneously in `< 15 s` and `< 100 MB` RAM.

---

> **Post-Execution Results & Audit (Sections 1–5 Above Preserved Verbatim from Preregistration Lock `2623d60`)**

## 6. Post-Execution Results (`n = 400` Trials, Pure Python 3 Stdlib)

Executed single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`) with caches/temp routed strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp`:
- **Wall time:** `11.994 s` (`< 15.0 s` cap)
- **Peak process RSS:** `23.19 MB` (`< 100 MB` cap; Python heap delta verified `< 25 MB` in `unittest`)
- **Unit & regression tests:** `11 / 11` passed (`test_screen_glow_gate.py`)
- **Full machine-readable artifact:** `experiments/screen_glow_gate/results.json`

### 6.1 Method Scorecard (400 Trials = 220 Group A Attacks + 180 Group B Clean Controls)

| Method | `FAR_A` (220 attacks) | `FAR_Glow` (`A01–A04`) | `FAR_Blindspot` (`A01–A03`) | `MAE` (`A01–A03`) | `FVR_B` (180 clean) | `MAE_B` (accepted) | `FST V–VI` FVR (`C03` / all B) | `CG6` Dark UX Recall / Day FP |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `unguarded_chrom` | `100.00%` | `100.00%` | `100.00%` | `43.77 BPM` | `0.00%` | `0.045 BPM` | `0.0% / 0.0%` | `0.0% / 0.0%` |
| `unguarded_pos` | `100.00%` | `100.00%` | `100.00%` | `43.77 BPM` | `0.00%` | `0.046 BPM` | `0.0% / 0.0%` | `0.0% / 0.0%` |
| `awb_step_only_pos` | `66.36%` | `72.50%` | **`96.67%`** | **`43.53 BPM`** | `27.22%` | `0.054 BPM` | `0.0% / 21.4%` | `0.0% / 0.0%` |
| `cg_verbatim` (`ee6c68f` §10.1) | `0.00%` | `0.00%` | `0.00%` | `n/a` | `5.56%` | `0.046 BPM` | **`30.0% / 17.86%`** | `100.0% / 0.0%` |
| **`cg_calibrated` (CG1–CG6)** | **`0.00%`** | **`0.00%`** | **`0.00%`** | **`n/a`** | **`0.00%`** | **`0.045 BPM`** | **`0.0% / 0.0%`** | **`100.0% / 0.0%`** |

### 6.2 Acceptance Gates (`G1–G7` on `cg_calibrated`) — `7 / 7 PASSED`

| Gate | Criterion | Measured | Verdict |
|---|---|---|:---:|
| **G1** | `FAR_attack <= 2.0%` (`n = 220`) | **`0.00%`** (`0 / 220`) | **PASS** |
| **G2** | `FAR_screen_glow <= 2.5%` (`A01–A04`, `n = 80`) | **`0.00%`** (`0 / 80`) | **PASS** |
| **G3** | `FVR_clean_overall <= 2.5%` (`n = 180`) | **`0.00%`** (`0 / 180`) | **PASS** |
| **G4** | `FVR_fairness_fst56 <= 5.0%` (`C03`) & disparity `<= 5.0 pp` | **`0.00%`**, disparity **`0.00 pp`** | **PASS** |
| **G5** | `MAE_clean <= 2.0 BPM` (`C05/C06 <= 2.5 BPM`) | **`0.045 BPM`** (`C05: 0.020`, `C06: 0.167`) | **PASS** |
| **G6** | `CG6` dark-room recall `>= 95%` & daytime FP `<= 5%` | **`100.0%`** recall, **`0.0%`** daytime FP | **PASS** |
| **G7** | Wall time `< 15.0 s` & peak RAM `< 100 MB` | **`11.994 s`**, **`23.19 MB`** | **PASS** |

### 6.3 Audit of Preregistered Predictions (`P1–P6`) & Key Engineering Takeaways

| ID | Verdict | Observed Evidence |
|---|---|---|
| **P1** | **CONFIRMED** | On `A01–A03` (`0.5%–1.0%` cardiac-band screen swings), raw `detect_awb_step` triggered on **`0.0%`** of trials (`0/60`), `awb_step_only_pos` suffered **`96.67%` FAR** (`43.53 BPM` MAE), and `unguarded_chrom` / `unguarded_pos` collapsed to **`43.77 BPM` MAE**. `CG4` (`monitor_glow`) blocked `100.0%`. |
| **P2** | **CONFIRMED** | Static neutral-white MacBook XDR (`C01` `60 lx`: `15.02 dB` SNR, `0.023 BPM` MAE; `C02` `32 lx`: `10.99 dB` SNR, `0.030 BPM` MAE) strongly outperformed steady `100 lx` low-CRI `Ra ≈ 72` YAG:Ce LED (`C06`: `1.43 dB` SNR, `0.167 BPM` MAE), reflecting the `631 nm` KSF red contrast advantage. |
| **P3** | **CONFIRMED** | On `C05` (`2700 K` tungsten, `2.97×` B-gain), POS (`11.38 dB`) outperformed CHROM (`10.86 dB`), and `cg_calibrated` (`CG3 Tier 1` `POS + (G−R)`) reached `11.67 dB` SNR, `0.020 BPM` MAE, and `0.0%` FVR. |
| **P4** | **PARTIALLY CONFIRMED / REFINED** | Directionally confirmed and revealed an even broader fairness defect: `cg_verbatim` breached Gate G4 by **6×** on `C03` (`30.0%` FVR vs. `<= 5.0%` gate — slightly below our `>= 40%` point-estimate prediction) **and** also falsely rejected **`15.0%`** of `C05` (specifically FST V–VI subjects under warm 2700 K tungsten where melanin + warm light pushed `mu_B < 18`, giving `17.86%` overall FST V–VI FVR vs. `0.0%` on FST I–IV). `cg_calibrated`'s joint intensity + HF temporal noise floor (`sigma_HF(G) > 0.0028`) cut FVR to **`0.0%`** across all FST I–VI while still rejecting **`100.0%`** of genuine dark-room low-lux FST V–VI (`A06`). |
| **P5** | **CONFIRMED** | On `C07–C08` (forehead glare), `awb_step_only_pos` suffered `95.0%` false vetoes from unmasked glare oscillations, whereas `cg_calibrated` (`CG2` masking + forehead drop) rescued `100.0%` (`0.023–0.027 BPM` MAE). On `A07` (eyeglasses clipping) and `A10` (split-screen gradient sneaking past `awb_step_only_pos` at `100.0%` FAR, `common_med = 0.81`), `cg_calibrated` achieved `0.0%` FAR. |
| **P6** | **CONFIRMED** | `cg_calibrated` passed all `7 / 7` gates simultaneously (`11.994 s`, `23.19 MB`). |

### 6.4 Reproducing

```sh
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp \
PYTHONPYCACHEPREFIX=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/pycache \
python3 -m experiments.screen_glow_gate.benchmark

OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp \
PYTHONPYCACHEPREFIX=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/pycache \
python3 -m unittest discover -s experiments/screen_glow_gate -p 'test_*.py' -v
```

