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
python3 -m unittest discover -s bench -t .
python3 -m bench aggregate --format markdown
python3 -m bench validate bench/fixtures/synthetic_windows.jsonl
python3 -m bench score bench/fixtures/synthetic_windows.jsonl --min-group-people 3 --format markdown
python3 -m bench change-gates --synthetic --cohorts 200 --people 60 --seed 0 --format markdown
```

| Command | Reads | Writes |
|---|---|---|
| `export-v02` | Complete `.private/records.json` | Replaces `.private/bench-v02.jsonl` |
| `aggregate` | `results.json`, `results-v02.json` (override with `--v01`, `--v02`) | Report to standard output or `--out` |
| `validate FILE` | Window file | One confirmation line, or an error with exit status 2 |
| `score FILE` | Window file | JSON or Markdown report |
| `change-gates [FILE \| --synthetic]` | Window file or built-in synthetic cohorts | JSON or Markdown pulse-change gate report (G2–G4) |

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
