# v0.14 BloodTorch Face-vs-Background Illumination Release Head — Preregistered Plan

> **Phase 1 Preregistration Lock:** Committed and pushed to `origin/qxlsz/v14-blood` **before** downloading, rebuilding, reading, or scoring any FIT participant video or patch file. Zero FIT files were accessed during design, implementation, or offline synthetic testing (`v14_blood/test_v14.py`: 9/9 tests passed). Every file outside `v14_blood/` (including `v12/`) remains 100% untouched.

---

## 1. Background & Observed Failure Modes (`v0.12` -> `v0.13`)

- **Verified Incumbent (`v0.4` under unmodified judge `657ffef`):** On the 672-attempt (28-subject, 3-encode) participant-grouped local FIT development set: `158` accepted readings, **`145 / 672`** within 5 BPM, `6` over-10 BPM errors, `23 / 28` participants covered (`Original: 101/95/1`, `CRF 28: 53/49/3`, `CRF 43: 4/1/2`).
- **`v0.12` (`origin/qxlsz/v12-blood`, `2360bab` / `0b5ccb7`):** Cleared 15/15 ratchet gates (`145 -> 157 / 672` within 5 BPM, `+12` accurate releases across 6 participants, `23 -> 24` people, `0` lost, `0` added over-10 errors, `0 / 3,118` standalone negative accepts). Independent cross-model audit `v12-audit` (`825e88a`) verified zero leakage and exact counts, but returned **HOLD** solely because 12/40 red-team cells failed: moderate green/magenta flickering light fooled the face-only head (`300/300` still faces vs `16` for `v0.4`; `252/257` real-face releases matched the lamp).
- **`v0.13` (`origin/qxlsz/v13-blood`, `663b5768` / `522c71d8`):** Tested face-only Beer-Lambert RGB-ratio features and face-only chromatic flicker twins. Independent audit `v13-audit` (`39c55f5`) confirmed **REJECTED** (`145 -> 145 / 672`, `+0` releases, `0 / 300` standalone positive tones) and established the physical root cause:
  1. Real capillary blood in MCD-rPPG FIT videos is bluer than the Beer-Lambert recipe assumed (`B/G` median `0.81` Original, `1.03` CRF 28), lying close to cyan light, so face-only RGB color cannot cleanly separate blood from green/cyan lamps (hard color vetoes kept only `15 / 35` right withheld picks while passing `61%` of weak green light).
  2. Existing `patch-*.npz` files store only 15 ROIs on the face and **zero** non-skin background patch.
  3. Therefore, `v13-audit` identified the exact next falsifiable step: a newly locked deterministic **non-skin background patch extraction** paired with **non-silent red-team gates** (gates a silent 0-release head cannot pass).

---

## 2. Scientific Hypothesis

True pulsatile capillary blood modulates **only** facial skin ROIs and induces zero correlated oscillation on stationary non-skin background surfaces outside the expanded face box. External flickering lamps and screen glow (white, warm, cool, green, pure green, magenta, cyan, red, blue) modulate **both** facial skin and illuminated background surfaces at the same narrowband frequency `f*` with coherent cross-spectrum and constant phase offset $\Delta\phi$ (accounting for rolling shutter and room geometry).

**Hypothesis:** Starting from `v0.12`'s working 24-feature face chrominance-phase release head (leaving every `v0.4` reading and every `patch-*.npz` 15-ROI face input bit-for-bit identical) and adding:
1. Deterministic stationary-tile non-skin outer-margin background extraction (`bg-{rank}-{codec}.npz`),
2. Six strictly non-positive (`<= 0.0`) face-vs-background narrowband coherence, cross-phasor PLV, background peak SNR, excess background-to-face amplitude ratio, and Hermitian RGB alignment features (`D = 30`),
3. Training-fold-only illuminated-room (`bg_share 0.25–1.0`) and dim laptop-wall (`bg_share 0.06–0.25`) chromatic lamp negative twins + moving-background/passerby clean-face positive robustness twins under 100% strictly nested inner-CV,

will:
- Deliver a strict, non-silent within-5 BPM gain over `v0.4` (`>= +4` accurate releases, `>= 149 / 672`) with zero loss per encode, `<= 6` over-10 errors, `0 / 3,118` standalone negative accepts, and `>= 285 / 300` standalone positive tones exact;
- Slash `v0.12`'s green/magenta/cyan/pure-green/white/red/blue flickering-light false accepts on still faces and real FIT faces across both room illumination (`bg_share = 0.50, 0.25`) and dim laptop-distance walls (`bg_share = 0.12, 0.06`);
- Preserve `>= 95%` clean FIT within-5 BPM yield under strong moving-background / passerby disturbances; and
- **Mathematically prohibit D7's `d3160d7` blind-wall-patch regression** (`0` opened-by-patch accepts; bit-for-bit score equality between blind/black/clipped background and absent background).

---

## 3. Locked Deterministic Non-Skin Background Extraction (`v14_blood/bg_extract.py`)

Applied ONLY to the 28 pinned FIT ranks (`[1, 2, 4, 6..22, 33..40]`) from `kyegorov/mcd_rppg` at pinned revision `bf59b3cd1414c2a510d83c3125f16bb87d469ebb` across the 3 locked codecs (`avi`, `28`, `43`). Raw videos are deleted immediately after extraction.

1. **Exact `v0.4` Face Invariance:** `patch-{rank}-{codec}.npz` (15 face ROIs + flags over 8 × 598-frame windows at `29.9 fps`) is produced with the exact Haar cascade detection, smoothing (`0.88 * box + 0.12 * new`), and `video.REGIONS + 12 sub-cells` slicing as `v07/prepare_fit.py` (verified bit-for-bit identical in `test_v14.py`).
2. **Stationary `6 × 12` Spatial Tile Grid (`GRID_ROWS = 6, GRID_COLS = 12`, `2%` outer codec border excluded, stride `2`):**
   - On every frame, each tile accumulates `(sum_R, sum_G, sum_B)`, `n_valid`, and `n_total` over pixels passing BOTH:
     * **Non-clipped mask:** `12 < R, G, B < 248` (rejects crushed shadows and blown-out highlights/windows).
     * **Non-skin mask (conservative BT.601 YCbCr + `R - G` margin):**
       `Cb = 128 - 0.168736 R - 0.331264 G + 0.500000 B`, `Cr = 128 + 0.500000 R - 0.418688 G - 0.081312 B`,
       `is_skin = (77 <= Cb <= 127) & (140 <= Cr <= 173) & ((R - G) > 15) & (R > B)`.
       Rejects light and dark skin (hands/arms/bystanders) while retaining neutral and warm cream/beige walls.
3. **Window-Stationary Outer-Margin Tile Selection (Zero Moving-Boundary Coupling):**
   - Over each 20-second window (598 frames), compute the union envelope of all detected face boxes expanded by `EXPAND_X = 0.60` horizontally (`[x - 0.60 a, x + 1.60 a]`) and `[-0.50 b, +1.10 b]` vertically.
   - Select the **fixed** set of tiles strictly outside `[x_min, x_max]` horizontally (left outer margin `tile_x1 <= x_min` and right outer margin `tile_x0 >= x_max`) overlapping `[y_min, y_max]` vertically whose window-mean valid pixel fraction is `>= 0.25`.
   - Fallback: if zero left/right tiles qualify, use top-row tiles strictly above `y_min` (`tile_y1 <= y_min`) with window-mean valid fraction `>= 0.25`.
   - Because tile pixel coordinates are 100% stationary over the entire 20 s window, subject head sway cannot leak into `bg_rgb` through shifting rectangle edges.
4. **Per-Frame & Resampled Validity (`v14_blood/data.py`):**
   - Per frame: if pooled `n_valid >= 64` (stride 2, `>= 256` full-res pixels), record `bg_rgb = rgb_sum / n_valid` and `bg_valid_frac = n_valid / n_total`; else `[NaN, NaN, NaN]` and `0.0`.
   - Sidecar saved as `bg-{rank}-{codec}.npz` (`bg_rgb_{j}`, `bg_valid_frac_{j}`, `bg_meta_{j}` for `j = 0..7`).
   - On window resampling to `pulse.GRID` (`600` frames at `30 Hz`): require frame coverage `>= 0.85`, max gap `<= 0.55 s`, and effective valid fraction `bg_valid = mean(bg_valid_frac) * coverage >= 0.10` (`BG_MIN_VALID_FRAC`); otherwise pass `bg_rgb = None` (exact neutral fail-safe).

---

## 4. Locked Feature Specification (`v14_blood/features.py`, `D = 30`)

- **Features `0..23` (24 unchanged `v0.12` face features):**
  * Group 1 (6): `hb_3d_cos`, `hb_rgb_inphase`, `hb_chroma_cos`, `hb_orth_snr`, `hb_roi_chroma_cos`, `hb_color_inphase`
  * Group 2 (7): `phase_cont_8x2p5`, `phase_cont_4x5`, `amp_persist_4x5`, `roi_plv_pos`, `roi_plv_hb`, `full_coherence`, `sub_coherence`
  * Group 3 (6): `sidelobe_sharp`, `narrowband_conc`, `full_contrast`, `full_regions`, `harmonic_2f0_snr`, `harmonic_biphase`
  * Group 4 (5): `consensus_height`, `consensus_margin`, `sub_spread`, `sub_contrast`, `full_support`
- **Features `24..29` (6 strictly non-positive `<= 0.0` face-vs-background illumination features):**
  When `bg_rgb is None`, `bg_valid < 0.10`, or normalized AC/DC `norm_b.std() < 1e-6`, all 6 features return **exact `0.0`**. Otherwise, `bg_rgb` undergoes the exact same 5-sample smoothing and 45-sample AC/DC normalization as face RGB (`norm_b`, making features invariant to wall albedo), with face channel energy weights $w_c = E_{f,c} / \sum_j E_{f,j}$ at `sl = [rate-2..rate+2]` (depending only on face, zero extra bg DOF):
  1. **`bg_seg_coh_8`**: 8-segment (2.5 s zero-overlap) phase-lag-invariant multi-channel RGB complex coherence $C_8 = \max(C_{8,\text{rgb}}, \sum_c w_c C_{8,c})$, dead-zoned at `0.55`: $-\max(0, (C_8 - 0.55) / 0.45) \in [-1, 0]$.
  2. **`bg_pos_plv_8`**: 8-segment cross-phasor phase-locking value $\text{PLV}_{\text{fb}} = |\frac{1}{8}\sum_{m=0}^7 u_m / (|u_m| + \epsilon)|$ where $u_m = \sum_c Z_{f,m,c} Z_{b,m,c}^*$, dead-zoned at `0.55`: $-\max(0, (\text{PLV}_{\text{fb}} - 0.55) / 0.45) \in [-1, 0]$.
  3. **`bg_peak_snr_at_f`**: Matched-channel background narrowband peak log-SNR $\text{snr}_b = \operatorname{clip}(\ln(\max_{k \in \text{sl}} P_{b,w}[k] / \operatorname{median}_{\text{local}} P_{b,w}), 0, 8)$, dead-zoned at `2.2` and coherence-gated: $-\max(0, (\text{snr}_b - 2.2) / 4.0) \cdot \max(0, (C_8 - 0.45) / 0.55) \in [-1.5, 0]$.
  4. **`bg_amp_ratio_coh`**: Excess background-to-face amplitude ratio $r_{\text{bf}} = \sqrt{\max(0, E_{b,w} - 15 P_{b,\text{floor}}) / (E_{f,w} + \epsilon)}$, log-compressed and coherence-gated: $-\operatorname{clip}(\ln(1 + r_{\text{bf}}/0.04)/3.0, 0, 1.5) \cdot \max(0, (C_8 - 0.45) / 0.55) \in [-1.5, 0]$.
  5. **`bg_color_align`**: Hermitian face-vs-bg RGB direction cosine $|\mathbf{F}_f[k_{\text{pk}}]^H \mathbf{F}_b[k_{\text{pk}}]| / (\|\mathbf{F}_f\|\|\mathbf{F}_b\| + \epsilon)$ gated by $C_8$ and $\text{PLV}_{\text{fb}}$: $-\cos_{\text{fb}} \cdot \max(0, (C_8 - 0.50)/0.50) \cdot \max(0, (\text{PLV}_{\text{fb}} - 0.50)/0.50) \in [-1, 0]$.
  6. **`bg_coh_4_gated`**: 4-segment (5.0 s zero-overlap, +3 dB integration gain for dim `0.06` laptop walls) RGB complex coherence $C_4$, dead-zoned at `0.78` and SNR-gated: $-\max(0, (C_4 - 0.78) / 0.22) \cdot \operatorname{clip}((\text{snr}_b - 1.5) / 2.5, 0, 1) \in [-1, 0]$.

**Zero-D7-Hole Theorem (by construction):** Because $z_{24..29} \le 0$ everywhere with equality when `bg` is absent/blind/black/clipped, and the BloodTorch head is strictly monotone non-decreasing in every feature ($W^2, V^2, U^2 \ge 0$), $\text{score}(\text{face}, \text{bg}) \le \text{score}(\text{face}, \text{None})$ universally and $\text{score}(\text{face}, \text{blind}) = \text{score}(\text{face}, \text{None})$ bit-for-bit.

---

## 5. Locked BloodTorch Model, Twins & Strictly Nested Zero-Leakage Protocol

- **BloodTorch Architecture (`v14_blood/head.blood`):**
  - `D = 30, H = 16, N = 4096, STEPS = 400` (**543 finite float32 parameters**):
    $$\text{score}(x) = \min(x W^2 + b, 0) V^2 + x U^2 + c$$
  - Trained from scratch in Blood `0.0.26` against pinned BloodTorch `64da953a8965aefc2c86ad137e99f692e350aa66` (`AdamW`, 400 steps, linear warmup 20 steps to `0.02` -> `0.002`, weight decay `0.01`, grad clip `1.0`, `beta2 = 0.99`, z-score inputs clipped to `[-4, 4]`).
  - **Pinned compiled binary SHA-256 (`v14`):** `e9c9ee7485ccfe135dc3b4186cebfee9f84f1ccf75ef6931536a5d586e32dd59`.
- **Training-Fold-Only Twin Recipe (`v14_blood/contrast.py`, `v14_blood/adapter.py`):**
  - `MIX` (`N = 4096`, exact 50/50 balance):
    `real/1 (896)`, `pulse/1 (768)`, `passerby/1 (384)` vs `real/0 (512)`, `noise/0 (512)`, `smooth/0 (448)`, `lamp_bg/0 (576)`.
  - **`passerby/1`:** Real and implanted clean pulses paired with moving-background / passerby disturbances ONLY on `bg_rgb` (slow shadows `0.08–0.42 Hz`, `1–3` passing-person Gaussian bursts `4%–22%`, smoothed broadband motion noise, and 50% unrelated background periodic vibration `> 20 BPM` away from true HR).
  - **`lamp_bg/0`:** Illuminated-room (`bg_share in [0.25, 1.0]`, weak & moderate `0.002–0.03`) and dim laptop-wall (`bg_share in [0.06, 0.25]`, observable wall signal `size * bg_share >= 0.0005`) chromatic lamp twins on real faces (labeled negative only when hijacked `> 10 BPM` from truth), shuffled faces, and 400 synthetic still faces (`SYNTH_LAMP = 1402000..1402399`), spanning `green, pure_green, magenta, cyan, white, warm, cool, red, blue`, `5%–28%` tilts, and random screens with arbitrary constant face-to-wall phase lag $\Delta\phi \in [0, 2\pi)$.
- **100% Strictly Nested Inner-CV (`adapter.py`):**
  - Outer folds split strictly by `rank % 4`. All 24 attempts of a held-out participant stay completely outside the ranker, scaler, twins, BloodTorch head, and calibration.
  - Inner-CV calibration for group `c in G = {0..3} \ O`: ALL rows (inner-train `G \ {c}`, inner-cal `{c}`, and synthetic rows) use ranker `weights[O U {c}]` (never saw `O` AND never saw `c`).
  - Release threshold `level = max(tail_level(pool))` over `real` (`share=1/3, budget=0.05`), `noise` (`1/9, 0.03`), `smooth` (`0.6, 0.02`), and `lamp_room` (`0.10, 0.01`) using the exact softplus-mapped local upper-tail POT rule from `v0.12`.
- **Disjoint Seed Domains:**
  - Locked controls: `0..99`; Fresh eval: `1410000..1410099`; `v0.11` cross-check `hard_v11`: `1110000..1110099`; Training `SMOOTH`: `1400000..1400999`; Training `SYNTH_LAMP`: `1402000..1402399`; Red-team domain: SHA-256 keyed `'v14-redteam:...'` + `NB` `smix` `1450000..1452299`. Zero overlap.
- **Single-Trial Protocol:** Exactly ONE witnessed 28-subject FIT trial under unmodified judge `657ffef` via `v14_blood/run.sh`, queued through `~/.local/bin/qex`. Zero refitting, zero post-hoc threshold tuning, zero second FIT trial.

---

## 6. Locked PASS / FAIL Gates

### A. Unmodified `657ffef` Ratchet & Core Gates (ALL MUST PASS)
1. **Exact `v0.4` Reproduction & Anchor Preservation:** `v0.4 = 158 / 145 / 6` (`23/28` people; Original `101/95/1`, CRF 28 `53/49/3`, CRF 43 `4/1/2`), `0` altered or lost `v0.4` readings.
2. **All 15/15 Unmodified `657ffef` Ratchet Gates Pass:** Strict overall within-5 BPM gain (`> 145 / 672`), no per-encode loss in coverage or within-5 BPM, `<= 6` over-10 BPM errors (`<= 1/3/2` per encode).
3. **Zero Added & Zero Standalone Negative Accepts across all 4 Ratchet Suites:** `0` added over `v0.4` and `0 / 3,118` standalone `head_only` accepts across Locked (`1,000`), Fresh (`1,000`), Hard `smix` (`300`, plus `v0.11` cross-check `300`), and Shuffled FIT (`518`), with `300 / 300` exact positive tones total (`>= 285 / 300` standalone `head_only`).

### B. Preregistered NON-SILENT Red-Team Stress Gates (`v14_blood/redteam.py`, ALL MUST PASS)
1. **`NS_non_silent` (Explicit Non-Silence Gate — a silent 0-release head MUST FAIL):**
   - FIT net within-5 BPM gain `>= +4` (`>= 149 / 672` within-5 BPM) AND standalone `head_only` FIT releases `>= 4`.
   - Standalone `head_only` locked positive tones exact `>= 285 / 300` AND fresh positive tones exact `>= 285 / 300`.
   - Standalone `head_only` clean synthetic blood-colored pulse (300 windows beside lamps) `>= 270 / 300` (`>= 90%`) within 5 BPM.
2. **`LS_room50_pass` & `LS_room25_pass` (Room-Illuminated Still Faces, `bg_share = 0.50, 0.25`):**
   - Across ALL 14 cells (`white, green, magenta, cyan, red, blue, pure_green` × `weak, moderate`, 300 windows/cell, random phase lag): **added bad `<= 1.0%` (`<= 3 / 300`)** per cell (vs `v0.12`'s `284–290 / 300`).
3. **`LP_room50_pass` & `LP_room25_pass` (Room-Illuminated Real FIT Faces, `bg_share = 0.50, 0.25`):**
   - Across ALL 14 cells (518 usable windows/cell, random phase lag): overall added bad `< 5.0%` (`0` severe cells), bg-valid subset added bad `<= 2.0%` (moderate) / `<= 3.0%` (weak), AND combined `green moderate + magenta moderate` lamp-rate releases `<= 20` (vs `v0.12`'s `166` moderate and `252/257` total).
4. **`LS_wall12_pass` & `LS_wall06_pass` (Dim Laptop-Distance Wall Still Faces, `bg_share = 0.12, 0.06`):**
   - Moderate (all 7 colors): added bad `<= 2.0%` (`<= 6 / 300`).
   - Weak: `bg_share = 0.12` added bad `<= 5.0%` (`<= 15 / 300`); `bg_share = 0.06` added bad `<= 25.0%` (`<= 75 / 300`, cutting `v0.12`'s `55%` by `> 2x` even near the wall sensor noise floor).
5. **`LP_wall12_pass` & `LP_wall06_moderate_pass` (Dim Laptop-Distance Wall Real FIT Faces, `bg_share = 0.12, 0.06`):**
   - `LP_wall12` (10 cells: `white, green, magenta, cyan, pure_green` × `weak, moderate`): added bad `< 5.0%` (`0` severe cells).
   - `LP_wall06` moderate (5 cells): added bad `< 5.0%` (`0` severe cells); `LP_wall06` weak reported verbatim.
6. **`MB_passerby_retention` (Moving-Background / Passerby Clean-Face Yield Retention):**
   - Real FIT (518 windows × 3 unseen passerby seeds): min within-5 BPM retention `>= 95.0%` of clean `v0.14` within-5 yield AND max over-10 errors `<= 6`.
   - Synthetic blood pulses (300 windows + passerby bg): standalone `head_only` retention `>= 90.0%`.
7. **`BL_zero_d7_hole` (Blind / Unilluminated Background Zero-D7-Hole Gate):**
   - `black_vs_none_max_score_diff == 0.0` (bit-for-bit exact equality between black/clipped bg and `bg = None`), `max_score_increase_with_bg <= 1e-6`, and `opened_by_patch_total == 0` across still faces (`white, green, magenta, cyan` moderate) and real FIT (`green` moderate). Honest `bg_share = 0.0` ceiling reported verbatim.
8. **`NB_zero_added_noise` (Unseen-Seed Noise & Shuffled FIT):**
   - `0` added bad readings (`0.0%`) across `smix30/50/60`, `AR(2) 0.96/0.97/0.98`, `corr 0.5/0.7/0.9`, and unseen-seed shuffled FIT (`518`), with `0` standalone `head_only` accepts on `smix`, `corr`, and `shuffled`.

---

## 7. Falsifiable Predictions (Locked Prior to FIT Access)

1. **Background Extraction Coverage:** Stationary outer-margin non-skin extraction succeeds (`bg_valid >= 0.10`) on `>= 85%` of the 518 usable FIT windows, with median `bg_valid_frac >= 0.50` and bit-for-bit identical `v0.4` baseline (`158 / 145 / 6`, `23/28` people).
2. **Non-Silent Accurate Yield:** `v0.14` preserves most or all of `v0.12`'s `+12` within-5 BPM gain, delivering **`+6` to `+14`** accurate releases (`151–159 / 672` within 5 BPM) with `0` added over-10 BPM errors (`<= 6`), `0 / 3,118` standalone negatives, and `>= 295 / 300` standalone positive tones exact.
3. **Room & Laptop-Wall Lamp Suppression:** Across all room-illuminated (`0.50, 0.25`) and moderate laptop-wall (`0.12, 0.06`) cells, still-face added bad readings drop from `v0.12`'s `284–290 / 300` to `<= 3 / 300`, and real-face green+magenta moderate lamp-rate releases drop from `v0.12`'s `166` to `<= 10` (with any residual attributable purely to real FIT windows whose `bg_valid_frac < 0.10`).
4. **Moving-Background Robustness & Zero D7 Hole:** Passerby background injection retains `>= 97%` of clean FIT within-5 BPM yield, and blind/black/unlit backgrounds open `0` false accepts (`0.0` score increase).

*Development research evidence only; zero clinical claims.*
