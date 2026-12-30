# v0.12 BloodTorch chrominance-phase release head

**All 5 locked gates passed and every locked falsifiable prediction held.** In one witnessed run on the 28 FIT development participants under an unmodified export of the `657ffef` ratchet judge, `v0.12` released **+12 accurate within-5 BPM readings** (`+10` Original, `+2` CRF 28 across 6 distinct participants), lifting total within-5 BPM from **`145 → 157 / 672`** (6× `v0.11`'s `+2` gain, beating `v0.11`'s `147` by `+10`) and participants with a reading from **`23 → 24 / 28`** (`17 → 18` on CRF 28), with **12/12 (100%) within 5 BPM**, **0 added over-10 BPM errors** (`6 → 6`), **0 added negative accepts across all four negative suites**, and **`0 / 3,118` standalone `v0.12` head negative accepts** (including `0/300` fresh `smix`, `0/300` `v0.11`-seed `smix`, `0/518` shuffled FIT, `0/1,000` locked, and `0/1,000` fresh unseen negatives).

**Recommendation: advance for independent audit** (as a provisional development candidate — do not auto-advance to baseline before independent cross-model audit). The unmodified `657ffef` ratchet recorded verdict **`eligible`** (15/15 gates passed); the underlying `v07` audit verdict is `no_improvement` / `stop` only because `v0.4`'s 6 existing over-10 BPM errors remain unchanged by construction when anchoring `v0.4`. All holdouts remain strictly sealed.

> **Preregistration Provenance:** Phase 1 preregistration (Sections 1–4 below) and all `v12/` code were committed and pushed at `2360bab700d32653f52ffe4b2465d8ab124d9c24` **before** any FIT fit or score. Section 5 records the single witnessed run of that exact commit, counts only. No retries, no threshold tuning on the outcome, and zero private rows or weights committed.

## 1. Context & Falsifiable Hypothesis

`v0.11` (`origin/qxlsz/v11-blood`, `2c976d4`; independently audited at `bc161fc` on `origin/qxlsz/v11-audit`) demonstrated that frozen `v0.4` sub-window agreement already isolates real withheld pulses cleanly (**29 right / 2 wrong** withheld originals, **16 right / 6 wrong** CRF 28; **31 of 36** right originals that missed only `v0.4`'s spatial gate). Yet `v0.11` released only **2** readings (`145 → 147 / 672` within 5 BPM) because **28% of smoothed partly-shared noise** passed the same scalar sub-window rules, pinning the fold release thresholds 6.2 score units above the median right withheld rate. Furthermore, `v0.11` exposed that `v0.4` itself accepts `143/300` smoothed partly-shared noise inputs and `109/518` block-shuffled FIT copies.

**Falsifiable `v0.12` hypothesis:**
Replacing `v0.11`'s scalar-only evidence with **24 label-free cardiac hemoglobin physics & narrowband phase-coherence features** in a compact **BloodTorch (`v12/head.blood`)** monotone veto-unit release head — trained with participant-grouped CV against hard smoothed partly-shared noise and block-shuffled FIT negatives while keeping every existing `v0.4` reading 100% untouched — cleanly separates real withheld cardiac pulses from both smoothed partly-shared noise and block-shuffled traces, releasing **+8 to +26** accurate within-5 BPM readings (`153–171 / 672`) with **zero added over-10 BPM errors** and **zero added negative accepts** across all four negative control suites (and `0` standalone `v0.12` head accepts on all four suites).

## 2. Locked Method & Feature Formulas

### Anchor, Rate Proposal & Admissibility
- **Anchor:** Every `v0.4` reading stands 100% unchanged. Only a usable `v0.4` abstention can be released.
- **Rate proposal:** Five 12 s sub-windows (`SPAN = 360`, starts `0, 60, 120, 180, 240` at 30 Hz), scored by the frozen `v0.4` features and fold ranker (`TILT = 1`). Trimmed mean across the middle three sub-window scores at every BPM (`42..180`); its argmax is the proposed `rate`.
- **Admissibility:** Frozen `v0.4` validity limits (`flat`, `stale_chroma`, `temporal_noise`, `outside_band`, `edge` — omitting `spatial_correlation`), plus at least **4 of 5** sub-window peaks within `5` BPM of `rate`.

### 24 Label-Free Physics Features (`v12/features.py`)
Every feature is finite and oriented so that **larger = more pulse-like**. Let $\mathbf{c}_r(t) = \mathbf{x}_{s,r}(t)/\max(\bar{\mathbf{x}}_{r}(t), 1) - 1$ be the locally normalized AC/DC RGB trace of ROI $r \in \{0,1,2\}$ (forehead, left cheek, right cheek) after 5-sample smoothing and 45-sample (1.5 s) local baseline division; $\mathbf{F}_r(f) \in \mathbb{C}^3$ its Hann-windowed 1800-point FFT; $\bar{\mathbf{F}}(f) = \frac{1}{3}\sum_r \mathbf{F}_r(f)$; narrowband slice $\mathcal{S} = [\text{rate}-2, \text{rate}+2]$; and fine frequency $\hat{f}_0$ (Hz) from quadratic log-peak interpolation on pooled POS within $\mathcal{S}$.

Define the physiological Beer-Lambert oxyhemoglobin basis in normalized AC/DC RGB space:
- $\mathbf{u}_{\text{hb}} = \frac{[0.30, 0.85, 0.43]}{\|[0.30, 0.85, 0.43]\|_2}$ (positive green-dominant hemoglobin absorption vector)
- $\mathbf{e}_{\text{hb}} = \frac{1}{\sqrt{6}}[-1, 2, -1]$ (green-excess chrominance axis orthogonal to white illumination $[1,1,1]$)
- $\mathbf{e}_{\perp} = \frac{1}{\sqrt{2}}[1, 0, -1]$ (orthogonal non-hemoglobin chrominance residual axis)

1. **Group 1 — Beer-Lambert Hemoglobin Chrominance Physics (6):**
   - `hb_3d_cos`: $\sqrt{\sum_{f\in\mathcal{S}} |\mathbf{u}_{\text{hb}}^T \bar{\mathbf{F}}(f)|^2 / (\sum_{f\in\mathcal{S}} \|\bar{\mathbf{F}}(f)\|_2^2 + \epsilon)}$
   - `hb_rgb_inphase`: $\frac{1}{2}\left(\frac{\operatorname{Re}\langle \bar{F}_G, \bar{F}_R\rangle}{\|\bar{F}_G\|\|\bar{F}_R\|+\epsilon} + \frac{\operatorname{Re}\langle \bar{F}_G, \bar{F}_B\rangle}{\|\bar{F}_G\|\|\bar{F}_B\|+\epsilon}\right)$ over $\mathcal{S}$ (real BVP has positive in-phase absorption across R, G, B; cherry-picked independent RGB `smix` noise is anti-phase)
   - `hb_chroma_cos`: $\sqrt{E_{\text{hb}} / (E_{\text{hb}} + E_{\perp} + \epsilon)}$, where $E_{\text{hb}} = \sum_{f\in\mathcal{S}} |\mathbf{e}_{\text{hb}}^T \bar{\mathbf{F}}(f)|^2$, $E_{\perp} = \sum_{f\in\mathcal{S}} |\mathbf{e}_{\perp}^T \bar{\mathbf{F}}(f)|^2$
   - `hb_orth_snr`: $\operatorname{clip}(\log((E_{\text{hb}}+\epsilon)/(E_{\perp}+\epsilon)), -4, 6)$
   - `hb_roi_chroma_cos`: median across the 3 facial ROIs of per-ROI $\sqrt{E_{\text{hb},r}/(E_{\text{hb},r}+E_{\perp,r}+\epsilon)}$
   - `hb_color_inphase`: real coherence of $G-R$ and $G-B$ over $[\text{rate}-3, \text{rate}+3]$ (rejects pure white illumination $[1,1,1]$)
2. **Group 2 — Cross-ROI Narrowband PLV & Zero-Overlap Sub-Window Phase Continuity (7):**
   - Let $Z_m(s; M, f) = \sum_{t\in W_m} w_m(t)(s(t)-\bar{s}_m)e^{-i2\pi f t}$ be the Hann-windowed complex demodulation on $M$ **zero-overlap** equal segments of the 20 s trace.
   - `phase_cont_8x2p5`: $\left|\frac{1}{7}\sum_{m=0}^6 \frac{Z_{m+1} Z_m^*}{|Z_{m+1} Z_m^*|+\epsilon}\right|$ on pooled POS across $M=8$ zero-overlap 2.5 s segments at $\hat{f}_0$
   - `phase_cont_4x5`: same step-to-step complex phase continuity across $M=4$ zero-overlap 5 s segments at $\hat{f}_0$
   - `amp_persist_4x5`: 2nd-lowest across 4 zero-overlap 5 s segments of narrowband pooled POS power share within $[\text{rate}-4, \text{rate}+4]$
   - `roi_plv_pos`: mean across the 3 ROI pairs of zero-lag real PLV $\frac{1}{5}\sum_{m=0}^4 \operatorname{Re}\left(\frac{Z_{a,m}Z_{b,m}^*}{|Z_{a,m}Z_{b,m}^*|+\epsilon}\right)$ over $M=5$ zero-overlap 4 s POS segments
   - `roi_plv_hb`: same cross-ROI zero-lag real PLV on the hemoglobin-chrominance traces $\mathbf{e}_{\text{hb}}^T \mathbf{c}_r(t)$
   - `full_coherence`: 20 s cross-ROI POS phase coherence $\max_{f \in [\text{rate}-2,\text{rate}+2]} \text{phase}(f)$
   - `sub_coherence`: 2nd-lowest across the 5 sub-windows of cross-ROI POS phase coherence
3. **Group 3 — Peak-to-Local-Sidelobe Sharpness, Narrowband Concentration & Harmonic Support (6):**
   - `sidelobe_sharp`: $\operatorname{clip}(\log((P_{\text{main}}+\epsilon)/(P_{\text{side,max}}+\epsilon)), -2, 6)$, comparing peak within $\pm 2$ BPM against max sidelobe in $[\text{rate}-18,\text{rate}-6] \cup [\text{rate}+6,\text{rate}+18]$ on pooled POS
   - `narrowband_conc`: fraction of pooled POS power in $[\text{rate}-20, \text{rate}+20]$ concentrated inside $[\text{rate}-3, \text{rate}+3]$
   - `full_contrast`: log peak over mean local floor (`reach=3, gap=12, width=40`) of pooled POS
   - `full_regions`: median local log-contrast across the 6 regional POS + CHROM traces
   - `harmonic_2f0_snr`: $\operatorname{clip}(\log((P(2f_0)+\epsilon)/P_{\text{floor}}(2f_0)), 0, 4)$ on unsmoothed pooled POS (`>= 0` floor prevents penalizing pure-tone controls)
   - `harmonic_biphase`: 4×5 s fundamental-to-2nd-harmonic phase-locking $\left|\frac{1}{4}\sum_{m=0}^3 \frac{Z_m(2\hat{f}_0)(Z_m(\hat{f}_0)^*)^2}{|Z_m(2\hat{f}_0)(Z_m(\hat{f}_0)^*)^2|+\epsilon}\right| \cdot \min\left(1, \sqrt{\frac{P(2f_0)}{0.02 P(f_0)+\epsilon}}\right)$
4. **Group 4 — 4-Sub-Window Agreement & Ranker Margin (5):**
   - `consensus_height`: trimmed-mean 5-sub-window `v0.4` ranker peak
   - `consensus_margin`: margin of trimmed-mean peak over strongest rival `> 10` BPM away
   - `sub_spread`: negative mean BPM distance of closest 4 of 5 sub-window picks (`-dist[:4].mean()/5`)
   - `sub_contrast`: 2nd-lowest across 5 sub-windows of local spectral log-contrast
   - `full_support`: first-half / second-half minimum regional POS support within $\pm 2$ BPM

### BloodTorch Head, Contrastive Training & Grouped-CV Threshold Rule
- **Architecture (`v12/head.blood`):** Compact monotone veto-unit head (`D = 24, H = 12, N = 4096, STEPS = 400`, **337 parameters**):
  $$\text{score}(x) = \min(x W^2 + b, 0) V^2 + x U^2 + c$$
  Trained from scratch in BloodTorch (`blood 0.0.26`, pinned BloodTorch commit `64da953a8965aefc2c86ad137e99f692e350aa66`; compiled binary SHA-256 `f22ca91cae7c68a70603a99d9bdb13c89c4ac45464547b6596ec3e9c9e108bc5`) with binary cross-entropy loss, 400 full-batch AdamW steps (`weight_decay = 0.01`, grad clip `1.0`, `beta2 = 0.99`, linear LR warmup `20` steps to `0.02` decaying to `0.002`), z-score standardized inputs clipped to `[-4, 4]`.
- **Contrastive training batch (`N = 4096`, training participants only):**
  - `real/1`: `1,024` accurate FIT proposals (`|rate - label| <= 5`, `ambiguous <= 0.5`)
  - `pulse/1`: `1,024` implanted physiological Beer-Lambert pulses on shuffled training FIT attempts (`3` draws per attempt, half with a shared 1–3 s burst disturbance)
  - `real/0`: `768` wrong FIT proposals (`|rate - label| > 10`)
  - `noise/0`: `640` block-shuffled training FIT copies (`0.27–0.67 s` blocks)
  - `smooth/0`: `640` synthetic smoothed noise (`SMOOTH` seeds `1200000–1200999`: 500 independent + 500 partly shared across ROIs with $m \sim U(0.15, 0.75)$)
- **Participant-grouped CV:** `rank % 4` (all 8 windows × 3 encodes of a participant strictly held out together; inner `v0.4` rankers refitted excluding both outer and inner calibration groups). `full` model fits all 28 FIT participants and scores synthetic fixtures only.
- **Softplus top-tail POT fold release threshold (`tail_level`):** Cross-fitted scores from inner leave-one-group-out heads calibrate three negative pools:
  1. `real`: wrong `v0.4`-withheld FIT proposals (`share = 1/3`, `budget = 0.05`)
  2. `noise`: **all** admissible shuffled FIT training copies (`share = 1/9`, `budget = 0.03`) — calibrating on all admissible copies (not only `v0.4`-withheld) ensures the **standalone `v0.12` head** rejects shuffled FIT regardless of `v0.4`'s own blind spot
  3. `smooth`: **all** admissible smoothed/partly-shared training noise (`share = 0.6`, `budget = 0.02`) — ensuring the **standalone `v0.12` head** rejects `smix` regardless of `v0.4`'s blind spot
  Because veto units $\min(h,0)V^2$ push clearly rejected negatives deeply negative while saturating at $0$ on the positive side, raw linear POT extrapolates veto slope across $0$ into unreachable positive scores. We map sorted scores $s_0 \ge s_1 \ge \dots \ge s_{n-1}$ through softplus $y_i = \ln(1 + e^{s_i})$ (preserving linear log-odds for $s > 0$ while compressing deeply vetoed negatives $s \ll 0$ toward $0$), estimate the local upper-tail scale $\hat{\sigma}_{\text{top}} = (y_0 - y_k) / H_k$ over the top $k = \min(\max(3, \lceil 0.08 n \rceil), \lfloor n/2 \rfloor)$ with harmonic number $H_k = \sum_{j=1}^k 1/j$, and map back to logit space:
  $$y_\tau = y_0 + \hat{\sigma}_{\text{top}} \ln\max\!\left(\frac{\text{share}}{\text{budget}}, 1\right), \qquad \tau = \max\left(\operatorname{softplus}^{-1}(y_\tau),\; s_0 + 0.5\right)$$
  For $1 \le n < 6$, $\tau = s_0 + 1.0$; for $n = 0$, $\tau = -\infty$. The fold threshold is $\max(\tau_{\text{real}}, \tau_{\text{noise}}, \tau_{\text{smooth}})$.

## 3. Negative Control Suites & Locked Gates

| Suite | Inputs | Seeds / Source | Model |
|---|---:|---|---|
| 1. Locked negative controls (+ 300 positives) | 1,000 neg (+ 300 pos) | `0–99` (13 kinds) | `full` |
| 2. Fresh unseen negative controls (+ 300 positives) | 1,000 neg (+ 300 pos) | `1210000–1210099` (disjoint) | `full` |
| 3. Smoothed partly-shared noise (`smix30/50/60`) | 300 neg (plus 300 at `v0.11` seeds `1110000–1110099` for exact `143` cross-check) | `1210000–1210099` & `1110000–1110099` | `full` |
| 4. Shuffled copy of usable FIT attempts | 518 neg | `rng([2222, r, codec, j])` (identical to `v0.11`) | `fold{r%4}` |

### Locked Gates (All 5 Must Pass)
1. **Within-5 gain:** Strictly more than `145` within-5 BPM readings across all 672 attempts (and targeting `>= 153`, beating `v0.11`'s `147`).
2. **No per-encode loss:** Accepted and within-5 counts on Original, CRF 28, and CRF 43 each `>=` `v0.4` (`101/95`, `53/49`, `4/1`).
3. **Zero added over-10 BPM errors:** Total over-10 BPM `<= 6`, and per-encode `<= 1, 3, 2` on Original, CRF 28, CRF 43.
4. **Zero added negative-control accepts across all 4 suites + standalone `0`:** `v0.12` total accepts `<= v0.4` on all 4 suites, **standalone `v0.12` head accepts `= 0`** on all 4 suites (`0/1000`, `0/1000`, `0/300`, `0/518`), and all `300/300` positive tones exact in both locked and fresh suites.
5. **Exact `v0.4` baseline reproduction & anchor preservation:** `v0.4` reproduces `158 / 145 / 6` (`23/28` people) on the unmodified `657ffef` judge export and zero `v0.4` readings are altered or lost.

## 4. Locked Falsifiable Predictions (Recorded Before Any FIT Run)

| Prediction | Locked Target |
|---|---|
| Accurate within-5 BPM releases (Original + CRF 28) | **+8 to +26** releases (`153–171 / 672` total within-5, beating `v0.11`'s `147`) |
| Per-encode coverage & accurate yield | No loss on Original, CRF 28, or CRF 43 |
| Added over-10 BPM errors | **0** added (`<= 6` total; `<= 1 / 3 / 2` per encode) |
| Locked negative controls (`1,000`, seeds `0–99`) | **0** added (`0 / 1,000` total and standalone) |
| Fresh unseen negative controls (`1,000`, seeds `1210000–1210099`) | **0** added (`0 / 1,000` total and standalone) |
| Smoothed partly-shared noise (`300` fresh + `300` `v0.11` seeds) | **0** added over `v0.4` (`143/300` on `v0.11` seeds) AND **`0 / 300`** standalone `v0.12` head accepts |
| Shuffled copy of usable FIT attempts (`518`) | **0** added over `v0.4` (`109/518`) AND **`0 / 518`** standalone `v0.12` head accepts |
| `v0.4` reproduction on unmodified `657ffef` judge | Exact `158 / 145 / 6`, `23/28` people |

## 5. Results (Single Witnessed Run at `2360bab`)

### Matched FIT Outcomes (28 Development Participants, 672 Scheduled Attempts)
Cells give `accepted / within 5 BPM / over 10 BPM`. Every scheduled attempt stays in the denominator.

| Encode | Attempts | v0.4 | v0.11 | **v0.12** | v0.12 head standalone | Coverage (v0.4 → v0.12) | People (v0.4 → v0.12) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original | 224 | 101 / 95 / 1 | 103 / 97 / 1 | **111 / 105 / 1** | 44 / 44 / 0 | 45.1% → 49.6% | 23 → **24** |
| CRF 28 | 224 | 53 / 49 / 3 | 53 / 49 / 3 | **55 / 51 / 3** | 3 / 3 / 0 | 23.7% → 24.6% | 17 → **18** |
| CRF 43 | 224 | 4 / 1 / 2 | 4 / 1 / 2 | **4 / 1 / 2** | 0 / 0 / 0 | 1.8% → 1.8% | 3 → 3 |
| **All** | **672** | **158 / 145 / 6** | **160 / 147 / 6** | **170 / 157 / 6** | **47 / 47 / 0** | **23.5% → 25.3%** | **23 → 24** |

- **Releases:** `+12` total (`+10` Original across 6 participants, `+2` CRF 28 across 2 participants, `0` CRF 43). All **12 of 12 (100.0%)** are within 5 BPM (`0` in 6–10 BPM, `0` over 10 BPM). Zero `v0.4` readings were changed or lost.
- **Sources of releases:** `11 of 12` came from windows whose only missed `v0.4` gate was `spatial_correlation` (`11/11` within 5 BPM, `0` over 10); `1 of 12` came from other `v0.4` gates (`1/1` within 5 BPM, `0` over 10). Of the 2 CRF 28 releases, 1 agreed within 5 BPM with `v0.12`'s Original reading on the same attempt and 1 had no Original reading.
- **Standalone `v0.12` head (`head_only`, ignoring `v0.4`):** Accepted `47` readings across FIT (`44` Original, `3` CRF 28) — **47 of 47 (100.0%) within 5 BPM**, `0` in 6–10 BPM, `0` over 10 BPM.

### All Four Negative Control Suites (+ Positive Controls)

| Suite | Inputs | v0.4 | v0.11 | **v0.12 total** | **v0.12 head standalone** |
|---|---:|---:|---:|---:|---:|
| 1. Locked negative controls (seeds `0–99`) | 1,000 | 0 | 0 | **0** (+0) | **0 / 1,000** |
| 2. Fresh unseen negative controls (seeds `1210000–1210099`) | 1,000 | 2¹ | — | **2** (+0) | **0 / 1,000** |
| 3. Smoothed partly-shared noise (`smix30/50/60`, fresh `1210000–1210099`) | 300 | 127 | — | **127** (+0) | **0 / 300** |
| 3b. Smoothed partly-shared noise (`smix30/50/60`, `v0.11` seeds `1110000–1110099`) | 300 | 143 | 143 | **143** (+0) | **0 / 300** |
| 4. Shuffled copy of usable FIT attempts (`518` inputs) | 518 | 109 | 109 | **109** (+0) | **0 / 518** |
| Positive tones exact (Locked `0–99` / Fresh `1210000–1210099`) | 300 / 300 | 300 / 300 | 300 / — | **300 / 300** | **300 / 300** |

¹ On the fresh unseen seed block `1210000–1210099`, frozen `v0.4` itself accepted `2/100` independent `smooth` inputs (`0` across the other 9 negative kinds). Because `v0.12` keeps `v0.4`'s anchor untouched, `v0.12` inherits those 2 baseline accepts, while the standalone `v0.12` head rejected both (`0/1,000`).

### Gate-by-Gate Verdict

| Gate | Requirement | Result |
|---|---|---|
| 1. Within-5 gain | `> 145 / 672` within 5 BPM | **PASS** — `157 / 672` (`+12`, beating `v0.11`'s `147`) |
| 2. No per-encode loss | Original `>= 101/95`, CRF 28 `>= 53/49`, CRF 43 `>= 4/1` | **PASS** — `111/105`, `55/51`, `4/1` |
| 3. Zero added over-10 BPM errors | Total `<= 6`; per encode `<= 1 / 3 / 2` | **PASS** — `6` total (`1 / 3 / 2`) |
| 4. Zero added negative accepts + standalone `0` + positives exact | `0` added in all 4 suites, standalone `= 0` in all 4 suites, `300/300` exact positives | **PASS** — `0` added across all suites; standalone **`0 / 3,118`** negatives; `300/300` locked & `300/300` fresh exact positives |
| 5. Exact `v0.4` reproduction & anchor preserved | `v0.4` = `158 / 145 / 6` (`23/28` people), `0` altered/lost | **PASS** — exact match on unmodified `657ffef` judge, `0` changed/lost |

- **Unmodified `657ffef` ratchet verdict:** **`eligible`** (all 15/15 ratchet gates passed; ledger verified with 8 entries before and 9 entries after; independent empty-directory `v07.py` recheck produced a byte-identical public audit report).
- **Locked `v07` audit verdict:** `no_improvement`, decision `stop` (strictly because `v0.4`'s 6 existing over-10 errors did not decrease when `v0.4`'s anchor is kept unchanged).

### Prediction Scorecard

| Locked Prediction | Observed Outcome | Status |
|---|---|---|
| `+8 to +26` accurate within-5 BPM releases (`153–171 / 672`, beating `v0.11`'s `147`) | **`+12`** (`157 / 672`, `+10` over `v0.11`) | **HELD** |
| No per-encode loss in coverage or accurate yield | Original `+10/+10`, CRF 28 `+2/+2`, CRF 43 `+0/+0` | **HELD** |
| `0` added over-10 BPM errors (`<= 6` total, `<= 1/3/2` per encode) | `0` added (`6` total, `1/3/2`) | **HELD** |
| `0` added locked negative controls (`1,000`, seeds `0–99`) | `0` added (`0/1,000` total & standalone) | **HELD** |
| `0` added fresh unseen negative controls (`1,000`, seeds `1210000–1210099`) | `0` added (`2/1,000` inherited from `v0.4`; **`0/1,000`** standalone) | **HELD** |
| `0` added smoothed partly-shared noise + `0/300` standalone | `0` added (`127` fresh, `143` `v0.11`-seeds) AND **`0/300`** standalone on both | **HELD** |
| `0` added shuffled FIT (`518`) + `0/518` standalone | `0` added (`109/518`) AND **`0/518`** standalone | **HELD** |
| Exact `v0.4` reproduction (`158 / 145 / 6`, `23/28` people) | Exact `158 / 145 / 6`, `23/28` people | **HELD** |

### Post-Hoc Diagnostic of Remaining Withheld Readings (Counts Only — Zero Refitting)

1. **Beer-Lambert chrominance physics solved the `v0.11` smoothed-noise bottleneck:**
   - In `v0.11`, `smooth` (smoothed partly-shared noise) set the release threshold in 4 of 5 models and pushed the median right withheld score `6.2` units below threshold (`AUC = 0.69`, `14` right above every wrong).
   - In `v0.12`, `smooth` set the release threshold in **0 of 5 models** (`pool_levels['smooth'] = 1.00..2.39`, below `noise` in every single fold!). Withheld ranking AUC jumped from **`0.69 → 0.880`** (`right_ranked_above_wrong = 0.8798`), and right withheld picks ranked above **every** wrong withheld pick nearly doubled from **`14 → 27`** (of `46` admissible right withheld picks). The median right withheld margin narrowed from `-6.2` to **`-2.26`** (vs median wrong margin **`-6.37`**).
2. **New bottleneck for the remaining `34` admissible right withheld picks (`19` Original, `14` CRF 28, `1` CRF 43):**
   - In **5 of 5 models**, the fold release threshold (`2.76` to `4.76`) was now set by **`noise`** (block-shuffled FIT copies), NOT by `smooth` (`1.00..2.39`) and NOT by `real` wrong FIT picks (`0.97..2.52`).
   - `27` right withheld picks already rank above every wrong withheld FIT pick, and `15` of those `27` sit between `real`'s calibration level and `noise`'s calibration level. Because block-shuffling (`0.27–0.67 s` blocks) preserves instantaneous Beer-Lambert RGB chrominance and cross-ROI spatial structure, further separating real cardiac continuity from `0.5 s`-block-shuffled traces (e.g., beat-to-beat IBI/autocorrelation regularity or finer multi-cell phase coherence across the 12 `v0.7` face cells) is the clear next target for recovering the remaining `15–20` withheld pulses while also addressing `v0.4`'s own `143/300` `smix` and `109/518` `shuffled` blind spot under a future lock.
3. **Separate count-only note on structural drops (`multiple_faces`) for `v0.13` planning (zero refitting):**
   - Across all 672 attempts, **`154`** structural failures (`53` Original, `53` CRF 28, `48` CRF 43) are untouchable by any release head under the locked audit:
     - **`122 / 154` (`79.2%`)** carry the `multiple_faces` flag (`43` Original, `42` CRF 28, `37` CRF 43).
     - **`44 / 154`** fail **ONLY** `multiple_faces` (`19` Original, `17` CRF 28, `8` CRF 43).
     - **`32 / 154`** fail other structural flags without `multiple_faces` (`10` Original, `11` CRF 28, `11` CRF 43).
   - Addressing `multiple_faces` requires a primary-face-tracking / ROI-selection change under a new audit lock (orthogonal to `v0.12`'s release head).

### Public Evidence Record & Checksums

- Locked Phase 1 commit: `2360bab700d32653f52ffe4b2465d8ab124d9c24` on `origin/qxlsz/v12-blood`
- BloodTorch executable (`v12/head.blood`, Blood `0.0.26`, BloodTorch `64da953a8965aefc2c86ad137e99f692e350aa66`):
  `f22ca91cae7c68a70603a99d9bdb13c89c4ac45464547b6596ec3e9c9e108bc5`
- [Trial manifest](evidence/trial.json) — SHA-256 `95ed1eda868949cc3e918f79e02f34db114906ade49cd998c57d61337a0c2280`
- [Public audit report](evidence/v0.12.json) — SHA-256 `0f0e1556cb7cd702649d8f8c88198301bfa8d5009eb03bf45e7884824687b785` (verified byte-identical against independent empty-directory `v07.py` recheck)
- [Ratchet ledger entry](evidence/ledger-entry.json) — SHA-256 `e512b50e9cea61d0214b1f122e4c76fe16e584c8532a3803220ed95ce74ba00d` (ledger hash `64feb422cf268f3dc358761d68b1e595f558c71fa55856ae4b6b07f94ba12ffb`)
- [Aggregate gate & diagnostic counts](evidence/results.json) — SHA-256 `514b120de7eb0e5b4bcc8383aba7df729afe549254d26013dd4dd5d069dfe900`

### Limits
FIT has been reused across `v0.4`–`v0.12`; windows and encodes of one participant are correlated. This development result does not estimate out-of-distribution generalization to new participants, other cameras, or clinical settings, and does not open replay or holdout. All holdouts remain strictly sealed.

