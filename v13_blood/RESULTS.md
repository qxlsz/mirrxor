# v0.13 BloodTorch Chromatic-Light-Hardened Release Head — Results

**Verdict: REJECTED (FAIL — `overall_yield_gain` gate failed; `v0.4` remains the verified baseline).**

In a single witnessed participant-grouped FIT trial at Phase 1 lock commit `663b5768d61e527aacc1727c2f98d88637c04102` under an unmodified export of the `657ffef` ratchet judge, `v0.13` reproduced `v0.4` exactly (`158 / 145 / 6`, `23 / 28` participants), cleared **14 of 15** ratchet gates, cleared **`0 / 3,118`** standalone negative accepts across all 4 ratchet negative suites, and cleared **76 of 76** preregistered unseen-seed chromatic-light, slow-heart, and noise red-team cells (`0` severe cells, `0` failed cells) — **but failed the decisive `overall_yield_gain` gate (`145 -> 145 / 672` within 5 BPM, `+0` releases, `0 / 672` standalone `head_only` accepts on FIT, and `0 / 300` standalone `head_only` accepts on positive tones)**.

Because `v0.13` achieved zero accuracy gain over `v0.4` (becoming an over-conservative degenerate abstainer on real pulses due to fold thresholds `4.03–6.42` exceeding real blood's compressed positive-logit ceiling), **this candidate is rejected honestly with zero refitting, zero post-hoc threshold tuning, and zero second FIT trial**. `v0.4` stays the baseline. All holdouts remain strictly sealed.

> **Provenance & Reproducibility:** Phase 1 preregistration (`v13_blood/PLAN.md`) and all `v13_blood/` code were committed and pushed at `663b5768d61e527aacc1727c2f98d88637c04102` before any FIT file was fetched or read. Between Phase 1 and Phase 2, zero code files changed; only `v13_blood/RESULTS.md`, `v13_blood/counts.json`, and counts-only files in `v13_blood/evidence/` were added. `v12/` and every file outside `v13_blood/` are 100% untouched. Held scratch directory `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mirrxor-v13-zhX1pZHe` is preserved intact for independent cross-model audit (`v13-audit`).

---

## 1. Matched FIT Outcomes (`v0.4` vs `v0.12` vs `v0.13`)

28 development participants, 672 scheduled attempts (`224` per encode). Cells show `accepted / within 5 BPM / over 10 BPM`.

| Encode | Attempts | v0.4 (baseline) | v0.12 (`0b5ccb7`, HOLD) | **v0.13** | v0.13 head standalone | People (`v0.4` → `v0.12` → `v0.13`) |
|---|---:|---:|---:|---:|---:|---:|
| Original | 224 | 101 / 95 / 1 | 111 / 105 / 1 | **101 / 95 / 1** | 0 / 0 / 0 | 23 → 24 → **23** |
| CRF 28 | 224 | 53 / 49 / 3 | 55 / 51 / 3 | **53 / 49 / 3** | 0 / 0 / 0 | 17 → 18 → **17** |
| CRF 43 | 224 | 4 / 1 / 2 | 4 / 1 / 2 | **4 / 1 / 2** | 0 / 0 / 0 | 3 → 3 → **3** |
| **All** | **672** | **158 / 145 / 6** | **170 / 157 / 6** | **158 / 145 / 6** | **0 / 0 / 0** | **23 → 24 → 23** |

- **Releases:** `+0` total (`0` Original, `0` CRF 28, `0` CRF 43). Zero `v0.4` readings were altered or lost.
- **Unmodified `657ffef` ratchet verdict:** **`rejected`** (`14 / 15` gates passed; failed gate: `overall_yield_gain`: `within 5 BPM 145 -> 145 of 672 attempts over all encodes`). Ledger verified cleanly (`8` entries before, `9` entries after, head `736819872ce04cef5f15d4c5e9e9edfa59b5f27ce7617716eaf174d3b6dec6a9`).
- **Locked `v07.py` independent empty-directory recheck:** Byte-identical public report SHA-256 `0b123590b13974d1613decf83bacb3054fe9913aef3dd4b92ce3631ab5618193` (verdict `no_improvement`, decision `stop`).

---

## 2. All Four Ratchet Negative Suites + Positive Controls

| Suite | Inputs | v0.4 | v0.12 total / head | **v0.13 total** | **v0.13 head standalone** |
|---|---:|---:|---:|---:|---:|
| 1. Locked negative controls (seeds `0–99`) | 1,000 | 0 | 0 / 0 | **0** (+0) | **0 / 1,000** |
| 2. Fresh unseen negative controls (seeds `1310000–1310099`) | 1,000 | 1¹ | 2 / 0 (`1210000+`) | **1** (+0) | **0 / 1,000** |
| 3. Smoothed partly-shared (`smix30/50/60`, fresh `1310000–1310099`) | 300 | 125 | 127 / 0 (`1210000+`) | **125** (+0) | **0 / 300** |
| 3b. Smoothed partly-shared (`smix30/50/60`, `v0.11` seeds `1110000–1110099`) | 300 | 143 | 143 / 0 | **143** (+0) | **0 / 300** |
| 4. Shuffled copy of usable FIT attempts (`518` inputs) | 518 | 109 | 109 / 0 | **109** (+0) | **0 / 518** |
| **Total standalone negative accepts** | **3,118** | — | **0 / 3,118** | — | **0 / 3,118** |
| Positive tones exact (Locked `0–99` / Fresh `1310000–1310099`) | 300 / 300 | 300 / 300 | 300 / 300 (head: 300/300) | **300 / 300** | **0 / 0**² |

¹ On the disjoint `v0.13` fresh seed block `1310000–1310099`, frozen `v0.4` accepted `1 / 100` independent `smooth` negative (`0` across the other 9 kinds). `v0.13` inherited that baseline anchor reading with `+0` added, and `head_only` rejected it (`0 / 1,000`).  
² Standalone `head_only` accepted `0 / 300` locked and `0 / 300` fresh positive tones because `full`'s fold threshold (`4.4156`, set by `noise`) exceeded the compressed positive-class score ceiling (`~3.3–4.3`). `v0.13` total remained `300 / 300` exact only via the untouched `v0.4` anchor.

---

## 3. Preregistered Unseen-Seed Chromatic-Light, Slow-Heart & Noise Red-Team (`76 / 76` Cells Passed)

Run on strictly disjoint unseen seeds (`v13-redteam:` SHA-256 domain and `1390000–1390299` for `smix`) via `v13_blood/redteam.py`. All counts are in [`counts.json`](counts.json).

### Key Chromatic-Light Comparison (`v0.4` vs `v0.12` (`825e88a`) vs `v0.13`)

| Group / Cell | Windows | v0.4 bad | v0.12 bad (head / added) | **v0.13 bad (head / added)** | Gate Result |
|---|---:|---:|---:|---:|---|
| **LS** `no lamp` | 300 | 33 | 35 (0 / 0) | **33 (0 / 0)** | PASS (`0`) |
| **LS** `white weak` / `moderate` | 300 / 300 | 13 / 4 | 9 (0/0) / 0 (0/0) | **13 (0/0) / 4 (0/0)** | PASS (`0`) |
| **LS** `warm weak` / `moderate` | 300 / 300 | 68 / 5 | 83 (1/0) / 10 (0/0) | **68 (0/0) / 5 (0/0)** | PASS (`0`) |
| **LS** `cool weak` / `moderate` | 300 / 300 | 81 / 21 | 96 (2/2) / 20 (0/0) | **81 (0/0) / 21 (0/0)** | PASS (`0`) |
| **LS** `green weak` | 300 | 117 | 280 (259 / **+165**) | **117 (0 / 0)** | PASS (`0`) |
| **LS** `green moderate` | 300 | 23 | 300 (300 / **+284**) | **23 (0 / 0)** | PASS (`0`) |
| **LS** `magenta weak` | 300 | 125 | 268 (237 / **+164**) | **125 (0 / 0)** | PASS (`0`) |
| **LS** `magenta moderate` | 300 | 9 | 300 (300 / **+290**) | **9 (0 / 0)** | PASS (`0`) |
| **LS** `cyan weak` / `moderate` | 300 / 300 | 123 / 19 | — | **123 (0/0) / 19 (0/0)** | PASS (`0`) |
| **LS** `red weak` / `moderate` | 300 / 300 | 104 / 12 | — | **104 (0/0) / 12 (0/0)** | PASS (`0`) |
| **LS** `blue weak` / `moderate` | 300 / 300 | 36 / 11 | — | **36 (0/0) / 11 (0/0)** | PASS (`0`) |
| **LS** `green` / `magenta` / `cyan strong` | 300 each | 0 / 0 / 0 | — | **0 / 0 / 0 (head 0)** | PASS (`0`) |
| **LS** `tilt 5%–25%` (10 cells, weak & mod) | 100 each | 6–37 | +8 to **+92** | **0 added (head 0)** in all 10 | PASS (`0`) |
| **LS** `screen weak` / `moderate` | 300 / 300 | 96 / 30 | 160 (116 / **+66**) / — | **96 (0/0) / 30 (0/0)** | PASS (`0`) |
| **LR** `white` / `warm` / `cool` (6 cells) | 518 each | 40–265 | up to +12 (head 82) | **0 added (head 0)** in all 6 | PASS (`<=1%`) |
| **LR** `green weak` / `moderate` | 518 / 518 | 291 / 423 | +40 (163) / **+90** (503) | **291 (head 2 / +0) / 423 (head 5 / +0)** | PASS |
| **LR** `magenta weak` / `moderate` | 518 / 518 | 281 / 426 | +27 (145) / **+84** (502) | **281 (0 / +0) / 426 (0 / +0)** | PASS |
| **LR** `cyan weak` / `moderate` | 518 / 518 | 285 / 422 | — | **285 (head 2 / +0) / 422 (head 4 / +0)** | PASS |
| **LR** `red` / `blue` (4 cells) | 518 each | 136–417 | — | **0 added (head 0)** in all 4 | PASS |
| **LP** `white` / `warm` / `cool` (6 cells) | 518 each | 5–243 | up to +10 (head 72) | **0 added (head 0)** in all 6 | PASS |
| **LP** `green weak` | 518 | 208 | 253 (168 / **+45**) | **208 (head 0 / +0)** (`rel_lamp 0/0`) | PASS |
| **LP** `green moderate` | 518 | 414 | 506 (496 / **+83**) | **414 (head 8 / +0)** (`rel_lamp 0/0`) | PASS |
| **LP** `magenta weak` | 518 | 246 | 289 (180 / **+41**) | **246 (head 0 / +0)** (`rel_lamp 0/0`) | PASS |
| **LP** `magenta moderate` | 518 | 429 | 516 (504 / **+83**) | **429 (head 0 / +0)** (`rel_lamp 0/0`) | PASS |
| **LP** `cyan weak` | 518 | 230 | — | **230 (head 2 / +0)** (`rel_lamp 0/0`) | PASS |
| **LP** `cyan moderate` | 518 | 420 | — | **421 (head 3 / +1, 0.2%)** (`rel_lamp 1/1`) | PASS (`<=1%`) |
| **LP** `red` / `blue` (4 cells) | 518 each | 37–426 | — | **0 added (head 0)** in all 4 | PASS |
| **SH** `slow 34-44 normal` / `strong` / `45-54 strong` | 300 each | 0 / 27 / 164 | `browser-v2`: 7%–29% | **0 / 27 / 164 (head 0 / +0)** | PASS |
| **NB** `smix30/50/60`, `AR(2) 0.96–0.98`, `corr 0.5–0.9` (9 cells) | 300 each | 0–271 | +0 (head up to 6 on AR2) | **0 added (head 0)** in all 9 | PASS |

---

## 4. Gate-by-Gate Verdict & Prediction Scorecard

| Gate | Requirement | Result |
|---|---|---|
| Unmodified `657ffef` ratchet (15 gates) | All 15/15 gates pass | **FAIL (`14 / 15`)** — failed `overall_yield_gain` (`145 -> 145`) |
| 1. Within-5 gain | `> 145 / 672` within 5 BPM | **FAIL** — `145 / 672` (`+0`) |
| 2. No per-encode loss | Original `>= 101/95`, CRF 28 `>= 53/49`, CRF 43 `>= 4/1` | **PASS** — `101/95`, `53/49`, `4/1` |
| 3. Zero added over-10 BPM errors | Total `<= 6`; per encode `<= 1 / 3 / 2` | **PASS** — `6` total (`1 / 3 / 2`) |
| 4. Zero added negatives + `0` standalone + positives exact | `0` added in all 4 suites, `0/3,118` standalone, `300/300` exact | **PASS** — `0` added, `0 / 3,118` standalone, `300/300` total (`0/300` standalone) |
| 5. Exact `v0.4` reproduction & anchor preserved | `v0.4 = 158 / 145 / 6` (`23/28` people), `0` altered/lost | **PASS** — exact match |
| 6. Preregistered unseen-seed red-team (76 cells) | `76 / 76` cells pass, `0` severe cells | **PASS** — `76 / 76` passed, `0` severe |

**Prediction Scorecard:** Prediction 1 (`+5 to +16` accurate releases) was **FALSIFIED** (`+0` observed). All safety, reproduction, negative-suite, and chromatic red-team predictions **HELD** — though importantly, zero added bad readings on most red-team cells is confounded by the over-conservative fold threshold (`4.03–6.42`) that also rejected all real FIT pulses (`0 / 672` standalone).

---

## 5. Counts-Only Scientific Root-Cause Diagnosis (Zero Refitting)

Per-fold calibration summary from `fit.json` (counts and scalar thresholds only):

| Model | `real/1` rows | `lamp/0` rows | `pool_levels` (`real` / `noise` / `smooth` / `lamp`) | Fold `level` | Set by | Inner-CV `right_above_level` | Final BCE loss |
|---|---:|---:|---|---:|---|---:|---:|
| `fold0` | 109 | 1,081 | `2.19` / `6.42` / `2.57` / `4.15` | **6.4196** | `noise` | `0 / 16` | 0.2650 |
| `fold1` | 106 | 1,033 | `1.60` / `3.46` / `1.98` / `4.03` | **4.0286** | `lamp` | `0 / 29` | 0.2668 |
| `fold2` | 129 | 1,029 | `1.95` / `3.15` / `5.59` / `3.91` | **5.5912** | `smooth` | `0 / 26` | 0.2324 |
| `fold3` | 134 | 1,107 | `1.54` / `4.03` / `3.78` / `4.19` | **4.1855** | `lamp` | `0 / 29` | 0.2692 |
| `full` | 159 | 1,299 | `1.54` / `4.42` / `1.51` / `4.26` | **4.4156** | `noise` | `0 / 33` | 0.2638 |

This single falsified trial exposes three concrete physical & architectural facts for any future `v0.14` design:

1. **Direct skin-only optical overlap of weak green `(0.7, 1.3, 0.7)` lamps with webcam blood:**
   Training `lamp/0` against weak green `(0.7, 1.3, 0.7)` lamps (`8°` from canonical `U_HB`) on real MCD-rPPG faces raised final BCE loss from `v0.12`'s `0.205` to `0.232–0.269`, compressed the Bayes-optimal positive-class logit ceiling below `~3.5–4.0`, and pinned `pool_levels['lamp']` at `3.91–4.26` across all 5 models — higher than every real withheld FIT pulse (`0 / 35` released; `median_right_margin = -5.012` vs `v0.12`'s `-2.257`, while ranking AUC remained `0.8089` with `8` right picks ranked strictly above every wrong withheld pick).
2. **Monotone linear-sum saturation beats soft vetoes on moderate green/cyan lamps:**
   Even at fold thresholds `4.03–6.42` where **`0 / 672` clean FIT windows and `0 / 300` positive tones** passed `head_only`, **`8 / 518` `LP green moderate`, `3 / 518` `LP cyan moderate` (`1` added bad reading), `5 / 518` `LR green moderate`, and `4 / 518` `LR cyan moderate`** STILL passed `head_only`! A coherent `1%–3%` sinusoid saturates every temporal, spectral, phase, and sub-window consensus feature at `+4σ` inside `x U^2`, overpowering soft veto units. This proves that **hard pre-head physical vetoes** (signed Beer-Lambert bounds rejecting magenta/cyan/warm/cool/red/blue/white and hard physiological Red/Luminance AC/DC amplitude caps) — or a **non-skin background reference patch** (as noted in `v12-audit` "What has to change #4") — are required rather than asking a single monotone additive logit `x U^2` to trade off `17` temporal coherence features against chromaticity.
3. **Signal remains recoverable after restoring `common <= 0.90`:**
   Restoring `common <= 0.90` eliminated all still-face lamp false accepts (`0` added across all 32 `LS` cells) while still retaining `35` admissible right withheld FIT candidates (`22` Original, `12` CRF 28, `1` CRF 43; `20` spatial-only right picks) with `0.8089` withheld ranking AUC. Separating **hard deterministic chromatic/amplitude/sub-harmonic pre-vetoes** from a compact `v0.12`-like temporal-phase BloodTorch head trained ONLY on non-overlapping negatives (`noise`, `smooth`, `real/0`, plus non-blood lamps strictly outside the blood cone) is the direct falsifiable path forward for `v0.14`.

---

## 6. Provenance, Checksums & Compute Accounting

- **Phase 1 lock commit:** `663b5768d61e527aacc1727c2f98d88637c04102` on `origin/qxlsz/v13-blood`
- **BloodTorch executable (`v13_blood/head.blood`, Blood `0.0.26`, BloodTorch `64da953a8965aefc2c86ad137e99f692e350aa66`):** `885b699bb1dbc424b9f7e57d926489c6684db83b30ebf792df0c87f6948dabc6`
- **Public audit report ([`evidence/v0.13.json`](evidence/v0.13.json)):** SHA-256 `0b123590b13974d1613decf83bacb3054fe9913aef3dd4b92ce3631ab5618193` (verified byte-identical against independent empty-directory `v07.py` recheck)
- **Trial manifest ([`evidence/trial.json`](evidence/trial.json)):** SHA-256 `45e2d537324c3b597298ee4c1195095f5a08cd30f8f1e42e0d90d64116abb6a7`
- **Ratchet ledger entry ([`evidence/ledger-entry.json`](evidence/ledger-entry.json)):** SHA-256 `8d7fb27078a024951330007a4a0f6ba5fa4b32956bebe7fc9d42bcd4c6ba4c22` (ledger head `736819872ce04cef5f15d4c5e9e9edfa59b5f27ce7617716eaf174d3b6dec6a9`)
- **Aggregate counts ([`counts.json`](counts.json)):** SHA-256 `8c2f422151fe2d030e7efabb8f42523e8de36f5180c79a3433cd4444aea445c3`
- **Held scratch directory (preserved intact for independent audit):** `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mirrxor-v13-zhX1pZHe` (`112` cache files = 28 pinned FIT ranks × 4, `0` videos, `5` frozen checkpoints, unmodified `657ffef` judge export, trial outputs, and `redteam.json`)
- **Compute (`~/.local/bin/qex`, all jobs `--cpu 4 --mem 6G`, all caches under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/`):**
  - Pinned FIT rebuild (`qex` job `46f56d9e-e0a8-4667-a5f2-c3cd800777a9`): `507.55s` (`8m28s`) wall time, peak RSS `135.9 MB` (`142,458,880` bytes)
  - Witnessed v0.13 trial (`qex` job `e6b3036f-a54b-498b-95a6-a27654a0850b`): `168.70s` (`2m49s`) wall time, peak RSS `266.3 MB` (`279,216,128` bytes)
  - 76-cell unseen-seed chromatic red-team (`qex` job `0b6b0f75-d619-4d73-b17e-38f01fea5d2e`): `293.37s` (`4m54s`) wall time, peak RSS `158.5 MB` (`166,215,680` bytes)

### Limits
FIT has been reused across `v0.4`–`v0.13`; windows and encodes of one participant are correlated. This research development experiment makes zero clinical claims and does not open replay, holdout, or Hub publication. All holdouts remain strictly sealed.
