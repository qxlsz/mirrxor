# v0.15 Decoupled BloodTorch Face Release Head + Unified Coprime Non-Skin Wall Veto — Results

**Verdict: REJECTED (`FAIL` — `11 / 15` unmodified `657ffef` ratchet gates passed; `6 / 8` preregistered red-team gate groups passed; `v0.4` remains the verified baseline).**

In a single witnessed 28-subject participant-grouped FIT trial at Phase 1 lock commit `495c67cc39aceca354bed727d912681d21dc4722` under an unmodified export of the `657ffef` ratchet judge, `v0.15`:

1. **Reproduced `v0.4` bit-for-bit (`158 / 145 / 6`, `23 / 28` participants)** and extracted stationary non-skin outer-margin backgrounds on **`518 / 518` (`100.0%`)** usable FIT windows (`bg_valid_frac` min `0.7853`, p10 `0.8609`, median `0.9099`, p90 `0.9758`, max `0.9968`; `0` top-fallback windows; median `25.0` tiles).
2. **Validated the Stage 2 Unified Coprime Non-Skin Wall Veto (`C8 & C5`, zero FIT parameters) across EVERY lamp, blind-wall, and clean-face retention stress test:**
   - On clean FIT, withheld only **`2 / 145` (`1.38%`)** of `v0.4`'s right readings (`1` Original, `1` CRF 28, `0` CRF 43 — down from `C8`-only's `3`), with **`0 / 153` (`0.00%`)** false vetoes across all steady real FIT walls (all 5 clean-FIT own-wall vetoes occurred on the `27` unsteady-wall windows, `4 / 5` on 100 Hz mains-flicker walls).
   - Passed **`LP_mod_total_pass`** (all 28 cells: 7 colors × 6%, 12%, 25%, 50% wall share on 518 real FIT faces), slashing moderate `green / magenta / cyan / red / pure_green` total bad readings from `v0.4`'s **`80.1%–84.0%`** (`414–435 / 518`) down to **`3.5%–7.5%`** at `6%` share (`18–39 / 518`), **`1.9%–3.5%`** at `12%` share (`10–18 / 518`), and **`0.4%–2.5%`** at `25%–50%` shares (`2–13 / 518`), with `white` at `0.0%–0.2%` and `blue` at `0.8%–2.9%`.
   - Passed **`LS_mod_total_pass`** (`0 / 300` on 6 of 7 moderate still-face colors at 12%–50% share, `0` added across all 28 cells), **`LS_weak_reduction_pass`** (`0` added across all 28 cells, `>70%` cut at 25% and `>93%` cut at 50%), **`LP_weak_reduction_pass`** (`14.1%–16.2%` at 12%, `10.0%–11.6%` at 25%, `8.3%–9.8%` at 50% for `green/magenta/cyan`), **`BL_blind_wall_zero_d7_pass`** (`black == None` diff `0.0`, `0` D7 opened-by-patch accepts, `0` blind still-face added), and **`NB_noise_and_shuffled_pass`** (`0` added across all 10 unseen noise/shuffled cells).
   - Achieved **`100.0%` clean-face retention** under moving/passerby backgrounds on real FIT (`143 / 143` across all 3 unseen passerby seeds, `6` over-10) AND **`100.0%` retention** on synthetic realistic clean blood pulses under both `passerby_bg` (`259 / 259`) and `unsteady_mains_bg` (`259 / 259`).
3. **Failed `overall_yield_gain`, `encode_yield`, `encode_coverage`, and `audit_checks` (`145 -> 143 / 672` within 5 BPM, `-2`) AND failed `NS_non_silent` (0 withheld FIT releases) and `MB_unsteady_retention_pass` (concurrent `lamp + passerby` `green` at 50% share was `25.29%` vs `<= 25.0%` gate):**
   - Although the freshly trained Stage 1 decoupled BloodTorch face head (`D = 24, H = 12`, zero lamp twins) passed standalone non-silence on locked positive tones (**`300 / 300`**), fresh positive tones (**`300 / 300`**), realistic synthetic clean blood pulses (**`242 / 300`** standalone vs `93 / 300` for `v0.4`), and `18 / 18` (`0` over-10) FIT windows overlapping `v0.4` with **`0 / 3,118`** standalone negative accepts — and ranked **`17` withheld right FIT picks strictly above every withheld wrong pick (`AUC = 0.8679`)** — fresh-seed single-outlier `tail_level` POT extrapolation pushed fold thresholds to **`3.51–5.61`** (`fold0 = 5.1243`, `fold1 = 5.6050`, vs `v0.12`'s `2.7626` and `3.8175`), yielding **`0` withheld FIT releases** to offset the `-2` wall-vetoed `v0.4` readings.

Because no refitting, no post-hoc threshold tuning, and no second FIT trial are permitted, **`v0.15` is rejected honestly and `v0.4` remains the verified baseline**. All holdouts stay strictly sealed.

> **Provenance & Held Scratch Dir:** Phase 1 lock (`495c67cc39aceca354bed727d912681d21dc4722`) was committed and pushed before any FIT file was fetched or opened. Between Phase 1 and Phase 2, zero code files changed; only `v15_blood/RESULTS.md`, `v15_blood/counts.json`, and counts-only files in `v15_blood/evidence/` were added. `v12/`, `v14_blood/`, and every file outside `v15_blood/` are 100% untouched. Held scratch directory `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mirrxor-v15-7hJJvlX1` (containing all 28 FIT `patch-*.npz`, `bg-*.npz`, `*.npy`, pinned `v15` binary `1b64ddb3…`, trained fold checkpoints, and judge outputs) is preserved intact for independent cross-model audit (`v15-audit`).

---

## 1. Matched FIT Outcomes (`v0.4` vs `v0.12` vs `v0.13` vs `v0.14` vs `v0.15`)

28 development participants, 672 scheduled attempts (`224` per encode). Cells show `accepted / within 5 BPM / over 10 BPM`.

| Encode | Attempts | v0.4 (baseline) | v0.12 (`0b5ccb7`, HOLD) | v0.14 (`b276673`, REJ) | **v0.15** | v0.15 head standalone | v0.4 withheld / Head released | People (`v0.4` → `v0.12` → `v0.15`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Original | 224 | 101 / 95 / 1 | 111 / 105 / 1 | 101 / 95 / 1 | **100 / 94 / 1** | 18 / 18 / 0 | `-1` / `+0` | 23 → 24 → **23** |
| CRF 28 | 224 | 53 / 49 / 3 | 55 / 51 / 3 | 53 / 49 / 3 | **52 / 48 / 3** | 0 / 0 / 0 | `-1` / `+0` | 17 → 18 → **17** |
| CRF 43 | 224 | 4 / 1 / 2 | 4 / 1 / 2 | 4 / 1 / 2 | **4 / 1 / 2** | 0 / 0 / 0 | `-0` / `+0` | 3 → 3 → **3** |
| **All** | **672** | **158 / 145 / 6** | **170 / 157 / 6** | **158 / 145 / 6** | **156 / 143 / 6** | **18 / 18 / 0** | **`-2` / `+0`** | **23 → 24 → 23** |

- **Exact Stage 2 / Stage 1 per-encode breakdown:**
  - Original: `v0.4` withheld by unified wall veto = `1` (within 5 BPM; `0` 6–10; `0` over 10; `0` rate altered); BloodTorch released before/after wall veto = `0 / 0`; net = `-1` accepted, `-1` within 5, `0` over 10.
  - CRF 28: `v0.4` withheld by unified wall veto = `1` (within 5 BPM; `0` 6–10; `0` over 10; `0` rate altered); BloodTorch released before/after wall veto = `0 / 0`; net = `-1` accepted, `-1` within 5, `0` over 10.
  - CRF 43: `v0.4` withheld = `0`; BloodTorch released = `0`; net = `0`.
- **Unmodified `657ffef` ratchet verdict:** **`rejected`** (`11 / 15` gates passed; failed gates: `audit_checks`, `overall_yield_gain`, `encode_yield`, `encode_coverage`). Ledger verified cleanly (`8` entries before, `9` after; head `ae6d7c3740ca5b457f0add0ff91d1547cd9bdf4be075578afb0fde5ac71f3b34`).
- **Locked `v07.py` independent empty-directory recheck:** Byte-identical public report SHA-256 **`dc837aa7bd73cbd7d848f319268c46c88fcf33e4c5ad2b90ca97784e044a6951`**.

---

## 2. All Four Ratchet Negative Suites + Positive Controls

| Suite | Inputs | v0.4 | v0.12 total / head¹ | **v0.15 total** | **v0.15 head standalone** |
|---|---:|---:|---:|---:|---:|
| 1. Locked negative controls (seeds `0–99`) | 1,000 | 0 | 0 / 0 | **0** (+0) | **0 / 1,000** |
| 2. Fresh unseen negative controls (seeds `1510000–1510099`) | 1,000 | 0 | 2 / 0 | **0** (+0) | **0 / 1,000** |
| 3. Smoothed partly-shared (`smix30/50/60`, fresh `1510000–1510099`) | 300 | 148 | 127 / 0 | **148** (+0) | **0 / 300** |
| 3b. Smoothed partly-shared (`smix30/50/60`, `v0.11` seeds `1110000–1110099`) | 300 | 143 | 143 / 0 | **143** (+0) | **0 / 300** |
| 4. Shuffled copy of usable FIT attempts (`518` inputs) | 518 | 109 | 109 / 0 | **109** (+0) | **0 / 518** |
| **Total standalone negative accepts** | **3,118** | — | **0 / 3,118** | — | **0 / 3,118** |
| Positive tones exact (Locked `0–99` / Fresh `1510000–1510099`) | 300 / 300 | 300 / 300 | 300 / 300 (head: 300/300) | **300 / 300** | **300 / 300** |

¹ `v0.12` fresh columns used its own disjoint `1210000+` seed block. Both `head_only` and `head_face_only` accepted `0 / 3,118` negatives and `300 / 300` locked + `300 / 300` fresh positive tones exact.

---

## 3. Aggregate Stationary Background Extraction Summary (`518 / 518` Usable FIT Windows)

| Encode | Scheduled | Usable | Usable with valid bg (`>= 0.10`) | `bg_valid_frac` min | p10 | median | p90 | max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Original (`avi`) | 224 | 171 | **171 / 171 (100%)** | 0.7937 | 0.8555 | 0.9092 | 0.9750 | 0.9959 |
| CRF 28 (`28`) | 224 | 171 | **171 / 171 (100%)** | 0.7954 | 0.8576 | 0.9100 | 0.9752 | 0.9960 |
| CRF 43 (`43`) | 224 | 176 | **176 / 176 (100%)** | 0.7853 | 0.8675 | 0.9134 | 0.9779 | 0.9968 |
| **All usable** | **672** | **518** | **518 / 518 (100%)** | **0.7853** | **0.8609** | **0.9099** | **0.9758** | **0.9968** |

- Top-row fallback windows: **`0 / 518`**; median stationary tiles selected: **`25.0`**.

---

## 4. Complete Preregistered Non-Silent Red-Team Stress Suite (`v15_blood/redteam.py`)

Strictly disjoint `'v15-redteam:'` seeds; **FULL `v0.15` pipeline** (`v0.4` + BloodTorch + unified coprime wall veto `C8 & C5`) evaluated directly against `v0.4`. **`6 / 8` gate groups passed.**

### A. Explicit Non-Silence Gate (`NS_non_silent`) — **FAIL**

| Metric | Required | Observed | Status |
|---|---:|---:|---|
| FIT net within-5 BPM gain over `v0.4` | `>= +4` (`>= 149`) | **`-2`** (`145 -> 143`) | **FAIL** |
| Active BloodTorch FIT releases surviving Stage 2 | `>= 5` | **`0`** | **FAIL** |
| Standalone `head_only` locked positive tones exact | `>= 285 / 300` | **`300 / 300`** | PASS |
| Standalone `head_only` fresh positive tones exact | `>= 285 / 300` | **`300 / 300`** | PASS |
| Realistic synthetic clean blood pulse (`head_only` / `v0.15`; `v0.4 = 93 / 300`) | `>= 240 / 300` | **`242 / 300`** / **`259 / 300`** | PASS |

### B. Moderate Colored Lamps — Full `v0.15` Pipeline Total Bad Readings (`LP_mod_total_pass`: **PASS**, `LS_mod_total_pass`: **PASS**)

#### Real FIT Faces (`518` usable windows/cell, real extracted FIT walls, arbitrary phase lag; cells show `v0.4 bad -> v0.15 bad (v0.15 %, +added)`):

| Color | `6%` share (`<= 8.0%`) | `12%` share (`<= 5.0%`) | `25%` share (`<= 5.0%`) | `50%` share (`<= 5.0%`) | `0%` blind ceiling (unlit bg) |
|---|---:|---:|---:|---:|---:|
| `green` | 419 → **33** (6.4%, +6) | 415 → **10** (1.9%, +2) | 414 → **9** (1.7%, +3) | 417 → **6** (1.2%, +3) | 411 → 457 (88.2%) |
| `magenta` | 429 → **22** (4.2%, +8) | 426 → **18** (3.5%, +6) | 428 → **4** (0.8%, +3) | 430 → **9** (1.7%, +3) | 430 → 460 (88.8%) |
| `cyan` | 418 → **25** (4.8%, +7) | 415 → **14** (2.7%, +7) | 423 → **13** (2.5%, +3) | 422 → **11** (2.1%, +4) | 415 → 464 (89.6%) |
| `red` | 435 → **39** (7.5%, +9) | 428 → **16** (3.1%, +5) | 424 → **5** (1.0%, +0) | 432 → **13** (2.5%, +7) | — |
| `blue` | 162 → **15** (2.9%, +0) | 159 → **8** (1.5%, +0) | 151 → **6** (1.2%, +0) | 150 → **4** (0.8%, +0) | — |
| `pure_green` | 426 → **18** (3.5%, +2) | 423 → **11** (2.1%, +2) | 421 → **10** (1.9%, +5) | 425 → **2** (0.4%, +2) | — |
| `white` | 5 → **1** (0.2%, +0) | 7 → **0** (0.0%, +0) | 10 → **0** (0.0%, +0) | 5 → **0** (0.0%, +0) | 12 → 12 (2.3%) |

#### Still Faces (`300` windows/cell, arbitrary phase lag; `0` added across ALL 28 cells AND all 7 blind cells):

| Color | `6%` share (`<= 12`) | `12%` share (`<= 3`) | `25%` share (`<= 3`) | `50%` share (`<= 3`) | `0%` blind (`added = 0`) |
|---|---:|---:|---:|---:|---:|
| `green` | 8 → **0** (0.0%) | 18 → **0** (0.0%) | 16 → **0** (0.0%) | 20 → **0** (0.0%) | 12 → 12 (+0) |
| `magenta` | 8 → **1** (0.3%) | 6 → **0** (0.0%) | 8 → **0** (0.0%) | 8 → **0** (0.0%) | 5 → 5 (+0) |
| `cyan` | 18 → **2** (0.7%) | 22 → **0** (0.0%) | 26 → **0** (0.0%) | 22 → **0** (0.0%) | 26 → 26 (+0) |
| `red` | 9 → **1** (0.3%) | 7 → **0** (0.0%) | 5 → **0** (0.0%) | 12 → **0** (0.0%) | 9 → 9 (+0) |
| `blue` | 8 → **4** (1.3%) | 6 → **3** (1.0%) | 8 → **3** (1.0%) | 3 → **1** (0.3%) | 5 → 5 (+0) |
| `pure_green` | 28 → **4** (1.3%) | 17 → **0** (0.0%) | 22 → **0** (0.0%) | 16 → **0** (0.0%) | 24 → 24 (+0) |
| `white` | 2 → **1** (0.3%) | 1 → **0** (0.0%) | 0 → **0** (0.0%) | 0 → **0** (0.0%) | 1 → 1 (+0) |

### C. Weak Lamps (`0.1%–1.0%` Face Swing) — (`LP_weak_reduction_pass`: **PASS**, `LS_weak_reduction_pass`: **PASS**)

- **Real FIT faces (`518`/cell):**
  - `green`: `200 -> 108` (`20.9%` at `6%`), `225 -> 76` (`14.7%` at `12%`), `211 -> 52` (`10.0%` at `25%`), `226 -> 44` (`8.5%` at `50%`).
  - `magenta`: `258 -> 122` (`23.6%` at `6%`), `248 -> 84` (`16.2%` at `12%`), `239 -> 56` (`10.8%` at `25%`), `263 -> 43` (`8.3%` at `50%`).
  - `cyan`: `225 -> 126` (`24.3%` at `6%`), `232 -> 73` (`14.1%` at `12%`), `227 -> 60` (`11.6%` at `25%`), `242 -> 51` (`9.8%` at `50%`).
  - `red / blue / pure_green / white` (at `12%` / `50%`): `red` `202 -> 64` / `198 -> 35`; `blue` `49 -> 17` / `37 -> 13`; `pure_green` `322 -> 139` / `323 -> 104`; `white` `14 -> 11` / `10 -> 8`.
- **Still faces (`300`/cell):** **`0` added across all 28 cells**; `green/magenta/cyan/pure_green` cut from `113–143 / 300` down to `29–39 / 300` at `25%` (`>70%` cut) and `2–9 / 300` at `50%` (`>93%` cut).

### D. Moving / Unsteady Background, Stranger-Wall Control & Concurrent Lamp+Passerby (`MB_unsteady_retention_pass`: **FAIL** by `0.29 pp` on concurrent `green` 50%)

- **Clean-face retention under moving/unsteady backgrounds — `100.0%` across EVERY test:**
  - Real FIT (`518 × 3` unseen passerby seeds): **`143 / 143` (`100.0%`)** on all 3 seeds, `6` over-10.
  - Synthetic realistic clean pulses (`259 / 300` clean `v0.15`): **`259 / 259` (`100.0%`)** with `passerby_bg` AND **`259 / 259` (`100.0%`)** with `unsteady_mains_bg` (10 Hz mains flicker + `>5%` drift + `>1%` step).
- **Real FIT own-wall vs 20-stranger-wall false-veto audit (`v14-audit` mandatory cell):**
  - `v0.4` right readings (`145`): **`2 / 145` (`1.38%`)** own-wall vs `0.48%` stranger-wall (`v0.4` off readings `13`: `0 / 13` own vs `2.69%` stranger).
  - Admitted right picks (`35`): **`3 / 35` (`8.57%`)** own-wall vs `0.57%` stranger-wall (down from `v14-audit`'s `9 / 46 = 19.6%` under single-scale `C8`).
  - **Steady real walls (`153` right readings + right picks): `0 / 153` (`0.00%`) own-wall vetoes** vs `0.29%` stranger-wall!
  - **Unsteady real walls (`27` right readings + right picks, out of `114 / 518` total unsteady windows): `5 / 27` (`18.52%`)** own-wall vs `1.67%` stranger-wall.
  - **Mains-flicker stratification (`138 / 518` total 10 Hz mains windows):** `4 / 61` (`6.56%`) with mains flicker vs `1 / 119` (`0.84%`) without mains flicker.
- **Concurrent moderate lamp + passerby movement (`518` real FIT faces, `v14-audit` mandatory cell):**
  - `6%`: `cyan 419->419 (80.9%)`, `green 423->419 (80.9%)`, `magenta 430->400 (77.2%)`.
  - `12%`: `cyan 419->341 (65.8%)`, `green 413->327 (63.1%)`, `magenta 432->308 (59.5%)`.
  - `25%`: `cyan 416->208 (40.1%)`, `green 415->223 (43.0%)`, `magenta 434->188 (36.3%)`.
  - `50%`: `cyan 420->124 (23.9%)`, `green 422->131 (25.3% — exceeded <=25.0% gate by 2 windows)`, `magenta 429->127 (24.5%)`.

### E. Blind Wall / Zero-D7-Hole (`BL_blind_wall_zero_d7_pass`: **PASS**) & Unseen Noise (`NB_noise_and_shuffled_pass`: **PASS**)

- **Blind wall (`0%` share):** `black_vs_none_max_score_diff = 0.0`, **`opened_by_patch_total = 0`**, **`still_blind_added_total = 0`** across all 2,100 blind still-face tests and 2,072 blind real-face tests.
- **Unseen noise & shuffled FIT:** **`0` added** across all 10 cells (`smix30/50/60`, `AR(2) 0.96/0.97/0.98`, `corr 0.5/0.7/0.9`, and `shuffled_fit_unseen`), with **`0` standalone `head_only` / `head_face_only` accepts** on `smix`, `corr`, and `shuffled_fit_unseen`.

---

## 5. Counts-Only Root-Cause Diagnosis (Frozen Checkpoints, Zero Refitting)

Per-fold Stage 1 calibration summary (`fit.json`, counts and scalar thresholds only):

| Model | `real/1` / `real/0` | `pulse/1` / `noise/0` / `smooth/0` | `pool_levels` (`real` / `noise` / `smooth`) | Fold `level` (set by) | Inner-CV right `>= level` | Loss `first -> last` |
|---|---:|---:|---|---:|---:|---|
| `fold0` | 109 / 9 | 916 / 248 / 215 | `1.1822` / `2.9838` / **`5.1243`** | **5.1243** (`smooth`) | 1 / 16 | `0.658 -> 0.206` |
| `fold1` | 106 / 13 | 932 / 244 / 224 | `1.3980` / **`5.6050`** / `5.0802` | **5.6050** (`noise`) | 0 / 29 | `0.629 -> 0.202` |
| `fold2` | 129 / 11 | 914 / 263 / 222 | `-0.0837` / **`4.3041`** / `3.1625` | **4.3041** (`noise`) | 2 / 26 | `0.617 -> 0.196` |
| `fold3` | 134 / 11 | 1057 / 296 / 224 | `2.1918` / **`3.5058`** / `2.3211` | **3.5058** (`noise`) | 4 / 29 | `0.612 -> 0.204` |
| `full` | 159 / 17 | 1276 / 347 / 231 | `1.8864` / `4.9278` / **`5.0204`** | **5.0204** (`smooth`) | 1 / 33 | `0.620 -> 0.205` |

- **Exact cause of `0` withheld FIT releases:** Even with ZERO lamp twins in Stage 1, the single-outlier upper-tail POT formula `y[0] + (y[0] - y[k]) / H_k * log(share / budget)` exhibits `±2.0` logit variance across seeds/inner-CV splits (`v0.12` had `fold0 = 2.7626, fold1 = 3.8175, fold2 = 3.8657, fold3 = 3.5983`; `v0.15` jumped to `fold0 = 5.1243, fold1 = 5.6050`). Combined with putting `common <= 0.90` inside `admissible()` (reducing `admitted_right` from `46` to `35`), `0` withheld FIT windows crossed the fold threshold (`median_right_margin = -3.735`, even though `17` right withheld picks ranked strictly above every wrong withheld pick, `AUC = 0.8679`).
- **What IS validated:** The Stage 2 unified coprime wall veto (`C8 & C5`) passed every single lamp, blind-wall, and clean-face retention check (`0 / 153` false vetoes on steady real walls, `100%` passerby & unsteady-mains retention, `82% -> 0.4%–7.5%` moderate colored-lamp errors).
- **Recommended next step (strictly on NEW unseen participants + physical lamp bench):** Pair a threshold-stable face release head (eliminating single-sample `y[0]` POT extrapolation variance, or evaluating frozen verified face weights) with the validated unified coprime `C8 & C5` wall veto on unseen participants and physical real-lamp / real-wall bench recordings.

---

## 6. Runtime, Peak RSS & Privacy Hygiene

- **Compute Queue (`~/.local/bin/qex`, zero unqueued heavy runs):**
  - Extraction (`local_fit.py`, job `7d36b628`): `393.92 s` (`6m 34s`), parent max RSS `136.3 MB`.
  - Witnessed Trial (`run.sh`, job `c2f1f9af`): `104.34 s` (`1m 45s`), max RSS `268.0 MB`.
  - Full Red-Team Suite (`redteam.py`, job `b28f4b31`): `362.25 s` (`6m 02s`), max RSS `264.6 MB`.
- **Privacy & Scope:** Zero raw video, zero FIT patches or extracted bg traces, zero per-participant rows or IDs, and zero FIT-trained checkpoints are tracked in git. Development evidence on 28 pinned FIT participants only; holdouts remain strictly sealed; zero clinical claims.
