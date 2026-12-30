# Hann-Kernel Lag-Matched Reference Alignment & 2.5 BPM Ramp-Gate Prototype — Preregistration Lock

> **Status:** `PREREGISTERED — LOCKED PRIOR TO IMPLEMENTATION AND BENCHMARK EXECUTION`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-lag-matched-align` (based cleanly on `origin/main` `adadbb6`)
> **Upstream Audit:** `origin/qxlsz/sprint-ptt-physiological-lag` (`026c2cb`, `docs/face-wrist-ptt-lag-audit.md`)
> **Scope:** Isolated, pure-stdlib Python synthetic benchmark and reference-alignment prototype strictly under `experiments/support/lag_alignment/`. Zero edits to production `mac_app/`, `webapp/`, or `watch_reference/`.

---

## 1. Motivation & Problem Statement

The live-verified bilingual signal-delay audit (`026c2cb:docs/face-wrist-ptt-lag-audit.md`) established a sharp two-order-of-magnitude separation of scales behind MirrXor's dynamic heart-rate discrepancies (`84e2530`: 1.42–1.43% `>2 BPM` error on changing HR and 6% up to 6 BPM on 4–10 s bursts even under perfect clocks):

1. **Physiological face-to-wrist PTT ($\Delta\text{PTT}_{\text{wrist}-\text{face}} \approx 40\text{–}180\text{ ms}$, BP modulation $\sim 0.3\text{–}1.0\text{ ms/mmHg}$)** contributes $<0.4\text{ BPM}$ (<5% of dynamic error budget) on 20 s mean-HR comparisons.
2. **Algorithmic window and smoothing group delay** dominates by two orders of magnitude: MirrXor's 20 s symmetric Hann-windowed POS/FFT estimator (`macpulse/features.py`, `webapp/public/camera.js`) imposes an exact causal group delay $\tau_{\text{cam}} = W/2 = 10.0\text{ s}$, whereas Apple Watch Workout PPG (`HKWorkoutSession`, ~5 s discrete cadence) introduces an unknown, state-dependent causal smoothing lag $\tau_{\text{watch}} \in [4.0, 10.0]\text{ s}$.
3. **Current MirrXor Mac and Web paths bias in opposite directions on HR ramps:**
   - **Causal right-edge pairing** (`mac_app/session.py:196-201` `w.end - stamp <= 1.6 s`; `webapp/public/dashboard.js:255` `"End times within 2 s"`) incurs $\Delta\text{HR}_{\text{causal}} \approx -r(\tau_{\text{cam}} - \tau_{\text{watch}})$ (camera trails Watch on rising ramps).
   - **Unshifted midpoint pairing** (`webapp/public/correlation.js:154-171` matching Watch `t` to `w.end - 10 s`) assumes $\tau_{\text{ref}} = 0$ (optimal for ECG) and over-corrects against a causal Apple Watch, reversing the bias to $\Delta\text{HR}_{\text{midpoint}} \approx +r \cdot \tau_{\text{watch}}$.
   - **Permissive half-window gate** (`webapp/public/camera.js:76` `|peak(half) - peak(full)| <= 5 BPM`) silently passes linear ramps up to $|r| = 1.0\text{ BPM/s}$ (20 BPM sweep across a 20 s window) because each half-window centroid sits only $W/4 = 5.0\text{ s}$ from the full-window midpoint.

This benchmark empirically evaluates **Hann-kernel-matched lag-shifted reference integration** paired with the **tightened `2.5 BPM` inter-half ramp gate (`|bpm_h2 - bpm_h1| <= 2.5 BPM`, i.e., `|r_cam| <= 0.25 BPM/s`)** and Watch-side slope/burst guard against both legacy baselines across seated steady HR, `0.25–3.0 BPM/s` post-exertion ramps, orthostatic/burst transients, and unknown Watch smoothing lags spanning `4–10 s`.

---

## 2. Computational, Isolation & Reproducibility Contract

- **Pure Python 3.9+ standard library only** (`math`, `cmath`, `random`, `hashlib`, `statistics`, `json`, `time`, `resource`, `dataclasses`, `unittest`, `pathlib`, `argparse`). Zero NumPy, SciPy, or third-party dependencies.
- **Strictly single-threaded / single-process:** `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`.
- **Cache & temp routing:** All temporary/cache paths strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/{tmp,cache}` (never `/tmp` or `~/.cache`).
- **Hard resource budget:** Peak RSS `< 100 MB`, full locked benchmark wall time `< 15.0 s`.
- **Deterministic disjoint seeds:**
  - Unit tests & sanity verification: seeds `5000..5009` (never used to select thresholds).
  - **Locked evaluation suite:** `15` deterministic trials per scenario across `13` scenarios (`195` trials total), seeded via SHA-256 `(scenario_id, seed)` for `seed in 20000..20014`. All algorithm parameters and gate thresholds below are analytically frozen before any code is written.

---

## 3. Synthetic Signal, Physiological PTT & Variable Watch Lag Model

### 3.1 Facial rPPG Camera Stream (`fs = 30.0 Hz`, `W = 20.0 s`, `N = 600` samples)
For any continuous true instantaneous heart rate $\text{HR}_{\text{true}}(t)$ (BPM), the instantaneous cardiac phase is integrated on the 30 Hz grid via trapezoidal integration:
$$\phi_{\text{face}}(t) = 2\pi \int_0^t \frac{\text{HR}_{\text{true}}(u)}{60}\,du$$
The synthetic pooled facial rPPG pulse trace models fundamental + 2nd harmonic + realistic white and slow-drift optical noise:
$$s_{\text{cam}}(t) = \sin(\phi_{\text{face}}(t)) + a_2 \sin(2\phi_{\text{face}}(t) + \psi_2) + \epsilon_{\text{cam}}(t)$$
with $a_2 \sim U[0.15, 0.28]$, $\psi_2 \sim U[0, 2\pi)$, and additive Gaussian optical noise $\sigma_c$ (`0.35` nominal, `0.65` noisy steady-state stress).

### 3.2 Physiological Face-to-Wrist PTT ($\Delta\text{PTT}_{\text{wrist}-\text{face}}$)
Consistent with `026c2cb` Q1, the wrist optical arrival lags facial arrival by $\Delta\text{PTT}(t) = \Delta\text{PTT}_0 + \delta_{\text{BP}}(t)$, where $\Delta\text{PTT}_0 \sim U[0.05, 0.15]\text{ s}$ (`50–150 ms`) and $\delta_{\text{BP}}(t)$ applies realistic `-25 ms` acute pressor shortening during orthostatic surges and post-exertion peaks (`0.0 s` for ECG control):
$$\text{HR}_{\text{wrist,inst}}(t) = \text{HR}_{\text{true}}\!\left(\max(0,\, t - \Delta\text{PTT}(t))\right)$$

### 3.3 Variable Apple Watch Smoothing Filter ($\tau_{\text{watch}} \in [4.0, 10.0]\text{ s}$) & Discrete Cadence
To avoid tailoring results to a single assumed wearable filter, Watch internal smoothing is simulated at `10 Hz` using two causal low-pass kernel families with **exact** analytical linear-ramp group delay $\tau_{\text{watch}}$:
1. **Causal 2-pole critically damped exponential (gamma) filter** (primary wearable model): two cascaded first-order causal IIR stages with time constant $\theta = \tau_{\text{watch}} / 2$ (impulse response $h(u) = (u/\theta^2)e^{-u/\theta}$ for $u \ge 0$, exact centroid $\tau_{\text{watch}}$, realistic transient peak attenuation).
2. **Causal uniform boxcar smoother** (robustness kernel in lag-grid sweep): causal moving average over $[t - 2\tau_{\text{watch}}, t]$ (exact centroid $\tau_{\text{watch}}$).

Discrete HealthKit `HKWorkoutSession` samples are emitted from the causally smoothed Watch trajectory at irregular intervals $\Delta t_k \sim U[3.8, 6.2]\text{ s}$ (nominal `5.0 s` workout cadence; `U[3.5, 6.5] s` in noisy steady-state and `3.5–7.0 s` plus `6.5–12.0 s` dropouts in `watch_workout_gaps`) with additive Watch PPG measurement noise $\sigma_w = 0.45\text{ BPM}$ (`0.70 BPM` in `steady_hrv_noisy`; `0.15 BPM` at `1.0 Hz` for `ecg_zero_lag_control`). Unless stratified in `watch_lag_grid_0p75` or `0.0 s` in `ecg_zero_lag_control`, every trial draws an **unknown** $\tau_{\text{watch}} \sim U[4.0, 10.0]\text{ s}$ unobserved by all uncalibrated policies.

---

## 4. Locked Synthetic HR Trajectories (13 Scenarios)

All trajectories stay strictly within MirrXor's `[55, 165] BPM` cardiac acceptance band during active scoring zones.

| Group | Scenario ID | Duration & Scoring Zone $t_k$ | Exact Trajectory Specification $\text{HR}_{\text{true}}(t)$ | Unknown Watch Lag $\tau_{\text{watch}}$ & Sensor Conditions |
|---|---|---|---|---|
| **A. Steady** | `steady_calm` | `100 s`, `t_k in [25, 75] s` | $\text{HR}_0 \sim U[62, 84]$, RSA $A \sim U[0.8, 1.8]$ at $f \sim U[0.20, 0.30]\text{ Hz}$, drift $r \sim U[-0.03, +0.03]\text{ BPM/s}$. | `U[4.0, 10.0] s` (gamma), $\sigma_c=0.35$, $\sigma_w=0.45$, $\Delta t \sim U[3.8, 6.2]\text{ s}$. |
| **A. Steady** | `steady_hrv_noisy` | `100 s`, `t_k in [25, 75] s` | $\text{HR}_0 \sim U[58, 90]$, strong RSA $A \sim U[2.0, 3.5]$ ($0.16\text{–}0.28\text{ Hz}$) + Mayer LF $A_{\text{LF}} \sim U[0.8, 1.5]$ ($0.08\text{–}0.12\text{ Hz}$), drift $U[-0.06, +0.06]\text{ BPM/s}$. | `U[4.0, 10.0] s` (gamma), $\sigma_c=0.65$, $\sigma_w=0.70$, $\Delta t \sim U[3.5, 6.5]\text{ s}$. |
| **B. Ramps** | `ramp_0p25` | `100 s`, `t_k in [25, 75] s` | Linear ramp $|r| = 0.25\text{ BPM/s}$ (alternating sign $s \in \{+1, -1\}$; start `72..82` if $+$, `102..112` if $-$) + mild RSA `0.8 BPM`. | `U[4.0, 10.0] s` (gamma), nominal noise/cadence. |
| **B. Ramps** | `ramp_0p50` | `100 s`, `t_k in [25, 75] s` | Linear ramp $|r| = 0.50\text{ BPM/s}$ (alternating sign; `64..74` $\to$ `+50` or `120..130` $\to$ `-50`) + mild RSA `0.8 BPM`. | `U[4.0, 10.0] s` (gamma), nominal noise/cadence. |
| **B. Ramps** | `ramp_1p00` | `100 s`, `t_k in [25, 75] s` | Linear ramp $|r| = 1.00\text{ BPM/s}$ (alternating sign; `60 -> 160` or `160 -> 60`) + mild RSA `0.8 BPM`. | `U[4.0, 10.0] s` (gamma), nominal noise/cadence. |
| **B. Ramps** | `ramp_2p00` | `140 s`, `t_k in [30, 50] U [95, 115] s` | Piecewise-linear exertion-recovery at $|r| = 2.00\text{ BPM/s}$: `60` on `[0,10]`, `+2.0/s` on `[10,60]` (`60->160`), hold `160` on `[60,75]`, `-2.0/s` on `[75,125]` (`160->60`), hold `60` on `[125,140]`. | `U[4.0, 10.0] s` (gamma), nominal noise/cadence. |
| **B. Ramps** | `ramp_3p00` | `110 s`, `t_k in [28, 38] U [78, 88] s` | Piecewise-linear maximal ramp at $|r| = 3.00\text{ BPM/s}$: `60` on `[0,10]`, `+3.0/s` on `[10,44]` (`60->162`), hold `162` on `[44,60]`, `-3.0/s` on `[60,94]` (`162->60`), hold `60` on `[94,110]`. | `U[4.0, 10.0] s` (gamma), nominal noise/cadence. |
| **B. Ramps** | `post_exertion_recovery` | `120 s`, `t_k in [25, 95] s` | Exertion plateau $\text{HR}_{\text{peak}} \sim U[135, 155]$ on `[0,20]`, then exponential HRR $\text{HR}_{\text{rest}} + (\text{HR}_{\text{peak}}-\text{HR}_{\text{rest}})e^{-(t-20)/\tau_{\text{rec}}}$, $\text{HR}_{\text{rest}} \sim U[68, 82]$, $\tau_{\text{rec}} \sim U[28, 42]\text{ s}$ (initial slope `-1.4 to -2.5 BPM/s` decaying to steady tail `<0.15 BPM/s`). | `U[4.0, 10.0] s` (gamma), acute BP $\Delta\text{PTT}$ shift `-25 ms` decaying with recovery. |
| **C. Transients** | `orthostatic_stand` | `110 s`, `t_k in [25, 85] s` | Seated $\text{HR}_0 \sim U[64, 76]$ on `[0,25]`; stand-up at `25 s`: rapid surge peaking `+22..32 BPM` at `t=39 s` (`+1.5..2.3 BPM/s`, curvature $\kappa \approx 0.20\text{–}0.35\text{ BPM/s}^2$), baroreflex rebound dip near `t=56 s`, settling to steady standing plateau $\text{HR}_0 + 10..15\text{ BPM}$ for `t >= 65 s`. | `U[4.0, 10.0] s` (gamma), acute BP $\Delta\text{PTT}$ shift `-25 ms` on surge. |
| **C. Transients** | `short_burst_transient` | `100 s`, `t_k in [25, 80] s` | Calm $\text{HR}_0 \sim U[66, 82]$ + two `6–10 s` raised-cosine bursts (`+14..22 BPM`) centered at `t = 38 s` and `t = 68 s` (models `84e2530`'s 4–10 s burst failure mode). | `U[4.0, 10.0] s` (gamma), nominal noise/cadence. |
| **D. Lag & Gaps** | `watch_lag_grid_0p75` | `100 s`, `t_k in [25, 75] s` | Linear ramp $|r| = 0.75\text{ BPM/s}$ (alternating sign; `64 -> 139` or `144 -> 69`) + mild RSA `0.8 BPM`. | **Stratified exact lag grid:** 3 trials each at $\tau_{\text{watch}} \in \{4.0, 5.5, 7.0, 8.5, 10.0\}\text{ s}$ (2 gamma + 1 boxcar per lag). |
| **D. Lag & Gaps** | `watch_workout_gaps` | `110 s`, `t_k in [25, 85] s` | Calm baseline `68..82 BPM` on `[0,45]`, gentle/moderate shift `+0.40 BPM/s` on `[45,75]`, calm plateau `[75,110]`. | `U[4.0, 10.0] s` (gamma), cadence `U[3.5, 7.0] s` + two `7.0–12.0 s` dropout gaps (Hernando et al. 2018). |
| **D. Control** | `ecg_zero_lag_control` | `100 s`, `t_k in [25, 75] s` (5 s anchors) | Linear ramp $|r| = 0.75\text{ BPM/s}$ (alternating sign) + mild RSA `0.8 BPM`. | **Chest ECG reference:** $\tau_{\text{ref}} = 0.0\text{ s}$, $\Delta\text{PTT} = 0.0\text{ s}$, `1.0 Hz` cadence, $\sigma_w = 0.15\text{ BPM}$. |

---

## 5. Common Camera Front-End & Competing Alignment Policies (8 Configurations)

### 5.1 Common Camera Spectral Estimator (`W = 20.0 s`, `fs = 30.0 Hz`)
Every policy consumes the exact same pure-stdlib camera estimator per 20 s window `[t_start, t_end]` (`600` samples):
- **Full-window spectrum:** mean-removed Hann taper (`0.5 * (1 - cos(2*pi*i/(N-1)))`), zero-padded `1024`-pt radix-2 FFT (`0.8789 BPM/bin`), parabolic log-power peak interpolation over `[30.0, 210.0]` BPM yielding continuous `bpm_full`, peak power `best`, rival peak power `rival` (`|bpm - bpm_full| > 10.0 BPM`), and band total power `total`.
- **Spectral acceptance (`camera.js` contract):** `55.0 <= bpm_full <= 165.0`, `best >= 1.6 * rival`, `best >= 0.09 * total`.
- **Half-window spectra:** identical Hann taper + `512`-pt zero-padded radix-2 FFT with parabolic interpolation on `x[0:300]` (`bpm_h1`, centered at `t_start + 5 s`) and `x[300:600]` (`bpm_h2`, centered at `t_start + 15 s`), each requiring valid spectral peak (`best_h >= 1.6 * rival_h`, `best_h >= 0.09 * total_h`). Camera ramp proxy: `half_delta = bpm_h2 - bpm_h1`, $\hat{r}_{\text{cam}} = \text{half\_delta} / 10.0\text{ BPM/s}$.

### 5.2 Hann-Kernel-Matched Shifted Reference Quadrature
For a camera window `[t_start, t_end]` and reference lag preset $\hat{\tau}_{\text{ref}}$, collect all reference samples $t_j \in [t_{\text{start}} + \hat{\tau}_{\text{ref}},\ t_{\text{end}} + \hat{\tau}_{\text{ref}}]$ with normalized positions $u_j = (t_j - \hat{\tau}_{\text{ref}} - t_{\text{start}}) / W \in [0, 1]$. Assign each sample its Voronoi sub-interval $[a_j, b_j] \subseteq [0, 1]$ clipped to half-width `4.0 / W = 0.20` (bridging at most `8.0 s` across adjacent samples so `>= 8 s` dropout gaps leave uncovered holes). Using the exact normalized Hann integral:
$$M([a, b]) = (b - a) - \frac{\sin(2\pi b) - \sin(2\pi a)}{2\pi}, \qquad C_{\text{Hann}} = \sum_j M([a_j, b_j])$$
the matched reference HR is:
$$\widehat{\text{HR}}_{\text{ref,matched}} = \frac{\sum_j M([a_j, b_j])\,\text{HR}_{\text{ref}}(t_j)}{C_{\text{Hann}}}$$
Acceptance of a matched reference requires **`count >= 3`** in-window samples and **`C_Hann >= 0.75`** (`>= 75%` of Hann weight mass covered).

### 5.3 Competing Alignment Policies (Locked Parameters)
Every trial evaluates all 8 policies over the exact same `K` reference-anchored opportunities `{t_k}` in the scoring zone (assuming `1.0 s` camera stride matching `macpulse/stream.py` and `webapp/public/camera.js`):

1. **`P1_causal_legacy` (Mac/Web live causal right-edge baseline):**
   Pairs reference sample `t_k` to 1 s-stride camera window `t_end = ceil(t_k)` (`0 <= w.end - t_k <= 1.6 s`, replicating `mac_app/session.py:196-201` / `dashboard.js:255`); single-point `HR_ref(t_k)`; legacy `camera.js` half-window gate `|bpm_h1 - bpm_full| <= 5.0` and `|bpm_h2 - bpm_full| <= 5.0` BPM.
2. **`P2_midpoint_legacy` (Web delayed unshifted midpoint baseline):**
   Pairs reference sample `t_k` to 1 s-stride camera window `t_end = round(t_k + 10.0)` (`|t_mid - t_k| <= 0.5 s`, replicating `webapp/public/correlation.js:154-171`); single-point `HR_ref(t_k)`; legacy `camera.js` `±5.0 BPM` half-vs-full gate.
3. **`P3_hann_prior4p5_legacy` (Hann-matched, audit `4.5 s` prior, legacy gate):**
   Evaluates `w_mid` (`t_end = round(t_k + 10.0)`) with Hann-kernel-matched reference at $\hat{\tau}_{\text{ref}} = 4.5\text{ s}$ (Watch) / `0.0 s` (ECG), `count >= 3`, `C_Hann >= 0.75`; legacy `±5.0 BPM` gate.
4. **`P4_hann_prior7p0_legacy` (Hann-matched, minimax `7.0 s` prior, legacy gate):**
   Same as `P3` with minimax `[4, 10] s` Watch prior $\hat{\tau}_{\text{ref}} = 7.0\text{ s}$ (`0.0 s` for ECG); legacy `±5.0 BPM` gate.
5. **`P5_hann_prior7p0_gate2p5_cam` (Hann-matched `7.0 s` + camera `2.5 BPM` inter-half ramp gate):**
   Same as `P4` with tightened camera inter-half ramp gate **`|bpm_h2 - bpm_h1| <= 2.5 BPM`** (`|r_cam| <= 0.25 BPM/s`). No Watch-side burst/slope filter.
6. **`P6_hann_prior7p0_gate2p5_dual` (Primary Proposed Uncalibrated-Watch Contract):**
   Same as `P5` (`\hat{\tau}_{\text{ref}} = 7.0\text{ s}`, `0.0 s` for ECG; `|bpm_h2 - bpm_h1| <= 2.5 BPM`) **plus** reference-side slope & burst guard over `[t_start - 5.0, t_end + 10.0]` (`026c2cb` Rec 3): OLS linear slope `|r_ref| <= 0.25 BPM/s`, peak-to-peak `max(HR_ref) - min(HR_ref) <= 6.0 BPM`, and max consecutive sample step `<= 4.0 BPM`.
7. **`P7_hann_benchcal_legacy` (Bench-calibrated Hann-matched, legacy gate — `026c2cb` Rec 5):**
   Hann-kernel-matched reference using bench-calibrated $\hat{\tau}_{\text{ref}} = \tau_{\text{watch}} + \epsilon_{\text{cal}}$ ($\epsilon_{\text{cal}} \sim U[-0.75, +0.75]\text{ s}$ per trial; `0.0 s` for ECG); legacy `±5.0 BPM` gate.
8. **`P8_hann_benchcal_gate2p5_dual` (Bench-calibrated + Dual-Gated Contract):**
   Combines bench-calibrated $\hat{\tau}_{\text{ref}}$ (`P7`) with the full dual `2.5 BPM` inter-half + reference-side slope/burst gate (`P6`).

---

## 6. Locked Metrics, Pass/Fail Gates (`G1–G6`) & Pre-Execution Predictions (`PR1–PR6`)

### 6.1 Metrics
For every `(policy, scenario)`:
- `yield_pct = 100 * n_accepted / n_opp`
- `gt2_accepted_pct = 100 * count(|err| > 2.0 | accepted) / n_accepted` (conditional `>2 BPM` error rate)
- `gt2_overall_pct = 100 * count(accepted and |err| > 2.0) / n_opp` (unconditional `>2 BPM` false-error rate)
- `mae_bpm`, `p95_abs_err_bpm`, signed `bias_bpm`, and (for bidirectional linear ramps) `ramp_aligned_bias_bpm = mean(sign(r) * (cam - ref))`.

### 6.2 Locked Pass/Fail Gates
- **`G1` (Ramp `>2 BPM` False-Error Reduction):** Across pooled `ramp_0p50`, `ramp_1p00`, `ramp_2p00`, `ramp_3p00`, both `P5` and `P6` MUST cut `gt2_overall_pct` by `>= 85%` relative to BOTH `P1_causal_legacy` and `P2_midpoint_legacy`, AND hold `gt2_overall_pct <= 2.0%`.
- **`G2` (`0.25 BPM/s` Boundary Safety):** On `ramp_0p25`, `P6` MUST hold `gt2_accepted_pct <= 10.0%` and `mae_bpm <= 1.25 BPM`, strictly beating `P2_midpoint_legacy`.
- **`G3` (Steady-State Non-Starvation):** On seated steady HR, `P6` MUST preserve `yield_pct >= 90.0%` on `steady_calm` (within `<= 15 pp` of `P1`/`P2`) and `yield_pct >= 75.0%` on `steady_hrv_noisy`, while keeping `gt2_accepted_pct <= 2.0%` (`steady_calm`) and `<= 5.0%` (`steady_hrv_noisy`).
- **`G4` (Post-Exertion, Orthostatic & Burst Protection):** On each of `post_exertion_recovery`, `orthostatic_stand`, and `short_burst_transient`, `P6` MUST cut `gt2_overall_pct` by `>= 75%` relative to BOTH `P1` and `P2`, hold `gt2_overall_pct <= 4.0%`, and preserve steady-tail/plateau yield (`>= 20%` recovery, `>= 25%` orthostatic, `>= 35%` burst).
- **`G5` (Variable `4–10 s` Watch Lag Robustness & Opposite-Bias Audit):** On `watch_lag_grid_0p75`:
  1. `P1` ramp-aligned bias at `4.0 s` lag `<= -3.0 BPM`, while `P2` ramp-aligned bias is `>= +2.5 BPM` at `4.0 s` and `>= +6.5 BPM` at `10.0 s`.
  2. `P4` achieves lower pooled MAE than BOTH `P1` and `P2`; `P6` holds `gt2_overall_pct <= 3.0%` at every lag in `{4.0, 5.5, 7.0, 8.5, 10.0} s`.
  3. Bench-calibrated `P7` achieves `mae_bpm <= 1.25 BPM` even without the `2.5 BPM` ramp gate.
- **`G6` (ECG Control, Dropout Integrity & Resource Cap):**
  1. On `ecg_zero_lag_control`, `P4` (`τ_hat = 0.0 s`) achieves `mae_bpm <= 0.75 BPM` vs `P1` `>= 5.0 BPM`.
  2. On `watch_workout_gaps`, `P6` holds `gt2_overall_pct <= 3.0%`.
  3. Full locked benchmark runs single-threaded in pure stdlib with wall time `< 15.0 s` and peak RSS `< 100 MB`.

### 6.3 Preregistered Pre-Execution Predictions (`PR1–PR6`)
- **`PR1` (Opposite-Direction Baseline Biases):** `P1_causal_legacy` will bias negatively on rising ramps (worst at `4 s` Watch lag, near-zero at `10 s`), whereas `P2_midpoint_legacy` will bias strictly positively across all `4–10 s` Watch lags—giving `P2` *worse* overall `>2 BPM` error than `P1` when $\tau_{\text{watch}} \ge 6\text{ s}$.
- **`PR2` (Legacy `±5 BPM` Gate Leakage):** Legacy `camera.js` `±5 BPM` half-vs-full gating will pass `> 80%` of `ramp_0p50` and `ramp_1p00` windows while rejecting `ramp_2p00` and `ramp_3p00`.
- **`PR3` (Centered-Burst Blind Spot of Camera-Only Inter-Half Gate):** On `short_burst_transient`, a symmetric 6–10 s burst centered inside a 20 s camera window produces `bpm_h1 ≈ bpm_h2` (`|half_delta| <= 2.5 BPM`), leaving residual `>2 BPM` errors in `P5` (camera-only gate) that `P6` (adding the Watch-side `range <= 6 BPM` & `max_step <= 4 BPM` guard) will eliminate.
- **`PR4` (Minimax `7.0 s` vs Audit `4.5 s` Uncalibrated Prior):** Across unknown `[4, 10] s` Watch lags, `P4` (`7.0 s` minimax prior) will cut worst-case `10 s` lag MAE by `> 40%` relative to `P3` (`4.5 s` prior) with modest degradation at `4.0 s` lag.
- **`PR5` (RSA/HRV Non-Starvation):** Because 10 s Hann half-windows average 1.6–3.0 respiratory cycles, `P6`'s `2.5 BPM` inter-half gate will retain `>= 90%` steady yield on `steady_calm` and `>= 75%` on `steady_hrv_noisy`.
- **`PR6` (Bench Calibration Unlocks Dynamic Tracking):** Bench-calibrated Hann-matched integration (`P7`, `|err_tau| <= 0.75 s`) will track `0.25–1.0 BPM/s` ramps to `< 1.25 BPM` MAE even without the `2.5 BPM` ramp gate.

---

*(End of Pre-Execution Preregistration Lock. Benchmark implementation, unit tests, and audited results will be added in subsequent commits.)*
