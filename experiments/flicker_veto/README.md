# Preregistration Lock: Row-Aligned LED PWM Flicker & Background-Veto Benchmark (Rules V1–V4)

> **Status:** PREREGISTRATION LOCK (committed and pushed **prior** to writing any benchmark code)
> **Date:** 2026-12-29 · **Branch:** `qxlsz/sprint-led-flicker-veto-proto` (base `origin/main` `82d05c1`)
> **Reference Specification:** `origin/qxlsz/sprint-led-pwm-aliasing` (`373f075`, `docs/led-pwm-flicker-aliasing.md`)
> **Isolation & Runtime Contract:** Pure Python 3 standard library only (`experiments/flicker_veto/`); zero edits to `pulse/`, `mac_app/`, or `webapp/`; single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`); caches/temp routed under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp`; peak RAM `< 100 MB`; full benchmark wall time `< 15 s`.

---

## 1. Objective

Advance the analytical audit and fail-closed background-veto specification in `373f075:docs/led-pwm-flicker-aliasing.md` into a reproducible, pure-stdlib synthetic rolling-shutter rPPG benchmark comparing **Rules V1–V4** against **unguarded POS**, **unguarded CHROM**, and **naive vertically-offset background subtraction** across:

1. **50 Hz / 60 Hz mains and 100 Hz / 120 Hz / 200 Hz / 240 Hz LED PWM** sampled at `29.97003 fps` (`30000/1001`), `30.000 fps`, `24.000 fps`, low-light VFR sag (`29.70 fps`, `24.70 fps`), and stochastic VFR jitter;
2. **KSF:Mn⁴⁺ red-phosphor `8.1 ms` asymmetric decay** (single-lamp chromatic flicker breaking POS/CHROM without dual-illuminant mixing);
3. **Rolling-shutter row-phase lag** between upper forehead (`y_center = 0.275 H`), cheeks (`y_center = 0.422 H`), row-aligned flanking background strips (`Δy = 0`), and a vertically offset lower background patch (`y_center = 0.775 H`, `Δy = 0.50 H`);
4. **Clean desk-lighting cardiac pulses** (DC lamp, out-of-band 50/60 Hz indoor LEDs at exact `30.000 fps`, clean VFR jitter, and unilateral head-shadow BCG leakage) to verify zero false-veto starvation on real human signals.

---

## 2. Locked Synthetic Physical Forward Model

Every trial simulates a 20.0 s capture window matching MirrXor's `pulse/pulse.py` & `pulse/video.py` geometry:

- **Frame & ROI Geometry:** Normalized vertical axis $y \in [0, 1]$, face box `y_face = 0.20, h_face = 0.35` (matching `373f075` §1.5):
  - Forehead ROI (`y_rel ∈ [0.13, 0.30]`): $y \in [0.2455, 0.3050]$ ($\bar{y}_{\text{fh}} = 0.27525$).
  - Left & Right Cheek ROIs (`y_rel ∈ [0.55, 0.72]`): $y \in [0.3925, 0.4520]$ ($\bar{y}_{\text{ch}} = 0.42225$, inter-ROI lag $\Delta y_{\text{fh,ch}} = 0.147 H$).
  - Row-Aligned Bilateral Background Strips (Step A): Band 1 (`L1, R1`) on exact forehead rows $[0.2455, 0.3050]$ ($\Delta y = 0$); Band 2 (`L2, R2`) on exact cheek rows $[0.3925, 0.4520]$ ($\Delta y = 0$).
  - Naive Vertically-Offset Background Patch (`BG_low`): lower wall patch $y \in [0.725, 0.825]$ ($\bar{y}_{\text{low}} = 0.775$, $\Delta y_{\text{fh,low}} = 0.500 H$).
  - Non-Face Rolling-Shutter Row Profile (Rule V3): `R = 32` vertical bins spanning $y \in [0, 1]$ (Nyquist `16.0 cycles/frame`, strictly covering $f_y \in [0.5, 12.0]\text{ cycles/frame}$), including static vertical wall albedo texture (`±15%` linear gradient + static sinusoidal wall shading) to verify temporal-mean cancellation $\tilde{r}_n(y) = r_n(y) - \bar{r}(y)$.
- **Exact Optical & Rolling-Shutter Transfer:**
  - Each flicker harmonic $m$ at optical frequency $f_m$ with duty-cycle Fourier coefficient $a_m$ undergoes:
    1. **Exposure-integration sinc:** $H_{\text{exp}}(f_m, T_{\text{exp}}) = \operatorname{sinc}(f_m T_{\text{exp}})$.
    2. **Vertical patch-averaging sinc:** $H_{\text{patch}}(f_m, T_{\text{ro}}, \Delta y_{\text{span}}) = \operatorname{sinc}(f_m T_{\text{ro}} \Delta y_{\text{span}})$ evaluated at patch center $\bar{y}$ with rolling-shutter readout instant $t_n + \bar{y} T_{\text{ro}}$.
    3. **KSF:Mn⁴⁺ red-phosphor first-order low-pass** (when enabled, $\tau = 8.1\text{ ms}$): $|H_R(f_m)| = (1 + (2\pi f_m \tau)^2)^{-1/2}$, $\angle H_R(f_m) = -\arctan(2\pi f_m \tau)$, while green/blue channels have $\tau_{G,B} = 0$.
    4. **Dual-illuminant spectral mixing** (when enabled): linear scene radiance $= (1 - \beta_{\text{ac}}) \mathbf{S}_{\text{DC}} + \beta_{\text{ac}} \mathbf{S}_{\text{AC}} \odot \mathbf{L}(t)$, with cool daylight $\mathbf{S}_{\text{DC}} = (0.95, 1.00, 1.08)$ and warm LED $\mathbf{S}_{\text{AC}} = (1.20, 0.95, 0.65)$.
- **Physiological BVP Signal (when present):**
  - Ground-truth heart rate $f_{\text{hr}} \in [1.033, 1.967]\text{ Hz}$ (`62–118 BPM`), fundamental + 2nd harmonic (`0.30×`), slow HRV modulation (`±0.6 BPM` at `0.22 Hz`), green-dominant skin absorption direction $\mathbf{u}_{\text{BVP}} = (0.33, 0.77, 0.54)$, green AC/DC amplitude `0.35%`.
- **Sensor & Camera Nonlinearity:**
  - Linear skin albedo `(0.62, 0.44, 0.34)`, linear wall albedo `(0.58, 0.56, 0.53)`, sRGB gamma encoding $255 \cdot \operatorname{clip}(I_{\text{lin}}, 0, 1)^{1/2.2}$, additive Gaussian sensor/quantization noise ($\sigma_{\text{roi}} = 0.16$ 8-bit units on ROI means; $\sigma_{\text{row}} = 0.18$ 8-bit units on non-face 32-bin row means).

---

## 3. Locked Methods & Rules V1–V4 Specification

All methods consume the exact same synthetic frame-stream per trial and share MirrXor's `GRID = [k/30 for k in range(600)]`, 7-tap `resample` smoothing, 5-tap `features` smoothing, `pos()` (48-sample `1.6 s` overlap-add), `1800`-point Hanning spectrum (`1 BPM` bin spacing over `[42, 180] BPM`), and baseline MirrXor quality gates (`amp >= 1e-4`, `outside_band`, `55 <= bpm <= 165`, `phase >= 0.60`, `support >= 0.025`, `pooled >= 0.16`, `local_max >= 0.16`):

1. **`unguarded_pos`**: MirrXor POS + standard quality gates, no background veto.
2. **`unguarded_chrom`**: Standard CHROM (`3r - 2g`, `1.5r + g - 1.5b` with 44-tap running mean) + matching spectral/phase quality gates, no background veto.
3. **`naive_bg_sub`**: Ratio/subtraction using vertically offset lower patch `BG_low` (`face_c / (bg_low_c / mean(bg_low_c))`, matching Li et al. 2014 / 张家成等 2017) followed by POS + standard quality gates.
4. **`veto_v1_v4_verbatim`** (exact thresholds from `373f075` §4.2–4.4):
   - **Patch Hygiene (Step B):** Non-clipping (`Y ∈ [20, 235]`), Sobel shadow-edge mask (`|∇Y| > 25` excluded), non-skin check, temporal stationarity (`p95(|ΔY_smooth|) < 3.0`), minimum support. Sets `bg_unavailable` when `< 1` patch survives.
   - **Rule V4 (Pre-Resample VFR Classifier & Fail-Closed Contract):** `vfr_danger = True` if any 5 s subwindow median FPS falls in `373f075` §1.3 danger bands (or within `±0.15 Hz` of `24.00 / 23.976 fps`), OR `IQR(Δt)/median(Δt) > 0.03`, OR `|f_s - 29.970| < 0.02` with background `[0.10, 0.35] Hz` peak-to-median `> 4.0`. Emits structured `reasons` (`flicker_bg_peak`, `flicker_bg_msc`, `flicker_rs_banding`) and sets `bpm = None, pos_bpm = None`.
   - **Rule V1 (`flicker_bg_peak`):** On $Y_{\text{bg},b}$ or $P_{\text{bg},b}$, `E_bg(bpm*) >= 0.18` AND `SNR_bg(bpm*) >= 8.0` (tightened to `0.12` / `5.0` when `vfr_danger`), with bilateral symmetry guard (`L/R MSC(f*) >= 0.45` OR both sides `SNR >= 4.0` when both `L, R` valid).
   - **Rule V2 (`flicker_bg_msc`):** Welch MSC (`L = 120`, 50% overlap, `M = 9`, `K_eff = 8.2`) on `(P_face,b, Y_bg,b)` and `(P_face,b, P_bg,b)` at $f^*$ (`±3 BPM`) and $2 f^*$ (`±4 BPM`), threshold `θ_msc = 0.62` with AC/DC RMS floor `>= 0.0015` (tightened to `0.48` / `0.0010` when `vfr_danger`).
   - **Rule V3 (`flicker_rs_banding`):** 2D FFT of temporal-mean-subtracted non-face row profile $\tilde{r}(y, t)$ (anti-aliased 5-tap binomial filter `[1,4,6,4,1]/16` + 2× decimation to `15 Hz` so `10 Hz` out-of-band `50 Hz` aliases cannot fold into `[0.7, 3.0] Hz`) over `|f_y| ∈ [0.5, 12.0]` cycles/frame (both upward and downward traveling waves) and `|f_t - f*| <= 0.05 Hz`, peak-to-median power ratio `>= 12.0` (tightened to `8.0` when `vfr_danger`).
5. **`veto_v1_v4_calibrated`** (preregistered analytical refinement motivated *before* coding):
   - Identical to `veto_v1_v4_verbatim` except for two analytical fixes derived from first principles prior to any simulation:
     - **(a) V2 Bilateral Symmetry Guard:** When both `L` and `R` patches are valid on band $b$, require `L/R MSC(f*) >= 0.45` (or both sides individually exceeding the V2 threshold) so unilateral soft head-shadow BCG cannot trigger V2 false vetoes.
     - **(b) V3 Multiple-Testing & Quantization-Floor Calibration:** Across $M \approx 72$ independent 2D bins (`|f_y| ∈ [0.5, 12.0]` × `|f_t - f*| <= 0.05 Hz`), exponential periodogram noise gives $\mathbb{P}(\max R \ge 8.0) \approx 24.6\%$ and $\mathbb{P}(\max R \ge 12.0) \approx 1.7\%$ per trial! Calibrated V3 requires peak-to-median ratio `>= 16.0` (nominal) / `>= 13.5` (`vfr_danger`) **AND** in-band `[0.7, 3.0] Hz` spatiotemporal row-residual RMS/DC `>= 0.0015` (nominal) / `>= 0.0010` (`vfr_danger`), matching Rule V2's exact quantization-floor discipline.

---

## 4. Locked 18-Scenario Benchmark Matrix (20 Seeds Each = 360 Trials)

### Group A — Flicker-Only Non-Pulse Controls (10 scenarios × 20 seeds = 200 trials; Truth = NO PULSE)

| ID | Optical Source & Modulation | FPS Regime | Alias Target | $T_{\text{ro}}$ / $T_{\text{exp}}$ | Specific Stress Mechanism |
|---|---|---|---|---|---|
| `F01_mains60_120hz_vfr2970` | 60 Hz mains (`120 Hz`, 15%, dual-illum) | `29.70 fps` VFR sag | `72.0 BPM` | `10.0 / 4.0 ms` | Primary 60 Hz VFR danger band |
| `F02_mains50_100hz_vfr2470` | 50 Hz mains (`100 Hz`, 15%, dual-illum) | `24.70 fps` VFR sag | `72.0 BPM` | `10.0 / 4.0 ms` | Primary 50 Hz low-light VFR sag |
| `F03_mains50_asym_2400fps` | 50 Hz asym (`50 Hz` 10% + `100 Hz` 15%, dual-illum) | `24.000 fps` exact | `120.0 BPM` (+`4 Hz` 2nd harm.) | `15.0 / 4.0 ms` | Cinema/AE `24 fps` 50 Hz trap + `2×BPM` harmonic |
| `F04_pwm200hz_vfr2470` | `200 Hz` LED PWM (`D = 0.35`, dual-illum) | `24.70 fps` VFR sag | `144.0 BPM` | `32.5 / 2.0 ms` | `200 Hz` PWM + rolling-shutter `360°` phase wrap |
| `F05_pwm120hz_drift_3000fps` | Free-running `121.2 Hz` PWM (`D = 0.30`, dual-illum) | `30.000 fps` exact | `72.0 BPM` | `10.0 / 4.0 ms` | `vfr_danger == False` standard-mode thresholds |
| `F06_pwm240hz_ntsc2997_harmonics` | `240 Hz` PWM (`D = 0.20`, dual-illum) | `29.97003 fps` NTSC | `71.9 BPM` (`1200 Hz`), `0.24 Hz` beat | `5.7 / 0.8 ms` | NTSC higher-harmonic fold + V4 `[0.10, 0.35] Hz` trigger |
| `F07_ksf_single_lamp_120hz_vfr2970` | Single-lamp `120 Hz` KSF (`τ = 8.1 ms`, 25%, NO daylight) | `29.70 fps` VFR sag | `72.0 BPM` | `10.0 / 4.0 ms` | Single-lamp chromatic flicker (`-15.8 dB`, `-80.7°` red lag) |
| `F08_rs_antiphase_100hz_vfr2470` | `100 Hz` KSF LED (`τ = 8.1 ms`, 20%) | `24.70 fps` VFR sag | `72.0 BPM` | `10.0 / 4.0 ms` | Exact `Δφ = 180°` to `BG_low` (`2.0×` naive-sub amplification!) |
| `F09_vfr_jitter_120hz` | `120 Hz` KSF LED (`τ = 8.1 ms`, 20%) | `29.70 fps` + `4.5%` IQR jitter | `~72 BPM` spur | `10.0 / 4.0 ms` | VFR jitter spectral broadening + V4 jitter flag |
| `F10_bg_unavailable_rs_banding_200hz` | `200 Hz` PWM (`D = 0.35`, dual-illum), patches rejected | `24.70 fps` VFR sag | `144.0 BPM` | `32.5 / 2.0 ms` | `bg_unavailable = True` -> standalone Rule V3 rescue |

### Group B — Contaminated Flicker + Human Pulse (3 scenarios × 20 seeds = 60 trials; Truth = Human HR separated `>= 20 BPM` from flicker)

| ID | True HR | Flicker Interference | FPS / $T_{\text{ro}}$ | Specific Stress Mechanism |
|---|---|---|---|---|
| `M01_pulse_plus_ksf120_vfr2970` | `96 BPM` (`0.35%`) | `120 Hz` KSF LED (`15%` -> `72 BPM`) | `29.70 fps` / `10.0 ms` | Dominant KSF flicker hijacks candidate BPM |
| `M02_pulse_plus_rs_antiphase_100hz` | `102 BPM` (`0.35%`) | `100 Hz` KSF LED (`15%` -> `72 BPM`) | `24.70 fps` / `10.0 ms` | Anti-phase `180°` lag destroys `naive_bg_sub` |
| `M03_pulse_plus_headtilt_rowlag_120hz` | `98 BPM` (`0.35%`) | `120 Hz` KSF LED (`15%` -> `72 BPM`) + `0.15 H` tilt lag (`65°`) | `29.70 fps` / `10.0 ms` | Imperfect row alignment -> Rule V2 phase-invariant MSC |

### Group C — Clean Desk-Lighting Cardiac Pulse Controls (5 scenarios × 20 seeds = 100 trials; Truth = Real Human HR `[62, 118] BPM`, NO in-band flicker)

| ID | Lighting & Flicker State | FPS Regime | Specific Negative-Control Stress |
|---|---|---|---|
| `C01_clean_dc_desk_3000fps` | Clean DC LED (`0%` ripple) | `30.000 fps` exact | Baseline clean cardiac yield & MAE |
| `C02_clean_60hz_exact3000fps_outofband` | `120 Hz` KSF LED (`15%` ripple -> `0.000 Hz` DC alias) | `30.000 fps` exact | Out-of-band indoor flicker must NOT starve readings |
| `C03_clean_50hz_exact3000fps_outofband` | `100 Hz` KSF LED (`15%` ripple -> `10.000 Hz` alias) | `30.000 fps` exact | Out-of-band `10 Hz` rolling bands must NOT false-veto |
| `C04_clean_dc_vfr_jitter` | Clean DC LED (`0%` ripple) | `29.70 fps` + `4.5%` IQR jitter | `vfr_danger == True` tightened thresholds under noise |
| `C05_clean_dc_unilateral_shadow_bcg` | Clean DC LED + `0.40%` unilateral soft-shadow BCG on `L1` only | `30.000 fps` exact | Unilateral head-shadow BCG leakage -> bilateral symmetry guard |

---

## 5. Locked Success Gates & Falsifiable Predictions

### Quantitative Acceptance Gates (Evaluated on `veto_v1_v4_calibrated`, with `veto_v1_v4_verbatim` reported alongside for audit)

1. **Flicker-Only False-Acceptance Rate (`FAR_flicker` on Group A, `n = 200`):** `<= 1.0%` (`<= 2 / 200`).
2. **Contaminated Wrong-BPM Acceptance Rate (`FAR_contaminated` on Group B, `|bpm - hr_true| > 5 BPM`, `n = 60`):** `<= 2.0%` (`<= 1 / 60`).
3. **Clean Desk-Lighting False-Veto Rate (`FVR_clean` on Group C, `n = 100`, defined as windows accepted by `unguarded_pos` that are falsely vetoed):** `<= 2.0%` (`<= 2 / 100`).
4. **Clean Accepted-Window Accuracy (`MAE_clean` on Group C):** `<= 2.0 BPM`.
5. **Resource Caps:** Wall time `< 15.0 s`, peak RAM `< 100 MB`, strictly single-threaded pure stdlib.

### Falsifiable Predictions Locked Before Execution

- **P1 (Unguarded POS/CHROM failure):** Both `unguarded_pos` and `unguarded_chrom` will exhibit catastrophic `FAR_flicker >= 70%` across Group A, including `>= 85%` FAR on `F07_ksf_single_lamp_120hz_vfr2970` (proving single-lamp KSF `8.1 ms` phosphor decay defeats POS and CHROM without dual-illuminant mixing).
- **P2 (Naive offset background subtraction failure):** `naive_bg_sub` will fail severely (`FAR >= 80%`) on `F08_rs_antiphase_100hz_vfr2470` and `M02_pulse_plus_rs_antiphase_100hz` due to `180°` rolling-shutter phase opposition amplifying residual flicker (`~2.0×`) instead of cancelling it.
- **P3 (Rule V3 standalone rescue):** On `F10_bg_unavailable_rs_banding_200hz`, Rules V1 and V2 alone will have `~100%` FAR (no valid patches), while adding Rule V3 reduces FAR to `0%`.
- **P4 (Verbatim vs. Calibrated FVR divergence — key research finding):** `veto_v1_v4_verbatim` will achieve `<= 1.0%` `FAR_flicker`, **but** will breach the `<= 2.0%` `FVR_clean` gate on `C04_clean_dc_vfr_jitter` (predicted `15%–35%` FVR from Rule V3 multiple-testing noise peaks at threshold `8.0` without an RMS floor) and on `C05_clean_dc_unilateral_shadow_bcg` (predicted `>= 50%` FVR from Rule V2 lacking the bilateral symmetry guard).
- **P5 (Calibrated V1–V4 passes all gates):** `veto_v1_v4_calibrated` will pass ALL five gates simultaneously (`FAR_flicker <= 1.0%`, `FAR_contaminated <= 2.0%`, `FVR_clean <= 2.0%`, `MAE_clean <= 2.0 BPM`, `< 15 s`, `< 100 MB`).
- **P6 (Out-of-band indoor lighting safety):** Both `C02` (`120 Hz` at `30.000 fps`) and `C03` (`100 Hz` at `30.000 fps`) will achieve `<= 2.0%` FVR under `veto_v1_v4_calibrated`, proving real indoor LED lighting does not starve valid cardiac readings when flicker does not alias into `[42, 180] BPM`.
