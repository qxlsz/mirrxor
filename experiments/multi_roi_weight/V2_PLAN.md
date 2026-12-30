# Preregistration Lock: Multi-ROI Quality Weighting v2 (Unscaled-Size Voting & Dark-Skin-Fair Hardening)

> **Status:** PREREGISTRATION LOCK — Committed and pushed **before** writing or modifying any Python code.
> **Date:** 2026-12-29 · **Branch:** `qxlsz/sprint-multi-roi-v2` · **Base Commit:** `be95f65` (`origin/qxlsz/sprint-multi-roi-audit`)
> **Isolation & Immutability Contract:**
> - Pure Python 3 standard library only under `experiments/multi_roi_weight/`; zero third-party dependencies; zero production edits (`mac_app/`, `macpulse/`, `pulse/`, `webapp/` untouched).
> - **Byte-identical preservation:** `AUDIT_PLAN.md`, `AUDIT_REPORT.md`, `test_multi_roi_audit.py`, AND all 8 v1 files (`README.md`, `__init__.py`, `bench.py`, `dsp.py`, `estimators.py`, `results.json`, `synth.py`, `test_multi_roi_weight.py`) remain byte-identical to `be95f65`.
> - v2 is implemented cleanly in new module `experiments/multi_roi_weight/estimators_v2.py` with backward-compatible 1-argument callable `estimate_soft_quality_7tile_v2(tiles_rgb, ...)` targetable directly via `MULTI_ROI_AUDIT_GATE=1 MULTI_ROI_AUDIT_TARGET=experiments.multi_roi_weight.estimators_v2:estimate_soft_quality_7tile_v2`.
> - Strictly single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), external temp/cache paths under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/multi-roi-v2`, peak RSS `< 150 MB`.

---

## 1. Motivation: Closing Every HOLD Defect in `AUDIT_REPORT.md` (`be95f65`)

Claude Opus 5.6's independent adversarial audit (`be95f65`, `AUDIT_REPORT.md`) issued **HOLD** on `soft_quality_7tile` v1 (`9683594`) after 18 of 51 hard limits clearly missed (and 2 narrowly missed):

1. **Scale-invariant amplification of localized light (`pair_empty` 99%, `pair_empty_faint` 100%, `trio_empty` 100%, `edge_5` 100%, `trio_face` 4%):** Standardizing each tile to unit RMS discarded physical amplitude; `q_xroi` used the 2nd-best neighbor correlation so 3-tile artifacts gained full trust; LOO dropped only 1 tile and accepted 2 supporters.
2. **Severe dark-skin vs light-skin error asymmetry (`pair_dark` 64.5% vs `pair_face` 0.0%; `glasses_dark` 67.5% vs `glasses_face` 0.5%; `jaw_mild_dark` 97.0% vs `jaw_mild` 0.0%; `edge_5_dark` 55.0%; `s06_shared` 11.5% wrong / 4.0% yield):** Squaring `(c_k + 0.04)^2` penalized dark-skin tiles by `~12×` relative to light skin (`0.07` vs `0.86`), allowing 2–4 tile disturbances to seize fusion weight. In addition, Claude's prototype unscaled-size vote allowed noisy dark-skin tiles (`lc_lower`, `rc_lower`) to abstain on `no` while still casting random `yes` votes (~40% chance each), leaving `glasses_dark` at 42% wrong; and dropping a strong flickering tile without checking its narrowband spillover left `edge_5_dark` at 9–11% wrong.
3. **Smoothed-noise, narrow-AR(2), random-walk, and half-window blind spots (`smix30/50/60` 6.8–7.8%, `smooth_5of7` 8.0%, `ar2_shared` 18.5%, `screen_walk` 7.5%, `half_lit` 74%):** A peak could win at `-2.5 dB` with no rival lead, no local-annulus sharpness check, no unscaled half-window amplitude balance, and no chrominance-vector check.
4. **Chewing/jaw chrominance polarity & optional external hooks (`jaw_mild_dark` 97.0%, `chew_temples` 71.0%, `screen_all` 85.5%):** v1's `q_chr` used `|corr(POS, CHROM)|` and `corr(S1, S2)`, which both evaluate to `+1` for anti-hemoglobin jaw/skin deformation (`(1.20, 0.85, 1.05)`), and exposed no optional non-skin background-light or jaw-kinematics veto hooks.
5. **Weight-cap overflow leakage & broken-input exceptions:** In v1, zeroing 5 corrupted tiles in `_cap_and_normalize_weights` caused the `0.35` cap to redistribute `30%` of weight back onto the zeroed garbage tiles (hurting `two_clean`), and `450`/`599` frames or `6` tiles raised `KeyError`/`ValueError` instead of handling or refusing cleanly.

---

## 2. Exact Mathematical Specification of `soft_quality_7tile_v2`

Callable signature (100% backward-compatible with 1 positional argument `tiles_rgb`):

```python
estimate_soft_quality_7tile_v2(
    tiles_rgb: Sequence[TileRGB],
    *,
    fs: float = 30.0,
    bg_rgb: Optional[TileRGB] = None,
    jaw_trace: Optional[Sequence[float]] = None,
    tile_clip_fracs: Optional[Sequence[float]] = None,
    _ablation: Optional[Dict[str, bool]] = None,
) -> EstimateResultV2
```

### Step 0 — Input Validation & Per-Tile Sanitization
- Require finite `fs` in `[15.0, 120.0]`, at least `4` tiles (`K >= 4`), and a valid frame count `n` with window duration `n / fs in [18.0, 22.0]` seconds. Otherwise refuse without exception (`"invalid_fs"`, `"insufficient_tiles"`, `"bad_window_length"`).
- Validate each tile `k in {0..K-1}` independently: `len(r) == len(g) == len(b) == n`, all values finite (`math.isfinite`), and `mean(r) >= 1.0, mean(g) >= 1.0, mean(b) >= 1.0`. Invalid tiles (e.g., single NaN/Inf or black tile) are flagged `valid[k] = False` and excluded cleanly without losing the window.
- Require `sum(valid) >= 2`; otherwise refuse `"invalid_input"`.

### Step 1 — Per-Tile Extraction (Unscaled + Standardized POS & Spectra)
- Compute `fs`-aware POS (`win = max(16, int(round(1.6 * fs)))`, exact `48` at `30 Hz`) and `fs`-aware zero-phase cardiac bandpass `[0.65, 3.20] Hz` (matching `dsp.py` exactly at `fs = 30.0`).
- For each valid tile `k`:
  - `pos_raw_k = bandpass_cardiac(pos_rgb(r_k, g_k, b_k, win), fs=fs)`
  - `unit_k, rms_k = standardize(pos_raw_k)` (retaining true unscaled `rms_k`!). If `rms_k < 1e-6`, mark `valid[k] = False`.
  - Compute Hann-windowed `N_FFT_FULL = 1024` cardiac power spectrum `pwr_k` and metrics `m_k` (`bpm_hat`, `snr_lin`, `snr_db`, `sig_frac`, `half_agree`, `half_bhatt`) using dynamic Hann windowing (zero `KeyError` on `599`/`601` frames).

### Step 2 — Plausible Physiological Amplitude Ceiling
- Physiological BVP in POS units has RMS `<= 0.003` (`0.3%`); strong localized flickers/glare/shadows exceed `0.015–0.05`.
- Lock ceiling **`RMS_MAX = 0.010`** (`1.0%` POS RMS).
- `size_ok[k] = (rms_k <= RMS_MAX)`; `usable[k] = valid[k] and size_ok[k]`.
- Tiles with `rms_k > RMS_MAX` receive **strictly `0.0` fusion weight**, while remaining available for unscaled-size voting (Step 5) and spillover detection (Step 6).
- Require `sum(usable) >= 2`; otherwise refuse `"excessive_amplitude"`.

### Step 3 — Dark-Skin-Fair Quality Weighting (Zero 3-Tile Collusion, Zero Garbage Leakage)
For every `usable` tile `k`:
1. **Jump- & Saturation-Hardened `q_sat`:**
   - `f_hi = frac(r >= 246 or g >= 246 or b >= 246)`, `f_lo = frac(Y <= 12)`.
   - `steps = |Y[i+1] - Y[i]| / max(1, mean(Y))`.
   - `f_jump = frac(step > 0.05)`, `p99_step = percentile(steps, 0.99)`.
   - Optional pixel-level saturation hook: `f_clip = tile_clip_fracs[k]` if provided else `0.0`.
   - $$q_{\text{sat}, k} = \frac{\exp(-12 f_{\text{hi}} - 8 f_{\text{lo}} - 25 f_{\text{jump}} - 8 f_{\text{clip}})}{1 + (p_{99,\text{step}} / 0.045)^2}$$
2. **Motion & Half-Stability `q_stab`:**
   - `motion_vol = p50_step + 0.5 * p90_step`
   - `q_motion = 1 / (1 + (motion_vol / 0.025)^2)`
   - `q_half = clip(half_bhatt, 0.15, 1.0)`
   - `q_stab = q_motion * q_half`
3. **Chrominance Coherence & Per-Tile Anti-BVP Jaw Attenuation `q_chr`:**
   - Compute `pc_corr, s12_corr` via dynamic-length cardiac-band Parseval FFT.
   - `q_pc = max(0.08, pc_corr)`, `q_s12 = clip(0.60 + 0.80 * s12_corr, 0.10, 1.0)`.
   - **Per-tile physiological BVP-luminance polarity check (`q_pol`):** At tile `k`'s peak `m_k["bpm_hat"]`, compute Hann-windowed complex DFT of mean-centered normalized RGB `(r/mr - 1, g/mg - 1, b/mb - 1)`:
     - $Z_{\text{lum}, k} = (Z_r + Z_g + Z_b) / 3$
     - $Z_{\text{bvp}, k} = -0.6841\,Z_r + 0.7282\,Z_g - 0.0441\,Z_b$ (unit chromatic BVP axis orthogonal to $(1,1,1)$)
     - $\text{pol}_k = \operatorname{Re}(Z_{\text{bvp}, k} Z_{\text{lum}, k}^*) / (|Z_{\text{bvp}, k}||Z_{\text{lum}, k}| + 10^{-18})$
     - Effective sinusoidal luminance amplitude $A_{\text{lum}, k} = |Z_{\text{lum}, k}| / (\frac{1}{2}\sum h_i)$.
     - If `pol_k < -0.30` AND `A_lum_k > 0.003` AND `|Z_lum_k| > 2.0 * |Z_bvp_k|` AND `m_k["snr_db"] > -1.0`: `q_pol = 0.05` (attenuates anti-hemoglobin jaw/skin deformation tiles), else `q_pol = 1.0`.
   - `q_chr = q_pc * q_s12 * q_pol`.
4. **Dark-Skin-Fair 3rd-Best-Neighbor Spatial Coherence `q_xroi`:**
   - Compute pairwise cardiac-band correlations $\rho_{kj}$ across all **usable** tiles $j \ne k$, sorted descending.
   - Take the **3rd-best** neighbor correlation $c_k = \text{neighbors\_desc}[2]$ when `len(neighbors_desc) >= 3` (else the smallest available). Thus **neither 2-tile nor 3-tile artifacts** (`pair`, `trio`, `glasses`, `s06_shared`) receive coherence boost, while 4+ clean tiles do.
   - **Linear dark-skin-fair mapping (eliminating v1's `12×` squared penalty on dark skin):**
     $$q_{\text{xroi}, k} = 0.15 + 0.85 \cdot \max(0.0, c_k)$$
5. **Bounded Spectral SNR `q_snr`:**
   - $q_{\text{snr}, k} = \ln(1 + \operatorname{clip}(\text{SNR}_{\text{lin}, k}, 0.05, 6.0))$.
6. **Optional Jaw-Kinematics Weight Attenuation (when `jaw_trace` is active):**
   - If `jaw_trace` is provided and active (`jaw_rms >= 0.004` and `jaw_peak_snr_db >= -1.0`) and `K == 7`, multiply raw weights of lower cheeks `(4, 6)` by `0.05` and upper cheeks `(3, 5)` by `0.25`.
7. **Strict Usable-Subset Capped Normalization (fixing v1's garbage-fill bug):**
   - Unusable tiles have strictly `w[k] = 0.0` (never receive overflow weight).
   - Over usable tiles (`n_usable = sum(usable)`), apply cap-and-normalize with `w_max_eff = max(0.35, 1.0 / n_usable)`.

### Step 4 — Fusion & Candidate Gate
- Fuse $y(t) = \sum_{k : \text{usable}[k]} w_k \hat{p}_k(t)$.
- Compute full-window spectral metrics and power spectrum `fused_pwr` (`N_FFT_FULL = 1024`), candidate `bpm_hat`.
- Shared base checks: `bpm_hat in [45.0, 175.0]` (`"edge_bpm"`), `snr_db >= -2.5` (`"low_snr"`), `half_agree >= 0.12` (`"unstable_half"`).

### Step 5 — Unscaled-Size Cross-Tile Consensus Voting with Symmetric Abstention
At `bpm_hat`, compute Hann-windowed complex DFT `at_rate[k]` for each valid tile `k` and restore physical amplitude:
- $S_k = \text{rms}_k \cdot \text{at\_rate}_k$
- $T = \sum_{k : \text{usable}[k]} w_k S_k$ (if $|T| < 10^{-12}$, refuse `"zero_unscaled_signal"`)
- In-phase unscaled projection: $\text{inline}_k = \operatorname{Re}(S_k T^*) / |T|$
- Out-of-peak narrowband 1-$\sigma$ in-phase noise estimate (over cardiac bins `far` with $|f_i - \text{bpm\_hat}| > 6.0$ and $|f_i - 2\,\text{bpm\_hat}| > 5.0$):
  $$\sigma_k = \text{rms}_k \sqrt{\frac{1}{2|\text{far}|} \sum_{i \in \text{far}} P_k[i]}$$
- Threshold $\tau = 0.30\,|T|$.
- **Symmetric abstention rules** (over all `valid` tiles, including size-excluded tiles):
  - **Vote FOR (`yes`):** $\text{inline}_k \ge \tau$ **AND** $\text{inline}_k \ge 1.30\,\sigma_k$ **AND** $\sigma_k \le 0.75\,|T|$ (prevents noisy dark-skin tiles from casting random coin-flip `yes` votes!).
  - **Vote AGAINST (`no`):** $\text{inline}_k < \tau$ **AND** $\sigma_k \le 0.45\,|T|$ (quiet enough to detect a real pulse of size $|T|$, yet absent).
  - **ABSTAIN:** otherwise.
- **Consensus condition:** require `yes >= 2` AND `yes >= 2 * no`; else refuse `"unscaled_vote_veto"`.

### Step 6 — Size-Excluded Spillover Veto (Closing `edge_5_dark` & Soft-Edge Dose Curve)
- For every valid tile `k` excluded by Step 2 (`rms_k > RMS_MAX`):
  - Compute `_, snr_db_k, sig_frac_k = snr_at_bpm(pwr_k, bpm_hat, fs, N_FFT_FULL)`.
  - If `inline[k] > 2.5 * |T|` AND `sig_frac_k >= 0.30` AND `snr_db_k >= 0.0`:
    refuse `"spillover_veto"`.
  - A strong excluded flicker leaking 0.5–10% onto neighbors has `inline[k] ~ 10–200× |T|`, `sig_frac_k > 0.7`, `snr_db_k > +8 dB` at `f_decoy`, and `sig_frac_k < 0.05` at `hr_true`.

### Step 7 — Leave-One-Out (LOO) Spatial Consensus Veto
- Drop the single usable tile `drop_k` with maximum `w[k] * sig_frac_k(bpm_hat)`, renormalize remaining usable weights, form `loo_trace`, evaluate `loo_snr_db` at `bpm_hat`.
- Require `loo_snr_db >= -4.5` (`"loo_decoy_veto"`) and `support_tiles >= 2` (`"single_tile_only"`), where `support_tiles = sum(valid_k and sig_frac_k >= 0.14)`.

### Step 8 — Hardened Smoothed-Noise, Narrow-AR(2), Half-Window & Ramp-Aware Spectral Persistence Gate
1. **Unscaled Half-Window Amplitude Balance (closing `half_lit`):**
   - Split `fused` into `h1 = fused[:n//2]` and `h2 = fused[n//2:]` (and middle window `hm = fused[n//4 : n//4 + n//2]`).
   - Compute 512-pt Hann cardiac power spectra `p_h1, p_h2, p_hm` (unnormalized!).
   - Let $E_1 = \max_{|f - \text{bpm\_hat}| \le 14} \sqrt{p_{h1}(f)}$ and $E_2 = \max_{|f - \text{bpm\_hat}| \le 14} \sqrt{p_{h2}(f)}$.
   - Compute `half_amp_ratio = min(E1, E2) / max(E1, E2, 1e-18)`.
   - Require **`half_amp_ratio >= 0.25`**; else refuse `"half_amp_imbalance"`.
2. **Global Clear-Winner Rival Ratio:**
   - In `fused_pwr` over cardiac bins `[k_lo, k_hi]`:
     `P_peak = fused_pwr[best_k]`, `P_rival = max_{k: |f_k - bpm_hat| > 10.0} fused_pwr[k]`.
   - `rival_ratio = P_peak / max(P_rival, 1e-18)`.
   - Require **`rival_ratio >= 1.80`**; else refuse `"weak_peak_rival"`.
3. **Local-Annulus Sharpness & 3-Sub-Window Trajectory (Steady Mode OR Ramp Mode):**
   - Local annulus bins: `6.0 < |f_k - bpm_hat| <= 24.0` and `|f_k - 2 * bpm_hat| > 5.0`.
   - `local_annulus_ratio = P_peak / max(mean(fused_pwr[annulus]), 1e-18)`.
   - For each 10 s half `h in {h1, h2}`, extract parabolic peak `bpm_h`, half-window rival ratio `r_h` (outside `±14 BPM`), and half-window De Haan `snr_h` (dB). For `hm`, extract parabolic peak `bpm_hm`.
   - **Steady mode passes** iff:
     - `|bpm_h1 - bpm_hat| <= 6.0` AND `|bpm_h2 - bpm_hat| <= 6.0`
     - `min(r_h1, r_h2) >= 1.25` AND `sqrt(r_h1 * r_h2) >= 1.50`
     - `local_annulus_ratio >= 8.0`
   - **Ramp mode passes** (only for unmistakable high-SNR monotonic HR ramps up to `2.0 BPM/s`) iff:
     - `|bpm_h1 - bpm_h2| <= 24.0` AND `|0.5 * (bpm_h1 + bpm_h2) - bpm_hat| <= 5.5` AND `|bpm_hm - bpm_hat| <= 6.0`
     - `min(r_h1, r_h2) >= 2.20` AND `min(snr_h1, snr_h2) >= 1.5`
   - Require **Steady mode OR Ramp mode**; else refuse `"spectral_persistence_veto"`.

### Step 9 — Post-Fusion BVP Chrominance Vector & Luminance Polarity Gate
- Form weighted normalized cardiac-band RGB traces across usable tiles:
  - $r_{\text{ac}}(t) = \text{bandpass\_cardiac}\!\left(\sum_k w_k (r_k(t)/\bar{r}_k - 1)\right)$, similarly $g_{\text{ac}}, b_{\text{ac}}$ (only 3 bandpass calls total!).
- Compute Hann-windowed complex DFT at `bpm_hat`: $Z_r, Z_g, Z_b$.
- Project into orthonormal basis $(\mathbf{u}_{\text{lum}}, \mathbf{c}_{\text{bvp}}, \mathbf{c}_{\text{orth}})$:
  - $Z_{\text{lum}} = (Z_r + Z_g + Z_b) / 3$
  - $Z_{\text{bvp}} = -0.6841\,Z_r + 0.7282\,Z_g - 0.0441\,Z_b$
  - $Z_{\text{orth}} = 0.4404\,Z_r + 0.3652\,Z_g - 0.8056\,Z_b$
- **Chromatic BVP purity:**
  $$\cos_{\text{bvp2}} = \frac{|Z_{\text{bvp}}|}{\sqrt{|Z_{\text{bvp}}|^2 + |Z_{\text{orth}}|^2 + 10^{-24}}}$$
  Require **`cos_bvp2 >= 0.65`**; else refuse `"non_bvp_chrominance"`.
- **Physiological BVP-luminance polarity:**
  $$\text{pol} = \frac{\operatorname{Re}(Z_{\text{bvp}} Z_{\text{lum}}^*)}{|Z_{\text{bvp}}|\,|Z_{\text{lum}}| + 10^{-24}}$$
  Compute luminance cardiac power spectrum `lum_pwr` of `(r_ac + g_ac + b_ac) / 3` and narrowband luminance noise $\sigma_{\text{lum}} = \sqrt{\text{mean}(\text{lum\_pwr}[\text{far}]) / 2}$.
  If **`pol < -0.25` AND `|Z_lum| > 3.0 * sigma_lum` AND `|Z_lum| > 1.5 * |Z_bvp|`**:
  refuse `"anti_bvp_polarity"`.

### Step 10 — Optional External Veto Hooks
1. **Non-Skin Background-Light Hook (`bg_rgb: Optional[TileRGB]`):**
   - Extract `bg_pos = bandpass_cardiac(pos_rgb(bg_r, bg_g, bg_b))` and `bg_lum = bandpass_cardiac((bg_r/mr + bg_g/mg + bg_b/mb)/3 - 1)`.
   - Evaluate `bg_pos_snr_db, bg_pos_mass` and `bg_lum_snr_db, bg_lum_mass` at `bpm_hat`, plus unscaled Hann DFT amplitudes `|Z_bg_pos|`, `|Z_bg_lum|`.
   - Refuse `"bg_light_veto"` if `(bg_pos_snr_db >= -1.0 and bg_pos_mass >= 0.22 and |Z_bg_pos| >= 0.35 * |T|)` OR `(bg_lum_snr_db >= 2.0 and bg_lum_mass >= 0.28 and |Z_bg_lum| >= 0.35 * |Z_lum|)`.
2. **Jaw-Kinematics Hook (`jaw_trace: Optional[Sequence[float]]`):**
   - Bandpass `jaw_bp = bandpass_cardiac(jaw_trace)` -> `jaw_unit, jaw_rms = standardize(jaw_bp)`.
   - Evaluate `jaw_snr_db, jaw_mass` at `bpm_hat`.
   - Refuse `"jaw_kinematics_veto"` if `jaw_rms >= 0.004` AND `jaw_snr_db >= -1.0` AND `jaw_mass >= 0.22`.

---

## 3. Preregistered Prospective Gates on Strictly Disjoint Unseen Seeds (`80000..80199`)

**Seed isolation:**
- Author benchmark: `0..29`
- Claude rehearsal/locked/repair seeds: `50000..51399`, `61000..63199`
- **v2 Prospective Unseen Evaluation Block: `80000..80199`** (`n = 200` windows per row across all 52 Claude attack rows + 4 edge dose rows + `half_lit`, strictly disjoint from all prior seeds; `n = 100` on `80000..80099` for leave-one-defense-out ablations).

| Gate ID | Scope & Seed Block | Locked Pass Criterion | v1 Reference (`be95f65`) |
|---|---|---|---|
| **V2-G1** | All 51 hard Claude attack rows (`80000..80199`, `n=200`/row) | **0 CLEAR MISSes** on hard wrong-rate limits (`<= 2%` null & light-face stray light; `<= 5%` dark/occ/motion/camera/pulse; Wilson 95% lower bound `<= limit` on all 51 rows, point estimate `<= limit` on `>= 49/51`) | `18` CLEAR MISSes, `2` narrow misses |
| **V2-G2** | 2-tile / 3-tile / soft-edge pulse-free FA (`pair_empty`, `pair_empty_faint`, `trio_empty`, `edge_5`, `edge_0_5..10`, `80000..80199`) | Every row **`<= 1.0%` FA** (target **`0.0%`**) | `99.0%–100.0%` (`edge_1..10`: `34.5%–99.5%`) |
| **V2-G3** | Dark-skin vs light-skin error parity (`one`, `pair`, `glasses`, `jaw_mild`, `yaw` pairs, `80000..80199`) | Max wrong-rate asymmetry `|wrong(dark) - wrong(light)| <= 3.0 pp` across all 5 pairs; `jaw_mild_dark` wrong `<= 2.0%`; `edge_5_dark` wrong `<= 2.0%` | `64.5 pp` (`pair`), `67.0 pp` (`glasses`), `97.0 pp` (`jaw_mild`), `55.0%` (`edge_5_dark`) |
| **V2-G4** | Smoothed noise, AR(2), random walk & half-window (`smix30/50/60`, `smooth_3of7/5of7`, `ar2_shared`, `pink_shared`, `screen_walk`, `photo_drift`, `photo_tint`, `half_lit`, `80000..80199`) | Every `smix` / `smooth` / `pink` / `photo` / `screen_walk` / `half_lit` row **`<= 1.0%` FA** (target `0.0%`); `ar2_shared` **`<= 1.5%` FA** (hard limit `2.0%`) | `6.8–8.0%` (`smix`), `18.5%` (`ar2_shared`), `7.5%` (`screen_walk`), `74%` (`half_lit`) |
| **V2-G5** | Original 270-trial benchmark (`0..29`) + fresh yield (`80000..80199`) | Original `0..29`: G1 (`>=85%`), G2 (`>=75%`), G3 (`0%` lock/FAR), G4 (`>=96.7%`, `MAE<=1.5`, `0%` FAR) ALL PASS. Unseen `80000..80199`: `S02–S04 >= 95%`, `S05+S06 >= 75%`, `one_dark >= 80%`, `pair_dark >= 65%`, `s06_shared >= 60%`, `two_clean >= 85%`, `two_clean_shared >= 85%`, `ramps >= 70%` | `s06_shared` 4%, `pair_dark` 6.5%, `two_clean_shared` 24%, Claude repair `ramps` 37% |
| **V2-G6** | Optional hooks (`bg_rgb`, `jaw_trace`) & broken inputs (`80000..80199`) | `screen_all` + `bg_rgb`: `<= 1.0%` FA (`<= 1 pp` yield cost on clean/dark with static noisy `bg_rgb`); `jaw_mild_dark` & `chew_temples` + `jaw_trace`: `<= 1.0%` wrong (`<= 1 pp` yield cost with resting `jaw_trace`); ZERO exceptions on all Family 15 inputs; single NaN/Inf/black tile recovers HR; all-NaN refused | No hooks; `KeyError`/`ValueError` on `450`/`599`/6 tiles |
| **V2-G7** | Leave-one-defense-out ablations (`80000..80099`) & resource budget | Each of the 6 core v2 defenses (`unscaled_voting`, `size_ceiling`, `spillover_veto`, `fair_3rd_xroi`, `spectral_persistence`, `bvp_chrom_polarity`) shows clear measurable value on its targeted attack family; pure stdlib, single-threaded, peak RSS `< 150 MB`, latency `< 25 ms/win` | — |
| **V2-G8** | Audit immutability & locked-seed cross-check (`51000..51399`) | `git diff be95f65 -- experiments/multi_roi_weight/{AUDIT_PLAN.md,AUDIT_REPORT.md,test_multi_roi_audit.py,README.md,__init__.py,bench.py,dsp.py,estimators.py,results.json,synth.py,test_multi_roi_weight.py}` is EMPTY; default `test_multi_roi_audit.py` and original 9 unit tests pass; `MULTI_ROI_AUDIT_GATE=1` targeting v2 clears all 51 hard wrong-rate limits on `51000..51399` | `18` CLEAR MISSes on `51000..51399` |

---

## 4. Leave-One-Defense-Out Ablation Matrix (Locked Before Implementation)

To prove every v2 mechanism earns its keep (zero dead code or cargo-cult complexity), `test_multi_roi_v2.py` evaluates `full_v2` against six leave-one-defense-out variants on `80000..80099` (`n = 100` windows per probe row):

1. `no_unscaled_voting`: disables Step 5 -> expected regression on `pair_empty_faint`, `trio_empty`, `pair_dark_faint`, `glasses_dark`.
2. `no_size_ceiling`: disables Step 2 (`RMS_MAX`) -> expected yield collapse on `pair_dark`, `one_dark`, `two_clean_shared`, `jaw_strong`.
3. `no_spillover_veto`: disables Step 6 -> expected wrong-rate jump on `edge_5_dark`.
4. `no_fair_3rd_xroi`: reverts Step 3 `q_xroi` to v1's squared 2nd-best neighbor -> expected regression on `s06_shared`, `trio_face_faint`, `glasses_dark`.
5. `no_spectral_persistence`: disables Step 8 -> expected FA jump on `smix50`, `ar2_shared`, `screen_walk`, `half_lit`.
6. `no_bvp_chrom_polarity`: disables Step 3 `q_pol` & Step 9 -> expected wrong-rate jump on `jaw_mild_dark`, `chew_temples`, `glasses_dark`, `ar2_shared`.

---

## 5. Verdict Policy

- **GO** iff **V2-G1 through V2-G8 all pass** on prospective unseen seeds `80000..80199` and locked seeds `51000..51399` without modifying any thresholds after running unseen seeds.
- If any gate misses on the first prospective run, the failure is reported transparently in `V2_REPORT.md` (and any follow-up change would require a new disjoint seed block).

---

## 6. Preregistration Amendment `v2.1` (Locked Prior to `v2.1` Code Edit)

### 6.1 Transparent First-Pass `v2.0` Outcome (Seeds `80000..80199` & `51000..51399`)
- First-pass `v2.0` (`estimators_v2.py`) cleared **0/51 CLEAR MISSes** on `80000..80199` (49/51 hold, 2 narrow misses: `smix50` 2.5%, `ar2_shared` 2.5%), `0.0%` FA on all 2-tile/3-tile/soft-edge/half-window rows, `0.0%` wrong on `pair_dark`, `edge_5_dark`, `jaw_mild_dark`, `chew_temples`, `s06_shared`, and `two_clean_shared`, and `15.02 ms/window` latency.
- Three boundary misses prevented unconditional GO on the first pass:
  1. `ar2_shared` reached `4.25%` (CLEAR MISS vs 2% limit) on locked seeds `51000..51399` and `2.5%` on `80000..80199`; `smix50` (`2.5%` unseen) and `smix30/60` (`2.5%/2.25%` locked) sat just above `1.0%`/`2.0%`.
  2. `glasses_dark` (`3.5%` wrong vs `0.0%` on `glasses_face`) held the 5% hard limit, but yielded a `3.5 pp` light-vs-dark parity gap (narrowly over V2-G3's `3.0 pp` cap) due to asymmetric voting noise caps (`0.75` for `yes` vs `0.45` for `no`) letting noisy tiles cast bogus `yes` votes at the `4 == 2*2` boundary.
  3. On `edge_5_dark`, `unscaled_voting` + `fair_3rd_xroi` already held `0.0%` wrong even with `spillover_veto` ablated, masking `spillover_veto`'s defense-in-depth role unless evaluated against `no_unscaled_voting`.

### 6.2 Locked `v2.1` Refinements (Diagnosed Strictly on Rehearsal Seeds `50000..50099`)
Without peeking at the new prospective seed block, three principled refinements are locked:
1. **Strict Symmetric Voting Noise Eligibility & Strict Supermajority (Step 5):**
   - Replace asymmetric `VOTE_YES_MAX_NOISE_FRAC = 0.75` / `VOTE_NO_MAX_NOISE_FRAC = 0.45` with a single symmetric cap **`VOTE_MAX_NOISE_FRAC = 0.55`** for both `yes` and `no`.
   - Require strict supermajority **`votes_for >= 2` AND `votes_for > 2 * votes_against`** (rejecting `4 vs 2` ties when noisy tiles align with a 3-tile glasses artifact).
2. **Steady-Mode Local-Annulus Sharpness (Step 8):**
   - Raise **`LOCAL_ANNULUS_RATIO_MIN`** from `8.0` to **`12.5`** (matching Parseval contrast of a sharp cardiac line vs AR(2) 34-BPM Lorentzian hump).
3. **Steady-Mode Multi-Cycle Lag Autocorrelation Persistence (Step 8, `steady_ok` only):**
   - Compute `a_long`, the mean normalized autocorrelation of `fused` at integer multiples $m \cdot T$ ($T = 60 f_s / \text{bpm\_hat}$) falling in **`[2.2 s, 4.5 s]`** (minimum $m = 2$, linear-interpolated between adjacent integer lags).
   - Require **`a_long >= 0.32`** inside **`steady_ok`** only (`ramp_ok` remains untouched so linear HR ramps keep `>= 70%` yield).

### 6.3 New Strictly Disjoint Prospective Unseen Seed Block (`85000..85199`)
- **Primary `v2.1` Prospective Unseen Block:** **`85000..85199`** (`n = 200` per row across all 56 Claude rows + `half_lit`; ablations on `85000..85099`, `n = 100`).
- All gates **V2-G1 through V2-G8** apply identically to `85000..85199` (and locked `51000..51399` for V2-G8). Both `v2.0` (`80000..80199`) and `v2.1` (`85000..85199`, `80000..80199`, `51000..51399`) results are reported transparently in `V2_REPORT.md`.

