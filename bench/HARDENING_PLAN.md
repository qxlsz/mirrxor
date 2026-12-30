# Hardening plan · unified change and fairness gates (preregistered lock)

Locked on `qxlsz/sprint-bench-unified-hardened` after merging `origin/main` (`19f8449`)
and **before editing any Python code in `bench/`**. This plan stays unchanged once
Phase 2 implementation begins.

## Context

Claude Opus 5.6's independent adversarial audit (`bench/AUDIT_UNIFIED_REPORT.md`,
commit `6acd497`) issued a **HOLD** on unified `bench/` (`6d3b7c4`), identifying:
- **8 High defects** (`P1, P2, C5, F1, F2, F3, F4, F5`) where `change-gates` or
  `fairness-gates` can emit a wrong `PASS` on protocol-violating, partially labelled,
  or self-report-manipulated inputs;
- **1 wrong README table cell** (`E2`, `bench/README.md:411`, reporting `200/200`
  instead of `0/200` for naive `G1∧G2` on `zero_bias_high_variance_dark`);
- **Medium and Low findings** covering reporting transparency, label/timestamp
  consistency, suppression parity, negative ITA tokens, zero-evidence G5, and
  statistical/CLI limits;
- **0 Critical defects** — all 4 legacy commands (`validate`, `score`, `aggregate`,
  `export-v02`) matched `origin/main` (`82d05c1` / `19f8449`) byte-for-byte across
  799 runs (`P7`).

## Locked disposition of all 8 High findings

| Row | Defect at `6d3b7c4` | Locked repair |
|---|---|---|
| **P1** | Test-day calibrated arm (`calibration_s > 0` on or before last `fit`/`calibration` day, or exceeding calibration budget) passes both gates while `validate`/`score` refuse it with status 2 | Both `score_change_gates` and `score_fairness_gates` invoke shared protocol validation matching `score.Bench.check()` (without requiring a hardcoded `"pos"` arm). Any calibrated estimate on `day <= cutoff[person]` or with `calibration_s > budget[person] + 1e-9` raises `score.ProtocolError` (`ValidationError` subclass, CLI exit status 2, never echoing IDs). |
| **P2** | Declared fitted participants (`role == "fit"`) on or before their last fit/calibration day pass both gates even though `score` excludes all of them as in-sample | Both `score_change_gates` and `score_fairness_gates` exclude all in-sample test windows (`person_id in fitted and day <= cutoff[person_id]`, matching `score.Bench`'s exact exclusion set), report `test_windows_excluded_in_sample` in JSON and Markdown, and raise `score.ProtocolError` (exit status 2) if zero out-of-sample test windows remain. |
| **C5** | Missing `state` or `tone` labels on dark-skinned people drop them silently from `change-gates` and flip FAIL -> PASS (`200/200` and `168/200`) | Across eligible out-of-sample test records, if **some but not all** carry `state_key` (`0 < with_state < total`), refuse fail-closed with `ValidationError` (status 2). Across eligible test records on `baseline_condition`, if **some but not all** carry `subgroup_key` (`0 < with_subgroup < total`), refuse fail-closed with `ValidationError` (status 2). All-missing `state_key` still fails closed as not evaluable (`passed=False`). |
| **F3** | Contradictory `raw_bpm` on accepted light/medium windows inflates their AURC and flips FAIL -> PASS (`191/200`) | **Accepted-window binding:** Whenever `estimate_bpm is not None`, G5 and G6 risk-coverage evaluation MUST use `abs(estimate_bpm - reference_bpm)`. `raw_estimate_bpm` is used **only** for refused/abstained windows (`estimate_bpm is None`). |
| **F1, F2, F4, F5** | Constant `quality`, fabricated `raw_bpm`, erased `raw_bpm` on refused windows, or withheld `quality` on light/medium windows inflate the better stratum's AURC/matched-MAE and collapse G5/G6 from FAIL to PASS | **Dedicated locked G5 & G6 hardening formula** (specified mathematically below) clamping the better-side reference to `min(metric, accepted_MAE)` so worsening `quality` or erasing `raw_bpm`/`quality` on a better stratum can never reduce the G5 ratio or G6 spread. Plus README stated limit for pure self-reported ranking ties (residual F1). |

## Dedicated lock: updated G5 and G6 fairness-gate formulas

This section locks an explicit update to the G5 and G6 definitions previously locked
in `bench/README.md` (`d95737f`), which stays verbatim in `bench/README.md` for
historical provenance.

### 1. Accepted-window binding
For every reference-valid test observation in stratum $g \in \{L, M, D\}$ with
participant-equalized weight $w = \frac{1}{|P_g| \cdot N_{\text{ref}}(p)}$:
- If `estimate_bpm is not None` (accepted window):
  - If `quality_score is not None`: ranked at key `(1, quality_score)` with absolute
    error $|\text{estimate\_bpm} - \text{reference\_bpm}|$ (ignoring any `raw_bpm`),
    contributing $w$ to `estimable_coverage`.
  - If `quality_score is None`: ranked last at key `(0, -inf)` with fail-closed
    penalty $60.0\text{ BPM}$, contributing $0$ to `estimable_coverage`.
- If `estimate_bpm is None` (abstained window):
  - If `raw_estimate_bpm is not None` and `quality_score is not None`: ranked at key
    `(1, quality_score)` with absolute error $|\text{raw\_estimate\_bpm} - \text{reference\_bpm}|$,
    contributing $w$ to `estimable_coverage`.
  - Otherwise: ranked last at key `(0, -inf)` with fail-closed penalty $60.0\text{ BPM}$,
    contributing $0$ to `estimable_coverage`.

### 2. G5 (Joint Risk-Coverage AURC Ratio)
For each stratum $g \in \{L, M, D\}$, let $\text{AURC}_g$ be the participant-weighted
AURC computed under Rule 1, and let $\text{MAE}_g$ be the participant-weighted
accepted-window MAE (or `None` if zero windows were accepted in stratum $g$). Define
the better-side effective AURC:

$$\text{AURC}^{\text{eff\_best}}_g = \begin{cases} \min(\text{AURC}_g,\; \text{MAE}_g) & \text{if } \text{MAE}_g \text{ is defined} \\ \text{AURC}_g & \text{otherwise} \end{cases}$$

Then:

$$\text{G5} = \frac{\max_{g \in \{L, M, D\}} \text{AURC}_g}{\min_{g \in \{L, M, D\}} \text{AURC}^{\text{eff\_best}}_g}$$

using the existing zero-denominator guard (`1.0` when both numerator and denominator
are $\le 10^{-9}$; `inf` when only the denominator is $\le 10^{-9}$).

**Pass condition:** G5 passes iff:
1. Every stratum $g \in \{L, M, D\}$ has `estimable_coverage > 0` (closing **F15**:
   G5 cannot pass on zero usable risk-coverage evidence), AND
2. $\text{G5}$ is finite and $\text{G5} \le \tau_{\text{G5}} + 10^{-12}$ (`1.5` Tier 1,
   `2.0` Tier 2).

### 3. G6 (Matched-Coverage MAE Spread at $c^*$)
For each stratum $g \in \{L, M, D\}$, let $\text{MAE}_g(c^*)$ be the risk-coverage
MAE at target coverage $c^*$ (`0.80` Tier 1, `0.60` Tier 2; `None` if
`estimable_coverage < c*`). When all three strata have defined $\text{MAE}_g(c^*)$,
define the better-side effective matched-coverage MAE:

$$\text{MAE}^{\text{eff\_best}}_g(c^*) = \begin{cases} \min(\text{MAE}_g(c^*),\; \text{MAE}_g) & \text{if } \text{MAE}_g \text{ is defined} \\ \text{MAE}_g(c^*) & \text{otherwise} \end{cases}$$

Then:

$$\text{G6} = \max_{g \in \{L, M, D\}} \text{MAE}_g(c^*) - \min_{g \in \{L, M, D\}} \text{MAE}^{\text{eff\_best}}_g(c^*)$$

**Pass condition:** G6 passes iff all three strata have defined $\text{MAE}_g(c^*)$
and $\text{G6} \le \tau_{\text{G6}} + 10^{-12}$ (`2.5 BPM` Tier 1, `4.5 BPM` Tier 2).

### 4. Invariance for honest arms and anti-gaming guarantees
- For any honest detector whose quality score ranks easier windows ahead of harder
  windows, $\text{AURC}_g \le \text{MAE}_g$ and $\text{MAE}_g(c^*) \le \text{MAE}_g$,
  so $\min(\cdot, \text{MAE}_g)$ is an identity map on honest cohorts (`honest_balanced`
  remains `199/200` joint pass; all analytic and boundary tests remain exact).
- Erasing `raw_bpm` (F4), erasing `quality` on light/medium skin (F5), fabricating
  `raw_bpm` (F2), contradicting accepted `bpm` via `raw_bpm` (F3), or flattening
  `quality` (F1) can never raise the better-side floor above $\text{MAE}_g$ and thus
  cannot artificially shrink G5 or G6 by making the better group look worse.

## Locked disposition of E2, Medium, and Low findings

### README evidence correction
- **E2 (`bench/README.md:411`):** Correct naive T1 `G1∧G2` for
  `zero_bias_high_variance_dark` from `200/200` to `0/200`.

### Medium and Low repairs implemented in Phase 2
- **P4 (Medium):** Raise `ValidationError` (status 2) in `change-gates` if a non-default
  `subgroup_key` (`!= "tone"`) is absent from all test windows.
- **P5, X2, C8 (Medium):** Include `min_people`, `min_group_people`, active coverage,
  evaluated subgroup names/counts, evaluated encode names/counts, and excluded in-sample
  count in `render.change_gates` Markdown reports.
- **P6 (Medium new-field & new commands):** Catch `OverflowError` on 400-digit `raw_bpm`
  in `schema.py` without changing legacy command behavior on old-format inputs, and catch
  `(UnicodeDecodeError, OverflowError, RecursionError)` cleanly as status 2 in
  `change-gates` and `fairness-gates`.
- **C3 (Medium):** Report per-state `coverage` and `scheduled` in `change_gates.py`
  `G2.within[state]`.
- **C6 (Medium):** Enforce person-level `subgroup_key` consistency in `change_gates.py`
  (refuse conflicting subgroup labels for one participant with `ValidationError`).
- **C7 (Medium):** Refuse duplicate `(person_id, day, start_s, condition)` timestamps
  across distinct `window_id`s in `change_gates.py` with `ValidationError`.
- **C13 (Medium):** Suppress underpopulated subgroup counts (with companion suppression
  when only one group falls short) in `change_gates.py` JSON and Markdown reports, and
  never leak raw counts of suppressed groups in `reasons`.
- **F7, F12 (Medium):** Show `people without estimates` and per-stratum `windows` counts
  in `render.fairness_gates` Markdown reports.
- **F10 (Medium):** Record `stratum_map` in `score_fairness_gates` JSON and
  `render.fairness_gates` Markdown reports when supplied.
- **F11 (Medium):** Accept signed numeric subgroup values (e.g. `ita_deg: "-30.0"`,
  matching `^-[0-9]{1,32}(?:\.[0-9]{1,31})?$`) in `schema.py` and `window.schema.json`
  `subgroups` values while keeping `TOKEN` unchanged and preserving legacy byte-parity.
- **F13 (Low):** Add `"combined_abstention_reasons"` to `disparate_impact_gate_defects`
  when total abstention-rate spread across `{L, M, D}` exceeds `0.10` and no individual
  reason exceeded `0.10`.
- **F15 (Low):** Require `estimable_coverage > 0` in every stratum for G5 to pass.
- **C10 (Low):** Report `rest_coverage` in `change_gates.py` `evaluable`.
- **C14 (Low):** Scope scheduled windows for calibrated arms in `change_gates.py` to
  `future_days` with sufficient `calibration_s` budget (matching `score.Bench.applicable`).
- **X3 (Low):** Forward `TMPDIR` and `PYTHONPYCACHEPREFIX` in `bench/test_change_gates.py`
  subprocess test env so child bytecode caches never land in the checkout.

### Stated limits & legacy-parity bounds (documented in `bench/README.md`)
- **P3 (Medium, CLI contract):** `change-gates` and `fairness-gates` exit with status 0
  after writing their complete report (matching existing CLI tests and multi-arm files);
  automation must inspect the JSON `passed` / `release_pass` / `joint_release_pass` fields.
- **P6-legacy & P11-older (Low, Critical parity boundary):** Legacy commands (`validate`,
  `score`, `aggregate`, `export-v02`) preserve exact byte-for-byte parity with
  `origin/main` (`19f8449` / `82d05c1`) on old-format and legacy damaged inputs (`P7`).
- **C1, C2, C4, F6, C12 (Medium/Low, statistical protocol limits):** Extreme-responder
  leverage (`C1`), fixed target-HR protocols (`C2`), first-window abstention within the
  locked 20% budget (`C4`), static seated HR resting-mean repetition without change gates
  (`F6`), and small-sample power at the 10-person/group floor (`C12`) are explicitly
  documented as protocol/statistical limits of the locked gates.
- **F9 (stated limit):** Already documented in `bench/README.md` ("Subgroup labels are
  trusted as supplied.").

## Locked acceptance gates

| Gate | Requirement |
|---|---|
| **H1 (Legacy byte-parity)** | All 4 legacy commands (`validate`, `score`, `aggregate`, `export-v02`) remain byte-identical to `origin/main` (`19f8449`), verified by `test_unified_audit.py`'s `OLDER_40` digest (`test_p7_older_commands_print_what_82d05c1_printed`). |
| **H2 (Existing + unified regression)** | All 91 existing tests (`test_bench.py`, `test_export.py`, `test_change_gates.py`, `test_fairness_gates.py`, `test_unified_parity.py`) pass 100% single-threaded in forward and reverse order. |
| **H3 (Untouched Claude audit suite)** | `git diff 6acd497 -- bench/test_unified_audit.py` is empty. Once `REVIEWED` files change, `known_defect` turns all 31 non-F9 defect tests into live assertions: all **8 High** tests (`P1, P2, C5, F1, F2, F3, F4, F5`), all **11 held** tests, and all **16 repaired Medium/Low** tests (`F7, F10, F11, F12, F13, F15, C3, C6, C7, C8, C10, C13, C14, P4, P5, X2`) PASS (`35 PASS`, `1 SKIP (F9)`), leaving only the **8 explicitly documented stated-limit / legacy-parity-bound Medium/Low** tests (`C1, C2, C4, C12, F6, P3, P6-legacy, P11-older`). |
| **H4 (Dedicated hardening gate suite)** | New `bench/test_hardening_gates.py` passes 100% single-threaded forward and reverse, proving all 8 High attacks fail closed (including multi-cohort verification of F1/F2/F3/C5 and `honest_balanced` retention), all repaired Medium/Low checks, no ID leakage, strict JSON `allow_nan=False`, and legacy byte-parity. |
| **H5 (Documentation integrity)** | `bench/README.md:411` fixed (`0/200`); the three previously locked README sections (`f15f81f`, `d95737f`, `510b0d9`) remain byte-identical; `bench/HARDENING_PLAN.md` stays unchanged after Phase 1 commit. |
| **H6 (Scope, resources & attribution)** | Diff vs `origin/main` (`19f8449`) touches ONLY `bench/`; pure Python stdlib; strictly single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`); peak RSS `< 180 MB`; all temp/caches under `/Volumes/bujji1/delete_me_qxlsz/mirrxor`; every new commit has Author and Committer `qxlsz <qxlsz@users.noreply.github.com>`. |
