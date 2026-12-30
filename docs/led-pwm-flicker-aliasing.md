# LED PWM & 50/60 Hz Ambient Flicker Aliasing in Consumer-Webcam rPPG — Bilingual Biomedical-Optics Audit & Background-Patch Veto Specification

> **Checked:** 2026-12-29 (Pacific time) · **Branch:** `qxlsz/sprint-led-pwm-aliasing` (base `origin/main` `82d05c1`)
> **Research-value-loop audit trail:** Phase 1 preregistration (`RQ1–RQ6`, exact analytical predictions, falsifiable hypotheses `H1–H7`, and draft background-patch veto rules) was committed and pushed at commit `ea5452b` **prior to any literature search**. This finalized brief preserves those predictions, evaluates every hypothesis against live-verified English and Chinese peer-reviewed sources, and delivers an implementation-ready fail-closed background-patch veto specification tailored to MirrXor (`pulse/pulse.py`, `pulse/video.py`).
> **Scope:** Pure bilingual biomedical-optics literature audit + exact analytical aliasing/rolling-shutter math. Zero production code edits.

---

## Executive Summary (核心结论)

1. **Why indoor flicker invades the `0.70–3.00 Hz` (`42–180 BPM`) cardiac band — it is primarily a VFR, PWM-drift, `24 fps`, and higher-harmonic phenomenon, NOT primary `100/120 Hz` at exact `30.00 fps`:**
   - At exact `30.000 fps`, `120/240 Hz` (60 Hz grids: US/CA/TW/KR) alias to **DC (`0.000 Hz`)** and `100/200 Hz` (50 Hz grids: China/EU/India) alias to **`10.000 Hz`** (`600 BPM`), well outside `0.70–3.00 Hz`.
   - At exact NTSC **`29.97003 fps` (`30000/1001`)**, primary `120 Hz` and `240 Hz` fold into the **respiratory band** (`0.120 Hz` = `7.2 BPM`, `0.240 Hz` = `14.4 BPM`), while **higher PWM harmonics** fold directly into the **cardiac band**: `720 Hz` (`3×240` or `6×120`) → **`0.719 Hz` (`43.2 BPM`)**, `900 Hz` (`9×100`) → **`0.899 Hz` (`53.9 BPM`)**, and `1200 Hz` (`5×240` or `12×100`) → **`1.199 Hz` (`71.9 BPM`)**.
   - Under realistic **consumer VFR sag/drift** (only **0.4%–2.5%** off `30 fps` or `25 fps`), primary mains/PWM flicker lands dead-center in resting human heart rate:
     - **60 Hz grid (`120 Hz`):** any VFR in **`[29.250, 29.825]` fps** folds directly into `42–180 BPM` (e.g., `29.70 fps` → **`1.20 Hz` = `72.0 BPM`**).
     - **240 Hz LED/OLED PWM:** any VFR in **`[29.625, 29.913]` fps** folds directly into `42–180 BPM` (e.g., `29.85 fps` → **`1.20 Hz` = `72.0 BPM`**).
     - **50 Hz grid (`100 Hz`, China/EU/India):** low-light AE drop to **`[24.250, 24.825]` or `[25.175, 25.750]` fps** folds directly into `42–180 BPM` (e.g., `24.70 fps` → **`1.20 Hz` = `72.0 BPM`**); at exact **`24.00 fps`**, asymmetric `50 Hz` flicker folds to **`2.000 Hz` (`120.0 BPM`)** while `100 Hz` folds to **`4.000 Hz`** (reinforcing the `2×BPM` harmonic feature `full[2*BPM]` in `pulse/pulse.py`!). Furthermore, `300 Hz` (`6×50 Hz`) folds into `42–180 BPM` at **`[29.700, 29.930]` fps** (`29.88 fps` → `72.0 BPM`).
     - **Free-running LED PWM drivers:** even at **exact `30.000 fps`**, a mere **$\pm 1\%$ RC-oscillator tolerance** on a nominal `120 Hz` or `240 Hz` PWM desk lamp/monitor produces **`1.20 Hz` (`72 BPM`)** or **`2.40 Hz` (`144 BPM`)**.
2. **Resampling and MirrXor's current guards do NOT stop aliased flicker:**
   - Linear resampling onto `GRID = np.arange(600)/30` (`pulse/pulse.py:40`) cannot undo optical aliasing that already occurred at physical shutter instants $t_n$. Once folded to `1.20 Hz`, MirrXor's 7-tap smoother (`resample`) passes **87.8%** and 5-tap smoother (`features`) passes **93.8%**.
   - MirrXor's `waves` matrix (`pulse/pulse.py:76`) explicitly includes raw green `g` (zero luminance rejection), and its inter-ROI `phase >= 0.60` gate (`pulse/pulse.py:119`) still passes rolling-shutter flicker whenever forehead-to-cheek phase lag $|\Delta\phi| \le 83^\circ$ (since $|2 + e^{i\Delta\phi}|^2 / 9 \ge 0.60$) or wraps near $360^\circ$.
3. **Why flicker leaks past POS and CHROM — including a single-lamp red-phosphor mechanism:**
   - Beyond mixed DC+AC lighting (daylight + flickering LED at different color temperatures) and sRGB gamma/pedestal nonlinearity (confirmed by 2025–2026 rPPG studies), modern wide-gamut displays and high-CRI warm-white LEDs use narrow-band **$\text{K}_2\text{SiF}_6:\text{Mn}^{4+}$ (KSF/PFS)** red phosphors with verified room-temperature decay time **$\tau \approx 8.1\text{ ms}$** (Sijbom et al., *Opt. Mater. Express* 2017). At `100 Hz` / `120 Hz`, KSF damps red modulation depth by **$-14.3\text{ dB}$ to $-15.8\text{ dB}$** (`19.3%–16.2%` of blue/green) and introduces a **$-78.9^\circ$ to $-80.7^\circ$ phase lag**, shattering the scalar-illuminant orthogonality assumption of POS/CHROM even under a **single** indoor lamp.
4. **Rolling shutter breaks naive background subtraction — use row-aligned strips + phase-invariant fail-closed veto:**
   - Because CMOS rolling shutter introduces a vertical phase gradient $\Delta\phi = 2\pi f_L T_{\text{ro}} (\Delta y / H)$ (`1–4` full flicker cycles per frame height), vertically offset background subtraction (`Li et al. CVPR 2014`) or ROI/BG channel division (`张家成等 2017`) can **amplify flicker up to $2.0\times$** when $\Delta\phi \approx 180^\circ$.
   - **Recommended MirrXor architecture:** Implement **row-aligned bilateral flanking background strips** paired to the exact vertical scanline bands of MirrXor's forehead (`y ∈ [0.13, 0.30]`) and cheeks (`y ∈ [0.55, 0.72]`), gated by patch hygiene + left-right symmetry (to prevent head-shadow BCG false vetoes), driving a **4-rule fail-closed veto** combining (V1) background spectral co-location, (V2) Welch phase-invariant magnitude-squared coherence ($\theta_{\text{msc}} = 0.62$ nominal / `0.48` in VFR danger zones), (V3) rolling-shutter 2D spatiotemporal banding-wave detection, and (V4) pre-resample timestamp VFR risk tightening.

---

## 1. Exact Analytical Aliasing & Biomedical-Optics Physics

### 1.1 Governing Equations

1. **Temporal Aliasing Fold Formula** for optical modulation frequency $f_L$ sampled at camera frame rate $f_s$:
   $$f_{\text{alias}}(f_L, f_s) = \left|\, f_L - f_s \cdot \operatorname{round}\!\left(\frac{f_L}{f_s}\right) \right| \in \left[0, \frac{f_s}{2}\right], \qquad \text{BPM}_{\text{alias}} = 60 \cdot f_{\text{alias}}.$$
2. **In-Band VFR Danger Intervals** ($f_{\text{alias}} \in [0.70, 3.00]\text{ Hz}$, `42–180 BPM`) around integer harmonic order $k = \operatorname{round}(f_L / f_s)$:
   $$f_s \in \left[\frac{f_L - 3.00}{k},\; \frac{f_L - 0.70}{k}\right] \;\cup\; \left[\frac{f_L + 0.70}{k},\; \frac{f_L + 3.00}{k}\right].$$
3. **Rectangular LED PWM Harmonic Comb** at switching frequency $f_{\text{PWM}}$ and duty cycle $D \in (0, 1)$:
   $$I(t) = I_{\max}\left[D + \sum_{m=1}^{\infty} \frac{2\sin(\pi m D)}{\pi m}\cos(2\pi m f_{\text{PWM}} t)\right].$$
   Each harmonic $m f_{\text{PWM}}$ aliases independently. Low dimming duty cycles ($D \le 0.25$) preserve strong energy through $m = 3\text{–}6$.
4. **Exposure Integration Sinc Transfer Function** for per-row exposure duration $T_{\text{exp}}$:
   $$H_{\text{exp}}(f_L, T_{\text{exp}}) = \operatorname{sinc}(f_L T_{\text{exp}}) = \frac{\sin(\pi f_L T_{\text{exp}})}{\pi f_L T_{\text{exp}}},$$
   which nulls $f_L$ **if and only if** $f_L T_{\text{exp}} \in \mathbb{Z}^+$ (Garg et al., IEEE TIFS 2013; Vatansever et al., IEEE TIFS 2019).
5. **Rolling-Shutter Vertical Phase Gradient & Band Count** for sensor active height $H$, line readout interval $\tau_{\text{line}}$, and total active readout time $T_{\text{ro}} = H \tau_{\text{line}}$:
   $$\phi(y) = 2\pi f_L y \tau_{\text{line}}, \qquad \Delta\phi(\Delta y) = 2\pi f_L T_{\text{ro}} \frac{\Delta y}{H}, \qquad N_{\text{bands}} = f_L T_{\text{ro}}.$$
   The horizontal bands scroll vertically across frames at temporal frequency $f_{\text{alias}}(f_L, f_s)$ (Su et al., IEEE ICIP 2014; Sheinin et al., IEEE ICCP 2018; Vatansever et al., IEEE TIFS 2019).
6. **KSF:Mn⁴⁺ Red-Phosphor First-Order Low-Pass Transfer Function** (lifetime $\tau \approx 8.1\text{ ms}$, Sijbom et al., *Opt. Mater. Express* 2017):
   $$H_{\text{KSF}}(f_L) = \frac{1}{1 + j 2\pi f_L \tau}, \qquad |H_{\text{KSF}}(f_L)| = \frac{1}{\sqrt{1 + (2\pi f_L \tau)^2}}, \qquad \angle H_{\text{KSF}}(f_L) = -\arctan(2\pi f_L \tau).$$

---

### 1.2 Exact Folded Frequencies Across Consumer Frame Rates (50 Hz China/EU/India vs. 60 Hz US/TW/KR)

Asterisk (`*`) marks aliases landing **directly inside MirrXor's `0.70–3.00 Hz` (`42–180 BPM`) cardiac band**:

| Camera FPS ($f_s$) | 50 Hz (50 Hz asym) | 60 Hz (60 Hz asym) | 100 Hz (50 Hz $2\times$) | 120 Hz (60 Hz $2\times$) | 150 Hz (PWM / $3\times$50) | 180 Hz (PWM / $3\times$60) | 200 Hz (PWM / $4\times$50) | 240 Hz (PWM / $4\times$60) | 300 Hz ($6\times$50 / $5\times$60) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **30.000** (exact) | 10.000 Hz | 0.000 Hz | 10.000 Hz | 0.000 Hz | 0.000 Hz | 0.000 Hz | 10.000 Hz | 0.000 Hz | 0.000 Hz |
| **29.970** (`30000/1001`) | 9.940 Hz | 0.060 Hz | 10.090 Hz | 0.120 Hz (7.2 BPM) | 0.150 Hz (9.0 BPM) | 0.180 Hz (10.8 BPM) | 9.790 Hz | 0.240 Hz (14.4 BPM) | 0.300 Hz (18.0 BPM) |
| **29.850** (`-0.5%` VFR) | 9.700 Hz | 0.300 Hz | 10.450 Hz | 0.600 Hz (36.0 BPM) | **0.750 Hz\* (45.0 BPM)** | **0.900 Hz\* (54.0 BPM)** | 8.950 Hz | **1.200 Hz\* (72.0 BPM)** | **1.500 Hz\* (90.0 BPM)** |
| **29.700** (`-1.0%` VFR) | 9.400 Hz | 0.600 Hz | 10.900 Hz | **1.200 Hz\* (72.0 BPM)** | **1.500 Hz\* (90.0 BPM)** | **1.800 Hz\* (108.0 BPM)** | 7.900 Hz | **2.400 Hz\* (144.0 BPM)** | **3.000 Hz\* (180.0 BPM)** |
| **29.500** (`-1.7%` VFR) | 9.000 Hz | **1.000 Hz\* (60.0 BPM)** | 11.500 Hz | **2.000 Hz\* (120.0 BPM)** | **2.500 Hz\* (150.0 BPM)** | **3.000 Hz\* (180.0 BPM)** | 6.500 Hz | 4.000 Hz | 5.000 Hz |
| **29.000** (`-3.3%` VFR) | 8.000 Hz | **2.000 Hz\* (120.0 BPM)** | 13.000 Hz | 4.000 Hz | 5.000 Hz | 6.000 Hz | **3.000 Hz\* (180.0 BPM)** | 8.000 Hz | 10.000 Hz |
| **25.000** (PAL exact) | 0.000 Hz | 10.000 Hz | 0.000 Hz | 5.000 Hz | 0.000 Hz | 5.000 Hz | 0.000 Hz | 10.000 Hz | 0.000 Hz |
| **24.700** (low-light VFR) | 0.600 Hz | 10.600 Hz | **1.200 Hz\* (72.0 BPM)** | 3.500 Hz | **1.800 Hz\* (108.0 BPM)** | 7.100 Hz | **2.400 Hz\* (144.0 BPM)** | 7.000 Hz | 3.600 Hz |
| **24.000** (cinema / AE step) | **2.000 Hz\* (120.0 BPM)** | 12.000 Hz | 4.000 Hz (`2×` harm. leak) | 0.000 Hz | 6.000 Hz | 12.000 Hz | 8.000 Hz | 0.000 Hz | 12.000 Hz |
| **23.976** (`24000/1001`) | **2.048 Hz\* (122.9 BPM)** | 11.928 Hz | 4.096 Hz | 0.120 Hz | 6.144 Hz | 11.808 Hz | 8.192 Hz | 0.240 Hz | 11.712 Hz |
| **15.000** (low-light half) | 5.000 Hz | 0.000 Hz | 5.000 Hz | 0.000 Hz | 0.000 Hz | 0.000 Hz | 5.000 Hz | 0.000 Hz | 0.000 Hz |
| **14.985** (`15000/1001`) | 5.045 Hz | 0.060 Hz | 4.895 Hz | 0.120 Hz | 0.150 Hz | 0.180 Hz | 5.195 Hz | 0.240 Hz | 0.300 Hz |

#### Higher-Harmonic NTSC Exact-`29.97 fps` & Free-Running PWM Oscillator Traps

- **Exact `29.97003 fps` (zero VFR drift) with PWM harmonics:** `720 Hz` ($3\times 240\text{ Hz}$ or $6\times 120\text{ Hz}$) → **`0.719 Hz` (`43.2 BPM`)**; `900 Hz` ($9\times 100\text{ Hz}$) → **`0.899 Hz` (`53.9 BPM`)**; `1200 Hz` ($5\times 240\text{ Hz}$ or $12\times 100\text{ Hz}$) → **`1.199 Hz` (`71.9 BPM`)**. The same harmonics alias identically at `23.97602 fps` (`24000/1001`).
- **Exact `30.000 fps` with free-running RC-oscillator LED PWM ($\pm 0.5\text{–}2.0\%$ tolerance):**
  - `120 Hz ± 1.0%` → **`1.20 Hz` (`72.0 BPM`)**; `120 Hz ± 2.0%` → **`2.40 Hz` (`144.0 BPM`)**.
  - `180 Hz ± 1.0%` → **`1.80 Hz` (`108.0 BPM`)**.
  - `240 Hz ± 0.5%` → **`1.20 Hz` (`72.0 BPM`)**; `240 Hz ± 1.0%` → **`2.40 Hz` (`144.0 BPM`)**.
  - `300 Hz ± 0.5%` → **`1.50 Hz` (`90.0 BPM`)**.

### 1.3 Exact VFR Danger Bands (`f_alias ∈ [0.70, 3.00] Hz`)

| Flicker $f_L$ | Grid / Source | Danger Band near 30 fps | Danger Band near 24–25 fps | Danger Band near 15–20 fps |
|---|---|---|---|---|
| **100 Hz** | China/EU/India 50 Hz ($2\times$) | None near 30 fps (~10 Hz) | `[24.250, 24.825]` & `[25.175, 25.750]` ($k=4$) | `[19.400, 19.860]`, `[20.140, 20.600]` ($k=5$); `[14.386, 14.714]` ($k=7$) |
| **120 Hz** | US/CA/TW/KR 60 Hz ($2\times$) | **`[29.250, 29.825]`** & `[30.175, 30.750]` ($k=4$) | `[23.400, 23.860]` & `[24.140, 24.600]` ($k=5$) | `[19.500, 19.883]`, `[20.117, 20.500]` ($k=6$); `[14.625, 14.912]`, `[15.088, 15.375]` ($k=8$) |
| **150 Hz** | 50 Hz $3\times$ / PWM | **`[29.400, 29.860]`** & `[30.140, 30.600]` ($k=5$) | `[24.500, 24.883]` & `[25.117, 25.500]` ($k=6$) | `[14.700, 14.930]` & `[15.070, 15.300]` ($k=10$) |
| **180 Hz** | 60 Hz $3\times$ / PWM | **`[29.500, 29.883]`** & `[30.117, 30.500]` ($k=6$) | `[25.286, 25.614]` & `[25.814, 26.143]` ($k=7$) | `[19.667, 19.922]`, `[20.078, 20.333]` ($k=9$); `[14.750, 14.942]` ($k=12$) |
| **200 Hz** | 50 Hz $4\times$ / PWM | `[28.143, 28.471]` & `[28.671, 29.000]` ($k=7$) | `[24.625, 24.913]` & `[25.087, 25.375]` ($k=8$) | `[19.700, 19.930]` & `[20.070, 20.300]` ($k=10$) |
| **240 Hz** | 60 Hz $4\times$ / OLED PWM | **`[29.625, 29.913]`** & `[30.087, 30.375]` ($k=8$) | `[23.700, 23.930]` & `[24.070, 24.300]` ($k=10$) | `[19.750, 19.942]` & `[20.058, 20.250]` ($k=12$) |
| **300 Hz** | 50 Hz $6\times$ / 60 Hz $5\times$ | **`[29.700, 29.930]`** & `[30.070, 30.300]` ($k=10$) | `[24.750, 24.942]` & `[25.058, 25.250]` ($k=12$) | `[19.800, 19.953]` & `[20.047, 20.200]` ($k=15$) |

### 1.4 Exposure-Integration Attenuation $|\operatorname{sinc}(f_L T_{\text{exp}})|$ & Anti-Banding Failure Modes

| Exposure $T_{\text{exp}}$ | 50 Hz | 60 Hz | 100 Hz | 120 Hz | 150 Hz | 180 Hz | 200 Hz | 240 Hz | Engineering Implication |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **2.00 ms** (bright mixed daylight) | 0.984 | 0.976 | **0.935** | **0.908** | 0.858 | 0.800 | 0.757 | 0.662 | Almost zero flicker suppression |
| **4.00 ms** (well-lit desk/window) | 0.935 | 0.908 | **0.757** | **0.662** | 0.505 | 0.341 | 0.234 | 0.042 | Strong 100/120 Hz residual |
| **8.333 ms** (`1/120 s`, 60 Hz lock) | 0.738 | 0.637 | **0.191** | 0.000 | 0.180 | 0.212 | 0.165 | 0.000 | Region mismatch leaves 19.1% of 100 Hz; fails on 150/180/200 Hz PWM |
| **10.00 ms** (`1/100 s`, 50 Hz lock) | 0.637 | 0.505 | 0.000 | **0.156** | 0.212 | 0.104 | 0.000 | **0.126** | Region mismatch leaves 15.6% of 120 Hz; fails on 150/180/240 Hz PWM |
| **16.667 ms** (`1/60 s`, 60 Hz lock) | 0.191 | 0.000 | **0.165** | 0.000 | 0.127 | 0.000 | 0.083 | 0.000 | Region mismatch leaves 16.5% of 100 Hz (still $\gg 0.5\%$ BVP!) |
| **20.00 ms** (`1/50 s`, 50 Hz lock) | 0.000 | 0.156 | 0.000 | **0.126** | 0.000 | 0.084 | 0.000 | 0.039 | Region mismatch leaves 12.6% of 120 Hz |
| **33.333 ms** (`1/30 s`, 30 fps max) | 0.165 | 0.000 | **0.083** | 0.000 | 0.000 | 0.000 | 0.041 | 0.000 | 50 Hz grid still leaks 8.3% of 100 Hz at full 30 fps exposure! |

> **Scale check against human BVP:** Facial skin rPPG pulsatile modulation depth is typically **0.1%–0.5% AC/DC**. Even a `10%` flicker lamp attenuated by $|\operatorname{sinc}| = 0.165$ (e.g., 60 Hz camera in a 50 Hz country) still injects **`1.65%` AC/DC** — **3× to 16× stronger than the physiological heartbeat**!

### 1.5 Why Aliased Flicker Leaks Past POS, CHROM, and MirrXor's Current Guards

| Leakage Mechanism | Physical / Quantitative Magnitude | Effect on POS / CHROM & MirrXor `pulse/pulse.py` |
|---|---|---|
| **1. KSF:Mn⁴⁺ red phosphor decay lag** ($\tau \approx 8.1\text{ ms}$, Sijbom et al. 2017) | At `100 Hz`: $|H_R| = 0.193$ (`-14.3 dB`), $\angle H_R = -78.9^\circ$. At `120 Hz`: $|H_R| = 0.162$ (`-15.8 dB`), $\angle H_R = -80.7^\circ$. At `240 Hz`: $|H_R| = 0.082$ (`-21.8 dB`), $\angle H_R = -85.3^\circ$. | **Single-lamp chrominance flicker:** Blue/green follow PWM while red lags & damps, so $I_R/\bar{I}_R \neq I_G/\bar{I}_G \neq I_B/\bar{I}_B$; directly survives POS (`g−b`, `g+b−2r`) and CHROM (`3r−2g`, `1.5r+g−1.5b`). |
| **2. Dual-illuminant spectral mixing** (window daylight/DC screen + AC/PWM warm LED) | Steady DC spectrum $S_{\text{DC}}(\lambda)$ + flickering AC spectrum $S_{\text{AC}}(\lambda)$ yield channel-specific AC/DC ratios $m_R \neq m_G \neq m_B$. | Pure chrominance oscillation orthogonal to $(1,1,1)^T$; passes POS and CHROM unattenuated. |
| **3. sRGB gamma, pedestal & channel clipping** (Electronics 2026; arXiv 2025) | Local log-gain $\frac{d\ln(I_c + b_c)^\gamma}{d\ln I_c} = \gamma\frac{I_c}{I_c + b_c}$ differs across R/G/B (skin has $I_R > I_G > I_B$), and highlight knee/clipping compresses R first. | Linear skin-reflection assumption of POS/CHROM breaks; luminance flicker leaks into chrominance channels. |
| **4. MirrXor raw green & 2nd-harmonic features** (`pulse/pulse.py:76,92`) | `waves` includes uncancelled `g`, `g-r`, `g-b`; 5-tap smoother passes **93.8%** at `1.2 Hz` and **42.6%** at `4.0 Hz`. | Raw green captures 100% of luminance flicker; at `24.00 fps`, `100 Hz` aliases to `4.00 Hz`, boosting `full[2*BPM]` for a false `120 BPM` (`50 Hz` alias) peak. |
| **5. Rolling-shutter phase lag across MirrXor ROIs** (`pulse/video.py:8`) | Forehead (`y=0.215`) vs. cheeks (`y=0.635`, $\Delta y = 0.42 h_{\text{face}}$): for $h_{\text{face}}/H = 0.35$, $T_{\text{ro}} = 10\text{–}30\text{ ms}$, $\Delta\phi = 53^\circ\text{–}381^\circ$. | Because left/right cheeks share identical rows (`0°` lag), inter-ROI coherence `phase = |2 + e^{iΔφ}|^2 / 9` **stays $\ge 0.60$ whenever $|\Delta\phi \bmod 360^\circ| \le 83^\circ$** — so `pulse/pulse.py:119` (`phase < 0.60`) fails to reject rolling-shutter flicker! |
| **6. Naive background subtraction / division failure** | Vertically offset background patch ($\Delta y / H = 0.50$): at $T_{\text{ro}} = 10\text{ ms}$, `100 Hz` gives $\Delta\phi = 180^\circ$; residual error $|1 - e^{i\Delta\phi}| = \mathbf{2.00\times}$. | Scalar time-domain subtraction (`face − α·bg`) or ratio (`face / bg`) **doubles** the flicker instead of cancelling it. |

---

## 2. Live-Verified Bilingual Literature Audit

### 2.1 English Peer-Reviewed Literature (IEEE, Optica, CVPR, Physiological Measurement, Standards)

| Source (Verified Primary / Indexed) | Domain & Lighting / Camera Mechanism | Key Quantitative / Methodological Findings & Relevance to MirrXor |
|---|---|---|
| **Verkruysse et al. (2008)**, *Optics Express* 16(26): 21434–21445 · [DOI 10.1364/OE.16.021434](https://doi.org/10.1364/OE.16.021434) | Ambient-light rPPG foundation | Established passive ambient-light RGB photoplethysmography and green-channel pulsatility dominance, noting sensitivity to ambient light fluctuations. |
| **de Haan & Jeanne (2013)**, *IEEE TBME* 60(10): 2878–2886 · [DOI 10.1109/TBME.2013.2266196](https://doi.org/10.1109/TBME.2013.2266196) | CHROM chrominance rPPG | Eliminates specular and achromatic intensity variations under a **single linear illuminant**; breaks under non-scalar/mixed chromaticity modulation or nonlinear gamma. |
| **Garg, Varna, Hajj-Ahmad & Wu (2013)**, *IEEE TIFS* 8(9): 1417–1432 · [DOI 10.1109/TIFS.2013.2272217](https://doi.org/10.1109/TIFS.2013.2272217) | Optical ENF & 100/120 Hz video aliasing | Landmark optical sensing model proving consumer cameras at `29.97/30 fps` capture `100/120 Hz` fluorescent/incandescent/LED mains ripple via temporal aliasing and exposure-sinc transfer function. |
| **Su, Hajj-Ahmad, Garg & Wu (2014)**, *IEEE ICIP 2014*, pp. 5367–5371 · [DOI 10.1109/ICIP.2014.7026086](https://doi.org/10.1109/ICIP.2014.7026086) | Rolling-shutter row sampling of `100/120 Hz` flicker | Demonstrates row-by-row rolling-shutter readout acts as an intra-frame high-rate sampler (`H / T_ro`), turning `100/120 Hz` flicker into measurable vertical row-mean sinusoids even at `29.97/30 fps`. Directly underpins MirrXor veto **Rule V3**. |
| **Tarassenko et al. (2014)**, *Physiological Measurement* 35(5): 807–831 · [DOI 10.1088/0967-3334/35/5/807](https://doi.org/10.1088/0967-3334/35/5/807) | Clinical `50 Hz` UK fluorescent aliasing in rPPG | Explicitly documents `50 Hz` mains fluorescent lighting aliasing directly into the cardiac/respiratory bands during clinical video monitoring, introducing autoregressive (AR) pole cancellation to notch aliased flicker poles. |
| **Li, Chen, Zhao & Pietikäinen (2014)**, *IEEE CVPR 2014* · [DOI 10.1109/CVPR.2014.543](https://doi.org/10.1109/CVPR.2014.543) | Background-ROI NLMS illumination rectification | Seminal background-referenced rPPG: models facial ROI and static background as Lambertian surfaces sharing the light source and subtracts background illumination changes via NLMS adaptive filtering. *Limit:* assumes global-shutter phase alignment (`Δφ = 0`). |
| **IEEE Std 1789-2015** (+ **CIE TN 006:2016** / **IEC TR 61547-1:2020**) | LED PWM & mains ripple health/flicker standards | Quantifies real-world indoor LED flicker: `100 Hz` low-risk ceiling is `< 8.0%` modulation (NOEL `< 3.33%`), `120 Hz` `< 9.6%` (`< 4.0%`), `240 Hz` `< 19.2%` (`< 8.0%`), with high-frequency exemption above `1250 Hz` (low-risk) / `3125 Hz` (NOEL). Thus "IEEE-compliant" indoor LEDs can still emit **3%–19% flicker — 10×–40× larger than human rPPG BVP!** |
| **Wang, den Brinker, Stuijk & de Haan (2017)**, *IEEE TBME* 64(7): 1479–1491 · [DOI 10.1109/TBME.2016.2609282](https://doi.org/10.1109/TBME.2016.2609282) | POS skin-reflection model | Derives POS (`g−b`, `g+b−2r`) from dichromatic reflection under a single white illuminant; analyzes light-source spectral effects (fluorescent vs. incandescent/LED) on channel pulsatility. |
| **Wang et al. (2017)**, *Biomedical Optics Express* 8(3): 1965–1980 · [DOI 10.1364/BOE.8.001965](https://doi.org/10.1364/BOE.8.001965) & *IEEE FG 2017* · [DOI 10.1109/FG.2017.18](https://doi.org/10.1109/FG.2017.18) | Amplitude-Selective (ASF) & Color-Distortion Filtering (CDF) | Evaluates rPPG under fluorescent and colored LED sources; demonstrates frequency-domain amplitude/color-direction filtering to suppress large non-pulsatile illumination variations before pulse extraction. |
| **Sheinin, Schechner & Kutulakos (2017, 2018)**, *IEEE CVPR 2017* · [DOI 10.1109/CVPR.2017.254](https://doi.org/10.1109/CVPR.2017.254) & *IEEE ICCP 2018* · [DOI 10.1109/ICCPHOT.2018.8368472](https://doi.org/10.1109/ICCPHOT.2018.8368472) | Rolling-shutter imaging of electric-grid bulbs | Proves AC-powered bulbs (LED, fluorescent, incandescent) exhibit distinct temporal modulation waveforms & phases across bulb types (`DELIGHT` database) and models exact rolling-shutter row-sampling of electric-grid flicker. |
| **Sijbom et al. (2017)**, *Optical Materials Express* 7(9): 3332–3359 · [DOI 10.1364/OME.7.003332](https://doi.org/10.1364/OME.7.003332) | KSF:Mn⁴⁺ red phosphor decay dynamics | Reviews room-temperature photoluminescence decay lifetime of $\text{K}_2\text{SiF}_6:\text{Mn}^{4+}$ at **$\tau \approx 7.8\text{–}8.2\text{ ms}$ ($\sim 8.1\text{ ms}$)**, establishing why high-CRI white LEDs and wide-gamut displays exhibit strong red-channel low-pass damping and chromaticity wobble under `100–240 Hz` modulation. |
| **Vatansever, Dirik & Memon (2019)**, *IEEE TIFS* 14(9): 2262–2275 · [DOI 10.1109/TIFS.2019.2895540](https://doi.org/10.1109/TIFS.2019.2895540) | Exact rolling-shutter + idle-time aliasing math | Derives the full analytical spectrum of rolling-shutter video under `100/120 Hz` lighting as a function of readout time $T_{\text{ro}}$, vertical blanking/idle period, exposure $T_{\text{exp}}$, and frame rate $f_s$. |
| **Mironenko et al. (2020)**, *IEEE/CVF CVPRW 2020* · [DOI 10.48550/arXiv.2004.12695](https://doi.org/10.48550/arXiv.2004.12695) | Rolling-shutter phase shift & irregular FPS in rPPG | Shows rolling-shutter progressive scanning creates inter-ROI vertical phase shifts comparable to physiological pulse transit times. *Nuance on VFR:* found negligible spectral distortion of the *true BVP* from mild frame-rate irregularity alone — confirming our distinction that VFR is catastrophic specifically when **coupled with high-frequency `100–240 Hz` optical flicker** (H1/H2). |
| **Gudi, Bittner & van Gemert (2020)**, *Applied Sciences* 10(23): 8630 · [DOI 10.3390/app10238630](https://doi.org/10.3390/app10238630) | Consumer webcam VFR & dropped frames in rPPG | Documents real consumer webcam variable frame rates and frame drops degrading pulse/HRV estimation, motivating capture-timestamp inspection prior to resampling. |
| **Xi et al. (2020)**, *IEEE FG 2020* (BUAA-MIHR) · [DOI 10.1109/FG47880.2020.00076](https://doi.org/10.1109/FG47880.2020.00076) | Multi-illuminance indoor rPPG benchmark | Beihang University benchmark evaluating green, ICA, and POS degradation across varying/low indoor illuminance conditions. |
| **Lu, Han & Zhou (2021)**, *IEEE/CVF CVPR 2021* (Dual-GAN) · [DOI 10.1109/CVPR46437.2021.01222](https://doi.org/10.1109/CVPR46437.2021.01222) | Joint BVP and background/noise modeling | Explicitly models environmental/background noise jointly with facial BVP to disentangle common-mode illumination interference. |
| **Lin, Li, Zhu & Zeng (2023)**, *IEEE TIP* 32: 709–720 · [DOI 10.1109/TIP.2022.3231748](https://doi.org/10.1109/TIP.2022.3231748) | Single-image rolling-shutter flicker detection | Models short-exposure rolling-shutter horizontal banding artifacts under AC lighting and learns spatial banding detection/removal. |
| **Zheng, Yan, Liu, Wu & Tu (2025)**, *Biomedical Optics Express* 16(2): 760–777 · [DOI 10.1364/BOE.546968](https://doi.org/10.1364/BOE.546968) | Fore-Background Spatiotemporal (FBST) rPPG | Uses dichromatic reflection to pair facial foreground ROIs with nearby static **background ROIs** ("as close as possible" in complex scenes) via adaptive spatiotemporal maps, suppressing ambient illumination fluctuations across UBFC-rPPG, PURE, COHFACE, and a multi-illumination private set. |
| **Shao, Luo, Qian, Yan, Chen & Yang (2025)**, *IEEE/CVF CVPR 2025*, pp. 10858–10867 · [CVF Open Access](https://openaccess.thecvf.com/content/CVPR2025/html/Shao_Remote_Photoplethysmography_in_Real-World_and_Extreme_Lighting_Scenarios_CVPR_2025_paper.html) · [arXiv:2503.11465](https://arxiv.org/abs/2503.11465) | Extreme & periodic lighting interference in rPPG | NJUST PCA Lab study showing periodic/extreme lighting interference shares cardiac frequency bands and breaks indoor-trained models; incorporates **subject background referencing** and global interference sharing for self-supervised disentanglement. |
| **Sensors (2026)**, *Seconds Matter: Rapid Non-Contact Monitoring…* · [DOI 10.3390/s26051506](https://doi.org/10.3390/s26051506) & **Electronics (2026)**, *Illumination-Invariant Normalization…* · [DOI 10.3390/electronics15081683](https://doi.org/10.3390/electronics15081683) | Beat-frequency flicker QC & sRGB gamma nonlinearity | Explicitly gates video clips on beat-frequency light-flicker quality control (`Sensors 2026`) and confirms nonlinear gamma/tone adjustments disrupt linear POS/CHROM extraction (`Electronics 2026`). |

### 2.2 Chinese Peer-Reviewed Literature & National Standards (中文光学与生物医学工程文献及标准)

| 中文文献 / 标准 (Verified) | English Gloss & Journal | Key Methods, Findings & Relevance |
|---|---|---|
| **张家成, 邱天爽, 马济通 (2017)** · 《基于改进色度模型的非接触式心率检测与估计》 · **《中国生物医学工程学报》** 36(6): 641–646 · [DOI 10.3969/j.issn.0258-8021.2017.06.001](https://doi.org/10.3969/j.issn.0258-8021.2017.06.001) | *Improved chrominance model with background-ROI illumination ratio*, Chinese J. Biomedical Engineering (Dalian Univ. of Technology) | Formulates a joint facial-ROI + **background-region reflection model** and divides facial channel signals by background channel signals to cancel ambient illumination fluctuations in CHROM. *Rolling-shutter caveat:* valid only when background rows match facial ROI scanlines ($\Delta\phi \approx 0$). |
| **吴芬, 彭力, 韩鹏, 骆开庆, 刘冬梅, 邱健 (2021)** · 《基于自寻优归一化最小均方误差算法的非接触式心率测量方法研究》 · **《激光与光电子学进展》** 58(20): 2011004 · [DOI 10.3788/LOP202158.2011004](https://doi.org/10.3788/LOP202158.2011004) | *Self-optimizing NLMS adaptive filtering using background light reference*, Laser & Optoelectronics Progress (South China Normal Univ.) | Explicitly tracks lighting trend from **background reference signals** alongside the facial IPPG trace, dynamically optimizing the NLMS step-size/control factor to strip severe ambient lighting variation and flicker noise. |
| **张雁鹏, 孟楠, 肖夏, 朱筱琪 (2023)** · 《融合可见光通信与双目立体视觉的地铁列车自主定位》 · **《光学学报》** 43(10): 1006001 · [DOI 10.3788/AOS221912](https://doi.org/10.3788/AOS221912) | *CMOS rolling-shutter LED flicker stripe discretization*, Acta Optica Sinica | Formulates the exact CMOS rolling-shutter row-by-row discretization of modulated LED flicker into horizontal spatial stripes — the exact dual optical physics exploited by MirrXor's **Rule V3** spatial-banding detector. |
| **《信号处理》 (2023)** · 《基于Transformer和CNN特征融合的非接触式心率检测算法》 · [DOI 10.16798/j.issn.1003-0530.2023.11.015](https://doi.org/10.16798/j.issn.1003-0530.2023.11.015) | *Transformer–CNN fusion for robust non-contact HR under illumination fluctuations*, Journal of Signal Processing | Evaluates global-local spatiotemporal fusion against illumination and motion interference on MAHNOB-HCI. |
| **黄漫萍, 彭力, 韩鹏, 骆开庆, 刘冬梅, 陈淼, 邱健 (2024)** · 《基于聚类和自适应滤波的成像式心率检测方法》 · **《光学学报》** 44(9): 0917002 · [DOI 10.3788/AOS240433](https://doi.org/10.3788/AOS240433) · [Abstract](https://www.opticsjournal.net/Articles/Abstract/gxxb/2024/44/9/0917002) | *Clustering + adaptive NLMS IPPG under severe illumination variation*, Acta Optica Sinica (South China Normal Univ.) | Combines K-means++ dynamic skin-ROI clustering with mean-adaptive NLMS filtering to suppress abrupt/severe indoor illumination interference, reporting **`MAE = 2.20 BPM`** under severe lighting variation. |
| **中国国家标准 GB/T 9473-2022 · GB/T 42064-2022 · GB/T 31831 · SJ/T 11141** | Chinese LED flicker & display standards (`50 Hz` grid → `100 Hz` ripple) | `GB/T 9473-2022` grades desk-lamp `100 Hz` modulation depth (`< 3.2%` no-effect / `< 8%` low-risk); `GB/T 42064-2022` adopts `IEC TR 61547-1:2020` ($P_{\text{st}}^{\text{LM}}$). Crucial takeaway for China deployments: compliant desk lamps and budget LED fixtures still permit `3%–8%` `100 Hz` ripple (and uncertified PWM lamps emit up to `100%` modulation), far exceeding skin BVP amplitude. |

---

## 3. Preregistered Hypothesis Evaluation (`ea5452b` vs. Live Evidence)

| ID | Preregistered Hypothesis | Verdict | Evidence & Nuance |
|---|---|---|---|
| **H1** | Primary `100–240 Hz` cardiac-band invasion is driven by VFR sag, PWM drift, `24 fps` asymmetric `50 Hz`, and higher NTSC harmonics rather than primary `100/120 Hz` at exact `30.00/29.97 fps`. | **Confirmed** | Exact folding math + Garg et al. (2013), Tarassenko et al. (2014), Vatansever et al. (2019), Sensors (2026). Even `0.5%–1.0%` VFR sag or PWM tolerance places `120/240/300 Hz` directly at `72–144 BPM`; exact `29.97 fps` places `120/240 Hz` in the **respiratory band** (`0.12/0.24 Hz`) and `720/900/1200 Hz` in the **cardiac band**. |
| **H2** | Post-capture VFR resampling to `30 Hz` cannot undo optical aliasing. | **Confirmed (with nuance)** | Mironenko et al. (2020) showed mild VFR irregularity barely distorts a *clean* low-frequency BVP, whereas Gudi et al. (2020) and Nyquist-Shannon sampling prove any high-frequency optical flicker aliased at physical timestamps $t_n$ is irreversibly baked into baseband before `pulse/pulse.py:resample` runs. |
| **H3** | Real-world POS/CHROM fail to cancel flicker due to dual-illuminants, sRGB gamma, red-phosphor decay lag, and raw-green features. | **Strongly Confirmed** | Sijbom et al. (2017) confirms KSF:Mn⁴⁺ $\tau \approx 8.1\text{ ms}$ (creating `-14 to -22 dB` red damping and `~80°` phase lag even under a **single** LED lamp!). Electronics (2026) confirms gamma nonlinearity disrupts POS/CHROM; Wang et al. (2017) confirms spectral-direction distortion under fluorescent/LED illumination. |
| **H4** | Rolling-shutter phase lag breaks naive time-domain background subtraction unless row-aligned or phase-invariant. | **Confirmed** | Su et al. (2014), Sheinin et al. (2018), Vatansever et al. (2019), Mironenko et al. (2020), and 张雁鹏等 (2023) confirm rolling-shutter row phase shifts. Analytical proof shows $\Delta\phi = 180^\circ$ doubles (`2.00×`) flicker under naive subtraction (Li et al. 2014) or channel division (张家成等 2017). |
| **H5** | OS/UVC `50/60 Hz` anti-banding is fragile under consumer auto-exposure and non-mains PWM. | **Confirmed** | Exposure-sinc matrix shows bright-room $T_{\text{exp}} \le 4\text{ ms}$ passes `66%–94%` of `100/120 Hz`, grid mismatch leaves `12.6%–19.1%` (still `>3×` BVP), and `150/180/240 Hz` PWM misses standard `10 ms` / `8.33 ms` nulls. |
| **H6** | English and Chinese rPPG literature converge on background-referenced adaptive/spectral illumination rejection. | **Confirmed** | English (`Li et al. CVPR 2014`, `Zheng et al. BOE 2025`, `Shao et al. CVPR 2025`) and Chinese (`张家成等 2017`, `吴芬等 2021`, `黄漫萍等 2024`) converge on background-ROI reference modeling (ratio, NLMS, FBST, background-anchor disentanglement). |
| **H7** | Fail-closed background-patch veto outperforms unconditional subtraction for MirrXor safety. | **Confirmed (Design Decision)** | Subtraction risks introducing false cardiac peaks when background patches suffer rolling-shutter phase mismatch, dual-illuminant spectral mismatch, or head-shadow BCG coupling. Fail-closed veto preserves zero false-BPM fabrication under MirrXor's clinical/wellness withholding contract. |

---

## 4. Finalized MirrXor Background-Reference Patch Veto Specification (Implementation-Ready)

Designed to drop cleanly alongside `pulse/video.py` (ROI extraction) and `pulse/pulse.py` (20 s window estimator, `GRID = np.arange(600)/30`, `BPM = np.arange(42, 181)`, `n=1800` FFT = `1 BPM` bin spacing) **without editing any production code in this sprint**.

### 4.1 Step A — Row-Aligned Bilateral Background Patch Geometry (Rolling-Shutter Safe)

Given the smoothed face bounding box `(x, y, w, h)` in frame `(W, H)` from `pulse/video.py`:

1. **Match the exact vertical scanline bands of MirrXor's facial ROIs:**
   - **Band 1 (Forehead-aligned rows):** $y \in [y_{\text{face}} + 0.13\,h,\; y_{\text{face}} + 0.30\,h]$.
   - **Band 2 (Cheek-aligned rows):** $y \in [y_{\text{face}} + 0.55\,h,\; y_{\text{face}} + 0.72\,h]$.
   - *Guarantee:* Each background strip shares identical sensor readout rows with its paired facial ROI ($\Delta\phi_{\text{face,bg}} \approx 0^\circ$ for any $T_{\text{ro}}$ and any $f_L$).
2. **Place bilateral flanking horizontal strips outside head, hair, and shoulder motion zones:**
   - **Left strip:** $x \in [\max(0.05 W,\; x_{\text{face}} - 0.85\,w),\; \max(0.05 W,\; x_{\text{face}} - 0.35\,w)]$.
   - **Right strip:** $x \in [\min(0.95 W,\; x_{\text{face}} + 1.35\,w),\; \min(0.95 W,\; x_{\text{face}} + 1.85\,w)]$.
   - Exclude the lower torso/shoulder apron ($y > y_{\text{face}} + 0.85\,h$) so respiratory chest/shoulder motion never enters Band 2.

### 4.2 Step B — Background Patch Hygiene & Anti-Shadow Gate (Prevents BCG False Vetoes)

Evaluate each of the 4 candidate patches (`L1, R1, L2, R2`) per 20 s window before accepting it as a valid background reference:

| Hygiene Check | Exact Criterion | Failure Mode Prevented |
|---|---|---|
| **Non-clipping / Dynamic range** | Median luma $Y \in [20, 235]$ (8-bit); fraction of pixels with $\min(R,G,B) \le 5$ or $\max(R,G,B) \ge 250$ is `< 5%`. | Saturated windows/lamps or black shadows with clipped flicker amplitude. |
| **Spatial-gradient exclusion** | Mask out interior pixels whose Sobel gradient $|\nabla Y| > 25$ (8-bit/px) before averaging. | **Head-shadow edge coupling:** a 0.5 px BCG head micro-movement across a sharp shadow boundary on the wall would otherwise inject true heart rate into the background trace! |
| **Non-skin mask** | Exclude pixels falling inside standard YCbCr skin gamut (`Cb ∈ [77, 127], Cr ∈ [133, 173]`). | Hands, bystanders, or neck/ear intrusion into background strips. |
| **Temporal stationarity** | 95th-percentile frame-to-frame patch mean absdiff `< 3.0` (after 7-tap smoothing) AND pixel-level temporal MAD `< 8.0`. | Moving bystanders, curtains, or panning cameras. |
| **Minimum pixel support** | $\ge 256$ surviving valid pixels per patch across $\ge 85\%$ of frames. | Quantization / sensor shot-noise floor swamping flicker detection. |

- **Fallback behavior:** If `< 1` patch survives hygiene, set diagnostic flag `bg_unavailable` (do **not** silently assume clean lighting) and rely on **Rule V3** (full-frame non-face column spatial banding detector) + **Rule V4** (VFR timestamp risk).

### 4.3 Step C — Pre-Resample Timestamp VFR Danger-Zone Classification (`Rule V4`)

Before calling `resample()` on the 20 s capture timestamps `{t_n}`:
1. Compute median frame rate $\hat{f}_s = 1 / \operatorname{median}(\Delta t_n)$, frame-interval jitter $\text{IQR}(\Delta t_n) / \operatorname{median}(\Delta t_n)$, and 5-second local subwindow frame rates $\{\hat{f}_{s,m}\}$.
2. Set `vfr_danger = True` if ANY of the following hold:
   - Any $\hat{f}_{s,m}$ falls inside a Section 1.3 danger band for $f_L \in \{50, 60, 100, 120, 150, 180, 200, 240, 300\}\text{ Hz}$ (or within `±0.15 Hz` of exact `24.00 / 23.976 fps`), **OR**
   - $\text{IQR}(\Delta t_n) / \operatorname{median}(\Delta t_n) > 0.03$ (high VFR jitter spreading flicker into broadband spurs), **OR**
   - $|\hat{f}_s - 29.970| < 0.02$ AND background energy in `[0.10, 0.35] Hz` (the exact `120/240/300 Hz` NTSC beat signatures!) exceeds `4×` its local median (indicating strong ambient flicker whose higher PWM harmonics can hit `0.72–1.20 Hz`).

### 4.4 Step D — Exact Four-Rule Fail-Closed Veto Logic

For each 20 s window that passes MirrXor's existing quality gates with candidate peak `bpm*` ($f^* = \text{bpm}^* / 60$):

1. **Extract background signals on the exact `GRID = np.arange(600)/30` timeline:**
   - For each valid band $b \in \{1\text{ (forehead)}, 2\text{ (cheeks)}\}$, extract resampled background luminance $Y_{\text{bg},b}(t)$ and background POS trace $P_{\text{bg},b}(t)$ (applying the exact `pulse.py:pos()` operator to background RGB to catch KSF-phosphor/dual-illuminant chrominance flicker!).
   - Paired facial signals for band $b$: facial luminance $Y_{\text{face},b}(t)$ and regional facial POS $P_{\text{face},b}(t)$ (`forehead` for $b=1$; `mean(left_cheek, right_cheek)` for $b=2$).

2. **Rule V1 — Background Spectral Co-Location + Tonality Veto (`flicker_bg_peak`):**
   - Compute 1800-point Hanning PSD (`1 BPM` bins) of $Y_{\text{bg},b}$ and $P_{\text{bg},b}$ normalized over `[42, 180] BPM`.
   - Define local band power $E_{\text{bg}}(\text{bpm}^*) = \sum_{k=\text{bpm}^*-3}^{\text{bpm}^*+3} S_{\text{bg}}[k]$ and narrowband peak-to-median SNR $\text{SNR}_{\text{bg}}(\text{bpm}^*) = \frac{\max_{k \in [\text{bpm}^*-3, \text{bpm}^*+3]} S_{\text{bg}}[k]}{\operatorname{median}_{k \in [42, 180]} S_{\text{bg}}[k]}$.
   - **Bilateral symmetry guard (if both L and R patches are valid on band $b$):** require either `left-right MSC(f*) >= 0.45` OR both sides have $\text{SNR}_{\text{bg}} \ge 4.0$ (prevents single-sided shadow/clothing artifacts from triggering a false veto).
   - **Veto (`reason = 'flicker_bg_peak'`)** if on either $Y_{\text{bg},b}$ or $P_{\text{bg},b}$:
     - Standard mode: $E_{\text{bg}}(\text{bpm}^*) \ge \mathbf{0.18}$ **AND** $\text{SNR}_{\text{bg}}(\text{bpm}^*) \ge \mathbf{8.0}$ (`+9.0 dB`).
     - Tightened (`vfr_danger == True`): $E_{\text{bg}}(\text{bpm}^*) \ge \mathbf{0.12}$ **AND** $\text{SNR}_{\text{bg}}(\text{bpm}^*) \ge \mathbf{5.0}$ (`+7.0 dB`).

3. **Rule V2 — Phase-Invariant Welch Magnitude-Squared Coherence Veto (`flicker_bg_msc`):**
   - Compute Welch MSC $\gamma^2_{u,v}(f) = \frac{|P_{uv}(f)|^2}{P_{uu}(f) P_{vv}(f)}$ using **4.0 s Hanning segments (`L = 120` samples) with 50% overlap (`M = 9` segments, $K_{\text{eff}} \approx 8.2$)**, zero-padded to `n = 1800` (`1 BPM` bins), for pairs $(P_{\text{face},b}, Y_{\text{bg},b})$ and $(P_{\text{face},b}, P_{\text{bg},b})$ at both fundamental $f^*$ (`±3 BPM`) and 2nd harmonic $2 f^*$ (`±4 BPM`).
   - Exact null critical values for $K_{\text{eff}} = 8.2$: $p < 0.01 \implies \gamma^2_{\text{crit}} = 0.473$; $p < 0.001 \implies \gamma^2_{\text{crit}} = 0.617$.
   - **Veto (`reason = 'flicker_bg_msc'`)** if $\max_{f \in [f^*-0.05, f^*+0.05]} \gamma^2(f)$ exceeds:
     - Standard mode: **$\theta_{\text{msc}} = 0.62$** (`< 0.1%` null false-veto rate per candidate frequency), **AND** background fractional RMS modulation in `[0.7, 3.0] Hz` exceeds sensor quantization floor ($\sigma(Y_{\text{bg}}) / \bar{Y}_{\text{bg}} \ge 0.0015$, i.e. `0.15%` AC/DC).
     - Tightened (`vfr_danger == True`): **$\theta_{\text{msc}} = 0.48$** (`< 1%` null false-veto rate) with $\sigma(Y_{\text{bg}}) / \bar{Y}_{\text{bg}} \ge 0.0010$.
   - *Why MSC is essential:* Even if rolling-shutter alignment is imperfect (e.g., head tilt moves forehead across rows) or KSF phosphor introduces an `80°` R-vs-B phase lag, **MSC is strictly invariant to any constant phase shift $\Delta\phi$**.

4. **Rule V3 — Rolling-Shutter Spatial-Banding Traveling-Wave Detector (`flicker_rs_banding`):**
   - Works even when `bg_unavailable` (no clean uniform wall patch)!
   - For every frame $n$, compute the vertical row-mean luma profile $r_n(y)$ across all non-face, non-clipped columns (`x < x_face − 0.25 w` or `x > x_face + 1.25 w`), subtract the window temporal mean per row $\tilde{r}_n(y) = r_n(y) - \bar{r}(y)$ (cancels static vertical wall texture/gradients!).
   - Resample each row's residual $\tilde{r}(y, t)$ onto `GRID` (or downsample vertically to `64` row bins first for negligible CPU cost) and compute the 2D FFT $R(f_y, f_t)$ over spatial frequency $f_y \in [0.5, 12.0]\text{ cycles/frame}$ and temporal frequency $f_t \in [f^* - 0.05, f^* + 0.05]\text{ Hz}$.
   - **Veto (`reason = 'flicker_rs_banding'`)** if the traveling-band peak power ratio $\max_{f_y \ge 0.5, |f_t - f^*| \le 0.05} |R(f_y, f_t)|^2 / \operatorname{median}_{f_y \ge 0.5, f_t \in [0.7, 3.0]} |R(f_y, f_t)|^2 \ge \mathbf{12.0}$ (`+10.8 dB`, tightened to `8.0` when `vfr_danger == True`).
   - *Unique power:* Directly detects rolling-shutter `100–240 Hz` horizontal stripes scrolling at the exact candidate heart rate $f^*$, independent of face motion or skin color.

5. **Rule V4 — Fail-Closed Priority & Telemetry Contract:**
   - Emit explicit structured withholding reason codes: `flicker_bg_peak`, `flicker_bg_msc`, `flicker_rs_banding` (leaving `bpm = None`, `pos_bpm = None`, `allow_nan = False`, matching MirrXor's `pulse/pulse.py` contract).
   - Log diagnostic metadata (`bg_valid_patches`, `measured_fps`, `vfr_danger`, `bg_msc_at_bpm`, `rs_band_snr_at_bpm`) for offline audit without exposing raw pixels.
   - **Never perform blind time-domain subtraction** (`face − α·bg`) as a silent rescue when any veto fires; only consider **row-aligned frequency-domain or multi-tap complex adaptive cancellation** if future paired ground-truth evaluation proves MAE improvement without increasing false-acceptance rate on non-pulse flicker controls.

---

## 5. Verification Notes & Open Empirical Validation Items

1. **Analytical calculations verified** via `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/verify_aliasing.py` (exact folding frequencies, VFR danger intervals, exposure-sinc attenuation matrix, KSF:Mn⁴⁺ first-order low-pass damping/phase lag, rolling-shutter inter-ROI `phase` survival bound, naive-subtraction `2.00×` amplification, Welch MSC critical values, and MirrXor `pulse/pulse.py` 5-tap/7-tap boxcar gains).
2. **Scope boundary:** No synthetic or recorded camera datasets were run in this sprint (`zero heavy local compute`, `no production code edits`). Before shipping Rules V1–V4 into `pulse/pulse.py` / `pulse/video.py`, run a focused bench validation measuring:
   - **False-Acceptance Rate (FAR)** on non-human mannequin / static-wall / skin-card videos under `50 Hz` (`100 Hz`), `60 Hz` (`120 Hz`), and `150–240 Hz` PWM LED lamps at `29.97`, `29.70`, `24.70`, and `24.00 fps` (targeting `0%` FAR).
   - **False-Veto Rate (FVR)** on clean human pulse recordings with close rear walls (testing head-shadow BCG leakage with vs. without the Sobel gradient mask and bilateral symmetry guard, targeting `< 1%` FVR).
3. **Hardware-side companion recommendations for `mac_app` / camera preflight (`docs/mac-camera-preflight.md`):**
   - Where AVFoundation / UVC allows locking frame duration, prefer **exact integer `30.000 fps`** (`1/30 s` in 60 Hz regions) or **`25.000 fps`** (`1/25 s` in 50 Hz regions) over free-running VFR, and avoid `24.00 fps` under `50 Hz` indoor mains.
   - Because bright rooms and non-mains PWM lamps defeat exposure anti-banding (Section 1.4), treat camera anti-banding as a **best-effort SNR booster**, never a substitute for the software fail-closed background-patch veto (Section 4).
