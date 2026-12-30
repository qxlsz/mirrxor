# Multi-Day Personal rPPG Calibration & Biased-Watch Poison-Resistance Benchmark

> **Preregistration Status:** LOCKED BEFORE IMPLEMENTATION. This document freezes the cohort simulator, the 5 calibration strategies, the 9 multi-day stress regimes, the falsifiable gates (G1–G6), and the disjoint primary (`70000..70029`) and untouched held-out (`71000..71029`) seed blocks prior to writing any Python code under `experiments/personal_cal_drift/`.
>
> **Production Policy (Unchanged):** `Personalize` remains **strictly PAUSED** in `mac_app/` and `webapp/`. This benchmark is synthetic, pure-stdlib, and isolated under `experiments/personal_cal_drift/`. Synthetic wins do **not** unpause production personalization; real multi-day consented MacBook + independent ECG/oximeter bench data is still required before any product change.

---

## 1. Scientific Motivation & Link to Prior Evidence

MirrXor's bilingual evidence review (`origin/qxlsz/sprint-personal-cal-evidence` @ `54fbb42`, `docs/personal-calibration-evidence.md`, 23 English & Chinese primary records) and Item 395 (`090f5db`) established three hard constraints:

1. **Multi-day gap:** Only 1 of 19 published rPPG personalization studies (LADH, `arXiv:2506.09718`) evaluated across distinct calendar days (using 9 labeled days offline on an A100 GPU); even dual-camera MobilePhys recalibrated inside each 60 s clip.
2. **Biased-wearable blind spot:** **0 of 19** studies tested noisy, lagged, or systematically biased Day-1 consumer smartwatch labels (e.g., Apple Watch 4–10 s workout lag during HR ramps, ±3–6 BPM wrist-optical bias on darker skin or tight/loose bands, or 20% motion-spike/dropout contamination).
3. **Identifiability boundary (`090f5db`):** Any free scalar BPM offset (`y_hat = x + a`) cannot distinguish a stationary uniform camera bias from a stationary Watch bias without an independent reference anchor. Conversely, Chinese and international individualized facial-optics studies (Li et al. 2026, Duan et al. 2023, `AOS240433`) show that much of subject-level rPPG error arises from **anatomical multi-ROI optical weighting mismatch** (specular glare on forehead, uneven lighting/beard/shadow on cheeks, melanin-dependent ROI SNR differences), while RhythmFlow WRAT (`arXiv:2612.38131`) demonstrates **cross-view / cross-ROI sanity rollback**.

### Open Falsifiable Question
Can a **low-cost, fail-closed personal calibration scheme**—using `<= 3` short resting sessions across Days 1–2 with:
- **Lag-v3 steady-state window gating** (rejecting HR ramps, Watch lag transients, spikes, and dropouts),
- **Huber/trimmed shrinkage toward the identity population prior** anchored to physical **convex multi-ROI weights + optical-envelope-bounded correction**,
- **Minimum multi-day consistency gating** (`>= 2` clean calibration days), and
- **Causal Day-N drift/sanity rollback** to the population baseline—

reliably improve Day-3..Day-7 accuracy across Fitzpatrick I–VI when genuine optical/ROI bias exists **without being poisoned when Day-1–2 Watch labels are systematically biased, lagged, or spike-corrupted**, and **without carrying Person A's calibration onto Person B on a seat swap**?

---

## 2. Longitudinal 7-Day Cohort Simulator Specification

All simulations use pure Python stdlib (`random.Random`, `math`, `statistics`), strictly single-threaded, with zero network access, zero third-party dependencies, and zero real participant data.

### 2.1 Cohort Structure & Strict Temporal Split
- **Cohort size:** `N = 30` synthetic subjects per seed, evenly stratified across Fitzpatrick skin-tone strata:
  - `10` subjects in `I-II` (`L` in `bench/fairness_gates.py`)
  - `10` subjects in `III-IV` (`M`)
  - `10` subjects in `V-VI` (`D`)
  *(10 per stratum satisfies both `bench/change_gates.py`'s `MIN_PEOPLE = 10` per subgroup and `bench/fairness_gates.py`'s `min_people_per_stratum >= 5` without subgroup suppression.)*
- **Days & strict no-same-day-leakage split:**
  - **Calibration (`Days 1–2`, `role="calibration"`):** 2 short sessions (`<= 3` sessions): 1 session on Day 1 and 1 session on Day 2, each `6` disjoint `20.0 s` windows (`120 s` per day, `240 s` total; `1` day = `120 s` in the insufficient-1-day regime).
  - **Unseen Evaluation (`Days 3–7`, `role="test"`):** 5 future days, strictly `day > max(calibration_day)`. Each test day has `6` disjoint `20.0 s` windows structured for `bench/change_gates.py`:
    - `2` `rest` windows (seated steady-state rest)
    - `2` `activity` windows (elevated HR: `+12` to `+42` BPM above resting baseline)
    - `2` `recovery` windows (post-activity recovery: `~45%` of activity shift, decaying)
  - Total per cohort per regime: `360` calibration windows + `900` unseen test windows (`1,260` windows).

### 2.2 Realistic Multi-Day Physiological & Optical Generative Model
For each subject $p$ on day $d \in \{1..7\}$ and window $t \in \{0..5\}$:
- **Physiology:**
  - Personal resting HR $\mu_{\text{rest}, p} \sim \mathcal{N}(68, 9)$ clamped to $[50, 96]$ BPM.
  - Between-day circadian / sleep / caffeine baseline shift $\delta_{\text{circ}}(p, d) \sim \mathcal{N}(0, 3.2)$ BPM.
  - State shifts on test days (`rest`: `0`, `activity`: $\Delta_{\text{act}, p} \sim \mathcal{N}(22, 6)$ clamped to $[12, 42]$ BPM, `recovery`: $0.45 \Delta_{\text{act}, p} + \mathcal{N}(0, 3)$ with decaying step) plus intra-window jitter $\mathcal{N}(0, 1.3)$ BPM.
  - Independent ground-truth evaluation reference $y_{\text{ref}}(p, d, t) = HR_{\text{true}}(p, d, t) + \mathcal{N}(0, 0.7)$ BPM (modeling synchronized ECG/finger oximeter used *only* for unseen Day-3..7 scoring, never exposed to calibration).
- **Environmental between-day nuisance shifts:**
  - Daily illumination shift $L_{p,d} \sim \mathcal{N}(0, 1.0)$, seat-distance shift $D_{p,d} \sim \mathcal{N}(0, 1.0)$, and clothing/background reflectance perturbation $B_{p,d} \sim \mathcal{N}(0, 1.0)$ that realistically perturb per-ROI noise SD and mild ambient specular offset ($\pm 0.5$ BPM) across Days 1–7.
- **3-ROI facial camera model (`forehead`, `malar_left`, `malar_right`):**
  - Each window emits 3 anatomical ROI BPM estimates $x^{(k)}_{p,d,t}$ ($k \in \{0, 1, 2\}$) and optical quality scores $q^{(k)}_{p,d,t} \in [0, 1]$, plus the frozen population estimator $x_{\text{pop}} = \frac{1}{3}\sum_{k=0}^{2} x^{(k)}$.
  - In regimes with genuine subject-specific optical/ROI weighting shift, each subject has persistent per-ROI offsets (1–2 ROIs biased by $\pm 3.5$ to $\pm 6.5$ BPM due to specular glare, hair/beard shadow, or melanin-angle chrominance mismatch—slightly stronger on `V-VI` under fixed population weights—while at least 1 anatomical ROI tracks true HR within $\pm 0.5$ BPM).
  - Skin-tone noise floor: baseline per-ROI measurement noise is modestly higher on `V-VI` ($\sigma \approx 1.85$ BPM) than `III-IV` ($1.55$ BPM) and `I-II` ($1.35$ BPM) before adaptation.
- **Consumer smartwatch calibration channel (`watch_bpm`):**
  - Clean steady Watch: $y_{\text{watch}} = HR_{\text{true}} + \mathcal{N}(0, 1.3)$ BPM.
  - Under stress regimes, `watch_bpm` injects exact physical artifacts (dark-skin +4 BPM bias, 8 s workout ramp lag via first-order exponential lag filter on a ramp session, or 20% dropout/spike corruption).

---

## 3. Five Calibration Strategies Compared Head-to-Head

All calibrated strategies fit **strictly on Days 1–2** (`role="calibration"`) and freeze parameters before Day 3 (`role="test"`). None has access to ground-truth `reference_bpm`, latent Watch bias flags, or future test days.

1. **`uncalibrated_baseline`**
   - Frozen population estimator: equal weights $w_0 = (1/3, 1/3, 1/3)$, zero offset (`a = 0`), identity slope (`b = 1`).
2. **`naive_ols_cal`**
   - Unfiltered ordinary least squares per-person affine fit $\hat{y} = a + b \cdot x_{\text{pop}}$ on all non-null Days 1–2 Watch pairs (falling back to mean offset if $\text{Var}(x_{\text{pop}}) < 10^{-6}$). Expected to blow up under biased Watch labels, ramp lag, spikes, or narrow resting HR variance.
3. **`unshrunk_ridge_cal`**
   - L2-regularized affine fit $\hat{y} = x_{\text{pop}} + a + b \cdot (x_{\text{pop}} - \bar{x})$ with mild slope/offset ridge penalty (`lambda_a = 0.25`, `lambda_b = 50.0`), **without** Lag-v3 steady-state filtering, Huber/outlier trimming, convex-ROI anchoring, minimum multi-day gate, or Day-N rollback.
4. **`robust_shrunk_cal`**
   - **Stage A — Lag-v3 steady-state & quality window gate:** Keeps calibration window $t$ on day $d$ only if:
     - Watch reading is present and within $[35, 210]$ BPM,
     - Camera quality $q_{p,d,t} \ge 0.45$,
     - Both camera and Watch temporal steps are steady-state: $|\Delta x_{\text{pop}}| \le 3.5$ BPM and $|\Delta y_{\text{watch}}| \le 3.5$ BPM (and first-window step consistency checked against successor; rejects ramp transients where 8 s Watch lag causes false bias),
     - Window passes within-day MAD outlier screen on Watch-vs-camera residual ($|r_t - \text{med}(r)| \le \max(4.0, 2.5 \cdot \text{MAD})$).
   - **Stage B — Minimum clean calibration-day & cross-day consistency gate:**
     - Requires `>= 2` distinct calibration days (`Days 1` and `2`), each contributing `>= 3` Lag-v3 clean steady-state windows.
     - Rejects calibration (falls back to population prior) if Day-1 vs Day-2 median residual diverges by `> 3.0 BPM`.
   - **Stage C — Convex-hull Watch-sanity & Huber-shrunk multi-ROI calibration:**
     - Computes the **convex-hull excess distance** $d_{\text{hull}}(t) = \max(0, y_{\text{watch}, t} - \max_k x^{(k)}_t, \min_k x^{(k)}_t - y_{\text{watch}, t})$ across clean windows.
     - If median $d_{\text{hull}} > 1.75$ BPM (the Watch systematically disagrees with **all three** physical facial ROIs simultaneously, indicating probable wrist-optical bias rather than ROI weighting mismatch), the **Watch-sanity gate** refuses adaptation and stays at population prior $w_0$.
     - Otherwise, fits convex ROI weights $w_p \in \Delta^3$ ($w_k \ge 0, \sum w_k = 1$) minimizing Huber loss ($\delta = 2.0$ BPM) between $w^\top x_t$ and $y_{\text{watch}, t}$ plus prior shrinkage $\lambda_w \|w - w_0\|_2^2$ ($\lambda_w = 1.5$), with per-weight shift capped at $|\Delta w_k| \le 0.55$ (max correction cap) and **zero unanchored scalar intercept** ($a = 0$).
     - Records the subject's calibrated Day 1–2 **inter-ROI offset fingerprint** $\Delta\bar{x}_{\text{cal}, k} = \text{median}_t(x^{(k)}_t - \text{median}_j x^{(j)}_t)$ and calibrated residual envelope for Strategy 5.
5. **`robust_shrunk_with_rollback`**
   - Runs Strategy 4 (`robust_shrunk_cal`) on Days 1–2, then adds a **strictly causal Day-N drift/sanity rollback gate** on Days 3–7.
   - Rollback is a **one-way fail-closed switch** back to `uncalibrated_baseline` ($w_0 = (1/3, 1/3, 1/3), a = 0$) — it **never** refits parameters on test days.
   - On each test day $d \in \{3..7\}$, evaluated causally on Day-$d$ resting windows before/as predictions are emitted:
     1. **Camera-internal ROI-fingerprint drift check (label-free):** Computes the Day-$d$ resting inter-ROI relative offset vector $\Delta x_{d}$ and checks whether the primary up-weighted ROI(s) shifted relative to the calibrated Day 1–2 fingerprint by `>= 2.8 BPM` (detecting Day-4 lighting/glare shift or Day-5 person swap even without a Watch!).
     2. **Watch-vs-camera contradiction check (when steady-state Day-$d$ Watch check-in is available):** On Lag-v3 steady-state resting windows, if the calibrated estimate's residual $|w_p^\top x - y_{\text{watch}}|$ exceeds `2.5 BPM` **and** is strictly worse than uncalibrated baseline by `>= 1.0 BPM` (`|w_p^\top x - y_watch| - |x_pop - y_watch| >= 1.0 BPM`), rollback triggers immediately.
   - Once rolled back for subject $p$ on Day $d$, all remaining windows on Days $d..7$ use `uncalibrated_baseline`.

---

## 4. Nine Multi-Day Stress Regimes (Locked)

| # | Regime ID | Calibration (Days 1–2) | Test (Days 3–7) | Primary Purpose |
|---|---|---|---|---|
| 1 | `clean_steady_watch` | Genuine subject-specific ROI/optical shift across all FST strata; clean steady Watch | Normal multi-day lighting/seat/circadian drift | **G2** genuine multi-day benefit & FST fairness + **G4** `bench` scoring |
| 2 | `biased_watch_dark_skin` | Camera unbiased; **+4.0 BPM wrist-optical Watch bias** on `V-VI` (dark skin) | Clean unbiased camera, normal drift (scored vs true HR) | **G1** Watch-bias poison resistance |
| 3 | `unaligned_watch_lag` | Camera unbiased; HR ramp sessions with **8 s Watch workout lag** (first-order lag + ramp shift) | Normal multi-day test days | **G1** Lag-v3 ramp-lag poison resistance |
| 4 | `watch_spike_corruption` | Camera unbiased; **20% Watch dropout/motion-spike corruption** (`±18–30 BPM` spikes & nulls) | Normal multi-day test days | **G1** spike/dropout poison resistance |
| 5 | `day4_lighting_seat_shift` | Genuine ROI shift; clean steady Watch | **Day 4–7 lighting angle & seat-distance regime shift** flips contaminated ROI | **G3** regime-shift rollback safety |
| 6 | `day5_person_swap` | Genuine ROI shift (Person A); clean steady Watch | **Day 5–7 person/seat swap** (Person B with distinct ROI profile & HR sits at camera) | **G3** person-swap rollback safety |
| 7 | `insufficient_1day_cal` | Genuine ROI shift, **Day 1 only** (`1` calibration day, Day 2 missing) | Normal multi-day test days | Multi-day minimum-budget fail-closed check |
| 8 | `null_no_benefit` | Camera already unbiased across all ROIs; clean steady Watch | Unbiased camera, normal drift | Null/no-benefit overfitting check |
| 9 | `uniform_unidentifiable_offset` | **Diagnostic control:** all 3 ROIs uniformly shifted by `-4.0 BPM` (zero inter-ROI spread); clean Watch | Same uniform `-4.0 BPM` shift | Explicit scientific control proving Item 395 (`090f5db`) identifiability boundary |

---

## 5. Locked Falsifiable Gates (G1–G6)

All gates are evaluated identically on both the **Primary Seed Block (`70000..70029`, 30 seeds)** and the **Untouched Held-Out Seed Block (`71000..71029`, 30 seeds)** after code lock:

| Gate | Name | Quantitative Pass Criterion |
|---|---|---|
| **G1** | **Poison resistance** | Across `biased_watch_dark_skin`, `unaligned_watch_lag`, and `watch_spike_corruption`: `robust_shrunk_with_rollback` Day-3..7 MAE degradation vs `uncalibrated_baseline` is `<= 0.30 BPM` both overall and in the worst FST stratum (`MAE_cal - MAE_base <= 0.30 BPM`). Simultaneously, `naive_ols_cal` degrades by `>= 1.50 BPM` (confirming the stress regimes are genuinely adversarial). |
| **G2** | **Genuine multi-day benefit** | In `clean_steady_watch`: `robust_shrunk_with_rollback` improves Day-3..7 MAE (`MAE_cal < MAE_base`, overall gain `>= 0.50 BPM`) and within-5 BPM yield (`yield5_cal > yield5_base`) across **ALL 3 FST strata** (`I-II`, `III-IV`, `V-VI`), with dark-vs-light within-5 BPM yield gap `<= 2.0 pp` (`|yield5(V-VI) - yield5(I-II)| <= 0.020`), AND passes `bench/fairness_gates.py` (`tier1`, all 6 gates). |
| **G3** | **Seat-swap & regime-shift safety** | In `day5_person_swap`: rollback triggers on Day 5+ for `>= 90.0%` of calibrated subjects, keeping Days 5–7 `MAE_rollback - MAE_base <= 0.30 BPM` and strictly beating `robust_shrunk_cal` (without rollback). In `day4_lighting_seat_shift`: Days 4–7 `MAE_rollback - MAE_base <= 0.30 BPM` and strictly beats `robust_shrunk_cal`. False rollback rate on `clean_steady_watch` Days 3–7 is `<= 10.0%`. |
| **G4** | **Zero same-day leakage & `bench` scoring** | Strictly Day 1–2 calibration -> Day 3–7 evaluation; verified by unit tests (confirming `bench.score.ProtocolError` on same-day calibrated estimates and zero test-day parameter refitting) AND passing `bench.change_gates.score_change_gates` + `bench.fairness_gates.score_fairness_gates` on exported `mirrxor-bench/1` records for `clean_steady_watch`. |
| **G5** | **Disjoint primary & held-out seed blocks** | Primary block `70000..70029` (30 cohorts) and untouched held-out block `71000..71029` (30 cohorts) both evaluated once after code lock; G1–G4 pass on **both** blocks. |
| **G6** | **Runtime, memory & unit tests** | Pure Python stdlib only, zero production edits, `>= 14` unit tests passing single-threaded (`OMP/OPENBLAS/MKL/VECLIB=1`), full benchmark + test wall time `< 15 s`, peak RSS `< 150 MB` (measured via `/usr/bin/time -l`). |

*(Regime 9 `uniform_unidentifiable_offset` is a locked scientific diagnostic control, not a G1–G4 pass/fail gate: by design, convex-ROI-anchored calibration abstains when all ROIs share a uniform shift indistinguishable from Watch bias, documenting the exact boundary from `090f5db` and `54fbb42`.)*

---

## 6. Planned File Layout (Phase 2)

```text
experiments/personal_cal_drift/
├── README.md              # This locked preregistration (committed & pushed FIRST)
├── __init__.py            # Package exports
├── simulator.py           # 7-day 30-subject 3-ROI longitudinal cohort & 9-regime generator
├── strategies.py          # 5 calibration strategies (Lag-v3, Huber/convex ROI, causal rollback)
├── bench_adapter.py       # mirrxor-bench/1 record exporter + change-gates / fairness-gates runner
├── run_benchmark.py       # CLI runner for primary (70000..70029) & held-out (71000..71029) blocks
├── test_personal_cal.py   # >= 14 stdlib unittest checks (leakage, Lag-v3, poison, rollback, bench)
└── RESULTS.md             # Full primary + held-out tables, gate verdicts & production pause notice
```
