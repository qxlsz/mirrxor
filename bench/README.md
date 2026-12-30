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
  [the calibration pilot](../docs/calibration-pilot.md), is not scored.
- The v0.1 count of two held-out people comes from the model card. It is
  not in `results.json`.

## 0.015 bppf Compression & Capture Preflight (`compression-check`, Preregistered Lock)

Locked on `qxlsz/sprint-bppf-guard-integration` atop `origin/main` (`19f8449`) prior to editing bench code:

- **Module (`bench/compression_guard.py`)**: Pure Python 3.9+ standard-library port of verified commit `73eca06` (`experiments/compression_guard/compression_guard.py`) with zero third-party dependencies, paired with the frozen 30-vector fixture at `bench/fixtures/compression_guard_vectors.json` (`V01`–`V30`).
- **Opt-in CLI (`python3 -m bench compression-check`)**: Evaluates a stream, `MediaRecorder`, or `AVAssetWriter` JSON spec (or a vector bundle / direct CLI flags) and emits JSON or Markdown (`--format json|markdown`, `--out FILE`, optional `--strict` exit code 2 on rejection).
- **Legacy byte-parity guarantee**: The existing four commands (`export-v02`, `validate`, `score`, `aggregate`) and their schemas/outputs remain 100% unchanged and byte-identical when `compression-check` is not invoked.
- **Locked verification gates**: All existing `bench` unit tests plus `bench/test_compression_guard.py` (covering `V01`–`V30`, CLI JSON/Markdown/`--strict` paths, legacy byte-parity, and `30/30` exact Python-vs-Node JSON parity against `webapp/public/compression_guard.mjs`) pass single-threaded with peak RSS `< 200 MB`.
