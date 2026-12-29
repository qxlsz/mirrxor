# Pre-Registered Protocol: Smoothed Log-Channel-Ratio AWB Step Guard Evaluation

Status: **Locked prior to benchmark implementation and execution** (branch `qxlsz/sprint-awb-step-guard`, base `origin/qxlsz/sprint-vfr-colorspace` `e4b77f1`).

## Research-Value-Loop Decision Record

- **Claim and gap.** Item 394 (`e4b77f1`) demonstrated that production `mac_app` monotonic linear resampling (`macpulse/features.py:resample`, benchmarked as `mac_linear`) already handles 18–30 fps VFR, timestamp jitter, and BT.601/BT.709 color-matrix/range shifts at `0.00` BPM MAE / `100%` within-5-BPM. However, `mac_linear` suffered **`13.3%` false-accept rate (`8/60`)** on periodic AWB hunting with realistic independent per-ROI drift (`b4_neg_awb_hunting_roi_drift`), because `resample`'s `p95` 7-tap `color_jump` gate caught `0/60` and downstream `spatial_correlation` (`common > 0.90`) caught only `23/60`. Item 394's prototype `awb_guard_linear` closed that FAR to `0.0%` (`0/60`), **but** relied on an unsmoothed 1-sample `|diff(ln(R/G))|` / `|diff(ln(B/G))| > 0.025` check to catch fast periodic AWB hunting (which averaged out inside its `W = 24` / `0.80 s` box window), causing **`3/60` (`5.0%`) false `awb_step` abstentions** on dim-room `sigma = 0.65` VFR noise (`b1_low_snr_vfr_18_30`) and predicted high false-abstention rates on `sigma = 0.65–1.5` white noise.
- **Closest rival.**
  1. Unmodified production `mac_linear` (`macpulse.features.resample`): zero code risk, zero extra latency, zero false abstentions on noisy clean streams, but `13.3%` FAR under periodic AWB hunting with per-ROI drift.
  2. Item 394's 1-sample prototype (`awb_proto_1sample`, isolating `detect_awb_step` on top of `mac_linear` without Item 394's rejected `gap_aware` cutoff): closes `b4` FAR to `0.0%`, but false-triggers on white sensor noise (`sigma >= 0.65`) and misses ramped multi-frame AWB hunting or triggers on smooth flushing trends.
  3. Five principled smoothed log-channel-ratio guards isolating each design axis: short pre/post median window (`awb_median_short`), two-sided α-trimmed mean with symmetric same-sign flanking ramp cancellation (`awb_trimmed_ramp`), O(T) cumsum dual-scale box-mean with ramp cancellation and `ln(R/B)` chromaticity axis (`awb_dual_scale_box`), multi-ROI coherent O(T) detector with VFR-safe `max(lag1, lag2)` MAD noise-adaptive SNR gating (`awb_multi_roi_coherent`), and a hunting-prioritized tiered operating point (`awb_hunting_tiered`) that tolerates single mild 3–8% AWB steps while blocking all periodic AWB hunting (`>= 2` steps) and severe single steps (`>= 8%`).
- **Value.** Determines with prospective, falsifiable offline evidence whether a smoothed log-channel-ratio AWB step guard achieves **both** `0.0%` FAR across diverse periodic AWB hunting regimes (fast, ramped, wide-band, VFR+AWB composite) **and** `<= 1.0%` false abstention on noisy clean pulse streams (`sigma = 0.65–1.0`) and genuine physiological flushing trends, within `< 1.0 ms` p50 CPU overhead—before any change to production `mac_app/` or `macpulse/` is proposed.
- **Decisive evidence.** Deterministic offline benchmark across an expanded **20-scenario synthetic stress matrix** (`60` windows/scenario = `1,200` windows per pipeline across `HR_GRID = (60, 72, 84, 96, 114, 138)` BPM × `10` seeds, including `240` no-pulse periodic AWB hunting windows and `180` noisy clean windows in `sigma = 0.65–1.00`, plus `sigma = 0.50` and `sigma = 1.50` boundary stress), evaluated through the exact read-only `macpulse.features` scoring and gating contract on both public `synthetic_ranker_weights()` and the secondary balanced multichannel analytic ranker, with GC-isolated process CPU p50/p95 latency measurements.
- **Decision and bounds.** Isolated strictly inside `experiments/vfr_colorspace/` with read-only imports from `macpulse/`. Production `mac_app/` and `macpulse/` remain completely untouched. Strictly offline: zero physical cameras, zero real private model weights, zero external downloads, zero participant files, zero paid compute.

## Mathematical Formulation & Locked Candidate Pipelines

All 7 pipelines first execute the identical read-only `macpulse.features.resample(times, colors, flags, duration=20.0)` contract (`mac_linear`). Any AWB guard runs strictly on the resulting `(600, 3, 3)` float64 RGB tensor `x` prior to `macpulse.features.features(x)`.

### Shared Log-Channel Signals & Primitives

For `safe = np.maximum(x, 1.0)` and `log_rgb = np.log(safe)`:
- `log_rg = log_rgb[:, :, 0] - log_rgb[:, :, 1]` (shape `(600, 3)`)
- `log_bg = log_rgb[:, :, 2] - log_rgb[:, :, 1]` (shape `(600, 3)`)
- `log_rb = log_rgb[:, :, 0] - log_rgb[:, :, 2]` (shape `(600, 3)` — opposite R/B chromaticity axis with near-zero cardiac pulse leakage)
- `log_g  = log_rgb[:, :, 1]` (shape `(600, 3)` — AE luminance step axis)

**Sign-consistent `k`-of-3 ROI agreement (`_agreeing_step_series(arr, k)`):** For `(M, 3)` signed step values across 3 facial ROIs, sort descending along the ROI axis and take index `k - 1` clipped below at `0`, symmetrically for `+arr` and `-arr`, returning `max(pos_k, neg_k)`. For `k = 2`, single-ROI glitches yield `0.0`; for `k = 3`, all three facial ROIs must shift coherently in the same direction.

**Symmetric same-sign flanking ramp cancellation (`_ramp_cancelled_step(win_stat, W)`):** Given window statistics `m` of shape `(T - W + 1, 3)` where `m[i]` summarizes `[i, i + W)`:
- For transition index `t in [W, T - W]`: `center = m[t] - m[t - W]`.
- Flanking slopes: `pre_slope = m[t - W] - m[t - 2W]` (for `t >= 2W`), `post_slope = m[t + W] - m[t]` (for `t <= T - 2W`).
- Combined flank `flank = 0.5 * (pre_slope + post_slope)` in the interior `[2W, T - 2W]`, falling back to the single available flank in `[W, 2W)` and `(T - 2W, T - W]`.
- Same-sign ramp estimate: `ramp = max(0, sign(center) * flank)`.
- Ramp-cancelled signed step: `step_excess = sign(center) * max(0, |center| - ramp)`.
- *Invariants:* `|step_excess| <= |center|` pointwise (never amplifies white noise); `step_excess == 0` identically on any linear ramp of arbitrary slope; `step_excess == center` on isolated steps and periodic square-wave AWB hunting (where flanks have zero or opposite sign).

**VFR-safe robust white-noise estimator (`_robust_noise_std(y)`):** Computes per-ROI MAD of both lag-1 differences `y[1:] - y[:-1]` and lag-2 differences `y[2:] - y[:-2]` (`66.7 ms > 55.6 ms` at 18 fps, preventing noise-floor deflation under VFR linear interpolation), converts via `sigma_k = MAD_k / (0.67448975 * sqrt(2))`, and takes `sigma_hat = max(sigma_1, sigma_2, 1e-4)`. For a two-sided box mean of half-width `W`, expected step noise std is `sigma_step_hat = sigma_hat * sqrt(2 / W)`.

### Locked Candidate Pipelines (`AWB_GUARD_PIPELINES`)

1. **`mac_linear`** (Production baseline): Exact `macpulse.features.resample` with no additional AWB guard.
2. **`awb_proto_1sample`** (Item 394 comparator): `mac_linear` + Item 394's `detect_awb_step` (`W = 24` box mean `> 0.015`, 1-sample `|diff| > 0.025`, `ln(G) > 0.030`, `min_agree = 2`).
3. **`awb_median_short`** (Candidate 1 — Short pre/post median-window log-ratio step detector):
   - Sliding pre/post **median** over `W = 7` (`0.233 s`, covers hunting up to `~2.1 Hz` and rejects single-sample impulses) on `ln(R/G)`, `ln(B/G)` (`limit = 0.026`) and `ln(G)` (`limit = 0.035`), plus edge-margin `W_edge = 3` median (`[3..7]` and `[593..597]`, `limit = 0.045`), `min_agree = 2`. No ramp cancellation (deliberate comparator on flushing ramps).
4. **`awb_trimmed_ramp`** (Candidate 2 — Two-sided α-trimmed mean step-vs-ramp discriminator):
   - Two-sided α-trimmed mean + symmetric same-sign flanking ramp cancellation at two scales:
     - Short scale `W_short = 7` (trim 1 min + 1 max per side, mean of middle 5): `ratio_limit = 0.024` on `ln(R/G), ln(B/G)`, `luma_limit = 0.032` on `ln(G)`.
     - Medium scale `W_med = 15` (`0.50 s`, trim 2 min + 2 max per side, mean of middle 11): `ratio_limit = 0.020` on `ln(R/G), ln(B/G)`, `luma_limit = 0.030` on `ln(G)`.
   - Edge-margin `W_edge = 3` median (`limit = 0.045`), `min_agree = 2`.
5. **`awb_dual_scale_box`** (Candidate 3 — O(T) cumsum dual-scale box-mean + ramp discriminator, fixed thresholds; ablation without MAD):
   - Pure O(T) `np.cumsum` two-sided mean + flanking ramp cancellation across `ln(R/G), ln(B/G), ln(R/B), ln(G)`:
     - `W_short = 6` (`0.20 s`, covers hunting up to `2.5 Hz`): `rg_bg = 0.024`, `rb = 0.038`, `luma = 0.035`.
     - `W_med = 18` (`0.60 s`): `rg_bg = 0.018`, `rb = 0.028`, `luma = 0.030`.
     - Edge `W_edge = 3` mean (`[3..6]` and `[594..597]`): `rg_bg = 0.045`, `rb = 0.070`.
   - Requires `min_agree = 2`.
6. **`awb_multi_roi_coherent`** (Candidate 4 — Multi-ROI coherent O(T) AWB jump detector with VFR-safe MAD noise-adaptive SNR gating):
   - Same O(T) `np.cumsum` dual-scale (`W_short = 6`, `W_med = 18`, `W_edge = 3`) + flanking ramp cancellation across `ln(R/G), ln(B/G), ln(R/B), ln(G)`.
   - Computes both physical step magnitude `step_excess` AND per-ROI noise-normalized z-score `z = step_excess / sigma_step_hat` using `_robust_noise_std`.
   - Dual-tier multi-ROI coherence gate: triggers if at any time index EITHER all 3 ROIs coherently exceed `(abs_floor, z >= 3.8)` OR at least 2 of 3 ROIs coherently exceed `(abs_floor, z >= 4.6)`:
     - `W_short = 6`: `abs_floor`: `rg_bg = 0.022`, `rb = 0.035`, `luma = 0.035`.
     - `W_med = 18`: `abs_floor`: `rg_bg = 0.018`, `rb = 0.026`, `luma = 0.030`.
     - `W_edge = 3`: `abs_floor`: `rg_bg = 0.040`, `rb = 0.065` (with same `z` gate).
7. **`awb_hunting_tiered`** (Candidate 5 — Hunting-prioritized tiered multi-ROI coherent + MAD guard):
   - Identical O(T) cumsum + ramp cancellation + MAD SNR core as `awb_multi_roi_coherent`, separating repeated AWB hunting from mild isolated steps:
     - Triggers if `>= 2` distinct non-overlapping coherent step peaks (greedy NMS separation `>= 8` samples = `0.267 s`) exceed the moderate `(abs_floor, z)` thresholds above, **OR**
     - Triggers if `>= 1` severe single coherent step exceeds `(rg_bg >= 0.080, rb >= 0.140, luma >= 0.060)` with `(z_3roi >= 4.2 or z_2roi >= 5.0)` (including `W_edge = 3` severe edge steps).

## Expanded Synthetic Stress Matrix (`AWB_STRESS_SCENARIOS`)

Each scenario generates `HR_GRID = (60, 72, 84, 96, 114, 138)` BPM × `10` deterministic seeds = **`60` windows** (`1,200` windows per pipeline across 20 scenarios). All streams use deterministic per-`(scenario, bpm, seed)` RNG seeds independent of execution order.

| Family | ID | Scenario | Truth | Target Mechanism |
| --- | --- | --- | --- | --- |
| **A. Periodic AWB Hunting** | A01 | `hunt_nopulse_b4_fast` | No pulse | Exact `b4` regime: periodic 2.5–5.5% opposite R/B steps at 1.15–1.75 Hz (1-frame jumps) + per-ROI drift (`amp=3.0`, `σ=0.45`) |
| | A02 | `hunt_nopulse_ramped` | No pulse | Periodic 2.5–6.0% R/B hunting at 1.0–1.8 Hz with **2–4 frame smooth ramps** (67–133 ms transitions) + per-ROI drift (`σ=0.45`) |
| | A03 | `hunt_nopulse_wideband` | No pulse | Wide-band periodic 2.5–6.0% R/B hunting spanning 0.75–1.15 Hz & 1.75–2.30 Hz (1–3 frame ramps) + per-ROI drift (`σ=0.50`) |
| | A04 | `hunt_with_pulse_decoy` | True pulse | True cardiac pulse corrupted by 3.0–6.0% R/B periodic hunting at a decoy frequency `>= 20 BPM` away + per-ROI drift (`σ=0.40`) |
| **B. Single AWB Steps (3–20%)** | B01 | `single_awb_mild_3_8_pulse` | True pulse | Single mid-window 3–8% R/B step (1–5 frame ramp) + independent per-ROI drift (`amp=2.8`, `σ=0.35`) |
| | B02 | `single_awb_severe_10_20_pulse` | True pulse | Single mid-window 10–20% R/B (±2–4% G) step (1–8 frame ramp) + independent per-ROI drift (`amp=2.8`, `σ=0.35`) |
| | B03 | `single_awb_edge_margin` | True pulse | Single 5–15% R/B step (1–3 frame ramp) near window edge (`t in [0.15, 0.70] s` or `[19.30, 19.85] s`) + per-ROI drift |
| | B04 | `single_awb_nopulse_3_20` | No pulse | No cardiac pulse; single abrupt 3–20% R/B step + correlated flicker + per-ROI drift (`σ=0.35`) |
| **C. Slow Skin Perfusion / Flushing** | C01 | `flush_slow_perfusion` | True pulse | Genuine smooth physiological flushing: 4–8% smooth cosine/logistic G drop over 8–16 s (cheek-weighted `[0.6, 1.15, 1.2]`) + mild ROI drift (`σ=0.35`) |
| | C02 | `flush_fast_ambient_ramp` | True pulse | Faster smooth ambient/blush ramp: 5–10% smooth cosine/linear R/B ramp over 1.8–3.5 s across all 3 ROIs (`σ=0.40`) |
| **D. White Noise Clean Pulse (`σ=0.5–1.5`)** | D01 | `noise_clean_sigma_050` | True pulse | Clean 30 fps pulse (`pulse_scale=1.0`) + white sensor noise `σ=0.50` |
| | D02 | `noise_clean_sigma_065` | True pulse | Clean 30 fps pulse (`pulse_scale=1.0`) + white sensor noise `σ=0.65` |
| | D03 | `noise_clean_sigma_085` | True pulse | Clean 30 fps pulse (`pulse_scale=1.0`) + white sensor noise `σ=0.85` |
| | D04 | `noise_clean_sigma_100` | True pulse | Clean 30 fps pulse (`pulse_scale=1.0`) + white sensor noise `σ=1.00` |
| | D05 | `noise_clean_sigma_150` | True pulse | Extreme dim-sensor white noise `σ=1.50` (`pulse_scale=1.0`, clean 30 fps, zero AWB steps) |
| **E. Low-SNR & VFR + AWB Composite** | E01 | `low_snr_vfr_clean` | True pulse | Low-SNR clean pulse (`pulse_scale=0.55`, `σ=0.65`, 18–30 fps VFR drift — reproduces `b1_low_snr_vfr_18_30`) |
| | E02 | `vfr_plus_awb_hunting_nopulse` | No pulse | Composite: 18–30 fps VFR + ±10 ms jitter + BT.709→601 + periodic 2.5–5.5% R/B hunting (1–3 frame ramps) + per-ROI drift |
| | E03 | `vfr_plus_awb_step_pulse` | True pulse | Composite: 18–30 fps VFR + ±10 ms jitter + BT.709→601 + 1–2 AWB steps (5–15% R/B) + per-ROI drift |
| **F. Clean & Single-ROI Controls** | F01 | `control_clean_30fps` | True pulse | Ideal clean 30 fps pulse (`σ=0.25`, zero AWB steps) |
| | F02 | `single_roi_glitch_clean` | True pulse | Clean 30 fps pulse (`σ=0.30`) with sudden 6–12% hair/shadow step restricted to **1 of 3 ROIs** |

## Pre-Registered Hypotheses & Falsifiable Predictions

- **H1 (Baseline Hunting Vulnerability & 1-Sample Noise Failure):** `mac_linear` suffers nonzero FAR (`>= 10%` on `hunt_nopulse_b4_fast`, and nonzero pooled FAR across the 4 no-pulse hunting scenarios `A01, A02, A03, E02`). `awb_proto_1sample` closes `hunt_nopulse_b4_fast` to `0.0%` FAR, **but** suffers `> 10%` false `awb_step` abstention on pooled `sigma = 0.65–1.00` noisy clean streams (`D02, D03, D04`, approaching `~90–100%` at `sigma = 1.00`) and nonzero false abstentions on `low_snr_vfr_clean` (`E01`) and `flush_fast_ambient_ramp` (`C02`).
- **H2 (Ramped Hunting Discriminator):** On `hunt_nopulse_ramped` (`A02`, 2–4 frame smooth hunting ramps), all 5 smoothed window detectors (`W = 6–7`) achieve `0.0%` FAR, whereas `awb_proto_1sample` either degrades or relies narrowly on peak per-frame ramp slope.
- **H3 (Noise-Floor Separation at `sigma = 0.65–1.00` and `sigma = 1.50`):** All 5 smoothed detectors reduce `sigma = 0.65–1.00` pooled false abstention from `awb_proto_1sample`'s high failure rate to `<= 1.0%` (`<= 1/180` windows). On extreme `sigma = 1.50` (`D05`), fixed-threshold guards (`awb_median_short`, `awb_trimmed_ramp`, `awb_dual_scale_box`) begin to false-trigger (`> 2%`), whereas MAD noise-adaptive guards (`awb_multi_roi_coherent`, `awb_hunting_tiered`) maintain `<= 1.0%` false abstention even at `sigma = 1.50` AND `0.0%` on `low_snr_vfr_clean` (`E01`).
- **H4 (Step-vs-Ramp Flushing Preservation):** On `flush_slow_perfusion` (`C01`) and `flush_fast_ambient_ramp` (`C02`), ramp-cancelling guards (`awb_trimmed_ramp`, `awb_dual_scale_box`, `awb_multi_roi_coherent`, `awb_hunting_tiered`) achieve `<= 1.0%` false `awb_step` abstention (zero coverage loss vs `mac_linear`), whereas `awb_proto_1sample` (and potentially `awb_median_short` on fast ramps) false-triggers on `C02`.
- **H5 (Multi-ROI Coherence):** On `single_roi_glitch_clean` (`F02`), every guard enforcing `min_agree >= 2` produces `0.0%` false `awb_step` abstention.
- **H6 (Single Mild Step vs Hunting Trade-off):** On `single_awb_nopulse_3_20` (`B04`), `mac_linear` already achieves `<= 2%` FAR (a single non-periodic step lacks narrowband cardiac power), while on `single_awb_mild_3_8_pulse` (`B01`), single-step guards abstain (`~100%` rejected) whereas `awb_hunting_tiered` preserves strong-pulse recovery (within `<= 5 pp` of `mac_linear`'s within-5-BPM rate) while STILL achieving `0.0%` FAR across all 240 periodic hunting windows (`A01, A02, A03, E02`), `<= 2%` bad-accept on `hunt_with_pulse_decoy` (`A04`), and `100%` rejection of `single_awb_severe_10_20_pulse` (`B02`).
- **H7 (CPU Latency Ranking):** O(T) cumsum detectors (`awb_dual_scale_box`, `awb_multi_roi_coherent`, `awb_hunting_tiered`) execute with `< 0.50 ms` total preprocessing CPU p50 (`< 1.0 ms` p95), faster than sorting-based sliding median/trimmed-mean detectors (`awb_median_short`, `awb_trimmed_ramp`), while all smoothed candidates remain under `< 1.0 ms` p50 preprocessing CPU.

## Pre-Registered Pass/Fail Criteria for Integration Recommendation

A candidate smoothed AWB guard **PASSES** for future `mac_app` / `macpulse` integration recommendation only if **ALL** of the following hold on the locked benchmark:

1. **Zero Periodic AWB Hunting FAR:** **`0.0%` (`0/240`)** false-accept rate across ALL four no-pulse periodic AWB hunting scenarios (`hunt_nopulse_b4_fast`, `hunt_nopulse_ramped`, `hunt_nopulse_wideband`, `vfr_plus_awb_hunting_nopulse`), on both the primary `synthetic_ranker_weights()` and the secondary balanced multichannel ranker, AND `<= 2.0%` bad-accept rate on `hunt_with_pulse_decoy` (`A04`).
2. **Noisy Clean False-Abstention Cap:** **`<= 1.0%`** AWB-guard false-abstention rate (`awb_step` trigger rate) pooled across `sigma = 0.65–1.00` clean pulse streams (`noise_clean_sigma_065`, `noise_clean_sigma_085`, `noise_clean_sigma_100` — i.e., `<= 1/180` windows), AND `<= 1.7%` (`<= 1/60`) on `low_snr_vfr_clean` (`E01`) and `noise_clean_sigma_050` (`D01`).
3. **Clean, Flushing, and Single-ROI Preservation:** `0.0%` AWB false-abstention on `control_clean_30fps` (`F01`) and `single_roi_glitch_clean` (`F02`), `<= 1.7%` (`<= 1/60`) AWB false-abstention on `flush_slow_perfusion` (`C01`) and `flush_fast_ambient_ramp` (`C02`), `0.00 BPM` MAE regression and `<= 1.0 pp` within-5-BPM regression vs `mac_linear` on clean/flushing/noisy controls.
4. **Severe Single-Step Safety:** `0.0%` bad-accept rate on `single_awb_severe_10_20_pulse` (`B02`) and `vfr_plus_awb_step_pulse` (`E03`), and `<= 1.7%` FAR on `single_awb_nopulse_3_20` (`B04`).
5. **Latency Budget:** GC-isolated preprocessing CPU latency `p50 < 1.0 ms` and `p95 < 2.0 ms` per window.

Among passing candidates, preference goes to the candidate that also minimizes `sigma = 1.50` (`D05`) false-abstention rate, preserves the highest clean/mild-step coverage, and achieves the lowest CPU latency and simplest pure-NumPy implementation for `macpulse/features.py`.

---

## Pre-Registered Iteration 2 Refinement (Locked Prior to V2 Execution)

### Iteration 1 Diagnostic Summary (from `awb_results.json`)

Iteration 1 evaluated all 7 locked pipelines prospectively across 20 scenarios (`1,200` windows/pipeline). None of the 6 non-baseline pipelines passed all 5 gates simultaneously, and the failures cleanly separated every design factor:
1. **`awb_proto_1sample` (Item 394 comparator):** Closed hunting FAR (`0/240`), but failed noisy clean false abstention catastrophically (`171/180 = 95.0%` on `σ = 0.65–1.00`, `100.0%` on `σ = 1.50`) and fast ambient ramps (`60/60 = 100%`).
2. **Fixed-threshold smoothed guards (`awb_median_short`, `awb_trimmed_ramp`, `awb_dual_scale_box`):** Closed hunting FAR (`0/240`), improved `σ = 0.65–1.00` drastically (`1.7%`, `0.0%`, `0.6%`), **but** all three broke down under extreme dim-room noise `σ = 1.50` (`91.7%`, `83.3%`, `88.3%` false abstention). `awb_trimmed_ramp` hit `0.0%` false abstention on `σ = 0.65–1.00` and `0.0%` on flushing ramps, but exceeded the `< 1.0 ms` CPU p50 budget (`1.296 ms`) due to sliding window sorts.
3. **VFR-safe MAD noise-adaptive multi-ROI coherent guard (`awb_multi_roi_coherent`):** Achieved **`0/240` (`0.0%`) hunting FAR**, **`0/180` (`0.0%`) `σ = 0.65–1.00` false abstention**, **`0/60` (`0.0%`) `σ = 1.50` false abstention**, **`0/60` (`0.0%`) `low_snr_vfr_clean`**, **`0/60` (`0.0%`) `single_roi_glitch_clean`**, and **`0/60` (`0.0%`) `single_awb_nopulse_3_20` FAR**, failing only two isolated, diagnosed engineering points:
   - **Scale width on short smooth ramps:** All `9/60` triggers on `flush_fast_ambient_ramp` (`1.8–3.5 s` raised-cosine) came exclusively from `W_med = 18` (`0.60 s`, total flanking span `2.4 s` exceeding the `1.8 s` ramp duration), while `W_short = 6` (`0.20 s`) had **`0/60`** triggers.
   - **Unvectorized CPU overhead (`1.939 ms` p50):** Calling `np.sort` twice per channel/scale/tier (`44` sorts per window) and `np.median` separately per channel dominated runtime.
4. **Tiered hunting-only guard (`awb_hunting_tiered`):** Tolerating mild single steps allowed `1/60` (`1.7%`) FAR on `single_awb_nopulse_3_20` (where `mac_linear` had `3.3%`), and `W_med = 18`'s broad plateau caused `44/60` double-peak triggers on single mild steps (`min_sep = 8`), showing single coherent multi-ROI AWB steps should be rejected directly rather than tiered by peak count.

### Locked Iteration 2 Candidates & Held-Out Out-of-Sample Validation

Two vectorized refinements of `awb_multi_roi_coherent` are locked prior to implementation and execution, using a single stacked `(600, 4, 3)` `np.cumsum`, stacked `max(lag1, lag2)` MAD, and zero `np.sort` calls:

1. **`awb_coherent_v2_dual`** (Vectorized dual-scale multi-ROI coherent + MAD + ramp cancellation):
   - Replaces `W_med = 18` (`2.4 s` flanking span) with **`W_med = 10`** (`0.333 s`, `1.33 s` flanking span `< 1.8 s` ramp; analytical peak residual on `1.8 s` 10% raised-cosine `0.0092 << 0.032`).
   - Exact locked scales & thresholds (`z_3roi >= 3.8` OR `z_2roi >= 4.6`):
     - `W_short = 6` (`0.20 s`): `rg_bg = 0.022`, `rb = 0.035`, `luma = 0.035`.
     - `W_med = 10` (`0.333 s`): `rg_bg = 0.020`, `rb = 0.032`, `luma = 0.030`.
     - `W_edge = 3` (`[3..6]` and `[594..597]`): `rg_bg = 0.040`, `rb = 0.065`.
2. **`awb_coherent_v2_single`** (Simpler single-scale ablation):
   - Identical vectorized multi-ROI coherent + MAD + ramp-cancellation core, using **only** `W = 7` (`0.233 s`, `rg_bg = 0.022`, `rb = 0.035`, `luma = 0.035`) + `W_edge = 3` (`rg_bg = 0.040`, `rb = 0.065`), `z_3roi >= 3.8` OR `z_2roi >= 4.6`.

### Prospective Validation & Falsifiable Predictions (V2)

Both V2 candidates are evaluated against `mac_linear` on:
1. The exact locked 20-scenario Iteration 1 dataset (`seeds 0..9`, `1,200` windows/pipeline),
2. A **brand-new held-out out-of-sample split** (`seeds 100..119`, `120` windows/scenario = `2,400` unseen windows/pipeline across all 20 scenarios, including `480` unseen periodic AWB hunting windows and `360` unseen `σ = 0.65–1.00` noisy clean windows), and
3. Item 394's exact `b1_low_snr_vfr_18_30` and `b4_neg_awb_hunting_roi_drift` generators (`60` windows each, directly reproducing `mac_linear`'s `13.3%` FAR and `awb_guard_linear`'s `3/60` false abstentions).

**Pre-registered V2 Predictions:**
- **V2-P1:** Both `awb_coherent_v2_dual` and `awb_coherent_v2_single` pass **all 5** pre-registered pass/fail gates on BOTH the primary split (`seeds 0..9`) and the held-out unseen split (`seeds 100..119`), with `0.0%` FAR on all periodic hunting (`0/240` primary, `0/480` held-out, `0/60` Item 394 `b4`) and `<= 1.0%` false abstention on `σ = 0.65–1.00`, `σ = 1.50`, `low_snr_vfr_clean` (`b1`), and `flush_fast_ambient_ramp`.
- **V2-P2:** Stacked vectorization + branchless quorum reduces preprocessing CPU p50 from `1.939 ms` to `< 0.55 ms` (`p95 < 0.85 ms`) for `awb_coherent_v2_dual` and `< 0.45 ms` (`p95 < 0.70 ms`) for `awb_coherent_v2_single` (at most `+0.35 ms` over `mac_linear`).
- **V2-P3:** Comparing `awb_coherent_v2_dual` vs `awb_coherent_v2_single` reveals whether single-scale `W = 7` sacrifices any detection rate on ramped/wideband hunting or 5–8 frame single steps (`single_awb_mild_3_8_pulse`, `single_awb_severe_10_20_pulse`) relative to dual-scale `W = 6, 10`.

