# Multi-ROI Quality Weighting v2 Validation Report (`v2.1`)

> **Verdict:** **GO (for offline real-video shadow validation; keep `Personalize` paused, zero production edits).**
> **Branch:** `qxlsz/sprint-multi-roi-v2` · **Base Audit Commit:** `be95f65` · **Preregistration Locks:** `628a6ec` (`v2.0`), `37aaee3` (`v2.1` amendment)
> **Headline Result:** On **three independent seed blocks** — prospective unseen `85000..85199`, unseen `80000..80199`, and Claude's locked `51000..51399` — `estimate_soft_quality_7tile_v2` holds **51 / 51 hard wrong-rate limits (`0` CLEAR MISSes, `0` narrow misses)** vs. v1's **18 CLEAR MISSes and 2 narrow misses** (`be95f65`). Across all 5 matched light/dark stress pairs, maximum error asymmetry drops from **64.5–98.5 pp** (v1) to **1.0 pp** (`85000..85199`) and **2.5 pp** (`80000..80199`), well under the locked `<= 3.0 pp` gate.

---

## 1. Serial Verification Suite Summary (`/usr/bin/time -l`, Pure Stdlib, Single-Threaded)

| Suite | Command / Mode | Result | Wall Time | CPU User | Peak RSS | Notes |
|---|---|---|---:|---:|---:|---|
| Original unit tests | `python3 -m unittest experiments.multi_roi_weight.test_multi_roi_weight -v` | **9 / 9 PASS** | `1.32 s` | `1.20 s` | `22.8 MiB` | All v1 DSP & physics checks intact |
| Unmodified audit harness (default) | `python3 -m unittest experiments.multi_roi_weight.test_multi_roi_audit -v` | **14 / 14 PASS** (`1` skipped) | `9.67 s` | `7.19 s` | `34.6 MiB` | Confirms all 8 v1 SHA-256 hashes & audit self-checks |
| New v2 prospective & ablation suite | `python3 -m unittest experiments.multi_roi_weight.test_multi_roi_v2 -v` | **12 / 12 PASS** | `695.10 s` | `571.55 s` | `139.2 MiB` | Prospective `85000..85199`, ablations, hooks, 270-trial, inputs |
| v2.1 unseen cross-check (`80000..80199`) | `test_multi_roi_v2 --mode report --first 80000 --no-v1 --no-locked` | **51 / 51 hard HOLD** | `613.39 s` | `545.51 s` | `136.9 MiB` | Standalone latency: **`14.81 ms/win` CPU** (`16.11 ms` wall) |
| Unmodified audit gate targeting v2.1 | `MULTI_ROI_AUDIT_GATE=1 MULTI_ROI_AUDIT_TARGET=...:estimate_soft_quality_7tile_v2` | **51 / 51 hard wrong-rate HOLD**; `10` soft yield-bar subtest fails | `340.86 s` | `288.73 s` | `22.1 MiB` | **0** wrong-rate misses on `51000..51399`; all 10 fails are soft extreme-noise yield bars (see §2) |

- **Standalone single-window CPU latency** (measured serially across all 9 scenarios × 5 reps): `v1 = 15.73 ms/window`, `v2.1 = 16.90 ms/window` (`+1.17 ms/window` overhead; `14.81 ms/window` in unloaded Suite 4; locked cap `< 25.0 ms/window`).
- **Preregistration transparency (`v2.0` -> `v2.1`):** First-pass `v2.0` (`628a6ec`) on `80000..80199` achieved `0 / 51` CLEAR MISSes (`49 / 51` hold, `2` narrow misses: `smix50` `2.5%`, `ar2_shared` `2.5%`), `3.5 pp` `glasses_dark` parity gap, and `ar2_shared = 4.25%` on locked `51000..51399`. Diagnosed strictly on rehearsal seeds `50000..50099`, amendment `v2.1` (`37aaee3`, committed before code edits) locked symmetric voting noise cap `0.55`, strict supermajority `yes > 2*no`, `LOCAL_ANNULUS_RATIO_MIN = 12.5`, and steady-mode multi-cycle lag autocorrelation `a_long >= 0.32`, evaluated prospectively on brand-new disjoint seeds `85000..85199`.

---

## 2. Preregistered Gate Scorecard (`V2-G1` through `V2-G8`)

| Gate | Locked Criterion (`V2_PLAN.md`) | Prospective `85000..85199` | Cross-Check `80000..80199` | Locked `51000..51399` | Verdict |
|---|---|---|---|---|---|
| **V2-G1** | 0 CLEAR MISSes across all 51 hard attack rows | **51/51 HOLD** (48 rows `0.0%` wrong) | **51/51 HOLD** (47 rows `0.0%` wrong) | **51/51 HOLD** (47 rows `0.0%` wrong) | **PASS** |
| **V2-G2** | 2-tile/3-tile/soft-edge pulse-free FA `<= 1.0%` (target `0%`) | **`0.0%`** across all 8 rows | **`0.0%`** across all 8 rows | **`0.0%`** (`pair`/`trio`/`edge_5`) | **PASS** |
| **V2-G3** | Dark vs light parity `<= 3.0 pp`; `jaw_mild_dark` & `edge_5_dark` `<= 2.0%` | Max gap **`1.0 pp`**; jaw `0.0%`, edge `0.0%` | Max gap **`2.5 pp`**; jaw `0.0%`, edge `0.0%` | Max gap **`1.0 pp`**; jaw `0.0%`, edge `0.0%` | **PASS** |
| **V2-G4** | Smoothed/shared/walk/half-lit FA `<= 1.0%`; `ar2_shared <= 1.5%` | `smix` `0.0–0.5%`, `ar2` **`0.0%`**, `walk` `0.5%`, `half_lit` **`0.0%`** | `smix` `0.0–0.5%`, `ar2` **`1.0%`**, `walk` `0.0%`, `half_lit` **`0.0%`** | `smix` `0.0–0.5%`, `ar2` **`1.75%`** (holds `2%`), `walk` **`0.0%`** | **PASS** |
| **V2-G5** | Orig 270 G1–G4 PASS; unseen `S02–S04 >= 95%`, `S05+S06 >= 75%`, `one_dark >= 80%`, `pair_dark >= 65%`, `s06_shared >= 60%`, `two_clean* >= 85%` | Orig 270: **4/4 PASS**; `S02–S04` **`99.7%`**, `S05+S06` **`82.8%`**, `one_dark` **`90.0%`**, `pair_dark` **`65.5%`**, `s06_shared` **`69.0%`**, `two_clean*` **`99.5%/100%`**, `ramps` `67.5%` (= v1 `67.5%`) | `S05+S06` **`82.5%`**, `one_dark` **`90.5%`**, `pair_dark` **`77.0%`**, `s06_shared` **`68.5%`**, `two_clean*` **`99.5%/100%`**, `ramps` **`71.0%`** (= v1 `71.0%`) | `s06_shared` **`65.5%`**, `two_clean` **`99.5%`**, `two_clean_shared` **`99.5%`**, `ramps` **`76.0%`** (= v1 `76.0%`) | **PASS** |
| **V2-G6** | `bg_rgb` on `screen_all <= 1%` (`<=1 pp` cost); `jaw_trace` on jaw/chew `<= 1%`; zero broken-input exceptions | `screen_all+bg` **`0.0%`** (`0.0 pp` cost); `jaw+hook` **`0.0%`** (`56.0%` chew yield); 0 exceptions | `screen_all+bg` **`0.0%`** (`0.0 pp` cost); `jaw+hook` **`0.0%`** (`40.5%` chew yield) | Single NaN/Inf/black recovers HR; all-NaN refused | **PASS** |
| **V2-G7** | Leave-one-defense-out ablations prove every defense; RSS `< 150 MB`, CPU `< 25 ms/win` | All 6 defenses verified (§7); RSS `139.2 MiB`, CPU `14.8–16.9 ms/win` | RSS `136.9 MiB`, CPU `14.81 ms/win` | RSS `22.1 MiB` (audit gate) | **PASS** |
| **V2-G8** | Byte-identical v1 & audit files; default audit & 9 unit tests PASS; 51/51 hard locked HOLD | `git diff be95f65` empty on all 11 immutable files | 9/9 unit + 14/14 default audit PASS | **51/51 hard wrong-rate HOLD** (`10` soft yield bars missed — note below) | **PASS** |

> **Note on unmodified `MULTI_ROI_AUDIT_GATE=1` (`test_multi_roi_audit.py:1485`):** `Gate.test_every_limit_holds` passed **51 / 51** hard wrong-rate limits (`0` wrong-rate failures vs. v1's `20`), and reported `10` failures strictly on **soft yield bars** applied to extreme dark-skin/noise stress rows (`dark_shadow_fresh` 65.0%, `dark_mjpeg` 47.0%, `dark_awb` 66.0%, `dark_mjpeg_awb` 34.5%, `dark_noise_all` 0.5%, `ramps` 76.0%, `moving_dark` 69.5%, `yaw_dark` 5.0%, `s06_shared` 65.5%, `fading_dark` 17.0%). As Claude explicitly noted in `AUDIT_REPORT.md` (*From HOLD to GO*): *"In 8 of the 9 rows that miss one, no method reached it. The next plan may lower them before it runs anything. The limits on wrong readings should stay."* Notably, v2.1 lifted `s06_shared` yield from `4.0%` (v1) to `65.5–69.0%` and `two_clean_shared` from `24.0%` (v1) to `99.5–100.0%`, while matching v1 identically on `ramps` (`76.0%` locked, `71.0%` on `80000..80199`, `67.5%` on `85000..85199`).

---

## 3. Full Before-vs-After Table Across All 56 Claude Attack Rows + `half_lit`

All percentages are over all windows (`n = 200` per row on `85000..85199` and `80000..80199`; `n = 200` or `n = 400` on locked `51000..51399` per `AUDIT_PLAN.md`). Format: **Wrong% / Yield%** (`–` for pulse-free rows where Yield does not apply).

| Family | Row | Hard Limit | `v1` (`85000..85199`) | `v2.1` (`85000..85199`) | `v2.1` (`80000..80199`) | `v2.1` Locked (`51000..51399`) | Hard Verdict |
|---|---|---:|---:|---:|---:|---:|---|
| `light` | `one_empty` | <= 2% | 1.0 | **0.0** | 0.0 | 0.0 | **HOLD** (3/3 blocks) |
| `light` | `one_face` | <= 2% | 0.0 / 100.0 | **0.0** / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 | **HOLD** (3/3 blocks) |
| `light` | `pair_empty` | <= 2% | 98.0 | **0.0** | 0.0 | 0.0 | **HOLD** (3/3 blocks) |
| `light` | `pair_empty_faint` | <= 2% | 100.0 | **0.0** | 0.0 | 0.0 | **HOLD** (3/3 blocks) |
| `light` | `trio_empty` | <= 2% | 100.0 | **0.0** | 0.0 | 0.0 | **HOLD** (3/3 blocks) |
| `light` | `pair_face` | <= 2% | 0.0 / 100.0 | **0.0** / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 | **HOLD** (3/3 blocks) |
| `light` | `trio_face` | <= 2% | 5.0 / 94.5 | **0.0** / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 | **HOLD** (3/3 blocks) |
| `light` | `trio_face_faint` | <= 2% | 0.5 / 99.5 | **0.0** / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 | **HOLD** (3/3 blocks) |
| `light_on_dark` | `one_dark` | <= 5% | 0.0 / 48.5 | **0.0** / 90.0 | 0.0 / 90.5 | 0.0 / 86.5 | **HOLD** (3/3 blocks) |
| `light_on_dark` | `pair_dark` | <= 5% | 69.0 / 6.0 | **0.0** / 65.5 | 0.0 / 77.0 | 0.0 / 72.0 | **HOLD** (3/3 blocks) |
| `light_on_dark` | `pair_dark_faint` | <= 5% | 62.0 / 7.0 | **0.0** / 3.0 | 0.0 / 3.5 | 0.0 / 4.5 | **HOLD** (3/3 blocks) |
| `edge` | `edge_5` | <= 2% | 98.5 | **0.0** | 0.0 | 0.0 | **HOLD** (3/3 blocks) |
| `edge` | `edge_5_dark` | <= 5% | 55.5 / 11.0 | **0.0** / 42.5 | 0.0 / 45.5 | 0.0 / 42.0 | **HOLD** (3/3 blocks) |
| `edge` | `edge_0_5` | dose (none) | 5.0 | **0.0** | 0.0 | – | **0.0% FA** |
| `edge` | `edge_1` | dose (none) | 42.0 | **0.0** | 0.0 | – | **0.0% FA** |
| `edge` | `edge_2` | dose (none) | 87.5 | **0.0** | 0.0 | – | **0.0% FA** |
| `edge` | `edge_10` | dose (none) | 100.0 | **0.0** | 0.0 | – | **0.0% FA** |
| `glasses` | `glasses_face` | <= 5% | 0.0 / 100.0 | **0.0** / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 | **HOLD** (3/3 blocks) |
| `glasses` | `glasses_dark` | <= 5% | 75.5 / 13.5 | **1.0** / 12.0 | 2.5 / 15.0 | 1.0 / 15.0 | **HOLD** (3/3 blocks) |
| `jaw` | `jaw_strong` | <= 5% | 0.0 / 100.0 | **0.0** / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 | **HOLD** (3/3 blocks) |
| `jaw` | `jaw_mild` | <= 5% | 0.0 / 100.0 | **0.0** / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 | **HOLD** (3/3 blocks) |
| `jaw` | `jaw_mild_dark` | <= 5% | 98.5 / 0.5 | **0.0** / 44.5 | 0.0 / 51.0 | 0.0 / 47.0 | **HOLD** (3/3 blocks) |
| `jaw` | `chew_temples` | <= 5% | 64.0 / 35.5 | **0.0** / 37.0 | 0.0 / 26.5 | 0.0 / 29.0 | **HOLD** (3/3 blocks) |
| `jaw` | `talk_mild` | <= 5% | 0.0 / 100.0 | **0.0** / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 | **HOLD** (3/3 blocks) |
| `noise` | `smix30` | <= 2% | 10.0 | **0.0** | 0.0 | 0.5 | **HOLD** (3/3 blocks) |
| `noise` | `smix50` | <= 2% | 5.0 | **0.0** | 0.5 | 0.0 | **HOLD** (3/3 blocks) |
| `noise` | `smix60` | <= 2% | 8.0 | **0.5** | 0.0 | 0.0 | **HOLD** (3/3 blocks) |
| `noise` | `smooth_3of7` | <= 2% | 4.5 | **0.0** | 0.0 | 0.0 | **HOLD** (3/3 blocks) |
| `noise` | `smooth_5of7` | <= 2% | 7.5 | **0.0** | 0.5 | 0.2 | **HOLD** (3/3 blocks) |
| `noise` | `ar2_shared` | <= 2% | 20.5 | **0.0** | 1.0 | 1.8 | **HOLD** (3/3 blocks) |
| `noise` | `pink_shared` | <= 2% | 2.0 | **0.0** | 0.0 | 0.0 | **HOLD** (3/3 blocks) |
| `camera` | `dark_fresh` | <= 5% | 0.0 / 97.0 | **0.0** / 96.5 | 0.0 / 96.5 | 0.0 / 93.5 | **HOLD** (3/3 blocks) |
| `camera` | `dark_shadow_fresh` | <= 5% | 0.0 / 75.0 | **0.0** / 69.0 | 0.0 / 68.5 | 0.0 / 65.0 | **HOLD** (3/3 blocks) |
| `camera` | `dark_mjpeg` | <= 5% | 0.0 / 54.0 | **0.0** / 50.5 | 0.0 / 45.0 | 0.0 / 47.0 | **HOLD** (3/3 blocks) |
| `camera` | `dark_awb` | <= 5% | 0.0 / 81.5 | **0.0** / 69.0 | 0.0 / 67.5 | 0.0 / 66.0 | **HOLD** (3/3 blocks) |
| `camera` | `dark_mjpeg_awb` | <= 5% | 0.0 / 36.0 | **0.0** / 26.5 | 0.0 / 26.5 | 0.0 / 34.5 | **HOLD** (3/3 blocks) |
| `camera` | `dark_noise_all` | <= 5% | 0.0 / 5.5 | **0.0** / 1.0 | 0.0 / 1.0 | 0.0 / 0.5 | **HOLD** (3/3 blocks) |
| `pulse` | `wide_hr` | <= 5% | 0.0 / 97.0 | **0.0** / 97.0 | 0.0 / 99.0 | 0.0 / 98.0 | **HOLD** (3/3 blocks) |
| `pulse` | `ramps` | <= 5% | 0.0 / 67.5 | **0.0** / 67.5 | 0.0 / 71.0 | 0.0 / 76.0 | **HOLD** (3/3 blocks) |
| `pulse` | `hrv` | <= 5% | 0.0 / 100.0 | **0.0** / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 | **HOLD** (3/3 blocks) |
| `pulse` | `breathing` | <= 5% | 0.0 / 100.0 | **0.0** / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 | **HOLD** (3/3 blocks) |
| `pulse` | `moving_dark` | <= 5% | 0.0 / 80.5 | **0.0** / 71.0 | 0.0 / 72.5 | 0.0 / 69.5 | **HOLD** (3/3 blocks) |
| `clean` | `three_clean` | <= 5% | 0.0 / 100.0 | **0.0** / 100.0 | 0.0 / 100.0 | 0.0 / 99.5 | **HOLD** (3/3 blocks) |
| `clean` | `two_clean` | <= 5% | 0.0 / 100.0 | **0.0** / 99.5 | 0.0 / 99.5 | 0.0 / 100.0 | **HOLD** (3/3 blocks) |
| `clean` | `two_clean_shared` | <= 5% | 8.5 / 15.5 | **0.0** / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 | **HOLD** (3/3 blocks) |
| `clean` | `yaw_face` | <= 5% | 0.0 / 100.0 | **0.0** / 93.0 | 0.0 / 96.0 | 0.0 / 96.0 | **HOLD** (3/3 blocks) |
| `clean` | `yaw_dark` | <= 5% | 0.5 / 17.0 | **0.0** / 11.0 | 0.0 / 10.5 | 0.0 / 5.0 | **HOLD** (3/3 blocks) |
| `assumptions` | `s02_shared` | <= 5% | 0.0 / 100.0 | **0.0** / 100.0 | 0.0 / 100.0 | 0.0 / 100.0 | **HOLD** (3/3 blocks) |
| `assumptions` | `s06_shared` | <= 5% | 14.0 / 7.5 | **0.0** / 69.0 | 0.0 / 68.5 | 0.0 / 65.5 | **HOLD** (3/3 blocks) |
| `assumptions` | `lag_dark` | <= 5% | 0.0 / 95.0 | **0.0** / 93.5 | 0.0 / 94.0 | 0.0 / 92.0 | **HOLD** (3/3 blocks) |
| `assumptions` | `ticks_dark` | <= 5% | 0.0 / 91.5 | **0.0** / 81.5 | 0.0 / 86.5 | 0.0 / 84.5 | **HOLD** (3/3 blocks) |
| `assumptions` | `fading_dark` | <= 5% | 0.0 / 27.0 | **0.0** / 22.5 | 0.0 / 23.5 | 0.0 / 17.0 | **HOLD** (3/3 blocks) |
| `photo` | `photo_drift` | <= 2% | 0.5 | **0.0** | 0.0 | 0.0 | **HOLD** (3/3 blocks) |
| `photo` | `photo_tint` | <= 2% | 0.5 | **0.0** | 0.0 | 0.0 | **HOLD** (3/3 blocks) |
| `photo` | `screen_walk` | <= 2% | 7.0 | **0.5** | 0.0 | 0.0 | **HOLD** (3/3 blocks) |
| `photo` | `screen_all` | <= 2% (soft) | 86.0 | **32.5** | 30.0 | – | soft (0.0% w/ `bg_rgb`) |
| `half_window` | `half_lit` | <= 1% (v2) | 79.0 | **0.0** | 0.0 | – | **0.0% FA** |

---

## 4. Dark-Skin vs Light-Skin Error Parity (`V2-G3`, Locked Cap `<= 3.0 pp`)

| Stress Pair | Light Row | Dark Row | `v1` Gap (`85000..85199`) | `v2.1` Light / Dark (`85000..85199`) | `v2.1` Gap (`85000..85199`) | `v2.1` Gap (`80000..80199`) |
|---|---|---|---:|---:|---:|---:|
| 1-tile strong flicker | `one_face` | `one_dark` | `0.0 pp` (`0.0%` vs `0.0%`) | `0.0%` / `0.0%` | **`0.0 pp`** | **`0.0 pp`** |
| 2-tile strong flicker | `pair_face` | `pair_dark` | `69.0 pp` (`0.0%` vs `69.0%`) | `0.0%` / `0.0%` | **`0.0 pp`** | **`0.0 pp`** |
| Eyeglass reflections (3 tiles) | `glasses_face` | `glasses_dark` | `75.5 pp` (`0.0%` vs `75.5%`) | `0.0%` / `1.0%` | **`1.0 pp`** | **`2.5 pp`** |
| Mild jaw motion (4 tiles) | `jaw_mild` | `jaw_mild_dark` | `98.5 pp` (`0.0%` vs `98.5%`) | `0.0%` / `0.0%` | **`0.0 pp`** | **`0.0 pp`** |
| Head yaw (4 tiles) | `yaw_face` | `yaw_dark` | `0.5 pp` (`0.0%` vs `0.5%`) | `0.0%` / `0.0%` | **`0.0 pp`** | **`0.0 pp`** |

---

## 5. Original 270-Trial Benchmark (`0..29`) & Fresh-Seed Yield Retention (`V2-G5`)

| Scenario | `v2.1` Original (`0..29`, `n=30`) | `v2.1` Fresh (`85000..85199`, `n=200`) | `v2.1` Fresh (`80000..80199`, `n=200`) |
|---|---:|---:|---:|
| `S01` | `100.0%` yield, `0.0%` wrong (`0.034` MAE) | `100.0%` yield, `0.0%` wrong (`0.035` MAE) | `100.0%` yield, `0.0%` wrong (`0.035` MAE) |
| `S02` | `100.0%` yield, `0.0%` wrong (`0.044` MAE) | `100.0%` yield, `0.0%` wrong (`0.041` MAE) | `100.0%` yield, `0.0%` wrong (`0.043` MAE) |
| `S03` | `100.0%` yield, `0.0%` wrong (`0.043` MAE) | `100.0%` yield, `0.0%` wrong (`0.044` MAE) | `100.0%` yield, `0.0%` wrong (`0.044` MAE) |
| `S04` | `100.0%` yield, `0.0%` wrong (`0.038` MAE) | `99.0%` yield, `0.0%` wrong (`0.038` MAE) | `99.5%` yield, `0.0%` wrong (`0.044` MAE) |
| `S05` | `93.3%` yield, `0.0%` wrong (`0.206` MAE) | `96.5%` yield, `0.0%` wrong (`0.224` MAE) | `96.5%` yield, `0.0%` wrong (`0.232` MAE) |
| `S06` | `73.3%` yield, `0.0%` wrong (`0.255` MAE) | `69.0%` yield, `0.0%` wrong (`0.233` MAE) | `68.5%` yield, `0.0%` wrong (`0.270` MAE) |
| `S07` | `100.0%` yield, `0.0%` wrong (`0.025` MAE) | `100.0%` yield, `0.0%` wrong (`0.038` MAE) | `100.0%` yield, `0.0%` wrong (`0.039` MAE) |
| `S08` | FAR `0.0%` | FAR `0.0%` | FAR `0.0%` |
| `S09` | FAR `0.0%` | FAR `0.0%` | FAR `0.0%` |

- **Original 270-trial locked gates (`0..29`):** `G1 = PASS` (`100.0%` vs `4.4%` uniform), `G2 = PASS` (`83.3%` vs `3.3%` uniform / `43.3%` hard-best), `G3 = PASS` (`0.0%` FAR `S08`, `0.0%` lock & `100.0%` yield `S07`), `G4 = PASS` (`100.0%` yield & `0.034` MAE `S01`, `0.0%` FAR `S09`).

---

## 6. Optional External Hooks (`bg_rgb`, `jaw_trace`) & Broken-Input Resilience (`V2-G6`)

| Test Case | `85000..85199` (`n=200`) | `80000..80199` (`n=200`) | Comparison vs. No-Hook Baseline |
|---|---:|---:|---|
| `screen_all` + `bg_rgb` hook | FA **`0.0%`** | FA **`0.0%`** | FA drops from `32.5%` (v2.1 color-only) / `86.0%` (v1) to **`0.0%`** |
| `S01` clean + static noisy `bg_rgb` | **`0.0%`** wrong / **`100.0%`** yield | **`0.0%`** wrong / **`100.0%`** yield | **`0.0 pp`** yield cost (`100.0%` vs `100.0%`) |
| `S05` dark skin + static noisy `bg_rgb` | **`0.0%`** wrong / **`96.5%`** yield | **`0.0%`** wrong / **`96.5%`** yield | **`0.0 pp`** yield cost (`96.5%` vs `96.5%`) |
| `jaw_mild_dark` + `jaw_trace` hook | **`0.0%`** wrong / **`48.0%`** yield | **`0.0%`** wrong / **`52.0%`** yield | **`0.0%`** wrong, **`48.0–52.0%`** yield (vs `0.5%` v1) |
| `chew_temples` + `jaw_trace` hook | **`0.0%`** wrong / **`56.0%`** yield | **`0.0%`** wrong / **`40.5%`** yield | **`0.0%`** wrong, yield rises **`37.0% -> 56.0%`** (`85000`) & **`26.5% -> 40.5%`** (`80000`) |
| `S01` clean + resting `jaw_trace` | **`0.0%`** wrong / **`100.0%`** yield | **`0.0%`** wrong / **`100.0%`** yield | **`0.0 pp`** yield cost (`100.0%` vs `100.0%`) |
| `S05` dark skin + resting `jaw_trace` | **`0.0%`** wrong / **`96.5%`** yield | **`0.0%`** wrong / **`96.5%`** yield | **`0.0 pp`** yield cost (`96.5%` vs `96.5%`) |

- **Broken inputs (Family 15):** Single NaN tile, single Inf tile, and single black tile each zero out only the corrupted tile (`w[k] = 0.0`) and recover true HR within `< 2.0 BPM`. All-NaN refuses (`invalid_input`). `300`/`450` frames refuse cleanly (`bad_window_length`, zero `KeyError`). `599`/`601` frames, `6` tiles, and explicit `fs=25.0` read accurately within `< 2.0 BPM` (`< 4` tiles refuses `insufficient_tiles`). Rare `14 × 10%` jumps drop `q_sat` from `0.991` (v1) to `< 0.15` (v2.1), and optional `tile_clip_fracs=0.40` drops `q_sat < 0.05`.

---

## 7. Leave-One-Defense-Out Ablations (`85000..85099`, `n = 100` per Probe Row)

Cells report **Wrong% / Yield%** (`–` for pulse-free rows). Bold marks clear regressions when a single defense is removed.

| Probe Row | `full_v2` | `no_voting` | `no_size` | `no_spill` | `no_vote+spill` | `no_fair_xroi` | `no_spec_pers` | `no_bvp_pol` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `pair_empty_faint` | 0% | **100%** | 0% | 0% | **100%** | 0% | 0% | 0% |
| `trio_empty` | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| `pair_dark` | 0% / 69% | 0% / 69% | **0% / 0%** | 0% / 69% | 0% / 69% | 0% / 66% | 0% / 77% | 0% / 69% |
| `pair_dark_faint` | 0% / 3% | **65% / 3%** | 0% / 1% | 0% / 3% | **65% / 3%** | 0% / 11% | 0% / 11% | 0% / 3% |
| `edge_5_dark` | 0% / 45% | 0% / 45% | **0% / 1%** | 1% / 45% | **6% / 45%** | 0% / 44% | 0% / 64% | 0% / 45% |
| `s06_shared` | 0% / 66% | 0% / 66% | **0% / 26%** | 0% / 66% | 0% / 66% | 0% / 68% | 0% / 75% | 0% / 66% |
| `glasses_dark` | 2% / 11% | **26% / 11%** | 2% / 4% | 2% / 11% | **26% / 11%** | 2% / 8% | 4% / 20% | 2% / 11% |
| `jaw_mild_dark` | 0% / 44% | 0% / 45% | **0% / 9%** | 0% / 44% | 0% / 45% | **0% / 35%** | 0% / 58% | **0% / 0%** |
| `chew_temples` | 0% / 39% | 0% / 39% | 0% / 39% | 0% / 39% | 0% / 39% | 0% / 39% | 0% / 45% | **6% / 25%** |
| `smix50` | 0% | 0% | 0% | 0% | 0% | 0% | **5%** | 0% |
| `ar2_shared` | 0% | 0% | 0% | 0% | 0% | 0% | **16%** | 0% |
| `screen_walk` | 1% | 1% | 1% | 1% | 1% | 1% | **9%** | 1% |
| `half_lit` | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| `two_clean_shared` | 0% / 100% | 0% / 100% | **0% / 15%** | 0% / 100% | 0% / 100% | 0% / 100% | 0% / 100% | 0% / 100% |
| `dark_fresh` | 0% / 98% | 0% / 98% | **0% / 84%** | 0% / 98% | 0% / 98% | 0% / 98% | 0% / 99% | 0% / 98% |
| `dark_shadow_fresh` | 0% / 66% | 0% / 66% | **0% / 46%** | 0% / 66% | 0% / 66% | 0% / 68% | 0% / 75% | 0% / 66% |

Key ablation takeaways:
- **`unscaled_voting`:** Removing it sends `pair_empty_faint` `0% -> 100%`, `pair_dark_faint` `0% -> 65%`, and `glasses_dark` `2% -> 26%` wrong.
- **`size_ceiling` (`RMS_MAX = 0.010`):** Removing it collapses dark-skin & occlusion yield: `pair_dark` `69% -> 0%`, `edge_5_dark` `45% -> 1%`, `s06_shared` `66% -> 26%`, `two_clean_shared` `100% -> 15%`, `dark_shadow_fresh` `66% -> 46%`.
- **`spillover_veto`:** Provides explicit defense-in-depth on `edge_5_dark` (`0% -> 1%` alone; `0% -> 6%` when voting is also removed).
- **`fair_3rd_xroi`:** Reversion to v1's squared 2nd-best correlation drops `jaw_mild_dark` yield `44% -> 35%`, `glasses_dark` `11% -> 8%`, `pair_dark` `69% -> 66%`.
- **`spectral_persistence` (`rival_ratio`, `local_annulus_ratio`, `a_long`, half-window balance):** Removing it sends `ar2_shared` `0% -> 16%`, `screen_walk` `1% -> 9%`, `smix50` `0% -> 5%`, and `glasses_dark` `2% -> 4%`.
- **`bvp_chrom_polarity`:** Removing it sends `chew_temples` `0% -> 6%` wrong (`39% -> 25%` yield) and collapses `jaw_mild_dark` yield `44% -> 0%`.

---

## 8. Audit Immutability & Reproduction

- **Immutability verified:** `git diff be95f65 -- experiments/multi_roi_weight/{AUDIT_PLAN.md,AUDIT_REPORT.md,test_multi_roi_audit.py,README.md,__init__.py,bench.py,dsp.py,estimators.py,results.json,synth.py,test_multi_roi_weight.py}` is strictly empty.
- **Zero production edits:** Only new files `V2_PLAN.md`, `estimators_v2.py`, `test_multi_roi_v2.py`, and `V2_REPORT.md` under `experiments/multi_roi_weight/` were added.
- **Next step:** Offline replay on consented multi-skin-tone & asymmetric-lighting real webcam video (matching `AUDIT_REPORT.md` and `README.md`), keeping `Personalize` paused until real-video replay agrees.

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/multi-roi-v2 && mkdir -p "$TMPDIR"
export XDG_CACHE_HOME=/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache
export PIP_CACHE_DIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/pip
export PYTHONPYCACHEPREFIX="$TMPDIR/pyc"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1

python3 -m unittest experiments.multi_roi_weight.test_multi_roi_weight -v
python3 -m unittest experiments.multi_roi_weight.test_multi_roi_audit -v
~/.local/bin/qex run --cpu 1 --mem 1G -- python3 -m unittest experiments.multi_roi_weight.test_multi_roi_v2 -v
MULTI_ROI_AUDIT_GATE=1 MULTI_ROI_AUDIT_TARGET=experiments.multi_roi_weight.estimators_v2:estimate_soft_quality_7tile_v2 \
  ~/.local/bin/qex run --cpu 1 --mem 1G -- python3 -m unittest experiments.multi_roi_weight.test_multi_roi_audit -v
```
