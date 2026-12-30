# v0.13 BloodTorch Chromatic-Light-Hardened Release Head — Preregistered Plan

> **Phase 1 Preregistration Lock:** Committed and pushed to `origin/qxlsz/v13-blood` **before** downloading, rebuilding, reading, or scoring any FIT participant data. Zero FIT files were accessed during design, implementation, or offline synthetic testing. Every `v12/` file and every file outside `v13_blood/` remains 100% untouched.

## 1. Background & Observed Failure Modes

- **Verified Incumbent (`v0.4`):** On the 28-subject (672-attempt) participant-grouped local FIT development set under unmodified ratchet judge `657ffef`, `v0.4` produces `158` accepted readings, `145 / 672` within 5 BPM, `6` over-10 BPM errors (`1` Original, `3` CRF 28, `2` CRF 43), covering `23 / 28` participants.
- **Why `v0.12` (`2360bab` / `0b5ccb7`) Received HOLD in `v12-audit` (`825e88a`):**
  - `v0.12` cleared all 15/15 ratchet gates (`145 -> 157 / 672` within-5 BPM, `0` added over-10 errors, `0 / 3,118` standalone negative accepts), reproduced with `0` discrepancies (`SHA-256 0f0e1556`).
  - However, `v12-audit` failed `v0.12` on **12 / 40 gated red-team cells**:
    1. **Sign-blind chrominance features:** `v0.12`'s `hb_chroma_cos` squared $\mathbf{e}_{\text{hb}}^T \bar{\mathbf{F}}$ and `hb_color_inphase` multiplied $(G-R)(G-B)$, making magenta `(1.3, 0.7, 1.3)` look identical to green/blood (`(-0.6)(-0.6) > 0`).
    2. **No luminance-vs-chrominance or physiological amplitude bounds:** `v0.12` could not distinguish a flickering green lamp `(0.7, 1.3, 0.7)` (or even a `5%` green tilt `(0.95, 1.05, 0.95)`) with `1%–3%` luminance/Red modulation from true hemoglobin absorption (`~0.02%–0.12%` Red RMS).
    3. **Waived upper spatial limit (`common > 0.90`):** Waiving `common > 0.90` on releases admitted `300/300` still faces under moderate green and magenta light (`905` added bad readings across still-face lamps vs `0` when `common <= 0.90` is restored).
    4. **Zero periodic chromatic-light negatives in training or calibration:** No negative in `v0.12` contained a coherent periodic oscillation in colored light.
  - Independently, `browser-v2-audit` (`7cf457b`) exposed false accepts under **cyan** (greener-than-white) light and **slow-heart (34–54 BPM) 2nd-harmonic doubling** (reporting `2f_0` in `68–108` BPM).
  - Additionally, `v12-audit` item #8 noted a minor inner-CV nesting impurity (no effect on held-out outer folds) where inner-CV training rows used rankers that had seen the inner calibration group.

## 2. Falsifiable Scientific Hypothesis

Extending the `v0.12` BloodTorch release head in `v13_blood/` (keeping every `v0.4` reading 100% untouched) with:
1. **Restoring `v0.4`'s upper spatial correlation limit (`common <= 0.90`) in `admissible()`** (waiving only `common < 0.45`, never spatially uniform global illumination `common > 0.90`),
2. **32 label-free signed Beer-Lambert narrowband RGB phasor, chromatic-angle, physiological Red/Luminance amplitude-bound, luminance-vs-chrominance SNR separation, sub-harmonic `f/2` dominance, and zero-overlap phase-continuity features** (`v13_blood/features.py`),
3. **Training-fold-only chromatic flicker, slow-heart, and narrowband AR(2) negative twins** (`v13_blood/contrast.py`, `v13_blood/adapter.py`) with **100% strictly nested inner-CV** (zero outer-fold AND zero inner-calibration-group ranker leakage),

will **eliminate `v0.12`'s green/magenta/cyan/warm/cool/red/blue/tilt/screen chromatic-light and slow-heart harmonic-doubling false-accept pathologies** across all 76 preregistered unseen-seed red-team cells (0 added bad readings on all still-face cells, `< 1%` on all non-green real/shuffled cells, `<= 2%` on green moderate, `< 5%` on green weak, `<= 2%` on slow hearts, `0` on unseen-seed noise) **while retaining a strict within-5 BPM gain over `v0.4` (`> 145 / 672`)**, zero loss per encode in coverage or within-5 BPM, zero added over-10 BPM errors (`<= 6`), and zero added negative accepts across all 4 ratchet suites (`0` standalone head accepts on all `3,118` ratchet negatives).

## 3. Locked Feature Definitions (`v13_blood/features.py`, `D = 32`)

Every feature is strictly label-free, finite, and oriented so **larger = more pulse-like**.
Let $\mathbf{c}_r(t) = \mathbf{x}_{s,r}(t)/\max(\bar{\mathbf{x}}_r(t), 1) - 1$ be the 5-sample smoothed, 45-sample locally normalized AC/DC RGB trace of ROI $r \in \{0,1,2\}$; $\mathbf{F}_r(f) \in \mathbb{C}^3$ its Hann-windowed 1800-point FFT; $\bar{\mathbf{F}}(f) = \frac{1}{3}\sum_r \mathbf{F}_r(f)$; narrowband slice $\mathcal{S} = [\text{rate}-2, \text{rate}+2]$; and orthonormal luminance/chrominance basis:
$$\mathbf{e}_L = \frac{1}{\sqrt{3}}[1, 1, 1], \qquad \mathbf{e}_{\text{hb}} = \frac{1}{\sqrt{6}}[-1, 2, -1], \qquad \mathbf{e}_\perp = \frac{1}{\sqrt{2}}[1, 0, -1], \qquad \mathbf{u}_{\text{hb}} = \frac{[0.30, 0.85, 0.43]}{\|[0.30, 0.85, 0.43]\|_2}.$$
Let $F_L = \bar{\mathbf{F}}(\mathcal{S})\mathbf{e}_L$, $F_{\text{hb}} = \bar{\mathbf{F}}(\mathcal{S})\mathbf{e}_{\text{hb}}$, $F_\perp = \bar{\mathbf{F}}(\mathcal{S})\mathbf{e}_\perp$, $F_R, F_G, F_B = \bar{\mathbf{F}}(\mathcal{S})[:, 0/1/2]$, with Parseval scale $s_P = \frac{2}{1800\sum w_{\text{Hann}}^2}$.

1. **Group 1 — Signed Beer-Lambert Hemoglobin Phasor, Chromatic-Angle & Amplitude Bounds (12):**
   - `hb_signed_lum_coh`: $\operatorname{Re}\langle F_{\text{hb}}, F_L\rangle / (\|F_{\text{hb}}\|\|F_L\| + \epsilon)$ (`+1` blood, `-1` magenta/red/blue, `0` white/warm/cool)
   - `hb_signed_chroma_lum`: $\operatorname{clip}(\operatorname{Re}\langle F_{\text{hb}}, F_L\rangle / (\|F_L\|^2 + \epsilon), -1.0, 1.2)$ (separates blood `0.35–0.85` from white `0`, warm/cool `0`, 5–25% green tilt `0.05–0.26`, cyan/yellow `0.14`, magenta/red/blue `< 0`)
   - `hb_gr_margin`: $\operatorname{clip}(\operatorname{Re}\langle F_G - F_R, F_G\rangle / (\|F_G\|^2 + \epsilon), -1.5, 1.2)$ (signed $1 - R/G$)
   - `hb_gb_margin`: $\operatorname{clip}(\operatorname{Re}\langle F_G - F_B, F_G\rangle / (\|F_G\|^2 + \epsilon), -1.5, 1.2)$ (signed $1 - B/G$; rejects cyan where $B \approx G$)
   - `hb_min_rb_margin`: $\min(\text{hb\_gr\_margin}, \text{hb\_gb\_margin})$ (joint blood cone: positive only when $G$ strictly exceeds both $R$ and $B$ in phase)
   - `hb_over_red`: $\operatorname{clip}(\frac{1}{2}\ln((\|F_{\text{hb}}\|^2+\epsilon)/(\|F_R\|^2+\epsilon)), -3.0, 3.0)$ (positive/near-zero for blood, `-0.36` for 30% green lamp, strongly negative for tilt/white/warm/magenta/red)
   - `hb_3d_cos`: $\sqrt{\|\bar{\mathbf{F}}(\mathcal{S})\mathbf{u}_{\text{hb}}\|^2 / (\|\bar{\mathbf{F}}(\mathcal{S})\|_F^2 + \epsilon)}$
   - `hb_rgb_inphase`: $\frac{1}{2}(\rho_{GR} + \rho_{GB})$ over $\mathcal{S}$ (rejects anti-phase independent RGB `smix` noise and single-channel LEDs)
   - `hb_chroma_cos`: $\sqrt{E_{\text{hb}} / (E_{\text{hb}} + E_\perp + \epsilon)}$ (rejects warm/cool/cyan/yellow orthogonal chrominance)
   - `hb_roi_signed_chroma`: median across the 3 ROIs of per-ROI $\operatorname{clip}(\operatorname{Re}\langle F_{\text{hb},r}, F_{L,r}\rangle / (\|F_{L,r}\|^2 + \epsilon), -1.0, 1.2)$
   - `phys_red_bound`: $\operatorname{clip}(-\max(0, \ln((\text{rms}_{\text{nb}}(R)+\epsilon)/0.0018)), -4.0, 0.0)$ where $\text{rms}_{\text{nb}}(R) = \sqrt{\|F_R\|^2 s_P}$ (`0` for physiological BVP, strongly negative for moderate/strong flickering lamps)
   - `phys_lum_bound`: $\operatorname{clip}(-\max(0, \ln((\text{rms}_{\text{nb}}(L)+\epsilon)/0.0030)), -4.0, 0.0)$ where $\text{rms}_{\text{nb}}(L) = \sqrt{(\|F_L\|^2/3) s_P}$
2. **Group 2 — Luminance-vs-Chrominance SNR Separation & Sub-Harmonic `f/2` Dominance (3):**
   - `chrom_minus_red_snr`: $\operatorname{clip}(\text{contrast}(P_{\text{hb}}, \text{rate}) - \text{contrast}(P_R, \text{rate}), -4.0, 6.0)$
   - `pos_minus_lum_snr`: $\operatorname{clip}(\text{contrast}(P_{\text{pos}}, \text{rate}) - \text{contrast}(P_L, \text{rate}), -4.0, 6.0)$
   - `subharm_dom`: for $\text{rate} \ge 66$, $\operatorname{clip}(\ln((P_{\text{pos}}(\text{rate})+\epsilon)/(P_{\text{pos}}(\text{rate}/2)+\epsilon)), -3.0, 5.0)$ over $[\lfloor\text{rate}/2\rfloor-3, \lceil\text{rate}/2\rceil+3]$; `5.0` for $\text{rate} < 66$ (rejects slow-heart 34–54 BPM 2nd-harmonic doubling)
3. **Group 3 — Cross-ROI Narrowband PLV & Zero-Overlap Sub-Window Phase Continuity (7):**
   - `phase_cont_8x2p5`, `phase_cont_4x5`, `amp_persist_4x5`, `roi_plv_pos`, `roi_plv_hb`, `full_coherence`, `sub_coherence` (identical to `v0.12`).
4. **Group 4 — Spectral Sharpness, Harmonic Support & 4-of-5 Sub-Window Consensus (10):**
   - `sidelobe_sharp`, `narrowband_conc`, `full_contrast`, `full_regions`, `harmonic_2f0_snr`, `consensus_height`, `consensus_margin`, `sub_spread`, `sub_contrast`, `full_support` (identical to `v0.12`).

### Anchor, Rate Proposal & Admissibility
- **Anchor:** Every `v0.4` reading stands 100% unchanged (`release(row, model)` returns `row['v04']` whenever `row['v04'] is not None`).
- **Admissibility (`admissible`):** Frozen `v0.4` validity limits (`amp >= 1e-4`, `floor >= 0.005`, `lag >= 0.3`, **`common <= 0.90`** restored, `outside_band`, `55 <= rate <= 165`, `edge`), waiving ONLY `common < 0.45`, plus at least **4 of 5** 12 s sub-window peaks within `5` BPM of consensus `rate`.

## 4. Locked BloodTorch Model, Training-Fold-Only Twins & Zero-Leakage Protocol

- **BloodTorch Architecture (`v13_blood/head.blood`):** Compact monotone veto-unit head (`D = 32, H = 12, N = 4096, STEPS = 400`, **441 parameters**):
  $$\text{score}(x) = \min(x W^2 + b, 0) V^2 + x U^2 + c$$
  Trained from scratch in BloodTorch (`blood 0.0.26`, pinned BloodTorch commit `64da953a8965aefc2c86ad137e99f692e350aa66`; compiled binary SHA-256 `885b699bb1dbc424b9f7e57d926489c6684db83b30ebf792df0c87f6948dabc6`) with binary cross-entropy loss, 400 full-batch AdamW steps (`weight_decay = 0.01`, grad clip `1.0`, `beta2 = 0.99`, linear warmup `20` steps to `0.02` decaying to `0.002`), z-score standardized inputs clipped to `[-4, 4]`.
- **Training-Fold-Only Contrastive Batch (`N = 4096`, strictly training participants `r % 4 not in outer(name)`):**
  - `real/1`: `1,024` accurate FIT proposals (`|rate - y| <= 5`, `ambiguous <= 0.5`)
  - `pulse/1`: `1,024` implanted physiological Beer-Lambert pulses on shuffled training attempts (`3` draws per attempt)
  - `real/0`: `512` wrong FIT proposals (`|rate - y| > 10`)
  - `noise/0`: `640` block-shuffled training FIT copies (`0.27–0.67 s` blocks)
  - `smooth/0`: `448` synthetic smoothed & partly-shared noise (`SMOOTH = 1300000..1300999`)
  - `lamp/0`: `448` training-fold-only chromatic flicker, slow-heart, and narrowband AR(2) negative twins:
    1. **Real training-fold face + chromatic lamp** (`avoid = y` by `>= 20` BPM on `0.5y, y, 2y`; labelled `lamp/0` **only** when `|rate - y| > 10`, never mislabelling surviving true pulses),
    2. **Block-shuffled training-fold face + chromatic lamp**,
    3. **Slow-heart (34–54 BPM, strong 2nd harmonic `h2 in [0.40, 0.95]`) twin** on block-shuffled training-fold face,
    4. **Synthetic drifting-face (`common <= 0.90`) + chromatic lamp** (`SYNTH_LAMP = 1302000..1302399`) and **narrowband AR(2) noise** (`SYNTH_AR2 = 1303000..1303199`).
    Lamp colors uniformly span 11 families: `green (0.7, 1.3, 0.7)`, `green tilts 5%–28%`, `magenta`, `cyan`, `yellow`, `warm`, `cool`, `red`, `blue`, `white`, and non-blood random screen colors (rejecting random draws inside `< 14°` blood cone).
- **Zero-Leakage Guarantee (Strictly Nested Outer & Inner CV):**
  - Outer folds split strictly by participant `rank % 4`. All 24 attempts (8 windows × 3 encodes) of a held-out participant stay strictly out of the ranker, feature scaler, BloodTorch head, chromatic twins, and threshold calibration.
  - Inner-CV calibration for group `c in G = {0..3} \ O`: ALL inner-train rows (`G \ {c}`), inner-cal rows (`{c}`), and synthetic rows use ranker `weights[O U {c}]`, which **never saw `O` AND never saw `c`** — eliminating even the minor inner-ranker impurity noted in `v12-audit` item #8. Verified by bit-for-bit swap invariance in `v13_blood/test_v13.py`.
- **Fold Release Threshold Rule (Zero Held-Out Peeking):**
  - `real`: `tail_level(held_real_wrong_withheld, share=1/3, budget=0.05)`
  - `noise`: `tail_level(held_noise_all, share=1/9, budget=0.03)`
  - `smooth`: `tail_level(held_smooth_all, share=0.6, budget=0.02)`
  - `lamp`: `lamp_level(held_lamp_all, q=0.99, margin=0.35)` (99th percentile + 0.35 logit margin)
  - Fold threshold: `max(tau_real, tau_noise, tau_smooth, tau_lamp)`.
- **Single-Trial Protocol:** Exactly ONE witnessed 28-subject FIT trial under an unmodified export of the `657ffef` ratchet judge via `v13_blood/run.sh`, queued through `~/.local/bin/qex`. Zero refitting, zero post-hoc threshold tuning, zero second FIT trial.

## 5. Locked Gates (All Must Pass)

### A. Unmodified `657ffef` Ratchet & Negative-Control Gates (15/15 Ratchet Gates + Standalone)
1. **Within-5 gain:** Strictly `> 145 / 672` within 5 BPM across all 672 FIT attempts.
2. **No per-encode loss:** Accepted and within-5 counts on Original (`>= 101 / 95`), CRF 28 (`>= 53 / 49`), and CRF 43 (`>= 4 / 1`) each `>= v0.4`.
3. **Zero added over-10 BPM errors:** Total over-10 `<= 6`, and per encode `<= 1 / 3 / 2`.
4. **Zero added negative accepts across all 4 ratchet suites + `0` standalone head accepts:**
   - Locked controls (`1,000` neg + `300` pos, seeds `0–99`): `0` added, `0 / 1,000` standalone, `300 / 300` exact tones.
   - Fresh unseen controls (`1,000` neg + `300` pos, seeds `1310000–1310099`): `0` added over `v0.4`, `0 / 1,000` standalone, `300 / 300` exact tones.
   - Smoothed partly-shared noise (`smix30/50/60`, `300` fresh `1310000–1310099` + `300` `v0.11` seeds `1110000–1110099`): `0` added over `v0.4`, `0 / 300` standalone on both.
   - Shuffled FIT copies (`518`, identical seeds to `v0.11`/`v0.12`): `0` added over `v0.4` (`109/518`), `0 / 518` standalone.
5. **Exact `v0.4` baseline reproduction & anchor preservation:** `v0.4` reproduces `158 / 145 / 6` (`23/28` people) and `0` `v0.4` readings are changed or lost.

### B. Preregistered Unseen-Seed Chromatic-Light, Slow-Heart & Noise Red-Team Gate (`v13_blood/redteam.py`, 76 Gated Cells)
Seeds are derived from SHA-256 domain `'v13-redteam:'` (and `1390000–1390299` for `smix`), strictly disjoint from all training, evaluation, and `v12-audit` seeds. A reading is **bad** if the window has no steady physiological pulse (`55–165` BPM) or differs by `> 10` BPM from contact truth; **added** counts bad `v0.13` readings where `v0.4` abstained.

| Group | Cells | Windows / Cell | Hard PASS Threshold | `v0.12` Baseline (`825e88a`) |
|---|---|---:|---|---|
| **LS** (Still face: no lamp, 8 colors × weak/mod, 3 strong, 10 green tilts 5–25%, 2 screens) | 32 | 300 (100 tilt) | **0 added bad (`0.0%`)** in every cell | Failed: 284/300 green mod, 290/300 magenta mod, 165/300 green wk, 164/300 magenta wk |
| **LR** (Shuffled FIT: white/warm/cool/magenta/cyan/red/blue × weak/mod) | 14 | 518 | **added bad `<= 1.0%` (`<= 5 / 518`)** | Failed: 84/518 magenta mod, 27/518 magenta wk, 12/518 warm mod |
| **LR** (Shuffled FIT: `green moderate` / `green weak`) | 2 | 518 | **`<= 2.0%` (`<= 10`) mod / `< 5.0%` (`< 26`) wk** | Failed: 90/518 (`17.4%`) mod, 40/518 (`7.7%`) wk |
| **LP** (Real FIT: white/warm/cool/magenta/cyan/red/blue × weak/mod) | 14 | 518 | **added bad `<= 1.0%` (`<= 5 / 518`)** | Failed: 83/518 magenta mod, 41/518 magenta wk, 10/518 cool mod |
| **LP** (Real FIT: `green moderate` / `green weak`) | 2 | 518 | **`<= 2.0%` (`<= 10`) mod / `< 5.0%` (`< 26`) wk** | Failed: 83/518 (`16.0%`) mod, 45/518 (`8.7%`) wk |
| **SH** (Slow heart: `34-44 normal`, `34-44 strong`, `45-54 strong`) | 3 | 300 | **added bad `<= 2.0%` (`<= 6`) AND `head_only <= 3.0%` (`<= 9`)** | `browser-v2`: 7.1%–29.2% |
| **NB** (Unseen noise: `smix30/50/60`, `AR(2) 0.96–0.98`, `corr 0.5–0.9`) | 9 | 300 | **0 added bad (`0.0%`)** in all 9; **`head_only = 0`** on `smix` & `corr` | Passed in `v0.12` (retained) |
| **Overall Red-Team Gate** | **76** | — | **76 / 76 cells PASS (0 failed, 0 severe `>= 5%`)** | 12 / 40 failed in `v12-audit` |

## 6. Locked Falsifiable Predictions (Recorded Before Any FIT Run)

| Prediction | Locked Target |
|---|---|
| Accurate within-5 BPM releases (Original + CRF 28) | **+5 to +16** releases (`150–161 / 672` total within-5 BPM) |
| Per-encode coverage & within-5 yield | No loss on Original, CRF 28, or CRF 43 |
| Added over-10 BPM errors | **0** added (`<= 6` total; `<= 1 / 3 / 2` per encode) |
| Ratchet negative suites (locked, fresh, smix fresh, smix v11, shuffled FIT) | **0** added over `v0.4` AND **`0 / 3,118`** standalone `v0.13` head accepts |
| Still-face chromatic red-team (`LS`, 32 cells) | **0** added bad readings across all 32 cells (matching or beating `v0.4`) |
| Real-face & shuffled chromatic red-team (`LP` + `LR`, 32 cells) | **0** severe cells (`>= 5%`), `<= 1%` added on magenta/cyan/warm/cool/white/red/blue, `<= 2%` on green moderate, `< 5%` on green weak |
| Slow-heart harmonic doubling (`SH`, 3 cells) | `<= 2%` added bad readings and `<= 3%` standalone `head_only` accepts |
| Exact `v0.4` reproduction on unmodified `657ffef` judge | Exact `158 / 145 / 6`, `23/28` people |
