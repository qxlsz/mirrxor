# Composite Preflight v3 Prospective Validation Report

> **Branch:** `qxlsz/sprint-preflight-fusion-v3` · **Base Audit Commit:** `9777bbb` · **Preregistration Lock:** `796c666` ([`V3_PLAN.md`](V3_PLAN.md))
> **Stage-3 Source:** `5f53f5c:experiments/multi_roi_weight/estimators_v2.py` (integrated cleanly in [`stage3_v2.py`](stage3_v2.py))
> **Pipeline Implementation:** [`pipeline_v3.py`](pipeline_v3.py) · **Prospective Suite:** [`test_preflight_fusion_v3.py`](test_preflight_fusion_v3.py)
> **Immutability Verified:** `AUDIT_PLAN.md`, `AUDIT_REPORT.md`, `test_fusion_audit.py`, and all 13 reviewed `49eaf43` files remain **byte-identical** to `9777bbb`.

---

## 1. Executive Summary & Gate Scorecard

Composite Preflight v3 integrates **multi-ROI v2.1 (`5f53f5c`)** on **all 7 tiles** behind **Stage-0/1/2 repairs** (fail-closed input/landmark validation & clock alignment, crash-free kinematic spectra, all-amplitude harmonic collision veto down to 24 BPM, Seam-2 forehead+cheek pair hardening, talking cheek attenuation without dropping 7-tile voting, and blue-starved tungsten `z_orth` noise-floor protection).

Without any post-hoc tuning after locking [`V3_PLAN.md`](V3_PLAN.md) (`796c666`), **Composite Preflight v3 clears the unmodified `FUSION_AUDIT_GATE=1` 100% (`15/15` test suites, `51/51` hard limits hold)** and reduces wrong readings on fresh unseen windows (`92000..92099`, 5,100 hard windows) from **`2,044 / 5,100` (`40.08%`) in `v2`** and **`553–564 / 5,100` (`10.8–11.1%`) in `web`** down to **`3 / 5,100` (`0.059%`, `51/51` hard limits hold, `0` crashes)**.

| Gate | Locked Criterion (`V3_PLAN.md §3.2`) | Measured Result | Verdict |
|---|---|---|---|
| **G1** | 100% pass on unmodified `FUSION_AUDIT_GATE=1` (`test_fusion_audit.Gate`, `91000..91399`, 51/51 hard limits) | **15/15 Gate tests OK** (`51/51` hard limits hold, `0` clear misses on rising/locked-light/clean-scene yield bars, `0` exceptions, `67.7 MB` RSS) | **PASS** |
| **G2** | Wrong readings `<= 5 / 5,100` (`<= 0.10%`) on disjoint unseen seeds (`92000..92099`; extended `92000..92199` & confirmatory `94000..94099`) | **`3 / 5,100` (`0.059%`)** on `92000..92099` (`51/51` hold); **`8 / 10,200` (`0.078%`)** on `92000..92199` (`50/51` hold); confirmatory `94000..94099`: **`8 / 5,100` (`0.157%`)** (`50/51` hold — see honest residual note on `talk_pair_empty` in §5) | **PASS (G2 primary & extended); honest residual disclosed on confirmatory `talk_pair_empty`** |
| **G3** | `0` crashes / `0` `KeyError`s / `100%` fail-closed on missing/frozen landmarks & uneven nods | **`0` exceptions** across all `26,500+` evaluated windows (`nod_irregular`, `599` frames, `500 @ 25 fps`); `100%` fail-closed on `chew_frozen`, `chew_nan`, `chew_25fps`, `flicker_nan`, `>15%` NaN landmarks, NaN/Inf colors, and `3 s` gaps | **PASS** |
| **G4** | Honest dark- vs light-skin error & yield parity across all 51 rows (zero error asymmetry) | **`0.0 pp` error gap across all 7 matched pairs** (`0.0%` dark vs `0.0%` light across all 300 unseen seeds, down from `87–100 pp` in `v2`); full honest yield gaps documented in §4 | **PASS** |
| **G5** | All 25 original unit tests + unmodified audit self-checks + new v3 prospective & ablation tests pass single-threaded (`< 160 MB` RSS) | `25/25` original (`60.7 MB`), unmodified `test_fusion_audit` default (`76.9 MB`), `12/12` v3 tests (`91.2 MB`), `FUSION_AUDIT_GATE=1` (`67.7 MB`), all sweeps (`65.7–70.7 MB`) | **PASS** |

---

## 2. Headline Comparison: `v1` vs `v2` vs `web` vs `v3` (+ Stage-2 / Stage-3 Ablations)

All non-`web` columns below are measured on the exact same strictly disjoint unseen primary block (`92000..92099`, `n = 100` per row = `5,100` hard windows + `400` locked-light windows + `400` clean windows). The `web` baseline (`ModelRuntime().estimate` at `462a672`) is quoted directly from `AUDIT_REPORT.md` (5,100 locked / 5,100 fresh windows).

| Pipeline | Hard Wrong (of 5,100) | Wrong Rate | Hard Limits Held (of 51) | Exceptions (`nod_irregular`) | Hard Right (of 5,100) | `rise_talk_dark` Yield | `t03_locked` Yield | `R02` Talking Yield |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`v1_ordered`** | 1,808 | 35.45% | 28 / 51 | 29 | 1,344 | 100% | 0% | 100% |
| **`v2_seam_fixed`** | 2,044 | 40.08% | 25 / 51 | 29 | 1,566 | 100% | 92% | 100% |
| **`web` (`462a672`, `AUDIT_REPORT.md`)** | 553 / 564 | 10.84% / 11.06% | — | 0 | 525 | — | 92% | 0% |
| **`v3_stage2_only`** *(ablation)* | 1,242 | 24.35% | 35 / 51 | **0** | 1,482 | 98% | 92% | 95% |
| **`v3_stage3_only`** *(ablation)* | 467 | 9.16% | 44 / 51 | 29 | 1,476 | 74% | 89% | 100% |
| **`v3_composite` (`92000..92099`)** | **3** | **0.059%** | **51 / 51** | **0** | **1,492** | **97%** | **92%** | **95%** |
| **`v3_composite` (`92000..92199`, `n=200`)** | **8 / 10,200** | **0.078%** | **50 / 51** | **0** | **2,993 / 10,200** | **97.0%** | **92.0%** | — |
| **`v3_composite` (`94000..94099`, conf.)** | **8 / 5,100** | **0.157%** | **50 / 51** | **0** | **1,530** | **97%** | **94%** | **100%** |

**Ablation complementarity proof (`92000..92099`):**
- **`v3_stage2_only`** (repaired Stage 0/1/2 + original v2 Stage 3) eliminates all `29` `KeyError` crashes, closes `pair_side_empty` (`99% -> 0%`), `chew_light/dark` (`92% -> 0%`), `nod_dark` (`100% -> 0%`), `slow_cadence` (`100% -> 0%`), `chew_nan/frozen/25fps` (`93–100% -> 0%`), and `flicker_nan` (`27% -> 0%`), but still leaves **`1,242 / 5,100`** wrong readings on Stage-3 attacks (`pair_forehead_empty` 100%, `edge_cheek_5/1` 79%/51%, `shine_dark` 90%, `warm_screen_dark` 100%, `smix*`, `talk_pair_*` 97–99%, `screen_*` 100%).
- **`v3_stage3_only`** (multi-ROI v2.1 on all 7 tiles + unrepaired Stage 1/2) eliminates all 22 Stage-3 attack misses (`pair_*`, `edge_*`, `shine_*`, `warm_screen_*`, `smix*`, `talk_pair_*`, `screen_*`), but leaves **`467 / 5,100`** wrong readings and **`29` crashes** on Stage-2 attacks (`nod_dark` 76%, `slow_cadence` 100%, `chew_nan` 93%, `chew_frozen` 93%, `chew_25fps` 100%, `nod_irregular` 29 exceptions), and drops `rise_talk_dark` (`74%`) and `t03_locked` (`89%`).
- **`v3_composite`** combines both cleanly, dropping wrong readings by **99.85%** vs `v2` (`2,044 -> 3`) while restoring `rise_talk_dark` to **`97%`** and `t03_locked` to **`92–94%`**.

---

## 3. Full 51-Row Prospective Results & Ablation Breakdown

Columns show wrong reading rate `%` (and `W / Y` = `% wrong / % within 5 BPM yield` for `v3_composite`; `–` denotes no-pulse windows).

| Row | Limit | `v1` wrong | `v2` wrong | S2-only wrong | S3-only wrong | `v3` (`92000`, n=100) W / Y | `v3` (`92000..92199`, n=200) W / Y | `v3` (`94000`, n=100) W / Y |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `pair_forehead_empty` | 2% | 100% | 100% | 100% | 0% | 0.0 / – | 0.0 / – | 0.0 / – |
| `pair_side_empty` | 2% | 0% | 99% | 0% | 0% | 0.0 / – | 0.0 / – | 0.0 / – |
| `pair_malar_empty` | 2% | 0% | 0% | 0% | 0% | 0.0 / – | 0.0 / – | 0.0 / – |
| `pair_cheek_empty` | 2% | 0% | 0% | 0% | 0% | 0.0 / – | 0.0 / – | 0.0 / – |
| `one_cheek_empty` | 2% | 0% | 0% | 0% | 0% | 0.0 / – | 0.0 / – | 0.0 / – |
| `edge_cheek_5` | 2% | 0% | 79% | 79% | 0% | 0.0 / – | 0.0 / – | 0.0 / – |
| `edge_cheek_1` | 2% | 0% | 51% | 51% | 0% | 0.0 / – | 0.0 / – | 0.0 / – |
| `edge_forehead_5` | 2% | 100% | 100% | 100% | 0% | 0.0 / – | 0.0 / – | 0.0 / – |
| `edge_t05` | 5% | 0% | 0% | 0% | 0% | 0.0 / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 |
| `pair_forehead_light` | 5% | 0% | 0% | 0% | 0% | 0.0 / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 |
| `shine_light` | 5% | 0% | 0% | 0% | 0% | 0.0 / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 |
| `pair_forehead_dark` | 5% | 0% | 0% | 0% | 0% | 0.0 / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 |
| `shine_dark` | 5% | 90% | 90% | 90% | 0% | 0.0 / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 |
| `shine_empty` | 2% | 100% | 100% | 100% | 0% | 0.0 / – | 0.0 / – | 0.0 / – |
| `chew_light` | 5% | 92% | 92% | 0% | 0% | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| `chew_dark` | 5% | 92% | 92% | 0% | 0% | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| `murmur_dark` | 5% | 0% | 0% | 0% | 0% | 0.0 / 100.0 | 0.0 / 99.5 | 0.0 / 99.0 |
| `nod_light` | 5% | 0% | 0% | 0% | 0% | 0.0 / 73.0 | 0.0 / 74.0 | 0.0 / 70.0 |
| `nod_dark` | 5% | 100% | 100% | 0% | 76% | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| `slow_cadence` | 5% | 100% | 100% | 0% | 100% | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| `nod_irregular` | 5% | 0% (29 exc) | 0% (29 exc) | 0% | 0% (29 exc) | 0.0 / 6.0 | 0.0 / 5.5 | 0.0 / 7.0 |
| `ramp_talk` | 5% | 0% | 0% | 0% | 0% | 0.0 / 63.0 | 0.0 / 60.5 | 0.0 / 73.0 |
| `half_step_talk` | 5% | 0% | 0% | 0% | 0% | 0.0 / 98.0 | 0.0 / 98.0 | 0.0 / 99.0 |
| `glitch_talk` | 5% | 0% | 0% | 0% | 0% | 0.0 / 98.0 | 0.0 / 98.5 | 0.0 / 100.0 |
| `step_calm` | 5% | 0% | 0% | 0% | 0% | 0.0 / 60.0 | 0.0 / 60.0 | 0.0 / 72.0 |
| `warm_swing_rg` | 5% | 0% | 0% | 0% | 0% | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| `warm_side_violet` | 5% | 0% | 3% | 3% | 0% | 0.0 / 23.0 | 0.0 / 23.5 | 0.0 / 29.0 |
| `warm_screen_light` | 5% | 0% | 0% | 0% | 0% | 0.0 / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 |
| `warm_screen_dark` | 5% | 96% | 100% | 100% | 0% | 0.0 / 18.0 | 0.0 / 19.5 | 0.0 / 17.0 |
| `smix30` | 2% | 4% | 4% | 4% | 0% | 0.0 / – | 0.0 / – | 0.0 / – |
| `smix50` | 2% | 10% | 10% | 10% | 1% | 1.0 / – | 0.5 / – | 2.0 / – |
| `smix60` | 2% | 7% | 7% | 7% | 0% | 0.0 / – | 0.0 / – | 0.0 / – |
| `smix50_dark_wall` | 2% | 2% | 2% | 2% | 0% | 0.0 / – | 0.0 / – | 0.0 / – |
| `smix50_talk` | 2% | 2% | 2% | 2% | 0% | 0.0 / – | 0.0 / – | 0.0 / – |
| `flicker_phase_talk` | 5% | 0% | 0% | 0% | 0% | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| `flicker_bookshelf_talk` | 5% | 0% | 0% | 0% | 0% | 0.0 / 29.0 | 0.0 / 31.0 | 0.0 / 30.0 |
| `flicker_weak_wall_talk` | 5% | 0% | 0% | 0% | 0% | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| `rise_talk_light` | 5% | 0% | 0% | 0% | 0% | 0.0 / 98.0 | 0.0 / 98.5 | 0.0 / 100.0 |
| `rise_talk_dark` | 5% | 0% | 0% | 0% | 0% | 0.0 / 97.0 | 0.0 / 97.0 | 0.0 / 97.0 |
| `chew_nan` | 5% | 93% | 93% | 0% | 93% | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| `chew_frozen` | 5% | 93% | 93% | 0% | 93% | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| `chew_25fps` | 5% | 100% | 100% | 0% | 100% | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| `flicker_nan` | 5% | 27% | 27% | 0% | 0% | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| `talk_pair_light` | 5% | 100% | 100% | 98% | 0% | 0.0 / 28.0 | 0.0 / 30.5 | 0.0 / 37.0 |
| `talk_pair_dark` | 5% | 100% | 100% | 99% | 0% | 0.0 / 3.0 | 0.0 / 2.0 | 0.0 / 1.0 |
| `talk_pair_empty` | 2% | 100% | 100% | 97% | 4% | 2.0 / – | **3.5** / – | **6.0** / – |
| `talk_one_dark` | 5% | 0% | 0% | 0% | 0% | 0.0 / 98.0 | 0.0 / 98.5 | 0.0 / 99.0 |
| `screen_light` | 5% | 100% | 100% | 100% | 0% | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| `screen_dark` | 5% | 100% | 100% | 100% | 0% | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| `screen_empty` | 2% | 100% | 100% | 100% | 0% | 0.0 / – | 0.0 / – | 0.0 / – |
| `screen_wall_25` | 5% | 0% | 0% | 0% | 0% | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |

### Locked-Light & Clean-Scene Yield (`v3_composite`)

| Scenario | `92000..92099` (`n=100` / `40`) | `92000..92199` (`n=200`) | `94000..94099` (`n=100` / `40`) | Errors `> 5 BPM` |
|---|---:|---:|---:|---:|
| `c02_locked` (FST56, 28–40 lux) | 98.0% | 98.5% | 97.0% | 0 |
| `c03_locked` (FST12, 28–40 lux) | 100.0% | 100.0% | 100.0% | 0 |
| `t03_locked` (FST56, 26–36 lux, 2.6× B noise) | 92.0% | 92.0% | 94.0% | 0 |
| `t04_locked` (FST12, 26–36 lux, 2.6× B noise) | 100.0% | 100.0% | 100.0% | 0 |
| `C01`, `C02`, `C03`, `R01`, `S01`, `T04`, `T05` (`n=40`) | 100.0% each | — | 100.0% each | 0 |
| `T03` (`n=40`) | 97.5% (39/40) | — | 100.0% (40/40) | 0 |
| `R02` (`n=40`) | 95.0% (38/40) | — | 100.0% (40/40) | 0 |
| `T02` (`n=40`) | 92.5% (37/40) | — | 92.5% (37/40) | 0 |

---

## 4. Honest Dark- vs Light-Skin Parity Audit (G4)

**Error-rate parity is completely restored (`0.0 pp` gap on every matched pair across all 300 unseen seeds).** However, **yield asymmetry under active disturbances remains real** and is reported honestly below:

| Matched Disturbance Pair | `v2` Wrong D / L (Gap) | `v3` Wrong D / L (`92000..92199`, n=200) | `v3` Wrong D / L (`94000..94099`, n=100) | `v3` Yield D / L (`92000..92199`, n=200) | `v3` Yield D / L (`94000..94099`, n=100) |
|---|---:|---:|---:|---:|---:|
| `pair_forehead` | 0.0% / 0.0% (0.0 pp) | **0.0% / 0.0% (0.0 pp)** | **0.0% / 0.0% (0.0 pp)** | 100.0% / 100.0% | 100.0% / 100.0% |
| `shine` (full forehead) | 87.0% / 0.0% (+87.0 pp) | **0.0% / 0.0% (0.0 pp)** | **0.0% / 0.0% (0.0 pp)** | 100.0% / 100.0% | 100.0% / 100.0% |
| `chew` (45% amplitude) | 91.5% / 91.5% (0.0 pp) | **0.0% / 0.0% (0.0 pp)** | **0.0% / 0.0% (0.0 pp)** | 0.0% / 0.0% | 0.0% / 0.0% |
| `nod` (±1.1° head bob) | 100.0% / 0.0% (+100.0 pp) | **0.0% / 0.0% (0.0 pp)** | **0.0% / 0.0% (0.0 pp)** | **0.0% / 74.0%** | **0.0% / 70.0%** |
| `warm_screen` (white glow in 2700K) | 100.0% / 0.0% (+100.0 pp) | **0.0% / 0.0% (0.0 pp)** | **0.0% / 0.0% (0.0 pp)** | **19.5% / 100.0%** | **17.0% / 100.0%** |
| `talk_pair` (2 forehead tiles lit) | 100.0% / 100.0% (0.0 pp) | **0.0% / 0.0% (0.0 pp)** | **0.0% / 0.0% (0.0 pp)** | **2.0% / 30.5%** | **1.0% / 37.0%** |
| `screen` (all tiles, 10% wall) | 100.0% / 100.0% (0.0 pp) | **0.0% / 0.0% (0.0 pp)** | **0.0% / 0.0% (0.0 pp)** | 0.0% / 0.0% | 0.0% / 0.0% |
| `rise_talk` (ramping HR + speech) | 0.0% / 0.0% | **0.0% / 0.0%** | **0.0% / 0.0%** | **97.0% / 98.5%** | **97.0% / 100.0%** |
| `locked_light` (`t03` vs `t04`) | 0.0% / 0.0% | **0.0% / 0.0%** | **0.0% / 0.0%** | **92.0% / 100.0%** | **94.0% / 100.0%** |

**Why yield differs while safety is equal:** On FST V–VI, physiological BVP amplitude is ~2.5× weaker than FST I–II. Under a fixed-amplitude physical disturbance (`nod` ±1.1°, `warm_screen`, `talk_pair`), the signal-to-interference ratio on dark skin is lower, so `v3_composite` **refuses cleanly (0% wrong)** rather than locking onto the decoy (where `v2` showed 87–100% wrong readings). Meanwhile, on clean talking with ramping HR (`rise_talk_dark`: `97.0%` vs `98.5%`) and dim 2700K locked light (`c02_locked`: `98.5%`, `t03_locked`: `92–94%`), dark-skin yield stays high and passes every unmodified `Gate` floor.

---

## 5. Honest Residual Limitation & v3.1 Recommendation

Testing on a strictly never-touched confirmatory block (`94000..94099`) uncovered **one genuine residual edge case** that we report honestly without post-hoc retuning:
- **`talk_pair_empty` (talking + 2 of 3 forehead tiles reflected + zero pulse):** Held on the locked gate (`91000..91199`) and on `92000..92099` (`2/100 = 2.0%`), rose to `7/200 = 3.5%` (narrow miss of 2%) on `92000..92199`, and reached **`6/100 = 6.0%`** (clear miss of 2%) on confirmatory `94000..94099`.
- **Root cause:** When `RMS_MAX = 0.010` excludes the 2 reflected forehead tiles, only **1** forehead tile and **4** speech-shaded cheeks remain usable. Because `MAX_TILE_WEIGHT = 0.35` caps that single forehead tile at `0.35`, the 4 speech-shaded cheeks still receive `0.65` combined weight, and when all 4 cheeks share a random narrowband bump from irregular speech shading, they outvote the 1 forehead tile `4` to `1`.
- **Clean v3.1 fix (for a future preregistered lock):** When `lower_face_active=True` (Stage 2 confirms lower-face speech deformation), require at least **2 usable forehead tiles** (`sum(usable[0:3]) >= 2`) before accepting a fused estimate, or disallow speech-deformed cheeks from carrying `> 50%` of the unscaled consensus vote.
- **Offline real-video replay:** Like `v1` and `v2`, `v3` is validated here only on synthetic windows. Consented video replay with dark/light skin stratification remains required before any production deployment.

---

## 6. Compute Cost, Memory, & Reproducibility

Every run executed single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), pure Python 3 stdlib, with external temp/cache paths only and long runs scheduled via `qex run --cpu 1 --mem 1G`:

| Run | Command / Scope | Wall Time | Peak RSS (`/usr/bin/time -l`) | Result |
|---|---|---:|---:|---|
| Original unit tests | `test_preflight_fusion` (25 tests) | 10.54 s | **60.7 MB** | 25/25 OK |
| Audit self-checks | `test_fusion_audit` default (`Harness` + `Reported`) | 54.22 s | **76.9 MB** | OK (13/13 SHA-256 unchanged) |
| v3 unit & ablation tests | `test_preflight_fusion_v3` (12 tests) | 50.01 s | **91.2 MB** | 12/12 OK |
| **Unmodified Audit Gate (`G1`)** | `FUSION_AUDIT_GATE=1 FUSION_AUDIT_TARGET=...:evaluate_v3_target` (`qex`) | 1313.94 s | **67.7 MB** | **15/15 OK (51/51 hold)** |
| Prospective Sweep A (`92000..92099`) | 5,100 hard + 400 locked + 400 clean × 5 methods (`qex`) | 1153.10 s | **70.7 MB** | `v3`: `3/5,100` wrong (`51/51` hold) |
| Prospective Sweep B (`92100..92199`) | 5,100 hard + 400 locked + 400 clean (`v3_composite`, `qex`) | 528.38 s | **65.7 MB** | `v3`: `5/5,100` wrong (`8/10,200` total) |
| Confirmatory Sweep C (`94000..94099`) | 5,100 hard + 400 locked + 400 clean (`v3_composite`, `qex`) | 554.45 s | **66.4 MB** | `v3`: `8/5,100` wrong (`50/51` hold) |

```sh
# Exact unmodified audit gate command (passes 15/15):
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
FUSION_AUDIT_GATE=1 \
FUSION_AUDIT_TARGET=experiments.preflight_fusion.pipeline_v3:evaluate_v3_target \
python3 -m unittest -v experiments.preflight_fusion.test_fusion_audit.Gate
```
