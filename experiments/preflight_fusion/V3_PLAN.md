# Preregistration Lock: Composite Preflight v3 (`multi_roi_v2.1` + Stage-2 Repairs)

> **Status:** PREREGISTRATION LOCK — Committed and pushed **before** writing or modifying any Python code.
> **Date:** 2026-12-29 · **Branch:** `qxlsz/sprint-preflight-fusion-v3` · **Base Commit:** `9777bbb` (`origin/qxlsz/sprint-preflight-fusion-audit`)
> **Stage-3 Upstream Source:** `5f53f5c:experiments/multi_roi_weight/estimators_v2.py` (`origin/qxlsz/sprint-multi-roi-v2`)
> **Isolation & Immutability Contract:**
> - Scope strictly restricted to new files under `experiments/preflight_fusion/`; pure Python 3 standard library only; zero third-party dependencies; zero production edits (`mac_app/`, `macpulse/`, `pulse/`, `webapp/` untouched; `Personalize` paused; microphone OFF).
> - **Byte-identical preservation:** `AUDIT_PLAN.md`, `AUDIT_REPORT.md`, and `test_fusion_audit.py` remain byte-identical to `9777bbb` (`git diff 9777bbb -- experiments/preflight_fusion/test_fusion_audit.py` MUST be empty). All 13 reviewed `49eaf43` files (`README.md`, `RESULTS.md`, `SEAM_FIX_PLAN.md`, `SEAM_FIX_REPORT.md`, `__init__.py`, `dsp.py`, `pipeline.py`, `results_heldout.json`, `results_primary.json`, `results_v2_unseen.json`, `run_benchmark.py`, `simulator.py`, `test_preflight_fusion.py`) also remain byte-identical to `9777bbb`.
> - Composite Preflight v3 is implemented in new modules `experiments/preflight_fusion/stage3_v2.py` and `experiments/preflight_fusion/pipeline_v3.py`, directly targetable by the unmodified audit gate via:
>   `FUSION_AUDIT_GATE=1 FUSION_AUDIT_TARGET=experiments.preflight_fusion.pipeline_v3:evaluate_v3_target python3 -m unittest experiments.preflight_fusion.test_fusion_audit.Gate`
> - Single-threaded execution (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), peak RSS `< 160 MB`, external temp/cache paths only (`/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/preflight-fusion-v3`), deleted completely on exit. Long-running sweeps (`> 5 min`) execute through `~/.local/bin/qex run --cpu 1 --mem 1G -- <cmd>`.

---

## 1. Motivation: Closing All 28 HOLD Misses in `AUDIT_REPORT.md` (`9777bbb`)

Claude Opus 5.6's independent adversarial audit (`9777bbb`, `AUDIT_REPORT.md`) issued **HOLD** on `v2_seam_fixed` (`49eaf43`) after **28 of 51** hard limits clearly missed (`2,053 / 5,100` wrong readings vs `553 / 5,100` for the shipped web estimator) and identified a clear, physically grounded repair architecture:

1. **Stage-3 Multi-ROI v1 Vulnerability & Talking 3-Tile Collapse (22 of 28 misses):**
   - `v2_seam_fixed` inherited multi-ROI v1 (`9683594`), which standardized tile amplitudes away, lacked unscaled-size consensus voting, lacked spillover/chrominance/persistence vetoes, and added an equal-weight `G - R` trace under warm light (reintroducing white screen glare on dark skin: `warm_screen_dark` 100% wrong vs 0% on light skin).
   - During talking, Stage 2 sliced the input down to 3 forehead tiles `(0, 1, 2)`, stripping away the 4 cheek witnesses so a 2-tile forehead reflection became a majority (`talk_pair_light/dark/empty` 100% wrong). Conversely, naively passing only 3 tiles into `multi_roi_v2.1` causes `multi_roi_v2.1` (`K >= 4` requirement) to refuse all talking windows.
   - Rehearsal diagnostics (`90000..90019`) also surfaced two dark-skin yield traps when wiring raw `multi_roi_v2.1` behind Stage 2:
     - **Broadband speech cheek pollution (`rise_talk_dark`):** `multi_roi_v2.1`'s internal `jaw_active` flag only attenuated cheeks when `d_jaw` had a narrowband peak (`SNR >= -1.0 dB`), leaving broadband irregular speech cheeks unattenuated (52–69% fusion weight on noisy cheeks!), which dragged dark-skin ramping-HR talking yield down to `65.5%` (missing the `75%` bar).
     - **Blue-starved tungsten `z_orth` sensor noise (`t03_locked`):** Under dim 2700K tungsten on FST V–VI (`b_noise_mult = 2.6`), random broadband blue sensor noise inflated `|z_orth|` (`-0.8056 * zb`) and triggered false `non_bvp_chrominance` vetoes on clean pulsing dark faces, dragging `t03_locked` yield down from `94.2%` to `86%` (clear miss of the `95%` bar).
2. **Stage-2 Kinematics, Clock Alignment, Crash, & Seam-2 Holes (6 of 28 misses + crash + Seam-2 bypass):**
   - **Missing/frozen landmarks & unsynchronized clock:** `pipeline.py:804` never checked for NaN/frozen landmarks or aligned landmarks onto the color resampling clock (`chew_nan` 92%, `chew_frozen` 92%, `chew_25fps` 100%, `flicker_nan` 27.5%, 3 s frame gap accepted).
   - **`KeyError` on uneven nodding (`nod_irregular` 30% exceptions):** `pipeline.py:822,825` passed `rms_skip_thr=0.70` to `analyze_kinematic_spectrum`, returning empty `{}` spectra for pitch or yaw that `local_alias_collision` then indexed.
   - **Amplitude-gated rhythm collision & missing sub-42 BPM half-rates (`nod_dark` 100%, `chew_light/dark` 91.5%, `slow_cadence` 100%):** Stage 2 skipped candidate-peak collision checks below fixed amplitude floors (`jaw < 0.014`, `mar < 0.020`, `pose < 0.85°`) and skipped half-rate checks below `42 BPM`, creating a 100-point dark-vs-light error gap on `nod` (`100%` vs `0%`).
   - **Seam-2 soft-edge & forehead+cheek deferral hole (`pair_side_empty` 100%, `edge_cheek_5` 78.5%, `edge_cheek_1` 56.5%):** `assess_cg5_v2` counted only cheek sub-tiles against the forehead average, overlooking a lit forehead tile paired with a cheek tile.

---

## 2. Locked Technical Specification of Composite Preflight v3

All thresholds and equations below are **locked prior to implementation** and will not be tuned on locked (`91000..91399`) or prospective unseen (`92000..92199`, `94000..94099`) seeds.

### 2.1 Stage 0 — Fail-Closed Input Validation & Unified Clock Alignment (`validate_and_align_trial`)
Executed before any Stage 1–3 computation:
1. **Timestamp integrity:** Require `len(times) >= 2`, all `math.isfinite(t)`, strictly increasing (`dt > 0`), `times[0] <= 0.55 s`, `times[-1] >= 19.45 s`, and `max(dt) <= 0.55 s` (rejects temporal gaps such as 3 s dropouts fail-closed with `stage1_input: temporal_gap_or_missing_input`).
2. **Color tile integrity (fail-closed on NaN/Inf):** Verify all 7 tiles in `tiles_masked` and `tiles_raw` have 3 channels of length `len(times)` with every value `math.isfinite(v)`. Any non-finite color value refuses immediately (`stage1_input: non_finite_color`), ensuring 0% acceptance on damaged color frames and 0 `IndexError` on 599-frame or 500-frame @ 25 fps windows.
3. **Landmark, background-patch, and RS-row integrity & short-gap bridging:**
   - For every kinematic trace (`d_jaw`, `mar`, `lip_strain`, `brow_height`, `yaw_deg`, `pitch_deg`, `forehead_skin_frac`, `cheek_skin_frac`), every background patch channel (`L1, R1, L2, R2`), and every RS row (`rs_row_luma`): require length `len(times)` and at least `85%` finite samples (`<= 15%` missing).
   - Bridge isolated missing samples (`<= 15%`) by linear interpolation across valid indices (restoring single-frame dropouts so chewing in `chew_nan` and flicker in `flicker_nan` are accurately detected and vetoed rather than silently disabling guards). Refuse fail-closed (`stage1_input: missing_input`) whenever `> 15%` samples are missing.
   - **Frozen-landmark fail-closed check:** For all 8 kinematic traces, require `max(v) > min(v)` (a live landmark tracker never emits a constant trace across 20 s). Constant/frozen traces refuse immediately (`stage2_jaw: frozen_landmarks`), closing `chew_frozen` 100% fail-closed.
4. **Unified clock resampling:** Build `table = build_interp_table(GRID, trial.times)` once and resample ALL 8 kinematic traces onto the exact 600-frame 30 Hz `GRID` used for colors, background patches, and RS rows (closing `chew_25fps` and arbitrary non-30 Hz frame rates without `IndexError`).

### 2.2 Stage 1 — Ambient Preflight, Capture Gates, & Hardened Seam-2 CG5
1. **Stage 1a (Ambient Flicker V1):** Unchanged `check_stage1_ambient_flicker` on validated/gap-bridged background patches (`flicker_nan` caught 100%).
2. **Stage 1b (Capture Gates CG1–CG6 + Seam-1 AWB Forehead Quorum + Hardened Seam-2 CG5):**
   - Preserve Seam-1 forehead 3-tile AWB quorum when `lower_face_deformed(kin, robust_1tile=True)` and forehead is not dropped.
   - Preserve blue-free CG5 under `blue_starved` (`mean(B) < 30` and `mean(B)/mean(R) < 0.42`).
   - **Seam-2 forehead+cheek pair hardening (`assess_cg5_v3`):** In addition to `assess_cg5_v2`'s 2×2 cross-cheek minimum divergence and cheek-vs-forehead outlier count (`n_div_dyn <= 1`, `n_div_static <= 1`), compute pairwise chromatic divergence among the 3 forehead sub-tiles `(0, 1, 2)` (blue-free when `blue_starved`). If ANY forehead pair exceeds `CG5_TILE_DYN_THR` (`0.0055`) or `CG5_STATIC_THR` (`0.25`) simultaneously with a diverging cheek sub-tile (or `>= 2` forehead sub-tiles diverge), set `localized_1tile_geometry = False` so `pair_side_empty` is blocked directly at Stage 1 without silencing `edge_t05` (where 5% neighbor spill is `~0.00065 << 0.0055`).
   - **Eliminate additive warm `G - R` trace leak:** Stage 3 NEVER adds `G - R` to POS (`warm_screen_dark` white-light leak eliminated).

### 2.3 Stage 2 — Repaired Anatomical Kinematics Gate & All-7-Tile Routing
1. **Eliminate `KeyError` (`nod_irregular`):** Compute all kinematic spectra (`d_jaw`, `mar`, `brow_height`, `pitch_deg`, `yaw_deg`) with `rms_skip_thr = 0.0` (dropping the `0.70°` shortcut) and guard dictionary lookups with `.get(b, 0.0)`.
2. **Pre-Stage-3 kinematic guards:** Retain head-turn (`yaw_p90 > 28°`, `pitch_p90 > 25°`, `ang_vel_p90 > 22°/s`), global P0 chewing/head-bob veto, forehead occlusion, and brow-furrow guards.
3. **Preserve all 7 tiles during talking:** When `lower_face_deformed(kin, robust_1tile=True)` passes P1 forehead guards, set `p1_used = True`, `mode = "upper_forehead_fallback"`, and pass **all 7 tiles** plus `lower_face_active = True` to Stage 3 (instead of slicing to 3 forehead tiles). Thus talking subjects keep full yield while 2-tile forehead reflections are outvoted by the 5 unlit witnesses!
4. **Post-candidate rhythm collision check (`moves_with_v3`):** After Stage 3 produces candidate `bpm_acc`, evaluate every resampled trace in `{("d_jaw", 0.002), ("mar", 0.002), ("pitch_deg", 0.15), ("yaw_deg", 0.15)}`:
   - Linearly detrend `x`, compute Hann-weighted 1-BPM DFT power across `[20, 190] BPM` (`N = 600, fs = 30 Hz`), total Hann energy `E = sum((h_i * x_i)^2)`, and cardiac median `M = median(power[42..180:3])`.
   - Test three target rates with slack: fundamental `(bpm, ±4 BPM)`, half-rate `(0.5 * bpm, ±3 BPM)` (**explicitly permitting half-rates down to 24 BPM**, closing `slow_cadence`!), and double-rate `(2.0 * bpm, ±4 BPM)` within `[24, 186] BPM`.
   - At the local peak `best`, let `lobe = sum(power[best-4..best+4])` and `pk5 = mean(power[best-2..best+2])`.
   - Refuse (`stage2_jaw: <trace>_moves_at_the_reading`) if:
     $$\text{lobe} \ge 0.16 \cdot 900 \cdot E \quad \land \quad \text{pk5} \ge 6.0 \cdot M \quad \land \quad \sqrt{\frac{\text{lobe}}{900 \cdot \sum h_i^2}} \ge \text{floor}$$
   - Eliminates `nod_dark` (100% → 0%), `chew_light`/`chew_dark` (91.5% → 0%), and `slow_cadence` (100% → 0%), closing dark-vs-light movement error asymmetry.

### 2.4 Stage 3 — Integrated `multi_roi_v2.1` (`5f53f5c`) + Mandatory Post-Candidate Verification
1. **Exact `multi_roi_v2.1` integration (`stage3_v2.py`):** Port `estimate_soft_quality_7tile_v2` from `5f53f5c` cleanly into `experiments/preflight_fusion/stage3_v2.py` preserving all locked constants (`RMS_MAX=0.010`, `VOTE_FRAC=0.30`, `VOTE_YES_NOISE_MULT=1.30`, `VOTE_MAX_NOISE_FRAC=0.55`, spillover veto, hardened spectral persistence & ramp mode, BVP chrominance/polarity gate, background & jaw hooks) with exact default behavior when optional v3 flags are `False`.
2. **Two locked Stage-1/2 → Stage-3 interface hooks (strictly opt-in via keyword flags):**
   - `lower_face_active: bool = False`: When Stage 2 detects lower-face speech/deformation (`p1_used = True`), apply `multi_roi_v2.1`'s exact cheek attenuation factors (`w_raw *= 0.05` for lower cheeks `4, 6`; `w_raw *= 0.25` for upper cheeks `3, 5`) during fusion weighting **while keeping all 7 tiles in Step 5 unscaled-size voting, Step 6 spillover detection, and Step 7 LOO verification**. This restores dark-skin ramping-HR talking yield (`rise_talk_dark`) without reopening 2-tile forehead reflections!
   - `blue_starved: bool = False`: When Stage 1 CG flags blue-starved warm tungsten (`mean(B) < 30` and `mean(B)/mean(R) < 0.42`), a `bvp_chr_purity < 0.65` (`non_bvp_chrominance`) veto additionally requires the orthogonal chromatic trace `orth_ac = 0.4404 r_ac + 0.3652 g_ac - 0.8056 b_ac` to exhibit genuine narrowband power at `bpm_hat` (`snr_at_bpm(orth_pwr, bpm_hat)[1] >= 0.0 dB`). Broadband blue sensor noise (`t03_locked`) has `orth_snr_db << 0 dB` and passes cleanly, whereas coherent white/colored screen light (`warm_screen_dark`) has `orth_snr_db >> 0 dB` and is blocked 100%.
3. **Stage-3 inputs & wall averaging:** Pass `tiles_masked_res[0..6]`, averaged valid background wall RGB `bg_rgb` (from valid patches among `L1, R1, L2, R2`, or all 4 if none pass hygiene so strong screen glow on textured walls is still checked), resampled `jaw_trace = aligned.kin.d_jaw`, `lower_face_active = p1_used`, and `blue_starved = cg.blue_starved`.
4. **Mandatory post-candidate cross-stage verification (zero-bypass lock):**
   - Flicker Rules V1–V3 at `bpm_int` on Stage-3 fused/band face traces.
   - CG4 post-candidate spectral peak-match re-check at `bpm_acc`.
   - Stage-2 `check_p0_kinematic_veto(kin, bpm_cand=bpm_int)` AND `moves_with_v3(aligned.kin, bpm_acc)`.

### 2.5 Controlled Ablations (Prospective Attribution)
To separate Stage-2 vs Stage-3 contributions cleanly on unseen seeds:
- **`v3_composite`:** Full Composite Preflight v3 (Stage 0 + Stage 1 + Repaired Stage 2 + `multi_roi_v2.1` on all 7 tiles).
- **`v3_stage3_only`:** `multi_roi_v2.1` on all 7 tiles behind original (unrepaired) Stage 1 & Stage 2 (without Stage-0 alignment/frozen-landmark guard, without `rms_skip_thr=0.0`, without `moves_with_v3`, without `lower_face_active`/`blue_starved` hooks).
- **`v3_stage2_only`:** Repaired Stage 0 + Stage 1 + Stage 2 in front of original v2 Stage 3 (`fuse_active_tiles_soft`).

---

## 3. Locked Prospective Acceptance Gates & Evaluation Seeds

### 3.1 Strictly Disjoint Seed Allocations
| Split | Seed Range | Split Key | Purpose |
|---|---:|---|---|
| Rehearsal (architecture sanity only) | `90000..90019` | `fusion_audit` | Used prior to lock to inspect dark-skin yield causes (`rise_talk_dark`, `t03_locked`) |
| Unmodified Audit Gate (`test_fusion_audit.py`) | `91000..91399` | `fusion_audit` | Locked G1 benchmark (`FUSION_AUDIT_GATE=1`, 51 hard rows + 10 clean scenes + 13 damaged inputs) |
| **Prospective Unseen Primary** | **`92000..92199`** | `fusion_audit` (first 100 = 5,100 windows; full 200 = 10,200 windows) | Locked prospective unseen G2/G3/G4/G5 evaluation & ablations (disjoint from `91000..91399`, `1000..2035`, `50000..50087`) |
| **Prospective Unseen Confirmatory** | **`94000..94099`** | `fusion_audit` (51 × 100 = 5,100 windows) | Strictly never-before-touched confirmatory block (disjoint from ALL seeds `90000..93999` used in prior audit/repairs!) |

### 3.2 Locked Acceptance Criteria (G1–G5)
- **G1 (Unmodified Audit Gate):** `FUSION_AUDIT_GATE=1 FUSION_AUDIT_TARGET=experiments.preflight_fusion.pipeline_v3:evaluate_v3_target python3 -m unittest experiments.preflight_fusion.test_fusion_audit.Gate` passes **100%** (all 51/51 hard limits hold, zero `CLEAR MISS` on rising/locked-light/clean-scene yield bars, 0 exceptions, 100% refusal on NaN/Inf color tiles, `test_fusion_audit.py` byte-identical to `9777bbb`).
- **G2 (Prospective Unseen Wrong Readings):** Across all 51 hard rows on fresh unseen seeds `92000..92099` (`5,100` windows, and corroborated on `94000..94099`), total wrong readings **`<= 5 / 5,100` (`<= 0.10%`, target `<= 1 / 5,100`)**, down from `2,053 / 5,100` in v2 and `553 / 5,100` in web; 51/51 hard limits hold on both unseen blocks.
- **G3 (Crash-Free & Fail-Closed Robustness):** `0` crashes, `0` `KeyError`/`IndexError` exceptions across all unseen rows (`nod_irregular`, `599` frames, `500` frames @ 25 fps), and `100%` fail-closed refusal on missing/frozen landmarks (`chew_nan`, `chew_frozen`, `> 15%` NaN landmarks), non-finite color tiles, temporal gaps (`3 s`), and `chew_25fps`.
- **G4 (Honest Dark- vs Light-Skin Parity):** Zero dark-vs-light error-rate asymmetry (`|dark_wrong - light_wrong| <= 2.0 pp` across all 7 matched pairs: `pair_forehead`, `shine`, `chew`, `nod`, `warm_screen`, `talk_pair`, `screen`, down from `87–100 pp` in v2), paired with honest reporting of dark-skin vs light-skin yield across all 51 rows (explicitly documenting any remaining yield gap such as `warm_screen_dark` vs `warm_screen_light` or `talk_pair_dark` vs `talk_pair_light`).
- **G5 (Regression, Prospective Tests, & Resource Budget):** All 25 existing unit tests in `test_preflight_fusion.py`, all `Harness`/`Reported` tests in `test_fusion_audit.py` (verifying untouched v1/v2 artifacts), and all new tests in `test_preflight_fusion_v3.py` pass single-threaded with peak RSS `< 160 MB`.
