# MirrXor Bench

Scores a pulse model against the POS baseline from per-window rates. It
covers shared windows, held-out people, future days, compression,
calibration duration, coverage, subgroup error and latency.

**The published results support only part of that list.** Future days,
calibration duration, subgroup error and per-method latency are absent from
the two published benchmark files. Synthetic fixtures exercise those paths.

Research tooling. Nothing here supports diagnosis, monitoring or any health
decision.

## Run

Python 3.9 or later, standard library only. From the project root:

```sh
python3 -m unittest bench.test_bench bench.test_export bench.test_change_gates bench.test_fairness_gates bench.test_unified_parity bench.test_hardening_gates bench.test_compression_guard
python3 -m bench aggregate --format markdown
python3 -m bench validate bench/fixtures/synthetic_windows.jsonl
python3 -m bench score bench/fixtures/synthetic_windows.jsonl --min-group-people 3 --format markdown
python3 -m bench change-gates --synthetic --cohorts 200 --people 60 --seed 0 --format markdown
python3 -m bench fairness-gates --synthetic --cohorts 200 --people-per-stratum 15 --windows-per-person 12 --seed 0 --format markdown
python3 -m bench compression-check bench/fixtures/compression_guard_vectors.json --format markdown
```

Standalone adversarial audit harnesses can be invoked directly via
`python3 -m unittest -v bench.test_unified_audit` and
`python3 -m unittest -v bench.test_unified_reaudit`.

| Command | Reads | Writes |
|---|---|---|
| `export-v02` | Complete `.private/records.json` | Replaces `.private/bench-v02.jsonl` |
| `aggregate` | `results.json`, `results-v02.json` (override with `--v01`, `--v02`) | Report to standard output or `--out` |
| `validate FILE` | Window file | One confirmation line, or an error with exit status 2 |
| `score FILE` | Window file | JSON or Markdown report |
| `change-gates [FILE \| --synthetic]` | Window file or built-in synthetic cohorts | JSON or Markdown pulse-change gate report (G2–G4) |
| `fairness-gates [FILE \| --synthetic]` | Window file or built-in 6-profile synthetic cohorts | JSON or Markdown dual-metric skin-tone fairness gate report (G1–G6) |
| `compression-check [SPEC \| --codec ...]` | JSON spec, batch array, vector bundle, stdin (`-`), or CLI metadata flags | JSON or Markdown 0.015 bppf compression preflight report (optional `--strict` exit status 2 on reject) |

`score` and `validate` accept `--baseline` and `--baseline-condition`.
`score` also accepts `--min-group-people`, `--seed` and `--resamples`.
The bench makes no network requests, decodes no video and requires no model dependencies.

## Input

One JSON Lines file of window records, described in [SCHEMA.md](SCHEMA.md)
with a machine-readable [JSON Schema](window.schema.json). It holds rates,
abstention reasons, timings and labels. No frames, waveforms or names.

## Private v0.2 export

After a complete [v0.2 benchmark run](../MODEL-v02.md), from the project root:

```sh
python3 -m bench export-v02
python3 -m bench validate .private/bench-v02.jsonl
python3 -m bench score .private/bench-v02.jsonl --out .private/bench-v02-report.json
```

The exporter reads the four saved participant slots in order. Each slot
gets a local person and window code shared by all three encodes of the
first 20 seconds. Day zero and the test role describe a single held-out
session. The combined timer cannot supply method latency and is omitted.
Incomplete checkpoints and aggregate files are rejected. The v0.1 experiment
saves only summaries, so it has no saved rows to convert.

Keep all real inputs, exports and reports in the Git-ignored `.private/`
directory. The exporter creates a private file and replaces it on rerun.
Codes are linkable within the study. Even summaries can reveal single-window
errors or sensitive labels, so review any proposed publication separately.

## What the published aggregates show

Output of `python3 -m bench aggregate`, read from the two committed result
files. MAE in BPM on windows both methods accepted. Negative Δ favours the model.

| Release | Model | People | Condition | Shared windows | POS MAE | Model MAE | Δ MAE |
|---|---|---:|---|---:|---:|---:|---:|
| Mirror v0.1 | fitted spectra | 2 | Original | 10 | 10.30 | 13.90 | +3.60 |
| Mirror v0.1 | fitted spectra | 2 | CRF 28 | 10 | 26.00 | 26.10 | +0.10 |
| MirrXor v0.2 | RhythmFormer | 4 | Original | 3 | 0.33 | 0.00 | −0.33 |
| MirrXor v0.2 | RhythmFormer | 4 | CRF 28 | 2 | 34.00 | 28.00 | −6.00 |

CRF 43 had no accepted windows in either release. These samples are too
small to rank the methods. No interval can be computed from them.

| Dimension | v0.1 | v0.2 | Why |
|---|---|---|---|
| Shared windows | Valid | Valid | v0.1 shares one acceptance gate. v0.2 publishes the intersection. |
| Held-out people | Valid | Valid | Two and four people. |
| Coverage | Valid | Valid | Accepted counts and reasons are published. |
| Compression | Not valid | Valid | v0.1 does not identify accepted windows per condition, so its change is unmatched. Its CRF 43 gate was tuned on those windows. |
| Latency | Not evaluated | Not valid | The v0.2 timer spans both pipelines and cannot be split by method. |
| Future days | Not evaluated | Not evaluated | No repeat-day recordings. |
| Calibration duration | Not evaluated | Not evaluated | No personal calibration was run. |
| Subgroup error | Not evaluated | Not evaluated | No subgroup labels. |

For v0.2 CRF 28, POS accepted three windows across both encodes and
its MAE rose by 22.33 BPM. RhythmFormer accepted two and its MAE rose by
28 BPM. Comparing those changes directly would mix different sets of
windows. On the two windows both methods accepted in both encodes, the
increases were 33.5 BPM for POS and 28 BPM for RhythmFormer, a difference
of −5.5 BPM.

## Synthetic regression fixture

[`fixtures/synthetic_windows.jsonl`](fixtures/synthetic_windows.jsonl) holds
262 generated records for 12 invented people. `fixtures/make_synthetic.py`
rebuilds it exactly from a fixed seed. **Its numbers describe the generator
and say nothing about any real method.** It includes fitted people with
in-sample test windows, calibration budgets of 60 and 300 seconds, a person
who never passes face coverage, a failed reference, a condition every method
rejects, and subharmonic errors.

[`fixtures/synthetic_report.json`](fixtures/synthetic_report.json) pins the
full report. The tests also work small cases by hand, covering zero
coverage, disjoint acceptance, leak refusal, suppression and malformed input.

## Limits

- Rates are compared as given. The bench cannot check reference quality,
  synchronisation or whether a declared split is honest.
- Errors cover accepted windows only, so read every MAE beside its coverage.
- Intervals resample people and ignore dependence between a person's days.
- Subgroup labels are trusted as supplied. Suppression limits small-group
  disclosure and does not make a comparison adequately powered.
- Tracking of pulse change between paired blocks, described in
  [the calibration pilot](../docs/calibration-pilot.md), is not yet scored
  by `bench score`; see the locked pulse-change gate specification below.
- The v0.1 count of two held-out people comes from the model card. It is
  not in `results.json`.

## Within-person pulse-change gates (locked before implementation)

Locked before writing any change-gate code or running any cohort simulation.
This section stays unchanged after results are added below.

### Decision record (research-value-loop)

- **Claim and gap:** Static window MAE in `bench score` cannot separate a
  camera model that tracks real within-person pulse-rate changes from one
  that memorizes a person's resting rate or outputs a state average. The
  [contactless SpO₂/BP evidence review](../docs/contactless-spo2-bp-evidence.md)
  (section 10, item 2) names porting gates G2–G4 from
  `experiments/spo2_bp_audit/gates.py` to pulse rate in `bench/` as the next
  step, requiring no new recordings.
- **Closest rival:** `experiments/spo2_bp_audit/gates.py` (commit `25e40a2`)
  already implements dynamic change gates for synthetic BP/SpO₂, and
  `bench/score.py` already scores static MAE, calibration duration vs. a
  personal median constant, compression, and subgroups. Neither scores
  within-person pulse-rate deltas (slope, correlation, skill over resting
  and maneuver baselines, and subgroup/encode change consistency) directly
  on `mirrxor-bench/1` window records.
- **Value:** Integrating dynamic change gates into `bench/` gives every
  current and future pulse estimator a fail-closed check against resting-mean
  memorization, maneuver-recognition shortcuts, damped/lagged tracking, and
  skin-tone or compression collapse—without collecting new human data.
- **Decisive evidence:** Pure-stdlib unit tests (hand-worked edge cases) and
  reproducible single-threaded multi-participant synthetic cohorts (200
  seeded cohorts of 60 people covering resting-to-activity HR shifts, seated
  recovery, and static low-variance sessions) verifying that every failure
  model is rejected in at least 95% of cohorts, static low-variance sessions
  fail closed as not evaluable in 100% of cohorts, and the clean change
  tracker passes in at least 90% of cohorts.
- **Decision and bounds:** Pure Python standard library only inside `bench/`,
  strictly single-threaded/single-process, no participant data, no physical
  cameras, no external downloads, and zero regressions on the 41 existing
  `bench` tests and 38 `experiments/spo2_bp_audit` tests. Keep `ratchet/`,
  `temporal_audit/`, and `mac_app/` untouched.

### Locked gate definitions and thresholds

Ported from `experiments/spo2_bp_audit/gates.py` for pulse rate (BPM). For
each person, baseline resting reference and predicted rates are the medians
over that person's jointly valid resting windows (`state == "rest"`). Every
active window (`state` in active states, e.g. `activity`, `recovery`) yields
`ref_delta = reference_bpm - rest_ref_median` and
`pred_delta = predicted_bpm - rest_pred_median`. Any gate that cannot be
evaluated counts as failed.

| Gate | Rule (all thresholds are engineering choices, not clinical standards) |
|---|---|
| **Precondition (Evaluability)** | At least **10** people with valid resting and active windows, active-window coverage **≥ 80%**, at least **10** people with a reference shift `|ref_delta| ≥ 10 BPM`, overall `ref_delta` SD **≥ 5.0 BPM**, and inside every active state at least **10** people with between-person mean `ref_delta` SD **≥ 3.0 BPM**. Static low-variance or resting-only sessions stop here (`evaluable=False`, all gates failed). |
| **G2 (Within-person delta slope & correlation)** | Overall least-squares slope of `pred_delta` on `ref_delta` in **[0.70, 1.30]** AND overall Pearson `r ≥ 0.70`; AND inside **every** active state (across per-person mean deltas, removing the maneuver's average shift) slope **≥ 0.50** AND Pearson `r ≥ 0.50`. |
| **G3 (Change-MAE skill vs. baselines & missed-change guard)** | Change-MAE skill over carried-forward personal resting median (`pred_delta = 0`): `skill_vs_rest ≥ 0.30` with 95% person-bootstrap lower bound **> 0** (200 resamples, seed 11); AND change-MAE skill over leave-one-person-out state-mean baseline: `skill_vs_maneuver ≥ 0.25` with 95% person-bootstrap lower bound **> 0**; AND among large reference moves (`|ref_delta| ≥ 10 BPM`), at most **10%** called flat (`|pred_delta| < 3 BPM`) or wrong sign (`pred_delta * ref_delta < 0`). |
| **G4 (Subgroup / encode change consistency)** | Evaluates every present consistency axis (skin-tone subgroup such as `tone` in `I-II`, `III-IV`, `V-VI`, and/or encode `condition` such as `original` vs. `crf28`; fails closed if no axis is present). Every skin-tone group has **≥ 10** people, passes evaluability + G2 + G3 alone, and worst-minus-best group change-MAE gap **≤ 3.0 BPM**. Every secondary encode passes evaluability + G2 + G3 alone with change-MAE degradation from the baseline encode **≤ 3.0 BPM**. |

### Locked competing models and pass/fail predictions

Evaluated on synthetic 60-person cohorts (20 per skin-tone group `I-II`,
`III-IV`, `V-VI`) with chronological blocks (`rest` × 4, `activity` × 3,
`recovery` × 3) under `original` and `crf28` encodes, plus a static
low-variance cohort (`rest` + low-variance sham blocks, no real HR shift).
**All synthetic numbers describe the generator, not any real camera.**

| Simulated model | Behaviour | Predicted dynamic cohort outcome | Predicted first failing gate(s) | Predicted static cohort outcome |
|---|---|---|---|---|
| `resting_mean_memorizer` | Repeats each person's resting reference mean on every window | **FAIL** (≥ 95% rejected) | G2, G3, G4 | **FAIL** (not evaluable) |
| `maneuver_only_predictor` | Predicts person's resting mean plus training-cohort mean HR shift for each state | **FAIL** (≥ 95% rejected) | G2 (within-state slope/r), G3 (skill vs. maneuver), G4 | **FAIL** (not evaluable) |
| `lagged_damped_tracker` | Causal EMA lag (`alpha=0.35`) plus attenuated change gain (`0.60`) and noise | **FAIL** (≥ 95% rejected) | G2 (slope & recovery correlation), G3, G4 | **FAIL** (not evaluable) |
| `weak_dark_skin_tracker` | Clean tracker on `I-II`/`III-IV`, attenuated gain (`0.45`) and higher noise on `V-VI` | **FAIL** (≥ 95% rejected) | G4 (skin-tone subgroup G2/G3 & MAE gap); pooled G2/G3 pass in most cohorts | **FAIL** (not evaluable) |
| `weak_crf28_tracker` | Clean tracker on `original`, attenuated gain (`0.45`) and higher noise on `crf28` | **FAIL** (≥ 95% rejected) | G4 (encode-level G2/G3 & MAE gap); `original` G2/G3 pass | **FAIL** (not evaluable) |
| `clean_change_tracker` | Unbiased within-person pulse tracker (`gain ~ N(1, 0.05)`, personal offset, noise 2.0 BPM original / 2.5 BPM crf28) | **PASS** (≥ 90% pass) | None | **FAIL** (not evaluable) |

**Locked success rule:** Over 200 seeded 60-person dynamic cohorts, every
faulty model is rejected in at least **190/200 (95%)** and
`clean_change_tracker` passes all gates in at least **180/200 (90%)**. Over
static low-variance cohorts, **0/200** pass for every model including
`clean_change_tracker`.

## Within-person pulse-change gate results, limits, and integration decision

Added after implementation (`e5ba327`) without altering the locked section
above. Run single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`) via:

```sh
python3 -m bench change-gates --synthetic --cohorts 200 --people 60 --seed 0 --format json
```

Runtime: **27.1 s** single-threaded, peak RSS **31.0 MB** (25.3 MB peak
memory footprint), pure Python standard library. **All synthetic numbers
describe the generator and say nothing about any real camera.**

### Observed results (200 cohorts × 60 people, `original` + `crf28`)

| Simulated model | Dynamic pass all | G2 pass | G3 pass | G4 pass | Mean slope | Mean `r` | Within-act / rec slope | Change MAE (BPM) | Skill vs. rest | Skill vs. maneuver | Missed ≥10 BPM | Tone MAE gap (BPM) | CRF28 Δ MAE (BPM) | Static pass all |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `resting_mean_memorizer` | **0/200** | 0 | 0 | 0 | 0.000 | n/a | 0.000 / 0.000 | 16.97 | 0.000 | −1.983 | 100.0% | 2.21 | 0.00 | **0/200** |
| `maneuver_only_predictor` | **0/200** | 0 | 0 | 0 | 0.344 | 0.581 | 0.000 / 0.000 | 5.71 | 0.663 | 0.000 | 0.0% | 1.11 | 0.00 | **0/200** |
| `lagged_damped_tracker` | **0/200** | 0 | 0 | 0 | 0.200 | 0.439 | 0.323 / 0.448 | 9.66 | 0.431 | −0.699 | 7.3% | 1.19 | 0.10 | **0/200** |
| `weak_dark_skin_tracker` | **0/200** | 187 | 22 | 0 | 0.797 | 0.759 | 0.798 / 0.797 | 4.70 | 0.723 | 0.173 | 3.8% | 7.64 | 0.28 | **0/200** |
| `weak_crf28_tracker` | **0/200** | 200 | 200 | 0 | 0.983 | 0.952 | 0.989 / 0.985 | 2.19 | 0.871 | 0.616 | 0.0% | 0.33 | 7.74 | **0/200** |
| `clean_change_tracker` | **200/200** | 200 | 200 | 200 | 0.984 | 0.952 | 0.989 / 0.987 | 2.19 | 0.871 | 0.615 | 0.0% | 0.31 | 0.40 | **0/200** |

### Comparison against locked predictions

- **Success rule met with margin:** Every faulty model failed **200/200**
  dynamic cohorts (100% rejected vs. ≥95% required), `clean_change_tracker`
  passed **200/200** (100% vs. ≥90% required), and every model failed
  **200/200** static low-variance cohorts as not evaluable (0/200).
- **Two informative calibration notes against pre-run expectations:**
  1. For `weak_dark_skin_tracker`, pooled G2 passed in 187/200 cohorts as
     expected, while pooled G3 passed in 22/200 (fewer than "most") because
     the stricter leave-one-person-out `skill_vs_maneuver >= 0.25` rule
     already catches much of the 1/3-cohort attenuation (mean 0.173) even
     when `skill_vs_rest` is high (mean 0.723). In all 22 cohorts where
     pooled G2 and G3 both passed, G4 caught the dark-skin failure (mean
     subgroup gap 7.64 BPM > 3.0 BPM).
  2. For `maneuver_only_predictor` on `activity` (+22 BPM) and `recovery`
     (+12 BPM), regression attenuation reduced overall slope to 0.344 even
     before within-state G2. A dedicated hand-worked unit test with
     high-contrast states (+30 BPM vs. −25 BPM) confirms that when overall
     slope, overall `r`, and `skill_vs_rest` all pass, within-state G2 and
     G3 `skill_vs_maneuver` still reject the maneuver-only predictor cleanly.
- **Verification:** All 94 tests (41 existing `bench` + 15 new
  `bench.test_change_gates` + 38 existing `experiments.spo2_bp_audit`) pass
  in both forward and reverse order on Python 3.9.6, 3.12.16, and 3.15.3,
  with hash-seed determinism verified across distinct `PYTHONHASHSEED` values.

### Pulse-change gate limits

- **Synthetic generator only:** Clean-tracker noise (2.0 BPM original /
  2.5 BPM crf28) and between-person shift spreads (7.5 BPM activity, ~6.0 BPM
  recovery) are assumed. No camera pipeline has yet demonstrated these
  numbers on real paired-block recordings.
- **Dependence on between-person variance:** Within-state slope and
  `skill_vs_maneuver` require real individual spread (`between_ref_sd >= 3.0`
  BPM). Uniform physiological responses or tiny pilot cohorts will fail
  evaluability and require larger or more varied protocols.
- **Independent normal window noise:** Synthetic errors are i.i.d. per
  window; real motion artifacts, exposure shifts, and subharmonic locks occur
  in correlated bursts.
- **Existing published aggregates remain unscored on change:** `results.json`
  and `results-v02.json` lack per-window `state` labels and paired
  resting-to-activity blocks, so change gates do not retroactively score them.
- **Engineering thresholds only:** All limits are engineering gates for
  regression screening, not clinical or regulatory standards.

### Integration decision

**Adopt as a standalone `bench` subcommand (`python3 -m bench change-gates`)
operating on the unchanged `mirrxor-bench/1` schema.**

- `bench score`, `bench validate`, `bench aggregate`, `bench export-v02`,
  `window.schema.json`, and `fixtures/synthetic_report.json` stay 100%
  backward-compatible with zero schema breaking changes and zero regressions
  on all 41 existing `bench` tests.
- Any real window file carrying `subgroups.state` (with `rest` plus active
  states such as `activity` / `recovery`) and `subgroups.tone` and/or
  multiple `condition` encodes can be gated immediately via
  `python3 -m bench change-gates FILE` without collecting new recordings or
  adding external dependencies.
- `ratchet/`, `temporal_audit/`, and production `mac_app/` remain untouched;
  integration into production promotion pipelines should await real
  paired-block recordings from the [calibration pilot](../docs/calibration-pilot.md).

## Dual-metric skin-tone fairness gates G1–G6 (locked before implementation)

Locked before porting any fairness-gate code, modifying `bench/window.schema.json`,
or executing any integrated benchmark run. This section stays unchanged after
empirical results are added below.

### Decision record (research-value-loop)

- **Claim and gap:** `bench score` reports per-subgroup accepted-window MAE and
  a worst-minus-best MAE gap, which an unfair detector can game via "fairness
  by silence" (abstaining on ~70% of dark-skin windows to keep accepted-window
  MAE low). The verified prototype in `experiments/fairness_gates/`
  (`origin/qxlsz/sprint-fairness-bench-gates`, commit `1b0dbbd`, 24/24 tests
  passing, 0/200 false passes on coverage-starving dark-skin abstainers)
  solves this with six joint dual-metric gates (G1–G6), but lives outside
  `bench/` and lacks optional `raw_bpm` support in `bench/window.schema.json`
  for pre-gate G5/G6 evaluation on abstained windows.
- **Closest rival:** Existing `bench/score.py` subgroup tables and the
  within-person pulse-change gates in `origin/qxlsz/sprint-bench-change-gates`
  (`7d3b786`). Neither enforces joint accuracy + coverage + abstention-parity
  + AURC + matched-coverage fairness gates (G1–G6) or validates optional
  pre-gate `raw_bpm` alongside `bpm: null` abstentions.
- **Value:** Promoting `fairness_gates.py` into `bench/` with an additive
  `fairness-gates` CLI subcommand and backward-compatible optional `raw_bpm`
  schema field makes dual-metric skin-tone fairness auditing a first-class,
  zero-dependency check on any `mirrxor-bench/1` window file alongside
  `bench change-gates`.
- **Decisive evidence:** (1) All existing `bench/` tests (41/41), schemas, and
  golden regression fixture (`bench/fixtures/synthetic_report.json`) pass
  unchanged without breaking callers that omit `raw_bpm`; (2) optional
  `raw_bpm` and `quality` fields validate strictly (rejecting out-of-range,
  non-finite, and non-numeric values without echoing field values) and flow
  through `bench/schema.py` to `bench/fairness_gates.py`; (3) all forward,
  reverse, boundary, anti-gaming, privacy, CLI, and 200-cohort Monte Carlo
  fairness tests pass single-threaded with `0/200` false passes on every
  unfair profile including coverage-starving dark-skin abstainers.
- **Decision and bounds:** Pure Python 3.9+ standard library only inside
  `bench/`, strictly single-threaded/single-process (`OMP_NUM_THREADS=1
  OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), peak
  RSS `< 150 MB`, runtime `< 15.0 s` for the 200-cohort Monte Carlo suite,
  zero edits to locked judges, lock files, ledger, `mac_app/`, or `webapp/`.

### Locked schema backward-compatibility contract

1. Add optional `"raw_bpm": {"$ref": "#/$defs/bpm"}` to
   `estimates.items.properties` in `bench/window.schema.json` and
   `ESTIMATE_OPTIONAL` in `bench/schema.py` (keeping schema version
   `"mirrxor-bench/1"`).
2. Callers omitting `raw_bpm` remain 100% valid; `bench/schema.py` normalizes
   omitted `raw_bpm` and `quality` to `None` and preserves supplied finite
   values on normalized estimate dicts.
3. `bench/score.py` report structure and `bench/fixtures/synthetic_report.json`
   remain byte-for-byte / numerically unchanged; `bench validate` and
   `bench score` continue accepting existing files without `raw_bpm`.
4. Invalid `raw_bpm` (outside `[20, 300]`, boolean, string, `NaN`, or
   `Infinity`) fails validation with `ValidationError` and never echoes field
   values.
5. `bench/fairness_gates.py` reports (JSON and Markdown) and validation errors
   never leak `person_id` or `window_id` values, serialize strictly with
   `json.dumps(..., allow_nan=False)`, and suppress strata below
   `min_people_per_stratum` (with companion suppression when only one stratum
   falls short) in CLI reports.

### Locked dual-metric fairness gates G1–G6

Participants with at least one reference-valid window are stratified into
`L` (Light: ITA > 41° / MST 1–3 / FST 1–2), `M` (Medium: 10° < ITA ≤ 41° /
MST 4–6 / FST 3–4), and `D` (Dark: ITA ≤ 10° / MST 7–10 / FST 5–6), with
precedence explicit stratum > ITA > MST > FST. Every participant receives
equal weight `1 / |P_g|`. Missing or underpopulated strata (`|P_g| < N_min`,
default `5`) fail closed (`INSUFFICIENT_STRATUM_DATA`, all gates failed).
Abstained windows lacking `raw_bpm` or `quality` receive fail-closed quality
`-inf` and penalty absolute error `60.0 BPM` inside AURC (G5) and do not
count toward estimable coverage for G6.

| Gate | Rule (engineering release gates, not clinical standards) | Tier 1 (Controlled Indoor) | Tier 2 (Challenging Indoor) |
|---|---|---:|---:|
| **G1** | Worst-group accepted MAE: `max_g MAE_g` | `<= 5.0 BPM` | `<= 8.0 BPM` |
| **G2** | Inter-group accepted MAE spread: `max_g MAE_g - min_g MAE_g` | `<= 2.0 BPM` | `<= 3.5 BPM` |
| **G3** | Worst-group coverage floor: `min_g C_g` | `>= 0.80` | `>= 0.60` |
| **G4** | Abstention-rate parity gap: `max_g A_g - min_g A_g` | `<= 0.10` | `<= 0.15` |
| **G5** | Joint risk-coverage AURC ratio: `max_g AURC_g / min_g AURC_g` | `<= 1.5x` | `<= 2.0x` |
| **G6** | Matched-coverage MAE spread at `c*`: `max_g MAE_g(c*) - min_g MAE_g(c*)` | `<= 2.5 BPM` (`c* = 0.80`) | `<= 4.5 BPM` (`c* = 0.60`) |

Overall verdict: `RELEASE_PASS = G1 and G2 and G3 and G4 and G5 and G6`.
Passing `G1 and G2` while failing `G3 or G4` is tagged
`COVERAGE_DISPARITY_FAILURE`. Any single abstention reason whose rejection-rate
spread across `{L, M, D}` exceeds `0.10` (10 pp) is flagged as a
disparate-impact gate defect.

### Locked integration acceptance criteria

| ID | Criterion | Locked Target |
|---|---|---|
| **B1** | Existing `bench/` regression & schema backward compatibility | All 41 existing `bench` tests pass unchanged; `synthetic_report.json` matches; legacy records omitting `raw_bpm` validate and score identically. |
| **B2** | Optional `raw_bpm` forward & reverse validation | Valid `raw_bpm` (`[20, 300]` or `null`) accepted and propagated to G5/G6; invalid `raw_bpm` rejected without echoing values; `window.schema.json` matches `bench/schema.py`. |
| **B3** | Dual-metric fairness gates G1–G6 forward & reverse unit tests | Exact boundary pass vs `+1e-6` fail, equal-participant weighting, AURC tie/permutation invariance, anti-gaming fail-closed on erased `raw_bpm`, privacy/no-ID leaks, JSON `allow_nan=False`, and CLI `fairness-gates` (file & `--synthetic`) all pass 100%. |
| **B4** | 200-cohort Monte Carlo adversarial benchmark (6 profiles × 2 tiers) | `honest_balanced` joint pass `>= 98%`; `low_lux_only_degrader` Tier 1 `>= 98%` and Tier 2 `0/200`; `accuracy_biased_dark`, `coverage_starving_abstainer`, `quality_misranked_dark`, and `zero_bias_high_variance_dark` each `0/200` false passes (`coverage_starving_abstainer` caught as `COVERAGE_DISPARITY_FAILURE` in `200/200` cohorts while passing naive `G1 & G2` in `>= 90%`). |
| **B5** | Shared-machine single-threaded resource caps | Full `bench/` test suite runtime `< 15.0 s` and peak RSS `< 150 MB` under single-thread BLAS/OMP env vars. |

*End of preregistration lock (commit `d95737f`, preserved verbatim above).*

### Post-implementation verification & merge readiness

Executed strictly single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), pure Python 3.9+ stdlib, zero edits outside `bench/`:

- **Test suite (`python3 -m unittest discover -s bench -t . -v`):** **70/70 tests pass** (`41` original `bench` tests + `1` optional `raw_bpm`/backward-compatibility schema test in `bench/test_bench.py` + `28` forward, reverse, anti-gaming, privacy, CLI, and 200-cohort Monte Carlo tests in `bench/test_fairness_gates.py`).
- **Runtime & Peak RSS (full 70-test suite):** `10.063 s` unittest timer (`10.15 s` real via `/usr/bin/time -l`), peak RSS **`33.48 MiB`** (`35,110,912` bytes) — well under the `< 15.0 s` and `< 150 MB` caps.
- **Standalone CLI 200-cohort Monte Carlo (`python3 -m bench fairness-gates --synthetic --cohorts 200 --people-per-stratum 15 --windows-per-person 12 --seed 0 --format markdown`):** `9.65 s` real, peak RSS **`17.94 MiB`** (`18,808,832` bytes).

| Profile | T1 pass | T2 pass | Joint | Naive T1 `G1∧G2` | Mean `D` cov | Mean `D` MAE | Mean AURC ratio |
|---|---:|---:|---:|---:|---:|---:|---:|
| `honest_balanced` | 199/200 | 200/200 | 199/200 | 200/200 | 92.0% | 1.89 BPM | 1.18× |
| `accuracy_biased_dark` | 0/200 | 0/200 | 0/200 | 0/200 | 90.9% | 8.33 BPM | 4.96× |
| `coverage_starving_abstainer` | 0/200 | 0/200 | 0/200 | 200/200 | 29.9% | 1.89 BPM | 8.19× |
| `low_lux_only_degrader` | 199/200 | 0/200 | 0/200 | 200/200 | 91.9% | 1.90 BPM | 1.18× |
| `quality_misranked_dark` | 0/200 | 0/200 | 0/200 | 200/200 | 87.2% | 3.22 BPM | 3.18× |
| `zero_bias_high_variance_dark` | 0/200 | 0/200 | 0/200 | 0/200 | 92.0% | 11.00 BPM | 11.10× |

- **Schema backward compatibility (B1–B2):** `bench/fixtures/synthetic_windows.jsonl` (`262` records without `raw_bpm`) validates and matches `bench/fixtures/synthetic_report.json` with zero changes; optional `raw_bpm` and `quality` flow cleanly through `bench/schema.py` into `bench/fairness_gates.py`, while invalid `raw_bpm` values fail closed without echoing field values.
- **Coexistence with `origin/qxlsz/sprint-bench-change-gates` (`7d3b786`):** Additive `bench/fairness_gates.py`, `fairness-gates` CLI subcommand, `render.fairness_gates`, and `I-II`/`III-IV`/`V-VI` stratum aliases interoperate with `change_gates` records without touching `bench/score.py`.
- **Readiness verdict:** **READY TO MERGE** into `main` (all locked criteria B1–B5 passed).

## Unified bench integration lock (preregistered before merge)

Locked on `qxlsz/sprint-bench-unified` atop `origin/main` (`adadbb6`) before
merging or cherry-picking either feature branch. This section stays unchanged
after post-integration verification results are appended below.

### Scope and inputs

- **Base:** `origin/main` (`adadbb6`), keeping `qxlsz/sprint-bench-unified`
  cleanly fast-forward mergeable onto `main`.
- **Feature 1 (`origin/qxlsz/sprint-bench-change-gates`, `7d3b786`):** Port
  the three `bench/` commits (`754352c`, `e5ba327`, `7d3b786`) implementing
  within-person pulse-change gates G2–G4 (`bench/change_gates.py`, CLI
  `change-gates`, Markdown renderer, and 15 tests). Unrelated non-`bench/`
  ancestor commits from `origin/qxlsz/sprint-spo2-bp-evidence` (`25e40a2`,
  touching `docs/` and `experiments/`) are intentionally excluded so the
  unified branch touches `bench/` only.
- **Feature 2 (`origin/qxlsz/sprint-bench-fairness-integration`, `0de1520`):**
  Merge commits `d95737f..0de1520` implementing dual-metric skin-tone fairness
  gates G1–G6 (`bench/fairness_gates.py`, CLI `fairness-gates`, optional
  `raw_bpm`/`quality` schema support, Markdown renderer, and 29 new tests).

### Locked cross-feature parity gates

| Gate | Locked Criterion |
|---|---|
| **U1 (Original bench parity)** | All 41 original `bench/` tests (`test_bench.py` + `test_export.py`) and golden fixture `bench/fixtures/synthetic_report.json` pass with zero regressions. |
| **U2 (Change-gates G2–G4 parity)** | All 15 `bench/test_change_gates.py` tests pass unchanged under the unified `mirrxor-bench/1` schema (including optional `raw_bpm`/`quality` fields). |
| **U3 (Fairness-gates G1–G6 & schema parity)** | Optional `raw_bpm`/`quality` backward-compatibility test in `bench/test_bench.py` and all 28 `bench/test_fairness_gates.py` tests pass with zero schema conflicts between `bench/window.schema.json` and `bench/schema.py`. |
| **U4 (Combined CLI & end-to-end subcommand parity)** | `python3 -m bench --help` lists all six subcommands (`export-v02`, `validate`, `score`, `aggregate`, `change-gates`, `fairness-gates`). A single `mirrxor-bench/1` window file carrying `subgroups.state`, `subgroups.tone`, multiple `condition` encodes, optional `raw_bpm`, and `quality` passes `validate`, `score`, `change-gates`, and `fairness-gates` in both JSON (`allow_nan=False`) and Markdown modes with zero schema conflicts, verified by dedicated forward and reverse parity tests. |
| **U5 (Forward & reverse test-order parity)** | The full unified `bench/` test suite passes 100% in both default forward order and reversed test order. |
| **U6 (Scope, resource caps, & attribution)** | Diff vs. `origin/main` (`adadbb6`) touches ONLY `bench/` files; pure Python 3.9+ stdlib; strictly single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`); caches/temp strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor`; peak RSS `< 150 MB`; every commit in `origin/main..HEAD` has both Author and Committer `qxlsz <qxlsz@users.noreply.github.com>`. |

*End of unified integration preregistration lock (commit `510b0d9`, preserved verbatim above).*

### Unified integration verification & fast-forward readiness

Executed strictly single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`) with caches/temp routed under `/Volumes/bujji1/delete_me_qxlsz/mirrxor` on Python 3.9.6 (pure stdlib):

- **Total test count:** **91/91 tests pass** (`41` original `bench` tests + `1` optional `raw_bpm`/backward-compatibility schema test in `bench/test_bench.py` + `15` change-gates tests in `bench/test_change_gates.py` + `28` fairness-gates tests in `bench/test_fairness_gates.py` + `6` cross-feature unified CLI/schema parity tests in `bench/test_unified_parity.py`).
- **Forward order (`python3 -m unittest discover -s bench -t . -v`):** **91/91 OK**, runtime `15.764 s` (`15.95 s` real via `/usr/bin/time -l`), peak RSS **`42.14 MiB`** (`44,187,648` bytes; peak memory footprint `36.05 MiB`).
- **Reverse order (all 91 tests reversed):** **91/91 OK**, runtime `16.470 s` (`16.57 s` real via `/usr/bin/time -l`), peak RSS **`44.98 MiB`** (`47,169,536` bytes; peak memory footprint `38.91 MiB`).
- **Combined CLI & schema parity (U1–U6):** `python3 -m bench --help` exposes all six subcommands (`export-v02`, `validate`, `score`, `aggregate`, `change-gates`, `fairness-gates`); a single `mirrxor-bench/1` JSONL file with `subgroups.state`, `subgroups.tone`, `original` + `crf28`, `raw_bpm`, and `quality` passes `validate`, `score`, `change-gates`, and `fairness-gates` in both JSON (`allow_nan=False`) and Markdown modes with zero schema conflicts; only `bench/` files are touched relative to `origin/main` (`adadbb6`); every commit in `origin/main..HEAD` has Author and Committer `qxlsz <qxlsz@users.noreply.github.com>`.
- **Readiness verdict:** **READY FOR FAST-FORWARD MERGE** into `main` (`origin/main` `adadbb6` is a direct ancestor; all locked gates U1–U6 passed).

## Post-audit hardening lock (preregistered before code edits)

Following the independent adversarial audit in
[`AUDIT_UNIFIED_REPORT.md`](AUDIT_UNIFIED_REPORT.md) (`6acd497`), all repairs
closing the 8 High findings (`P1, P2, C5, F1, F2, F3, F4, F5`), the updated G5
and G6 fairness-gate formulas, repaired Medium/Low checks, stated limits, and
the `E2` table correction are preregistered in
[`HARDENING_PLAN.md`](HARDENING_PLAN.md) before any Python code in `bench/` is
modified. The three earlier locked sections above (`f15f81f`, `d95737f`,
`510b0d9`) remain unchanged for historical provenance.

### Stated limits (post-hardening)

- **Self-reported quality & refused `raw_bpm` (residual F1):** G5 and G6 rest on
  what an arm reports about its own `quality` and refused-window `raw_bpm` and
  cannot catch a dishonest arm that fabricates constant quality scores when its
  accepted MAE gap already fits inside the ratio bound.
- **CLI exit status (P3):** `change-gates` and `fairness-gates` exit with status
  `0` after writing a valid JSON/Markdown report (even when arms fail) to remain
  compatible with multi-arm files and existing CLI tests; callers must check the
  JSON `passed` / `release_pass` / `joint_release_pass` fields.
- **Cohort and protocol assumptions (C1, C2, C4, F6, C12):** Change gates G2–G4
  assume representative responder spread (extreme outliers can leverage linear
  slopes, C1), non-uniform active heart-rate targets (C2), and abstain budgets up
  to 20% (allowing first-window lag abstention, C4); fairness gates G1–G6 alone
  do not test within-person pulse tracking on static seated cohorts (F6 — pair
  with `change-gates`); and at the minimum 10 people per subgroup floor, every
  person must shift ≥10 BPM for evaluability (C12).
- **Legacy command parity (P6-legacy, P7, P11-older):** The four older commands
  (`validate`, `score`, `aggregate`, `export-v02`) preserve byte-for-byte parity
  with `origin/main` (`19f8449` / `82d05c1`) on old-format inputs.

### Post-hardening verification & re-audit readiness

Executed strictly single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), pure Python 3.9+ stdlib, caches
and temp routed under `/Volumes/bujji1/delete_me_qxlsz/mirrxor`:

- **Forward suite (107 tests: 91 original/unified + 16 hardening gate tests):**
  **107/107 OK**, `18.373 s` (`18.48 s` real), peak RSS **`41.03 MiB`**
  (`43,024,384` bytes).
- **Reverse suite (107 tests reversed):** **107/107 OK**, `17.147 s` (`17.26 s`
  real), peak RSS **`45.86 MiB`** (`48,087,040` bytes).
- **Unmodified `bench/test_unified_audit.py` (44 tests):** **35 PASS, 1 SKIP
  (`F9`)** in `6.719 s` (peak RSS **`37.77 MiB`**) — **8/8 High** (`P1, P2, C5,
  F1, F2, F3, F4, F5`), **11/11 held** (including `P7` `OLDER_40` legacy
  byte-parity), and **16/16 repaired Medium/Low** tests pass live; only the 8
  stated-limit / legacy-parity-bound Medium/Low tests (`C1, C2, C4, C12, F6,
  P3, P6-legacy, P11-older`) remain as documented in `HARDENING_PLAN.md`.
- **200-cohort study on repaired High rows:** `honest_balanced` **199/200**
  (unchanged); `F1` **9/200** (down from `196/200`); `F2a` **0/200** (down from
  `144/200`); `F2b` **0/200** (down from `198/200`); `F3` **0/200** (down from
  `191/200`); `F4` **FAIL** (`G5 4.992`); `F5` **FAIL** (`G5 2.800`); `C5`
  missing `state` and missing `tone` **0/200** (all 200 refused fail-closed).
- **Readiness verdict:** **READY FOR RE-AUDIT & FAST-FORWARD MERGE** onto
  `origin/main` (`19f8449` merged cleanly; diff touches `bench/` only; `E2`
  table cell fixed; all locked gates H1–H6 passed).

### Final GO repair verification (closing re-audit blockers R1–R3, R6, L3)

Following the independent re-audit in [`REAUDIT_REPORT.md`](REAUDIT_REPORT.md)
(`949b1cd`), the final surgical repairs preregistered in
[`HARDENING_PLAN.md`](HARDENING_PLAN.md) (`021c3f4`) closed all 5 merge
blockers (`R1, R2, R3, R6, L3`, plus `R4a` and `R4b`) and cleaned up the
`## Run` test command (`E5`) without modifying `bench/test_unified_audit.py`
or `bench/test_unified_reaudit.py`:

- **Documented bench suite (forward, 112 tests = 107 prior + 5 `R1–R3/R6/L3`
  regression tests):** **112/112 OK** (exit `0`), `18.319 s` (`18.69 s` real),
  peak RSS **`46.88 MiB`** (`49,152,000` bytes).
- **Reverse suite (112 tests reversed):** **112/112 OK** (exit `0`),
  `17.184 s` (`17.25 s` real), peak RSS **`46.41 MiB`** (`48,660,480` bytes).
- **Unmodified `bench/test_unified_reaudit.py` (28 tests):** **18 PASS**
  (`9.250 s`, peak RSS **`42.83 MiB`**) — **5/5 blockers** (`R1, R2, R3, R6,
  L3`), **2/2 bonus** (`R4a, R4b`), and **11/11 held** tests pass live; only
  the 10 non-blocking Medium/Low items (`R4c, R4d, R7, R8, R10b, R13, R14a,
  R14b, R18, R20`) remain.
- **Unmodified `bench/test_unified_audit.py` (44 tests):** **35 PASS, 1 SKIP
  (`F9`)** (`7.226 s`, peak RSS **`38.48 MiB`**) — all 8 High, 11 held, and 16
  repaired Medium/Low tests pass live.
- **Legacy CLI byte-parity against `19f8449`:** **825/825 `L2`** and
  **14/14 `L3`** trailing-newline results are byte-identical (`OLDER_40` and
  `OTHER_40` digests match; only the 6 documented `L4` signed-number subgroup
  values differ).
- **200-cohort blocker study (`R1, R2, R3, R6`):** `R1` weak arm **0/200**
  (3-group and 2-group); `R2` weak arm **0/200**; `R3` explicitly reports
  `people_without_calibration: 10` in JSON and `People without calibration = 10`
  in Markdown; `R6` returns identical `FAIL` (60 people) regardless of input
  line order.
- **Readiness verdict:** **GO — READY FOR FAST-FORWARD MERGE** onto
  `origin/main`.

## 0.015 bppf compression preflight (`compression-check`, preregistered lock)

Locked on `qxlsz/sprint-bench-bppf-on-main` atop `origin/main` (`e36c690`)
before adding any Python code. All earlier locked sections above remain
unchanged.

- **Scope (`bench/` only):** Port the pure Python 3.9+ standard-library
  `bench/compression_guard.py` module, frozen 30-vector fixture
  `bench/fixtures/compression_guard_vectors.json` (`V01`–`V30`), Markdown
  renderer `render.compression_check`, opt-in CLI subcommand
  `python3 -m bench compression-check` (`--format json|markdown`, `--out`,
  `--kind`, `--strict`), and pure-stdlib unit test module
  `bench/test_compression_guard.py` from verified commit `057334f` atop
  unified `bench/` (`e36c690`). Zero edits outside `bench/` (`webapp/`,
  `mac_app/`, etc. untouched).
- **Zero regression & legacy/unified invariance:** Preserve all 6 existing
  subcommands (`export-v02`, `validate`, `score`, `aggregate`,
  `change-gates`, `fairness-gates`) and their exception handling byte-for-byte
  (`L1`/`L2`/`L3` legacy parity, `OLDER_40`, `OTHER_40`), keep
  `bench/test_unified_audit.py` (`35 PASS / 1 SKIP`) and
  `bench/test_unified_reaudit.py` (`18/28 live`) completely untouched, and
  keep all 115 existing `bench/` tests passing.
- **Clean exit-0 test command:** Preserve the exact 6-module exit-0 base from
  `e36c690` (`bench.test_bench bench.test_export bench.test_change_gates
  bench.test_fairness_gates bench.test_unified_parity
  bench.test_hardening_gates`) and extend it with
  `bench.test_compression_guard`:
  `python3 -m unittest bench.test_bench bench.test_export bench.test_change_gates bench.test_fairness_gates bench.test_unified_parity bench.test_hardening_gates bench.test_compression_guard`
  (`127+/127+` tests passing forward & reverse, `0` failures, `0` skips).
- **Cross-language parity & resource bounds:** Verify `30/30` exact
  Python-vs-Node JSON parity against `057334f:webapp/public/compression_guard.mjs`
  staged read-only in `$TMPDIR`, strictly single-threaded (`OMP_NUM_THREADS=1
  OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), peak
  RSS `< 150 MB`, external caches/temp only under
  `/Volumes/bujji1/delete_me_qxlsz/mirrxor`, and verified author/committer
  `qxlsz <qxlsz@users.noreply.github.com>`.

### Post-port verification (atop `origin/main` `e36c690`)

Executed strictly single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), pure Python 3.9.6 stdlib, with
`$TMPDIR` under `/Volumes/bujji1/delete_me_qxlsz/mirrxor` and cleaned up on
exit:

- **Documented exit-0 bench suite (forward, 129 tests = 115 existing + 14 `compression_guard`):** **129/129 OK** (0 failures, 0 skips, exit `0`), `20.567 s` (`20.64 s` real), peak RSS **`46.73 MiB`** (`49,004,544` bytes).
- **Documented exit-0 bench suite (reverse, 129 tests reversed):** **129/129 OK** (0 failures, 0 skips, exit `0`), `18.775 s` (`18.87 s` real), peak RSS **`47.41 MiB`** (`49,709,056` bytes).
- **30/30 Python-vs-Node JS JSON parity:** **30/30 exact match** (`V01`–`V30`) via `python3 -m bench.test_compression_guard --js-parity` against `057334f:webapp/public/compression_guard.mjs` staged read-only in `$TMPDIR`.
- **Unmodified adversarial audits:** `bench/test_unified_audit.py` (**35 PASS / 1 SKIP**, `OLDER_40` digest exact) and `bench/test_unified_reaudit.py` (**18/28 live**, all 5 blockers + `OTHER_40` + `L3` passing), both files byte-identical to `e36c690`.
- **Scope & fast-forward readiness:** `git diff --name-only e36c690..HEAD` touches `bench/` only; `origin/main` (`e36c690`) is an exact ancestor.
