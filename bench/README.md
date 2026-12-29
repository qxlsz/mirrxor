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
```

| Command | Reads | Writes |
|---|---|---|
| `export-v02` | Complete `.private/records.json` | Replaces `.private/bench-v02.jsonl` |
| `aggregate` | `results.json`, `results-v02.json` (override with `--v01`, `--v02`) | Report to standard output or `--out` |
| `validate FILE` | Window file | One confirmation line, or an error with exit status 2 |
| `score FILE` | Window file | JSON or Markdown report |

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
