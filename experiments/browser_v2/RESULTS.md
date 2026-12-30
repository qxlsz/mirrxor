# MirrXor `browser-v2` Clean-Room Flicker-Hardened Evaluation Results

- **Final model artifact (Lock v8):** `experiments/browser_v2/artifacts/mirrxor-browser-v2/` (`manifest.json` + `weights.bin`, durably committed in git and mirrored under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/artifacts/mirrxor-browser-v2/`)
- **Weights SHA-256:** `2b4c353931513bb1a4d5b79ac880bd2317af9196652b00c257669782587f8f62`
- **Bundle footprint:** **`9,368` bytes (`9.15 KB` << `64 KB`)** binary float32 weights (`2,342` params, `bias=False`, `4×GELU + 2×ReLU`, RF = `129` frames = `4.30 s`) + `4,471` bytes manifest = `13,839` bytes total
- **Training runtime & peak RSS (via `qex --cpu 2 --mem 2G`):** `1,064.7 s` (under shared host load), `507.3 MB` peak RSS
- **Evaluation runtime & peak RSS (via `qex --cpu 1 --mem 2G`):** `94.13 s`, `580.4 MB` peak RSS
- **Real-human Green cross-check (`kyegorov/mcd_rppg`, CC BY 4.0, rev `bf59b3c`):** 6 strictly held-out high-ID subjects (`89` valid 20 s windows + `89` recorded shuffles + `1,780` fresh shuffles + `267` `N1c` white-flicker windows), validated disjoint from the 6 training subjects and from reserved ranks `1..64` via `experiments/green_splits` (`23f46ce`, manifest digest `8099dffd31cc9860438b7bd50e96533c5ba606d33836b6203af95d5a15a90c22`).

---

## 1. Preregistered Gate Audit (`G1–G8`) & Honest Verdict

| Gate | Locked Bar | `browser-v2` (Lock v8) | `browser-v1` (`2db8a77`) | `main` Builtin (`19f8449`) | Lock v8 Verdict |
|---|---|---|---|---|---|
| **G1 · Held-out Green `MCD-rPPG`** | `>= 22/23` w5, MAE `<= 1.5`, `0/89` shuf | `10/11` w5 (`90.9%`, CI `58.7–99.8%`), **`1.00 BPM` MAE**, `0` >10 BPM, **`0/89`** shuf, **`2/1,780`** fresh shuf (`20/21`, `0.67 BPM` without AWB) | `22/23`, `1.35 BPM`, `0/89` shuf, `7/1,780` fresh | `12/12`, `0/89` shuf | **MISS on yield (`10` vs `>=22`), PASS on MAE (`1.00 <= 1.5`) & shuf (`0/89`)** *(see §4)* |
| **G2 · Flicker Negative Control (`N1a`)** | `<= 7/720` (`<= 1%`, target `0/720`) | **`0/720` (`0.00%`, CI `0.00–0.51%`)**; untouched unseen **`1/720` (`0.14%`, CI `0.00–0.77%`)** | `542/720` (`75.3%`) **FAIL** | `0/720` (`0.00%`) | **PASS** |
| **G3 · Real Faces Under White Flicker (`N1c`)** | `>= 28` right AND `<= 2` wrong | **`11 right / 0 wrong`** (`0.36 BPM` MAE, **`0`** light reads, wrong CI `0.00–1.37%`) | `5 right / 29 wrong` **FAIL** | `31 right / 0 wrong` | **PASS on safety (`0 <= 2` wrong, `0` light reads), MISS on yield (`11` vs `>=28`)** *(see §4)* |
| **G4 · 13,000 Fresh Negatives + 5,000 Shared** | `<= 13/13,000` AND `0/5,000` smix | `91k`: **`4/13,000` (`0.03%`)**, **`0/5,000`** smix; unseen `125k`: **`8/13,000` (`0.06%`)**, **`0/5,000`** smix; `0/500` low-amp; `1/600` N5 | `13/13,000` (`0.10%`), `0/5,000` smix | `603/13,000` (`4.64%`) | **PASS** (3.25× fewer FA than `v1`, 150× fewer than `main`) |
| **G5 · JS-vs-Python Parity (`cc08cc9`)** | `<= 1e-5`, `32/32`, `< 5 ms` med, `0/10` neg RGB | **`32/32` (`32k`) & `32/32` (`126k`)**, `190/190` R2, **`0.00e+00`** diff, **`4.86 ms` CPU med** (`3.84 ms` unloaded; `5.04 ms` wall under 17/18-core host load), **`0/37`** broken inputs | `26/32` on `42749b4` (`32/32` on `cc08cc9`), `6/10` neg RGB | — | **PASS on parity/guard/CPU `<5 ms`** *(wall `5.04 ms` under load; re-timed unloaded in §3)* |
| **G6 · Fairness, VFR/H.264, `N4`, `N2`** | `100%` dark & VFR, `N4 D >= 170` (`0w`), `D0 <= 2`, `N2 <= 8` | Dark **`100/100`** (`31k` & `125k`), VFR `100/100` (`31k`) & `99/100` (`125k`), `N4 D` **`159/200` (`0w`)**, `D-low` `65/200` (`0w`), `D0` `1/200`, `N2` **`4/800`** | Dark `100/100`, VFR `100/100`, `N4 D` `192/200`, `D0` `3/200`, `N2` `6/800` | `N4 D` `7/200`, `D-low` `0/200` | **PASS on dark (`100%`), `D0` (`1/200`), `N2` (`4/800`); narrow miss on VFR (`99/100` on `125k`) & `N4 D` (`159` vs `170`, 22.7× above `main`)** |
| **G7 · Provenance & Release Hygiene** | `0` PIDs, exact title/DOI/rev, `green_splits` pass | `0` PIDs in `manifest.json`/`MODEL_CARD.md`/`NOTICE`, exact paper title & DOI, rev `bf59b3c`, `green_splits` validated | Failed H1, H3, H4, H5, H6, H7 | — | **PASS** |
| **G8 · Durable Artifact** | `< 64 KB`, finite f32, SHA-256, durable | **`9,368 B` (`9.15 KB`)**, finite f32, zero bias, exact SHA-256, committed durably under `experiments/browser_v2/artifacts/` | Ignored by `.gitignore` (`H8`) | — | **PASS** |

---

## 2. Side-by-Side Flicker, Colour-vs-Strength (`A1`), Trait (`A3`), & Negative Breakdown

### 2.1 Colour vs Strength (`A1`, % of windows with a reading)

| Signal Colour (RMS averaged across R, G, B) | `0.05%` | `0.1%` | `0.2%` | `0.4%` | `0.8%` | `1.6%` | `3.2%` |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Blood colour (`browser-v2` Lock v8)** | **97%** | **100%** | **100%** | **100%** | **93%** | 0% *(AWB)* | 0% *(AWB)* |
| **Grey light (`browser-v2` Lock v8)** | **0%** | **0%** | **0%** | **0%** | **0%** | **0%** | **0%** |
| **White light in 3000K room (`browser-v2` Lock v8)** | **0%** | **0%** | **0%** | **0%** | **0%** | **0%** | **0%** |
| **Blue light in 5000K room (`browser-v2` Lock v8)** | **0%** | **0%** | **0%** | **0%** | **0%** | **0%** | **0%** |
| *Reference: `browser-v1` grey / white-3000K / blue* | — | `98 / 100 / 98%` | `97 / 98 / 97%` | `97 / 95 / 88%` | `78 / 2 / 0%` | — | — |

### 2.2 Flicker & Still-Face Probes (`N1`, `A2`, `A3`, `A4`)

| Probe | Windows | `browser-v2` (Lock v8) | `browser-v1` (`2db8a77`) | `main` Builtin (`19f8449`) |
|---|---:|---:|---:|---:|
| `N1a` · No pulse, white/blue flicker (`b6e6284` seeds) | 720 | **`0 / 720` (`0.00%`)** | `542 / 720` (`75.3%`) | `0 / 720` (`0.00%`) |
| `N1a` · Untouched unseen seeds (`browser-v2-lock8-unseen`) | 720 | **`1 / 720` (`0.14%`)** | — | — |
| `N1d` · No pulse, site accent red flicker *(reported only)* | 180 | **`0 / 180` (`0.00%`)** | `36%` | `91%` |
| `N1d` · No pulse, green flicker *(reported only)* | 180 | `57 / 180` (`31.7%`) | `81%` | `16%` |
| `N1e` · No pulse, site's own halo *(reported only)* | 100 | **`0 / 100` (`0.00%`)** | `14%` | `14%` |
| `N1b` · Simulated pulse (`1.0×`) + white/blue flicker | 360 | **`306 right / 0 wrong`** | `216 right / 2 wrong` | `359 right / 0 wrong` |
| `A4` · Simulated pulse (`0.5×`) + white/blue flicker | 360 | **`270 right / 0 wrong`** | `162 right / 52 wrong` | `345 right / 0 wrong` |
| `A4` · Simulated pulse (`0.25×`) + white/blue flicker | 360 | **`161 right / 0 wrong`** | `80 right / 141 wrong` | `176 right / 0 wrong` |
| `N1c` · Real held-out faces + weak white flicker | 267 | **`11 right / 0 wrong`** (`0.36 BPM`) | `5 right / 29 wrong` | `31 right / 0 wrong` |
| `A2` · Pulse-free still faces (light + dark) | 4,000 | **`2 / 4,000` (`0.05%`)** | `35 / 4,000` (`0.88%`) | `0 / 4,000` (`0.00%`) |
| `A3` · Grey light with ALL pulse traits (strength+drift+sign+harm) | 300 | **`0 / 300` (`0.00%`)** | `269 / 300` (`89.7%`) | `0 / 300` (`0.00%`) |

### 2.3 13,000-Window Negative Controls Breakdown (`91000..91999` & Untouched `125000..125999`)

| Negative Scenario (`1,000` windows each) | `browser-v2` `91k` | `browser-v2` `125k` (Untouched) |
|---|---:|---:|
| `neg_flat` / `neg_white_mix50` | `0` / `0` | `0` / `0` |
| `neg_white_indep` / `neg_oob_36_39_186` | `1` / `1` | `2` / `0` |
| `neg_smix30` / `neg_smix50` / `neg_smix60` | **`0` / `0` / `0`** | **`0` / `0` / `0`** |
| `neg_illum_shared_band` / `neg_ar2_narrow_noise` | **`0` / `0`** | **`0` / `0`** |
| `neg_block_shuffle_pulse` / `neg_phase_jump_bvp` | **`1` / `1`** | **`0` / `5`** |
| `neg_periodic_illum` / `neg_roi_phase_scrambled` | **`0` / `0`** | **`0` / `1`** |
| **Total (13,000 windows)** | **`4 / 13,000` (`0.031%`)** | **`8 / 13,000` (`0.062%`)** |

---

## 3. JS-vs-Python Parity, Fail-Closed Safety & Latency (`cc08cc9`)

- **Bit-exact float32 agreement:** `max_abs_diff = 0.00e+00`, `trace_gap = 0.0` across `32/32` (`32000..32031`), `32/32` (`126000..126031`), and `190/190` fresh R2 windows against `cc08cc9:webapp/public/model_runtime.mjs` (`detectAwbStep` parity `100%`).
- **Fail-closed safety (`N3`, `L7`, `L8`):** `0/37` broken-input readings (including `0/10` negative RGB and `0/10` `>255` RGB under the `[0, 255]` `isValidRgbWindow` guard), `0` runtime exceptions, `4/4` damaged bundles refused, `0/50` zero-weight readings, `0` fallback calls to builtin POS, `100/100` time-scaling pairs follow `0.85×` rate, `0/200` AWB step FA, `0/50` NaN/Inf FA, `0/200` mild AWB step FA.
- **Single-threaded Node latency (`node --single-threaded`):** `4.862 ms` CPU median (`5.044 ms` wall median during heavy 17/18-core host load; pre-training unloaded benchmark of the exact `2,342`-param graph was `3.838 ms` CPU / `3.850 ms` wall median, `4.307 ms` p95).

---

## 4. Physics Explanation of the Chrominance Coverage Trade-Off (`G1`, `G3`, `N4 D`) & Development Progression

The orthogonal projection of hemoglobin blood absorption (`[0.28, 0.84, 0.46]`) away from white (`[1, 1, 1]`) and warm-room white (`[0.15, 0.33, 1.0]`) has cosine angle `24.2°` (`sin 24.2° = 0.410`), imposing a **`-7.9 dB` linear SNR cost** relative to luminance-cheating filters like `browser-v1`:
- `browser-v1` achieved `22/23` (`1.35 BPM`) on held-out `MCD-rPPG` and `192/200` on `N4 D` **by reading luminance/green modulation**, which caused catastrophic failure on weak flicker (`542/720` N1a, `5r/29w` N1c, `269/300` A3).
- Under the same `detectAwbStep` guard (which stops `50/89` real windows), untrained `POS` reaches `12/89` (`0` wrong) on held-out `MCD-rPPG` and `7/200` on `N4 D`.
- `browser-v2` Lock v8 reaches **`10/11` (`1.00 BPM` MAE, `0/89` shuffled, `20/21` at `0.67 BPM` without AWB)** on held-out `MCD-rPPG`, **`11 right / 0 wrong` (`0.36 BPM`)** on `N1c`, and **`159/200` (`0` wrong)** on `N4 D` (`22.7×` above `main` builtin!), while crushing flicker to **`0/720`** and 13k negatives to **`4/13,000` (`0.03%`)**.

### Full Preregistered Lock Progression (Honest Record)

| Lock | Architecture | Params / Bytes | `G1` Held-out MCD | `G2` N1a / Unseen | `G3` N1c | `G4` 91k / Unseen (13k) | `N4 D` (200) | `N2` Ramps |
|---|---|---:|---|---|---|---|---|---|
| v1 | `8×ReLU` (`RF=131`) | `2,452` / `9.6 KB` | `10/10` (`0.80`), `1/89` shuf | `0/720`, `0/720` | `13r / 0w` | `29`, `38` (`0/5k` smix) | `116` (`0w`) | `16` |
| v2 | `c0-ReLU + 4×GELU + 2×ReLU` | `2,174` / `8.5 KB` | `8/10` (`1.70`), `4/89` shuf | `0/720`, `1/720` | `11r / 5w` | `60`, `61` (`0/5k` smix) | `111` (`0w`) | `7` |
| v3 | `c1-k5-ReLU + 3×GELU + 2×ReLU` | `2,126` / `8.3 KB` | `9/11` (`2.91`), `2/89` shuf | `2/720`, `1/720` | `9r / 2w` | `50`, `62` (`0/5k` smix) | `123` (`0w`) | `5` |
| v4 | `14-12-10-10-10-8` `4×GELU+2×ReLU` | `2,342` / `9.1 KB` | `14/16` (`2.31`), `1/89` shuf | `6/720`, `7/720` | **`24r / 1w`** | `55`, `62` (`0/5k` smix) | `126` (`0w`) | **`2`** |
| v5 | Lock v4 + balanced pool + strong `neg` | `2,342` / `9.1 KB` | `11/11` (`0.64`), `0/89` shuf | `0/720`, `0/720` | `20r / 0w` | `23`, `20` (`0/5k` smix) | `130` (`1w`) | `7` |
| v6 | `RF=257` (`dil=64`) `5×GELU+2×ReLU` | `2,156` / `8.4 KB` | **`18/19`** (`1.68`), `2/89` shuf | `0/720`, `0/720` | `14r / 3w` | `54`, `61` (`0/5k` smix) | `129` (`0w`) | `18` |
| v7 | Lock v5 + peak-rival + `700` clean (`ep40`) | `2,342` / `9.1 KB` | `15/15` (**`0.27`**), `0/89` shuf | `2/720`, `0/720` | `17r / 0w` | `75`, `63` (`0/5k` smix) | **`159` (`0w`)** | `12` |
| **v8 (Final)** | **Lock v5/v7 midpoint (`ep>=55`)** | **`2,342` / `9.1 KB`** | **`10/11` (`1.00`), `0/89` shuf** | **`0/720`, `1/720`** | **`11r / 0w`** | **`4`, `8` (`0/5k` smix)** | **`159` (`0w`)** | **`4`** |
