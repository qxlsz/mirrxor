# D7 Multi-Axis Noise Guard with Background Patch — Preregistration Lock

> **Status:** PREREGISTERED (locked and pushed prior to editing any Python source file).  
> **Base commit:** `382ef87` (`origin/qxlsz/sprint-d6-noise-audit`, Claude Opus 5.6 adversarial audit HOLD).  
> **Branch:** `qxlsz/sprint-d7-noise-guard`.  
> **Scope:** Pure Python stdlib only, isolated under `experiments/shared_noise_guard/`. Zero production edits, zero third-party packages, zero modifications to `test_d6_audit.py`, `AUDIT_PLAN.md`, or `AUDIT_REPORT.md`.

---

## 1. Mission & Defects Addressed from `382ef87`

Claude Opus 5.6's independent audit (`AUDIT_REPORT.md`) issued a **HOLD** on `D6_multi_axis_guard` (`7ce2ae1`) and locked 30 regression tests in `experiments/shared_noise_guard/test_d6_audit.py` gated by `D6_AUDIT_GATE=1` (17 failing on `382ef87`). `D7_multi_axis_guard` resolves every structural defect from first-principles signal processing:

1. **Ambient lamp & screen spoofs (`S1`, `S2`, `S3`, `S11`, `S12`, plus pulse-colored `S0` and `WEAK_LIGHT`):**
   - **Primary physical defense:** Non-skin background-patch (`bg_rgb`) Wiener-regularized per-channel coherent subtraction + narrowband background-coherence veto. Cancels ambient light of *any* color, angle, or amplitude (including `S0` exact pulse-colored light and pulse-strength `WEAK_LIGHT`) and recovers the live face's true heart rate on `S11`/`S12`.
   - **Face-only defense-in-depth (active when `bg_rgb=None`, e.g., unmodified `test_d6_audit.py`):** Luminance-SNR-conditioned chrominance floor (rejecting narrowband luminance-dominated `S1`, `S2`, `S11`, `neg_periodic_illum`), opposite-sign anti-luminance screen veto, empirical real-face chrominance angle cone, and physiological narrowband amplitude ceiling.
2. **Real-face pulse color starvation (`P1`, `P2a/b/c`, `P3`):**
   - Replaces single-axis POS (`s + alpha * d`, which cancels pulses near `135°`) with an illumination-orthogonal **2D chrominance front-end** `(E1, E2)` matched to the dominant narrowband chrominance vector, eliminating the `115°–135°` blind spot.
   - Replaces D6's unmeasured narrow `21° ± 35°` `cos_bvp2` gate and brightness-phase-sensitive `cos_bvp3` gate with an empirically grounded real-face cone (`[-15°, +145°]` mod `180°`, spanning the author box `21°`, optical model `-6°..51°`, POS `57°`, and Kaur et al. 2026 `97°..116°`) and phase-invariant `rho_chrom`.
3. **Physiological heart-rate ramps & weak-pulse starvation (`P5`, `P8`, `P9`, `F1`, `F2`, `F4`, `S10`, `neg_block_shuffle_pulse`):**
   - Replaces static `a_long` (which collapses to `0` at `1.0 BPM/s` and starves `pulse / 5` via 0–5 Hz wideband noise) with **rate-following chirp demodulation** (Theil-Sen median slope across 5 overlapping 10 s sub-windows, bounded to `[-1.2, +1.2] BPM/s`), **8-segment disjoint phase & energy coherence (`plv8`, `ecoh8`)**, rate-tracked sub-window agreement (`sub_agree`, `sub_snr_2nd`), and **dechirped narrowband (`±45 BPM`) multi-cycle autocorrelation (`a_nb`) across lags `3.0–7.5 s`**.
4. **Periodic codec keyframe pumping (`S8`):**
   - Adds a quarter-median frame-to-frame jump crest factor (`max_q_crest` across R, G, B, E1, E2; immune to isolated 2 s movement bursts in `P7`) plus high-SNR chrominance 3rd+4th harmonic comb ratio (`h34_m`).
5. **Single-ROI occlusion & head-nod chromatic mismatch (`P10`, `S5`, `neg_roi_phase_scrambled`):**
   - Replaces 3-ROI average `c_roi >= 0.70` (mathematically capped at `0.667` when 1 ROI is occluded) with **best 2-of-3 ROI pair coherence** (`c_pair`, `min_pair_snr`), paired with an **active 3rd-ROI anti-phase veto** (rejecting `neg_roi_phase_scrambled` even at `96°` step while gracefully ignoring low-SNR occluded ROIs in `P10`) and **per-ROI chrominance & 3D-RGB direction consistency** (`min_chrom_cos`, `min_rgb_cos`, rejecting head-nod shading/gloss inversions in `S5`).
6. **Input validation, 60 fps aliasing, and fail-closed NaN handling (`I3`):**
   - Strictly validates `fs` (finite, `[15.0, 120.0] Hz`), cube shape `(3, 3, round(20.0 * fs))`, and finiteness of every sample in `rgb` (and `bg_rgb` if supplied). Unstated 60 fps (1200 frames at default `fs=30.0`), 30 s (900 frames), 10 s (300 frames), 2-ROI, and NaN/Inf inputs raise `ValueError` immediately.
   - When `fs != 30.0` is explicitly supplied (e.g., `fs=60.0`, 1200 frames), applies anti-aliased resampling onto the canonical 600-frame `30.0 Hz` grid and performs fundamental-vs-subharmonic disambiguation (`f*/2` verification) so a 140 BPM pulse at 60 fps is read at `140.0 BPM` rather than aliased to `70.0 BPM`.
   - Every numeric comparison inside `evaluate_all` checks `math.isfinite(...)` across all `Evidence` fields (including all 10 legacy `LIMITS` fields and all `D7` fields) so `NaN` in `Evidence` always fails closed.

---

## 2. Exact Mathematical Specification of `D7_multi_axis_guard`

### 2.1 Input Validation & Frame-Rate Handling (`Axis 0`)
- Signature: `extract_evidence(rgb, *, fs: float = 30.0, bg_rgb=None) -> Evidence`.
- Require `math.isfinite(fs)` and `15.0 <= fs <= 120.0`; `expected_n = int(round(20.0 * fs))`.
- Require `len(rgb) == 3`, and for every `r in {0,1,2}`, `len(rgb[r]) == 3`, and for every `c in {0,1,2}`, `len(rgb[r][c]) == expected_n` with every sample `math.isfinite(v)` and `not isinstance(v, bool)`.
- If `bg_rgb is not None`: accept either `(3, expected_n)` (single patch) or `(K, 3, expected_n)` with `K >= 1` (multi-patch average); validate exact channel/frame counts and finiteness.
- If `abs(fs - 30.0) > 1e-6`: anti-alias resample each channel from `expected_n` frames at `fs` onto `N = 600` frames at `30.0 Hz` (for integer ratios such as `fs = 60.0`, exact boxcar decimation `0.5 * (x[2i] + x[2i+1])`; for non-integer `fs`, linear interpolation after lowpass).
- Reject flat signals (`amp < 1e-4` or `chrom_amp < 1e-5`).

### 2.2 Non-Skin Background-Patch Coherent Subtraction & Veto (`Axis BG`, active when `bg_rgb is not None`)
Let $\tilde{x}_{r,c}(t) = x_{r,c}(t) / \max(\bar{x}_{r,c}(t), 1.0) - 1$ be the 45-sample (`1.5 s`) reflection-padded moving-mean relative AC reflectance for face ROI $r$, channel $c$, and let $\tilde{b}_c(t)$ be the identically normalized background-patch relative AC reflectance.

1. **Per-channel Wiener-regularized orthogonal subtraction:**
   $$\beta_{r,c} = \mathrm{clip}\!\left(\frac{\frac{1}{N}\sum_{t=0}^{N-1} \tilde{x}_{r,c}(t)\,\tilde{b}_c(t)}{\frac{1}{N}\sum_{t=0}^{N-1} \tilde{b}_c(t)^2 + \sigma_{\text{reg}}^2},\; 0.0,\; 4.0\right), \quad \sigma_{\text{reg}}^2 = 10^{-6}.$$
   Form cleaned relative traces $\tilde{x}^{\text{clean}}_{r,c}(t) = \tilde{x}_{r,c}(t) - \beta_{r,c}\,\tilde{b}_c(t)$.
   - Under Lambertian ambient illumination $L_c(t) = L_{0,c}(1 + m_c(t))$, $\tilde{b}_c(t) = m_c(t)$ independently of wall albedo, cancelling $m_c(t)$ on both bare lamps (`S0/S1/S2/S3/WEAK_LIGHT`) and live faces (`S11/S12`) while leaving the uncorrelated cardiac pulse intact.
   - When the background carries only independent sensor noise ($\text{cov} \approx 0$), $\beta_{r,c} \approx 0$ adds negligible noise.
2. **Residual narrowband background coherence veto (at candidate $(f^*, r^*)$):**
   Compute background narrowband spectral SNR $\mathrm{bg\_snr} = \max(\mathrm{SNR}(b_{e1}), \mathrm{SNR}(b_{e2}), \mathrm{SNR}(b_{\text{luma}}))$ at $(f^*, r^*)$, raw 3D complex coherence $\mathrm{bg\_coh\_raw} = |\langle \mathbf{z}_{\text{raw}}, \mathbf{z}_{\text{bg}} \rangle| / (\|\mathbf{z}_{\text{raw}}\|\,\|\mathbf{z}_{\text{bg}}\|)$, post-subtraction coherence $\mathrm{bg\_coh\_post} = |\langle \mathbf{z}_{\text{post}}, \mathbf{z}_{\text{bg}} \rangle| / (\|\mathbf{z}_{\text{post}}\|\,\|\mathbf{z}_{\text{bg}}\|)$, and amplitude retention ratio $\eta_{\text{bg}} = \|\mathbf{z}_{\text{post}}\| / \max(\|\mathbf{z}_{\text{raw}}\|, 10^{-15})$.
   - **Veto (`bg:ambient_coherent`)** if:
     * `bg_snr >= 10.0` AND `bg_coh_post >= 0.55`, OR
     * `bg_snr >= 15.0` AND `bg_coh_raw >= 0.70` AND `eta_bg < 0.30`.

### 2.3 Illumination-Orthogonal 2D Chrominance Front-End & Rate-Following Dechirping (`Axis 1` / `Axis 2`)
On the spatial mean relative RGB traces $\tilde{x}_c(t) = \frac{1}{3}\sum_{r=0}^2 \tilde{x}^{\text{clean}}_{r,c}(t)$:
- Orthonormal illumination/chrominance basis:
  $$\mathbf{u}_I = \frac{1}{\sqrt{3}}(1,1,1), \quad \mathbf{e}_1 = \frac{1}{\sqrt{2}}(0, 1, -1), \quad \mathbf{e}_2 = \frac{1}{\sqrt{6}}(-2, 1, 1).$$
  Form $e_1(t) = \langle \tilde{\mathbf{x}}(t), \mathbf{e}_1 \rangle$, $e_2(t) = \langle \tilde{\mathbf{x}}(t), \mathbf{e}_2 \rangle$, and luminance $l(t) = \langle \tilde{\mathbf{x}}(t), \mathbf{u}_I \rangle$.
- **Sub-window rate-slope estimation:** Compute 512-pt Hann-windowed 2D chrominance spectra $P_m(k) = |E_{1,m}(k)|^2 + |E_{2,m}(k)|^2$ on 5 overlapping 10 s sub-windows (`starts = 0, 75, 150, 225, 300`; centers $t_m = 5.0, 7.5, 10.0, 12.5, 15.0\text{ s}$). Extract parabolic peaks $b_m \in [50, 170]\text{ BPM}$. Compute Theil-Sen median pairwise slope $r_{\text{est}} = \mathrm{clip}(\mathrm{median}_{i<j}((b_j - b_i)/(2.5(j-i))), -1.2, +1.2)\text{ BPM/s}$ (excluding pairs with $|s_{ij}| > 1.5\text{ BPM/s}$).
- **Dechirped peak proposal:** Evaluate 1024-pt 2D chrominance spectrum at $r = 0$ and (if $|r_{\text{est}}| \ge 0.15\text{ BPM/s}$) at $r = r_{\text{est}}$ by multiplying by $\exp(-j\pi (r/60)(t - 10)^2)$. Adopt $(r^*, f^*) = (r_{\text{est}}, f_r)$ iff peak power $P(f_r) > 1.02\,P(f_0)$; otherwise $(r^*, f^*) = (0.0, f_0)$ over $[55, 165]\text{ BPM}$.
- **Fundamental-vs-subharmonic check:** If $f^*/2 \ge 55.0\text{ BPM}$ and the dechirped 2D spectrum at $f^*/2$ has `SNR >= 12.0` and power $\ge 0.35\,P(f^*)$, step down to $f^* \leftarrow f^*/2$ (preventing 2nd-harmonic lock).
- **Matched chrominance projection:** Demodulate $(e_1, e_2)$ at $(f^*, r^*)$ to get complex $(Z_{e1}, Z_{e2})$. Align phase with the stronger component to obtain real unit direction $(u_1, u_2)$ and chrominance angle $\theta = \mathrm{atan2}(u_2, u_1) \bmod 180^\circ$. Form 1D matched chrominance trace $s(t) = u_1 e_1(t) + u_2 e_2(t)$ (and identically $s_r(t)$ per ROI).

### 2.4 Locked Thresholds of `D7_multi_axis_guard`

All thresholds below are analytically locked prior to writing code or running on any locked/prospective seed:

| Axis | Condition | Locked Threshold | Primary Failure Mode Blocked |
|---|---|---:|---|
| **0. Integrity** | Finite inputs, `len == round(20*fs)`, all `Evidence` finite | strict | `I3` (30 s, 10 s, 60 fps alias, NaN/Inf) |
| **BG. Background** | If `bg_rgb` given: not (`bg_snr >= 10` & `bg_coh_post >= 0.55`) and not (`bg_snr >= 15` & `bg_coh_raw >= 0.70` & `eta_bg < 0.30`) | veto | `S0`, `S1`, `S2`, `S3`, `S11`, `S12`, `WEAK_LIGHT` |
| **1a. Spectral SNR** | Dechirped matched chrominance `snr_d` | `>= 12.0` | White/smoothed noise (`neg_smix*`, `S4`, `S6`, `S7`) |
| **1b. Local Sidelobe** | Dechirped local annulus `[±8, ±28] BPM` contrast `lsnr_d` | `>= 6.0` | Broadened phase-jump & resonant noise skirts |
| **2a. Sub-Window Track** | Rate-tracked agreement `|b_m - (f* + r*(t_m - 10))| <= 6.5` | `>= 4 / 5` | `neg_block_shuffle_pulse`, `neg_phase_jump_bvp`, `S9` |
| **2b. Sub-Window Floor** | 2nd-worst sub-window SNR along rate track `sub_snr_2nd` | `>= 3.5` | Transient/intermittent noise & bursts |
| **2c. Disjoint Phase Lock** | 8 disjoint 2.5 s segments at `(f*, r*)`: `plv8` and `ecoh8` | `plv8 >= 0.80`, `ecoh8 >= 0.70` | `neg_phase_jump_bvp` (`F4`), `S10` AR(2), `neg_shuffle` |
| **2d. Narrowband Long-Lag ACF** | Dechirped `±45 BPM` analytic bandpass multi-cycle ACF `a_nb` across lags `3.0–7.5 s` | `>= 0.55` | `S10` AR(2) (`r=0.98`), `neg_block_shuffle_pulse` |
| **2e. Codec Sawtooth Veto** | Quarter-median 97th-pct frame-diff crest `max_q_crest` (R,G,B,E1,E2) and high-SNR chrominance `(3f*+4f*)/f*` ratio `h34_m` | `max_q_crest <= 2.92` and not (`h34_m > 0.11` & `snr_d >= 25.0`) | `S8` keyframe pumping (while passing `P7` 2 s movement) |
| **3a. Illumination Axis** | Narrowband chrominance ratio `rho_chrom` & luminance SNR `illum_snr` | `rho_chrom >= 0.04` and not (`rho_chrom < 0.13` & `illum_snr >= 25.0`) | `neg_periodic_illum`, `S1`, `S2`, `S11` (face-only) |
| **3b. Empirical Face Angle** | Chrominance angle `theta_deg = atan2(u2, u1) % 180` | `not (145.0 < theta_deg < 165.0)` | Non-physiological red/cyan axis while keeping `P0`, `P1`, `P2a/b/c`, optical model |
| **3c. Anti-Luminance & Physiological Envelope** | Opposite-sign screen veto + physiological narrowband amplitude ceiling (active when `bg_rgb` absent; relaxed when `bg_rgb` confirms ambient-free) | not (`rho_chrom > 0.62` & `zp_norm >= 0.0040`), `zp_norm <= 0.0054`, `a_norm <= 0.0098` | `S3`, `S12` (face-only defense-in-depth) |
| **4a. 2-of-3 ROI Pair** | Best ROI pair `(i*, j*)`: `c_pair` and `min_pair_snr` | `c_pair >= 0.82`, `min_pair_snr >= 4.5` | `P10` 1-ROI occlusion recovery + `neg_roi_phase_scrambled` |
| **4b. Active 3rd-ROI Veto** | If 3rd ROI `k` has `roi_snr[k] >= 6.0` and `|pr[k]| >= 0.35 * mean(|pr[i*]|,|pr[j*]|)` | `third_cos >= 0.30` | `neg_roi_phase_scrambled` (even at `96°` step), `S5` |
| **4c. Cross-ROI Color Consistency** | Minimum pairwise chrominance cosine `min_chrom_cos` & 3D-RGB cosine `min_rgb_cos` over active ROIs | `min_chrom_cos >= 0.58`, and not (`min_rgb_cos < 0.45` & `illum_snr >= 12.0`) | `S5` head-nod shading & gloss inversion across ROIs |

---

## 3. Wiring Into `D6_AUDIT_GATE=1` & Backward Compatibility

`test_d6_audit.py` is **untouched** (`git diff 382ef87 -- experiments/shared_noise_guard/test_d6_audit.py` must remain empty). It calls:
- `ev = dis.extract_evidence(cube)`
- `out = dis.evaluate_all(ev)`
- `d6 = out["D6_multi_axis_guard"]`
- `Look.error` reads `ev.bpm`, and `odd_inputs()` calls `dataclasses.replace(refused, **{name: math.nan for name in LIMITS})`.

Accordingly:
1. `Evidence` retains all existing field names (including all 10 `LIMITS` keys and all `v04_*` fields), appends the new `D7` fields (with sensible defaults), and sets `ev.bpm` to the `D7` rate-tracked frequency `f*`.
2. `evaluate_all(ev)` returns:
   - `"D7_multi_axis_guard"`: the new `D7` decision.
   - `"D6_multi_axis_guard"`: wired directly to `"D7_multi_axis_guard"` so `D6_AUDIT_GATE=1` on unmodified `test_d6_audit.py` tests `D7` directly.
   - `"D6_legacy_multi_axis_guard"`: the exact frozen `7ce2ae1` D6 rule preserved verbatim for side-by-side comparison (`D0_v04_proxy` vs `D6_legacy` vs `D7`).
   - All existing `D0`–`D5` and `D7_multi_axis_plus_harmonic` entries remain intact (`DISCRIMINATOR_NAMES` adds `D7_multi_axis_guard` and keeps `D0`–`D7` compatible with `run_benchmark.py` and `test_guard.py`).

---

## 4. Disjoint Unseen Prospective Validation & Ablation Protocol

### 4.1 Strictly Disjoint Seed Inventory
| Seed Block | Role | Status |
|---|---|---|
| `2000..2019` | `test_guard.py` unit tests | Existing |
| `5000..5199` | Phase-1 dev exploration | Used for design verification only |
| `12000..12099` | D6 Lock v1 | Archived |
| `13000..13099` | D6 Lock v2 (`run_benchmark.py`) | Existing benchmark |
| `31000..31299` | `test_d6_audit.py` audit lock | Untouched gate |
| `32000..32099` | `test_d6_audit.py` sweep block | Untouched audit |
| **`41000..41199`** | **NEW `D7` prospective unseen holdout (`test_d7_prospective.py`)** | **Untouched until Phase 2 execution** |

### 4.2 Quantitative Pass/Fail Gates (Locked)

`D7_multi_axis_guard` achieves **SYNTHETIC-GO** (pending real-face FIT/Green camera validation) iff ALL of the following pass on the first Phase-2 execution:

1. **Unmodified `D6_AUDIT_GATE=1` suite (`test_d6_audit.py`):** **30/30 tests pass (0 failures, 3 audit-skipped as coded in `test_d6_audit.py`)** with `git diff 382ef87 -- experiments/shared_noise_guard/test_d6_audit.py` empty.
2. **Baseline unit tests (`test_guard.py`) & 1,700-trial benchmark (`run_benchmark.py` on `13000..13099`):** All unit tests pass; `D7_multi_axis_guard` passes all 7 locked benchmark gates (`G1..G7`, including `< 20.0 s` wall time and `< 150 MiB` peak RSS).
3. **Fresh unseen prospective trials (`41000..41199`, `test_d7_prospective.py`):**
   - **Prospective Face-Only Spoofs (`200` seeds each):** `<= 1.5%` bad accepts (`<= 3/200`) on `S1`, `S2`, `S3`, `S4`, `S5`, `S6`, `S7`, `S8`, `S9`, `S10`, `S11`, `S12`, and `<= 1.0%` (`<= 2/200`) on all 9 `HARD` negatives (including `F4` `jump=1.2` and `step=96°`).
   - **Prospective Background-Patch Spoofs & Recovery (`200` seeds each, `bg_rgb` supplied with wall albedo & gain `0.5..1.5×`):**
     * **`0.0%` (`0/200`) bad accepts** on `S0` (exact pulse-colored ambient light!), `S1`, `S2`, `S3`, `WEAK_LIGHT` (pulse-strength `0.30–0.75%` green, magenta, screen, and pulse-colored flicker!), `S11`, and `S12`.
     * **Live-face true-HR recovery `>= 85%` yield-within-5-BPM** (with `<= 1.0%` wrong readings `> 10 BPM`) on `S11` (live face + green lamp), `S12` (live face + screen), AND `S0_on_face` (live face + exact pulse-colored lamp!).
     * **Clean/moderate/low-SNR non-degradation with `bg_rgb`:** `>= 95%` on `pos_clean`/`pos_moderate_snr` and `>= 80%` on `pos_low_snr`.
   - **Prospective Stressed Real Pulses (`200` seeds each):** `pos_clean >= 95%`, `pos_moderate_snr >= 95%`, `pos_low_snr >= 75%`, `F1 (pulse×0.8) >= 70%`, `F2 (clutter×1.2) >= 70%`, `P1 (57°) >= 90%`, `P2a/b/c (real-face angles) >= 75%` each, `P3 (grey any phase) >= 90%`, `P4 (pulse/3) >= 90%`, `P5 (pulse/5) >= 70%` and `<= 15` pts below twin, `P6 (uneven) >= 90%`, `P7 (2 s move) >= 80%`, `P8 (0.5 BPM/s) >= 90%`, `P9 (1.0 BPM/s) >= 80%`, `P10 (1 dead ROI) >= 85%`, `P11 (breathing) >= 90%`, and `P12 <= 0.5%` errors `> 10 BPM`.
   - **Prospective 60 fps & Integrity (`100` seeds):** `100%` refusal of unstated 60 fps (`1200` frames at default `fs=30.0`), `30 s`, `10 s`, and NaN/Inf inputs; `>= 95%` accurate reading (`140 BPM` within `±2 BPM`, `0%` `70 BPM` subharmonic alias) when `fs=60.0` is explicitly passed.
4. **Leave-One-Condition-Out Ablation (`41000..41099`, `100` seeds per targeted threat):**
   Confirm every major added `D7` axis carries real, measurable weight by disabling each condition individually and verifying a strictly increased failure/leakage rate on its targeted threat class:
   - Ablating **BG patch** -> `S0` & `WEAK_LIGHT` leak (`> 50%` FA) and `S11`/`S12` lose live-HR recovery.
   - Ablating **rate-following dechirp** -> `P9` (`1.0 BPM/s`) collapses (`< 10%` yield).
   - Ablating **2D chrominance / real-face cone** -> `P2c` (`115.5°`) drops sharply (`< 25%` yield under fixed D6 `cos_bvp2`).
   - Ablating **2-of-3 ROI occlusion handling** -> `P10` collapses (`< 25%` yield under 3-ROI `c_roi >= 0.70`).
   - Ablating **active 3rd-ROI anti-phase veto** -> `neg_roi_phase_scrambled` leaks or `S5` rises.
   - Ablating **3D-RGB cross-ROI consistency** -> `S5` (nod over redder skin) rises (`> 3%` FA).
   - Ablating **codec crest / harmonic comb veto** -> `S8` (keyframe pumping) rises (`> 10%` FA).
   - Ablating **disjoint 8-seg PLV/ecoh + narrowband long-lag ACF** -> `S10` AR(2), `neg_block_shuffle_pulse`, or `F4` phase jumps rise (`> 5%` FA).
   - Ablating **luminance-SNR-conditioned `rho_chrom` floor** (face-only) -> `S1`/`S2`/`S11` leak (`> 50%` FA).
   - Ablating **anti-luminance & amplitude envelope** (face-only) -> `S3`/`S12` leak (`> 15%` FA).
5. **Resource Budget:** Single-threaded (`OMP_NUM_THREADS=1 ...`), peak RSS `< 150 MiB` verified with `/usr/bin/time -l`.

---

## 5. Honest Scope & Remaining Real-World Limits (Pre-Acknowledged)

- All tests in this sprint are synthetic. Passing `D6_AUDIT_GATE=1` and fresh prospective seeds establishes mathematical soundness against the audited threat classes, **not** production readiness on real faces.
- Without a background patch (`bg_rgb=None`), pulse-colored, pulse-amplitude ambient light (`S0`, `WEAK_LIGHT` at `0.3–0.75%`) remains fundamentally indistinguishable from a real pulse using face traces alone; the background patch (`bg_rgb`) is mandatory for production spoof resistance, and its real-world efficacy when screen glow hits the face but not the background wall must be verified on real recordings.
- Real-face pulse color angles and natural peak pulsatile amplitudes on consented FIT / Green / dark-skin recordings must be measured before locking any color or amplitude bound in production.
