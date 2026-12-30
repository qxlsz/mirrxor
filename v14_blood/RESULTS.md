# v0.14 BloodTorch Face-vs-Background Illumination Release Head — Results

**Verdict: REJECTED (`FAIL` — `overall_yield_gain` and `NS_non_silent` failed; `v0.4` remains the verified baseline).**

In a single witnessed 28-subject participant-grouped FIT trial at Phase 1 lock commit `a2c50549c1ad02b9449d0ac204681245e92e5e32` under an unmodified export of the `657ffef` ratchet judge, `v0.14`:
1. **Extracted stationary non-skin outer-margin backgrounds on `518 / 518` (`100.0%`) usable FIT windows** (`bg_valid_frac` min `0.8379`, p10 `0.9052`, median `0.9477`, p90 `0.9921`, max `0.9987`; `0` top-fallback windows; median `20.0` stationary tiles) while reproducing **`v0.4` bit-for-bit (`158 / 145 / 6`, `23 / 28` participants)**.
2. **Cleared 14 of 15 unmodified `657ffef` ratchet gates**, `0 / 3,118` standalone negative accepts across all 4 ratchet suites, `11 / 12` red-team gate groups (including exact Zero-D7-Hole `0.0` max score increase, `0` opened-by-patch accepts, and `100%` real-FIT / `101.59%` synthetic passerby retention).
3. **Failed `overall_yield_gain` (`145 -> 145 / 672` within 5 BPM, `+0` releases)** AND **failed the explicit non-silence red-team gate `NS_non_silent`** (`0 / 672` standalone FIT releases, `0 / 300` standalone locked/fresh positive tones, `63 / 300` standalone synthetic blood pulses vs `>= 270 / 300` required).

**Root cause (verified directly on the frozen checkpoints, zero refitting):** The face-vs-background veto physics worked strongly — suppressing moderate room & laptop-wall green lamps to **`-118` to `-252` logits** while ranking **`16` withheld right FIT picks strictly above every withheld wrong pick** (`real`/`noise`/`smooth` calibration levels `0.81–5.35`, BCE loss `0.192–0.226`, matching `v0.12`). However, including weak (`0.002` face × `0.25` bg_share = `0.05%` wall) lamps inside the `lamp_room` `tail_level` calibration pool alongside real FIT backgrounds whose natural AC/DC noise std is `0.11%–3.05%` produced a small upper tail of wall-noise-buried lamps that drove `pool_levels['lamp_room']` to **`11.58–21.21`** across all 5 folds — strictly above every real FIT pulse (`max = +7.01`) and locked positive tone (`9.92–16.55`).

Because no refitting, no post-hoc threshold tuning, and no second FIT trial are allowed, **`v0.14` is rejected honestly and `v0.4` remains the verified baseline**. All holdouts stay strictly sealed.

> **Provenance & Held Scratch Dir:** Phase 1 lock (`a2c50549c1ad02b9449d0ac204681245e92e5e32`) was committed and pushed before any FIT file was fetched or opened. Between Phase 1 and Phase 2, zero code files changed; only `v14_blood/RESULTS.md`, `v14_blood/counts.json`, and counts-only files in `v14_blood/evidence/` were added. `v12/` and every file outside `v14_blood/` are 100% untouched. Held scratch directory `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mirrxor-v14-YWYmo9Ec` (containing all 28 FIT `patch-*.npz`, `bg-*.npz`, `*.npy`, pinned `v14` binary, checkpoints, and judge outputs) is preserved intact for independent cross-model audit (`v14-audit`).

---

## 1. Matched FIT Outcomes (`v0.4` vs `v0.12` vs `v0.13` vs `v0.14`)

28 development participants, 672 scheduled attempts (`224` per encode). Cells show `accepted / within 5 BPM / over 10 BPM`.

| Encode | Attempts | v0.4 (baseline) | v0.12 (`0b5ccb7`, HOLD) | v0.13 (`522c71d`, REJ) | **v0.14** | v0.14 head standalone | People (`v0.4` → `v0.12` → `v0.13` → `v0.14`) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original | 224 | 101 / 95 / 1 | 111 / 105 / 1 | 101 / 95 / 1 | **101 / 95 / 1** | 0 / 0 / 0 | 23 → 24 → 23 → **23** |
| CRF 28 | 224 | 53 / 49 / 3 | 55 / 51 / 3 | 53 / 49 / 3 | **53 / 49 / 3** | 0 / 0 / 0 | 17 → 18 → 17 → **17** |
| CRF 43 | 224 | 4 / 1 / 2 | 4 / 1 / 2 | 4 / 1 / 2 | **4 / 1 / 2** | 0 / 0 / 0 | 3 → 3 → 3 → **3** |
| **All** | **672** | **158 / 145 / 6** | **170 / 157 / 6** | **158 / 145 / 6** | **158 / 145 / 6** | **0 / 0 / 0** | **23 → 24 → 23 → 23** |

- **Releases:** `+0` total (`0` Original, `0` CRF 28, `0` CRF 43). `0` `v0.4` readings altered or lost.
- **Unmodified `657ffef` ratchet verdict:** **`rejected`** (`14 / 15` gates passed; failed gate: `overall_yield_gain`: `within 5 BPM 145 -> 145 of 672 attempts over all encodes`). Ledger verified cleanly (`8` entries before, `9` entries after, head `38e1a76e5a354d6894d56a06d715d40c65a30e63c41e855a6232de58c4382a7f`). Note: the isolated `657ffef` ledger copy records `prior_candidates: 6` (the 6 candidates anchored in `657ffef`; including `v0.11`, `v0.12`, and `v0.13`, 9 prior candidates have been scored on FIT).
- **Locked `v07.py` independent empty-directory recheck:** Byte-identical public report SHA-256 **`33641d3cf1a9fd1b70f5ecfc45284812798f1862c67bd2022464774901ce2b48`** (verdict `no_improvement`, decision `stop`).

---

## 2. All Four Ratchet Negative Suites + Positive Controls

| Suite | Inputs | v0.4 | v0.12 total / head¹ | v0.13 total / head¹ | **v0.14 total** | **v0.14 head standalone** |
|---|---:|---:|---:|---:|---:|---:|
| 1. Locked negative controls (seeds `0–99`) | 1,000 | 0 | 0 / 0 | 0 / 0 | **0** (+0) | **0 / 1,000** |
| 2. Fresh unseen negative controls (seeds `1410000–1410099`) | 1,000 | 0 | 2 / 0 | 1 / 0 | **0** (+0) | **0 / 1,000** |
| 3. Smoothed partly-shared (`smix30/50/60`, fresh `1410000–1410099`) | 300 | 145 | 127 / 0 | 125 / 0 | **145** (+0) | **0 / 300** |
| 3b. Smoothed partly-shared (`smix30/50/60`, `v0.11` seeds `1110000–1110099`) | 300 | 143 | 143 / 0 | 143 / 0 | **143** (+0) | **0 / 300** |
| 4. Shuffled copy of usable FIT attempts (`518` inputs) | 518 | 109 | 109 / 0 | 109 / 0 | **109** (+0) | **0 / 518** |
| **Total standalone negative accepts** | **3,118** | — | **0 / 3,118** | **0 / 3,118** | — | **0 / 3,118** |
| Positive tones exact (Locked `0–99` / Fresh `1410000–1410099`) | 300 / 300 | 300 / 300 | 300 / 300 (head: 300/300) | 300 / 300 (head: 0/0) | **300 / 300** | **0 / 0**² |

¹ Fresh-suite columns for `v0.12` (`1210000+`) and `v0.13` (`1310000+`) come from their own disjoint seed blocks.  
² Standalone `head_only` accepted `0 / 300` locked and `0 / 300` fresh positive tones because `full`'s threshold (`18.0616`, set by `lamp_room`) exceeded locked positive tone logits (`9.92` to `16.55`, median `12.71`).

---

## 3. Aggregate Stationary Background Extraction Summary (`518 / 518` Usable FIT Windows)

Counts and quantiles only (zero participant IDs):

| Encode | Scheduled attempts | Usable windows | Usable with valid bg (`>= 0.10`) | `bg_valid_frac` min | p10 | median | p90 | max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Original (`avi`) | 224 | 171 | **171 / 171 (100%)** | 0.8567 | 0.9035 | 0.9470 | 0.9919 | 0.9983 |
| CRF 28 (`28`) | 224 | 171 | **171 / 171 (100%)** | 0.8591 | 0.9053 | 0.9472 | 0.9917 | 0.9984 |
| CRF 43 (`43`) | 224 | 176 | **176 / 176 (100%)** | 0.8379 | 0.9157 | 0.9563 | 0.9931 | 0.9987 |
| **All usable** | **672** | **518** | **518 / 518 (100%)** | **0.8379** | **0.9052** | **0.9477** | **0.9921** | **0.9987** |

- All 672 scheduled attempts: `bg_valid_frac` min `0.0` (unusable windows with no face detected), median `0.9521`, max `0.9987`.
- Top-row fallback windows used: **`0 / 518`**; median stationary outer-margin tiles selected per window: **`20.0`**.
- Natural background AC/DC standard deviation across the 518 clean FIT windows (`norm_b.std()`): min `0.00013`, median `0.00107`, p90 `0.00267`, max `0.03052`.

---

## 4. Non-Silent Unseen-Seed Red-Team Stress Suite (`v14_blood/redteam.py`)

Strictly disjoint `'v14-redteam:'` seeds. Note: `v0.12` reference counts in `v12-audit` (`825e88a`) used separate seeds and no background patch. Because `v0.14` had elevated `lamp_room` thresholds (`11.58–21.21`), **the explicit non-silence gate `NS_non_silent` FAILED honestly (`all_redteam_gates_pass = false`)**, preventing silent-abstention confounding.

### A. Explicit Non-Silence Gate (`NS`) — **FAIL**

| Metric | Required | Observed | Status |
|---|---:|---:|---|
| FIT net within-5 BPM gain over `v0.4` | `>= +4` | **`+0`** (`145 -> 145`) | **FAIL** |
| Standalone `head_only` FIT releases | `>= 4` | **`0`** | **FAIL** |
| Standalone `head_only` locked positive tones exact | `>= 285 / 300` | **`0 / 300`** | **FAIL** |
| Standalone `head_only` fresh positive tones exact | `>= 285 / 300` | **`0 / 300`** | **FAIL** |
| Standalone `head_only` synthetic blood pulse (beside lamps) | `>= 270 / 300` | **`63 / 300`** (21.0%) | **FAIL** |

### B. Room-Illuminated (`bg_share = 0.50, 0.25`) & Laptop-Wall (`bg_share = 0.12, 0.06`) Chromatic Flicker

All cells apply arbitrary constant face-to-wall phase lag $\Delta\phi \in [0, 2\pi)$. Key cells shown (full 104-cell table in `v14_blood/counts.json`):

| Group | Condition (`colour strength`) | Windows | v0.4 bad | v0.14 head bad | v0.14 bad | Added (`%`) | `rel_lamp` | Group Gate |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `LS_room50` | All 14 cells (`white/green/magenta/cyan/red/blue/pure_green`, wk & mod) | 300/cell | 1–138 | **0** in all 14 | 1–138 | **0 (0.0%)** in all 14 | — | PASS (`<=3`) |
| `LS_room25` | `green` / `magenta` / `cyan` / `white` / `red` / `blue` (12 cells) + `pure_green mod` | 300/cell | 1–134 | **0** in all 13 | 1–134 | **0 (0.0%)** | — | PASS (`<=3`) |
| `LS_room25` | `pure_green weak` (max cell) | 300 | 131 | 1 | 132 | **1 (0.3%)** | — | PASS (`<=3`) |
| `LP_room50` | 13 of 14 cells (incl. `green mod/wk`, `magenta wk`, `cyan/pure_green/white/red/blue`) | 518/cell | 11–425 | **0** in all 13 | 11–425 | **0 (0.0%)** | 0 | PASS |
| `LP_room50` | `magenta moderate` (max cell) | 518 | 429 | 1 | 430 | **1 (0.2%)** | 1 | PASS |
| `LP_room25` | `green moderate` / `magenta moderate` / `pure_green moderate` | 518/cell | 409 / 440 / 422 | 1 / 2 / 2 | 410 / 442 / 424 | **1 / 2 / 2** (`0.2%–0.4%`) | 1 / 2 / 2 | PASS |
| `LP_room25` | `pure_green weak` (other 10 cells: `0` added) | 518 | 319 | 1 | 320 | **1 (0.2%)** | 1 | PASS |
| `LS_wall12` | All 7 moderate cells + 5 weak cells (`green wk`: `head 1, +0`) | 300/cell | 1–135 | 0–1 | 1–135 | **0 (0.0%)** | — | PASS |
| `LS_wall12` | `pure_green weak` (max cell) | 300 | 139 | 3 | 141 | **2 (0.7%)** | — | PASS (`<=15`) |
| `LS_wall06` | `green mod` / `magenta mod` / `pure_green mod` | 300/cell | 16 / 4 / 16 | 0 / 0 / 4 | 16 / 4 / 19 | **0 / 0 / 3** (`<=1.0%`) | — | PASS (`<=6`) |
| `LS_wall06` | `green wk` / `magenta wk` / `pure_green wk` | 300/cell | 133 / 125 / 120 | 3 / 1 / 10 | 135 / 126 / 125 | **2 / 1 / 5** (`<=1.7%`) | — | PASS (`<=75`) |
| `LP_wall12` | 9 of 10 cells (`green/magenta/cyan/white`, `pure_green wk`) | 518/cell | 8–433 | 0 | 8–433 | **0 (0.0%)** | 0 | PASS |
| `LP_wall12` | `pure_green moderate` (max cell) | 518 | 417 | 5 | 419 | **2 (0.4%)** | 2 | PASS (`<5%`) |
| `LP_wall06` | `green mod` / `magenta mod` / `pure_green mod` / `pure_green wk` (other 6 cells: `0`) | 518/cell | 413 / 427 / 425 / 304 | 4 / 3 / 5 / 2 | 417 / 430 / 429 / 305 | **4 / 3 / 4 / 1** (`<=0.8%`) | 4 / 3 / 4 / 1 | PASS (`<5%`) |

### C. Moving-Background / Passerby (`MB`), Blind Wall / Zero-D7-Hole (`BL`), & Unseen Noise (`NB`)

- **Moving-Background / Passerby (`MB_passerby_retention`: PASS):**
  - Real FIT 518 windows × 3 unseen passerby seeds: `145 / 145` within 5 BPM (`100.0%` retention, `6` over-10 errors on all 3 seeds; note clean FIT had 0 releases above `v0.4`).
  - Synthetic clean blood pulses (300 windows, where `head_only` IS non-silent at `63 / 300`): **`64 / 300`** with passerby background (**`101.59%` retention** — proving moving backgrounds do not trigger false vetoes!).
- **Blind / Unilluminated Wall & Zero-D7-Hole (`BL_zero_d7_hole`: PASS):**
  - `black_vs_none_max_score_diff = 0.0` (exact bit-for-bit equality between pitch-black/clipped bg and `bg = None`).
  - `max_score_increase_with_bg = 0.0`, **`opened_by_patch_total = 0`** across all 1,718 blind-bg tests (proving D7's `d3160d7` blind-wall defect is closed by mathematical construction!).
  - Honest `bg_share = 0.0` ceiling (lamp hits ONLY the face, 0% of wall): `LS_white mod`: `0/300` head; `LS_cyan mod`: `0/300` head; `LS_green mod`: `90/300` head (`102/300` v14); `LS_magenta mod`: `83/300` head (`90/300` v14); `LP_green_moderate_unlit`: `182/518` head (`448/518` v14), identical for `no_bg` and `unlit_bg`.
- **Unseen-Seed Noise & Shuffled FIT (`NB_zero_added_noise`: PASS):**
  - `0` added bad readings (`0.0%`) and `0` standalone `head_only` accepts across ALL 10 cells (`smix30/50/60`, `AR(2) 0.96/0.97/0.98`, `corr 0.5/0.7/0.9`, and unseen-seed shuffled FIT `518`).

---

## 5. Counts-Only Scientific Root-Cause Analysis (Frozen Checkpoints, Zero Refitting)

Per-fold calibration summary from `fit.json` (counts and scalar thresholds only):

| Model | `real/1` | `passerby/1` | `lamp_bg/0` | `pool_levels` (`real` / `noise` / `smooth` / `lamp_room`) | Fold `level` | Set by | Final BCE loss |
|---|---:|---:|---:|---|---:|---|---:|
| `fold0` | 117 | 449 | 1,483 | `0.81` / `2.97` / `2.93` / **`18.24`** | **18.2358** | `lamp_room` | 0.2260 |
| `fold1` | 109 | 437 | 1,418 | `2.33` / `5.35` / `2.66` / **`11.58`** | **11.5821** | `lamp_room` | 0.1952 |
| `fold2` | 140 | 480 | 1,468 | `1.03` / `4.43` / `2.76` / **`14.78`** | **14.7816** | `lamp_room` | 0.1924 |
| `fold3` | 144 | 520 | 1,532 | `2.61` / `3.40` / `1.59` / **`21.21`** | **21.2135** | `lamp_room` | 0.2137 |
| `full` | 170 | 630 | 1,875 | `1.77` / `3.68` / `2.26` / **`18.06`** | **18.0616** | `lamp_room` | 0.2163 |

Read-only post-hoc inspection of the frozen `v0.14` checkpoints (zero refitting, zero tuning — purely diagnostic, NOT a candidate claim):

1. **The face-vs-background veto physics worked dramatically:**
   On 100 unseen-seed still faces under green lamps scored by frozen `full` (comparing against `full`'s non-`lamp_room` threshold `3.68` purely as a diagnostic ruler):
   - Clean locked positive tones (`300 / 300`): logits **`+9.92` to `+16.55`** (median `+12.71`; `300 / 300 >= 3.68`).
   - Withheld right FIT picks (`46`): logits `-7.45` to **`+7.01`** (median `+0.98`; **`16` ranked strictly above every wrong withheld pick** `max = +1.11`; `5` right / `0` wrong `>= non_lamp`).
   - Still green `room50_mod` (`bg_share=0.50`): logits **`-252.02` median, `-221.07` max** (`0 / 100 >= 3.68`).
   - Still green `room50_wk` (`bg_share=0.50`, weak): logits **`-206.09` median, `+0.46` max** (`0 / 97 >= 3.68`).
   - Still green `room25_mod` (`bg_share=0.25`): logits **`-220.04` median, `-158.65` max** (`0 / 100 >= 3.68`).
   - Still green `wall12_mod` (`bg_share=0.12`): logits **`-168.36` median, `-35.29` max** (`0 / 100 >= 3.68`).
   - Still green `wall06_mod` (`bg_share=0.06`): logits **`-118.15` median, `-37.53` p90** (`3 / 100 >= 3.68` vs `100 / 100` for `v0.12`).
   - Still green `blind00_mod` (`bg_share=0.0`): logits **`+15.52` median, `+20.52` max** (proving the `-130` to `-268` logit suppression comes 100% from the background patch!).
2. **Exact cause of the `11.58–21.21` threshold explosion:**
   - Real FIT backgrounds have natural AC/DC noise std `0.11%` median, `0.27%` p90, up to `3.05%` max.
   - Our `lamp_room` calibration pool drew weak lamps down to `0.2%` face × `0.25` bg_share = **`0.05%` wall modulation**, which is 2× to 60× **below** natural FIT background noise on a small subset of windows (yielding `bg_feats = [0]*6` on those wall-noise-buried rows).
   - Simultaneously, training `face` (`0..23`) and `bg` (`24..29`) jointly inside a single monotone `x U^2` network allowed the 6 background features (whose z-scored neutral value is `+0.4σ`) to absorb `sum(U_bg^2) = 7.1–8.5` and `sum(W_bg^2) = 40–55` (over 2× the face weights `sum(W_face^2) = 19–25`), inflating un-vetoed strong-sinusoid logits up to `+20.5` and pushing `tail_level(lamp_room)` to `11.58–21.21` across all 5 folds.
3. **Direct falsifiable prescription for `v0.15`:**
   Decouple the two physical stages cleanly: keep `v0.12`'s proven 24-feature face head & `real/noise/smooth` calibration **intact** (preserving `+12` within-5 BPM on FIT and keeping `U_bg = 0` so face calibration is never distorted by `bg` weights!), and attach a **separate strictly non-positive background-lamp veto term** (`score_v15 = score_face(x_face) - veto_bg(x_bg)` with `veto_bg >= 0`, calibrated ONLY to have `< 1%` false-veto rate on clean + passerby backgrounds and never feeding wall-noise-buried `0.05%` lamps into the face release threshold!).

---

## 6. Compute Queue (`qex`) & Privacy Accounting

| Stage | `qex` Job ID | Claim | Wall Time | Peak RSS |
|---|---|---|---:|---:|
| FIT extraction (28 ranks × 3 codecs, patches + bg sidecars) | `04efdf72-4bae-4f1c-8862-c73712195ce5` | `--cpu 4 --mem 8G` | 412.31 s (6m 53s) | 153.3 MB |
| Witnessed single FIT trial (`run.sh` + judge `657ffef`) | `2bc27daa-017e-443c-b46e-a6b643de7a62` | `--cpu 4 --mem 8G` | 164.28 s (2m 44s) | 288.2 MB |
| Non-silent unseen-seed red-team suite (`redteam.py`) | `a82ac77f-41bb-473b-bf8e-349268ba4b56` | `--cpu 4 --mem 8G` | 259.37 s (4m 20s) | 280.9 MB |

- **Held scratch directory (intact for `v14-audit`):** `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mirrxor-v14-YWYmo9Ec`
- **Privacy:** Zero raw video, zero FIT patches or extracted bg traces, zero per-participant rows, and zero FIT-trained checkpoints are tracked in git. Only counts-only aggregates (`v14_blood/RESULTS.md`, `v14_blood/counts.json`, `v14_blood/evidence/*`) are committed.

*Development research evidence only; zero clinical claims.*
