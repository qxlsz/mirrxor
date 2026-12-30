# v0.15 Decoupled BloodTorch Face Release Head + Unified Coprime Non-Skin Wall Veto — Preregistered Plan

> **Phase 1 Preregistration Lock:** Committed and pushed to `origin/qxlsz/v15-blood` **before** downloading, rebuilding, reading, or scoring any FIT participant video or patch file. Zero FIT files were accessed during design, implementation, or offline synthetic testing (`v15_blood/test_v15.py`). Every file outside `v15_blood/` (including `v12/` and `v14_blood/`) remains 100% untouched.

---

## 1. Background & Synthesis of Observed Failure Modes (`v0.12` -> `v0.13` -> `v0.14`)

- **Verified Incumbent (`v0.4` under unmodified judge `657ffef`):** On the 672-attempt (28-subject, 3-encode) participant-grouped local FIT development set: `158` accepted readings, **`145 / 672`** within 5 BPM, `6` over-10 BPM errors, `23 / 28` participants covered (`Original: 101 / 95 / 1`, `CRF 28: 53 / 49 / 3`, `CRF 43: 4 / 1 / 2`).
- **`v0.12` (`origin/qxlsz/v12-blood`, `0b5ccb7`; audited at `v12-audit`, `825e88a`):** Cleared 15/15 ratchet gates (`145 -> 157 / 672` within 5 BPM, `+12` accurate releases, `23 -> 24` participants, `0` added over-10, `0 / 3,118` standalone negatives), but was **HELD** because moderate green/magenta flickering light fooled the face-only head (`300 / 300` still faces vs `16` for `v0.4`; `252 / 257` real-face releases matched the lamp).
- **`v0.13` (`origin/qxlsz/v13-blood`, `522c71d`; audited at `v13-audit`, `39c55f5`):** Falsified face-only color separation (`0` releases; real FIT capillary blood is bluer than assumed, lying near cyan, and `patch-*.npz` held only 15 face ROIs and no background).
- **`v0.14` (`origin/qxlsz/v14-blood`, `b276673`; audited at `v14-audit`, `a716b6e`):** Proved deterministic stationary non-skin outer-margin background extraction works cleanly across all 28 pinned FIT ranks (`518 / 518` usable windows extracted, median `bg_valid_frac = 0.9477`; independent audit re-extracted all 84 encodes and confirmed `0%` blood, `0%` missed skin, `0 / 171` windows with `>= 1%` person pixels, though unsteady in `23%` of windows — `121 / 518`, including `181` windows with 100 Hz mains flicker aliasing to 10 Hz at 30 fps) with exact `0.0` D7 blind-wall opening. However, `v0.14` failed `overall_yield_gain` and `NS_non_silent` (`0` releases) because including `lamp_room` twins over noisy real walls inside joint fold threshold calibration drove fold thresholds to `11.58–21.21`.
- **Crucial Diagnosis from `v14-audit` (`a716b6e:v14_audit/AUDIT_REPORT.md`):**
  1. Gating **only** new releases with a background veto leaves `v0.4` itself completely unprotected under colored flickering lamps (`~82%` of real FIT recordings wrong under moderate green, magenta, or cyan light: `422–431 / 518`).
  2. Applying **ONE unified physics-grounded non-skin wall veto to EVERY reading** (`v0.4`'s own readings AND BloodTorch releases) PLUS keeping `v0.4`'s upper spatial correlation limit (`common <= 0.90`) on releases AND decoupling Stage 1 face-head training/calibration from lamp twins is permitted by the unmodified `657ffef` ratchet's per-encode gates (`encode_within5_loss = 0`, `encode_accepted_loss = 0`) and simultaneously crushes moderate colored-lamp wrong readings from `~82%` down to `~5%` (6% wall share) and `~2%` (12% wall share) while preserving strict net within-5 BPM yield gain over `v0.4`.
  3. Furthermore, offline signal-processing analysis prior to lock exposed a subtle **24-BPM segment-grid aliasing defect** in single-scale 8-segment (`2.5 s`) coherence: an unrelated periodic background motion (fan/pet/clock) at $f_{\text{heart}} \pm 24\text{ BPM}$ (`±0.4 Hz`) falls inside the 2.5 s Hann mainlobe with an exact integer cycle advance per 2.5 s segment, causing `5.5%` (`11 / 200`) false vetoes under `passerby_bg`. Requiring **coprime dual-scale coherence** ($M = 8$ at `2.5 s` AND $M = 5$ at `4.0 s`, where $\gcd(8, 5) = 1 \implies \operatorname{lcm}(24, 15) = 120\text{ BPM}$) eliminates the 24-BPM alias (`5.5% -> 0.5%` false vetoes on synthetic passerby) with **zero loss of lamp recall** (`100.0%` identical across 1,800 moderate and weak lamp trials).

---

## 2. Scientific Hypothesis

Decoupling:
- **Stage 1 (Face-Only Candidate Generation):** Exact frozen `v0.4` baseline + a participant-grouped BloodTorch face release head (`D = 24, H = 12`, trained and threshold-calibrated with 100% strictly nested inner-CV strictly on identifiable face-only negatives — `real`, `noise`, `smooth`, **zero** background features and **zero** lamp twins in face training or calibration — while retaining `v0.4`'s upper spatial correlation cap `common <= 0.90`), FROM
- **Stage 2 (Unified Physics-Grounded Coprime Non-Skin Wall Veto — ZERO FIT parameters):** Applying ONE identical narrowband coprime face-vs-background coherence veto (`C8 >= LIMIT8` AND `C5 >= LIMIT5`) to **EVERY** candidate output (BOTH `v0.4` readings AND BloodTorch releases, strictly tightening — never relaxing any face-only guard when the background patch is absent, blind, dark, clipped, or low-validity),

will simultaneously:
1. Pass **ALL 15 / 15 unmodified `657ffef` ratchet gates** (strict overall within-5 BPM gain `> 145 / 672`, zero net per-encode loss on Original, CRF 28, and CRF 43 in both coverage and accurate within-5 yield, zero increase in over-10 errors `<= 6`, zero added negative accepts across all 4 ratchet suites, and `0 / 3,118` standalone negative accepts); AND
2. Pass **ALL mandatory non-silent red-team stress gates** locked from `v14-audit`:
   - Actively non-silent (`>= +4` net within-5 BPM gain, `>= 5` active BloodTorch FIT releases surviving Stage 2, `>= 285 / 300` standalone tones, `>= 240 / 300` realistic clean blood pulses);
   - Crushing **TOTAL** bad readings (full `v0.15` pipeline, `v0.4` included!) under moderate `white, green, magenta, cyan, red, blue, pure_green` flickering lamps to `<= 8.0%` at `6%` wall share and `<= 5.0%` at `12%, 25%, 50%` wall shares on real FIT faces (vs `~82%` for `v0.4`) and `<= 4.0%` (6%) / `<= 1.0%` (12%–50%) on still faces;
   - Achieving major total bad-reading reduction under weak (`0.1%–1.0%`) lamps;
   - Retaining `>= 95%` clean FIT within-5 yield under moving/passerby backgrounds and `>= 93%` on synthetic realistic pulses under both passerby and 10 Hz mains-flicker + drift + step unsteady walls;
   - Guaranteeing exact `0.0` D7 blind-wall opening (`black == None` bit-for-bit, `0` opened-by-patch accepts) and `0` added unseen-seed noise/shuffled-FIT accepts.

---

## 3. Exact Locked Architecture

### A. Deterministic Non-Skin Background Patch Extraction (`v15_blood/bg_extract.py`)
Identical verified stationary-tile geometry from `v14_blood/bg_extract.py` (audited clean at `a716b6e`):
- Preserves the exact 15 face ROIs and flags in `patch-{rank}-{codec}.npz` bit-for-bit identically to `v07/prepare_fit.py` / `v0.4` / `657ffef`.
- Fixed `6 × 12 = 72` spatial tile grid excluding 2% outer border, stride 2, non-clipped (`12 < R, G, B < 248`) and non-skin (`~((77 <= Cb <= 127) & (140 <= Cr <= 173) & (R - G > 15) & (R > B))`) pixel mask.
- Window-stationary tile selection strictly outside the 20 s union face box expanded by `±0.60 a` horizontally and `[-0.50 b, +1.10 b]` vertically (window-mean tile valid fraction `>= 0.25`; top-row fallback if no left/right tiles; per-frame minimum `64` stride-2 valid pixels).
- On resampling to `pulse.GRID` (`600` frames at `30 Hz`): require frame coverage `>= 0.85`, max gap `<= 0.55 s`, and effective valid fraction `bg_valid = mean(bg_valid_frac) * coverage >= 0.10` (`BG_MIN_VALID_FRAC`); otherwise `bg_rgb = None`.

### B. Stage 1: Candidate Generation — `v0.4` + Decoupled BloodTorch Face Release Head (`v15_blood/features.py`, `head.blood`, `adapter.py`)
1. **Unmodified `v0.4` Comparator & Candidate (`b04`):** Exact frozen `v04.diagnostics` + `v04.decide` on the unchanged 3-ROI face trace and fold ranker.
2. **Face-Only Feature Vector (`D = 24`, ZERO background features):** Exact 24 label-free cardiac hemoglobin physics, cross-ROI PLV, phase-continuity, spectral-sharpness, harmonic, and 4-of-5 sub-window consensus features (`NAMES` 0..23).
3. **Face-Only Admissibility (`features.admissible`):** Frozen `v0.4` validity limits (`amp >= 0.0001`, `floor >= still`, `lag >= 0.3`, in-band dominance, `55 <= rate <= 165`, edge mass `>= 0.35` if `rate < 63`), **PLUS `v0.4`'s upper spatial correlation cap `common <= 0.90`** (closing the uniform still-face illumination hole while still admitting physiological pulses that missed `common < 0.45` or consensus/peak/coherence gates), **PLUS 4-of-5 sub-window agreement (`agree >= 4`)**.
4. **BloodTorch Monotone Veto-Unit Head (`v15_blood/head.blood`):**
   - `D = 24, H = 12, N = 4096, STEPS = 400` (**337 finite float32 parameters**):
     $$\text{score}(x) = \min(x W^2 + b, 0) V^2 + x U^2 + c$$
   - Compiled with Blood `0.0.26` against pinned BloodTorch `64da953a8965aefc2c86ad137e99f692e350aa66` (`AdamW`, 400 steps, linear warmup 20 steps to `0.02 -> 0.002`, weight decay `0.01`, grad clip `1.0`, `beta2 = 0.99`, z-score inputs clipped to `[-4, 4]`, `seed = 1515`).
   - **Pinned compiled binary SHA-256 (`v15`):** `1b64ddb35ad54defdb6ccc7739445e9ad26fcdbf72013919af706721c029416a`.
5. **100% Strictly Nested Inner-CV Face-Only Calibration (ZERO lamp twins, ZERO bg patches):**
   - Outer folds split strictly by `rank % 4`. All 24 attempts of a held-out participant stay completely outside ranker, scaler, twins, BloodTorch head, and calibration.
   - Inner-CV calibration for group `c in G = {0..3} \ O`: ALL rows (`G \ {c}`, `{c}`, and `SMOOTH`) are scored with ranker `weights[O U {c}]` (never saw `O` AND never saw `c`), verified by bit-for-bit swap invariance in `test_v15.py`.
   - `MIX` (`N = 4096`, 50/50 balanced): `real/1 (1024)`, `pulse/1 (1024)` vs `real/0 (768)`, `noise/0 (640)`, `smooth/0 (640)`.
   - Fold threshold `level = max(tail_level(pool))` over identifiable face-only negative pools `real` (`share=1/3, budget=0.05`), `noise` (`1/9, 0.03`), and `smooth` (`0.6, 0.02`) using the exact softplus-mapped local upper-tail POT formula (`tail_level`).

### C. Stage 2: Unified Physics-Grounded Coprime Non-Skin Background Wall Veto (`v15_blood/features.py`)
Applied **identically** to EVERY candidate reading emitted by Stage 1:
- If `b04 is not None`: apply `wall_veto(analysis, b04)`. If vetoed, output **`None`** (do **NOT** fall back to the BloodTorch head!).
- Else if `head_face_only is not None`: apply `wall_veto(analysis, head_face_only)`. If vetoed, output **`None`**.
- **Exact First-Principles Formula (ZERO parameters from FIT):**
  1. If `bg_rgb is None`, `bg_valid < 0.10`, or normalized AC/DC `norm_b.std() < 1e-6`, return `(vetoed=False, c8=0.0, c5=0.0)`.
  2. Apply the exact same 5-sample smoothing and 45-sample (1.5 s) local AC/DC normalization to `bg_rgb` (`norm_b`) and face mean (`norm_fm`), removing slow brightness drift (`> 5%`) and making coherence invariant to wall albedo.
  3. Compute fine candidate frequency `f_hz = _fine_freq_hz(pooled, rate)` and face-only channel energy weights `w_c = E_{f,c} / sum_j E_{f,j}` over `[rate-2 .. rate+2]`.
  4. On two **coprime** zero-overlap Hann segmentations ($M = 8 \times 2.5\text{ s}$ and $M = 5 \times 4.0\text{ s}$, $\gcd(8, 5) = 1$), compute phase-lag-invariant multi-channel RGB complex coherence:
     $$C_M = \max\left(\frac{\left|\sum_{m,c} Z_{f,m,c} Z_{b,m,c}^*\right|}{\sqrt{\sum_{m,c}|Z_{f,m,c}|^2 \sum_{m,c}|Z_{b,m,c}|^2}}, \; \sum_{c=1}^3 w_c \frac{\left|\sum_m Z_{f,m,c} Z_{b,m,c}^*\right|}{\sqrt{\sum_m|Z_{f,m,c}|^2 \sum_m|Z_{b,m,c}|^2}}\right)$$
  5. Under the null hypothesis of an independent circular complex Gaussian background, $C_M^2 \sim \operatorname{Beta}(1, M - 1)$ with exact survival function $P(C_M \ge \tau) = (1 - \tau^2)^{M - 1}$:
     - `LIMIT8` ($\alpha_8 = 0.01, M = 8$): $\sqrt{1 - 0.01^{1/7}} = 0.6942999\dots$
     - `LIMIT5` ($\alpha_5 = 0.10, M = 5$): $\sqrt{1 - 0.10^{1/4}} = 0.6615578\dots$
  6. **Unified Decision Rule:** `vetoed = (C8 >= LIMIT8) and (C5 >= LIMIT5)`.
- **Unsteady-Background Handling (`23%` FIT regime):**
  - Slow brightness drift (`> 5%`): removed by 1.5 s AC/DC normalization + per-segment mean subtraction.
  - 100 Hz mains flicker aliasing to 10 Hz at 30 fps (`181 / 518` FIT windows): strictly orthogonal to narrowband cardiac demodulation (`0.92–2.75 Hz`; Hann sidelobes `> 70 dB` down at 10 Hz).
  - Unrelated periodic background motion (`±24 BPM` fans/clocks/passersby) & transient bursts: eliminated by coprime confirmation (`C8` alias spacing `24 BPM`, `C5` alias spacing `15 BPM`, common alias `120 BPM` outside both mainlobes).
- **Zero-D7-Hole Theorem (by mathematical construction):** Stage 2 can ONLY withhold a candidate reading and NEVER emit one; when `bg` is absent, black, clipped, or `bg_valid < 0.10`, `wall_veto` returns `False` identically, so Stage 1 face-only guards are never relaxed (`0` opened-by-patch accepts; bit-for-bit score equality between black/clipped bg and `bg = None`).

---

## 4. Disjoint Seed Domains & Single-Trial Protocol

- Locked judge controls: `0..99`; Fresh eval: `1510000..1510099`; `v0.11` cross-check `hard_v11`: `1110000..1110099`; Training `SMOOTH`: `1500000..1500999`; Red-team domain: SHA-256 keyed `'v15-redteam:...'` + `NB` `smix` `1550000..1552299`. Strictly disjoint from all prior cycles (`v0.11–v0.14`) and between training and evaluation.
- **Single-Trial Protocol:** Exactly ONE witnessed 28-subject FIT trial under an unmodified export of the `657ffef` judge via `v15_blood/run.sh`, executed through `~/.local/bin/qex`. Zero refitting, zero post-hoc threshold tuning, zero second FIT trial. Holdouts stay strictly sealed.

---

## 5. Locked PASS / FAIL Gates

### A. Unmodified `657ffef` Ratchet & Core Gates (ALL MUST PASS)
1. **Exact `v0.4` Baseline Reproduction:** `v0.4 = 158 / 145 / 6` (`23 / 28` people; Original `101/95/1`, CRF 28 `53/49/3`, CRF 43 `4/1/2`); `0` `v0.4` readings have their BPM rate altered (Stage 2 may only keep or withhold individual wall-coherent `v0.4` windows).
2. **All 15 / 15 Unmodified `657ffef` Ratchet Gates Pass:** Strict overall within-5 BPM gain (`> 145 / 672`), **zero net per-encode loss** on Original, CRF 28, and CRF 43 in both accepted coverage and within-5 BPM yield, `<= 6` over-10 BPM errors (`<= 1 / 3 / 2` per encode), `0` matched over-10 regressions, and `300 / 300` exact positive tones.
3. **Zero Added & Zero Standalone Negative Accepts across all 4 Ratchet Suites:** `0` added over `v0.4` and `0 / 3,118` standalone `head_only` (and `head_face_only`) accepts across Locked (`1,000`), Fresh (`1,000`), Hard `smix` (`300`, plus `v0.11` `300`), and Shuffled FIT (`518`), with `>= 285 / 300` standalone `head_only` positive tones exact on both Locked and Fresh.

### B. Preregistered NON-SILENT Red-Team Stress Gates (`v15_blood/redteam.py`, ALL MUST PASS)
Every lamp cell evaluates the **FULL `v0.15` pipeline** (`v0.4` + BloodTorch + unified wall veto) and reports **TOTAL** bad readings alongside `v0.4` bad readings (not just "added"!).

1. **`NS_non_silent` (Explicit Non-Silence Gate — a 0-release head MUST FAIL):**
   - FIT net within-5 BPM gain `>= +4` (`>= 149 / 672`) AND active BloodTorch FIT releases surviving Stage 2 `>= 5`.
   - Standalone `head_only` locked positive tones exact `>= 285 / 300` AND fresh positive tones exact `>= 285 / 300`.
   - Realistic clean synthetic blood pulses beside lamps (`300` windows with per-ROI shading drift and `±3.5 BPM` HRV drift where `v0.4` abstains on `~69%`): standalone `head_only` within-5 `>= 240 / 300` (`>= 80%`) AND full `v0.15` within-5 `>= 240 / 300`.
2. **`LP_mod_total_pass` (Real FIT Faces under Moderate Lamps — ALL 7 colors × 6%, 12%, 25%, 50% wall share, 518 windows/cell):**
   - Across `white, green, magenta, cyan, red, blue, pure_green` moderate (random phase lag):
     * At **`6%` wall share**: TOTAL `v0.15` bad readings **`<= 8.0%`** (`<= 41 / 518`) in every cell (vs `v0.4`'s `~82%`).
     * At **`12%`, `25%`, `50%` wall share**: TOTAL `v0.15` bad readings **`<= 5.0%`** (`<= 25 / 518`) in every cell.
3. **`LS_mod_total_pass` (Still Faces under Moderate Lamps — ALL 7 colors × 6%, 12%, 25%, 50% wall share, 300 windows/cell):**
   - At **`6%` wall share**: TOTAL `v0.15` bad **`<= 4.0%`** (`<= 12 / 300`) AND added over `v0.4` **`<= 1.0%`** (`<= 3 / 300`).
   - At **`12%`, `25%`, `50%` wall share**: TOTAL `v0.15` bad **`<= 1.0%`** (`<= 3 / 300`) AND added **`<= 1 / 300`**.
4. **`LS_weak_reduction_pass` & `LP_weak_reduction_pass` (Weak Lamps `0.1%–1.0%`, ALL 7 colors × 6%, 12%, 25%, 50%):**
   - `LS_weak`: added `<= 3 / 300` (`<= 1.0%`) across all 28 cells AND total `v0.15` bad reduces `v0.4` bad by `>= 50%` at `25%` share and `>= 75%` at `50%` share for `green, magenta, cyan, pure_green`.
   - `LP_weak`: total `v0.15` bad `<= 25.0%` at `12%` share, `<= 18.0%` at `25%` share, and `<= 15.0%` at `50%` share for `green, magenta, cyan` (vs `v0.4`'s `40%–48%`).
5. **`MB_unsteady_retention_pass` (Moving/Unsteady Background, Passerby, Mains Flicker & Stranger-Wall Control):**
   - Real FIT (`518` windows × 3 unseen passerby seeds): min within-5 retention `>= 95.0%` of clean `v0.15` within-5 yield AND max over-10 errors `<= 6`.
   - Synthetic realistic clean pulses (`300` windows): retention `>= 93.0%` under `passerby_bg` AND `>= 93.0%` under `unsteady_mains_bg` (10 Hz mains flicker + `> 5%` drift + `> 1%` step).
   - **Mandatory `v14-audit` diagnostics reported verbatim:** (a) own-wall vs 20-stranger-wall false-veto rate on clean FIT right readings and right picks, stratified by steady vs unsteady walls and 10 Hz mains-flicker vs non-mains walls; (b) concurrent moderate `green, magenta, cyan` lamp + passerby movement behind the person at `6%, 12%, 25%, 50%` wall shares (requiring `v0.15` total bad `<= 25.0%` at `50%` share even under concurrent passerby motion, while transparently documenting dim-wall degradation).
6. **`BL_blind_wall_zero_d7_pass` (Blind / `0%`-Share Wall Honest Ceiling & Zero-D7-Hole Theorem):**
   - `black_vs_none_max_score_diff == 0.0`, `opened_by_patch_total == 0`, and `still_blind_added_total == 0` across all 7 moderate colors on still faces (`300`/cell) and 4 moderate colors on real FIT (`518`/cell).
   - **Explicit written acceptance of the physical `0%`-share blind-wall ceiling:** When an external lamp illuminates ONLY the face and `0%` of the background wall, no background sensor can detect it; `v0.15` guarantees zero D7 opening over `bg = None` and blocks still-face uniform blind-wall releases via `common <= 0.90`, while reporting the real-face `0%`-share ceiling verbatim.
7. **`NB_noise_and_shuffled_pass` (Unseen-Seed Noise & Shuffled FIT):**
   - `0` added bad readings over `v0.4` across `smix30/50/60`, `AR(2) 0.96/0.97/0.98`, `corr 0.5/0.7/0.9` (`300`/cell), and unseen-seed shuffled FIT (`518`), with `0` standalone `head_only` & `head_face_only` accepts on `smix`, `corr`, and `shuffled_fit_unseen`.
8. **Pixel-Domain + H.264 CRF 28 Codec Verification (`test_v15.py`):** Offline synthetic video test injects a colored flickering lamp directly into video pixels on face + wall, encodes via H.264 CRF 28, extracts via `bg_extract.py`, and verifies Stage 2 still vetoes the encoded lamp. (Real FIT raw videos are deleted immediately after extraction per privacy policy; `v14-audit` already confirmed pixel+CRF28 survival on the 28 FIT recordings.)

---

## 6. Falsifiable Predictions & Honest Scope Caveat

1. **FIT Yield & Unified Veto Trade-off:** Stage 2 withholds `1–4` of `v0.4`'s `145` right readings (global-exposure/shared-light windows) while Stage 1's decoupled BloodTorch face head adds `7–11` right readings surviving Stage 2, yielding **`149–154 / 672` within-5 BPM** (`+4` to `+9` net gain), `0` net loss on Original, CRF 28, and CRF 43, `<= 6` over-10 errors, `24 / 28` participants, and `15 / 15` unmodified `657ffef` ratchet gates passing.
2. **Moderate Colored-Lamp Suppression:** On real FIT faces under moderate `green, magenta, cyan, red, blue, white, pure_green` lamps, total `v0.15` bad readings drop from `v0.4`'s `~425 / 518` (`~82%`) to `<= 35 / 518` (`<= 6.8%`) at `6%` wall share and `<= 20 / 518` (`<= 3.9%`) at `12%–50%` wall shares; still-face total bad drops to `<= 6 / 300` at `6%` and `<= 1 / 300` at `12%–50%`.
3. **Unsteady-Background & Blind-Wall Integrity:** Passerby retention on clean FIT exceeds `97%`; synthetic passerby and 10 Hz mains-flicker+drift+step retention exceed `95%`; blind-wall D7 opening is identically `0`.
4. **Honest Development-Only Caveat:** The 28-participant FIT set has now been scored across prior development cycles (`v0.7–v0.14`) and is strictly **development-only** evidence. All holdouts remain strictly sealed. Even if `v0.15` passes every locked ratchet and red-team gate here, **unseen-participant evaluation and physical real-lamp / real-wall bench validation** remain strictly mandatory before any production promotion. Zero clinical claims are made.
