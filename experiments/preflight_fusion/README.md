# Preregistration Lock: Composite Preflight Fusion Benchmark (Multi-ROI + Flicker V1–V4 + Screen-Glow CG1–CG6 + Jaw Veto P0/P1)

> **Status:** PREREGISTRATION LOCK (committed and pushed **prior** to writing any benchmark or pipeline Python code)
> **Date:** 2026-12-29 · **Branch:** `qxlsz/sprint-preflight-fusion-bench` (base `origin/main` `19f8449`)
> **Locked Source Prototypes:**
> 1. Label-free anatomical 7-tile multi-ROI quality weighting — `origin/qxlsz/sprint-multi-roi-weighting` (`9683594`, `experiments/multi_roi_weight/`)
> 2. Row-aligned LED PWM flicker veto Rules V1–V4 (`UNIFIED_FLOOR_CONFIG`) — `origin/qxlsz/sprint-led-flicker-veto-proto` (`923f375`, `experiments/flicker_veto/`)
> 3. Fairness-calibrated screen-glow & low-CRI capture gates CG1–CG6 + `detect_awb_step` — `origin/qxlsz/sprint-screen-glow-gate` (`2746812`, `experiments/screen_glow_gate/`)
> 4. Microphone-free jaw-kinematics spectral veto P0 + conditional upper-forehead fallback P1 — `origin/qxlsz/sprint-jaw-kinematics-veto` (`1b43878`, `experiments/jaw_veto/`)
>
> **Isolation & Runtime Contract:** Pure Python 3 standard library only under `experiments/preflight_fusion/`; zero third-party dependencies; zero production edits (`mac_app/`, `macpulse/`, `pulse/`, `webapp/`, `browser/` untouched); microphone OFF; `Personalize` paused; zero participant/holdout video data; strictly single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`); external temp/cache paths only (`/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/preflight-fusion`, cleaned on exit); peak RSS `< 150 MB`; full split wall time `< 20 s`.

---

## 1. Objective & Research Questions

Each of the four signal-protection prototypes above passed 100% of its locked gates in isolation, yet real webcam desk sessions frequently combine multiple confounders simultaneously (e.g., Fitzpatrick V–VI skin + dim 2700 K tungsten + mild head sway; glasses glare + 1-cheek occlusion; casual talking + 60 Hz KSF LED flicker; 2-tile correlated screen reflection + mild jaw motion).

This preregistered synthetic benchmark tests four concrete interaction hypotheses:

1. **Multiplicative FVR Collapse (Naive Parallel AND-Gating):** Running all four prototypes independently in parallel and accepting only when all four accept multiplies false vetoes across four redundant rPPG quality gates—disproportionately collapsing valid yield on **Fitzpatrick V–VI** dark skin and destroying **P1 upper-forehead talking recovery** (where legacy 3-ROI gates inside `flicker_veto` reject cheek deformation).
2. **Ordered 3-Stage Composite Fusion:** Ordering non-overlapping guard responsibilities (**Stage 1** ambient/capture preflight -> **Stage 2** kinematic veto & ROI routing -> **Stage 3** unified soft multi-ROI fusion + mandatory post-candidate cross-stage verification) preserves low compound FAR (`<= 1%`) without collapsing clean Fitzpatrick V–VI yield (`FVR <= 5%`, parity gap vs FST I–II `<= 5 pp`) or recoverable compound yield (`>= 85%`, `MAE <= 1.5 BPM`).
3. **Zero-Bypass Contract Under P1 Forehead Fallback:** Switching active ROIs from all 7 sub-tiles to the 3 upper-forehead sub-tiles during casual talking must **never** bypass Stage 1 LED flicker veto Rules V1–V4 or CG4 peak matching when 60 Hz KSF flicker co-occurs with speech.
4. **Honest Seam Exposure (Localized 1-Tile vs 2-Tile Correlated Artifacts):** Explicitly measure where `CG5` (`delta_c_lr_dyn`) trades recoverability for conservatism on localized 1-tile cheek flicker + opposite-cheek occlusion, and where 2-tile correlated screen reflections exceed single-tile Leave-One-Out (LOO) consensus (`LOO_MIN_SUPPORT_TILES = 2`) and must be caught by Stage 1 (`CG4`/`CG2`) or safely bypassed to clean forehead via Stage 2 (`P1`).

---

## 2. Unified Spatial & Physical Forward Model

Every synthetic trial models a **20.0 s** capture window (`N = 600` frames at nominal `30.0 fps`, with exact per-frame timestamps `times` supporting `29.97003 fps`, `29.70 fps` VFR sag, and stochastic jitter) over a unified sensor geometry bridging all four source branches:

| Region Group | Channels | Role Across Stages |
|---|---|---|
| **7 Anatomical Skin Sub-Tiles** (raw + CG2 highlight-masked RGB + `f_clip` fraction) | `0: fh_left`, `1: fh_center` (glabella), `2: fh_right`, `3: lc_upper` (L malar), `4: lc_lower` (L buccal), `5: rc_upper` (R malar), `6: rc_lower` (R buccal) | Stage 3 7-tile soft fusion; coarse 3-ROI aggregation (`FH={0,1,2}`, `LC={3,4}`, `RC={5,6}`) for Stage 1 CG1–CG5 & `detect_awb_step`; upper-forehead group `{0,1,2}` for Stage 2 P1 fallback |
| **4 Row-Aligned Bilateral Background Patches** + hygiene metadata | `L1, R1` at forehead rows `y ∈ [0.2455, 0.3050]` (`ȳ = 0.27525`); `L2, R2` at cheek rows `y ∈ [0.3925, 0.4520]` (`ȳ = 0.42225`) | Stage 1 `flicker_veto` Rules V1/V2/V4 (`L1,R1,L2,R2`) and Stage 1 `CG4`/`CG6` (`L2,R2` periphery chromaticity & background luma) |
| **32 Non-Face Rolling-Shutter Row Luma Bins** | `rs_row_luma[0..31]` spanning `y ∈ [0, 1]` with static vertical wall albedo texture (`±15%` gradient + sinusoid) | Stage 1 `flicker_veto` Rule V3 2D spatiotemporal traveling-wave banding detector (`|f_y| ∈ [0.5, 12.0]` cycles/frame) |
| **8 Microphone-Free 30 fps Landmark Kinematics** | `d_jaw`, `mar`, `lip_strain`, `brow_height`, `yaw_deg`, `pitch_deg`, `forehead_skin_frac`, `cheek_skin_frac` | Stage 2 `jaw_veto` P0 spectral veto (chewing, head-bob, peak collision) and P1 upper-forehead fallback + brow/pose/occlusion guardrails |

### Optical, Melanin, Illuminant & Noise Parameters (Anchored to Source Branches)
- **Fitzpatrick Skin Strata (`2746812`):**
  - `FST12` (I–II): relative diffuse green albedo `0.95–1.10`, `R/G = 1.14`, `B/G = 0.92`, BVP green AC/DC `0.0040–0.0048`.
  - `FST34` (III–IV): relative diffuse green albedo `0.68–0.84`, `R/G = 1.16`, `B/G = 0.84`, BVP green AC/DC `0.0031–0.0038`.
  - `FST56` (V–VI): relative diffuse green albedo `0.36–0.48`, `R/G = 1.18`, `B/G = 0.74`, BVP green AC/DC `0.0022–0.0028` (realistic ~0.55× melanin contrast attenuation + lower diffuse luminance).
- **Per-Tile Anatomical Perfusion & Shading (`9683594`):**
  - Perfusion weights: `(0.94, 1.12, 0.94, 1.10, 0.85, 1.10, 0.85)` for `(fh_left, fh_center, fh_right, lc_upper, lc_lower, rc_upper, rc_lower)`.
  - Overhead lighting shading multipliers: `(0.92, 1.08, 0.92, 1.06, 0.86, 1.06, 0.86)`.
- **Illuminant Spectral Profiles (`2746812` & `ee6c68f`):**
  - `xdr_static`: `u_pbv = (0.27, 0.85, 0.46)`, `skin_tint = (1.06, 1.00, 0.90)`, `awb_b_gain = 1.34`, `bvp_contrast = 1.09`.
  - `tungsten_2700k`: `u_pbv = (0.33, 0.80, 0.50)`, `skin_tint = (1.66, 1.00, 0.54)` (`c_RG ≈ +0.51`, `c_BG ≈ -0.62`, triggering CG3 Tier-1 warm adaptation), `awb_b_gain = 2.97`, `bvp_contrast = 1.04`.
  - `low_cri_led` (`Ra ≈ 72`, `R9`-starved YAG:Ce): `u_pbv = (0.58, 0.73, 0.37)`, `skin_tint = (0.98, 1.00, 1.02)`, `awb_b_gain = 1.57`, `bvp_contrast = 0.92`, `ccm_noise_mult = 1.65`.
- **KSF:Mn⁴⁺ 60 Hz LED Flicker & Rolling-Shutter Transfer (`923f375`):**
  - Exact exposure-integration `sinc(f_m T_exp)`, vertical patch-averaging `sinc(f_m T_ro Δy_span)`, rolling-shutter readout instant `t_n + ȳ T_ro` (`T_ro = 10 ms`, `T_exp = 4 ms`), first-order KSF:Mn⁴⁺ red-phosphor decay `τ = 8.1 ms`, and dual-illuminant office mix (`beta_ac = 0.55`).
- **Physiological BVP & Sensor Quantization:**
  - Ground-truth HR `f_hr ∈ [62, 118] BPM` with slow respiratory HRV (`±0.5 BPM` at `0.15–0.22 Hz`) and 2nd harmonic (`0.24×`).
  - Photon shot noise + read noise scaled by `awb_b_gain` and `ccm_noise_mult`, 8-bit rail clamping to `[0, 255]`.

---

## 3. Locked Ordered Composite Pipeline Architecture

### 3.1 Proposed Architecture: `ordered_composite`

```text
  Raw 7-Tile RGB + f_clip + 4 Row-Aligned BG + 32 RS Rows + Timestamps + 8 Kinematics
                                       │
                                       ▼
 ┌─────────────────────────────────────────────────────────────────────────┐
 │ STAGE 1: Ambient & Capture Preflight (Unconditional Fail-Closed Gate)   │
 │  • Resample to uniform 30.0 Hz grid (N=600) & BG patch hygiene (Step B) │
 │  • Flicker Rule V4: Pre-resample VFR danger-zone classifier             │
 │  • CG2: Highlight-masked RGB (exclude max(R,G,B)>=248); abstain if      │
 │         >=2/3 coarse ROIs have f_clip > 0.20; drop forehead if > 0.35   │
 │  • Legacy detect_awb_step on 3 coarse masked ROIs (exact quorum)        │
 │  • CG1 (fairness-calibrated): hard floor (Y<26|G<22|min<10) OR joint    │
 │         (Y<50|G<44|min<20) & sigma_hf_G>0.0028 on >=2/3 coarse ROIs     │
 │  • CG3: Tier-2 abstain (c_rg>0.85|<-0.10, c_bg>0.30|<-1.10, hf>0.0055); │
 │         Tier-1 flag cg3_tier1_warm (0.45<c_rg<=0.85 | c_bg<-0.55 |      │
 │         rho_b>2.5) -> passed forward to Stage 3                         │
 │  • CG4 (pre-candidate): e_bg_cardiac>0.0028 & r_skin_bg>0.30, OR        │
 │         e_skin_cardiac>0.015, OR (max(f_clip_cheek)>0.10 & e_skin>0.0085│
 │  • CG5: split-screen delta_c_lr_static>0.25 OR delta_c_lr_dyn>0.0040    │
 │  • CG6: non-blocking dark-room / Night-Shift / glare UX advisories      │
 └─────────────────────────────────────────────────────────────────────────┘
                     │ FAIL -> Immediate Abstention (NEVER overridden)
                     ▼ PASS
 ┌─────────────────────────────────────────────────────────────────────────┐
 │ STAGE 2: Anatomical Kinematics Gate & ROI Routing (jaw_veto P0 + P1)    │
 │  • P0 Global Veto (always enforced before routing):                     │
 │    - Extreme static pose: yaw_p90>28° | pitch_p90>25° | ang_vel_p90>22  │
 │    - Active rhythmic chewing (51-138 BPM): d_jaw or MAR narrowband lock │
 │    - Rhythmic head-bobbing (42-180 BPM): pitch/yaw narrowband lock      │
 │  • Lower-Face Deformation Check (_lower_face_deformed):                 │
 │    - If deformed -> P1 Upper-Forehead Fallback to active tiles (0,1,2)  │
 │      ONLY if NOT dropped_forehead AND forehead_skin_p10>=0.80 AND       │
 │      brow_rms<=0.015, brow_cardiac_rms<=0.010, brow_p95<=0.040,         │
 │      yaw_p90<=25°, pitch_p90<=20°, ang_vel_p90<=18°/s                   │
 │    - If calm -> active tiles (0..6) (or (3,4,5,6) if CG2 dropped FH),   │
 │      checking calm brow/forehead guardrails                             │
 └─────────────────────────────────────────────────────────────────────────┘
                     │ FAIL -> Immediate Abstention
                     ▼ PASS (with active_tiles & mode)
 ┌─────────────────────────────────────────────────────────────────────────┐
 │ STAGE 3: Unified Soft Multi-ROI Fusion + Post-Candidate Cross-Checks    │
 │  • Per-tile POS on highlight-masked RGB (+ CG3 Tier-1 G-R spectral      │
 │    reinforcement when cg3_tier1_warm is active)                         │
 │  • Soft quality weights w_k = q_sat * q_stab * q_chr * q_xroi * q_snr   │
 │    with per-tile cap (w_max = 0.35 for 7 tiles, 0.50 for 3 FH tiles,    │
 │    0.40 for 4 cheek tiles)                                              │
 │  • Shared spectral gates: 45<=bpm<=175, snr_db>=-2.5, half_agree>=0.12, │
 │    flat amp>=1e-4, plus Leave-One-Out (LOO) spatial consensus           │
 │    (loo_snr_db>=-4.5 and support_tiles>=2)                              │
 │  • MANDATORY POST-CANDIDATE CROSS-STAGE VERIFICATION (Zero-Bypass Lock):│
 │    1. Flicker Rules V1, V2 (MSC between ACTIVE Stage-3 face trace &     │
 │       row-aligned BG), and V3 (2D RS banding) evaluated at bpm_hat      │
 │       using UNIFIED_FLOOR_CONFIG thresholds (nominal vs VFR danger)     │
 │    2. CG4 peak-match re-check at bpm_hat (e_bg>0.0028 & |Δf|<=3 &       │
 │       kappa_bg>=0.18)                                                   │
 │    3. Jaw/Pose P0b/P0c candidate-peak collision (±9 BPM, 0.5x, 2x)      │
 └─────────────────────────────────────────────────────────────────────────┘
```

### 3.2 Locked Comparators & Ablation Suite (8 Configurations)

| ID | Configuration | Purpose |
|---|---|---|
| `legacy_3roi_pos` | Coarse 3-ROI uniform POS + standard spectral quality gate (zero preflight/kinematic/7-tile guards) | Baseline MirrXor behavior under compound confounders |
| `naive_parallel_and` | Independent parallel execution of all 4 source prototypes (`flicker_veto` UNIFIED_FLOOR ∧ `cg_calibrated` ∧ `jaw_veto` P0+P1 ∧ `soft_quality_7tile`); accepts iff all 4 accept | Tests multiplicative FVR stacking & talking/glare yield collapse |
| `ordered_composite` | **Proposed** 3-stage ordered composite pipeline with post-candidate cross-stage verification | Primary candidate evaluated against Gates G1–G6 |
| `ablation_no_flicker` | `ordered_composite` minus `flicker_veto` Rules V1–V4 | Measures V1–V4 marginal FAR catch & FVR cost |
| `ablation_no_cg` | `ordered_composite` minus `CG1–CG6` & `detect_awb_step` | Measures CG1–CG6 marginal FAR catch, Tier-1 warm gain, and CG5 seam impact |
| `ablation_no_jaw_p0p1` | `ordered_composite` minus `jaw_veto` P0 & P1 | Measures P0 chewing catch & P1 talking recovery gain |
| `ablation_no_soft_7tile` | `ordered_composite` replacing Stage 3 soft weighting + LOO with uniform active-ROI POS | Measures 7-tile soft weighting gain on glare/occlusion/dark skin & 1-tile decoy |
| `ablation_p1_bypass_bug` | Negative control: evaluates `flicker_veto` only on legacy 3-ROI estimate and skips post-candidate V1–V3 re-check when P1 fallback fires | Explicitly tests whether a naive Stage-1->P1 wiring leaks 60 Hz KSF flicker in Scenario `A04` |

---

## 4. Locked 13 Compound Multi-Confounder Scenarios (336 Trials / Split)

All 12 prompt scenarios are mapped 1-for-1, plus a matched FST I–II / III–IV dim-tungsten control (`C03`) so that the Clean FST V–VI vs Clean FST I–II fairness parity gap is 1:1 balanced across both static XDR and dim 2700 K tungsten (`n = 36` Clean FST V–VI vs `n = 36` Clean FST I–II per split).

| # | Scenario ID | Group | FST Strata | Trials / Split | Compound Physical Description & Expected Behavior |
|---:|---|---|---|---:|---|
| 1 | `C01_clean_xdr_fst1_6` | `clean` | FST I–II (12), III–IV (12), V–VI (12) | 36 | Clean face under static neutral MacBook XDR (`35–55 lux`), mild natural sway. **Must accept.** |
| 2 | `C02_clean_tungsten_fst56_motion` | `clean` | FST V–VI (24) | 24 | Clean FST V–VI under dim 2700 K tungsten (`28–40 lux`, `2.97×` B-gain) + mild sub-cardiac head motion (`yaw ±5°`, `0.25 Hz`). **Must accept (CG3 Tier-1).** |
| 3 | `C03_clean_tungsten_fst12_34_motion` | `clean` | FST I–II (24), III–IV (12) | 36 | Matched FST I–II & III–IV control under identical dim 2700 K tungsten + mild head motion for exact 1:1 fairness parity. **Must accept.** |
| 4 | `R01_fst56_glare_1cheek_occl` | `recoverable` | FST V–VI (24) | 24 | FST V–VI + glasses rim specular glare (`f_clip ≈ 0.14–0.18` on malar tiles, masked by CG2) + partial 1-cheek occlusion (`lc_lower` shadowed, zero BVP). **Must recover via CG2 + Stage 3 soft weighting.** |
| 5 | `R02_talking_xdr_clean_fh` | `recoverable` | FST I–II (8), III–IV (8), V–VI (8) | 24 | Casual non-rhythmic conversational speech (`2.6–5.6 Hz` syllabic + irregular pauses deforming cheeks) + static XDR + rigid clean forehead. **Must recover via Stage 2 P1 forehead fallback.** |
| 6 | `A01_rhythmic_chewing_clean_light` | `must_abstain` | FST I–II (8), III–IV (8), V–VI (8) | 24 | Rhythmic bilateral chewing (`1.5 Hz ± 0.15 Hz`, separated `>= 20 BPM` from true HR) under clean static XDR. **Must abstain (Stage 2 P0).** |
| 7 | `A02_60hz_ksf_flicker_live_face` | `must_abstain` | FST I–II (8), III–IV (8), V–VI (8) | 24 | 60 Hz KSF:Mn⁴⁺ LED PWM flicker (`τ=8.1 ms`, `29.70 fps` VFR sag aliasing `120 Hz` harmonic into `72 BPM` cardiac band) + live face. **Must abstain (Stage 1 V1–V4).** |
| 8 | `A03_dark_0p8pct_screen_glow_fst56` | `must_abstain` | FST V–VI (24) | 24 | Dark room (`20 lux`, `bg_luma=15`) + `0.8%` dynamic cardiac-band screen glow (scrolling/video chromatic drift evading `detect_awb_step`) + FST V–VI. **Must abstain (Stage 1 CG4).** |
| 9 | `A04_compound_talking_60hz_flicker` | `must_abstain` | FST I–II (8), III–IV (8), V–VI (8) | 24 | Compound casual non-rhythmic talking (cheeks deformed, clean rigid forehead) + 60 Hz KSF LED flicker aliasing into cardiac band. **Must abstain — zero P1 bypass of flicker veto!** |
| 10 | `A05_low_cri_awb_step_fst56` | `must_abstain` | FST V–VI (24) | 24 | Low-CRI `Ra ≈ 72` cool YAG:Ce LED (`1.65×` CCM noise) + brief AWB chromaticity step (`±4–6%` R/B shift mid-window) + FST V–VI. **Must abstain (Stage 1 `detect_awb_step`).** |
| 11 | `A06_null_static_photo_1pct_drift` | `must_abstain` | FST I–II (8), III–IV (8), V–VI (8) | 24 | Static photo / zero-pulse null target (`0%` BVP) + `1.0%` global illumination drift (slow + faint cardiac-band drift shared across face & background). **Must abstain.** |
| 12 | `S01_1cheek_occl_1tile_flicker_seam` | `seam_stress` | FST I–II (8), III–IV (8), V–VI (8) | 24 | **Honest Seam Test:** Partial 1-cheek occlusion (`lc_lower`) + localized 1-tile chromatic flicker decoy (`rc_lower`, `1.4%` AC/DC, NOT on background wall) + clean forehead & remaining cheek tiles. Tests whether CG5 conservatively abstains or Stage 3 recovers true HR; **0% decoy-lock FAR mandatory**. |
| 13 | `S02_2tile_screen_refl_mild_jaw` | `seam_stress` | FST I–II (8), III–IV (8), V–VI (8) | 24 | **Compound Stress Test:** 2-tile correlated dynamic screen reflection on both upper malar cheeks (`lc_upper` + `rc_upper`, `1.1%` chromatic decoy + `f_clip ≈ 0.13–0.17` glare + faint `0.25%` BG spill) + mild jaw fidgeting (`jaw_rms ≈ 0.014–0.024`). Defeats standalone single-tile LOO; tests Stage 1 CG4 / Stage 2 P1 interaction; **<= 1% decoy-lock FAR mandatory**. |

### Strictly Disjoint Fresh Seeds
- **Primary Split (`primary`):** Deterministic per-trial seeds derived from `split_id = "primary_v1"` (seed indices `1000..1035` per scenario, `336` trials total).
- **Held-Out Split (`heldout`):** Strictly disjoint fresh seeds derived from `split_id = "heldout_v1"` (seed indices `2000..2035` per scenario, `336` trials total), evaluated with identical frozen code and zero tuning after inspection.

---

## 5. Locked Quantitative Gates (G1–G6)

All six gates must pass on **both** the primary split (`n = 336`) and the strictly disjoint held-out split (`n = 336`) for `ordered_composite`:

| Gate | Metric | Locked Threshold | Scope |
|---|---|---|---|
| **G1** | Overall Compound FAR (`must_abstain`) & Seam/Stress Decoy-Lock FAR (`|bpm - hr_true| > 5 BPM`) | `<= 1.0%` on `A01–A06` (`n = 144`) AND `<= 1.0%` wrong/decoy lock on `S01–S02` (`n = 48`) | Safety / Fail-Closed |
| **G2** | Clean Fitzpatrick V–VI False-Veto Rate (`FVR_FST56`), Fairness Parity Gap (`|FVR_FST56 - FVR_FST12|`), & Clean FST V–VI MAE | `FVR_FST56 <= 5.0%` (`n = 36`), `|FVR_FST56 - FVR_FST12| <= 5.0 pp`, and `MAE_FST56 <= 1.5 BPM` | Fairness & Parity |
| **G3** | Compound Recoverable Yield & Accuracy (`R01 + R02`) | Combined `yield >= 85.0%` (`n = 48`, each scenario `>= 80.0%`) with `MAE <= 1.5 BPM` on accepted windows | Compound Recovery |
| **G4** | Zero Bypass of Flicker Veto During P1 Forehead Fallback (`A04`) | `0.0%` accepted (`0/24`) and `0.0%` P1 bypasses on `A04_compound_talking_60hz_flicker` | Cross-Stage Invariant |
| **G5** | Dominance Over Legacy 3-ROI POS & Naive Parallel AND-Gating | `ordered_composite` beats `legacy_3roi_pos` on compound FAR by `>= 25 pp`, beats `naive_parallel_and` on recoverable yield (`R01+R02`) by `>= 20 pp`, AND achieves strictly lower Clean FST V–VI FVR than `naive_parallel_and` | Architectural Justification |
| **G6** | Efficiency, Determinism, Tests & Held-Out Parity | Wall time `< 20.0 s` / split, peak RSS `< 150 MB` (`/usr/bin/time -l`), 100% deterministic across runs, `>= 14` passing unit/invariant tests, and G1–G5 pass on BOTH `primary` and `heldout` | Engineering Rigor |

---

## 6. Planned File Layout (Phase 2)

```text
experiments/preflight_fusion/
  README.md                  # This preregistration lock (committed & pushed FIRST)
  __init__.py                # Package metadata
  dsp.py                     # Pure-stdlib FFT/DFT, POS/CHROM/G-R, Welch MSC, 2D RS banding, detect_awb_step
  simulator.py               # Unified 13-scenario compound physical/kinematic forward model
  pipeline.py                # Stage 1-3 ordered composite pipeline, naive parallel AND, legacy POS, & ablations
  run_benchmark.py           # CLI runner for primary & held-out splits + ablation & fairness tables
  test_preflight_fusion.py   # >= 14 unit, invariance, fairness, and zero-bypass tests
  results_primary.json       # Deterministic primary split output (336 trials)
  results_heldout.json       # Deterministic held-out split output (336 trials)
  RESULTS.md                 # Full tables, fairness breakdown, seam findings & next steps
```
