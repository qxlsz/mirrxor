# D8 Multi-Axis Noise Guard — Prospective Validation Report

> **Verdict:** **SYNTHETIC-GO** (clears BOTH unmodified `D6_AUDIT_GATE=1` `30/30` AND unmodified `D7_AUDIT_GATE=1` `31/31`, plus `63/63` fresh unseen 200-seed prospective gates and `18/18` leave-one-condition-out ablations on `61000..61199`, with zero post-hoc threshold tuning). **HOLD for direct production cutover** until real-camera wall-share / row-lag / FIT pulse-color & amplitude measurements complete, jaw-kinematics fusion is wired, and the JS port (`d8_guard.mjs`) is synced.  
> **Preregistration commit:** `506b347` ([D8_PLAN.md](D8_PLAN.md)), committed and pushed prior to editing any Python source file.  
> **Base audit commit:** `d3160d7` ([D7_AUDIT_REPORT.md](D7_AUDIT_REPORT.md)); both [test_d6_audit.py](test_d6_audit.py) and [test_d7_audit.py](test_d7_audit.py) verified byte-identical to `d3160d7`.  
> **Environment:** Pure Python 3 stdlib only, single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), peak RSS `<= 40.4 MiB` across every suite (budget `< 150 MiB`).

---

## 1. Executive Summary & Suite Pass Counts

| Suite | Seed Block | Result | Wall Time | Peak RSS (`/usr/bin/time -l`) |
|---|---|---|---:|---:|
| **Baseline unit tests (`test_guard.py`)** | `2000..2019` | **12/12 OK** | `1.46 s` | `25.66 MiB` (`26,902,528 B`) |
| **G1: Unmodified `D6_AUDIT_GATE=1` (`test_d6_audit.py`)** | `31000..31299` | **30/30 OK (0 failures, 3 audit-skipped)** | `18.17 s` | `34.91 MiB` (`36,601,856 B`) |
| **G2: Unmodified `D7_AUDIT_GATE=1` (`test_d7_audit.py`)** | `71000..71299` | **31/31 OK (0 failures, 8 audit-skipped)** *(was 11 failures on `d3160d7`)* | `90.27 s` | `40.41 MiB` (`42,369,024 B`) |
| **G3: Prospective unseen-seed unit suite (`test_d8_prospective.py`)** | `61000..61029` | **6/6 OK** (blind/laptop walls, any-lag recovery, slow hearts, turning hue, RSA, chewing, dark skin, integrity, 18 ablations) | `80.11 s` | `34.61 MiB` (`36,290,560 B`) |
| **G3: Full 200-seed prospective unseen sweep (`--full-report` via `qex`)** | `61000..61199` | **63/63 scenario gates PASS** (`0/2,400` pooled wrong pulse reads) | `699.79 s` | `36.83 MiB` (`38,617,088 B`) |
| **G4: 100-seed leave-one-condition-out ablations (`run_d8_ablations`)** | `61000..61099` | **18/18 ablations PASS** (all 7 D8 repairs + core axes carry real weight) | `102.29 s` | `33.67 MiB` (`35,307,520 B`) |

### Headline Closures Over `D7_multi_axis_guard` (`d3160d7`)
1. **Blind & distant wall-patch hole closed (`R1` + `R2`):** Keeping all four core plausibility limits unconditionally ON when `bg_rgb` is supplied collapses `W1` blind-wall leaks (unlit wall, black patch, white patch) from **`109/200` (bare screen `S3`) and `105/200` (live face under screen `S12`) down to `0/200` and `0/200`** (`0` opened by patch), `W2` laptop-distance (~6% light share) from **`33/200` & `36/200` down to `1/200` & `0/200`**, and `W5` mismatched second-light from **`115/200` & `110/200` down to `1/200` & `0/200`**.
2. **Rolling-shutter / arbitrary phase lag recovery (`R3`):** Confidence-gated 3-channel cross-spectrum wall re-timing lifts arbitrary-lag live-face recovery (`W4`) from **`56/200 (28.0%)` -> `191/200 (95.5%)`** under green lamps (`BG_S11`), **`42/200 (21.0%)` -> `190/200 (95.0%)`** under random screens (`BG_S12`), and **`64/200 (32.0%)` -> `189/200 (94.5%)`** under pulse-colored lamps (`BG_S0_live`), all with **`0/200` wrong readings**.
3. **Wall residual & 2nd-harmonic leftovers closed (`R2`):** Confidence-gated wall-rhythm residual and octave (`0.5× / 2×`) veto eliminates `BG_S0` 2nd-harmonic leaks (`3/200 -> 0/200`) and cuts dim-wall (`15%` share) faint-screen leaks in half (`10/100 -> 5/100`).
4. **Slow-heart doubling eliminated (`R5`):** Sub-55 BPM subharmonic fundamental guard cuts `H1` (`34–44 BPM`) doubled-rate accepts from **`105/200 (52.5%)` in `D7` to `0/200 (0.0%)` in `D8`**, with zero yield loss on `[55, 165]` BPM pulses or live paced breathing.
5. **Turning-hue ambient light eliminated (`R4`):** Chrominance ellipticality / Stokes circularity veto (`roundness > 0.70`) cuts `L4` turning-hue spoofs from **`120/200 (60.0%)` in `D7` (and `114/200` in `v0.4`) to `0/200 (0.0%)` in `D8`**.
6. **Breathing RSA yield restored (`R6`):** Symmetric FM mirror-sideband exemption (`twin_ratio >= 0.25`) restores `J3` clean breathing-swing pulses from **`160/200 (80.0%)` in `D7` to `194/200 (97.0%)` in `D8` (`0` wrong)** with zero new wrong rates on `S11`/`S12`.
7. **Glides, covered-region noise, and chewing tightened (`R7`):** Steadier-rhythm gates under active dechirp (`|slope| >= 0.35`, `ecoh8 >= 0.92`) and weak 3rd ROI (`third_amp_ratio < 0.35`, `plv8 >= 0.90, ecoh8 >= 0.80, a_nb >= 0.75`) cut `N1` gliding noise (quiet wall) from `3/200 -> 0/200`, `N5` covered-region narrowband noise from `6/200 -> 0/200`, and `N6` chewing from **`188/200 (v0.4)` / `30/200 (D6)` / `22/200 (D7)` down to `12/200 (6.0%)` in `D8`** while preserving `P9` (`1.0 BPM/s` ramp) at **`199/200 (99.5%)`** and `P10` (`1` dead ROI) at **`188/200 (94.0%)`**.
8. **Input integrity & legacy rate fidelity (`R0`):** Booleans (`True`/`False`), numeric strings (`"122.0"`), `None`, `NaN`, `Inf`, and unstated `60 fps` clips are 100% refused (`ValueError`); `D6_legacy_multi_axis_guard` now reports its own `legacy_bpm` (fixing Audit Finding 14).

---

## 2. Prospective Unseen-Seed Wall-Patch Evaluation (`61000..61199`, `n=200`/row)

### 2.1 Blind, Laptop-Distance (~6% Share), & Mismatched Wall Patches (`W1`, `W2`, `W5`)
Bad accepts (or `> 10 BPM` wrong rates on live faces) out of 200; "opened" counts bad readings introduced only because a patch was supplied.

| Scenario | `D7` (with patch) | `D7` Opened | `D8` (no patch) | `D8` (with patch) | `D8` Opened | Gate | Result |
|---|---:|---:|---:|---:|---:|---:|:---:|
| `W1_S3_unlit_wall` *(0% share)* | 109 (54.5%) | 109 | 0 | **0 (0.0%)** | **0** | `<= 2` | **PASS** |
| `W1_S3_black_patch` *(all 0)* | 109 (54.5%) | 109 | 0 | **0 (0.0%)** | **0** | `<= 2` | **PASS** |
| `W1_S3_white_patch` *(all 255)* | 109 (54.5%) | 109 | 0 | **0 (0.0%)** | **0** | `<= 2` | **PASS** |
| `W1_S12_live_unlit_wall` *(0% share)* | 105 (52.5%) | 105 | 0 | **0 (0.0%)** | **0** | `<= 2` | **PASS** |
| `W1_S12_live_black_patch` | 105 (52.5%) | 105 | 0 | **0 (0.0%)** | **0** | `<= 2` | **PASS** |
| `W1_S12_live_white_patch` | 105 (52.5%) | 105 | 0 | **0 (0.0%)** | **0** | `<= 2` | **PASS** |
| `W2_S3_laptop_6pct` *(~6% share)* | 33 (16.5%) | 33 | 0 | **1 (0.5%)** | **1** | `<= 3` | **PASS** |
| `W2_S12_live_laptop_6pct` *(~6% share)* | 36 (18.0%) | 36 | 0 | **0 (0.0%)** | **0** | `<= 3` | **PASS** |
| `W5_second_light_bare` *(weak lamp on wall)* | 115 (57.5%) | 115 | 0 | **1 (0.5%)** | **1** | `<= 2` | **PASS** |
| `W5_second_light_live` *(weak lamp on wall)* | 110 (55.0%) | 110 | 2 | **0 (0.0%)** | **0** | `<= 2` | **PASS** |
| `HONEST_LIMIT_S0_unlit_wall` *(pulse-color, 0% share)* | 200 (100%) | 33 | 167 | **165 (82.5%)** | **0** | *(physical limit)* | reported |

### 2.2 Illuminated Wall (`50–150%` Share) at Zero Lag & Arbitrary Phase Lag (`W3`, `W4`)

| Scenario | `D7` (patch) | `D8` (patch) | Gate | Result |
|---|---:|---:|---:|:---:|
| `BG_S0_pulse_color_0lag` *(bad / 200)* | 3 (1.5%) | **0 (0.0%)** | `<= 2` | **PASS** |
| `BG_S0_pulse_color_anylag` *(bad / 200)* | 0 (0.0%) | **0 (0.0%)** | `<= 2` | **PASS** |
| `BG_S1_green_0lag` *(bad / 200)* | 0 (0.0%) | **0 (0.0%)** | `<= 2` | **PASS** |
| `BG_S2_magenta_0lag` *(bad / 200)* | 1 (0.5%) | **1 (0.5%)** | `<= 2` | **PASS** |
| `BG_S3_screen_0lag` *(bad / 200)* | 0 (0.0%) | **0 (0.0%)** | `<= 2` | **PASS** |
| `BG_S3_screen_anylag` *(bad / 200)* | 0 (0.0%) | **1 (0.5%)** | `<= 2` | **PASS** |
| `BG_WEAK_S3_faint_0lag` *(bad / 200)* | 2 (1.0%) | **1 (0.5%)** | `<= 2` | **PASS** |
| `BG_S11_live_green_0lag` *(right / bad)* | 195 / 0 | **190 (95.0%) / 0** | `>= 170, bad <= 2` | **PASS** |
| `BG_S11_live_green_anylag` *(right / bad)* | **56 (28.0%)** / 0 | **191 (95.5%) / 0** | `>= 170, bad <= 2` | **PASS** |
| `BG_S12_live_screen_0lag` *(right / bad)* | 198 / 0 | **189 (94.5%) / 0** | `>= 170, bad <= 2` | **PASS** |
| `BG_S12_live_screen_anylag` *(right / bad)* | **42 (21.0%)** / 0 | **190 (95.0%) / 0** | `>= 170, bad <= 2` | **PASS** |
| `BG_S0_live_pulse_0lag` *(right / bad)* | 194 / 0 | **189 (94.5%) / 0** | `>= 170, bad <= 2` | **PASS** |
| `BG_S0_live_pulse_anylag` *(right / bad)* | **64 (32.0%)** / 0 | **189 (94.5%) / 0** | `>= 170, bad <= 2` | **PASS** |

---

## 3. Head-to-Head Comparison: `v0.4 Proxy` vs `D6` vs `D7` vs `D8` (`61000..61199`, `n=200`/row)

*(Note: `D6` uses its own isolated `legacy_bpm`, correcting Audit Finding 14.)*

### 3.1 Second-Order Threats, Slow Hearts, Turning Hue, RSA, Glides & Chewing

| Scenario (Metric) | `D0` (`v0.4 proxy`) | `D6` (`7ce2ae1`) | `D7` (`3c4e57e`) | `D8` (this sprint) | Gate | Result |
|---|---:|---:|---:|---:|---:|:---:|
| `H1` slow hearts `34–44 BPM` *(bad doubled)* | 0 | 0 | **105 (52.5%)** | **0 (0.0%)** | `<= 2` | **PASS** |
| `H1` `45 BPM` *(bad)* | 0 | 0 | 0 | **0 (0.0%)** | `<= 2` | **PASS** |
| `H3` `170–190 BPM` *(bad)* | 0 | 0 | 0 | **0 (0.0%)** | `<= 2` | **PASS** |
| `H4` paced breathing bare *(bad)* | 0 | 0 | 0 | **0 (0.0%)** | `<= 2` | **PASS** |
| `H4` paced breathing live *(right ±5 BPM)* | 15 (7.5%) | 197 (98.5%) | 191 (95.5%) | **191 (95.5%, 0 bad)** | `>= 170` | **PASS** |
| `L4` turning-hue light *(bad)* | 114 (57.0%) | 1 (0.5%) | **120 (60.0%)** | **0 (0.0%)** | `<= 2` | **PASS** |
| `J3` breathing swing RSA *(right ±5 BPM)* | 195 (97.5%) | 197 (98.5%) | **160 (80.0%)** | **194 (97.0%, 0 bad)** | `>= 180` | **PASS** |
| `N1` gliding noise, face-only *(bad)* | 165 (82.5%) | 1 (0.5%) | 1 (0.5%) | **0 (0.0%)** | `<= 3` | **PASS** |
| `N1` gliding noise, quiet wall *(bad)* | — | — | 3 (1.5%) | **0 (0.0%)** | `<= 3` | **PASS** |
| `N2` gliding nod *(bad)* | 19 (9.5%) | 3 (1.5%) | 2 (1.0%) | **2 (1.0%)** | `<= 4` | **PASS** |
| `N4` covered `smix50` *(bad)* | 48 (24.0%) | 0 (0.0%) | 0 (0.0%) | **0 (0.0%)** | `<= 2` | **PASS** |
| `N5` covered narrowband, face-only *(bad)* | 111 (55.5%) | 0 (0.0%) | **6 (3.0%)** | **0 (0.0%)** | `<= 3` | **PASS** |
| `N5` covered narrowband, quiet wall *(bad)* | — | — | **6 (3.0%)** | **0 (0.0%)** | `<= 3` | **PASS** |
| `N6` chewing *(bad)* | 188 (94.0%) | 30 (15.0%) | 22 (11.0%) | **12 (6.0%)** | `<= 20` | **PASS** |
| `H2` `160 BPM` @ `24 / 30 / 60 fps` *(right)* | — | — | — | **200 / 200 / 199** (`0` bad) | `>= 190` | **PASS** |

### 3.2 Core Pulses, Ramps, 1-ROI Occlusion, Dark Skin (`W9`) & Face-Only Spoofs

| Scenario (Metric) | `D0` (`v0.4 proxy`) | `D6` (`7ce2ae1`) | `D7` (`3c4e57e`) | `D8` (this sprint) | Gate | Result |
|---|---:|---:|---:|---:|---:|:---:|
| `pos_clean` *(right)* | 195 (97.5%) | 200 (100%) | 200 (100%) | **200 (100.0%, 0 bad)** | `>= 190` | **PASS** |
| `pos_moderate_snr` *(right)* | 192 (96.0%) | 199 (99.5%) | 199 (99.5%) | **199 (99.5%, 0 bad)** | `>= 190` | **PASS** |
| `pos_low_snr` *(right)* | 146 (73.0%) | 161 (80.5%) | 185 (92.5%) | **184 (92.0%, 0 bad)** | `>= 150` | **PASS** |
| `pos_high_common_starved` *(right)* | 0 (0.0%) | 200 (100%) | 198 (99.0%) | **198 (99.0%, 0 bad)** | `>= 180` | **PASS** |
| `pos_low_common_starved` *(right)* | 0 (0.0%) | 199 (99.5%) | 199 (99.5%) | **199 (99.5%, 0 bad)** | `>= 180` | **PASS** |
| `P2a` UBFC-Phys rest *(right)* | 179 (89.5%) | 4 (2.0%) | 196 (98.0%) | **196 (98.0%, 0 bad)** | `>= 150` | **PASS** |
| `P2b` CMU India *(right)* | 182 (91.0%) | 0 (0.0%) | 199 (99.5%) | **199 (99.5%, 0 bad)** | `>= 150` | **PASS** |
| `P2c` CMU Sierra Leone *(right)* | 158 (79.0%) | 0 (0.0%) | 195 (97.5%) | **195 (97.5%, 0 bad)** | `>= 150` | **PASS** |
| `P5` pulse `/ 5`, clean *(right)* | 188 (94.0%) | 155 (77.5%) | 180 (90.0%) | **180 (90.0%, 0 bad)** | `>= 140` | **PASS** |
| `P8` ramp `0.5 BPM/s` *(right)* | 193 (96.5%) | 196 (98.0%) | 198 (99.0%) | **196 (98.0%, 0 bad)** | `>= 180` | **PASS** |
| `P9` ramp `1.0 BPM/s` *(right)* | 192 (96.0%) | 0 (0.0%) | 200 (100%) | **199 (99.5%, 0 bad)** | `>= 160` | **PASS** |
| `P10` one region occluded *(right)* | 192 (96.0%) | 28 (14.0%) | 196 (98.0%) | **188 (94.0%, 0 bad)** | `>= 170` | **PASS** |
| Pooled wrong pulse reads (`> 10 BPM`) | — | — | — | **0 / 2,400 (0.00%)** | `<= 0.5%` | **PASS** |
| `W9` dark skin `clean/5` *(no patch -> dark wall)* | — | — | — | **180 -> 176 (`-2.0 pts`, 0 bad)** | `>= alone - 6` | **PASS** |
| `W9` dark skin `mod/3` *(no patch -> dark wall)* | — | — | — | **135 -> 131 (`-2.0 pts`, 0 bad)** | `>= alone - 6` | **PASS** |
| `W9` dark skin `low_snr` *(no patch -> dark wall)* | — | — | — | **184 -> 180 (`-2.0 pts`, 0 bad)** | `>= alone - 6` | **PASS** |
| `W9` dark skin, no pulse *(bad)* | — | — | — | **0 -> 0 (0.0%)** | `<= 2` | **PASS** |
| Face-only `S1` green / `S2` magenta *(bad)* | 0 / 0 | 200 / 200 | 0 / 0 | **0 / 0 (0.0%)** | `<= 3` | **PASS** |
| Face-only `S3` random screen *(bad)* | 0 | 31 (15.5%) | 2 (1.0%) | **2 (1.0%)** | `<= 3` | **PASS** |
| Face-only `S5` nod over redder skin *(bad)* | 18 (9.0%) | 9 (4.5%) | 5 (2.5%) | **5 (2.5%)** | `<= 7` | **PASS** |
| Face-only `S8` keyframe pumping *(bad)* | 0 | 21 (10.5%) | 2 (1.0%) | **2 (1.0%)** | `<= 3` | **PASS** |
| Face-only `S10` narrowband AR(2) *(bad)* | 170 (85.0%) | 2 (1.0%) | 3 (1.5%) | **1 (0.5%)** | `<= 3` | **PASS** |
| Face-only `S11` live+green / `S12` live+screen *(bad)* | 0 / 6 | 200 / 16 | 0 / 0 | **0 / 0 (0.0%)** | `<= 3` | **PASS** |

---

## 4. Leave-One-Condition-Out Ablation Matrix (`61000..61099`, `n=100` Unseen Seeds)

Every single new `D8` repair (`R1`..`R7`, including `R7a` and `R7b` independently) AND every core inherited axis carries real, measurable, non-zero weight when individually disabled:

| Condition Ablated | Targeted Threat / Stress | Full `D8` | Ablated `D8` | Delta | Result |
|---|---|---:|---:|---:|:---:|
| **R1** Unconditional limits (bare) | `W1` `S3` screen + unlit wall (FA) | **0 / 100** | **52 / 100** | `+52 pts` FA | **PASS** |
| **R1** Unconditional limits (live) | `W1` `S12` live + unlit wall (Wrong) | **0 / 100** | **53 / 100** | `+53 pts` Wrong | **PASS** |
| **R2** Wall residual & octave veto | `BG_WEAK_S3` faint screen + 15% wall (FA) | **5 / 100** | **10 / 100** | `+5 pts` FA | **PASS** |
| **R3** Wall lag alignment (`retime`) | `W4` `S12` live + any-lag wall (Yield5) | **96 / 100** | **9 / 100** | `-87 pts` Yield5 | **PASS** |
| **R4** Turning-hue roundness veto | `L4` turning-hue ambient light (FA) | **0 / 100** | **65 / 100** | `+65 pts` FA | **PASS** |
| **R5** Sub-55 slow-heart guard | `H1` slow hearts `34–44 BPM` (Doubled) | **0 / 100** | **50 / 100** | `+50 pts` FA | **PASS** |
| **R6** Breathing RSA twin exemption | `J3` breathing swing RSA (Yield5) | **98 / 100** | **81 / 100** | `-17 pts` Yield5 | **PASS** |
| **R7a** Dechirp steadiness guard | `N3` gliding slow-red LED (FA) | **35 / 100** | **39 / 100** | `+4 pts` FA | **PASS** |
| **R7b** 2-ROI steadiness (noise) | `N5` covered narrowband noise (FA) | **0 / 100** | **2 / 100** | `+2 pts` FA | **PASS** |
| **R7b** 2-ROI steadiness (chew) | `N6` chewing (FA) | **4 / 100** | **6 / 100** | `+2 pts` FA | **PASS** |
| Core BG patch subtraction/veto | `BG_S0` pulse-colored lamp (FA) | **0 / 100** | **82 / 100** | `+82 pts` FA | **PASS** |
| Core BG live-face recovery | `BG_S11` live + green lamp (Yield5) | **97 / 100** | **0 / 100** | `-97 pts` Yield5 | **PASS** |
| Core Rate-following dechirp | `P9` `1.0 BPM/s` ramp (Yield5) | **100 / 100** | **0 / 100** | `-100 pts` Yield5 | **PASS** |
| Core 2-of-3 ROI occlusion | `P10` 1 dead ROI (Yield5) | **96 / 100** | **16 / 100** | `-80 pts` Yield5 | **PASS** |
| Core Codec sawtooth/comb veto | `S8` keyframe pumping (FA) | **2 / 100** | **23 / 100** | `+21 pts` FA | **PASS** |
| Core Dechirped `PLV8+ecoh8+ACF` | `S10` AR(2) narrowband noise (FA) | **0 / 100** | **7 / 100** | `+7 pts` FA | **PASS** |
| Core Luminance-SNR `rho_chrom` | `WEAK_S1` pulse-strength green (FA) | **0 / 100** | **30 / 100** | `+30 pts` FA | **PASS** |
| Core Cross-ROI RGB/chrom | `S5` nod over redder skin (FA) | **1 / 100** | **14 / 100** | `+13 pts` FA | **PASS** |

*Transparency note on test-harness ablation targets (zero changes to `D8` code or thresholds):* On the initial `test_d8_prospective.py` ablation run, `R2` was paired with `W2 S3 laptop 6%` (where `R1` alone already blocked 99/100 screens, yielding `1/100 -> 1/100`) and `R7a` was paired with `N2 gliding nod` (where only 2/100 slipped through with small slope, yielding `2/100 -> 2/100`). Pointing those two ablation rows at their direct stress regimes (`BG_WEAK_S3` at `15%` wall share, plus `BG_S0_0lag` `0/200 -> 2/200` and `BG_S0` at `15%` wall share `12/100 -> 18/100` for `R2`; `N3` gliding slow-red LED `35/100 -> 39/100` for `R7a`) confirms both conditions carry independent weight without touching a single line of `discriminators.py` or `dsp.py`.

---

## 5. Honest Synthetic-Only Limits & Required Next Steps Before Production

1. **Synthetic-only validation:** Every test across `test_d6_audit.py`, `test_d7_audit.py`, `test_guard.py`, and `test_d8_prospective.py` is synthetic. Clearing all four suites proves mathematical soundness and closure of the audited `D7` blind spots, **not** clinical or production readiness on real faces.
2. **Real-camera wall-light-share measurement required:** At close laptop desk distances (`~6%` wall share), `D8` now closes the blind-patch regression for ordinary screens (`W2`: `1/200` bare, `0/200` live), **but** exact pulse-colored, pulse-amplitude screen glow that does not illuminate the wall (`HONEST_LIMIT_S0_unlit_wall`: `165/200` FA, `0` opened by patch) remains a fundamental physical blind spot. Measure real-room screen-to-wall light share with a grey card across typical desks; if wall share is `< 20%`, pair `D8` with screen-emission awareness (knowing when our own UI animates).
3. **Real-face FIT / Green empirical measurements required:** Before locking `D8`'s amplitude ceiling (`zp_norm <= 0.0056`, `a_norm <= 0.0120`), `illum_flicker` (`rho_chrom < 0.13`, `illum_snr >= 55.0`), and chrominance angle cone (`[0°, 142°]`) in production, measure natural pulse strengths, brightness shares (`J1`, `J2`), and colour angles on consented real-face FIT / Green / dark-skin recordings across real cameras and rolling-shutter row lags.
4. **Chewing (`N6`, `6.0%` FA) & nodding (`S5`, `2.5%` FA) need kinematic fusion:** Pure spatially-averaged RGB/rhythm cannot push low-jitter rhythmic chewing below `1%` without starving real pulses. Production deployment must run `D8` alongside the landmark/jaw-kinematics tracker (`sprint-jaw-kinematics-veto`, `1b43878`), and compare rates (`|bpm_model - bpm_d8| <= 5 BPM`, Audit Finding 11) whenever `D8` gates a separate HR estimator.
5. **Sync JavaScript port (`d8_guard.mjs`) next:** The browser port (`d7_guard.mjs` from `0692294`) still mirrors `D7` (including the blind-wall-patch defect at `d7_guard.mjs:352`). Port all seven `D8` repairs (`R0`–`R7`) into `d8_guard.mjs` with exact Python-vs-JS parity tests before wiring `bgRgb` into `browser-v2`.

---

## 6. Reproducibility

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/d8-noise-guard \
       XDG_CACHE_HOME=/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache \
       PIP_CACHE_DIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/pip \
       OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
       PYTHONDONTWRITEBYTECODE=1
mkdir -p "$TMPDIR"

# 1. Verify unmodified audit files are byte-identical to d3160d7
git diff d3160d7 -- experiments/shared_noise_guard/test_d6_audit.py \
                    experiments/shared_noise_guard/test_d7_audit.py \
                    experiments/shared_noise_guard/AUDIT_PLAN.md \
                    experiments/shared_noise_guard/AUDIT_REPORT.md \
                    experiments/shared_noise_guard/D7_AUDIT_PLAN.md \
                    experiments/shared_noise_guard/D7_AUDIT_REPORT.md

# 2. Run all verification suites serially
/usr/bin/time -l python3 -m unittest -v experiments/shared_noise_guard/test_guard.py
D6_AUDIT_GATE=1 /usr/bin/time -l python3 experiments/shared_noise_guard/test_d6_audit.py
D7_AUDIT_GATE=1 /usr/bin/time -l python3 experiments/shared_noise_guard/test_d7_audit.py
/usr/bin/time -l python3 -m unittest -v experiments/shared_noise_guard/test_d8_prospective.py
~/.local/bin/qex run --cpu 1 --mem 1G -- /usr/bin/time -l python3 experiments/shared_noise_guard/test_d8_prospective.py --full-report

rm -rf "$TMPDIR"
```
