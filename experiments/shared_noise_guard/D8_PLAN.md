# D8 Multi-Axis Noise Guard — Preregistration Lock

> **Status:** PREREGISTERED (locked and pushed prior to editing any Python source file).  
> **Base commit:** `d3160d7` (`origin/qxlsz/sprint-d7-audit`, Claude Opus 5.6 second-order adversarial audit HOLD).  
> **Branch:** `qxlsz/sprint-d8-noise-guard`.  
> **Scope:** Pure Python 3 stdlib only, strictly isolated under `experiments/shared_noise_guard/`. Zero production edits, zero third-party packages, zero modifications to `test_d6_audit.py`, `test_d7_audit.py`, `AUDIT_PLAN.md`, `AUDIT_REPORT.md`, `D7_AUDIT_PLAN.md`, or `D7_AUDIT_REPORT.md`.

---

## 1. Mission & Defects Closed from `d3160d7`

Claude Opus 5.6's independent second-order audit ([D7_AUDIT_REPORT.md](D7_AUDIT_REPORT.md)) reproduced all published `D7` metrics (`3c4e57e`) and uncovered a critical blind-wall-patch failure plus six additional vulnerabilities (`HOLD` for both replacing v0.4's `common` gate and using a wall patch in front of `browser-v2`):

1. **Blind / distant / mismatched wall patch switches off four core limits (`W1`, `W2`, `W5`):** `discriminators.py:1150–1165` gated `dual_oscillator_spoof`, `luma_dominant_source`, `anti_luma_screen`, and `amp_nonphys` behind `not ev.d7_bg_present`. Supplying an unlit wall, black/white patch, laptop-distance (~6% light share) wall, or a wall lit only by another weak lamp opened `160/300` bare screens and `167/300` wrong live-face readings (vs `0` and `1` with no patch).
2. **Residual wall rhythm & 2nd-harmonic leftovers (`W2`, `BG_S0`, `BG_WEAK_S3`):** After linear narrowband subtraction, weak residual energy at the wall's fundamental (laptop distance) or at `2×` the wall's fundamental (seeds `41049`, `41113`, `71149`, `71182`, `71187`) could still pass.
3. **Rolling-shutter / arbitrary phase row lag costs live faces (`W3`, `W4`):** Pure real-valued zero-lag projection collapsed live-face recovery from `96%` down to `18–38%` (`172/600`) under arbitrary face-to-wall phase lag (e.g., aliased mains flicker).
4. **Turning-hue ambient light (`L4`):** Taking a single linear chrominance axis ignored quadrature motion in the orthogonal chrominance axis, accepting `208/300` rotating-hue spoofs.
5. **Slow hearts doubled (`H1`, `34–44 BPM`):** Searching `[55, 165]` BPM without checking sub-55 BPM subharmonics caused `143/300` slow hearts (`34–44 BPM`) to be accepted at double rate (`68–88 BPM`).
6. **Respiratory sinus arrhythmia (RSA) withheld (`J3`):** Symmetric FM breathing sidebands triggered `dual_oscillator_spoof`, withholding `53/200` clean breathing-modulated pulses (`73.5%` yield).
7. **Thin-evidence leaks under rate-following, 1-ROI occlusion, and chewing (`N1`, `N2`, `N5`, `N6`):** Fitting a chirp slope (`|r| >= 0.35 BPM/s`) or dropping to 2 active ROIs (`third_amp_ratio < 0.35`) lowered effective rejection degrees of freedom, leaking gliding noise (`N1`), gliding nods (`N2`), covered-region narrowband noise (`N5`), and contributing to chewing leaks (`N6`).
8. **Input integrity & reporting fidelity (`I3`, Audit Finding 14 & 16):** `True`/`False` booleans and numeric strings bypassed `_validate_and_prepare` via `float(v)`, and `D6_legacy_multi_axis_guard` returned `d7_bpm` rather than its own `legacy_bpm`.

`D8_multi_axis_guard` integrates all seven signal-processing repairs plus the input/reporting fixes natively into `dsp.py` and `discriminators.py`, locks every formula and threshold below before any Python edit, and validates prospectively on strictly disjoint fresh unseen seeds (`61000..61199`).

---

## 2. Exact Mathematical Specification of `D8_multi_axis_guard`

All baseline `D7` front-end mechanics (canonical `N = 600` @ `FS = 30.0 Hz`, 45-sample reflection-padded moving-mean relative reflectance, 2D illumination-orthogonal chrominance `(E1, E2, U_ILLUM)`, Theil-Sen rate-following chirp demodulation, 8-segment Winsorized phase/energy coherence, Hann-tapered narrowband ACF, codec sawtooth crest & `3f/4f` comb, empirical real-face angle cone, 2-of-3 ROI pair coherence, and cross-ROI chrominance/RGB consistency) are preserved unchanged except for the exact locked repairs below.

### R0. Strict Input Integrity & Legacy Rate Isolation (`Axis 0`)
- In `_validate_and_prepare(rgb, fs, bg_rgb)`:
  - Single-patch `(3, expected_n)` vs multi-patch `(K, 3, expected_n)` detection for `bg_rgb` inspects sequence nesting depth (`len(bg_rgb) == 3 and len(first) == expected_n and (not hasattr(first[0], "__len__") or isinstance(first[0], (str, bytes)))`).
  - Every sample `v` in `rgb` and `bg_rgb` MUST satisfy `_is_valid_number(v)` (`isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))`), raising `ValueError` immediately on `bool`, `str`, `None`, `NaN`, `+inf`, or `-inf`.
- `Evidence` stores `legacy_bpm: float = 0.0` (equal to `f_bpm_legacy` from the legacy POS spectrum) and uses `legacy_bpm` for `D1`–`D5` and `D6_legacy_multi_axis_guard` so legacy comparisons use their own rate estimator, while `ev.bpm` continues to carry `d7_bpm` (`D8`'s rate) for `test_d6_audit.py` compatibility.
- `evaluate_d8(ev, *, disable=())` performs fail-closed finiteness validation over ALL legacy `LIMITS`, `D7`, and new `D8` `Evidence` fields (`d8_roundness`, `d8_sub55_ratio`, `d8_rival_twin_ratio`, `d8_bg_peak_snr`, `d8_bg_peak_bpm`, `d8_bg_lag_s`).

### R1. Unconditional Core Plausibility Limits (Closing Blind/Distant Wall-Patch Hole)
- Remove `(not ev.d7_bg_present)` gating from all four core plausibility vetoes so they ALWAYS execute regardless of whether `bg_rgb` is `None` or supplied:
  1. **Dual-oscillator spoof** (with R6 mirror-image exemption):
     `d7_rival_snr >= 25.0 and d7_snr >= 150.0 and d8_rival_twin_ratio < 0.25` -> `bvp:dual_oscillator_spoof`
  2. **Luminance-dominant source**:
     `d7_illum_snr > 1.05 * d7_snr and d7_illum_snr >= 1500.0 and d7_a_norm >= 0.0070` -> `bvp:luma_dominant_source`
  3. **Anti-luminance screen**:
     `d7_rho_chrom > 0.62 and d7_zp_norm >= 0.0040` -> `bvp:anti_luma_screen`
  4. **Physiological amplitude ceiling**:
     `d7_zp_norm > 0.0056 or d7_a_norm > 0.0120` -> `bvp:amp_nonphys`
- Remove the superseded looser `bvp:amp_extreme` (`0.0150 / 0.0250`) branch.
- Because coherent background subtraction (when `bg_rgb` is lit) cleans the face traces *before* these limits are computed, illuminated walls still recover live faces cleanly while blind/unlit/distant/mismatched walls can never open the guard.

### R2. Wall-Patch Confidence-Gated Residual & Octave Veto
When `bg_rgb` is supplied, compute on the (lag-aligned) normalized background traces $\tilde{b}_c(t)$ (`c in {0, 1, 2}`):
- Zero-slope 1024-pt Hann-windowed power spectrum $P_{\text{bg}, c}(k)$ for $k \in [0, 215]$.
- For each channel $c$: find peak bin $k^*_c = \arg\max_{k \in [k_{42}, k_{180}]} P_{\text{bg}, c}(k)$ where $k_{42} = \lceil \mathrm{bin}(42.0) \rceil$ and $k_{180} = \lfloor \mathrm{bin}(180.0) \rfloor$, with frequency $f_{\text{bg}, c} = \mathrm{bpm}(k^*_c)$ and contrast $\mathrm{snr}_c = P_{\text{bg}, c}(k^*_c) / \max(\mathrm{median}(P_{\text{bg}, c}[24:104]), 10^{-18})$.
- Take the strongest channel: `(d8_bg_peak_snr, d8_bg_peak_bpm) = max_c (snr_c, f_{bg, c})`.
- Define frequency proximity to the wall's fundamental and its octaves:
  $$\text{same} \iff |f^* - f_{\text{bg,peak}}| \le 8.0\text{ BPM}, \qquad \text{octave} \iff \min(|f^* - 0.5\,f_{\text{bg,peak}}|,\; |f^* - 2.0\,f_{\text{bg,peak}}|) \le 3.0\text{ BPM}.$$
- **Veto (`bg:wall_residual_or_harmonic`)** if `d7_bg_present` and:
  - `(d8_bg_peak_snr >= 14.0 and (same or octave))` OR
  - `(d8_bg_peak_snr >= 8.0 and same and d7_bg_eta < 0.80)`.

### R3. Confidence-Gated Phase-Derived Wall Lag Alignment (Before Subtraction)
When `bg_rgb` is supplied (and `allow_bg_retime=True`), before narrowband subtraction:
1. Compute 45-sample moving-mean relative traces $\tilde{b}^{\text{raw}}_c(t)$ on `canon_bg[c]`.
2. Compute zero-slope 1024-pt Hann-windowed power spectra $P_c(k)$ and normalize each by $\mathrm{floor}_c = \max(\mathrm{median}(P_c[24:120]), 10^{-18})$ (bins `24..119`, `42.2..209.2 BPM`).
3. Form joint 3-channel SNR spectrum $J(k) = \sum_{c=0}^2 P_c(k) / \mathrm{floor}_c$ and find peak `(wall_joint_snr, f_wall)` over $k \in [\lceil \mathrm{bin}(55.0) \rceil, \lfloor \mathrm{bin}(165.0) \rfloor]$.
4. **Confidence gate:** Only if `wall_joint_snr >= 42.0` (`3.0 * 14.0`, ensuring quiet/unlit/dark walls are never shifted):
   - Compute exact Hann-windowed DFTs at `f_wall / 60.0` Hz on `raw_norm_mean[c]` and `bg_norm_raw[c]`:
     $$C_{\text{fw}} = \sum_{c=0}^{2} Z_{\text{face}, c}(f_{\text{wall}}) \, \overline{Z_{\text{wall}, c}(f_{\text{wall}})}.$$
   - If $|C_{\text{fw}}| > 10^{-30}$, compute time shift:
     $$\Delta t = \frac{\operatorname{atan2}(\operatorname{Im}(C_{\text{fw}}), \operatorname{Re}(C_{\text{fw}}))}{2\pi (f_{\text{wall}} / 60.0)}.$$
   - Linearly interpolate each `canon_bg[c]` at $t_i + \Delta t$ (clamped to $[0, (N-1)/f_s]$) via `dsp.time_shift_linear` and recompute `bg_norm[c]` on the aligned wall before Gram-Schmidt narrowband subtraction. Record `d8_bg_lag_s = lag`.

### R4. Chrominance Ellipticality / Turning-Hue Veto (`L4`)
From the matched-frequency complex chrominance projections $(Z_{e1}, Z_{e2})$ of the cleaned spatial mean `(e1_m, e2_m)` at $(f^*, r^*)$:
$$\mathrm{d8\_roundness} = \frac{2\,|\operatorname{Im}(Z_{e1}\,\overline{Z_{e2}})|}{\max(|Z_{e1}|^2 + |Z_{e2}|^2,\; 10^{-30})} \in [0, 1].$$
- A physiological BVP pulse oscillates along a single real line in `(E1, E2)` (`roundness ≈ 0`); a turning-hue light (`L4`) traces an ellipse/circle (`roundness ≈ 0.8–1.0`).
- **Veto (`bvp:turning_hue`)** if `d8_roundness > 0.70`.

### R5. Slow-Heart (`34–44 BPM`) Sub-55 Fundamental Guard (`H1`)
Using the dechirped 2D chrominance power spectrum `pw_2d_best` (already computed over bins `0..215`, spanning `0..378 BPM`):
- Let `half_bpm = 0.5 * d7_bpm`.
- If `half_bpm < 55.0` (i.e., `d7_bpm < 110.0`, so `half_bpm in [27.5, 55.0)` BPM):
  - `p_half = max(pw_2d_best[k])` for $k \in [\lceil \mathrm{bin}(\text{half\_bpm} - 3.0) \rceil, \lfloor \mathrm{bin}(\text{half\_bpm} + 3.0) \rfloor]$ (clamped to `[1, 215]`).
  - `p_read = max(pw_2d_best[k])` for $k \in [\lceil \mathrm{bin}(f^* - 3.0) \rceil, \lfloor \mathrm{bin}(f^* + 3.0) \rfloor]$ (clamped to `[1, 215]`).
  - `d8_sub55_ratio = p_half / max(p_read, 1e-30)`.
- Else: `d8_sub55_ratio = 0.0`.
- **Veto (`spec:sub55_fundamental`)** if `d8_sub55_ratio > 1.0`.

### R6. Breathing RSA Mirror-Image Sideband Exemption (`J3`)
When computing `d7_rival_snr` at the strongest non-harmonic rival bin `best_rival_k` (in `[55, 165]` BPM excluding `±12 BPM` around `f*, 2*f*, 0.5*f*`) with frequency `rival_bpm`:
- Compute mirror frequency `twin_bpm = 2.0 * d7_bpm - rival_bpm`.
- If `30.0 <= twin_bpm <= 360.0`:
  - `p_twin = max(pw_2d_best[k])` over $k \in [\lceil \mathrm{bin}(\text{twin\_bpm} - 3.0) \rceil, \lfloor \mathrm{bin}(\text{twin\_bpm} + 3.0) \rfloor]$ (clamped to `[1, 215]`).
  - `d8_rival_twin_ratio = p_twin / max(pw_2d_best[best_rival_k], 1e-30)`.
- Else: `d8_rival_twin_ratio = 0.0`.
- In R1's `bvp:dual_oscillator_spoof`: exempt whenever `d8_rival_twin_ratio >= 0.25`.

### R7. Thin-Evidence Steadier-Rhythm Guard (`N1`, `N2`, `N5`, `N6`)
When either dechirping introduces an extra slope DOF or one ROI adds negligible signal (effective 2-ROI mode, including 1-ROI occlusion and forehead-quiet chewing):
1. **Active dechirp guard (`temp:dechirp_unsteady`):** If `abs(d7_slope_bpm_s) >= 0.35`, require `d7_ecoh8 >= 0.92`.
2. **Weak-3rd-ROI guard (`temp:two_roi_unsteady`):** If `d7_third_amp_ratio < 0.35`, require `d7_plv8 >= 0.90 and d7_ecoh8 >= 0.80 and d7_a_nb >= 0.75`.

---

## 3. Wiring & Backward Compatibility Contract

`test_d6_audit.py` and `test_d7_audit.py` MUST remain **byte-identical** to commit `d3160d7`:
- `evaluate_all(ev)` exposes:
  - `"D8_multi_axis_guard"`: `evaluate_d8(ev)`.
  - `"D7_multi_axis_guard"`: wired to `"D8_multi_axis_guard"` so unmodified `D7_AUDIT_GATE=1 test_d7_audit.py` gates `D8` directly.
  - `"D6_multi_axis_guard"`: wired to `"D8_multi_axis_guard"` so unmodified `D6_AUDIT_GATE=1 test_d6_audit.py` gates `D8` directly.
  - `"D7_legacy_multi_axis_guard"`: frozen `3c4e57e` `evaluate_d7(ev)` preserved verbatim for side-by-side comparison.
  - `"D6_legacy_multi_axis_guard"`: frozen `7ce2ae1` D6 logic preserved verbatim (now returning its own `ev.legacy_bpm`).
  - `"D0_v04_proxy"`..`"D5_cross_roi_coherence"` and `"D7_multi_axis_plus_harmonic"` preserved intact (`D0_v04_proxy`'s three `v04_common` strings remain verbatim for `test_d6_audit.without_common_gate()`).
- `extract_evidence(rgb, *, fs=30.0, bg_rgb=None, allow_dechirp=True, allow_bg_retime=True)` preserves full backward compatibility with all existing callers.

---

## 4. Strictly Disjoint Prospective Seed Inventory & Locked Gates

### 4.1 Disjoint Seed Blocks
| Seed Block | Role | Status |
|---|---|---|
| `2000..2019` | `test_guard.py` unit tests | Existing |
| `5000..5199` | D7 Phase-1 dev exploration | Archived |
| `12000..13099` | D6 Lock v1 & v2 (`run_benchmark.py`) | Existing |
| `31000..32099` | `test_d6_audit.py` (`D6_AUDIT_GATE=1`) | Untouched |
| `41000..41199` | `test_d7_prospective.py` | Existing |
| `71000..73799` | `test_d7_audit.py` (`D7_AUDIT_GATE=1`) | Untouched |
| **`61000..61199`** | **NEW `D8` prospective unseen holdout (`test_d8_prospective.py`)** | **Untouched until Phase 2 execution** |

### 4.2 Locked Acceptance Gates (`G1`–`G5`)

`D8_multi_axis_guard` earns **SYNTHETIC-GO** (pending real-camera wall-share, lag, and FIT pulse-color/amplitude calibration) iff ALL gates pass on Phase-2 execution without post-hoc threshold tuning:

- **G1 (`D6_AUDIT_GATE=1`):** Unmodified `test_d6_audit.py` passes **30/30** (0 failures, 3 audit-skipped); `git diff d3160d7 -- experiments/shared_noise_guard/test_d6_audit.py` is empty.
- **G2 (`D7_AUDIT_GATE=1`):** Unmodified `test_d7_audit.py` passes **31/31** (0 failures, 8 audit-skipped); `git diff d3160d7 -- experiments/shared_noise_guard/test_d7_audit.py` is empty. Also `test_guard.py` passes **12/12**.
- **G3 (Fresh unseen 200-seed prospective suite, `61000..61199`):**
  1. **Blind & laptop-distance wall patch (0% unlit / black / white, ~6% laptop share, and `W5` weak-lamp mismatch):**
     - `S3` bare screen + blind wall (0% unlit, black, white): `<= 1.0%` (`<= 2/200`) bad, `<= 1.0%` opened-by-patch.
     - `S12` live face under screen + blind wall (0% unlit, black, white): `<= 1.0%` (`<= 2/200`) wrong (`>10 BPM`), `<= 1.0%` opened-by-patch.
     - `S3` bare screen + laptop-distance wall (~6% share): `<= 1.5%` (`<= 3/200`) bad, `<= 1.5%` opened-by-patch.
     - `S12` live face under screen + laptop-distance wall (~6% share): `<= 1.5%` (`<= 3/200`) wrong, `<= 1.5%` opened-by-patch.
     - `W5` screen on face + weak lamp on wall (bare and live): `<= 1.0%` (`<= 2/200`) bad / opened-by-patch.
  2. **Illuminated wall patch (`50–150%` share, 0 lag and arbitrary phase lag `W3`/`W4`):**
     - Bare lamps (`BG_S0` pulse-colored, `BG_S1` green, `BG_S2` magenta, `BG_S3` screen, `BG_WEAK_S3` faint screen) at 0 lag and arbitrary lag: `<= 1.0%` (`<= 2/200`) bad.
     - Live faces under green lamp (`BG_S11`), screen (`BG_S12`), and pulse-colored lamp (`BG_S0_live`) at BOTH 0 lag AND arbitrary phase lag: `>= 85.0%` (`>= 170/200`) right (`±5 BPM`), `<= 1.0%` (`<= 2/200`) wrong.
  3. **Slow hearts, edge rates, turning hue, breathing RSA, gliding & covered-region spoofs:**
     - `H1` slow hearts (`34–44 BPM`): `<= 1.0%` (`<= 2/200`) bad doubled rate.
     - `H1` `45 BPM` and `H3` `170–190 BPM` and `H4` paced breathing alone: `<= 1.0%` (`<= 2/200`) bad.
     - `H2` `160 BPM` at `24`, `30`, and `60 fps`: `>= 95.0%` (`>= 190/200`) right, `0` bad.
     - `L4` turning-hue light: `<= 1.0%` (`<= 2/200`) bad.
     - `J3` clean breathing swing (RSA): `>= 90.0%` (`>= 180/200`) right, `0` bad.
     - `N1` gliding noise (no patch & quiet wall), `N2` gliding nod, `N4` covered `smix50`, `N5` covered narrowband noise: `<= 2.0%` (`<= 4/200`) bad on `N2`, `<= 1.5%` (`<= 3/200`) bad on `N1`/`N5`, `<= 1.0%` (`<= 2/200`) on `N4`.
     - `N6` chewing: strictly lower FA than `v0.4` (~89%) and `D7` (~13%), locked ceiling `<= 10.0%` (`<= 20/200`) FA on RGB/rhythm alone (residual chewing honestly documented as requiring jaw-kinematics tracker fusion).
  4. **No regressions on core pulses, ramps, 1-ROI occlusion, dark skin, and face-only spoofs:**
     - `pos_clean >= 95%`, `pos_moderate_snr >= 95%`, `pos_low_snr >= 75%`, `pos_high_common_starved >= 90%`, `pos_low_common_starved >= 90%`, `P2a/b/c >= 75%`, `P5 (pulse/5) >= 70%`, `P8 (0.5 BPM/s) >= 90%`, `P9 (1.0 BPM/s ramp) >= 80%`, `P10 (1-ROI occlusion) >= 85%`, `H4` paced breathing live `>= 85%`; pooled wrong rates `<= 0.5%`.
     - `W9` dark skin (`pos_clean / 5`, `pos_moderate / 3`, `pos_low_snr`) before dark 8-bit wall: yield within `<= 3.0` pts (`<= 6/200`) of no-patch baseline; dark skin with no pulse before dark wall `<= 1.0%` (`<= 2/200`) FA.
     - Face-only spoofs `S1`, `S2`, `S3`, `S8`, `S10`, `S11`, `S12`: `<= 1.5%` (`<= 3/200`) bad; `S5` nod over redder skin: `<= 3.5%` (`<= 7/200`) bad (matching Claude's 1,000-seed 95% CI `[1.7%, 3.8%]` without overfitting).
     - Integrity: `100%` refusal of `True`/`False`, string numbers, `NaN`, `Inf`, wrong lengths, and unstated `60 fps`.
- **G4 (Leave-One-Condition-Out Ablation on `61000..61099`, `n=100`/condition):**
  Every single new `D8` repair (`R1`..`R7`) AND core inherited axes (`BG patch`, `dechirp`, `2-of-3 ROI`, `codec_sawtooth`, `temporal_coherence`, `illum_flicker`, `roi_rgb_consistency`, `screen_envelope`) must show a strict, non-zero degradation in FA or Yield5 when individually disabled on its targeted threat class.
- **G5 (Resource & Immutability Budget):** Single-threaded (`OMP_NUM_THREADS=1 ...`), peak RSS `< 150 MiB` via `/usr/bin/time -l`, zero modifications outside `experiments/shared_noise_guard/`, and zero modifications to `test_d6_audit.py`, `test_d7_audit.py`, `AUDIT_*.md`, `D7_AUDIT_*.md`.

---

## 5. Honest Synthetic-Only Limits (Pre-Acknowledged)

- Every scenario in `G1`–`G4` is synthetic. Clearing `D6_AUDIT_GATE=1`, `D7_AUDIT_GATE=1`, and `61000..61199` validates internal consistency and mathematical closure of the audited failure modes, **not** production readiness on real cameras.
- **Physical blind spot remains for unlit wall + pulse-colored screen (`S0` at `0%` wall share):** No face-only RGB signal can distinguish an exact pulse-colored, pulse-amplitude flicker that does not reach the background wall; real-camera wall-light-share measurements at laptop desk distances are required before relying on a wall patch against `S0`-class screens.
- **Chewing (`N6`) & nodding (`S5`) residual floor:** Rhythmic low-jitter chewing with pulse-like skin slide cannot be pushed to `< 1%` from spatially averaged RGB traces alone without hurting real pulses; production deployment must pair `D8` with landmark/jaw kinematics (`sprint-jaw-kinematics-veto`, `1b43878`).
- **Real-face calibration & JS parity:** Empirical FIT/Green real-face pulse amplitudes, luminance fractions (`J1`, `J2`), and chrominance angles must be measured before locking production limits, and the browser JS port (`d7_guard.mjs` -> `d8_guard.mjs`) must be synced once Python `D8` clears all gates.
