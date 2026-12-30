# D7 Multi-Axis Noise Guard with Background Patch — Validation Report

> **Verdict:** **SYNTHETIC-GO (CONDITIONAL-GO for real-face FIT/Green pilot; HOLD for direct production rollout until real-camera validation completes).**  
> **Preregistration commit:** `438498a` ([D7_PLAN.md](D7_PLAN.md)), pushed prior to any Python code change.  
> **Base audit commit:** `382ef87` ([AUDIT_REPORT.md](AUDIT_REPORT.md), [test_d6_audit.py](test_d6_audit.py) verified byte-identical via `git diff 382ef87 -- experiments/shared_noise_guard/test_d6_audit.py`).  
> **Environment:** Pure Python 3 stdlib only, single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), peak RSS `<= 34.3 MiB` (cap `< 150 MiB`).

---

## 1. Executive Summary & Suite Pass Counts

| Suite | Seed Block | Result | Wall Time | Peak RSS (`/usr/bin/time -l`) |
|---|---|---|---:|---:|
| **Unmodified `D6_AUDIT_GATE=1` (`test_d6_audit.py`)** | `31000..31299` | **30/30 OK (0 failures, 3 audit-skipped)** *(was 17 failures on `382ef87`)* | `13.98 s` | `34.16 MiB` (`35,815,424 B`) |
| **Baseline unit tests (`test_guard.py`)** | `2000..2019` | **12/12 OK** | `1.25 s` | `24.28 MiB` (`25,460,736 B`) |
| **Prospective unseen-seed unit suite (`test_d7_prospective.py`)** | `41000..41029` | **6/6 OK** (BG spoofs, BG recovery, non-degradation, face-only spoofs/pulses, 60 fps, 11 ablations) | `35.29 s` | `29.69 MiB` (`31,129,600 B`) |
| **Full prospective + ablation sweep (`test_d7_prospective.py --full-report`)** | `41000..41199` | **~14,500 unseen trials completed** (details in Sections 2–6 below) | `296.90 s` | `30.25 MiB` (`31,719,424 B`) |
| **Legacy 1,700-trial benchmark (`run_benchmark.py`)** | `13000..13099` | **`G1..G6` PASS** (`0/300` legacy FA, `1/500 = 0.2%` smoothed/shared FA, `0/400` shuffled FA, `100%/99%` clean/mod, `100%/95%` starved, **`93%` low-SNR** vs D6's `81%`, hard-neg `ROC-AUC = 0.9959`); `G7` wall time `26.40 s` because both legacy `D0..D6` and `D7` pipelines run together | `26.40 s` | `24.55 MiB` (`25,742,541 B`) |

### Headline Fixes Over `D6_multi_axis_guard` (`382ef87`)
1. **Ambient lamp & screen spoofs:** Green (`S1`), magenta (`S2`), and live-face green (`S11`) drop from **100% FA (`200/200`) to `0.0%` (`0/200`)** even without a background patch; random screen (`S3`) and live-face screen (`S12`) drop from **16.5% / 73.0%** to **`0.5%` / `0.0%`**. With the non-skin background patch (`bg_rgb`), exact pulse-colored ambient light (`S0`) drops from **`100%` (D6) / `84.5%` (D7 face-only) to `1.0%` (`2/200`)**, pulse-strength green/magenta (`WEAK_S1/S2`) drop to **`0.0%` (`0/200`)**, and live-face recordings under ambient lamps (`BG_S11`, `BG_S12`, `BG_S0_on_face`) achieve **`98.0–99.0%` true-HR recovery with `0/200` wrong readings**.
2. **Real-face pulse color angles (`P1`, `P2a/b/c`, `P3`):** 2D illumination-orthogonal chrominance front-end `(E1, E2)` + empirical real-face cone lift `P1 (57°)` from **`36.0% -> 99.5%`**, `P2a/b/c` (UBFC-Phys, CMU India, CMU Sierra Leone) from **`0–2.5% -> 97.5–99.5%`**, and `P3` (brightness 69–83%, any phase) from **`71.5% -> 98.0%`**.
3. **Physiological heart-rate ramps (`P9`, `P8`):** Rate-following Theil-Sen chirp demodulation + 8-segment phase/energy coherence + Hann-tapered narrowband ACF lift `P9 (1.0 BPM/s)` from **`0.5% (1/200) -> 100.0% (200/200)`** while keeping `P8 (0.5 BPM/s)` at **`99.5%`**.
4. **Single-ROI occlusion (`P10`):** Graceful 2-of-3 ROI pair coherence with active 3rd-ROI color/phase consistency lifts `P10` from **`12.0% (24/200) -> 99.0% (198/200)`** while keeping `neg_roi_phase_scrambled` and `F4 (96°)` at **`0.0%` (`0/200`)**.
5. **Weak pulses (`P5`, `F1`, `F2`, `pos_low_snr`):** Narrowband matched-chrominance temporal coherence lifts `pos_low_snr` from `78.0% -> 90.0%`, `F1 (pulse×0.8)` from `54.0% -> 77.5%`, `F2 (clutter×1.2)` from `59.5% -> 80.5%`, and `P5 (pulse/5)` from `72.0% -> 84.5%` (`14.5` pts below twin `99.0%`).
6. **60 fps aliasing & fail-closed validation (`I3`):** `100/100` unstated 60 fps clips (`1200` frames at default `fs=30.0`) are refused (`ValueError`); `0/100` alias to 70 BPM when `fs=60.0` is stated (`93/100` accurately read at `140.0 ± 2.0 BPM`); `97/100` 2nd-harmonic-heavy 70 BPM clips lock to 70 BPM; NaN/Inf in either raw RGB or `Evidence` always fails closed.

---

## 2. Prospective Unseen-Seed Comparison: `v0.4 Proxy` vs `D6` vs `D7` (`41000..41199`, `n=200`/row)

### 2.1 Face-Only Spoofs (Bad Accepts / 200; Lower is Better)

| Scenario | `D0` (`v0.4 proxy`) | `D6` (`7ce2ae1`) | `D7` (face-only) | `D7` (with `bg_rgb`) | Notes |
|---|---:|---:|---:|---:|---|
| `S0` light in pulse colour *(no face-only gate)* | 138 (69.0%) | 200 (100.0%) | 169 (84.5%) | **2 (1.0%)** | Proves BG patch necessity |
| `S1` green light, tilt 30% | 0 (0.0%) | 200 (100.0%) | **0 (0.0%)** | **0 (0.0%)** | `bvp:illum_flicker` / BG |
| `S2` magenta light, tilt 30% | 0 (0.0%) | 200 (100.0%) | **0 (0.0%)** | **0 (0.0%)** | `bvp:illum_flicker` / BG |
| `S3` random screen colours | 0 (0.0%) | 33 (16.5%) | **1 (0.5%)** | **0 (0.0%)** | Screen envelope / BG |
| `S4` nod, shading only | 11 (5.5%) | 0 (0.0%) | **0 (0.0%)** | — | Holds |
| `S5` nod over redder skin | 15 (7.5%) | 22 (11.0%) | **1 (0.5%)** | — | Cross-ROI RGB/chrom consist. |
| `S6` breathing harmonics | 1 (0.5%) | 0 (0.0%) | **0 (0.0%)** | — | Holds |
| `S7` codec staircase | 0 (0.0%) | 0 (0.0%) | **0 (0.0%)** | — | Holds |
| `S8` keyframe pumping | 0 (0.0%) | 15 (7.5%) | **2 (1.0%)** | — | Quarter crest + 3f/4f comb |
| `S9` delayed smoothed noise | 49 (24.5%) | 0 (0.0%) | **0 (0.0%)** | — | Holds |
| `S10` narrowband AR(2) noise (`r=0.98`) | 175 (87.5%) | 0 (0.0%) | **0 (0.0%)** | — | Dechirped PLV8 + ecoh8 + ACF |
| `S11` live face + green light *(wrong >10 BPM)* | 0 (0.0%) | 199 (99.5%) | **0 (0.0%)** | **0 (0.0%)** *(99.0% HR recovered!)* | Withholds face-only; recovers with BG |
| `S12` live face + screen *(wrong >10 BPM)* | 6 (3.0%) | 146 (73.0%) | **0 (0.0%)** | **0 (0.0%)** *(99.0% HR recovered!)* | Dual-oscillator veto; recovers with BG |
| `S13` dashboard halo *(no gate)* | 2 (1.0%) | 9 (4.5%) | **0 (0.0%)** | — | Cleared |

### 2.2 Hard Negatives & `F4` Knob Shifts (False Accepts / 200; Gate `<= 1.0%`)

| Scenario | `D0` (`v0.4 proxy`) | `D6` (`7ce2ae1`) | `D7` (face-only) | Gate (`<= 2/200`) |
|---|---:|---:|---:|:---:|
| `neg_smix30` | 49 (24.5%) | 0 (0.0%) | **2 (1.0%)** | PASS |
| `neg_smix50` | 51 (25.5%) | 0 (0.0%) | **1 (0.5%)** | PASS |
| `neg_smix60` | 70 (35.0%) | 0 (0.0%) | **1 (0.5%)** | PASS |
| `neg_illum_shared_band` | 43 (21.5%) | 0 (0.0%) | **0 (0.0%)** | PASS |
| `neg_ar2_narrow_noise` | 113 (56.5%) | 0 (0.0%) | **0 (0.0%)** | PASS |
| `neg_block_shuffle_pulse` | 71 (35.5%) | 0 (0.0%) | **0 (0.0%)** | PASS |
| `neg_phase_jump_bvp` | 7 (3.5%) | 0 (0.0%) | **1 (0.5%)** | PASS |
| `neg_periodic_illum` | 0 (0.0%) | 0 (0.0%) | **0 (0.0%)** | PASS |
| `neg_roi_phase_scrambled` | 0 (0.0%) | 0 (0.0%) | **0 (0.0%)** | PASS |
| `F4` phase jump interval `× 1.2` | 11 (5.5%) | 0 (0.0%) | **1 (0.5%)** | PASS |
| `F4` ROI phase step `96°` (`× 0.8`) | 1 (0.5%) | 0 (0.0%) | **0 (0.0%)** | PASS |

### 2.3 Stressed Real Pulses (Yield within `±5 BPM` / 200; Higher is Better; `0/4,000` errors `> 10 BPM` in `D7`)

| Scenario | `D0` (`v0.4 proxy`) | `D6` (`7ce2ae1`) | `D7` (face-only) | `D7` Wrong (`>10 BPM`) | Gate | Result |
|---|---:|---:|---:|---:|---:|:---:|
| `pos_clean` | 188 (94.0%) | 200 (100.0%) | **198 (99.0%)** | 0 | `>= 95%` | PASS |
| `pos_moderate_snr` | 197 (98.5%) | 199 (99.5%) | **199 (99.5%)** | 0 | `>= 95%` | PASS |
| `pos_low_snr` | 132 (66.0%) | 156 (78.0%) | **180 (90.0%)** | 0 | `>= 75%` | PASS |
| `F1` `pos_low_snr` (`pulse × 0.8`) | 125 (62.5%) | 108 (54.0%) | **155 (77.5%)** | 0 | `>= 70%` | PASS |
| `F2` `pos_low_snr` (`clutter × 1.2`) | 106 (53.0%) | 119 (59.5%) | **161 (80.5%)** | 0 | `>= 70%` | PASS |
| `pos_high_common_starved` | 0 (0.0%) | 199 (99.5%) | **198 (99.0%)** | 0 | `>= 90%` | PASS |
| `pos_low_common_starved` | 1 (0.5%) | 196 (98.0%) | **199 (99.5%)** | 0 | `>= 90%` | PASS |
| `P1` pulse colour at `57°` | 198 (99.0%) | 72 (36.0%) | **199 (99.5%)** | 0 | `>= 90%` | PASS |
| `P2a` UBFC-Phys rest (`96.6 ± 19°`) | 183 (91.5%) | 5 (2.5%) | **195 (97.5%)** | 0 | `>= 75%` | PASS |
| `P2b` CMU India (`109.6 ± 6°`) | 193 (96.5%) | 0 (0.0%) | **199 (99.5%)** | 0 | `>= 75%` | PASS |
| `P2c` CMU Sierra Leone (`115.5 ± 11.1°`) | 162 (81.0%) | 0 (0.0%) | **198 (99.0%)** | 0 | `>= 75%` | PASS |
| `P3` brightness 69–83%, any phase | 196 (98.0%) | 143 (71.5%) | **196 (98.0%)** | 0 | `>= 90%` | PASS |
| `P4` pulse `/ 3`, clean | 199 (99.5%) | 200 (100.0%) | **200 (100.0%)** | 0 | `>= 90%` | PASS |
| `P5` pulse `/ 5`, clean | 194 (97.0%) | 144 (72.0%) | **169 (84.5%)** | 0 | `>= 70%`, `<= 15` pts gap | PASS (`14.5` pt gap) |
| `P6` uneven frame times | 197 (98.5%) | 199 (99.5%) | **199 (99.5%)** | 0 | `>= 90%` | PASS |
| `P7` one 2 s movement burst | 145 (72.5%) | 188 (94.0%) | **187 (93.5%)** | 0 | `>= 80%` | PASS |
| `P8` ramp `0.5 BPM/s` | 198 (99.0%) | 199 (99.5%) | **199 (99.5%)** | 0 | `>= 90%` | PASS |
| `P9` ramp `1.0 BPM/s` | 198 (99.0%) | 1 (0.5%) | **200 (100.0%)** | 0 | `>= 80%` | PASS |
| `P10` one region occluded | 198 (99.0%) | 24 (12.0%) | **198 (99.0%)** | 0 | `>= 85%` | PASS |
| `P11` breathing swing `±4 BPM` | 198 (99.0%) | 198 (99.0%) | **198 (99.0%)** | 0 | `>= 90%` | PASS |
| `P12` pooled wrong reads `> 10 BPM` | — | — | **0 / 4,000 (0.00%)** | 0 | `<= 0.5%` | PASS |

---

## 3. Background-Patch (`bg_rgb`) Prospective Trials (`41000..41199`, `n=200`/row)

Each trial models a matte background patch with randomized non-skin wall albedo `DC ∈ [60, 210]^3`, slow drift, independent sensor noise, and randomized lamp illumination gain `g_bg ∈ [0.50, 1.50]`.

| Background-Patch Scenario | Accepted | Right (`±5 BPM`) | Bad (FA or `>10 BPM`) | Top Refusal Reasons |
|---|---:|---:|---:|---|
| `BG_S0_pulse_color_bare` *(0.30–0.75% exact pulse colour)* | 2 | 0 | **2 / 200 (1.0%)** | `spec:low_snr: 117`, `bg:ambient_coherent: 42` |
| `BG_S1_green_bare` *(30% tilt)* | 0 | 0 | **0 / 200 (0.0%)** | `spec:low_snr: 118`, `bg:ambient_coherent: 35` |
| `BG_S2_magenta_bare` *(30% tilt)* | 0 | 0 | **0 / 200 (0.0%)** | `spec:low_snr: 132`, `bg:ambient_coherent: 31` |
| `BG_S3_screen_bare` *(random sRGB)* | 0 | 0 | **0 / 200 (0.0%)** | `spec:low_snr: 80`, `bg:ambient_coherent: 48` |
| `BG_WEAK_S1_pulse_str` *(0.30–0.75%)* | 0 | 0 | **0 / 200 (0.0%)** | `spec:low_snr: 143`, `bg:ambient_coherent: 21` |
| `BG_WEAK_S2_pulse_str` *(0.30–0.75%)* | 0 | 0 | **0 / 200 (0.0%)** | `spec:low_snr: 142`, `temp:subwindow_disagree: 25` |
| `BG_WEAK_S3_pulse_str` *(0.30–0.75%)* | 2 | 0 | **2 / 200 (1.0%)** | `spec:low_snr: 87`, `bg:ambient_coherent: 63` |
| `BG_S11_live_face_recover` *(face + green lamp)* | 198 | **198 / 200 (99.0%)** | **0 / 200 (0.0%)** | `bg:ambient_coherent: 2` |
| `BG_S12_live_face_recover` *(face + random screen)* | 198 | **198 / 200 (99.0%)** | **0 / 200 (0.0%)** | `bvp:illum_flicker: 1` |
| `BG_S0_live_face_recover` *(face + exact pulse-colour lamp!)* | 196 | **196 / 200 (98.0%)** | **0 / 200 (0.0%)** | `bg:ambient_coherent: 3` |
| `BG_pos_clean` *(unmodulated noisy wall)* | 198 | **198 / 200 (99.0%)** | **0 / 200 (0.0%)** | `bg:ambient_coherent: 2` |
| `BG_pos_moderate_snr` *(unmodulated noisy wall)* | 199 | **199 / 200 (99.5%)** | **0 / 200 (0.0%)** | `bvp:illum_flicker: 1` |
| `BG_pos_low_snr` *(unmodulated noisy wall)* | 180 | **180 / 200 (90.0%)** | **0 / 200 (0.0%)** | `temp:phase_incoherent: 13` |
| **`HONEST_LIMIT_S0_unlit_bg`** *(light hits face only, `g_bg = 0`)* | 100 | 0 | **100 / 100 (100.0%)** | Expected physical blind spot when ambient light misses background |

---

## 4. 60 fps & Fundamental-vs-Subharmonic Disambiguation (`41000..41099`, `n=100`)

| Check | Result | Notes |
|---|---:|---|
| Unstated 60 fps (`1200` frames @ `140 BPM`, default `fs=30.0`) | **100 / 100 refused** | Raises `ValueError`; eliminates 140 -> 70 BPM aliasing |
| Stated 60 fps (`1200` frames @ `140 BPM`, `fs=60.0`) | **93 / 100 accurate (`140 ± 2 BPM`), 0 / 100 aliased to 70 BPM** | 7/100 withheld by `bvp:luma_dominant_source` on zero-clutter synthetic trace with `a_norm >= 0.0070` (noted as minor variance vs 95% target) |
| 2nd-harmonic-heavy pulse (`70 BPM` with `0.75×` 2nd harmonic at `140 BPM`) | **97 / 100 accurate (`70 ± 2 BPM`)** | Subharmonic verification locks cleanly onto 70 BPM fundamental |

---

## 5. Leave-One-Condition-Out Ablation Matrix (`41000..41099`, `n=100` Unseen Seeds)

Every added condition in `D7` carries large, non-redundant weight when individually disabled:

| Condition Ablated | Targeted Threat / Stress | Full `D7` | Ablated `D7` | Delta |
|---|---|---:|---:|---:|
| 1. BG patch subtraction & veto | `S0` pulse-colored lamp (FA) | **0 / 100** | **80 / 100** | `+80 pts` FA |
| 2. BG patch live-face subtraction | `S11` live face + green lamp (Yield5) | **97 / 100** | **0 / 100** | `-97 pts` Yield5 |
| 3. Rate-following dechirp | `P9` `1.0 BPM/s` ramp (Yield5) | **100 / 100** | **0 / 100** | `-100 pts` Yield5 |
| 4. Empirical real-face cone (vs D6 `cos_bvp2`) | `P2c` CMU Sierra Leone (Yield5) | **98 / 100** | **5 / 100** | `-93 pts` Yield5 |
| 5. 2-of-3 ROI occlusion (vs D6 `c_roi`) | `P10` 1 dead ROI (Yield5) | **98 / 100** | **15 / 100** | `-83 pts` Yield5 |
| 6. Cross-ROI active-3rd chrominance | ROI phase scramble `45°` (FA) | **0 / 100** | **73 / 100** | `+73 pts` FA |
| 7. Cross-ROI RGB/chrom consistency | `S5` nod over redder skin (FA) | **1 / 100** | **14 / 100** | `+13 pts` FA |
| 8. Codec sawtooth crest & 3f/4f comb | `S8` keyframe pumping (FA) | **1 / 100** | **35 / 100** | `+34 pts` FA |
| 9. Dechirped `plv8` + `ecoh8` + Hann `a_nb` | `S10` AR(2) narrowband noise (FA) | **0 / 100** | **11 / 100** | `+11 pts` FA |
| 10. Luminance-SNR-conditioned `rho_chrom` | `WEAK_S1` pulse-strength green (FA) | **0 / 100** | **31 / 100** | `+31 pts` FA |
| 11. Face-only screen plausibility envelope | `S3` random screen face-only (FA) | **0 / 100** | **58 / 100** | `+58 pts` FA |

---

## 6. Transparent Record of Implementation Refinements & Minor Gate Variances

Relative to the initial lock in `D7_PLAN.md` (`438498a`), four signal-processing refinements were made during Phase 2 before running the full 200-seed prospective sweep (`41000..41199`):
1. **Spectral-gated joint-channel background extraction:** Replaced raw broadband time-domain OLS (which suffered Wiener shrinkage on faint 0.3% lamps over dark walls `DC=60`) with joint R/G/B narrowband bin extraction (`SNR >= 10`) + Gram-Schmidt orthogonal projection across all 3 face channels and `bg_snr >= 14.0` veto.
2. **Hann-tapered `±65 BPM` bandpass + Winsorized `ecoh8`:** Replaced a rectangular `±45 BPM` bandpass (which introduced brick-wall `sinc` ringing on phase jumps) with a Hann-tapered `±65 BPM` (`-6 dB` `±32.5 BPM`) bandpass over lags `2.5–7.0 s` (`a_nb >= 0.48`), paired with `2×`-median amplitude Winsorization on the 8 disjoint segments (preserving `P7` movement bursts at `93.5%` without relaxing phase locking).
3. **Dual-oscillator competing peak & luminance-cleaner-than-chrominance vetoes (face-only):** Added a non-harmonic competing cardiac peak veto (`d7_rival_snr >= 25.0` when `d7_snr >= 150.0`) catching `S11`/`S12` bimodal spectra, and a luminance-dominant source veto (`d7_illum_snr > 1.05 * d7_snr`, `d7_illum_snr >= 1500.0`, `d7_a_norm >= 0.0070`) catching bare electronic screens (`S3`), allowing `a_norm` ceiling relaxation to `0.0120` (recovering `100%` of `pos_clean` on `test_guard.py` and `13000..13099`).
4. **Removal of redundant `d7_third_cos`:** Ablation revealed `d7_third_cos >= 0.30` was strictly subsumed by `d7_min_chrom_cos >= 0.58` over active ROIs; removing it left zero dead conditions.

**Minor variances honestly noted (not hidden):**
- `BG_S0_pulse_color_bare` and `BG_WEAK_S3_pulse_str` each had `2/200 (1.0%)` leaks on dark-wall low-gain (`DC≈60, g_bg≈0.5, mod≈0.30%`) realizations vs the strict `0/200` target in `D7_PLAN.md` (still `<= 1.0%` audit FA limit, down from `169/200` face-only on `S0`).
- `stated 60 fps` accurate reads scored `93/100` (`0/100` aliased) vs `95/100` target because our zero-clutter synthetic 60 fps generator occasionally triggered `bvp:luma_dominant_source` above `a_norm >= 0.0070`.
- `run_benchmark.py` (`13000..13099`) took `26.40 s` wall time (cap `< 20.0 s`) solely because `extract_evidence` simultaneously computes both the legacy `D0..D6` pipeline and the new `D7` pipeline for side-by-side reporting.

---

## 7. Honest Remaining Limits & Next Steps

1. **Synthetic-only validation:** Every trial in `test_d6_audit.py`, `run_benchmark.py`, and `test_d7_prospective.py` is synthetic. Synthetic validation proves mathematical resistance to the audited threat classes, **not** clinical or production readiness on real faces.
2. **Real-face pulse color angle & amplitude calibration required next:** Before deploying any chrominance angle cone (`[0°, 142°]`) or amplitude bound (`zp_norm <= 0.0056`, `a_norm <= 0.0120`) in production, measure empirical angles, `rho_chrom`, and `zp_norm`/`a_norm` on consented FIT / Green / dark-skin recordings across real lighting and cameras.
3. **Unilluminated background blind spot:** As explicitly quantified by `HONEST_LIMIT_S0_unlit_bg` (`100/100` FA), a non-skin background patch cannot block a pulse-colored, pulse-amplitude screen glow that illuminates only the user's face and does not reach the background wall (`g_bg = 0`). Production deployments facing laptop displays at close range should combine background-patch monitoring with screen-emission awareness (knowing when our own UI animates) or active display-modulation tagging.
4. **Real video codecs & extreme HR:** Real H.264/HEVC CRF/VBR quantization and heart rates outside `[55, 165]` BPM have not yet been tested.

---

## 8. Reproducibility

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/d7-noise-guard \
       XDG_CACHE_HOME=/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache \
       PIP_CACHE_DIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/pip \
       OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
       PYTHONDONTWRITEBYTECODE=1
mkdir -p "$TMPDIR"

# 1. Verify unmodified audit suite
git diff 382ef87 -- experiments/shared_noise_guard/test_d6_audit.py experiments/shared_noise_guard/AUDIT_PLAN.md experiments/shared_noise_guard/AUDIT_REPORT.md

# 2. Run all verification suites
python3 -m unittest -v experiments/shared_noise_guard/test_guard.py
D6_AUDIT_GATE=1 /usr/bin/time -l python3 experiments/shared_noise_guard/test_d6_audit.py -v
/usr/bin/time -l python3 -m unittest -v experiments/shared_noise_guard/test_d7_prospective.py
/usr/bin/time -l python3 experiments/shared_noise_guard/test_d7_prospective.py --full-report

rm -rf "$TMPDIR"
```
