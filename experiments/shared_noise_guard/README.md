# Shared-Noise & Shuffled-Decoy Guard Prototype — Preregistration Lock

> **Status:** PREREGISTERED (locked prior to writing implementation or running evaluation).  
> **Scope:** Isolated, pure-stdlib synthetic negative-control benchmark and pulse-vs-shared-noise discriminator prototype under `experiments/shared_noise_guard/`. No production `mac_app/`, `macpulse/`, `pulse/`, locked judges, or ledger files are modified.

## 1. Motivation & Diagnosed `v0.4` Blind Spot

The audited `v0.11` trial (`origin/qxlsz/v11-blood`, commit `2c976d4`) exposed a structural blind spot in frozen Pulse `v0.4` and its locked 1,000-sample negative-control suite:

1. **Partly-shared smoothed noise (`143 / 300` false accepts in `v0.4`):** The locked `v0.4` negative suite tests uncorrelated white noise (`white`, `mix30/50/60`, rejected by lag-1/2/3 autocorrelation `lag < 0.30`) and independent smoothed noise (`smooth`, rejected by broadband spatial variance ratio `common < 0.45`). Combining a 9-tap smoothing filter with 30–60% cross-ROI sharing (`smix30/50/60`) places both `lag` and `common` directly inside `v0.4`'s acceptance bands, yielding a **47.7% false-accept rate**.
2. **Temporally block-shuffled originals (`46 / 171` originals, `109 / 518` across encodes in `v0.4`):** Permuting `0.27–0.67 s` (`8–20` frame) blocks of fast color residuals identically across all 3 ROIs and 3 channels destroys any sustained cardiac rhythm while preserving the slow trend, instantaneous RGB color ratios, and broadband spatial correlation (`common`), yielding a **26.9% false-accept rate on originals**.
3. **Starvation of readable real pulses (`37 / 42` readable originals withheld solely by `v0.4`'s spatial-correlation gate):** `v0.4` gates broadband raw spatial variance ratio `common in [0.45, 0.90]`. Genuine cardiac videos with uniform global illumination drift (`common > 0.90`) or independent per-ROI motion/clutter (`common < 0.45`) are rejected even when a phase-coherent cardiac pulse is clearly readable across ROIs.

## 2. Computational & Isolation Contract

- **Pure Python stdlib only** (Python 3.9+, zero third-party numeric dependencies).
- **Window geometry:** `N = 600` frames at `fs = 30.0 Hz` (`20.0 s`), `3` facial ROIs × `3` color channels `(R, G, B)`, baseline skin mean `[165.0, 122.0, 95.0]`.
- **Single-threaded / single-process cap:** `< 150 MB` peak RSS, `< 20 s` wall time for the entire locked 1,700-trial evaluation benchmark.
- **Seed policy (disjoint, deterministic):**
  - Unit tests / sanity checks: seeds `2000..2019` (never used to fit thresholds).
  - **Locked evaluation suite:** seeds `12000..12099` (`100` trials per scenario × `17` scenarios = `1,700` locked trials). All discriminator thresholds below are analytically preregistered and frozen prior to code execution.

## 3. Locked Synthetic Benchmark Suites (17 Scenarios)

Every scenario generates a deterministic `(600, 3, 3)` RGB array from `(scenario_id, seed)` via a SHA-256-seeded `random.Random` PRNG.

### 3.1 Legacy Negative Controls (3 scenarios — sanity baseline)
| ID | Description |
|---|---|
| `neg_flat` | Constant `[165.0, 122.0, 95.0]` across all frames and ROIs. |
| `neg_white_indep` | Independent Gaussian white noise (`sigma = 0.25`) per ROI and channel. |
| `neg_white_mix50` | 50%-shared white noise across ROIs (`0.5 * x_roi0 + 0.5 * x_indep`, matching `pulse/compare_expanded.py:mix50`). |

### 3.2 Partly-Shared Bandlimited / Smoothed Noise Suite (5 scenarios — audit-lock candidate)
| ID | Description |
|---|---|
| `neg_smix30` | Exact `v11` `smix30`: 9-tap boxcar (`ones(9)/3`) smoothed independent Gaussian noise, `0.30` shared ROI0 + `0.70` independent per ROI, independent R/G/B. |
| `neg_smix50` | Exact `v11` `smix50`: same with `0.50` shared + `0.50` independent. |
| `neg_smix60` | Exact `v11` `smix60`: same with `0.60` shared + `0.40` independent. |
| `neg_illum_shared_band` | Partly-shared bandlimited (`0.5–3.2 Hz`) illumination flicker along `[1, 1, 1]` relative RGB with realistic ±12% color-temperature tilt + independent per-ROI/per-channel sensor noise (`common` in `0.55–0.85`). |
| `neg_ar2_narrow_noise` | Adversarial partly-shared (`50%`) stochastic AR(2) resonant noise centered at a random cardiac frequency (`65–145 BPM`, pole radius `r = 0.94`, coherence time `~0.55 s`) with random non-BVP channel covariance. |

### 3.3 Temporally Shuffled & Adversarial Multi-ROI Decoy Suite (4 scenarios — audit-lock candidate)
| ID | Description |
|---|---|
| `neg_block_shuffle_pulse` | Exact `v11/contrast.py:shuffled` applied to a realistic moderate-SNR multi-ROI cardiac signal (with slow drift & sensor noise): preserves slow `1.5 s` trend, exact instantaneous BVP RGB ratios, and broadband `common`, while randomly permuting `0.27–0.67 s` (`8–20` frame) blocks identically across all ROIs and channels. |
| `neg_phase_jump_bvp` | Multi-ROI cardiac-band oscillation with exact physiological BVP color vector `[0.35, 1.0, 0.22]` and shared cross-ROI spatial structure, whose phase jumps randomly every `0.40–0.80 s` (no sustained rhythm across `20 s`). |
| `neg_periodic_illum` | Purely periodic (`70–140 BPM`) shared illumination/LED/display flicker along `[1, 1, 1]` with `±12%` color-temperature tilt + mild independent sensor noise (sustained periodicity + high cross-ROI coherence, but non-physiological color vector). |
| `neg_roi_phase_scrambled` | Each of the 3 ROIs carries a periodic BVP-colored cardiac oscillation with `120°` phase offsets across the 3 ROIs (spatially incoherent local periodic artifact). |

### 3.4 Positive Cardiac rPPG Suite (5 scenarios — recall & starvation recovery)
| ID | Description |
|---|---|
| `pos_clean` | Clean physiological cardiac pulse (`58–152 BPM`, linear HRV drift `±3 BPM` over `20 s`, 2nd harmonic amplitude `0.20–0.35×` with physiological phase lag, relative BVP vector `[0.28..0.42, 1.0, 0.16..0.28]`, G modulation `0.45–0.75%` of DC, per-ROI gain `0.75–1.25×`, mild sensor + slow drift noise, `common` naturally in `0.55–0.85`). |
| `pos_moderate_snr` | Realistic moderate-SNR pulse (`G` modulation `0.30–0.50%`, HRV drift `±4 BPM`, 2nd harmonic `0.15–0.30×`, per-ROI gain `0.65–1.35×`, shared bandlimited illumination clutter + independent per-ROI sensor noise). |
| `pos_low_snr` | Low-SNR stress regime (`G` modulation `0.16–0.28%`, HRV drift `±3 BPM`, 2nd harmonic `0.15–0.30×`, stronger shared illumination clutter + independent sensor noise). |
| `pos_high_common_starved` | Moderate-SNR cardiac pulse plus strong uniform slow/medium global illumination drift across all 3 ROIs forcing broadband `common > 0.93` (models `v0.4`'s `common > 0.90` spatial-correlation starvation). |
| `pos_low_common_starved` | Moderate-SNR cardiac pulse plus independent per-ROI non-cardiac low-frequency/motion & sensor clutter forcing broadband `common < 0.40` (models `v0.4`'s `common < 0.45` spatial-correlation starvation). |

Complete locked inventory: **12 negative-control scenarios (`1,200` trials) + 5 positive cardiac scenarios (`500` trials) = `1,700` locked evaluation trials** across seeds `12000..12099`.

## 4. Common Front-End & Competing Discriminators (8 Configurations)

### 4.1 Common Label-Free Front-End
- **Relative AC reflectance:** 45-sample (`1.5 s`) reflection-padded moving mean baseline per ROI and channel: $\tilde{c}_{r,k}(t) = x_{r,k}(t) / \max(\bar{x}_{r,k}(t), 1.0) - 1$.
- **POS extraction:** Exact 48-sample (`1.6 s`) overlap-add POS (`s = g - b`, `d = g + b - 2r`, `p = s + (std(s)/std(d)) * d`) on spatially averaged RGB (`pos_pooled`) and each ROI (`pos_roi[0..2]`).
- **Peak proposal:** `1024`-pt Hann-windowed Radix-2 FFT of `pos_pooled` over `[55, 165]` BPM with parabolic sub-bin refinement to obtain continuous candidate frequency $f^*$. Exact single-frequency Hann-windowed Fourier inner products at $f^*$ and $2 f^*$ are evaluated on $\tilde{c}_{r,k}(t)$ and `pos_roi[r]` (eliminating grid scalloping error).
- **Canonical physiological & illumination unit vectors in relative RGB:**
  - Illumination axis: $\mathbf{u}_I = \frac{1}{\sqrt{3}}[1, 1, 1]^T$.
  - Physiological BVP axis: $\mathbf{u}_{\text{BVP}} = \frac{[0.35, 1.0, 0.22]^T}{\|[0.35, 1.0, 0.22]\|}$.
  - Chrominance-plane BVP axis: $\mathbf{u}_{\text{BVP},\perp} = \frac{\mathbf{u}_{\text{BVP}} - (\mathbf{u}_I^T \mathbf{u}_{\text{BVP}})\mathbf{u}_I}{\|\cdot\|}$.

### 4.2 Competing Discriminators & Locked Analytical Thresholds

1. **`D0_v04_proxy` (Frozen `v0.4` Gate Proxy):**
   Pure-stdlib replication of `v0.4`'s gating pipeline (`amp >= 1e-4`, `chroma_floor >= 0.005`, `lag >= 0.30`, broadband `common in [0.45, 0.90]`, `phase >= 0.40`, `support >= 0.012`, `pooled_mass >= 0.12`, `consensus >= 0.025`, peak margin `>= 0.03`). Serves as the vulnerable baseline.
2. **`D1_chrom_orthog` (POS vs Intensity-Ratio Chrominance Orthogonality):**
   Accepts iff `amp >= 1e-4`, `snr_full >= 10.0`, and narrowband chrominance-to-total energy ratio at $f^*$ satisfies $\rho_{\text{chrom}} = \|\mathbf{z}_\perp(f^*)\|^2 / \|\mathbf{z}(f^*)\|^2 \ge 0.06$.
3. **`D2_bvp_vector_angle` (Physiological R/G/B BVP Vector Projection Angle):**
   Accepts iff `amp >= 1e-4`, `snr_full >= 10.0`, $\rho_{\text{chrom}} \ge 0.06$, 3D complex alignment $|\langle \hat{\mathbf{z}}(f^*), \mathbf{u}_{\text{BVP}} \rangle| \ge 0.85$, BVP-over-illumination margin $\Delta\cos = |\langle \hat{\mathbf{z}}, \mathbf{u}_{\text{BVP}} \rangle| - |\langle \hat{\mathbf{z}}, \mathbf{u}_I \rangle| \ge 0.02$, and chrominance-plane BVP alignment $|\langle \hat{\mathbf{z}}_\perp(f^*), \mathbf{u}_{\text{BVP},\perp} \rangle| \ge 0.80$.
4. **`D3_temporal_coherence` (Sustained Sub-Window Persistence + Multi-Lag Autocorrelation):**
   Accepts iff `amp >= 1e-4`, full-window POS narrowband `snr_full >= 12.0`, at least `4 / 5` overlapping `10 s` sub-windows (`starts = 0, 75, 150, 225, 300`) peak within `±6 BPM` of $f^*$, 2nd-worst sub-window narrowband SNR at $f^*$ satisfies `sub_snr_2nd >= 4.0`, and multi-cycle long-lag autocorrelation oscillation across integer periods $k T_0 \in [1.5\text{ s}, 5.0\text{ s}]$ satisfies $A_{\text{long}} \ge 0.22$.
5. **`D4_harmonic_structure` (2nd-Harmonic SNR & Quadratic Phase-Coupling Bicoherence):**
   Accepts iff `amp >= 1e-4`, `snr_full >= 10.0`, 2nd-harmonic spectral SNR at $2 f^*$ satisfies `h2_snr >= 4.5`, and 4-segment self-bicoherence satisfies $b^2(f^*) \ge 0.45$.
6. **`D5_cross_roi_coherence` (Narrowband Cross-ROI Physiological Coherence, replacing broadband `common`):**
   Accepts iff `amp >= 1e-4`, `snr_full >= 10.0`, narrowband 3-ROI POS phase coherence $C_{\text{ROI}}(f^*) \ge 0.70$, and median per-ROI narrowband POS SNR at $f^*$ satisfies `roi_med_snr >= 6.0`.
7. **`D6_multi_axis_guard` (Primary Composite Guard: `D2` + `D3` + `D5`):**
   Combines all three orthogonal physical axes — Physiological BVP Chrominance Geometry (`D2`) + Sustained Temporal Persistence (`D3`) + Narrowband Cross-ROI Coherence (`D5`) — with NO broadband `common in [0.45, 0.90]` gate.
8. **`D7_multi_axis_plus_harmonic` (Diagnostic Ablation: `D6` + `D4`):**
   Tests whether adding a hard 2nd-harmonic gate on top of `D6` improves specificity or needlessly starves low-SNR cardiac pulses.

## 5. Strict Pass/Fail Gates (Locked)

A guard discriminator **PASSES** the sprint lock only if ALL of the following hold on the locked `12000..12099` evaluation block (`100` trials/scenario):

1. **Legacy negative controls (`neg_flat`, `neg_white_indep`, `neg_white_mix50`):** `0.0%` false accept (`0 / 300`).
2. **Partly-shared smoothed & resonant noise (`neg_smix30`, `neg_smix50`, `neg_smix60`, `neg_illum_shared_band`, `neg_ar2_narrow_noise`):** `<= 1.0%` FA on every individual scenario AND `<= 1.0%` pooled across all `500` trials.
3. **Temporally shuffled & adversarial multi-ROI decoys (`neg_block_shuffle_pulse`, `neg_phase_jump_bvp`, `neg_periodic_illum`, `neg_roi_phase_scrambled`):** `<= 1.0%` FA on every individual scenario AND `<= 1.0%` pooled across all `400` trials.
4. **Clean & moderate-SNR positive recall (`pos_clean`, `pos_moderate_snr`):** `>= 95.0%` recall (`>= 95 / 100` each) AND `>= 95.0%` within `5 BPM` of true mean HR, with accepted MAE `<= 2.0 BPM`.
5. **Spatial-correlation starvation recovery (`pos_high_common_starved`, `pos_low_common_starved`):** `>= 90.0%` recall and within-5-BPM yield on BOTH regimes (vs `D0_v04_proxy` expected `< 10%`).
6. **Low-SNR retention (`pos_low_snr`):** Report recall, within-5-BPM yield, and ROC-AUC transparently; target `>= 70.0%` recall without violating any negative-control gate.
7. **Resource budget:** Single-threaded pure-stdlib execution `< 20.0 s` wall time and `< 150 MB` peak RSS.

## 6. Locked Pre-Run Predictions

| Candidate | Predicted Behavior Before Running Code |
|---|---|
| `D0_v04_proxy` | Rejects legacy white/flat (`~0%` FA), but exhibits **high FA (`15–60%`)** on `neg_smix30/50/60` and `neg_block_shuffle_pulse`, and **starves (`< 10%` recall)** `pos_high_common_starved` and `pos_low_common_starved`. |
| `D1_chrom_orthog` | Crushes `neg_illum_shared_band` and `neg_periodic_illum` (`<= 1%` FA), recovers spatial-starved positives, but **fails** on independent-channel `neg_smix*`, `neg_block_shuffle_pulse`, `neg_phase_jump_bvp`, and `neg_roi_phase_scrambled`. |
| `D2_bvp_vector_angle` | Crushes illumination scenarios and cuts `neg_smix*` FA sharply relative to `D1`, but **still fails** on `neg_block_shuffle_pulse`, `neg_phase_jump_bvp`, and `neg_roi_phase_scrambled` (which preserve BVP RGB direction). |
| `D3_temporal_coherence` | Crushes `neg_block_shuffle_pulse`, `neg_phase_jump_bvp`, `neg_smix*`, and `neg_ar2_narrow_noise` (`<= 1–2%` FA), but **fails** on `neg_periodic_illum` (periodic illumination flicker) and partially on `neg_roi_phase_scrambled`. |
| `D4_harmonic_structure` | Moderate rejection of Gaussian smoothed noise, but **loses substantial recall on `pos_low_snr`** (`< 50%`) because the 2nd harmonic sits 10–15 dB below the fundamental. |
| `D5_cross_roi_coherence` | Recovers `pos_high_common_starved` and `pos_low_common_starved` (`>= 95%`) and crushes `neg_roi_phase_scrambled`, but **fails** on `neg_block_shuffle_pulse`, `neg_periodic_illum`, and `neg_smix50/60`. |
| **`D6_multi_axis_guard`** | **Passes all 7 locked gates**: `<= 1.0%` FA on every negative scenario (pooled `<= 0.5%`), `>= 95%` clean & moderate recall, `>= 90%` on both spatial-starved regimes, and `>= 70%` on `pos_low_snr`. |
| `D7_multi_axis_plus_harmonic` | Matches `D6`'s near-zero FA, but **underperforms `D6` on `pos_low_snr` recall**, demonstrating that harmonic structure should remain a diagnostic/soft score rather than a hard gate. |


---

## 7. Lock v1 Outcome (`12000..12099`) & Preregistration Amendment v2 (`13000..13099`)

### 7.1 Faithful Record of Lock v1 (`results_v1.json` / `RESULTS_v1.md`)

On the locked `12000..12099` evaluation block (`1,700` trials, single-threaded pure stdlib):
- `D0_v04_proxy` reproduced the smoothed-shared blind spot with **`191/500` (38.2%) FA** (`31/100` `smix30`, `39/100` `smix50`, `31/100` `smix60`, `22/100` `illum_shared_band`, `68/100` `ar2_narrow_noise`) and starved `pos_high_common_starved` & `pos_low_common_starved` (`0/100` each).
- `D6_multi_axis_guard` (v1) achieved `ROC-AUC = 0.9842` on hard negatives, crushed smoothed-shared FA by **191×** (`1/500 = 0.2%`, passing `G2`), achieved `0/300` legacy FA (passing `G1`), and recovered `97%` / `99%` yield-within-5 on `pos_high_common_starved` / `pos_low_common_starved` (passing `G5`).
- However, Lock v1 failed **four** locked gates, each pointing to a clear physical/engineering cause:
  1. **Generator broadband `common` calibration (`D0` on `pos_clean` & `neg_block_shuffle_pulse`):** `_build_positive` applied an identical slow drift gain (`1.0`) across all 3 ROIs, lifting broadband `common` to `0.936` (`pos_clean`) and `0.939` (`neg_block_shuffle_pulse`) instead of the preregistered `0.55–0.85` range — causing `D0_v04_proxy` to reject `91%` of `pos_clean` and `95%` of `neg_block_shuffle_pulse` via `common > 0.90`.
  2. **Illumination contamination of 3D BVP angle (`G4`/`G6` on `D2` & `D6`):** `D3` and `D5` passed `100%` of `pos_moderate_snr` and `99%` of `pos_low_snr`, and chrominance-plane alignment `cos_bvp2 >= 0.80` had **0 / 500 false rejections across all positive suites**. Every positive miss in `D6` (`6/100` on `pos_moderate_snr`, `35/100` on `pos_low_snr`) came from `cos_bvp3 >= 0.85` and `delta_cos >= 0.02`: because $\langle \mathbf{u}_I, \mathbf{u}_{\text{BVP}} \rangle = 0.838$, in-bin `[1, 1, 1]` illumination clutter pulls the 3D vector toward $\mathbf{u}_I$ even though the orthogonal chrominance projection $\mathbf{z}_\perp(f^*)$ remains locked onto $\mathbf{u}_{\text{BVP},\perp}$.
  3. **Phase-jump carrier sidelobe leakage (`G3` on `neg_phase_jump_bvp`: `4/100` FA):** A constant-frequency carrier whose phase jumps every `0.40–0.80 s` has a broadened `~100 BPM` spectral hump centered at `f0`, allowing `4/100` trials to pass `a_long >= 0.22` and distant-floor `snr_full >= 12.0` despite large adjacent sidelobes in `[±8, ±28] BPM`.
  4. **Wall-time budget (`G7`):** `21.992 s` exceeded `< 20.0 s` by `1.99 s` (peak RSS was `21.81 MiB` vs `150 MiB` cap).

### 7.2 Preregistered v2 Protocol (Locked Prior to v2 Code & Evaluated on Disjoint Fresh Seeds `13000..13099`)

To preserve strict out-of-sample evaluation integrity, **Lock v1 (`12000..12099`) is frozen and archived**, and v2 is evaluated on a **fresh, untouched, disjoint holdout block `13000..13099`** (`100` trials/scenario × `17` scenarios = `1,700` fresh trials) with three preregistered physical/engineering refinements:

1. **Generator broadband `common` calibration (matching Section 3.4 spec `0.55–0.85`):** Add realistic per-ROI slow drift gain variation (`Uniform(0.55, 1.45)`) plus mild per-ROI independent slow drift (`0.0022` DC) in `_build_positive` (when neither `extra_global_drift` nor `extra_local_drift` is set) so `pos_clean`, `pos_moderate_snr`, and `neg_block_shuffle_pulse` naturally sit in `common in [0.55, 0.85]`.
2. **Illumination-invariant BVP Chrominance Gate (`D2` / `D6`):** Replace illumination-sensitive `cos_bvp3 >= 0.85, delta_cos >= 0.02` with:
   - Narrowband chrominance energy ratio $\rho_{\text{chrom}} \ge 0.04$ (rejects `[1, 1, 1]` & ±12% tilted illumination flicker, which sit at `< 0.015`).
   - Illumination-invariant chrominance-plane BVP alignment $|\langle \hat{\mathbf{z}}_\perp(f^*), \mathbf{u}_{\text{BVP},\perp} \rangle| \ge 0.82$.
   - Anti-phase 3D guard $|\langle \hat{\mathbf{z}}(f^*), \mathbf{u}_{\text{BVP}} \rangle| \ge 0.65$ (rejects anti-phase `[-0.5, +0.5, -0.5]` random RGB noise at `0.23` while remaining immune to simultaneous `[1, 1, 1]` illumination clutter since $\langle \mathbf{u}_I, \mathbf{u}_{\text{BVP}} \rangle = 0.838$).
3. **Local-Sidelobe Narrowband Contrast + Sustained Long-Lag Coherence (`D3` / `D6`):**
   - Tighten multi-cycle long-lag autocorrelation oscillation to $A_{\text{long}} \ge 0.32$.
   - Add local adjacent-annulus spectral contrast `local_snr >= 6.0` (peak power in `±4 BPM` divided by median power in the adjacent sidelobe annulus `[±8, ±28] BPM` clamped to `[42, 180] BPM`), rejecting broadened phase-jumped carriers (`neg_phase_jump_bvp`) and resonant AR(2) skirts (`neg_ar2_narrow_noise`).
4. **Pure-stdlib Radix-4 FFT:** Replace Radix-2 with iterative Radix-4 for power-of-4 FFT sizes (`1024 = 4^5`) to run all `1,700` trials well below `< 20.0 s` (`target <= 15 s`, peak RSS `< 30 MiB`).

### 7.3 Locked v2 Predictions (on Fresh Disjoint Block `13000..13099`)

- `D0_v04_proxy`: Recovers realistic `pos_clean` recall (`>= 70%`), exhibits BOTH the **`neg_smix30/50/60` (`30–45%` FA)** AND **`neg_block_shuffle_pulse` (`15–40%` FA)** blind spots matching `v0.11`, and still starves `pos_high_common_starved` & `pos_low_common_starved` (`0%` recall).
- **`D6_multi_axis_guard` (v2):** **Passes ALL 7 locked gates** (`G1..G7`) on fresh holdout block `13000..13099`: `0/300` legacy FA, `<= 1.0%` FA on every smoothed-shared and shuffled/adversarial scenario, `>= 95%` clean & moderate yield-within-5 (`MAE <= 0.5 BPM`), `>= 95%` on both spatial-starved regimes, `>= 85%` on `pos_low_snr`, `ROC-AUC >= 0.995` on hard negatives, and wall time `< 20.0 s` / RSS `< 40 MiB`.
- `D7_multi_axis_plus_harmonic` (v2): Still loses substantial `pos_low_snr` recall (`< 60%`), confirming 2nd-harmonic bicoherence should stay a diagnostic rather than a hard gate.


---

## 8. Lock v2 Outcome (`13000..13099`) & Audit-Lock Recommendations

Full report: [RESULTS.md](RESULTS.md) and [results.json](results.json) (archived Lock v1: [RESULTS_v1.md](RESULTS_v1.md) / [results_v1.json](results_v1.json)).

### 8.1 Summary of Verified v2 Outcomes (`1,700` Fresh Disjoint Trials)

- **`D0_v04_proxy` reproduced every `v0.11` blind spot:** `0/300` legacy white/flat FA, **`182/500` (36.4%)** partly-shared smoothed/resonant noise FA (`28%` `smix30`, `28%` `smix50`, `38%` `smix60`, `20%` `illum_shared_band`, `68%` `ar2_narrow_noise`), **`46/100` (46.0%)** `neg_block_shuffle_pulse` FA (`50/400` across shuffled/decoys), and **`0%` / `1%`** recall on `pos_high_common_starved` / `pos_low_common_starved` (`ROC-AUC = 0.5575`).
- **Every individual axis (`D1`–`D5`) confirmed its predicted orthogonal blind spot**, proving no single axis suffices:
  - `D1`/`D2` (chrominance/BVP geometry) failed block-shuffled (`48%`), phase-jumped (`66%`), and cross-ROI scrambled (`100%`) decoys.
  - `D3` (sustained temporal coherence) crushed `smix30/50/60` (`0%`), `block_shuffle` (`0%`), and `phase_jump` (`0%`), but failed `neg_periodic_illum` (`52%`) and `neg_roi_phase_scrambled` (`88%`).
  - `D5` (narrowband cross-ROI coherence) crushed `neg_roi_phase_scrambled` (`0%`) and recovered `100%`/`100%` of spatial-starved pulses, but failed `smix*` (`54–73%`), `block_shuffle` (`51%`), and `periodic_illum` (`69%`).
  - `D4` (2nd-harmonic + bicoherence) starved `pos_low_snr` (`56%` alone; `D7` dropped `D6` from `81%` to `46%`), confirming harmonic coupling belongs as a soft diagnostic rather than a hard gate.
- **`D6_multi_axis_guard` (`D2` + `D3` + `D5`, removing broadband `common in [0.45, 0.90]`) PASSED ALL 7 LOCKED GATES:**
  - `0 / 300` legacy FA (`0.0%`), **`0 / 500`** smoothed/shared FA (`0.0%`), **`0 / 400`** shuffled/adversarial FA (`0.0%`) — **`0 / 1,200` total negative accepts**.
  - `100%` clean (`MAE 0.04 BPM`) & `99%` moderate-SNR (`MAE 0.09 BPM`) yield-within-5.
  - **`100%` / `100%`** yield-within-5 recovery on `pos_high_common_starved` & `pos_low_common_starved` (vs `D0`'s `0%` / `1%`).
  - **`81%`** recall & yield-within-5 on `pos_low_snr` (`MAE 0.18 BPM`, `0` errors `> 10 BPM`), hard-negative **`ROC-AUC = 0.9977`**.
  - Single-threaded pure-stdlib execution: **`19.680 s` wall time** (`17.232 s` CPU time under host load `45.5`) and **`22.36 MiB` peak RSS**.

### 8.2 Reproducibility Command

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp \
       XDG_CACHE_HOME=/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache \
       PIP_CACHE_DIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/pip \
       OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
       PYTHONDONTWRITEBYTECODE=1
python3 -m unittest -v experiments/shared_noise_guard/test_guard.py
python3 experiments/shared_noise_guard/run_benchmark.py
```

### 8.3 Next-Cycle Audit-Lock Integration Recommendations

1. **Expand the locked negative-control suite** in the next audit lock to include all 9 hard negative generators from `scenarios.py`: `smix30/50/60`, `illum_shared_band`, `ar2_narrow_noise`, `block_shuffle_pulse`, `phase_jump_bvp`, `periodic_illum`, and `roi_phase_scrambled`.
2. **Replace `v0.4`'s broadband `common in [0.45, 0.90]` gate** with the three orthogonal narrowband physical axes validated in `D6_multi_axis_guard`: (a) illumination-invariant chrominance-plane BVP projection (`rho_chrom`, `cos_bvp2`, anti-phase `cos_bvp3`), (b) sustained temporal coherence (`local_snr`, `4/5` sub-window agreement + 2nd-worst SNR, multi-cycle long-lag autocorrelation `a_long`), and (c) narrowband cross-ROI phase coherence (`c_roi`, `roi_med_snr`).
3. **Validate on real FIT/EMPD withheld windows** in a future locked trial (synthetic validation cannot establish generalization to real camera compression, skin-tone distribution, or motion artifacts).
