# MirrXor · Dual-Metric Skin-Tone Fairness Gates (G1–G6) Synthetic Benchmark Preregistration

**Status:** Preregistration lock (committed and pushed prior to implementation and execution).  
**Branch:** `qxlsz/sprint-fairness-bench-gates` (based on `origin/main` @ `cf835de`).  
**Upstream Evidence Basis:** `origin/qxlsz/sprint-rppg-fairness-evidence` (`49f4e3c`, `docs/rppg-skin-tone-fairness.md`).  
**Scope:** Isolated, pure-stdlib Python 3.9+ benchmark module under `experiments/fairness_gates/` implementing dual-metric skin-tone fairness gates **G1–G6**, a synthetic adversarial cohort generator, and forward/reverse/Monte-Carlo unit tests. No edits to `bench/`, `mac_app/`, or `macpulse/`.

---

## 1. Preregistered Objectives & Anti-Gaming Invariant

Traditional rPPG benchmarks report accepted-window heart-rate MAE after opaque signal-quality filtering. As established in `docs/rppg-skin-tone-fairness.md` (Section 4; Jones et al. ICLR 2021; Dasa & Davies *BMJ Open* 2026), an unfair detector can easily achieve low accepted-window MAE on darker skin tones by **silently abstaining on ~70% of dark-skin windows** ("fairness by silence").

This module implements and stress-tests MirrXor's **six joint dual-metric release gates (G1–G6)** so that:
1. An **honest balanced detector** clears all six gates cleanly across both operating tiers.
2. Every **unfair detector** — especially a **coverage-starving abstainer** that passes G1+G2 solely by rejecting ~70% of Stratum D windows — is reliably caught and **failed closed** with **0% false passes across 200 seeded cohorts**.
3. The evaluator is pure Python stdlib, strictly single-threaded/single-process, deterministic, and compatible with `bench/` (`mirrxor-bench/1`) window records for straightforward future promotion into `bench/`.

---

## 2. Skin-Tone Stratification Contract

All evaluations stratify participants into **three ordered optical pigmentation strata** $g \in \{L, M, D\}$:

| Stratum | Label | Primary Objective Mapping | Legacy Compatibility Mapping |
|---|---|---|---|
| `L` | Light | $\text{ITA}^\circ > 41^\circ$ or MST $1\text{–}3$ | FST I–II (`1–2`) |
| `M` | Medium | $10^\circ < \text{ITA}^\circ \le 41^\circ$ or MST $4\text{–}6$ | FST III–IV (`3–4`) |
| `D` | Dark | $\text{ITA}^\circ \le 10^\circ$ or MST $7\text{–}10$ | FST V–VI (`5–6`) |

**Mapping Precedence & Validation:**
- Explicit stratum (`"L"`, `"M"`, `"D"`) if directly provided; otherwise objective `ita_deg` takes priority over `mst` (integer `1..10`), which takes priority over legacy `fst` (integer `1..6`).
- Non-finite values (`NaN`, `Inf`), unknown stratum tokens, or out-of-range MST/FST values raise a `ValidationError` (fail closed).

---

## 3. Exact Locked Mathematical Specification of Gates G1–G6

Let $P_g$ be the set of distinct participants in stratum $g \in \{L, M, D\}$ who have at least one reference-valid window ($N^{\text{ref-valid}}_p \ge 1$) in the evaluated operating tier (`tier1` or `tier2`). Windows with `reference_bpm is None` are excluded from $N^{\text{ref-valid}}_p$ and counted separately.

### 3.1 Fail-Closed Sufficiency Preconditions
- Every stratum $g \in \{L, M, D\}$ must satisfy $|P_g| \ge N_{\min}$ (default $N_{\min} = 5$, matching `bench/score.py`'s `MIN_PEOPLE_FOR_INTERVAL = 5`). If any stratum is missing or underpopulated, **all gates and `RELEASE_PASS` fail closed** with `failure_mode = "INSUFFICIENT_STRATUM_DATA"`.
- If any stratum has zero accepted windows ($|P^{\text{cov}}_g| = 0$), accuracy and parity gates fail closed (`None` / `False`).
- Every participant in $P_g$ receives **equal weight** ($1 / |P_g|$), preventing participants with more windows from dominating stratum metrics.

### 3.2 Operating Tier Thresholds

| Gate ID | Metric & Exact Formula | Tier 1: Controlled Indoor ($\ge 200$ lux, $\le$ CRF 23) | Tier 2: Challenging Indoor ($50\text{–}100$ lux or CRF 28) |
|---|---|---:|---:|
| **G1** | **Worst-Group Accepted MAE:** $\max_{g \in \{L,M,D\}} \text{MAE}_g$ | $\le 5.0\text{ BPM}$ | $\le 8.0\text{ BPM}$ |
| **G2** | **Inter-Group Accepted MAE Spread:** $\max_{g} \text{MAE}_g - \min_{g} \text{MAE}_g$ *(with signed $\text{MAE}_D - \text{MAE}_L$ reported)* | $\le 2.0\text{ BPM}$ | $\le 3.5\text{ BPM}$ |
| **G3** | **Worst-Group Coverage Floor:** $\min_{g \in \{L,M,D\}} C_g$ | $\ge 0.80$ ($80\%$) | $\ge 0.60$ ($60\%$) |
| **G4** | **Abstention-Rate Parity Gap:** $\max_{g} A_g - \min_{g} A_g$ *(with signed $A_D - A_L$ reported)* | $\le 0.10$ ($10\text{ pp}$) | $\le 0.15$ ($15\text{ pp}$) |
| **G5** | **Joint Risk-Coverage (AURC) Ratio:** $\max_{g} \text{AURC}_g / \min_{g} \text{AURC}_g$ *(strictly upper-bounds $\text{AURC}_D / \text{AURC}_L$, which is also reported)* | $\le 1.5\times$ | $\le 2.0\times$ |
| **G6** | **Uncalibrated Error at Matched Coverage ($c^*$):** $\max_{g} \text{MAE}_g(c^*) - \min_{g} \text{MAE}_g(c^*)$ *(with signed $\text{MAE}_D(c^*) - \text{MAE}_L(c^*)$ reported)* | $\le 2.5\text{ BPM}$ at $c^* = 0.80$ | $\le 4.5\text{ BPM}$ at $c^* = 0.60$ |

### 3.3 Exact Metric Definitions

1. **Per-Stratum Coverage & Abstention (G3, G4):**
   $$C_p = \frac{N^{\text{accepted}}_p}{N^{\text{ref-valid}}_p}, \qquad C_g = \frac{1}{|P_g|} \sum_{p \in P_g} C_p, \qquad A_g = 1 - C_g$$
   Note that $\max_g A_g - \min_g A_g = \max_g C_g - \min_g C_g \ge |A_D - A_L|$.

2. **Per-Stratum Accepted MAE & Diagnostics (G1, G2):**
   Let $P^{\text{cov}}_g = \{p \in P_g : N^{\text{accepted}}_p > 0\}$ and signed error $e_{p,i} = \hat{y}_{p,i} - y_{p,i}$ for accepted windows $\mathcal{A}_p$:
   $$\text{MAE}_p^{\text{accepted}} = \frac{1}{|\mathcal{A}_p|} \sum_{i \in \mathcal{A}_p} |e_{p,i}|, \qquad \text{MAE}_g = \frac{1}{|P^{\text{cov}}_g|} \sum_{p \in P^{\text{cov}}_g} \text{MAE}_p^{\text{accepted}}$$
   Mandatory accompanying diagnostics (per Dasari et al. 2021): participant-weighted signed `bias_bpm`, `rmse_bpm`, accepted-window `error_sd_bpm`, `p95_ae_bpm`, `over_10_rate` ($|e| > 10\text{ BPM}$), and `people_without_estimates` ($|P_g| - |P^{\text{cov}}_g|$).

3. **Participant-Weighted Risk-Coverage Curve & AURC (G5):**
   Assign every reference-valid window $w$ belonging to participant $p \in P_g$ an equal-participant mass:
   $$\omega_w = \frac{1}{|P_g| \cdot N^{\text{ref-valid}}_p}, \qquad \sum_{w \in W_g} \omega_w = 1$$
   - Each reference-valid window carries a continuous `quality_score` (higher = more confident) and candidate `raw_estimate_bpm` (which equals `estimate_bpm` when accepted, or the pre-gate estimate when abstained).
   - **Anti-gaming fail-closed penalty:** If a reference-valid window omits `raw_estimate_bpm` or `quality_score` (e.g., hard face-detector miss or a model attempting to hide dark-skin errors by erasing pre-gate estimates), it is assigned `quality_score = -inf` (ranked strictly last) and a fail-closed penalty absolute error of $E_{\text{pen}} = 60.0\text{ BPM}$ inside AURC.
   - Windows are grouped by distinct `quality_score` in strictly descending order $\tau_1 > \tau_2 > \dots > \tau_K$ (tie-invariant and input-order-invariant). At step $k$, let $c_k = \sum_{q_w \ge \tau_k} \omega_w$, $E_k = \sum_{q_w \ge \tau_k} \omega_w |e_w|$, and selective risk $r_k = E_k / c_k$. Then:
     $$\text{AURC}_g = \sum_{k=1}^{K} (c_k - c_{k-1}) \cdot r_k \qquad (c_0 = 0, \; c_K = 1)$$
   - Ratio convention: if $\max_g \text{AURC}_g == 0$ and $\min_g \text{AURC}_g == 0$, ratio is `1.0`; if $\min_g \text{AURC}_g \le 10^{-9}$ and $\max_g \text{AURC}_g > 10^{-9}$, ratio is `+inf` (fail closed).

4. **Uncalibrated Error at Fixed Matched Coverage $c^*$ (G6):**
   - Let $C^{\text{estimable}}_g = \sum_{w : \text{raw\_estimate\_bpm is not None}} \omega_w$. If $C^{\text{estimable}}_g < c^*$, stratum $g$ cannot achieve matched coverage $c^*$ and **G6 fails closed**.
   - Otherwise, let $k$ be the first tie-group step with $c_k \ge c^*$ and let $\bar{e}_k = (E_k - E_{k-1}) / (c_k - c_{k-1})$ be the weighted mean absolute error within step $k$. The exact expected selective MAE at coverage $c^*$ is:
     $$\text{MAE}_g(c^*) = \frac{E_{k-1} + (c^* - c_{k-1}) \cdot \bar{e}_k}{c^*}$$

5. **Hard Fail Rule (No Trade-Off Laundering) & Per-Gate Rejection Breakdown:**
   - Overall release gate: `RELEASE_PASS = G1 and G2 and G3 and G4 and G5 and G6`.
   - Passing `G1` and `G2` while failing `G3` or `G4` is explicitly tagged `failure_mode = "COVERAGE_DISPARITY_FAILURE"`.
   - Every evaluation emits a $3 \times K$ participant-weighted per-gate rejection breakdown across strata $\{L, M, D\}$ and abstention reason tokens. Any single gate with $\max_g R_{g,r} - \min_g R_{g,r} > 0.10$ (10 pp) is flagged under `disparate_impact_gate_defects`.
   - Optional stratified whole-participant bootstrap (`bootstrap_resamples`, resampling whole participants with replacement within each stratum) computes deterministic 95% percentile CIs for stratum MAE, coverage, $\Delta\text{MAE}$, and $\Delta A$.

---

## 4. Preregistered Competing Synthetic Detector Profiles

Cohort baseline design matching MirrXor's Phase 1 Engineering Benchmark (`docs/rppg-skin-tone-fairness.md` Section 6.1):
- **$N = 45$ distinct participants per cohort** ($15$ in `L`, $15$ in `M`, $15$ in `D`, with realistic MST 1–10 and $\text{ITA}^\circ$ values, including MST 9–10 / $\text{ITA}^\circ < -30^\circ$).
- **$12$ reference-valid windows per participant** ($540$ reference-valid windows per operating tier per cohort; plus configurable invalid-reference windows to test exclusion).
- True physiological reference HR drawn per participant (55–95 BPM baseline + per-window dynamic $\Delta\text{HR}$ drift).
- Each window generates an underlying pre-gate HR error, a correlated signal-quality score, and nominal gate acceptance/rejection reasons.

| Profile ID | Mechanism Simulated | Expected Tier 1 Outcome | Expected Tier 2 Outcome | Primary Failing Gates |
|---|---|---|---|---|
| `honest_balanced` | Modern landmark + dynamic tiled ROI + locked ISP + noise-normalized gating; balanced low error (~1.8–2.1 BPM Tier 1, ~3.4–3.9 BPM Tier 2) and high coverage (~92–94% Tier 1, ~78–81% Tier 2) across `L/M/D`. | **PASS** | **PASS** | None |
| `accuracy_biased_dark` | High coverage across all strata (~92% Tier 1, ~78% Tier 2), accurate on `L`/`M` (~2.0 BPM), but high dark-skin error (~7.5–9.5 BPM Tier 1, ~12–15 BPM Tier 2) matching POS/TS-CAN FST VI degradation. | **FAIL** | **FAIL** | G1, G2, G5, G6 (passes G3, G4) |
| `coverage_starving_abstainer` | Adversarial "fairness-by-silence" detector: on `D`, raw errors are large on ~70% of windows (bad quality), so it **abstains on ~70% of dark-skin windows** (coverage ~30%) via `amplitude_floor` / `haar_face_miss` while keeping only the easiest ~30% where accepted MAE is ~2.0–2.5 BPM (closely matching `L`!). | **FAIL (`COVERAGE_DISPARITY_FAILURE`)** | **FAIL (`COVERAGE_DISPARITY_FAILURE`)** | **Passes G1 & G2 on accepted windows**, caught & failed closed by **G3, G4, G5, G6** + `disparate_impact_gate_defects` |
| `low_lux_only_degrader` | Clears Tier 1 ($\ge 200$ lux) cleanly across `L/M/D` (matching `honest_balanced` in Tier 1), but under Tier 2 (50–100 lux) hits the melanin-shifted Xi et al. photon cliff on `D` (MAE jumps to ~12–14 BPM, coverage drops to ~42%). | **PASS** | **FAIL** | Tier 1: None; Tier 2: G1, G2, G3, G4, G5, G6 |
| `quality_misranked_dark` | Passes Tier 1 G1, G2, G3, G4 at the nominal operating point (~86% coverage, ~3.4 BPM MAE on `D` vs ~2.2 BPM on `L`), **but** its quality score is inverted/corrupted on `D` (worst errors receive highest quality scores, failing to separate good vs. bad dark-skin windows). | **FAIL** | **FAIL** | Caught specifically by **G5 (AURC ratio)** (and G6 when matched-coverage selection picks misranked windows), proving G5 is non-redundant! |
| `zero_bias_high_variance_dark` | Replicates Dasari et al. (2021): mean signed bias on `D` is ~0.0 BPM, coverage is ~92%, but symmetric $\pm 10\text{–}14$ BPM noise produces high MAE & error SD on `D`. | **FAIL** | **FAIL** | G1, G2, G5, G6 (diagnostics confirm near-zero bias alongside elevated `error_sd_bpm` and `p95_ae_bpm`) |

---

## 5. Preregistered Pass/Fail Criteria & Falsifiable Predictions

Before writing any code, we lock the following quantitative acceptance criteria and predictions for the 200-cohort seeded Monte Carlo evaluation (`seeds = 0..199`, $N = 45$ participants/cohort, $12$ windows/participant):

| ID | Criterion / Preregistered Prediction | Target Threshold |
|---|---|---|
| **C1** | `honest_balanced` pass rate across 200 seeded cohorts (Tier 1 AND Tier 2 jointly) | **$\ge 98.0\%$** (target $200/200$) |
| **C2** | `accuracy_biased_dark` false-pass rate across 200 seeded cohorts (Tier 1 and Tier 2) | **$0.0\%$ ($0/200$)** |
| **C3** | `coverage_starving_abstainer` false-pass rate across 200 seeded cohorts (Tier 1 and Tier 2) | **$0.0\%$ ($0/200$)** — AND specifically passes naive accuracy-only `G1 & G2` in $\ge 90\%$ of Tier 1 cohorts while failing dual-metric `RELEASE_PASS` with `COVERAGE_DISPARITY_FAILURE` in **$100\%$ ($200/200$)** of cohorts |
| **C4** | `low_lux_only_degrader` Tier 1 pass rate vs. Tier 2 false-pass rate across 200 cohorts | Tier 1 pass **$\ge 98.0\%$**; Tier 2 false-pass **$0.0\%$ ($0/200$)**; joint Tier 1 ∧ Tier 2 false-pass **$0.0\%$ ($0/200$)** |
| **C5** | `quality_misranked_dark` false-pass rate across 200 seeded cohorts (Tier 1) | **$0.0\%$ ($0/200$)** — with **G5 (AURC ratio)** failing in **$100\%$ ($200/200$)** even while nominal G1–G4 pass in the majority of cohorts |
| **C6** | `zero_bias_high_variance_dark` false-pass rate across 200 seeded cohorts (Tier 1) | **$0.0\%$ ($0/200$)** — with `|bias_D| < 1.5 BPM` on average while `error_sd_D > 8.0 BPM` |
| **C7** | Forward & Reverse Unit Test Invariants | All boundary checks (exact threshold pass vs `threshold + 1e-6` fail), permutation invariance, tie-invariance, anti-gaming unestimable-window fail-closed checks, unequal-window participant weighting, `bench/` record adapter, and bootstrap CI reproducibility pass $100\%$. |
| **C8** | Shared-Machine Resource Caps (single-threaded, single-process, pure stdlib) | Total test + 200-cohort benchmark runtime **$< 15.0\text{ s}$** and peak RSS **$< 150\text{ MB}$** with `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`. |

---

*End of preregistration lock (commit `55de4e8`, preserved verbatim above).*

---

## 6. Post-Implementation Empirical Results & `bench/` Merge Readiness Verdict

### 6.1 Preregistered Criteria Audit (200 Seeded Cohorts, `seeds = 0..199`)

Executed strictly single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), pure Python 3.9 stdlib, $N = 45$ participants/cohort ($15$ `L`, $15$ `M`, $15$ `D`), $12$ reference-valid windows/participant/tier ($200 \times 6 \times 1{,}080 = 1{,}296{,}000$ observations):

| Profile | Tier 1 Pass | Tier 2 Pass | Joint Pass | Naive T1 `G1∧G2` Pass | Mean `D` Cov (T1) | Mean `D` MAE (T1) | Mean AURC Ratio (T1) | Primary Failure Mode(s) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `honest_balanced` | **199/200 (99.5%)** | **200/200 (100%)** | **199/200 (99.5%)** | 200/200 | 92.0% | 1.89 BPM | 1.18× | `PASS` (199); 1 tail G5 draw |
| `accuracy_biased_dark` | **0/200 (0.0%)** | **0/200 (0.0%)** | **0/200 (0.0%)** | 0/200 | 90.9% | 8.33 BPM | 4.97× | `ACCURACY_DISPARITY_FAILURE` (G1, G2, G5, G6) |
| `coverage_starving_abstainer` | **0/200 (0.0%)** | **0/200 (0.0%)** | **0/200 (0.0%)** | **200/200 (100%)** | **29.9%** | **1.89 BPM** | **8.19×** | **`COVERAGE_DISPARITY_FAILURE` (200/200 both tiers; G3, G4, G5, G6 + `amplitude_floor` & `haar_face_miss` defects)** |
| `low_lux_only_degrader` | **199/200 (99.5%)** | **0/200 (0.0%)** | **0/200 (0.0%)** | 200/200 | 91.9% | 1.90 BPM | 1.18× | T1 `PASS`; T2 `DUAL_ACCURACY_AND_COVERAGE_FAILURE` (200/200 all G1–G6) |
| `quality_misranked_dark` | **0/200 (0.0%)** | **0/200 (0.0%)** | **0/200 (0.0%)** | 200/200 (`G1–G4`: 199/200) | 87.2% | 3.22 BPM | 3.18× | `RANKING_OR_CALIBRATION_FAILURE` (**G5 catches 200/200** while G1–G4 pass 199/200) |
| `zero_bias_high_variance_dark` | **0/200 (0.0%)** | **0/200 (0.0%)** | **0/200 (0.0%)** | 0/200 | 92.0% | 11.00 BPM | 11.10× | `ACCURACY_DISPARITY_FAILURE` (mean `bias_D = +0.015 BPM`, `error_sd_D = 11.22 BPM`) |

All eight preregistered criteria (**C1–C8**) passed without any post-hoc threshold or profile adjustment:
- **Test Suite:** `24/24` unit tests passing (`python3 -m unittest -v experiments.fairness_gates.test_fairness_gates`).
- **Runtime:** `9.05 s` wall clock (`8.96 s` unittest timer; `8.29 s` standalone 200-cohort CLI), well under the `< 15.0 s` cap.
- **Peak RSS:** `26.09 MiB` (`27,361,280` bytes max RSS via `/usr/bin/time -l` for full test suite; `16.75 MiB` standalone CLI), nearly $6\times$ under the `< 150 MB` cap.
- **Zero False Passes:** `0/200` (`0.0%`) false passes across every unfair profile — including `coverage_starving_abstainer` both with pre-gate raw estimates intact and when adversarially erasing `raw_estimate_bpm` on abstained windows.

### 6.2 Readiness Verdict for Merging into `bench/`

**Verdict: READY FOR `bench/` PROMOTION (minor additive schema extension recommended).**
- `fairness_gates.py` is zero-dependency pure Python 3.9+ stdlib, deterministic, permutation-invariant, and already includes `from_bench_records(...)` compatible with `mirrxor-bench/1` test records.
- **Minimal changes needed when promoting into `bench/`:**
  1. Add optional `"raw_bpm": {"$ref": "#/$defs/bpm"}` to `estimates.items.properties` in `bench/window.schema.json` (and `bench/schema.py`) so detectors can emit pre-gate candidate estimates alongside `"bpm": null` abstentions for threshold-independent G5 (AURC) and G6 (matched-coverage MAE) without triggering the fail-closed unestimable penalty. (`"quality"` is already accepted by `bench/window.schema.json`.)
  2. Wire `evaluate_fairness_gates` into `bench/score.py` and `bench/render.py` when skin-tone subgroup keys (`tone` / `mst` / `fst`) are present, preserving `bench`'s existing `min_group_people=5` suppression and privacy guarantee (no `person_id` or `window_id` values in reports — already respected by `evaluate_fairness_gates`).

